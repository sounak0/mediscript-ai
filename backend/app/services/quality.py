"""Reviewer-only aggregates and their contributing consultations."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Date, Float, Select, case, cast, distinct, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement

from app.core.settings import settings
from app.models.entities import Consultation, ConsultationStatus, EvaluationReview, User
from app.models.entities import ConsultationEvaluation as Evaluation
from app.schemas.admin import QualityFilters, ReviewDecision
from app.services import admin, evaluation
from app.services.evaluation_prompt import WEIGHTS


async def decide(
    db: AsyncSession, user: User, room: UUID, body: ReviewDecision
) -> None:
    job = await db.scalar(
        select(Evaluation)
        .where(
            Evaluation.id == body.evaluation_id,
            Evaluation.consultation_id == room,
            evaluation.current_version(),
            Evaluation.transcript_revision == evaluation.revision(room),
            Evaluation.evaluation_status.in_(["COMPLETED", "INSUFFICIENT_EVIDENCE"]),
        )
        .with_for_update()
    )
    if not job or (
        job.model_name == evaluation.SIMULATED and settings.app_env != "development"
    ):
        raise HTTPException(409, "Evaluation unavailable or changed")
    db.add(EvaluationReview(reviewer_id=user.id, **body.model_dump()))
    await admin.audit(db, user, "quality_review", [{"id": room}])


def cohort(filters: QualityFilters) -> Select:
    if filters.simulated and settings.app_env != "development":
        raise HTTPException(403, "Development only")
    latest = (
        select(EvaluationReview.action)
        .where(
            EvaluationReview.evaluation_id == Evaluation.id,
            EvaluationReview.action != "COMMENT",
        )
        .order_by(EvaluationReview.created_at.desc())
        .limit(1)
        .scalar_subquery()
    )
    score = case(
        (Evaluation.evaluation_status == "COMPLETED", Evaluation.overall_score)
    )
    day = cast(func.timezone(str(settings.app_timezone), Consultation.started_at), Date)
    flags = func.jsonb_array_length(Evaluation.evaluation_details["review_flags"]) > 0
    review = case(
        (latest == "COMPLETE", "completed"),
        (latest.is_not(None) | flags | (score < 6), "open"),
        else_="unflagged",
    )
    band = case(
        (score >= 9, "Excellent"),
        (score >= 7, "Good"),
        (score >= 6, "Needs improvement"),
        (score.is_not(None), "Priority review"),
        else_="Unrated",
    )
    query = (
        admin.visits(filters, False, include_demo=filters.simulated)
        .where(Consultation.status == ConsultationStatus.ENDED)
        .outerjoin(
            Evaluation,
            (Evaluation.consultation_id == Consultation.id)
            & evaluation.current_version()
            & (Evaluation.transcript_revision == evaluation.revision(Consultation.id)),
        )
        .add_columns(
            Evaluation.id.label("evaluation_id"),
            Evaluation.evaluation_status.label("state"),
            Evaluation.evaluation_details.label("details"),
            score.label("score"),
            day.label("day"),
            review.label("review"),
            band.label("band"),
        )
        .where(
            Evaluation.model_name == evaluation.SIMULATED
            if filters.simulated
            else Evaluation.model_name.is_distinct_from(evaluation.SIMULATED)
        )
    )
    v = query.subquery()
    query = select(v)
    if filters.search.strip():
        query = query.where(
            v.c.doctor.icontains(filters.search.strip(), autoescape=True)
        )
    if filters.review:
        query = query.where(v.c.review == filters.review)
    return query


def range_filter(
    query: Select, score: ColumnElement, minimum: float | None, maximum: float | None
) -> Select:
    if minimum is not None:
        query = query.where(score >= minimum)
    if maximum is not None:
        query = query.where(score <= maximum)
    return query


def doctors(v) -> Select:
    return select(
        v.doctor_id.label("id"),
        v.doctor.label("name"),
        v.specialization,
        func.count().label("total"),
        func.count(v.score).label("evaluated"),
        func.avg(v.score).label("score"),
        func.avg(v.duration).label("duration"),
        (func.count(v.score) * 100.0 / func.count()).cast(Float).label("coverage"),
        func.count().filter(v.review == "open").label("flags"),
    ).group_by(v.doctor_id, v.doctor, v.specialization)


def parameters(v) -> Select:
    item = cast(
        func.jsonb_array_elements(v.details["parameters"]).column_valued(
            "dimension", joins_implicitly=True
        ),
        JSONB,
    )
    return (
        select(
            v.id,
            item["name"].astext.label("name"),
            cast(item["score"].astext, Float).label("score"),
            item["reason"].astext.label("reason"),
        )
        .select_from(v.id.table)
        .where(v.score.is_not(None), item["status"].astext == "APPLICABLE")
    )


async def averages(db: AsyncSession, doctor: UUID) -> dict:
    """Use the dashboard's current revision, score and applicability rules."""
    v = cohort(QualityFilters(doctor_id=doctor)).cte().c
    p = parameters(v).subquery().c
    values = await db.execute(select(p.name, func.avg(p.score)).group_by(p.name))
    overall, count = (
        await db.execute(select(func.avg(v.score), func.count(v.score)))
    ).one()
    return {
        "overall_score": overall,
        "consultations": count,
        "parameters": dict(values.all()),
    }


