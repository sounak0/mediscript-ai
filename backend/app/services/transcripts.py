from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Role, TranscriptSegment, User
from app.schemas.api import Segment
from app.services.audio import result_allowed
from app.services.consultations import check_doctor

HEARTBEAT = "ms:transcription:worker"


def channel(room: UUID) -> str:
    return f"ms:transcription:{room}"


async def history(db: AsyncSession, user: User, room: UUID) -> list[TranscriptSegment]:
    await check_doctor(db, user, room)
    return await segments(db, room)


async def segments(db: AsyncSession, room: UUID) -> list[TranscriptSegment]:
    model = TranscriptSegment
    rows = await db.scalars(
        select(model)
        .where(model.consultation_id == room)
        .order_by(model.start_time_ms, model.speaker_role, model.sequence_number)
    )
    return list(rows)


async def append(
    db: AsyncSession,
    room: UUID,
    participant: UUID,
    role: Role,
    epoch: str,
    start: int,
    end: int,
    text: str,
) -> Segment | None:
    # The appointment lock serializes sequence allocation, revocation and commit.
    if not text.strip() or not await result_allowed(
        db, room, epoch, (role, participant)
    ):
        return None
    model = TranscriptSegment
    sequence = (
        select(func.coalesce(func.max(model.sequence_number), 0) + 1)
        .where(model.consultation_id == room, model.participant_id == participant)
        .scalar_subquery()
    )
    row = await db.scalar(
        insert(model)
        .values(
            consultation_id=room,
            participant_id=participant,
            speaker_role=role,
            sequence_number=sequence,
            start_time_ms=start,
            end_time_ms=end,
            text=text.strip(),
        )
        .on_conflict_do_nothing()
        .returning(model)
    )
    return Segment.model_validate(row, from_attributes=True) if row else None
