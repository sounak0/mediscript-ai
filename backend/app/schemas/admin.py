from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.models.entities import ConsultationStatus


class Filters(BaseModel):
    start: date | None = Field(None, ge=date(2, 1, 1), lt=date(9999, 1, 1))
    end: date | None = Field(None, ge=date(2, 1, 1), lt=date(9999, 1, 1))
    doctor_id: UUID | None = None
    specialization: str | None = Field(None, max_length=200, pattern=r"^[^\x00]*$")

    @model_validator(mode="after")
    def ordered(self) -> "Filters":
        if self.start and self.end and self.start > self.end:
            raise ValueError("Invalid date range")
        return self


class PagedFilters(Filters):
    page: int = Field(1, ge=1, le=10000000)
    page_size: int = Field(10, ge=1, le=100)
    search: str = Field("", max_length=150, pattern=r"^[^\x00]*$")
    sort: str | None = None
    descending: bool = False


class Listing(PagedFilters):
    patient_id: UUID | None = None
    status: ConsultationStatus | None = None


class QualityFilters(PagedFilters):
    metric: Literal["evaluated", "coverage", "flags", "pending"] | None = None
    simulated: bool = False
    doctor_min: float | None = Field(None, ge=0, le=10)
    doctor_max: float | None = Field(None, ge=0, le=10)
    minimum: float | None = Field(None, ge=0, le=10)
    maximum: float | None = Field(None, ge=0, le=10)
    review: Literal["open", "completed", "unflagged"] | None = None
    parameter: str | None = None
    day: date | None = None
    band: (
        Literal["Excellent", "Good", "Needs improvement", "Priority review", "Unrated"]
        | None
    ) = None

    @model_validator(mode="after")
    def scores(self) -> "QualityFilters":
        if (
            self.doctor_min is not None
            and self.doctor_max is not None
            and self.doctor_min > self.doctor_max
        ):
            raise ValueError("Invalid doctor score range")
        if (
            self.minimum is not None
            and self.maximum is not None
            and self.minimum > self.maximum
        ):
            raise ValueError("Invalid score range")
        return self


class ReviewDecision(BaseModel):
    evaluation_id: UUID
    action: Literal["FLAG", "COMMENT", "CONFIRM", "DISPUTE", "COMPLETE"]
    comment: str = Field("", max_length=2000, pattern=r"^[^\x00]*$")

    @model_validator(mode="after")
    def validate_comment(self) -> "ReviewDecision":
        self.comment = self.comment.strip()
        if self.action == "COMMENT" and not self.comment:
            raise ValueError("Comment required")
        return self