async def recurring(db: AsyncSession, v, key: str) -> list[dict]:
    phrase = func.jsonb_array_elements_text(v.details[key]).column_valued(
        "phrase", joins_implicitly=True
    )
    count = func.count(distinct(v.id))
    return await admin.rows(
        db,
        select(phrase, count.label("count"))
        .select_from(v.id.table)
        .where(v.score.is_not(None))
        .group_by(phrase)
        .having(count >= 2)
        .order_by(count.desc(), phrase)
        .limit(5),
    )


PENDING_STATES = ("QUEUED", "PROCESSING")


async def dashboard(db: AsyncSession, user: User, f: QualityFilters) -> dict:
    v = cohort(f).cte().c
    roster = doctors(v).subquery()
    selected = range_filter(select(roster), roster.c.score, f.minimum, f.maximum)
    if f.minimum is not None or f.maximum is not None:
        v = (
            select(v.id.table)
            .where(v.doctor_id.in_(selected.with_only_columns(roster.c.id)))
            .cte()
            .c
        )
    metrics = select(
        func.count().label("total"),
        func.count(v.score).label("evaluated"),
        func.avg(v.score).label("score"),
        func.count().filter(v.review == "open").label("flags"),
        func.count().filter(v.state.in_(PENDING_STATES)).label("pending"),
    )
    p = parameters(v).subquery().c
    dimensions = await admin.rows(
        db,
        select(
            p.name,
            func.avg(p.score).label("score"),
            func.count(p.score).label("count"),
            func.count().filter(p.score < 6).label("low"),
        ).group_by(p.name),
    )
    by_name = {row["name"]: row for row in dimensions}
    data = {
        "metrics": (await admin.rows(db, metrics))[0],
        "trend": await admin.rows(
            db,
            select(v.day.label("name"), func.avg(v.score).label("score"))
            .where(v.score.is_not(None))
            .group_by(v.day)
            .order_by(v.day),
        ),
        "parameters": [
            by_name.get(name, {"name": name, "score": None, "count": 0, "low": 0})
            for name in WEIGHTS
        ],
        "distribution": await admin.rows(
            db,
            select(v.band.label("name"), func.count().label("count")).group_by(v.band),
        ),
    }
    if f.doctor_id:
        data["strengths"] = await recurring(db, v, "strengths")
        data["improvements"] = await recurring(db, v, "improvement_areas")
        await admin.audit(db, user, "doctor_quality", [{"id": f.doctor_id}])
    else:
        data["doctors"] = await admin.page(db, selected, f, "name")
        data["comparison"] = await admin.rows(
            db,
            selected.where(roster.c.score.is_not(None))
            .order_by(roster.c.score.desc(), roster.c.id)
            .limit(10),
        )
    return data


async def contributions(db: AsyncSession, user: User, f: QualityFilters) -> dict:
    v = cohort(f).cte().c
    if f.doctor_min is not None or f.doctor_max is not None:
        roster = doctors(v).subquery()
        selected = range_filter(
            select(roster.c.id),
            roster.c.score,
            f.doctor_min,
            f.doctor_max,
        )
        v = select(v.id.table).where(v.doctor_id.in_(selected)).cte().c
    query = select(
        v.id, v.date, v.doctor, v.patient_id, v.review, v.evaluation_id, v.state
    )
    score = v.score
    if f.parameter:
        if f.parameter not in WEIGHTS:
            raise HTTPException(422, "Unknown parameter")
        p = parameters(v).subquery().c
        query = (
            query.join(p.id.table, p.id == v.id)
            .where(p.name == f.parameter)
            .add_columns(p.reason)
        )
        score = p.score
    if f.metric == "evaluated":
        query = query.where(v.score.is_not(None))
    elif f.metric == "flags":
        query = query.where(v.review == "open")
    elif f.metric == "pending":
        query = query.where(v.state.in_(PENDING_STATES))
    if f.day:
        query = query.where(v.day == f.day)
    if f.band:
        query = query.where(v.band == f.band)
    result = await admin.page(
        db,
        range_filter(query.add_columns(score), score, f.minimum, f.maximum),
        f,
        "score",
    )
    await admin.audit(db, user, "quality_consultations", result["items"])
    return result
