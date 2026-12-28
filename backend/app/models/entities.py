from datetime import date, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Role(StrEnum):
    ADMIN = "ADMIN"
    DOCTOR = "DOCTOR"
    PATIENT = "PATIENT"


class Status(StrEnum):
    SCHEDULED = "SCHEDULED"
    WAITING = "WAITING"
    IN_PROGRESS = "IN_PROGRESS"
    UNDER_REVIEW = "UNDER_REVIEW"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(trim(email)) AND email <> ''"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str]
    full_name: Mapped[str] = mapped_column(String(150))
    role: Mapped[Role]
    is_active: Mapped[bool] = mapped_column(default=True)
    can_review: Mapped[bool] = mapped_column(default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class DoctorProfile(Base):
    __tablename__ = "doctor_profiles"
    __table_args__ = (CheckConstraint("experience_years >= 0"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    user: Mapped[User] = relationship()
    specialization: Mapped[str]
    qualification: Mapped[str]
    registration_number: Mapped[str] = mapped_column(unique=True)
    experience_years: Mapped[int]


class PatientProfile(Base):
    __tablename__ = "patient_profiles"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    user: Mapped[User] = relationship()
    date_of_birth: Mapped[date]
    gender: Mapped[str]
    blood_group: Mapped[str]
    phone: Mapped[str]


class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint("scheduled_end > scheduled_start"),
        Index("ix_appointment_doctor_start", "doctor_id", "scheduled_start"),
        Index("ix_appointment_patient_start", "patient_id", "scheduled_start"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    doctor_id: Mapped[UUID] = mapped_column(ForeignKey("doctor_profiles.id"))
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patient_profiles.id"))
    doctor: Mapped[DoctorProfile] = relationship()
    patient: Mapped[PatientProfile] = relationship()
    scheduled_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    scheduled_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason_for_visit: Mapped[str]
    status: Mapped[Status] = mapped_column(default=Status.SCHEDULED)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    consultation: Mapped["Consultation | None"] = relationship()


class ConsultationStatus(StrEnum):
    WAITING = "WAITING"
    IN_PROGRESS = "IN_PROGRESS"
    ENDED = "ENDED"


class Consultation(Base):
    __tablename__ = "consultations"
    __table_args__ = (
        CheckConstraint(
            "ended_at IS NULL OR (started_at IS NOT NULL AND ended_at >= started_at)"
        ),
        CheckConstraint("(status = 'WAITING') = (started_at IS NULL)"),
        CheckConstraint("(status = 'ENDED') = (ended_at IS NOT NULL)"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    appointment_id: Mapped[UUID] = mapped_column(
        ForeignKey("appointments.id"), unique=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[ConsultationStatus] = mapped_column(
        default=ConsultationStatus.WAITING
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ConsultationConsent(Base):
    __tablename__ = "consultation_consents"
    __table_args__ = (
        Index("ix_consent_latest", "consultation_id", "user_id", "recorded_at"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    consultation_id: Mapped[UUID] = mapped_column(ForeignKey("consultations.id"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    granted: Mapped[bool]
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class TranscriptSegment(Base):
    __tablename__ = "transcript_segments"
    __table_args__ = (
        UniqueConstraint("consultation_id", "participant_id", "sequence_number"),
        UniqueConstraint("consultation_id", "start_time_ms", "participant_id"),
        CheckConstraint("start_time_ms >= 0 AND end_time_ms > start_time_ms"),
        CheckConstraint("sequence_number > 0 AND trim(text) <> ''"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    consultation_id: Mapped[UUID] = mapped_column(ForeignKey("consultations.id"))
    participant_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    speaker_role: Mapped[Role]
    text: Mapped[str]
    start_time_ms: Mapped[int]
    end_time_ms: Mapped[int]
    sequence_number: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class DocumentStatus(StrEnum):
    DRAFT = "DRAFT"
    UNDER_REVIEW = "UNDER_REVIEW"
    APPROVED = "APPROVED"


class ClinicalDocument(Base):
    __tablename__ = "clinical_documents"
    __table_args__ = (
        CheckConstraint("version > 0"),
        CheckConstraint("jsonb_typeof(content) = 'object'"),
        CheckConstraint(
            "(status = 'APPROVED') = (approved_at IS NOT NULL) AND "
            "(status = 'APPROVED') = (approved_by IS NOT NULL)"
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    consultation_id: Mapped[UUID] = mapped_column(
        ForeignKey("consultations.id"), unique=True
    )
    content: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[DocumentStatus] = mapped_column(default=DocumentStatus.DRAFT)
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.clock_timestamp(),
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))


class DraftRun(Base):
    """One record per attempt. Transcript rows are immutable and append-only."""

    __tablename__ = "draft_runs"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    consultation_id: Mapped[UUID] = mapped_column(
        ForeignKey("consultations.id"), index=True
    )
    kind: Mapped[str]
    state: Mapped[str]
    revision: Mapped[int] = mapped_column(default=0)
    words: Mapped[int] = mapped_column(default=0)
    document_version: Mapped[int | None]
    incomplete: Mapped[bool] = mapped_column(default=False)
    changes: Mapped[list] = mapped_column(JSONB, default=list)
    skipped_fields: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ClinicalDocumentRevision(Base):
    __tablename__ = "clinical_document_revisions"
    __table_args__ = (UniqueConstraint("document_id", "version"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    document_id: Mapped[UUID] = mapped_column(ForeignKey("clinical_documents.id"))
    version: Mapped[int]
    content: Mapped[dict] = mapped_column(JSONB)
    changed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    change_type: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class AdminAccess(Base):
    __tablename__ = "admin_access"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    reviewer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str]
    record_id: Mapped[UUID]
    accessed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ConsultationEvaluation(Base):
    __tablename__ = "consultation_evaluations"
    __table_args__ = (
        UniqueConstraint(
            "consultation_id",
            "transcript_revision",
            "prompt_version",
            name="uq_evaluation_revision",
        ),
        CheckConstraint("overall_score BETWEEN 0 AND 10"),
        Index("ix_evaluation_queue", "evaluation_status", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    consultation_id: Mapped[UUID] = mapped_column(ForeignKey("consultations.id"))
    overall_score: Mapped[float | None]
    evaluation_details: Mapped[dict] = mapped_column(JSONB, default=dict)
    evaluation_status: Mapped[str]
    transcript_revision: Mapped[int]
    model_name: Mapped[str]
    prompt_version: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class EvaluationReview(Base):
    __tablename__ = "evaluation_reviews"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    evaluation_id: Mapped[UUID] = mapped_column(
        ForeignKey("consultation_evaluations.id"), index=True
    )
    reviewer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str]
    comment: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
