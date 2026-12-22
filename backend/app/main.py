import hashlib
import hmac
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models, schemas
from .database import engine, ensure_schema, get_db
from .realtime import manager
from .security import create_access_token, hash_password, read_access_token, verify_password
from .sms import SmsConfigurationError, SmsDeliveryError, send_verification_sms
from .wellness import answer_wellness


OTP_TTL_SECONDS = 5 * 60
OTP_RESEND_COOLDOWN_SECONDS = 60
OTP_MAX_SENDS_PER_HOUR = 3
OTP_MAX_ATTEMPTS = 5


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_schema(engine)
    yield


app = FastAPI(title="Harbor Health API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DbSession = Annotated[Session, Depends(get_db)]


def authenticated_user(
    db: DbSession,
    authorization: Annotated[str | None, Header()] = None,
) -> models.User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    user_id = read_access_token(authorization[7:].strip())
    user = db.get(models.User, user_id) if user_id else None
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    return user


CurrentUser = Annotated[models.User, Depends(authenticated_user)]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def _otp_secret() -> bytes:
    secret = os.getenv("OTP_SECRET", "")
    if len(secret) < 32:
        raise HTTPException(
            status_code=503,
            detail="SMS verification is not configured. Set OTP_SECRET to a random value of at least 32 characters.",
        )
    return secret.encode("utf-8")


def _otp_digest(challenge_id: str, code: str, secret: bytes) -> str:
    return hmac.new(secret, f"{challenge_id}:{code}".encode(), hashlib.sha256).hexdigest()


def _masked_phone(phone_e164: str) -> str:
    return f"{phone_e164[:3]}••••{phone_e164[-4:]}"


def _cleanup_old_challenges(db: Session, now: datetime) -> None:
    cutoff = now - timedelta(days=1)
    old_challenges = select(models.OtpChallenge.id).where(
        or_(
            models.OtpChallenge.expires_at < cutoff,
            models.OtpChallenge.consumed_at < cutoff,
            models.OtpChallenge.locked_at < cutoff,
        )
    )
    db.execute(
        delete(models.OtpSendAttempt).where(
            or_(
                models.OtpSendAttempt.sent_at < cutoff,
                models.OtpSendAttempt.challenge_id.in_(old_challenges),
            )
        )
    )
    db.execute(delete(models.OtpChallenge).where(models.OtpChallenge.id.in_(old_challenges)))
    db.commit()


def _check_send_limits(db: Session, email: str, phone_e164: str, now: datetime) -> None:
    window_start = now - timedelta(hours=1)
    phone_sends = db.scalar(
        select(func.count())
        .select_from(models.OtpSendAttempt)
        .where(
            models.OtpSendAttempt.phone_e164 == phone_e164,
            models.OtpSendAttempt.sent_at >= window_start,
        )
    ) or 0
    email_sends = db.scalar(
        select(func.count())
        .select_from(models.OtpSendAttempt)
        .where(models.OtpSendAttempt.email == email, models.OtpSendAttempt.sent_at >= window_start)
    ) or 0
    if max(phone_sends, email_sends) >= OTP_MAX_SENDS_PER_HOUR:
        raise HTTPException(status_code=429, detail="Too many code requests. Try again in about an hour.")

    latest = db.scalar(
        select(models.OtpSendAttempt)
        .where(
            or_(
                models.OtpSendAttempt.phone_e164 == phone_e164,
                models.OtpSendAttempt.email == email,
            )
        )
        .order_by(models.OtpSendAttempt.sent_at.desc())
        .limit(1)
    )
    if latest:
        elapsed = int((now - latest.sent_at).total_seconds())
        if elapsed < OTP_RESEND_COOLDOWN_SECONDS:
            wait_seconds = OTP_RESEND_COOLDOWN_SECONDS - max(0, elapsed)
            raise HTTPException(
                status_code=429,
                detail=f"Please wait {wait_seconds} seconds before requesting another code.",
            )


def _send_otp(db: Session, challenge: models.OtpChallenge, now: datetime) -> None:
    secret = _otp_secret()
    _check_send_limits(db, challenge.email, challenge.phone_e164, now)
    code = f"{secrets.randbelow(1_000_000):06d}"
    challenge.code_hash = _otp_digest(challenge.id, code, secret)
    challenge.expires_at = now + timedelta(seconds=OTP_TTL_SECONDS)
    challenge.attempts = 0
    challenge.locked_at = None
    challenge.delivery_failed = False
    attempt = models.OtpSendAttempt(
        challenge_id=challenge.id,
        email=challenge.email,
        phone_e164=challenge.phone_e164,
        sent_at=now,
        succeeded=False,
    )
    db.add(attempt)
    db.commit()
    try:
        send_verification_sms(challenge.phone_e164, code)
    except SmsConfigurationError as exc:
        challenge.delivery_failed = True
        db.commit()
        raise HTTPException(
            status_code=503,
            detail="SMS verification is unavailable. Configure AWS_REGION and AWS credentials, then check SNS SMS sandbox or production access.",
        ) from exc
    except SmsDeliveryError as exc:
        challenge.delivery_failed = True
        db.commit()
        raise HTTPException(
            status_code=503,
            detail="Amazon SNS did not accept the SMS request. Check AWS credentials, region, account SMS limits, and destination eligibility.",
        ) from exc
    attempt.succeeded = True
    db.commit()


def _challenge_response(
    db: Session,
    challenge: models.OtpChallenge,
    now: datetime,
) -> schemas.RegistrationChallengeView:
    latest = db.scalar(
        select(models.OtpSendAttempt)
        .where(models.OtpSendAttempt.challenge_id == challenge.id)
        .order_by(models.OtpSendAttempt.sent_at.desc())
        .limit(1)
    )
    resend_after = 0
    if latest:
        elapsed = int((now - latest.sent_at).total_seconds())
        resend_after = max(0, OTP_RESEND_COOLDOWN_SECONDS - max(0, elapsed))
    return schemas.RegistrationChallengeView(
        challenge_id=challenge.id,
        expires_in=max(0, int((challenge.expires_at - now).total_seconds())),
        resend_after=resend_after,
        destination=_masked_phone(challenge.phone_e164),
    )


@app.post("/api/auth/register/start", response_model=schemas.RegistrationChallengeView, status_code=202)
def start_registration(
    payload: schemas.RegistrationStartRequest,
    db: DbSession,
) -> schemas.RegistrationChallengeView:
    _otp_secret()
    now = utc_now()
    _cleanup_old_challenges(db, now)
    existing_user = db.scalar(
        select(models.User).where(
            or_(
                models.User.email == payload.email,
                models.User.phone_e164 == payload.phone_e164,
            )
        )
    )
    if existing_user:
        raise HTTPException(
            status_code=409,
            detail="An account already uses these registration details. Sign in or use different details.",
        )

    active = db.scalar(
        select(models.OtpChallenge)
        .where(
            or_(
                models.OtpChallenge.email == payload.email,
                models.OtpChallenge.phone_e164 == payload.phone_e164,
            ),
            models.OtpChallenge.expires_at > now,
            models.OtpChallenge.consumed_at.is_(None),
            models.OtpChallenge.locked_at.is_(None),
        )
        .order_by(models.OtpChallenge.created_at.desc())
        .limit(1)
    )
    if active:
        same_details = (
            active.email == payload.email
            and active.phone_e164 == payload.phone_e164
            and active.first_name == payload.first_name
            and active.last_name == payload.last_name
            and verify_password(payload.password, active.password_hash)
        )
        if not same_details:
            raise HTTPException(
                status_code=409,
                detail="An active registration is already awaiting phone verification.",
            )
        if active.delivery_failed:
            _send_otp(db, active, now)
        return _challenge_response(db, active, now)

    _check_send_limits(db, payload.email, payload.phone_e164, now)
    challenge = models.OtpChallenge(
        id=str(uuid4()),
        first_name=payload.first_name,
        last_name=payload.last_name,
        email=payload.email,
        phone_e164=payload.phone_e164,
        password_hash=hash_password(payload.password),
        code_hash="pending",
        created_at=now,
        expires_at=now,
    )
    db.add(challenge)
    db.commit()
    _send_otp(db, challenge, now)
    return _challenge_response(db, challenge, now)


@app.post("/api/auth/register/resend", response_model=schemas.RegistrationChallengeView)
def resend_registration_code(
    payload: schemas.RegistrationResendRequest,
    db: DbSession,
) -> schemas.RegistrationChallengeView:
    now = utc_now()
    challenge = db.get(models.OtpChallenge, payload.challenge_id)
    if not challenge or challenge.consumed_at or challenge.locked_at or challenge.expires_at <= now:
        raise HTTPException(status_code=400, detail="This verification request has expired. Start registration again.")
    _send_otp(db, challenge, now)
    return _challenge_response(db, challenge, now)


@app.post("/api/auth/register/verify", response_model=schemas.AuthResponse)
def verify_registration_code(
    payload: schemas.RegistrationVerifyRequest,
    db: DbSession,
) -> schemas.AuthResponse:
    now = utc_now()
    challenge = db.get(models.OtpChallenge, payload.challenge_id)
    if not challenge or challenge.consumed_at or challenge.expires_at <= now:
        raise HTTPException(status_code=400, detail="This verification code has expired. Request a new one.")
    if challenge.locked_at or challenge.attempts >= OTP_MAX_ATTEMPTS:
        raise HTTPException(status_code=429, detail="Too many incorrect codes. Start registration again.")

    expected_hash = _otp_digest(challenge.id, payload.code, _otp_secret())
    if not hmac.compare_digest(challenge.code_hash, expected_hash):
        challenge.attempts += 1
        if challenge.attempts >= OTP_MAX_ATTEMPTS:
            challenge.locked_at = now
        db.commit()
        if challenge.locked_at:
            raise HTTPException(status_code=429, detail="Too many incorrect codes. Start registration again.")
        raise HTTPException(status_code=400, detail="That code is not correct. Check the message and try again.")

    if db.scalar(
        select(models.User).where(
            or_(
                models.User.email == challenge.email,
                models.User.phone_e164 == challenge.phone_e164,
            )
        )
    ):
        challenge.consumed_at = now
        db.commit()
        raise HTTPException(
            status_code=409,
            detail="An account already uses these registration details. Sign in instead.",
        )

    user = models.User(
        name=f"{challenge.first_name} {challenge.last_name}",
        first_name=challenge.first_name,
        last_name=challenge.last_name,
        email=challenge.email,
        phone_e164=challenge.phone_e164,
        password_hash=challenge.password_hash,
    )
    challenge.consumed_at = now
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="An account already uses these registration details. Sign in instead.",
        ) from exc
    db.refresh(user)
    return schemas.AuthResponse(access_token=create_access_token(user.id), user=user)


