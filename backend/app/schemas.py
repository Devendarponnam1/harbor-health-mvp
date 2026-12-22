from datetime import datetime

import phonenumbers
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RegistrationStartRequest(BaseModel):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=10, max_length=128)
    confirm_password: str = Field(min_length=10, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if "@" not in normalized or "." not in normalized.rsplit("@", 1)[-1]:
            raise ValueError("Enter a valid email address")
        return normalized

    @field_validator("first_name", "last_name")
    @classmethod
    def normalize_names(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if not normalized:
            raise ValueError("Name is required")
        return normalized

    @field_validator("phone_e164")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        try:
            parsed = phonenumbers.parse(value.strip(), None)
        except phonenumbers.NumberParseException as exc:
            raise ValueError("Enter a valid international mobile number with country code") from exc
        if not phonenumbers.is_valid_number(parsed) or phonenumbers.number_type(parsed) not in (
            phonenumbers.PhoneNumberType.MOBILE,
            phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE,
        ):
            raise ValueError("Enter a valid mobile number for the selected country")
        return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)

    phone_e164: str = Field(min_length=8, max_length=20)

    @model_validator(mode="after")
    def passwords_match(self):
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class RegistrationResendRequest(BaseModel):
    challenge_id: str = Field(min_length=36, max_length=36)


class RegistrationVerifyRequest(RegistrationResendRequest):
    code: str = Field(pattern=r"^\d{6}$")


class RegistrationChallengeView(BaseModel):
    challenge_id: str
    expires_in: int
    resend_after: int
    destination: str


class LoginRequest(BaseModel):
    email: str
    password: str


class UserView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    first_name: str | None = None
    last_name: str | None = None
    phone_e164: str | None = None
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
