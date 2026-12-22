from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main as main_module
from app.database import Base, get_db
from app.main import app
from app.sms import SmsDeliveryError


_sent_codes: list[tuple[str, str]] = []


@pytest.fixture
def client(monkeypatch):
    _sent_codes.clear()
    monkeypatch.setenv("OTP_SECRET", "test-only-otp-secret-that-is-long-enough")
    monkeypatch.setattr(
        "app.main.send_verification_sms",
        lambda phone, code: _sent_codes.append((phone, code)),
    )
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=test_engine)
    monkeypatch.setattr("app.main.engine", test_engine)

    def override_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()


def registration_payload(
    email: str = "alex@example.com",
    phone_e164: str = "+14155552671",
) -> dict[str, str]:
    return {
        "first_name": "Alex",
        "last_name": "Morgan",
        "email": email,
        "phone_e164": phone_e164,
        "password": "safe-password-123",
        "confirm_password": "safe-password-123",
    }


def start_registration(
    client: TestClient,
    email: str = "alex@example.com",
    phone_e164: str = "+14155552671",
) -> dict:
    response = client.post(
        "/api/auth/register/start",
        json=registration_payload(email, phone_e164),
    )
    assert response.status_code == 202
    return response.json()


def register(
    client: TestClient,
    email: str = "alex@example.com",
    phone_e164: str = "+14155552671",
) -> dict:
    challenge = start_registration(client, email, phone_e164)
    assert _sent_codes[-1][0] == phone_e164
    assert challenge["destination"] != phone_e164
    response = client.post(
        "/api/auth/register/verify",
        json={"challenge_id": challenge["challenge_id"], "code": _sent_codes[-1][1]},
    )
    assert response.status_code == 200
    return response.json()


def test_registration_login_and_protected_profile(client: TestClient) -> None:
    account = register(client)
    headers = {"Authorization": f"Bearer {account['access_token']}"}

    profile = client.get("/api/me", headers=headers).json()
    assert profile["email"] == "alex@example.com"
    assert profile["first_name"] == "Alex"
    assert profile["last_name"] == "Morgan"
    assert profile["phone_e164"] == "+14155552671"
    logged_in = client.post(
        "/api/auth/login",
        json={"email": "ALEX@example.com", "password": "safe-password-123"},
    )
    assert logged_in.status_code == 200
    assert client.get("/api/me").status_code == 401
    assert client.post(
        "/api/auth/login",
        json={"email": "alex@example.com", "password": "wrong-password"},
    ).status_code == 401


def test_appointments_and_records_are_scoped_to_the_signed_in_patient(client: TestClient) -> None:
    account = register(client)
    other_account = register(client, "sam@example.com", "+12025550123")
    headers = {"Authorization": f"Bearer {account['access_token']}"}
    starts_at = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    created = client.post(
        "/api/appointments",
        headers=headers,
        json={
            "clinician": "Dr. Patel",
            "specialty": "Primary care",
            "starts_at": starts_at,
            "reason": "Annual checkup",
        },
    )
    assert created.status_code == 201
    assert created.json()["status"] == "scheduled"

    record = client.post(
        "/api/records",
        headers=headers,
        json={
            "title": "Annual visit",
            "category": "Visit summary",
            "provider": "Dr. Patel",
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "summary": "Follow-up in one year.",
        },
    )
    assert record.status_code == 201
    assert client.get("/api/appointments", headers={"Authorization": f"Bearer {other_account['access_token']}"}).json() == []
    assert client.get("/api/records", headers={"Authorization": f"Bearer {other_account['access_token']}"}).json() == []
    dashboard = client.get("/api/dashboard", headers=headers).json()
    assert dashboard["appointment_count"] == 1
    assert dashboard["record_count"] == 1


def test_appointment_rejects_past_dates(client: TestClient) -> None:
    account = register(client)
    response = client.post(
        "/api/appointments",
        headers={"Authorization": f"Bearer {account['access_token']}"},
        json={
            "clinician": "Dr. Patel",
            "specialty": "Primary care",
            "starts_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
            "reason": "Annual checkup",
        },
    )
    assert response.status_code == 422


def test_appointment_requires_timezone_and_websocket_notifies_owner(client: TestClient) -> None:
    account = register(client)
    headers = {"Authorization": f"Bearer {account['access_token']}"}
    payload = {
        "clinician": "Dr. Patel",
        "specialty": "Primary care",
        "starts_at": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
        "reason": "Annual checkup",
    }

    naive_payload = {**payload, "starts_at": (datetime.now() + timedelta(days=3)).isoformat()}
    assert client.post("/api/appointments", headers=headers, json=naive_payload).status_code == 422

    with client.websocket_connect(
        "/ws/updates",
        subprotocols=["harbor", f"bearer.{account['access_token']}"],
    ) as websocket:
        created = client.post("/api/appointments", headers=headers, json=payload)
        assert created.status_code == 201
        assert websocket.receive_json() == {"type": "appointment.created", "id": created.json()["id"]}