@app.post("/api/auth/login", response_model=schemas.AuthResponse)
def login(payload: schemas.LoginRequest, db: DbSession) -> schemas.AuthResponse:
    email = payload.email.strip().lower()
    user = db.scalar(select(models.User).where(models.User.email == email))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect")
    return schemas.AuthResponse(access_token=create_access_token(user.id), user=user)


@app.get("/api/me", response_model=schemas.UserView)
def me(user: CurrentUser) -> models.User:
    return user


@app.get("/api/dashboard", response_model=schemas.DashboardView)
def dashboard(user: CurrentUser, db: DbSession) -> schemas.DashboardView:
    now = datetime.now(timezone.utc)
    appointments = list(
        db.scalars(
            select(models.Appointment)
            .where(models.Appointment.patient_id == user.id, models.Appointment.starts_at >= now)
            .order_by(models.Appointment.starts_at)
            .limit(5)
        )
    )
    records = list(
        db.scalars(
            select(models.MedicalRecord)
            .where(models.MedicalRecord.patient_id == user.id)
            .order_by(models.MedicalRecord.recorded_at.desc())
            .limit(5)
        )
    )
    appointment_count = db.scalar(
        select(func.count()).select_from(models.Appointment).where(models.Appointment.patient_id == user.id)
    ) or 0
    record_count = db.scalar(
        select(func.count()).select_from(models.MedicalRecord).where(models.MedicalRecord.patient_id == user.id)
    ) or 0
    return schemas.DashboardView(
        upcoming_appointments=appointments,
        recent_records=records,
        appointment_count=appointment_count,
        record_count=record_count,
    )


