"""Quality review of finalized, consented, append-only transcripts."""

import json
import logging
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement

from app.core.settings import settings
from app.models.entities import (
    Appointment,
    Consultation,
    ConsultationStatus,
    DoctorProfile,
    DraftRun,
    EvaluationReview,
    PatientProfile,
    Role,
    TranscriptSegment,
    User,
)
from app.models.entities import ConsultationEvaluation as Evaluation
from app.schemas.admin import Filters
from app.services import admin, tracing, transcripts
from app.services.appointments import SIMULATED
from app.services.consultations import latest_decisions
from app.services.evaluation_prompt import (
    DEMO_VERSION,
    VERSION,
    WEIGHTS,
    Assessment,
    Parameter,
)
from app.services.health import Dependencies
from app.services.llm import OpenAIProvider

logger = logging.getLogger("mediscribe")

GAP_WARNING = (
    "Audio may be missing or unclear. Only available transcript evidence was assessed."
)


def conversation(rows: list[TranscriptSegment]) -> str:
    return json.dumps(
        [
            {"id": f"seg{i}", "speaker": row.speaker_role, "text": row.text}
            for i, row in enumerate(rows)
        ],
        ensure_ascii=False,
    )


def supported(parameter: Parameter, refs: dict[str, TranscriptSegment]) -> bool:
    if not parameter.evidence or not parameter.improvement.strip():
        return False
    for item in parameter.evidence:
        if not item.segment_ids or not item.explanation.strip():
            return False
        if any(key not in refs for key in item.segment_ids):
            return False
        if item.omission:
            if (
                len(set(item.segment_ids)) < 2
                or not item.missing.strip()
                or not item.relevance.strip()
            ):
                return False
        else:
            item.missing = item.relevance = ""
    return any(
        refs[key].speaker_role == Role.DOCTOR
        for item in parameter.evidence
        for key in item.segment_ids
    )


def score(
    raw: str,
    rows: list[TranscriptSegment],
    *,
    incomplete: bool = False,
    rejected_fields: set[str] | None = None,
) -> tuple[float | None, dict]:
    assessment = Assessment.model_validate_json(raw)
    if tracing.capture():
        tracing.parsed(assessment.model_dump())
    parameters = assessment.parameters
    if (
        len(parameters) != len(WEIGHTS)
        or {p.name for p in parameters} != WEIGHTS.keys()
    ):
        raise ValueError("Expected each parameter exactly once")
    refs = {f"seg{i}": row for i, row in enumerate(rows)}
    weighted = weight = assessed = potential = 0
    rejected = False
    for p in parameters:
        if p.status != "APPLICABLE" and not p.reason.strip():
            raise ValueError("Missing rationale")
        if p.status != "APPLICABLE":
            p.score = None
            p.evidence = []
        elif (
            not p.reason.strip()
            or p.score is None
            or not 0 <= p.score <= 10
            or not supported(p, refs)
        ):
            p.status = "INSUFFICIENT_EVIDENCE"
            p.score = None
            p.reason = (
                "Rating withheld because supporting evidence could not be verified."
            )
            p.evidence = []
            p.improvement = ""
            if rejected_fields is not None:
                rejected_fields.add(p.name)
            rejected = True
        else:
            for item in p.evidence:
                item.segment_ids = [str(refs[key].id) for key in item.segment_ids]
            weighted += WEIGHTS[p.name] * p.score
            weight += WEIGHTS[p.name]
            assessed += 1
        potential += p.status != "NOT_APPLICABLE"
    if rejected:
        # Free-text summaries cannot be linked reliably to the rejected dimensions.
        assessment.strengths = []
        assessment.improvement_areas = []
        assessment.summary = (
            "Some ratings were withheld. Review the verified references."
        )
    coverage = assessed / potential if potential else 0
    if incomplete:
        assessment.review_flags.insert(0, GAP_WARNING)
        assessment.summary = GAP_WARNING + " " + assessment.summary
    details = assessment.model_dump()
    details.update(
        coverage=coverage, assessed=assessed, potentially_applicable=potential
    )
    return (round(weighted / weight, 2) if coverage >= 0.7 else None), details


