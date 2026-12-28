"""Single API process. PostgreSQL holds the schedule, Redis holds audio checkpoints."""

import asyncio
import logging
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.settings import settings
from app.models.entities import (
    Appointment,
    Consultation,
    ConsultationEvaluation,
    ConsultationStatus,
    DoctorProfile,
    DraftRun,
    Role,
    TranscriptSegment,
    User,
)
from app.services import drafting, evaluation
from app.services.audio import stream_key
from app.services.consultations import check_doctor, latest_decisions
from app.services.health import Dependencies
from app.services.llm import OpenAIProvider
from app.services.transcripts import channel

logger = logging.getLogger("mediscribe")


def interval_seconds() -> int:
    return (
        settings.draft_demo_interval_seconds
        if settings.draft_demo_mode
        else settings.draft_interval_seconds
    )


def due(words: int, previous: int, attempts: int, elapsed: float) -> bool:
    demo = settings.draft_demo_mode
    minimum = settings.draft_demo_min_words if demo else settings.draft_min_words
    return (
        attempts < settings.draft_max_intermediate
        and words - previous >= minimum
        and elapsed >= interval_seconds()
    )


async def drained(redis: Redis, room: UUID) -> bool:
    """Wait for the worker's durable cursor, including its final VAD flush."""
    try:
        async with asyncio.timeout(settings.draft_flush_seconds):
            targets = {}
            for role in (Role.DOCTOR, Role.PATIENT):
                key = stream_key(room, role)
                last = await redis.xrevrange(key, count=1)
                if last:
                    targets[key + ":done"] = last[0][0]
            while targets and await redis.mget(list(targets)) != list(targets.values()):
                await asyncio.sleep(0.2)
            return len(targets) == 2 and not await redis.exists(channel(room) + ":gap")
    except (TimeoutError, RedisError):
        return False


async def finish(deps: Dependencies, room: UUID, user_id: UUID, run_id: UUID) -> None:
    async with deps.sessions() as db:
        run = await db.get(DraftRun, run_id)
        decisions = await latest_decisions(db, room)
        if len(decisions) != 2 or not all(decisions.values()):
            run.state = "no_consent"
            run.incomplete = True
            run.finished_at = datetime.now(UTC)
            await db.commit()
            return
        incomplete = run.incomplete
        await db.commit()
        complete = await drained(deps.redis, room)
        count = await db.scalar(
            select(func.count())
            .select_from(TranscriptSegment)
            .where(TranscriptSegment.consultation_id == room)
        )
        await db.execute(
            update(DraftRun)
            .where(DraftRun.id == run_id)
            .values(incomplete=incomplete or not complete or not count, revision=count)
        )
        # Persist the revision before drafting so a restart cannot lose this job.
        try:
            async with db.begin_nested():
                await evaluation.enqueue(db, room, count, incomplete or not complete)
        except Exception as exc:  # noqa: BLE001 - keep documentation independent
            logger.warning("Evaluation queue unavailable (%s)", type(exc).__name__)
        await db.commit()
        try:
            user = await db.get(User, user_id)
            await drafting.draft(
                db,
                user,
                room,
                None,
                OpenAIProvider(deps.redis),
                deps.redis,
                kind="final",
                final_id=run_id,
            )
        finally:
            await db.rollback()
            await db.execute(
                update(DraftRun)
                .where(DraftRun.id == run_id, DraftRun.state == "queued")
                .values(
                    state="failed" if count else "empty", finished_at=datetime.now(UTC)
                )
            )
            await db.commit()


async def process(
    deps: Dependencies,
    room: UUID,
    user_id: UUID,
    final_id: UUID | None,
    *,
    insufficient: dict[UUID, int] | None = None,
) -> None:
    try:
        if final_id:
            await finish(deps, room, user_id, final_id)
            return
        async with deps.sessions() as db:
            runs = (
                await db.execute(
                    select(
                        DraftRun.started_at,
                        DraftRun.kind,
                        DraftRun.words,
                        DraftRun.state,
                    )
                    .where(DraftRun.consultation_id == room)
                    .order_by(DraftRun.started_at.desc())
                )
            ).all()
            elapsed = (
                (datetime.now(UTC) - runs[0].started_at).total_seconds()
                if runs
                else float("inf")
            )
            attempts = sum(r.kind == "intermediate" for r in runs)
            if (
                attempts >= settings.draft_max_intermediate
                or elapsed < interval_seconds()
            ):
                return
            rows = (
                await db.scalars(
                    select(TranscriptSegment.text).where(
                        TranscriptSegment.consultation_id == room
                    )
                )
            ).all()
            words = drafting.word_count(rows)
            previous = next((r.words for r in runs if r.state != "stale"), 0)
            if due(words, previous, attempts, elapsed):
                await drafting.draft(
                    db,
                    await db.get(User, user_id),
                    room,
                    None,
                    OpenAIProvider(deps.redis),
                    deps.redis,
                    kind="intermediate",
                )
            elif insufficient is not None:
                # The append-only revision is sufficient. Never cache the speech itself.
                insufficient[room] = len(rows)
    except HTTPException:
        return
    except Exception as exc:  # noqa: BLE001 - isolate jobs without logging clinical data
        logger.warning("Draft job unavailable (%s)", type(exc).__name__)


