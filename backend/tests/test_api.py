from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app


@pytest.fixture
def client(monkeypatch):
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


def register(client: TestClient, email: str = "alex@example.com") -> dict:
    response = client.post(
        "/api/auth/register",
        json={"name": "Alex Morgan", "email": email, "password": "safe-password-123"},
    )
    assert response.status_code == 201
    return response.json()


def test_registration_login_and_protected_profile(client: TestClient) -> None:
    account = register(client)
    headers = {"Authorization": f"Bearer {account['access_token']}"}

    assert client.get("/api/me", headers=headers).json()["email"] == "alex@example.com"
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
    other_account = register(client, "sam@example.com")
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
