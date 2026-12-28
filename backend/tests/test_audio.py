import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from redis.exceptions import RedisError

from app.core.settings import settings
from app.models.entities import Role
from app.services import audio
from app.services.health import Dependencies


def packet(seq=0, ms=0, sample=1):
    return (
        audio.HEADER.pack(b"MS01", 16000, 1, 16, seq, ms)
        + sample.to_bytes(2, "little", signed=True) * audio.SAMPLES
    )


def test_format_and_capture_time():
    valid = packet(42, 300, -32768)
    seq, ms, pcm = audio.unpack_frame(valid, 500)
    assert (seq, ms, len(pcm), pcm[:2]) == (42, 300, 6400, b"\x00\x80")
    for bad in [
        valid[:-1],
        valid + b"x",
        b"junk" + valid[4:],
        valid[:4] + b"\x00\x00" + valid[6:],
        valid[:6] + b"\x02" + valid[7:],
        valid[:7] + b"\x08" + valid[8:],
        packet(ms=2000),
    ]:
        with pytest.raises(ValueError):
            audio.unpack_frame(bad, 500)
    with pytest.raises(ValueError):
        audio.unpack_frame(valid, 7000)


def test_queue_limits_and_fencing(monkeypatch):
    async def exercise():
        deps = Dependencies(settings, redis_db=15)
        redis = deps.redis
        room = uuid4()
        feed = audio.AudioFeed(
            redis,
            room,
            uuid4(),
            Role.DOCTOR,
            str(room),
            datetime.now(UTC) - timedelta(seconds=2),
        )
        monkeypatch.setattr(audio, "MAX_FRAMES", 2)
        monkeypatch.setattr(audio, "TTL", 2)
        try:
            await feed.open()
            assert await feed.ingest(packet())
            assert not await feed.ingest(packet())
            assert await feed.ingest(packet(2, 400))
            assert await feed.ingest(packet(3, 600))
            assert not await feed.ingest(packet(4, 610))
            assert (feed.missing, feed.duplicates, feed.dropped, feed.depth) == (
                1,
                1,
                4,
                2,
            )
            assert await redis.xlen(feed.key) == 2
            replacement = audio.AudioFeed(
                redis, room, feed.user, feed.role, feed.epoch, feed.started_at
            )
            await replacement.open()
            assert replacement.expected == 4
            with pytest.raises(ValueError, match="Expired"):
                await feed.ingest(packet(5, 1000))
            await asyncio.sleep(2.1)
            assert not await redis.exists(feed.key, feed.key + ":owner")

            async def persistent(*args):
                return {"save": "60 1", "appendonly": "no"}

            monkeypatch.setattr(redis, "config_get", persistent)
            with pytest.raises(RedisError):
                await feed.open()
        finally:
            await audio.purge(redis, room)
            await deps.close()

    asyncio.run(exercise())