def test_malformed_bearer_token_is_rejected(client: TestClient) -> None:
    response = client.get("/api/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert response.status_code == 401


def test_wellness_response_uses_non_diagnostic_safety_language(client: TestClient) -> None:
    account = register(client)
    headers = {"Authorization": f"Bearer {account['access_token']}"}

    regular = client.post("/api/wellness/chat", headers=headers, json={"message": "How can I build a calmer bedtime routine?"})
    assert regular.status_code == 200
    assert "not a diagnosis" in regular.json()["reply"]

    urgent = client.post("/api/wellness/chat", headers=headers, json={"message": "I have severe chest pain"})
    assert urgent.status_code == 200
    assert urgent.json()["source"] == "safety"
    assert "emergency number" in urgent.json()["reply"]


def test_registration_rejects_mismatched_passwords_and_invalid_phone(client: TestClient) -> None:
    mismatch = registration_payload()
    mismatch["confirm_password"] = "different-password"
    assert client.post("/api/auth/register/start", json=mismatch).status_code == 422

    invalid_phone = registration_payload(phone_e164="+19999999999")
    assert client.post("/api/auth/register/start", json=invalid_phone).status_code == 422

    landline = registration_payload(phone_e164="+442079460018")
    assert client.post("/api/auth/register/start", json=landline).status_code == 422


def test_registration_code_expires_and_cannot_be_reused(client: TestClient, monkeypatch) -> None:
    challenge = start_registration(client)
    code = _sent_codes[-1][1]
    sent_at = main_module.utc_now()
    monkeypatch.setattr(main_module, "utc_now", lambda: sent_at + timedelta(minutes=6))
    expired = client.post(
        "/api/auth/register/verify",
        json={"challenge_id": challenge["challenge_id"], "code": code},
    )
    assert expired.status_code == 400

    monkeypatch.setattr(main_module, "utc_now", lambda: sent_at)
    first_verification = client.post(
        "/api/auth/register/verify",
        json={"challenge_id": challenge["challenge_id"], "code": code},
    )
    assert first_verification.status_code == 200
    reused = client.post(
        "/api/auth/register/verify",
        json={"challenge_id": challenge["challenge_id"], "code": code},
    )
    assert reused.status_code == 400


def test_registration_code_locks_after_five_incorrect_attempts(client: TestClient) -> None:
    challenge = start_registration(client)
    wrong_code = "111111" if _sent_codes[-1][1] != "111111" else "222222"
    attempts = [
        client.post(
            "/api/auth/register/verify",
            json={"challenge_id": challenge["challenge_id"], "code": wrong_code},
        ).status_code
        for _ in range(5)
    ]
    assert attempts == [400, 400, 400, 400, 429]
    correct = client.post(
        "/api/auth/register/verify",
        json={"challenge_id": challenge["challenge_id"], "code": _sent_codes[-1][1]},
    )
    assert correct.status_code == 429


def test_resend_cooldown_and_hourly_limit(client: TestClient, monkeypatch) -> None:
    challenge = start_registration(client)
    immediate = client.post(
        "/api/auth/register/resend",
        json={"challenge_id": challenge["challenge_id"]},
    )
    assert immediate.status_code == 429

    sent_at = main_module.utc_now()
    for offset in (61, 122):
        monkeypatch.setattr(main_module, "utc_now", lambda offset=offset: sent_at + timedelta(seconds=offset))
        resent = client.post(
            "/api/auth/register/resend",
            json={"challenge_id": challenge["challenge_id"]},
        )
        assert resent.status_code == 200

    monkeypatch.setattr(main_module, "utc_now", lambda: sent_at + timedelta(seconds=183))
    limited = client.post(
        "/api/auth/register/resend",
        json={"challenge_id": challenge["challenge_id"]},
    )
    assert limited.status_code == 429


def test_registration_reports_sns_delivery_failure_without_exposing_code(client: TestClient, monkeypatch) -> None:
    def fail_delivery(_phone: str, _code: str) -> None:
        raise SmsDeliveryError("test provider failure")

    monkeypatch.setattr("app.main.send_verification_sms", fail_delivery)
    response = client.post("/api/auth/register/start", json=registration_payload())
    assert response.status_code == 503
    assert _sent_codes == []
    assert "SNS" in response.json()["detail"]


def test_registration_requires_an_otp_secret(client: TestClient, monkeypatch) -> None:
    monkeypatch.delenv("OTP_SECRET")
    response = client.post("/api/auth/register/start", json=registration_payload())
    assert response.status_code == 503
    assert "OTP_SECRET" in response.json()["detail"]
