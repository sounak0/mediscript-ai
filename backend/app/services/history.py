from datetime import date
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager, joinedload

from app.models.entities import (
    Appointment,
    ClinicalDocument,
    Consultation,
    ConsultationStatus,
    DoctorProfile,
    DocumentStatus,
    PatientProfile,
    Role,
    Status,
    User,
)
from app.schemas.documents import HistoryItem, HistoryPage, PatientSummary
from app.services.appointments import assigned, filter_visits
from app.services.documents import fields
from app.services.legacy_notes import narrative


def ended_visits(user: User):
    return (
        assigned(user)
        .join(Appointment.consultation)
        .options(contains_eager(Appointment.consultation))
        .outerjoin(
            ClinicalDocument, ClinicalDocument.consultation_id == Consultation.id
        )
        .where(Consultation.status == ConsultationStatus.ENDED)
    )


def approved_visits(user: User):
    return ended_visits(user).where(
        Appointment.status == Status.COMPLETED,
        ClinicalDocument.status == DocumentStatus.APPROVED,
        ClinicalDocument.approved_at.is_not(None),
    )


async def list_history(
    db: AsyncSession,
    user: User,
    day: date | None,
    search: str | None,
    page: int,
    page_size: int,
) -> HistoryPage:
    query = approved_visits(user) if user.role == Role.PATIENT else ended_visits(user)
    query = filter_visits(query, user, day, search, Consultation.started_at)
    rows = (
        await db.execute(
            query.add_columns(ClinicalDocument.status, func.count().over())
            .order_by(Consultation.started_at.desc(), Consultation.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    total = rows[0][-1] if rows else 0
    if page > 1 and not rows:
        total = await db.scalar(select(func.count()).select_from(query.subquery()))
    return HistoryPage(
        page=page,
        page_size=page_size,
        total=total,
        items=[
            HistoryItem(
                consultation_id=visit.consultation.id,
                patient_name=visit.patient.user.full_name,
                doctor_name=visit.doctor.user.full_name,
                started_at=visit.consultation.started_at,
                duration_seconds=int(
                    (
                        visit.consultation.ended_at - visit.consultation.started_at
                    ).total_seconds()
                ),
                status=status,
            )
            for visit, status, _ in rows
        ],
    )


async def approved_record(
    db: AsyncSession, user: User, room: UUID
) -> tuple[Appointment, PatientSummary]:
    row = (
        await db.execute(
            approved_visits(user)
            .where(Consultation.id == room)
            .add_columns(ClinicalDocument)
            .options(
                joinedload(Appointment.doctor).load_only(
                    DoctorProfile.qualification, DoctorProfile.registration_number
                ),
                joinedload(Appointment.patient).load_only(
                    PatientProfile.date_of_birth,
                    PatientProfile.gender,
                    PatientProfile.blood_group,
                ),
            )
        )
    ).one_or_none()
    if not row:
        raise HTTPException(404, "Summary unavailable")
    visit, doc = row
    return visit, public_summary(doc)


def public_summary(doc: ClinicalDocument) -> PatientSummary:
    public = {
        name: {"value": item["value"], "state": item["state"]}
        for name, item in fields(narrative(doc.content)).items()
        if item["state"] != "MISSING"
    }
    return PatientSummary(approved_at=doc.approved_at, content=public)