async def scheduler(deps: Dependencies) -> None:
    tasks: dict[UUID, asyncio.Task] = {}
    quality: asyncio.Task | None = None
    insufficient: dict[UUID, int] = {}
    revision = (
        select(func.count())
        .select_from(TranscriptSegment)
        .where(TranscriptSegment.consultation_id == Consultation.id)
        .scalar_subquery()
    )
    try:
        recovering = True
        while True:
            try:
                if recovering:
                    async with deps.sessions.begin() as db:
                        await db.execute(
                            update(DraftRun)
                            .where(DraftRun.state == "processing")
                            .values(state="failed", finished_at=datetime.now(UTC))
                        )
                        await db.execute(
                            update(ConsultationEvaluation)
                            .where(
                                ConsultationEvaluation.evaluation_status == "PROCESSING"
                            )
                            .values(evaluation_status="FAILED")
                        )
                    recovering = False
                async with deps.sessions() as db:
                    query = (
                        select(
                            Consultation.id,
                            DoctorProfile.user_id,
                            DraftRun.id,
                            revision,
                        )
                        .join_from(
                            Consultation,
                            Appointment,
                            Appointment.id == Consultation.appointment_id,
                        )
                        .join(Appointment.doctor)
                        .outerjoin(
                            DraftRun,
                            (DraftRun.consultation_id == Consultation.id)
                            & (DraftRun.state == "queued"),
                        )
                        .where(
                            or_(
                                DraftRun.id.is_not(None),
                                Consultation.status == ConsultationStatus.IN_PROGRESS,
                            )
                        )
                    )
                    candidates = (await db.execute(query)).all()
                active = {row[0] for row in candidates}
                for closed in insufficient.keys() - active:
                    del insufficient[closed]
                for room, user_id, final_id, count in candidates:
                    if not final_id and count == insufficient.get(room, 0):
                        continue
                    if room not in tasks and room not in drafting.busy:
                        task = asyncio.create_task(
                            process(
                                deps, room, user_id, final_id, insufficient=insufficient
                            )
                        )
                        tasks[room] = task
                        task.add_done_callback(lambda _, key=room: tasks.pop(key, None))
                if quality is None or quality.done():
                    if quality is not None and (error := quality.exception()):
                        logger.warning(
                            "Evaluation scheduler unavailable (%s)",
                            type(error).__name__,
                        )
                    quality = asyncio.create_task(evaluation.evaluate_next(deps))
            except Exception as exc:  # noqa: BLE001 - isolate jobs without logging clinical data
                logger.warning("Draft scheduling paused (%s)", type(exc).__name__)
            await asyncio.sleep(3)
    finally:
        if quality is not None:
            quality.cancel()
            await asyncio.gather(quality, return_exceptions=True)
        for task in tasks.values():
            task.cancel()
        await asyncio.gather(*tasks.values(), return_exceptions=True)


async def status(db: AsyncSession, user: User, room: UUID) -> dict:
    await check_doctor(db, user, room)
    # At most two rows: latest success and latest non-success.
    completed = DraftRun.state == "completed"
    runs = (
        await db.scalars(
            select(DraftRun)
            .where(DraftRun.consultation_id == room)
            .distinct(completed)
            .order_by(completed, DraftRun.started_at.desc())
        )
    ).all()
    latest = next((r for r in runs if r.state == "completed"), None)
    last = max(runs, key=lambda run: run.started_at, default=None)
    return {
        "state": last.state if last else "idle",
        "revision": last.revision if last else 0,
        "incomplete": bool(last and last.incomplete),
        "updated": latest.finished_at if latest else None,
        "changes": latest.changes if latest else [],
        "skipped_fields": last.skipped_fields if last else [],
        "version": latest.document_version if latest else 0,
    }
