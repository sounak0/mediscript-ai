from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.entities import DocumentStatus


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ClinicalField(StrictModel):
    value: str = Field(default="", pattern=r"^[^\x00]*$")
    state: Literal["PRESENT", "MISSING", "DENIED", "UNCERTAIN"] = "PRESENT"
    source: Literal["MANUAL", "AI"] = "MANUAL"
    transcript_segment_ids: list[UUID] = Field(default_factory=list)
    review_status: Literal["UNREVIEWED", "REVIEWED"] = "UNREVIEWED"
    locked: bool = Field(default=True, strict=True)
    verification_warning: str | None = Field(
        default=None, max_length=500, pattern=r"^[^\x00]*$"
    )

    @model_validator(mode="after")
    def check_state(self) -> Self:
        if self.state == "PRESENT" and not self.value.strip():
            raise ValueError("Enter a value or mark it missing")
        if self.state in ("MISSING", "DENIED") and self.value:
            raise ValueError("Missing and denied fields cannot carry a value")
        return self


class ClinicalContent(StrictModel):
    complaint: ClinicalField | None = None
    diagnosis: ClinicalField | None = None
    prescription: ClinicalField | None = None
    follow_up: ClinicalField | None = None
    other_rx: ClinicalField | None = None
    comments: ClinicalField | None = None
    outcome: ClinicalField | None = None


class CreateDocument(StrictModel):
    content: ClinicalContent


class UpdateDocument(CreateDocument):
    version: int = Field(ge=1, le=2147483646, strict=True)


class DocumentView(BaseModel):
    id: UUID
    consultation_id: UUID
    content: ClinicalContent
    original_notes: str | None = None
    status: DocumentStatus
    version: int
    created_at: datetime
    updated_at: datetime
    approved_at: datetime | None = None
    approved_by: UUID | None = None


class ReviewAction(StrictModel):
    version: int = Field(ge=1, strict=True)
    action: Literal["verify", "resolve", "reject", "snapshot"]
    path: str | None = Field(default=None, max_length=96)


class Approval(StrictModel):
    version: int = Field(ge=1, strict=True)
    confirmed: bool = Field(strict=True)
    verified_fields: set[str] = Field(default_factory=set)


class SummaryField(StrictModel):
    value: str
    state: str


class PatientSummary(StrictModel):
    approved_at: datetime
    content: dict[str, SummaryField]


class HistoryItem(StrictModel):
    consultation_id: UUID
    patient_name: str
    doctor_name: str
    started_at: datetime
    duration_seconds: int
    status: DocumentStatus | None


class HistoryPage(StrictModel):
    items: list[HistoryItem]
    total: int
    page: int
    page_size: int
