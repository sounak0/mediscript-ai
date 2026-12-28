from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import any_, cast, func, select, update
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import (
    ClinicalDocument,
    ClinicalDocumentRevision,
    ConsultationStatus,
    DocumentStatus,
    TranscriptSegment,
    User,
)
from app.schemas.documents import ClinicalContent, DocumentView
from app.services.consultations import check_doctor
from app.services.legacy_notes import entries, narrative


def fields(content: dict) -> dict:
    return {
        key: content[key] for key in ClinicalContent.model_fields if content.get(key)
    }


def view(doc: ClinicalDocument) -> DocumentView:
    data = narrative(doc.content)
    original = data.get("_original", {})
    return DocumentView.model_validate(
        {
            **{
                key: getattr(doc, key)
                for key in DocumentView.model_fields
                if key not in ("content", "original_notes")
            },
            "content": fields(data),
            "original_notes": "\n".join(line for line, _ in entries(original, original))
            or None,
        }
    )


async def retrieve(db: AsyncSession, user: User, room: UUID) -> ClinicalDocument | None:
    await check_doctor(db, user, room)
    return await db.scalar(
        select(ClinicalDocument).where(ClinicalDocument.consultation_id == room)
    )


async def manual_content(
    db: AsyncSession, room: UUID, content: ClinicalContent
) -> dict:
    data = content.model_dump(mode="json", exclude_none=True)
    evidence = set()
    previous = narrative(
        await db.scalar(
            select(ClinicalDocument.content).where(
                ClinicalDocument.consultation_id == room
            )
        )
        or {}
    )
    for key, item in data.items():
        prior = previous.get(key, {})
        if prior == item:
            continue
        if len(item["value"]) > 32000 or len(item["transcript_segment_ids"]) > max(
            1000, len(prior.get("transcript_segment_ids", []))
        ):
            raise HTTPException(422, "Note or evidence list too long")
        if item["state"] not in ("PRESENT", "MISSING"):
            raise HTTPException(422, "Describe uncertainty or denial in the narrative")
        if item["state"] == "MISSING":
            item.pop("verification_warning", None)
        elif (
            prior.get("verification_warning")
            and item.get("verification_warning") != prior["verification_warning"]
        ):
            raise HTTPException(422, "Resolve the warning during review")
        if item["source"] == "AI" or item["review_status"] == "REVIEWED":
            raise HTTPException(422, "Edits must be unverified and manual")
        if item["source"] == "MANUAL" and not item["locked"]:
            raise HTTPException(422, "Manual fields must be protected")
        evidence.update(UUID(ref) for ref in item["transcript_segment_ids"])
    if evidence:
        matched = await db.scalar(
            select(func.count())
            .select_from(TranscriptSegment)
            .where(
                TranscriptSegment.consultation_id == room,
                TranscriptSegment.id == any_(cast(list(evidence), ARRAY(PG_UUID))),
            )
        )
        if matched != len(evidence):
            raise HTTPException(422, "Invalid transcript reference")
    return previous | data


async def save(
    db: AsyncSession,
    user: User,
    room: UUID,
    content: ClinicalContent,
    version: int | None = None,
) -> DocumentView:
    status = await check_doctor(db, user, room)
    if status == ConsultationStatus.WAITING:
        raise HTTPException(409, "Consultation has not started")
    data = await manual_content(db, room, content)
    return await persist(
        db, room, data, version, review=status == ConsultationStatus.ENDED
    )


async def persist(
    db: AsyncSession,
    room: UUID,
    data: dict,
    version: int | None,
    *,
    review: bool = False,
    change_type: str | None = None,
    actor: UUID | None = None,
) -> DocumentView:
    doc = ClinicalDocument
    status = DocumentStatus.UNDER_REVIEW if review else DocumentStatus.DRAFT
    if version is None:
        statement = (
            insert(doc)
            .values(consultation_id=room, content=data, status=status)
            .on_conflict_do_nothing()
        )
    else:
        statement = (
            update(doc)
            .where(
                doc.consultation_id == room,
                doc.version == version,
                doc.status.in_([DocumentStatus.DRAFT, status]),
            )
            .values(content=data, version=doc.version + 1, status=status)
        )
    result = await db.scalar(
        statement.returning(doc).execution_options(populate_existing=True)
    )
    if not result:
        raise HTTPException(409, "Document changed or is no longer editable")
    if change_type:
        record(db, result, change_type, actor)
    saved = view(result)
    await db.commit()
    return saved


def record(
    db: AsyncSession, doc: ClinicalDocument, change_type: str, actor: UUID | None
) -> None:
    db.add(
        ClinicalDocumentRevision(
            document_id=doc.id,
            version=doc.version,
            content=doc.content,
            changed_by=actor,
            change_type=change_type,
        )
    )
