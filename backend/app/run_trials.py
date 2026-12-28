"""Synthetic transcript trials. Run from backend with uv run python -m app.run_trials."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.core.settings import settings
from app.models.entities import (
    Appointment,
    Consultation,
    ConsultationConsent,
    ConsultationStatus,
    DoctorProfile,
    PatientProfile,
    Role,
    Status,
    TranscriptSegment,
)
from app.services import documents, drafting, evaluation
from app.services.health import Dependencies
from app.services.llm import OpenAIProvider


async def run_case(deps: Dependencies, i: int, case: str) -> None:
    header, *turns = case.splitlines()
    minutes, reason = header.split("|")
    async with deps.sessions() as db:
        doctor = await db.scalar(
            select(DoctorProfile)
            .options(joinedload(DoctorProfile.user))
            .where(DoctorProfile.user.has(email=f"doctor{i % 2 + 1}@example.test"))
        )
        patient = await db.scalar(
            select(PatientProfile)
            .options(joinedload(PatientProfile.user))
            .where(PatientProfile.user.has(email=f"patient{i + 1:02}@example.test"))
        )
        if not doctor or not patient:
            raise SystemExit("Seed the development database first.")
        users = [doctor.user, patient.user]
        if [user.role for user in users] != [Role.DOCTOR, Role.PATIENT]:
            raise SystemExit("Unexpected seed roles.")
        end = datetime.now(UTC) - timedelta(minutes=15 * i)
        start = end - timedelta(minutes=int(minutes))
        room = Consultation(
            started_at=start, ended_at=end, status=ConsultationStatus.ENDED
        )
        db.add(
            Appointment(
                doctor_id=doctor.id,
                patient_id=patient.id,
                consultation=room,
                scheduled_start=start,
                scheduled_end=end,
                status=Status.UNDER_REVIEW,
                reason_for_visit=f"Synthetic | {reason}",
            )
        )
        await db.flush()
        for user in users:
            db.add(
                ConsultationConsent(
                    consultation_id=room.id,
                    user_id=user.id,
                    granted=True,
                    recorded_at=start,
                )
            )
        step = int(minutes) * 60000 // len(turns)
        for index, text in enumerate(turns):
            user = users[index % 2]
            db.add(
                TranscriptSegment(
                    consultation_id=room.id,
                    participant_id=user.id,
                    speaker_role=user.role,
                    text=text,
                    start_time_ms=index * step,
                    end_time_ms=(index + 1) * step,
                    sequence_number=index // 2 + 1,
                )
            )
        await db.flush()
        await db.commit()
        try:
            view = await drafting.draft(
                db,
                users[0],
                room.id,
                None,
                OpenAIProvider(deps.redis),
                deps.redis,
                kind="final",
            )
        finally:
            # Share the provider budget with the quality scheduler.
            await asyncio.sleep(30)
            async with deps.sessions() as queue:
                await evaluation.enqueue(queue, room.id, len(turns), False)
                await queue.commit()
        saved = await documents.retrieve(db, users[0], room.id)
        if not saved or saved.content != view.content.model_dump(
            mode="json", exclude_none=True
        ):
            raise SystemExit("Draft changed during persistence.")
        print(i + 1, list(documents.fields(saved.content)))


async def main() -> None:
    if settings.app_env != "development" or settings.postgres_db != "mediscribe_trials":
        raise SystemExit("Use the separate development trial database.")
    deps = Dependencies(settings)
    try:
        async with deps.sessions() as db:
            if await db.scalar(select(Appointment.id).limit(1)):
                raise SystemExit("Trials require an empty appointment list.")
        cases = (
            Path(__file__)
            .with_name("trial_cases.txt")
            .read_text()
            .strip()
            .split("\n\n")
        )
        for i, case in enumerate(cases):
            if i:
                await asyncio.sleep(35)
            try:
                await run_case(deps, i, case)
            except HTTPException as exc:
                print(i + 1, exc.status_code, exc.detail)
    finally:
        await deps.close()


if __name__ == "__main__":
    asyncio.run(main())
