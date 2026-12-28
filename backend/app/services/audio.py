"""Short-lived, single-writer PCM streams. No audio is sent to PostgreSQL."""

import asyncio
import struct
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import (
    Appointment,
    Consultation,
    ConsultationConsent,
    ConsultationStatus,
    DoctorProfile,
    PatientProfile,
    Role,
    TranscriptSegment,
)
from app.services.consultations import latest_decisions

HEADER = struct.Struct("<4sHBBIQ")
SAMPLES = 3200
TTL = 60
# Keep the current utterance replayable while the worker decodes it.
MAX_FRAMES = TTL * 16000 // SAMPLES

# A delayed write cannot recreate a revoked queue or cross a socket replacement.
_APPEND = """
if redis.call('GET', KEYS[2]) ~= ARGV[1] then return -1 end
local before = redis.call('XLEN', KEYS[1])
redis.call('XADD', KEYS[1], 'MAXLEN', ARGV[2], '*',
 'epoch', ARGV[4], 'user_id', ARGV[5], 'role', ARGV[6],
 'seq', ARGV[7], 'capture_ms', ARGV[8], 'pcm', ARGV[9])
redis.call('EXPIRE', KEYS[1], ARGV[3])
redis.call('EXPIRE', KEYS[2], ARGV[3])
return before
"""


def stream_key(room: UUID, role: Role) -> str:
    return f"ms:audio:{{{room}}}:{role.value}"


async def consent_epoch(db: AsyncSession, room_id: UUID) -> str:
    # Repeated grants must not invalidate earlier work. Each withdrawal does.
    event = ConsultationConsent
    revoked = await db.scalar(
        select(event.id)
        .where(event.consultation_id == room_id, event.granted.is_(False))
        .order_by(event.recorded_at.desc(), event.id.desc())
        .limit(1)
    )
    return str(revoked or room_id)


async def result_allowed(
    db: AsyncSession,
    room_id: UUID,
    epoch: str,
    speaker: tuple[Role, UUID] | None = None,
    *,
    start_ms: int | None = None,
) -> bool:
    """Call inside the transaction writing a result. Hold this lock through commit."""
    query = (
        select(
            Consultation.status,
            Consultation.ended_at,
            DoctorProfile.user_id,
            PatientProfile.user_id,
        )
        .join_from(
            Consultation, Appointment, Appointment.id == Consultation.appointment_id
        )
        .join(Appointment.doctor)
        .join(Appointment.patient)
        .where(Consultation.id == room_id)
        .with_for_update(of=Appointment)
    )
    if start_ms is not None and speaker:
        # A crash after commit but before Redis checkpointing can replay the audio.
        query = query.where(
            ~select(TranscriptSegment.id)
            .where(
                TranscriptSegment.consultation_id == room_id,
                TranscriptSegment.participant_id == speaker[1],
                TranscriptSegment.start_time_ms == start_ms,
            )
            .exists()
        )
    row = (await db.execute(query)).one_or_none()
    if not row:
        return False
    status, ended_at, doctor, patient = row
    if speaker and speaker not in ((Role.DOCTOR, doctor), (Role.PATIENT, patient)):
        return False
    if status == ConsultationStatus.WAITING:
        return False
    if ended_at and datetime.now(UTC) >= ended_at + timedelta(seconds=TTL):
        return False
    decisions = await latest_decisions(db, room_id)
    return (
        all(decisions.get(uid) for uid in (doctor, patient))
        and await consent_epoch(db, room_id) == epoch
    )


def unpack_frame(packet: bytes, elapsed: int) -> tuple[int, int, bytes]:
    if len(packet) != HEADER.size + SAMPLES * 2:
        raise ValueError("Invalid frame size")
    magic, rate, channels, bits, seq, ms = HEADER.unpack_from(packet)
    if (magic, rate, channels, bits) != (b"MS01", 16000, 1, 16):
        raise ValueError("Invalid PCM format")
    if ms > elapsed + 500 or ms + 5000 < elapsed:
        raise ValueError("Capture time outside receive window")
    return seq, ms, packet[HEADER.size :]


@dataclass
class AudioFeed:
    redis: Redis
    room: UUID
    user: UUID
    role: Role
    epoch: str
    started_at: datetime
    expected: int = 0
    last_ms: int = -1
    received: int = 0
    dropped: int = 0
    duplicates: int = 0
    missing: int = 0
    depth: int = 0

    @property
    def elapsed(self) -> int:
        return int((datetime.now(UTC) - self.started_at).total_seconds() * 1000)

    async def open(self) -> None:
        config = await self.redis.config_get("save", "appendonly")
        if config.get("save") != "" or config.get("appendonly") != "no":
            raise RedisError("Audio requires nonpersistent Redis")
        self.key = stream_key(self.room, self.role)
        self.token = uuid4().hex
        last = await self.redis.xrevrange(self.key, count=1)
        if last:
            fields = last[0][1]
            if fields[b"epoch"].decode() != self.epoch:
                await self.redis.delete(self.key)
            else:
                self.expected = int(fields[b"seq"]) + 1
                self.last_ms = int(fields[b"capture_ms"])
        await self.redis.set(self.key + ":owner", self.token, ex=TTL)

    async def ingest(self, packet: bytes) -> bool:
        seq, ms, pcm = unpack_frame(packet, self.elapsed)
        if seq < self.expected:
            self.duplicates += 1
            self.dropped += 1
            return False
        if self.last_ms >= 0 and ms < self.last_ms + 175:
            self.dropped += 1
            self.expected = seq + 1
            return False
        before = await self.redis.eval(
            _APPEND,
            2,
            self.key,
            self.key + ":owner",
            self.token,
            MAX_FRAMES,
            TTL,
            self.epoch,
            str(self.user),
            self.role.value,
            seq,
            ms,
            pcm,
        )
        if before < 0:
            raise ValueError("Expired audio session")
        gap = seq - self.expected
        if gap or before >= MAX_FRAMES:
            await self.redis.set(
                f"ms:transcription:{self.room}:gap", "missing", ex=86400
            )
        self.missing += gap
        self.dropped += gap + int(before >= MAX_FRAMES)
        self.received += 1
        self.depth = min(before + 1, MAX_FRAMES)
        self.expected = seq + 1
        self.last_ms = ms
        return True


async def purge(redis: Redis, room_id: UUID) -> None:
    keys = [stream_key(room_id, role) for role in (Role.DOCTOR, Role.PATIENT)]
    # Even during an outage, record the withdrawal in PostgreSQL. TTL bounds orphaned data.
    with suppress(RedisError, TimeoutError):
        async with asyncio.timeout(1):
            await redis.delete(
                *keys,
                *(key + ":owner" for key in keys),
                *(key + ":done" for key in keys),
            )
