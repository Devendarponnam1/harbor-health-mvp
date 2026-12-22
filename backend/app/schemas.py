from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=10, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if "@" not in normalized or "." not in normalized.rsplit("@", 1)[-1]:
            raise ValueError("Enter a valid email address")
        return normalized


class LoginRequest(BaseModel):
    email: str
    password: str


class UserView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserView


class AppointmentCreate(BaseModel):
    clinician: str = Field(min_length=2, max_length=120)
    specialty: str = Field(min_length=2, max_length=120)
    starts_at: datetime
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("starts_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Appointment time must include a timezone")
        return value


class AppointmentView(AppointmentCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: str


class MedicalRecordCreate(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    category: str = Field(min_length=2, max_length=80)
    provider: str = Field(min_length=2, max_length=120)
    recorded_at: datetime
    summary: str = Field(min_length=2, max_length=5000)

    @field_validator("recorded_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Record date must include a timezone")
        return value


class MedicalRecordView(MedicalRecordCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int


class DashboardView(BaseModel):
    upcoming_appointments: list[AppointmentView]
    recent_records: list[MedicalRecordView]
    appointment_count: int
    record_count: int


class WellnessRequest(BaseModel):
    message: str = Field(min_length=2, max_length=2000)


class WellnessResponse(BaseModel):
    reply: str
    source: str