@app.get("/api/appointments", response_model=list[schemas.AppointmentView])
def list_appointments(
    user: CurrentUser,
    db: DbSession,
    limit: int = Query(default=50, ge=1, le=100),
) -> list[models.Appointment]:
    return list(
        db.scalars(
            select(models.Appointment)
            .where(models.Appointment.patient_id == user.id)
            .order_by(models.Appointment.starts_at.desc())
            .limit(limit)
        )
    )


@app.post("/api/appointments", response_model=schemas.AppointmentView, status_code=201)
async def create_appointment(
    payload: schemas.AppointmentCreate, user: CurrentUser, db: DbSession
) -> models.Appointment:
    if payload.starts_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=422, detail="Appointment must be in the future")
    appointment = models.Appointment(patient_id=user.id, **payload.model_dump())
    db.add(appointment)
    db.commit()
    db.refresh(appointment)
    await manager.publish(user.id, {"type": "appointment.created", "id": appointment.id})
    return appointment


@app.get("/api/records", response_model=list[schemas.MedicalRecordView])
def list_records(
    user: CurrentUser,
    db: DbSession,
    limit: int = Query(default=50, ge=1, le=100),
) -> list[models.MedicalRecord]:
    return list(
        db.scalars(
            select(models.MedicalRecord)
            .where(models.MedicalRecord.patient_id == user.id)
            .order_by(models.MedicalRecord.recorded_at.desc())
            .limit(limit)
        )
    )


@app.post("/api/records", response_model=schemas.MedicalRecordView, status_code=201)
def create_record(
    payload: schemas.MedicalRecordCreate, user: CurrentUser, db: DbSession
) -> models.MedicalRecord:
    record = models.MedicalRecord(patient_id=user.id, **payload.model_dump())
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


@app.post("/api/wellness/chat", response_model=schemas.WellnessResponse)
def wellness_chat(payload: schemas.WellnessRequest, user: CurrentUser) -> schemas.WellnessResponse:
    reply, source = answer_wellness(payload.message)
    return schemas.WellnessResponse(reply=reply, source=source)


@app.websocket("/ws/updates")
async def websocket_updates(websocket: WebSocket) -> None:
    offered_protocols = websocket.headers.get("sec-websocket-protocol", "").split(",")
    token = next(
        (protocol.strip()[7:] for protocol in offered_protocols if protocol.strip().startswith("bearer.")),
        "",
    )
    user_id = read_access_token(token)
    if not user_id:
        await websocket.close(code=1008, reason="Authentication required")
        return
    await manager.connect(user_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await manager.disconnect(user_id, websocket)
