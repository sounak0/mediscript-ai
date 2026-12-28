from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager

from app.models.entities import (
    Appointment,
    Consultation,
    ConsultationConsent,
    ConsultationStatus,
    Role,
    Status,
    User,
)
from app.schemas.api import Room, Visit
from app.services.appointments import assigned


async def room_visit(
    db: AsyncSession,
    user: User,
    room_id: UUID,
    *,
    write: bool = False,
    ended: bool = False,
) -> Appointment:
    query = (
        assigned(user).join(Appointment.consultation).where(Consultation.id == room_id)
    )
    if write:
        # Serialize leave, start and consent on the same row as join.
        query = query.with_for_update(of=Appointment)
    visit = await db.scalar(query.options(contains_eager(Appointment.consultation)))
    if not visit:
        raise HTTPException(404, "Consultation not found")
    if write and not ended and visit.status not in (Status.WAITING, Status.IN_PROGRESS):
        raise HTTPException(409, "Consultation is not active")
    return visit


async def latest_decisions(db: AsyncSession, room_id: UUID) -> dict[UUID, bool]:
    event = ConsultationConsent
    latest = await db.execute(
        select(event.user_id, event.granted)
        .where(event.consultation_id == room_id)
        .distinct(event.user_id)
        .order_by(event.user_id, event.recorded_at.desc(), event.id.desc())
    )
    return dict(latest.tuples().all())


async def snapshot(db: AsyncSession, visit: Appointment, user: User) -> Room:
    room = visit.consultation
    decisions = await latest_decisions(db, room.id)
    return Room(
        id=room.id,
        started_at=room.started_at,
        ended_at=room.ended_at,
        status=room.status,
        appointment=Visit.model_validate(visit, from_attributes=True),
        my_consent=decisions.get(user.id),
        both_consented=visit.status in (Status.WAITING, Status.IN_PROGRESS)
        and room.status != ConsultationStatus.ENDED
        and all(
            decisions.get(uid) for uid in (visit.doctor.user.id, visit.patient.user.id)
        ),
    )


async def join(db: AsyncSession, user: User, appointment_id: UUID) -> Room:
    if user.role != Role.PATIENT:
        raise HTTPException(403, "Only patients can join the waiting room")
    visit = await db.scalar(
        assigned(user)
        .where(Appointment.id == appointment_id)
        .with_for_update(of=Appointment)
    )
    if not visit:
        raise HTTPException(404, "Appointment not found")
    if visit.status not in (Status.SCHEDULED, Status.WAITING):
        raise HTTPException(409, "Appointment is not available for check-in")
    # Read after acquiring the lock so a concurrent first join is visible.
    await db.refresh(visit, ["consultation"])
    if not visit.consultation:
        visit.consultation = Consultation()
    elif visit.consultation.status != ConsultationStatus.WAITING:
        raise HTTPException(409, "Waiting room closed")
    visit.status = Status.WAITING
    await db.flush()
    result = await snapshot(db, visit, user)
    await db.commit()
    return result


async def leave(db: AsyncSession, user: User, room_id: UUID) -> None:
    if user.role != Role.PATIENT:
        raise HTTPException(403, "Only patients can leave the waiting room")
    visit = await room_visit(db, user, room_id, write=True)
    if (
        visit.status != Status.WAITING
        or visit.consultation.status != ConsultationStatus.WAITING
    ):
        raise HTTPException(409, "Waiting room closed")
    granted = (await latest_decisions(db, room_id)).get(user.id)
    visit.status = Status.SCHEDULED
    if granted:
        db.add(
            ConsultationConsent(consultation_id=room_id, user_id=user.id, granted=False)
        )
    await db.commit()


async def start(db: AsyncSession, user: User, room_id: UUID) -> Room:
    if user.role != Role.DOCTOR:
        raise HTTPException(403, "Only doctors can start consultations")
    visit = await room_visit(db, user, room_id, write=True)
    room = visit.consultation
    if visit.status != Status.WAITING or room.status != ConsultationStatus.WAITING:
        raise HTTPException(409, "Patient must be waiting")
    visit.status = Status.IN_PROGRESS
    room.status = ConsultationStatus.IN_PROGRESS
    room.started_at = datetime.now(UTC)
    result = await snapshot(db, visit, user)
    await db.commit()
    return result


async def consent(db: AsyncSession, user: User, room_id: UUID, granted: bool) -> Room:
    visit = await room_visit(db, user, room_id, write=True)
    if visit.consultation.status == ConsultationStatus.ENDED:
        raise HTTPException(409, "Consultation ended")
    db.add(
        ConsultationConsent(consultation_id=room_id, user_id=user.id, granted=granted)
    )
    result = await snapshot(db, visit, user)
    return result


async def end(
    db: AsyncSession, user: User, room_id: UUID, *, new_appointment: bool = False
) -> Room:
    if user.role != Role.DOCTOR:
        raise HTTPException(403, "Only doctors can end consultations")
    visit = await room_visit(db, user, room_id, write=True)
    room = visit.consultation
    if (
        visit.status != Status.IN_PROGRESS
        or room.status != ConsultationStatus.IN_PROGRESS
    ):
        raise HTTPException(409, "Consultation is not in progress")
    room.ended_at = datetime.now(UTC)
    room.status = ConsultationStatus.ENDED
    visit.status = Status.UNDER_REVIEW
    if new_appointment:
        # The patient checks in normally. No consent, notes or clinical history carry over.
        db.add(
            Appointment(
                doctor_id=visit.doctor_id,
                patient_id=visit.patient_id,
                scheduled_start=room.ended_at,
                scheduled_end=room.ended_at
                + (visit.scheduled_end - visit.scheduled_start),
                reason_for_visit="New consultation",
                status=Status.SCHEDULED,
            )
        )
    result = await snapshot(db, visit, user)
    return result


async def check_doctor(db: AsyncSession, user: User, room: UUID) -> ConsultationStatus:
    if user.role != Role.DOCTOR:
        raise HTTPException(403, "Doctor access required")
    status = await db.scalar(
        assigned(user)
        .with_only_columns(Consultation.status, maintain_column_froms=True)
        .join(Appointment.consultation)
        .where(Consultation.id == room)
    )
    if status is None:
        raise HTTPException(404, "Consultation not found")
    return status
