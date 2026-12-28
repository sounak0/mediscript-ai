from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.dependencies import DB, CurrentUser
from app.models.entities import Appointment, PatientProfile, Status
from app.schemas.api import Page, Patient, Summary, Visit
from app.services import appointments as service

router = APIRouter(prefix="/api", tags=["Appointments"])


@router.get("/appointments", response_model_exclude_none=True)
async def listing(
    db: DB,
    user: CurrentUser,
    day: Annotated[date | None, Query(alias="date")] = None,
    status: Status | None = None,
    search: str | None = Query(
        None, min_length=1, max_length=150, pattern=r"^[^\x00]*[^\s\x00][^\x00]*$"
    ),
    demographics: bool = False,
    active_only: bool = False,
    page: int = Query(1, ge=1, le=1000000),
    page_size: int = Query(20, ge=1, le=100),
) -> Page:
    return await service.appointments(
        db, user, day, status, search, page, page_size, demographics, active_only
    )


@router.get("/appointments/summary")
async def summary(db: DB, user: CurrentUser) -> Summary:
    return await service.summary(db, user)


@router.get("/appointments/{appointment_id}", response_model=Visit)
async def detail(appointment_id: UUID, db: DB, user: CurrentUser) -> Appointment:
    return await service.appointment(db, user, appointment_id)


@router.get("/patients/{patient_id}", response_model=Patient)
async def profile(patient_id: UUID, db: DB, user: CurrentUser) -> PatientProfile:
    return await service.patient(db, user, patient_id)
