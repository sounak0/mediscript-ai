from copy import deepcopy
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import (
    Appointment,
    ClinicalDocument,
    ConsultationStatus,
    DocumentStatus,
    DraftRun,
    Role,
    Status,
    User,
)
from app.schemas.documents import (
    Approval,
    ClinicalContent,
    DocumentView,
    ReviewAction,
)
from app.services import documents
from app.services.consultations import room_visit
from app.services.legacy_notes import narrative

PRIORITY = {"diagnosis", "prescription", "follow_up", "other_rx", "comments", "outcome"}


async def editable(
    db: AsyncSession, user: User, room: UUID, version: int
) -> tuple[Appointment, ClinicalDocument]:
    if user.role != Role.DOCTOR:
        raise HTTPException(403, "Doctor access required")
    visit = await room_visit(db, user, room, write=True, ended=True)
    if (
        visit.consultation.status != ConsultationStatus.ENDED
        or visit.status != Status.UNDER_REVIEW
    ):
        raise HTTPException(409, "Appointment is not awaiting review")
    if await db.scalar(
        select(DraftRun.id).where(
            DraftRun.consultation_id == room,
            DraftRun.state.in_(["queued", "processing"]),
        )
    ):
        raise HTTPException(409, "Wait for drafting to finish")
    doc = await db.scalar(
        select(ClinicalDocument)
        .where(ClinicalDocument.consultation_id == room)
        .with_for_update()
    )
    if not doc or doc.version != version or doc.status == DocumentStatus.APPROVED:
        raise HTTPException(409, "Document changed or unavailable")
    return visit, doc


async def review(
    db: AsyncSession, user: User, room: UUID, action: ReviewAction
) -> DocumentView:
    _, doc = await editable(db, user, room, action.version)
    data = deepcopy(narrative(doc.content))
    snapshot = action.action == "snapshot"
    if not snapshot:
        item = documents.fields(data).get(action.path)
        if not item or item["state"] == "MISSING":
            raise HTTPException(422, "Select a populated field")
        if action.action == "reject":
            if item["source"] != "AI":
                raise HTTPException(422, "Only AI items can be rejected")
            item.update(
                value="",
                source="MANUAL",
                locked=True,
                state="MISSING",
                review_status="UNREVIEWED",
            )
            item.pop("verification_warning", None)
        else:
            if bool(item.get("verification_warning")) != (action.action == "resolve"):
                raise HTTPException(422, "Confirm the warning resolution explicitly")
            item.update(review_status="REVIEWED", locked=True)
        try:
            ClinicalContent.model_validate(documents.fields(data))
        except ValueError:
            raise HTTPException(
                422, "Check related fields before rejecting this value"
            ) from None
    return await documents.persist(
        db,
        room,
        data,
        doc.version,
        review=True,
        change_type="DOCTOR_REVIEW" if snapshot else None,
        actor=user.id,
    )


async def approve(
    db: AsyncSession, user: User, room: UUID, action: Approval
) -> DocumentView:
    visit, doc = await editable(db, user, room, action.version)
    if not action.confirmed:
        raise HTTPException(422, "Explicit confirmation required")
    data = deepcopy(narrative(doc.content))
    for path, item in documents.fields(data).items():
        if item["review_status"] == "REVIEWED":
            continue
        if item.get("verification_warning"):
            raise HTTPException(422, "Resolve warnings individually")
        if path in PRIORITY and item["state"] != "MISSING":
            if path not in action.verified_fields:
                raise HTTPException(422, "Explicitly verify safety-critical fields")
            item.update(review_status="REVIEWED", locked=True)
    doc.content = data
    doc.status = DocumentStatus.APPROVED
    doc.approved_at = datetime.now(UTC)
    doc.approved_by = user.id
    doc.version += 1
    visit.status = Status.COMPLETED
    documents.record(db, doc, "APPROVAL", user.id)
    await db.flush()
    await db.refresh(doc)
    result = documents.view(doc)
    await db.commit()
    return result
