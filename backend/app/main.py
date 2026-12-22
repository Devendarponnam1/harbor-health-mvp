from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import models, schemas
from .database import engine, ensure_schema, get_db
from .realtime import manager
from .security import create_access_token, hash_password, read_access_token, verify_password
from .wellness import answer_wellness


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


@app.post("/api/auth/register", response_model=schemas.AuthResponse, status_code=201)
def register(payload: schemas.RegistrationRequest, db: DbSession) -> schemas.AuthResponse:
    if db.scalar(
        select(models.User).where(
            or_(
                models.User.email == payload.email,
                models.User.phone_e164 == payload.phone_e164,
            )
        )
    ):
        raise HTTPException(
            status_code=409,
            detail="An account already uses these registration details. Sign in or use different details.",
        )

    user = models.User(
        name=f"{payload.first_name} {payload.last_name}",
        first_name=payload.first_name,
        last_name=payload.last_name,
        email=payload.email,
        phone_e164=payload.phone_e164,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="An account already uses these registration details. Sign in or use different details.",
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
