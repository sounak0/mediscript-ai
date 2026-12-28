import asyncio
from contextlib import suppress
from time import monotonic
from uuid import UUID

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError

from app.api.dependencies import authenticated_user
from app.core.settings import settings
from app.models.entities import ConsultationStatus, Status
from app.services.audio import AudioFeed, consent_epoch
from app.services.consultations import room_visit, snapshot
from app.websocket.signaling import pairs, rooms, stop_audio

router = APIRouter()


async def register(socket: WebSocket, room_id: UUID) -> tuple[WebSocket, AudioFeed]:
    if socket.headers.get("origin") != settings.origin:
        raise HTTPException(403)
    deps = socket.app.state.dependencies
    async with deps.sessions() as db:
        user = await authenticated_user(socket, db)
        visit = await room_visit(db, user, room_id, write=True)
        room = await snapshot(db, visit, user)
        peer = rooms.get(room_id, {}).get(user.role)
        if (
            room.status != ConsultationStatus.IN_PROGRESS
            or visit.status != Status.IN_PROGRESS
            or not room.both_consented
            or not room.started_at
            or not peer
            or peer.state.user_id != user.id
            or not peer.state.microphone
            or room_id not in pairs
            or socket.cookies.get("access_token") != peer.cookies.get("access_token")
        ):
            raise HTTPException(403)
        socket.state.pair = pairs[room_id]
        feed = AudioFeed(
            deps.redis,
            room_id,
            user.id,
            user.role,
            await consent_epoch(db, room_id),
            room.started_at,
        )
        await stop_audio(peer)
        await feed.open()
        if (
            pairs.get(room_id) != socket.state.pair
            or not peer.state.microphone
            or rooms.get(room_id, {}).get(user.role) is not peer
        ):
            raise HTTPException(403)
        await socket.accept()
        peer.state.audio = socket
        return peer, feed


@router.websocket("/api/consultations/{room_id}/audio")
async def ingest(socket: WebSocket, room_id: UUID) -> None:
    peer = None
    code = 1008
    try:
        peer, feed = await register(socket, room_id)
        await socket.send_json(
            {
                "type": "ready",
                "role": feed.role,
                "next": feed.expected,
                "elapsed": feed.elapsed,
            }
        )
        next_report = 0.0
        while peer.state.audio is socket:
            async with asyncio.timeout(15):
                message = await socket.receive()
            if message["type"] == "websocket.disconnect":
                return
            if message.get("text") == "flushed" and hasattr(socket.state, "flushed"):
                socket.state.flushed.set()
                code = 4000
                break
            packet = message.get("bytes")
            if (
                not packet
                or peer.state.audio is not socket
                or not peer.state.microphone
                or rooms.get(room_id, {}).get(feed.role) is not peer
                or pairs.get(room_id) != socket.state.pair
            ):
                break
            accepted = await feed.ingest(packet)
            if (
                settings.app_env == "development"
                and accepted
                and monotonic() >= next_report
            ):
                next_report = monotonic() + 1
                await socket.send_json(
                    {
                        "type": "stats",
                        "role": feed.role,
                        "received": feed.received,
                        "depth": feed.depth,
                        "dropped": feed.dropped,
                        "duplicates": feed.duplicates,
                        "missing": feed.missing,
                    }
                )
    except (HTTPException, ValueError, WebSocketDisconnect, RuntimeError):
        pass
    except (RedisError, TimeoutError, OSError):
        code = 1011
    finally:
        if peer is not None and getattr(peer.state, "audio", None) is socket:
            peer.state.audio = None
        with suppress(WebSocketDisconnect, RuntimeError, OSError):
            await socket.close(code=code)
