from datetime import datetime, time, timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import (
    Date,
    Float,
    Integer,
    Select,
    String,
    cast,
    distinct,
    func,
    or_,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.settings import settings
from app.models.entities import (
    AdminAccess,
    Appointment,
    ClinicalDocument,
    Consultation,
    ConsultationStatus,
    DoctorProfile,
    PatientProfile,
    Status,
    User,
)
from app.schemas.admin import Filters, Listing, PagedFilters
from app.schemas.api import Segment
from app.services import documents, transcripts
from app.services.appointments import clinical_appointment


async def rows(db: AsyncSession, query: Select) -> list[dict]:
    return [dict(row) for row in (await db.execute(query)).mappings()]


async def options(db: AsyncSession, user: User) -> dict:
    doctors = (
        select(DoctorProfile.id, User.full_name, DoctorProfile.specialization)
        .join(DoctorProfile.user)
        .order_by(User.full_name)
    )
    return {
        "doctors": await rows(db, doctors),
        "timezone": str(settings.app_timezone),
        "reviewer": user.can_review,
        "development": settings.app_env == "development",
    }


def visits(filters: Filters, reviewer: bool, *, include_demo: bool = False) -> Select:
    doctor, patient = aliased(User), aliased(User)
    stamp = func.coalesce(Consultation.started_at, Appointment.scheduled_start)
    duration = func.extract("epoch", Consultation.ended_at - Consultation.started_at)
    documentation = func.extract(
        "epoch", ClinicalDocument.approved_at - Consultation.ended_at
    )
    query = (
        select(
            Consultation.id,
            stamp.label("date"),
            Consultation.status,
            Appointment.status.label("appointment"),
            Appointment.patient_id,
            Appointment.doctor_id,
            doctor.full_name.label("doctor"),
            doctor.is_active.label("active"),
            DoctorProfile.specialization,
            cast(duration, Float).label("duration"),
            cast(documentation, Float).label("documentation"),
            ClinicalDocument.status.label("notes"),
        )
        .select_from(Appointment)
        .outerjoin(Appointment.consultation)
        .outerjoin(
            ClinicalDocument, ClinicalDocument.consultation_id == Consultation.id
        )
        .join(Appointment.doctor)
        .join(doctor, DoctorProfile.user)
    )
    if reviewer:
        query = (
            query.join(Appointment.patient)
            .join(patient, PatientProfile.user)
            .add_columns(
                patient.full_name.label("patient"),
                Appointment.reason_for_visit.label("reason"),
            )
        )
    if not include_demo:
        query = query.where(clinical_appointment())
    if filters.start:
        query = query.where(
            stamp >= datetime.combine(filters.start, time.min, settings.app_timezone)
        )
    if filters.end:
        query = query.where(
            stamp
            < datetime.combine(
                filters.end + timedelta(days=1), time.min, settings.app_timezone
            )
        )
    if filters.doctor_id:
        query = query.where(Appointment.doctor_id == filters.doctor_id)
    if filters.specialization:
        query = query.where(DoctorProfile.specialization == filters.specialization)
    return query


async def audit(db: AsyncSession, user: User, action: str, items: list[dict]) -> None:
    if user.can_review and items:
        db.add_all(
            AdminAccess(reviewer_id=user.id, action=action, record_id=item["id"])
            for item in items
        )
        await db.commit()


async def overview(db: AsyncSession, user: User, filters: Filters) -> dict:
    v = visits(filters, False).subquery().c
    metrics = select(
        func.count(v.id).label("total"),
        func.count().filter(v.status == ConsultationStatus.ENDED).label("completed"),
        func.count()
        .filter(v.status == ConsultationStatus.IN_PROGRESS)
        .label("ongoing"),
        func.count().filter(v.appointment == Status.CANCELLED).label("cancelled"),
        func.count(distinct(v.patient_id))
        .filter(v.appointment == Status.WAITING)
        .label("waiting"),
        func.count(distinct(v.doctor_id))
        .filter(v.id.is_not(None), v.active)
        .label("active"),
        func.count(distinct(v.patient_id)).filter(v.id.is_not(None)).label("unique"),
        func.avg(v.duration).label("duration"),
        func.avg(v.documentation).label("documentation"),
    )
    local = func.timezone(str(settings.app_timezone), v.date)
    day = cast(local, Date)
    hour = cast(func.extract("hour", local), Integer)
    volume = func.count(v.id).label("count")
    daily = (
        select(day.label("name"), volume, func.avg(v.duration).label("duration"))
        .where(v.id.is_not(None))
        .group_by(day)
        .order_by(day)
    )
    hours = (
        select(hour.label("name"), volume)
        .where(v.status != ConsultationStatus.WAITING)
        .group_by(hour)
        .order_by(hour)
    )
    doctors = (
        select(v.doctor.label("name"), volume)
        .where(v.id.is_not(None))
        .group_by(v.doctor_id, v.doctor)
        .order_by(volume.desc(), v.doctor)
    )
    statuses = (
        select(v.status.label("name"), volume)
        .where(v.id.is_not(None))
        .group_by(v.status)
        .order_by(v.status)
    )
    result = {
        "metrics": (await rows(db, metrics))[0],
        "daily": await rows(db, daily),
        "hours": await rows(db, hours),
        "doctors": await rows(db, doctors),
        "statuses": await rows(db, statuses),
    }
    recent = visits(filters, user.can_review).subquery().c
    result["recent"] = await rows(
        db,
        select(
            recent.id,
            recent.date,
            recent.doctor,
            recent.status,
            recent.duration,
            *([recent.patient] if user.can_review else []),
        )
        .where(recent.id.is_not(None))
        .order_by(recent.date.desc(), recent.id)
        .limit(5),
    )
    await audit(db, user, "recent", result["recent"])
    return result


def directory(section: str, filters: Listing, reviewer: bool) -> Select:
    v = visits(filters, False).subquery().c
    doctors = section == "doctors"
    profile = DoctorProfile if doctors else PatientProfile
    key = v.doctor_id if doctors else v.patient_id
    stats = (
        select(
            key.label("profile"),
            func.count(v.id).label("total"),
            func.avg(v.duration).label("duration"),
            func.avg(v.documentation).label("documentation"),
            func.max(v.date).label("last"),
        )
        .where(v.id.is_not(None))
        .group_by(key)
        .subquery()
        .c
    )
    query = (
        select(profile.id, func.coalesce(stats.total, 0).label("total"))
        .select_from(profile)
        .outerjoin(stats.profile.table, stats.profile == profile.id)
    )
    if doctors or reviewer:
        query = query.join(profile.user).add_columns(User.full_name.label("name"))
    if doctors:
        query = query.add_columns(
            profile.specialization,
            profile.qualification,
            profile.registration_number,
            profile.experience_years,
            stats.duration,
            stats.documentation,
        )
        if filters.doctor_id:
            query = query.where(profile.id == filters.doctor_id)
        if filters.specialization:
            query = query.where(profile.specialization == filters.specialization)
    else:
        query = query.add_columns(stats.last)
        if reviewer:
            query = query.add_columns(
                profile.gender,
                profile.date_of_birth,
                profile.phone,
                profile.blood_group,
            )
    if (
        filters.start
        or filters.end
        or (not doctors and (filters.specialization or filters.doctor_id))
    ):
        query = query.where(stats.total > 0)
    return query


async def listing(db: AsyncSession, user: User, section: str, filters: Listing) -> dict:
    rooms = section == "consultations"
    if rooms:
        query = visits(filters, user.can_review).where(Consultation.id.is_not(None))
        if filters.patient_id:
            query = query.where(Appointment.patient_id == filters.patient_id)
        if filters.status:
            query = query.where(Consultation.status == filters.status)
    else:
        query = directory(section, filters, user.can_review)
    source = query.subquery()
    query = select(source)
    if term := filters.search.strip():
        searchable = (
            "id",
            "name",
            "doctor",
            "patient",
            "reason",
            "specialization",
            "registration_number",
            "phone",
        )
        query = query.where(
            or_(
                *(
                    cast(source.c[k], String).icontains(term, autoescape=True)
                    for k in searchable
                    if k in source.c
                )
            )
        )
    default = "date" if rooms else "name" if "name" in source.c else "id"
    result = await page(db, query, filters, default, newest=rooms)
    if section != "doctors":
        await audit(db, user, section, result["items"])
    return result


async def page(
    db: AsyncSession,
    query: Select,
    filters: PagedFilters,
    default: str,
    *,
    newest: bool = False,
) -> dict:
    table = query.subquery()
    key = filters.sort or default
    if key not in table.c:
        raise HTTPException(422, "Invalid sort field")
    order = table.c[key]
    if filters.descending or (newest and not filters.sort):
        order = order.desc()
    items = await rows(
        db,
        select(table, func.count().over().label("_total"))
        .order_by(order.nulls_last(), table.c.id)
        .offset((filters.page - 1) * filters.page_size)
        .limit(filters.page_size),
    )
    total = 0
    for item in items:
        total = item.pop("_total")
    if not items and filters.page > 1:
        total = await db.scalar(select(func.count()).select_from(table))
    return {
        "items": items,
        "total": total,
        "page": filters.page,
        "page_size": filters.page_size,
    }


async def detail(db: AsyncSession, user: User, room: UUID) -> dict:
    query = (
        visits(Filters(), True, include_demo=settings.app_env == "development")
        .where(Consultation.id == room)
        .add_columns(
            DoctorProfile.qualification,
            PatientProfile.gender,
            PatientProfile.date_of_birth,
        )
    )
    result = await rows(db, query)
    if not result:
        raise HTTPException(404, "Consultation not found")
    doc = await db.scalar(
        select(ClinicalDocument).where(ClinicalDocument.consultation_id == room)
    )
    conversation = [
        Segment.model_validate(row, from_attributes=True)
        for row in await transcripts.segments(db, room)
    ]
    content = documents.view(doc).content if doc else {}
    await audit(db, user, "clinical_review", result)
    return dict(**result[0], segments=conversation, content=content)
