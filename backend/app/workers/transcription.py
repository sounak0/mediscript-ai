"""Single Redis consumer. Keep model inference off the heartbeat loop."""

import asyncio
import json
import logging
from dataclasses import dataclass, field
from time import monotonic, time
from uuid import UUID

from redis.exceptions import RedisError

from app.core.settings import settings
from app.models.entities import Role
from app.services.audio import TTL, result_allowed
from app.services.health import Dependencies
from app.services.interfaces import SpeechRecognition, TranscriptProcessing
from app.services.transcripts import HEARTBEAT, append, channel
from app.workers.speech import Recognizer, SpeechBuffer, meaningful

logger = logging.getLogger("transcription")


@dataclass
class Stream:
    cursor: bytes
    epoch: str
    user: UUID
    buffer: SpeechBuffer = field(default_factory=SpeechBuffer)
    updated: float = field(default_factory=monotonic)


class Worker:
    def __init__(self, deps: Dependencies) -> None:
        self.deps = deps
        self.redis = deps.redis
        self.streams: dict[str, Stream] = {}
        self.state = "loading"
        self.model: SpeechRecognition
        self.append: TranscriptProcessing = append
        self.busy_since: float | None = None

    async def heartbeat(self) -> None:
        while True:
            try:
                delayed = self.busy_since and monotonic() - self.busy_since > 3
                await self.redis.set(
                    HEARTBEAT, "delayed" if delayed else self.state, ex=6
                )
            except RedisError:
                pass
            await asyncio.sleep(1)

    async def finalize(
        self, room: UUID, role: Role, stream: Stream, segment: tuple[int, int, bytes]
    ) -> None:
        start, end, pcm = segment
        async with self.deps.sessions() as db:
            if not await result_allowed(
                db, room, stream.epoch, (role, stream.user), start_ms=start
            ):
                return
        started = monotonic()
        self.busy_since = started
        try:
            text = await self.model.transcribe(pcm, 16000)
        finally:
            self.busy_since = None
        usable = meaningful(text)
        if not usable or "[unclear]" in text:
            # Revalidate after inference. Never put uncertain text in history or events.
            async with self.deps.sessions() as db:
                allowed = await result_allowed(
                    db, room, stream.epoch, (role, stream.user)
                )
            if allowed:
                await self.redis.set(channel(room) + ":issue", "unclear", ex=5)
                await self.redis.set(channel(room) + ":gap", "unclear", ex=86400)
            if not usable:
                return
        elapsed = monotonic() - started
        async with self.deps.sessions.begin() as db:
            row = await self.append(
                db, room, stream.user, role, stream.epoch, start, end, text
            )
        if row:
            await self.redis.publish(
                channel(room),
                json.dumps({"type": "segment", "segment": row.model_dump(mode="json")}),
            )
            print(
                json.dumps(
                    {
                        "event": "finalized",
                        "role": role,
                        "audio_ms": len(pcm) // 32,
                        "inference_ms": round(elapsed * 1000),
                        "finalize_ms": round((monotonic() - started) * 1000),
                    }
                ),
                flush=True,
            )

    async def consume(self, key: str, room: UUID, role: Role) -> None:
        stream = self.streams.get(key)
        cursor = stream.cursor if stream else await self.redis.get(key + ":done")
        entries = await self.redis.xrange(
            key, min=b"(" + cursor if cursor else "-", count=25
        )
        done = None
        if entries and time() * 1000 - int(entries[0][0].split(b"-")[0]) > 3000:
            await self.redis.set(channel(room) + ":issue", "delayed", ex=5)
        for entry, fields in entries:
            epoch = fields[b"epoch"].decode()
            ms = int(fields[b"capture_ms"])
            if not stream or stream.epoch != epoch:
                stream = Stream(entry, epoch, UUID(fields[b"user_id"].decode()))
                self.streams[key] = stream
            buf = stream.buffer
            if buf.end and abs(ms - buf.end) > 100:
                pending = buf.flush()
                if pending:
                    await self.finalize(room, role, stream, pending)
                stream.buffer = buf = SpeechBuffer()
            result = buf.push(ms, fields[b"pcm"])
            stream.cursor = entry
            stream.updated = monotonic()
            if result:
                await self.finalize(room, role, stream, result)
            if not buf.frames:
                done = entry
        # No more frames arrive after mute, disconnect or normal end.
        if (
            stream
            and not entries
            and monotonic() - stream.updated >= settings.vad_min_silence_ms / 1000
        ):
            tail = stream.buffer.flush()
            if tail:
                await self.finalize(room, role, stream, tail)
            done = stream.cursor
            self.streams.pop(key, None)
        if done:
            # Retain the final entry for the producer's reconnect sequence.
            async with self.redis.pipeline() as pipe:
                pipe.xtrim(key, minid=done, approximate=False)
                pipe.set(key + ":done", done, ex=TTL)
                await pipe.execute()

    async def poll(self) -> None:
        active = set()
        async for raw in self.redis.scan_iter(match="ms:audio:{*}:*", _type="stream"):
            try:
                key = raw.decode()
                room_part, speaker = key.removeprefix("ms:audio:{").split("}:")
                room = UUID(room_part)
                role = Role(speaker)
            except ValueError:
                continue
            active.add(key)
            try:
                await self.consume(key, room, role)
            except Exception as exc:  # noqa: BLE001 - isolate model errors without logging inputs
                self.streams.pop(key, None)
                logger.warning("Audio processing failed (%s)", type(exc).__name__)
                await self.redis.set(channel(room) + ":issue", "failed", ex=10)
                await self.redis.set(channel(room) + ":gap", "failed", ex=86400)
        for key in self.streams.keys() - active:
            del self.streams[key]

    async def run(self) -> None:
        pulse = asyncio.create_task(self.heartbeat())
        try:
            while True:
                try:
                    self.model = await asyncio.to_thread(Recognizer)
                    break
                except Exception as exc:  # noqa: BLE001 - isolate model errors without logging inputs
                    self.state = "unavailable"
                    logger.warning("Model unavailable (%s)", type(exc).__name__)
                    await asyncio.sleep(30)
            while True:
                self.state = "ready"
                try:
                    await self.poll()
                except RedisError:
                    self.streams.clear()
                    self.state = "failed"
                    await asyncio.sleep(1)
                await asyncio.sleep(0.15)
        finally:
            pulse.cancel()
            await asyncio.gather(pulse, return_exceptions=True)
            await self.deps.close()


async def main() -> None:
    await Worker(Dependencies(settings)).run()


if __name__ == "__main__":
    asyncio.run(main())
