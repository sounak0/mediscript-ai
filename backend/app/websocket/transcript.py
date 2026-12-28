from contextlib import suppress
from time import monotonic
from uuid import UUID

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError

from app.api.dependencies import authenticated_user
from app.core.settings import settings
from app.services.consultations import check_doctor
from app.services.transcripts import HEARTBEAT, channel

router = APIRouter()


@router.websocket("/api/consultations/{room_id}/transcript")
async def stream(socket: WebSocket, room_id: UUID) -> None:
    deps = socket.app.state.dependencies

    async def authorize() -> None:
        async with deps.sessions() as db:
            await check_doctor(db, await authenticated_user(socket, db), room_id)

    if socket.headers.get("origin") != settings.origin:
        await socket.close(1008)
        return
    try:
        await authorize()
        await socket.accept()
        topic = channel(room_id)
        async with deps.redis.pubsub() as events:
            await events.subscribe(topic)
            # Subscribe before prompting a history fetch, closing the reconnect gap.
            await events.get_message(timeout=0.8)
            await socket.send_json({"type": "ready"})
            refresh = monotonic() + 15
            report = 0.0
            while True:
                if monotonic() >= refresh:
                    await authorize()
                    refresh = monotonic() + 15
                if monotonic() >= report:
                    worker, issue = await deps.redis.mget(HEARTBEAT, topic + ":issue")
                    state = (issue or worker).decode() if worker else "disconnected"
                    await socket.send_json({"type": "status", "state": state})
                    report = monotonic() + 1
                event = await events.get_message(
                    ignore_subscribe_messages=True, timeout=0.5
                )
                if event:
                    await authorize()
                    await socket.send_text(event["data"].decode())
    except (
        HTTPException,
        WebSocketDisconnect,
        RedisError,
        OSError,
        TimeoutError,
        RuntimeError,
    ):
        pass
    finally:
        with suppress(WebSocketDisconnect, RuntimeError, OSError):
            await socket.close(1008)
