"""Opt-in real-provider smoke test. Run from backend with uv run python -m app.check_autofill."""

import asyncio
import re
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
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
from app.services import documents, drafting
from app.services.health import Dependencies
from app.services.llm import OpenAIProvider

# Alternate doctor and patient turns, starting with the doctor.
TURNS = (
    "What problems are you experiencing?",
    "I have fever, headache and dry cough for four days.",
    "How high was your temperature?",
    "101.8 degrees Fahrenheit.",
    "Any existing medical conditions?",
    "I have diabetes for five years and take metformin 500 mg twice daily.",
    "Any allergies?",
    "I am allergic to penicillin.",
    "What are your recent vital signs?",
    "Blood pressure is 120/80, SpO2 is 98 percent and pulse rate is 86.",
    (
        "My provisional diagnosis is a viral upper respiratory tract infection. "
        "I am requesting a complete blood count and CRP test. Follow up after three days."
    ),
)


def verify(content: dict) -> None:
    fields = documents.fields(content)
    expected = {
        "complaint": ["fever", "headache", "dry cough", "four days"],
        "diagnosis": ["provisional", "viral upper respiratory tract infection"],
        "comments": [
            "diabetes",
            "five years",
            "metformin",
            "500 mg",
            "twice daily",
            "penicillin",
            "101.8",
            "120/80",
            "98",
            "86",
        ],
        "other_rx": ["complete blood count", "crp"],
        "follow_up": ["three days"],
    }
    issues = [
        key
        for key, terms in expected.items()
        if any(
            term
            not in re.sub(
                r"(?<=\d)mg\b", " mg", fields.get(key, {}).get("value", "").lower()
            )
            for term in terms
        )
    ]
    if fields.keys() != expected.keys() or any(
        item["source"] != "AI" or not item["transcript_segment_ids"]
        for item in fields.values()
    ):
        issues.append("unexpected fields or missing evidence")
    if issues:
        raise SystemExit("Unexpected extraction: " + ", ".join(issues))
    print("Five supported narratives matched. No new prescription or inferred outcome.")


async def check(deps: Dependencies) -> None:
    async with (
        deps.engine.begin() as connection,
        AsyncSession(
            connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        ) as db,
    ):
        doctor = await db.scalar(
            select(DoctorProfile)
            .options(joinedload(DoctorProfile.user))
            .where(DoctorProfile.user.has(email="doctor1@example.test"))
        )
        patient = await db.scalar(
            select(PatientProfile)
            .options(joinedload(PatientProfile.user))
            .where(PatientProfile.user.has(email="patient01@example.test"))
        )
        if not doctor or not patient:
            raise SystemExit("Seed the development database first.")
        users = [doctor.user, patient.user]
        if [user.role for user in users] != [Role.DOCTOR, Role.PATIENT]:
            raise SystemExit("Unexpected seed roles.")
        end = datetime.now(UTC)
        start = end - timedelta(seconds=len(TURNS) * 6)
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
                reason_for_visit="Synthetic AI autofill test",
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
        for index, text in enumerate(TURNS):
            user = users[index % 2]
            db.add(
                TranscriptSegment(
                    consultation_id=room.id,
                    participant_id=user.id,
                    speaker_role=user.role,
                    text=text,
                    start_time_ms=index * 6000,
                    end_time_ms=(index + 1) * 6000,
                    sequence_number=index // 2 + 1,
                )
            )
        await db.flush()
        view = await drafting.draft(
            db,
            users[0],
            room.id,
            None,
            OpenAIProvider(deps.redis),
            deps.redis,
            kind="final",
        )
        saved = await documents.retrieve(db, users[0], room.id)
        if not saved or saved.content != view.content.model_dump(
            mode="json", exclude_none=True
        ):
            raise SystemExit("Draft changed during persistence.")
        verify(saved.content)
    print(f"Open as doctor1@example.test: {settings.origin}/review/{room.id}")


async def main() -> None:
    if settings.app_env != "development":
        raise SystemExit("Development only.")
    deps = Dependencies(settings)
    try:
        await check(deps)
    except HTTPException as exc:
        raise SystemExit(f"Draft failed ({exc.status_code}): {exc.detail}") from None
    finally:
        await deps.close()


if __name__ == "__main__":
    asyncio.run(main())