async def enqueue(
    db: AsyncSession, room: UUID, revision: int, incomplete: bool
) -> None:
    await db.execute(
        insert(Evaluation)
        .values(
            consultation_id=room,
            transcript_revision=revision,
            prompt_version=VERSION,
            model_name=settings.llm_model,
            evaluation_status="INSUFFICIENT_EVIDENCE" if revision < 2 else "QUEUED",
            evaluation_details=(
                {"coverage": 0, "summary": "Transcript requires both speakers."}
                if revision < 2
                else {"audio_gap": True}
                if incomplete
                else {}
            ),
        )
        .on_conflict_do_nothing(constraint="uq_evaluation_revision")
    )


def revision(room: UUID | ColumnElement) -> ColumnElement:
    return (
        select(func.count())
        .select_from(TranscriptSegment)
        .where(TranscriptSegment.consultation_id == room)
        .scalar_subquery()
    )


async def evaluate_next(deps: Dependencies) -> None:
    """Claim one job. Release the connection before calling the provider."""
    async with deps.sessions() as db:
        job = await db.scalar(
            select(Evaluation)
            .where(
                Evaluation.evaluation_status == "QUEUED",
                # Give the final draft first use of the shared provider budget.
                ~select(DraftRun.id)
                .where(
                    DraftRun.consultation_id == Evaluation.consultation_id,
                    DraftRun.kind == "final",
                    DraftRun.state.in_(("queued", "processing")),
                )
                .exists(),
                Evaluation.prompt_version == VERSION,
            )
            .order_by(Evaluation.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return
        room = job.consultation_id
        job_id = job.id
        expected = job.transcript_revision
        incomplete = bool(job.evaluation_details.get("audio_gap"))
        job.evaluation_status = "PROCESSING"
        job.model_name = settings.llm_model
        await db.commit()
        try:
            consent = await latest_decisions(db, room)
            participants = (
                await db.execute(
                    select(DoctorProfile.user_id, PatientProfile.user_id)
                    .select_from(Appointment)
                    .join(Appointment.doctor)
                    .join(Appointment.patient)
                    .join(Appointment.consultation)
                    .where(
                        Consultation.id == room,
                        Consultation.status == ConsultationStatus.ENDED,
                    )
                )
            ).one_or_none()
            if not participants or not all(consent.get(uid) for uid in participants):
                raise ValueError("Unavailable consultation")
            rows = await transcripts.segments(db, room)
            if not rows or len(rows) != expected:
                raise ValueError("Stale transcript")
            doctor, patient = participants
            speakers = {
                row.speaker_role
                for row in rows
                if row.text.lower().replace("[unclear]", "").strip(" .!?")
            }
            if speakers != {Role.DOCTOR, Role.PATIENT} or {
                (row.speaker_role, row.participant_id) for row in rows
            } != {
                (Role.DOCTOR, doctor),
                (Role.PATIENT, patient),
            }:
                job.evaluation_status = "INSUFFICIENT_EVIDENCE"
                job.evaluation_details = {
                    "coverage": 0,
                    "summary": "Incomplete participant evidence.",
                }
                await db.commit()
                return
            for row in rows:
                db.expunge(row)  # Keep the snapshot across commit.
            await db.commit()
            rejected: set[str] = set()
            with tracing.observe(
                "doctor-quality-evaluation",
                room=room,
                rejected=rejected,
                revision=expected,
            ):
                incomplete = incomplete or any(
                    "[unclear]" in row.text.lower() for row in rows
                )
                raw = await OpenAIProvider(deps.redis).evaluate(
                    conversation(rows), incomplete=incomplete
                )
                with tracing.observe(
                    "validate-doctor-quality", rejected=rejected
                ) as validation:
                    overall, details = score(
                        raw, rows, incomplete=incomplete, rejected_fields=rejected
                    )
                    tracing.validated(
                        validation, {"overall_score": overall, "details": details}
                    )
                if await db.scalar(select(revision(room))) != len(rows):
                    raise ValueError("Transcript changed")
                job.overall_score = overall
                job.evaluation_details = details
                job.evaluation_status = "COMPLETED"
                await db.commit()
        except Exception as exc:  # noqa: BLE001 - never log provider bodies or transcript data
            logger.warning("Evaluation failed (%s)", type(exc).__name__)
            await db.rollback()
            await db.execute(
                update(Evaluation)
                .where(Evaluation.id == job_id)
                .values(evaluation_status="FAILED")
            )
            await db.commit()


async def retry(db: AsyncSession, room: UUID) -> None:
    job = await db.scalar(
        update(Evaluation)
        .where(
            Evaluation.consultation_id == room,
            Evaluation.prompt_version == VERSION,
            Evaluation.transcript_revision == revision(room),
            Evaluation.evaluation_status == "FAILED",
        )
        .values(evaluation_status="QUEUED")
        .returning(Evaluation.id)
    )
    if not job:
        raise HTTPException(409, "No failed evaluation for this revision")
    await db.commit()


def current_version() -> ColumnElement[bool]:
    return (
        (Evaluation.model_name == SIMULATED)
        & (Evaluation.prompt_version == DEMO_VERSION)
    ) | ((Evaluation.model_name != SIMULATED) & (Evaluation.prompt_version == VERSION))


async def report(db: AsyncSession, room: UUID) -> dict:
    visit = admin.visits(Filters(), True, include_demo=True).subquery().c
    result = (
        await db.execute(
            select(
                Evaluation,
                visit.doctor,
                visit.patient,
                visit.doctor_id,
                visit.patient_id,
            )
            .join_from(
                Evaluation, visit.id.table, visit.id == Evaluation.consultation_id
            )
            .where(
                Evaluation.consultation_id == room,
                current_version(),
                Evaluation.transcript_revision == revision(room),
            )
        )
    ).one_or_none()
    if not result:
        raise HTTPException(404, "No evaluation available")
    job, doctor, patient, doctor_id, patient_id = result
    if job.model_name == SIMULATED and settings.app_env != "development":
        raise HTTPException(404, "No evaluation available")
    reviews = await admin.rows(
        db,
        select(
            EvaluationReview.action,
            EvaluationReview.comment,
            EvaluationReview.created_at,
            User.full_name.label("reviewer"),
        )
        .join(User, User.id == EvaluationReview.reviewer_id)
        .where(EvaluationReview.evaluation_id == job.id)
        .order_by(EvaluationReview.created_at, EvaluationReview.id),
    )
    details = job.evaluation_details.copy()
    ids = {
        UUID(key)
        for p in details.get("parameters", [])
        for item in p["evidence"]
        for key in item["segment_ids"]
    }
    evidence = {}
    context = {}
    order = []
    turns = await transcripts.segments(db, room) if ids else []
    for index, row in enumerate(turns):
        cited = row.id in ids
        if not cited and not any(
            turn.id in ids for turn in turns[max(0, index - 1) : index + 2]
        ):
            order.append(None)
            continue
        order.append(str(row.id))
        target = evidence if cited else context
        target[str(row.id)] = {
            "speaker": row.speaker_role,
            "text": row.text,
            "start_time_ms": row.start_time_ms,
            "end_time_ms": row.end_time_ms,
        }
    return {
        "id": job.id,
        "consultation_id": room,
        "simulated": job.model_name == SIMULATED,
        "reviews": reviews,
        "doctor": {"id": doctor_id, "name": doctor},
        "patient": {"id": patient_id, "name": patient},
        "evaluation_status": job.evaluation_status,
        "overall_score": job.overall_score,
        "evaluation_details": details,
        "segments": evidence,
        "context": context,
        "turn_order": order,
        "model_name": job.model_name,
        "prompt_version": job.prompt_version,
        "transcript_revision": job.transcript_revision,
    }
