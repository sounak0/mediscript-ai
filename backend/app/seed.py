"""Run explicitly against a development database with python -m app.seed."""

import asyncio
from datetime import UTC, date, datetime, time, timedelta
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.settings import settings
from app.models.entities import (
    Appointment,
    Consultation,
    DoctorProfile,
    PatientProfile,
    Role,
    Status,
    User,
)
from app.services.auth import DEMO_ADMIN, hasher

NAMES = (
    "Asha Rao",
    "Ravi Sen",
    "Noor Ali",
    "Ira Shah",
    "Sahil Das",
    "Tara Roy",
    "Nina Jain",
    "Kabir Mehta",
    "Mira Kapoor",
    "Dev Patel",
    "Sara Paul",
    "Rohan Bose",
    "Anika Lal",
    "Kiran Singh",
    "Neha Jain",
    "Arjun Rao",
    "Riya Kumar",
    "Sam Thomas",
    "Nikhil Roy",
    "Leela Shah",
)


async def seed_admin(db: AsyncSession, password: str) -> None:
    if settings.app_env != "development":
        raise RuntimeError("Development only")
    if not await db.scalar(select(User.id).where(User.email == DEMO_ADMIN)):
        db.add(
            User(
                email=DEMO_ADMIN,
                full_name="Demo Administrator",
                role=Role.ADMIN,
                can_review=True,
                password_hash=await asyncio.to_thread(hasher.hash, password),
            )
        )


async def seed(db: AsyncSession, password: str) -> None:
    if settings.app_env != "development":
        raise RuntimeError("Development only")
    today = datetime.now(settings.app_timezone).date()
    booked = set(await db.scalars(select(Consultation.appointment_id)))
    await seed_admin(db, password)
    for i, name in enumerate(("Dr Maya Sen", "Dr Ishan Roy", *NAMES)):
        doctor = i < 2
        alias = f"doctor{i + 1}" if doctor else f"patient{i - 1:02}"
        email = f"{alias}@example.test"
        uid = uuid5(NAMESPACE_URL, email)
        profile_id = uuid5(uid, "profile")
        user = await db.get(User, uid)
        if not user:
            user = User(
                id=uid,
                email=email,
                full_name=name,
                role=Role.DOCTOR if doctor else Role.PATIENT,
                password_hash=await asyncio.to_thread(hasher.hash, password),
            )
            db.add(user)
        if doctor:
            await db.merge(
                DoctorProfile(
                    id=profile_id,
                    user_id=uid,
                    specialization=("General Medicine", "Dermatology")[i],
                    qualification="MD",
                    registration_number=f"DEMO-{i + 1}",
                    experience_years=10 + i,
                )
            )
            continue
        n = i - 2
        await db.merge(
            PatientProfile(
                id=profile_id,
                user_id=uid,
                date_of_birth=date(1980 + n, 1, 12),
                gender="Unspecified",
                blood_group=("A+", "B+", "O+")[n % 3],
                phone=f"00000000{n:02}",
            )
        )
        if uuid5(uid, "visit") in booked:
            continue
        primary = n < 18
        day = today + timedelta(days=max(0, n - 14) if primary else 0)
        start = datetime.combine(day, time(9), settings.app_timezone) + timedelta(
            minutes=20 * (n % 15)
        )
        start = start.astimezone(UTC)
        doctor_uid = uuid5(NAMESPACE_URL, f"doctor{1 if primary else 2}@example.test")
        await db.merge(
            Appointment(
                id=uuid5(uid, "visit"),
                doctor_id=uuid5(doctor_uid, "profile"),
                patient_id=profile_id,
                scheduled_start=start,
                scheduled_end=start + timedelta(minutes=10),
                reason_for_visit=("Routine checkup", "Follow-up", "Headache")[n % 3],
                status=Status.COMPLETED
                if n < 5
                else Status.WAITING
                if n < 8
                else Status.SCHEDULED,
            )
        )


async def main() -> None:
    if not settings.demo_password or settings.app_env != "development":
        raise SystemExit("Requires development mode and DEMO_PASSWORD")
    engine = create_async_engine(settings.database_url, hide_parameters=True)
    try:
        async with AsyncSession(engine) as db, db.begin():
            await seed(db, settings.demo_password.get_secret_value())
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
