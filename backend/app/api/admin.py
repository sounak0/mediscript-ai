from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import DB, CurrentUser, check_csrf
from app.models.entities import Role, User
from app.schemas.admin import Filters, Listing, QualityFilters, ReviewDecision
from app.services import admin, evaluation
from app.services import quality as performance


def require_admin(user: CurrentUser) -> User:
    if user.role != Role.ADMIN:
        raise HTTPException(403, "Admin access required")
    return user


Admin = Annotated[User, Depends(require_admin)]
router = APIRouter(
    prefix="/api/admin", tags=["Admin"], dependencies=[Depends(check_csrf)]
)


@router.post("/options")
async def options(db: DB, user: Admin) -> dict:
    return await admin.options(db, user)


@router.post("/overview")
async def overview(db: DB, user: Admin, filters: Filters) -> dict:
    return await admin.overview(db, user, filters)


def require_reviewer(user: Admin) -> User:
    if not user.can_review:
        raise HTTPException(403, "Clinical review permission required")
    return user


Reviewer = Annotated[User, Depends(require_reviewer)]


@router.post("/consultations/{room}")
async def detail(room: UUID, db: DB, user: Reviewer) -> dict:
    return await admin.detail(db, user, room)


@router.post("/consultations/{room}/evaluation")
async def quality(room: UUID, db: DB, user: Reviewer) -> dict:
    result = await evaluation.report(db, room)
    await admin.audit(db, user, "evaluation", [{"id": room}])
    return result


@router.post("/consultations/{room}/evaluation/retry", status_code=202)
async def retry(room: UUID, db: DB, user: Reviewer) -> dict:
    await evaluation.retry(db, room)
    return {"evaluation_status": "QUEUED"}


@router.post("/doctors/{doctor}/evaluation")
async def doctor_quality(doctor: UUID, db: DB, user: Reviewer) -> dict:
    return await performance.averages(db, doctor)


@router.post("/{section}")
async def listing(
    section: Literal["consultations", "doctors", "patients"],
    db: DB,
    user: Admin,
    filters: Listing,
) -> dict:
    return await admin.listing(db, user, section, filters)


@router.post("/quality/dashboard")
async def dashboard(db: DB, user: Reviewer, filters: QualityFilters) -> dict:
    return await performance.dashboard(db, user, filters)


@router.post("/quality/consultations")
async def contributions(db: DB, user: Reviewer, filters: QualityFilters) -> dict:
    return await performance.contributions(db, user, filters)


@router.post("/consultations/{room}/evaluation/review", status_code=204)
async def review(room: UUID, db: DB, user: Reviewer, body: ReviewDecision) -> None:
    await performance.decide(db, user, room, body)
