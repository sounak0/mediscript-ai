from datetime import date, datetime
from uuid import UUID

from pydantic import AliasPath, BaseModel, Field, SecretStr, StrictBool

from app.models.entities import ConsultationStatus, Role, Status


class Login(BaseModel):
    email: str = Field(min_length=1, max_length=254, pattern=r"^[^\x00]+$")
    password: SecretStr = Field(min_length=1, max_length=256)


class Account(BaseModel):
    id: UUID
    email: str
    full_name: str
    role: Role


class Person(BaseModel):
    id: UUID
    full_name: str = Field(validation_alias=AliasPath("user", "full_name"))


class Doctor(Person):
    specialization: str


class Patient(Person):
    date_of_birth: date
    gender: str
    blood_group: str
    phone: str


class Visit(BaseModel):
    id: UUID
    doctor: Doctor
    patient: Person
    scheduled_start: datetime
    scheduled_end: datetime
    reason_for_visit: str
    status: Status


class VisitRow(Visit):
    consultation_id: UUID | None = None
    age: int | None = None
    gender: str | None = None


class Summary(BaseModel):
    today: date
    timezone: str
    specialization: str
    total: int
    waiting: int
    completed: int
    upcoming: int


class Page(BaseModel):
    items: list[VisitRow]
    total: int
    page: int
    page_size: int


class ConsentDecision(BaseModel):
    granted: StrictBool


class Room(BaseModel):
    started_at: datetime | None
    ended_at: datetime | None
    id: UUID
    status: ConsultationStatus
    appointment: Visit
    my_consent: bool | None
    both_consented: bool


class Segment(BaseModel):
    id: UUID
    speaker_role: Role
    start_time_ms: int
    end_time_ms: int
    sequence_number: int
    text: str
