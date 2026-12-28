"""Optional development fixtures. Never modify an existing consultation."""

import asyncio
import json
from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.settings import settings
from app.models.entities import (
    Appointment,
    Consultation,
    ConsultationEvaluation,
    ConsultationStatus,
    DoctorProfile,
    PatientProfile,
    Role,
    Status,
    TranscriptSegment,
)
from app.services.evaluation import SIMULATED, score
from app.services.evaluation_prompt import DEMO_VERSION, WEIGHTS


def example(low: bool, missing: bool, base: int) -> tuple[list[str], dict]:
    turns = [
        "Hello, what would you like to discuss today?",
        "I have a sore throat. I'm worried about missing work.",
        "That's not important. Just answer my questions."
        if low
        else "I understand why missing work worries you. Let's discuss that.",
        "It started yesterday.",
        "How severe is it? Any other symptoms?",
        "Mild, with a runny nose.",
        "Any medical conditions, medicines or allergies?",
        "None.",
        "A cold is one possibility given the runny nose. We cannot be certain on a call.",
        "What should I do?",
        "Rest and drink fluids to stay comfortable.",
        "When should I get back in touch?",
        "Let's end here."
        if missing
        else "Check back in two days if it persists. Seek urgent help for breathing difficulty.",
        "Okay.",
        "Thank you for calling. Goodbye.",
    ]
    observations = [
        (
            [0, 2],
            "The doctor dismissed a work concern."
            if low
            else "The doctor invited discussion respectfully.",
        ),
        (
            [1, 2],
            "The doctor dismissed the patient's concern."
            if low
            else "The doctor acknowledged the patient's work concern.",
        ),
        ([3, 4, 5], "The doctor asked about severity and associated symptoms."),
        ([6, 7], "The doctor asked about current medicines and allergies."),
        ([8, 9, 10], "The doctor used plain language."),
        ([8], "The doctor explained uncertainty about the cause."),
        ([9, 10], "The doctor explained the purpose of rest and fluids."),
        (
            [11, 12, 14],
            "The patient asked when to return and the call ended without guidance."
            if missing
            else "The doctor gave return timing and safety instructions.",
        ),
        ([13, 14], "The doctor ended politely but did not check for questions."),
    ]
    params = []
    for i, (name, (indices, reason)) in enumerate(
        zip(WEIGHTS, observations, strict=True)
    ):
        omission = missing and name == "follow_up"
        mark = 3 if low and i < 2 or omission else 6 if i == 8 else base
        suggestion = (
            "Acknowledge the concern before continuing."
            if low and i < 2
            else "Explain when to call back."
            if omission
            else "Invite final questions."
            if i == 8
            else "Maintain this approach and check understanding."
        )
        params.append(
            {
                "name": name,
                "score": mark,
                "status": "APPLICABLE",
                "reason": reason,
                "improvement": suggestion,
                "evidence": [
                    {
                        "segment_ids": [f"seg{j}" for j in indices],
                        "explanation": reason,
                        "omission": omission,
                        "missing": "Return timing and safety instructions"
                        if omission
                        else "",
                        "relevance": "The patient explicitly requested follow-up guidance."
                        if omission
                        else "",
                    }
                ],
            }
        )
    return turns, {
        "parameters": params,
        "summary": "Simulated assessment for development.",
        "strengths": ["Explains uncertainty in plain language."],
        "improvement_areas": ["Invite final questions."],
        "review_flags": ["Review the response to the patient's concern."]
        if low
        else [],
    }


async def seed(db: AsyncSession) -> None:
    if settings.app_env != "development":
        raise RuntimeError("Development only")
    doctors = (
        await db.scalars(
            select(DoctorProfile)
            .where(DoctorProfile.registration_number.in_(["DEMO-1", "DEMO-2"]))
            .order_by(DoctorProfile.registration_number)
        )
    ).all()
    patients = (
        await db.scalars(select(PatientProfile).order_by(PatientProfile.id).limit(16))
    ).all()
    if len(doctors) != 2 or len(patients) < 16:
        raise RuntimeError("Run app.seed first")
    for i, patient in enumerate(patients):
        room = uuid5(NAMESPACE_URL, f"mediscribe/quality-demo/{i}")
        if await db.get(Consultation, room):
            continue
        doctor = doctors[int(i >= 12)]
        start = datetime.now(settings.app_timezone).replace(
            hour=9, minute=0, second=0, microsecond=0
        ) - timedelta(days=i + 1)
        end = start + timedelta(minutes=5 + i % 4)
        visit = Appointment(
            doctor_id=doctor.id,
            patient_id=patient.id,
            scheduled_start=start,
            scheduled_end=end,
            status=Status.COMPLETED,
            reason_for_visit="Simulated quality demo",
        )
        db.add(visit)
        await db.flush()
        db.add(
            Consultation(
                id=room,
                appointment_id=visit.id,
                status=ConsultationStatus.ENDED,
                started_at=start,
                ended_at=end,
            )
        )
        await db.flush()
        turns, data = example(i % 4 == 0, i % 5 == 0, [6, 8, 10, 7, 9][i % 5])
        rows = [
            TranscriptSegment(
                consultation_id=room,
                participant_id=patient.user_id if j % 2 else doctor.user_id,
                speaker_role=Role.PATIENT if j % 2 else Role.DOCTOR,
                start_time_ms=j * 18000,
                end_time_ms=j * 18000 + 6000,
                sequence_number=j + 1,
                text=text,
            )
            for j, text in enumerate(turns)
        ]
        db.add_all(rows)
        await db.flush()
        overall, details = score(json.dumps(data), rows)
        if i == 15:
            overall, details = (
                None,
                {"summary": "Simulated incomplete transcript.", "coverage": 0},
            )
        db.add(
            ConsultationEvaluation(
                consultation_id=room,
                transcript_revision=len(rows),
                model_name=SIMULATED,
                prompt_version=DEMO_VERSION,
                evaluation_status="COMPLETED"
                if overall is not None
                else "INSUFFICIENT_EVIDENCE",
                overall_score=overall,
                evaluation_details=details,
            )
        )


async def main() -> None:
    engine = create_async_engine(settings.database_url, hide_parameters=True)
    try:
        async with AsyncSession(engine) as db, db.begin():
            await seed(db)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
