from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.api.dependencies import DB, CurrentUser, check_csrf
from app.models.entities import DraftRun, Role
from app.schemas.api import ConsentDecision, Room, Segment
from app.schemas.documents import (
    Approval,
    CreateDocument,
    DocumentView,
    HistoryPage,
    PatientSummary,
    ReviewAction,
    UpdateDocument,
)
from app.services import consultations as service
from app.services import documents, drafting, pdf, progressive, review
from app.services import history as records
from app.services.audio import purge
from app.services.llm import OpenAIProvider
from app.services.transcripts import history
from app.websocket.signaling import end_room, flush_room_audio, stop_room_audio

router = APIRouter(prefix="/api", tags=["Consultations"])
csrf = [Depends(check_csrf)]


@router.post("/appointments/{appointment_id}/join", dependencies=csrf)
async def join(appointment_id: UUID, user: CurrentUser, db: DB) -> Room:
    return await service.join(db, user, appointment_id)


@router.get("/consultations/{room_id}")
async def status(room_id: UUID, user: CurrentUser, db: DB) -> Room:
    visit = await service.room_visit(db, user, room_id)
    return await service.snapshot(db, visit, user)


@router.post("/consultations/{room_id}/leave", status_code=204, dependencies=csrf)
async def leave(room_id: UUID, user: CurrentUser, db: DB) -> None:
    await service.leave(db, user, room_id)


@router.post("/consultations/{room_id}/start", dependencies=csrf)
async def start(room_id: UUID, user: CurrentUser, db: DB) -> Room:
    return await service.start(db, user, room_id)


@router.post("/consultations/{room_id}/consent", dependencies=csrf)
async def consent(
    room_id: UUID,
    decision: ConsentDecision,
    user: CurrentUser,
    db: DB,
    request: Request,
) -> Room:
    result = await service.consent(db, user, room_id, decision.granted)
    if not decision.granted:
        # Keep the appointment lock until both writers are fenced and the queues purged.
        await stop_room_audio(room_id, 4003)
        await purge(request.app.state.dependencies.redis, room_id)
    await db.commit()
    return result


@router.post("/consultations/{room_id}/end", dependencies=csrf)
async def end(
    room_id: UUID, user: CurrentUser, db: DB, new_appointment: bool = False
) -> Room:
    result = await service.end(db, user, room_id, new_appointment=new_appointment)
    complete = await flush_room_audio(room_id)
    await stop_room_audio(room_id, 4000)
    db.add(
        DraftRun(
            consultation_id=room_id,
            kind="final",
            state="queued",
            incomplete=not complete,
        )
    )
    await db.commit()
    await end_room(room_id)
    return result


@router.get("/consultations/{room_id}/transcript")
async def transcript(room_id: UUID, user: CurrentUser, db: DB) -> list[Segment]:
    return await history(db, user, room_id)


@router.get("/consultations/{room_id}/document", response_model_exclude_none=True)
async def get_document(room_id: UUID, user: CurrentUser, db: DB) -> DocumentView | None:
    doc = await documents.retrieve(db, user, room_id)
    return documents.view(doc) if doc else None


@router.post(
    "/consultations/{room_id}/document",
    dependencies=csrf,
    status_code=201,
    response_model_exclude_none=True,
)
async def create_document(
    room_id: UUID, body: CreateDocument, user: CurrentUser, db: DB
) -> DocumentView:
    return await documents.save(db, user, room_id, body.content)


@router.put(
    "/consultations/{room_id}/document",
    dependencies=csrf,
    response_model_exclude_none=True,
)
async def update_document(
    room_id: UUID, body: UpdateDocument, user: CurrentUser, db: DB
) -> DocumentView:
    return await documents.save(db, user, room_id, body.content, body.version)


@router.post(
    "/consultations/{room_id}/document/generate",
    dependencies=csrf,
    response_model_exclude_none=True,
)
async def generate_document(
    room_id: UUID, user: CurrentUser, db: DB, request: Request, version: int = 0
) -> DocumentView:
    return await drafting.draft(
        db,
        user,
        room_id,
        version,
        OpenAIProvider(request.app.state.dependencies.redis),
        request.app.state.dependencies.redis,
    )


@router.get("/consultations/{room_id}/draft-status")
async def draft_status(room_id: UUID, user: CurrentUser, db: DB) -> dict:
    return await progressive.status(db, user, room_id)


@router.post(
    "/consultations/{room_id}/document/review",
    dependencies=csrf,
    response_model_exclude_none=True,
)
async def review_document(
    room_id: UUID, body: ReviewAction, user: CurrentUser, db: DB
) -> DocumentView:
    return await review.review(db, user, room_id, body)


@router.post(
    "/consultations/{room_id}/document/approve",
    dependencies=csrf,
    response_model_exclude_none=True,
)
async def approve_document(
    room_id: UUID, body: Approval, user: CurrentUser, db: DB
) -> DocumentView:
    return await review.approve(db, user, room_id, body)


@router.get("/consultations/{room_id}/summary")
async def patient_summary(room_id: UUID, user: CurrentUser, db: DB) -> PatientSummary:
    if user.role != Role.PATIENT:
        raise HTTPException(403, "Patient access required")
    _, summary = await records.approved_record(db, user, room_id)
    return summary


@router.get("/history")
async def consultation_history(
    user: CurrentUser,
    db: DB,
    day: Annotated[date | None, Query(alias="date")] = None,
    search: str | None = Query(
        None, min_length=1, max_length=150, pattern=r"^[^\x00]*[^\s\x00][^\x00]*$"
    ),
    page: int = Query(1, ge=1, le=1000000),
    page_size: int = Query(10, ge=1, le=50),
) -> HistoryPage:
    return await records.list_history(db, user, day, search, page, page_size)


@router.get("/consultations/{room_id}/summary.pdf", response_class=Response)
async def download_summary(room_id: UUID, user: CurrentUser, db: DB) -> Response:
    visit, summary = await records.approved_record(db, user, room_id)
    content = await pdf.render(visit, summary)
    return Response(
        content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="consultation-summary.pdf"',
            "Cache-Control": "private, no-store",
        },
    )
