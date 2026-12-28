from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.settings import settings
from app.models.entities import (
    Appointment,
    Consultation,
    ConsultationEvaluation,
    DoctorProfile,
    PatientProfile,
    Role,
    Status,
    User,
)
from app.schemas.api import Page, Summary, VisitRow

SIMULATED = "simulated-demo"


def clinical_appointment() -> ColumnElement[bool]:
    # Quality fixtures share profiles but must never establish a care relationship.
    return ~Appointment.id.in_(
        select(Consultation.appointment_id)
        .join(
            ConsultationEvaluation,
            ConsultationEvaluation.consultation_id == Consultation.id,
        )
        .where(ConsultationEvaluation.model_name == SIMULATED)
        .correlate(None)
    )


def assigned(user: User, demographics: bool = False) -> Select[tuple[Appointment]]:
    if user.role not in (Role.DOCTOR, Role.PATIENT):
        raise HTTPException(403, "Participant access required")
    columns = [PatientProfile.id]
    if demographics:
        if user.role != Role.DOCTOR:
            raise HTTPException(403, "Doctor access required")
        columns.extend([PatientProfile.date_of_birth, PatientProfile.gender])
    owner = (
        Appointment.doctor.has(DoctorProfile.user_id == user.id)
        if user.role == Role.DOCTOR
        else Appointment.patient.has(PatientProfile.user_id == user.id)
    )
    return (
        select(Appointment)
        .where(owner, clinical_appointment())
        .options(
            joinedload(Appointment.doctor)
            .load_only(DoctorProfile.id, DoctorProfile.specialization)
            .joinedload(DoctorProfile.user)
            .load_only(User.full_name),
            joinedload(Appointment.patient)
            .load_only(*columns)
            .joinedload(PatientProfile.user)
            .load_only(User.full_name),
        )
    )


def filter_visits(
    query: Select, user: User, day: date | None, search: str | None, timestamp
) -> Select:
    if day:
        if day.year in (1, 9999):
            raise HTTPException(422, "Date outside supported range")
        start = datetime.combine(day, time.min, settings.app_timezone)
        query = query.where(
            timestamp >= start.astimezone(UTC),
            timestamp < (start + timedelta(days=1)).astimezone(UTC),
        )
    if search:
        if user.role != Role.DOCTOR:
            raise HTTPException(403, "Doctor access required")
        query = query.where(
            Appointment.patient.has(
                PatientProfile.user.has(
                    User.full_name.icontains(search.strip(), autoescape=True)
                )
            )
        )
    return query


async def appointments(
    db: AsyncSession,
    user: User,
    day: date | None,
    status: Status | None,
    search: str | None,
    page: int,
    page_size: int,
    demographics: bool,
    active_only: bool,
) -> Page:
    query = assigned(user, demographics)
    today = datetime.now(settings.app_timezone).date()
    if active_only:
        midnight = datetime.combine(today, time.min, settings.app_timezone)
        query = query.where(
            Appointment.status.in_([Status.WAITING, Status.IN_PROGRESS])
            | (
                (Appointment.status == Status.SCHEDULED)
                & (Appointment.scheduled_start >= midnight)
            )
        )
    query = filter_visits(query, user, day, search, Appointment.scheduled_start)
    if status:
        query = query.where(Appointment.status == status)
    rows = await db.execute(
        query.add_columns(func.count().over())
        .options(joinedload(Appointment.consultation).load_only(Consultation.id))
        .order_by(Appointment.scheduled_start, Appointment.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    total = 0
    items = []
    for row, total in rows:
        item = VisitRow.model_validate(row, from_attributes=True)
        if row.consultation and row.status in (
            Status.WAITING,
            Status.IN_PROGRESS,
            Status.UNDER_REVIEW,
            Status.COMPLETED,
        ):
            item.consultation_id = row.consultation.id
        if demographics:
            dob = row.patient.date_of_birth
            item.age = (
                today.year
                - dob.year
                - ((today.month, today.day) < (dob.month, dob.day))
            )
            item.gender = row.patient.gender
        items.append(item)
    # An out-of-range page has no row to carry the window count.
    if not items and page > 1:
        total = await db.scalar(select(func.count()).select_from(query.subquery()))
    return Page(
        items=items,
        total=total or 0,
        page=page,
        page_size=page_size,
    )


async def appointment(
    db: AsyncSession, user: User, appointment_id: UUID
) -> Appointment:
    row = await db.scalar(assigned(user).where(Appointment.id == appointment_id))
    if row is None:
        raise HTTPException(404, "Appointment not found")
    return row


async def patient(db: AsyncSession, user: User, patient_id: UUID) -> PatientProfile:
    query = (
        select(PatientProfile)
        .where(PatientProfile.id == patient_id)
        .options(joinedload(PatientProfile.user).load_only(User.full_name))
    )
    if user.role == Role.DOCTOR:
        query = query.where(
            assigned(user).where(Appointment.patient_id == patient_id).exists()
        )
    else:
        query = query.where(PatientProfile.user_id == user.id)
    row = await db.scalar(query)
    if row is None:
        raise HTTPException(404, "Patient not found")
    return row


async def summary(db: AsyncSession, user: User) -> Summary:
    if user.role != Role.DOCTOR:
        raise HTTPException(403, "Doctor access required")
    zone = settings.app_timezone
    today = datetime.now(zone).date()
    start = datetime.combine(today, time.min, zone)
    tomorrow = start + timedelta(days=1)
    current = Appointment.scheduled_start < tomorrow
    query = (
        select(
            DoctorProfile.specialization,
            func.count().filter(current).label("total"),
            func.count()
            .filter(current, Appointment.status == Status.WAITING)
            .label("waiting"),
            func.count()
            .filter(current, Appointment.status == Status.COMPLETED)
            .label("completed"),
            func.count()
            .filter(
                Appointment.scheduled_start >= tomorrow,
                Appointment.status == Status.SCHEDULED,
            )
            .label("upcoming"),
        )
        .outerjoin(
            Appointment,
            (Appointment.doctor_id == DoctorProfile.id)
            & (Appointment.scheduled_start >= start)
            & clinical_appointment(),
        )
        .where(DoctorProfile.user_id == user.id)
        .group_by(DoctorProfile.id)
    )
    result = (await db.execute(query)).mappings().one_or_none()
    if result is None:
        raise HTTPException(404, "Doctor profile not found")
    return Summary(today=today, timezone=zone.key, **result)
