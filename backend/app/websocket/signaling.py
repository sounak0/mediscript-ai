import asyncio
from contextlib import suppress
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError

from app.api.dependencies import authenticated_user
from app.core.settings import settings
from app.models.entities import (
    Appointment,
    Consultation,
    ConsultationStatus,
    Role,
    Status,
)
from app.services.appointments import assigned

router = APIRouter()
rooms: dict[UUID, dict[Role, WebSocket]] = {}
pairs: dict[UUID, str] = {}


class Candidate(BaseModel):
    candidate: str = Field(max_length=4096)
    sdpMid: str | None = None
    sdpMLineIndex: int | None = None
    usernameFragment: str | None = None


class Signal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["offer", "answer", "ice", "microphone"]
    enabled: StrictBool | None = None
    pair: str
    sdp: str | None = Field(None, max_length=65536)
    candidate: Candidate | None = None


def ice_servers() -> list[dict]:
    servers = []
    stun = [url.strip() for url in settings.stun_urls.split(",") if url.strip()]
    if stun:
        servers.append({"urls": stun})
    if settings.turn_url:
        servers.append(
            {
                "urls": settings.turn_url,
                "username": settings.turn_username,
                "credential": settings.turn_credential.get_secret_value(),
            }
        )
    return servers


async def notify(socket: WebSocket, message: dict, close: int | None = None) -> None:
    with suppress(WebSocketDisconnect, RuntimeError, OSError, TimeoutError):
        async with asyncio.timeout(2):
            try:
                await socket.send_json(message)
            finally:
                if close is not None:
                    await socket.close(code=close)


async def stop_audio(peer: WebSocket, code: int = 4101) -> None:
    audio = getattr(peer.state, "audio", None)
    peer.state.audio = None
    if audio:
        with suppress(WebSocketDisconnect, RuntimeError, OSError, TimeoutError):
            async with asyncio.timeout(0.5):
                await audio.close(code=code)


async def flush_room_audio(room_id: UUID) -> bool:
    async def flush(peer: WebSocket) -> bool:
        socket = getattr(peer.state, "audio", None)
        if not socket:
            return True
        socket.state.flushed = asyncio.Event()
        try:
            async with asyncio.timeout(1):
                await socket.send_json({"type": "flush"})
                await socket.state.flushed.wait()
                return True
        except (TimeoutError, WebSocketDisconnect, RuntimeError, OSError):
            return False

    return all(
        await asyncio.gather(*(flush(peer) for peer in rooms.get(room_id, {}).values()))
    )


async def stop_room_audio(room_id: UUID, code: int) -> None:
    await asyncio.gather(
        *(stop_audio(peer, code) for peer in rooms.get(room_id, {}).values())
    )


async def end_room(room_id: UUID) -> None:
    pairs.pop(room_id, None)
    peers = rooms.pop(room_id, {})
    await asyncio.gather(
        *(notify(ws, {"type": "consultation-ended"}, 1000) for ws in peers.values())
    )


async def authorize(socket: WebSocket, room_id: UUID, *, connect: bool = False) -> Role:
    async with socket.app.state.dependencies.sessions() as db:
        user = await authenticated_user(socket, db)
        query = (
            assigned(user)
            .with_only_columns(Appointment.id)
            .join(Appointment.consultation)
            .where(
                Consultation.id == room_id,
                Appointment.status == Status.IN_PROGRESS,
                Consultation.status == ConsultationStatus.IN_PROGRESS,
            )
        )
        if connect:
            query = query.with_for_update(of=Appointment)
        if await db.scalar(query) is None:
            raise HTTPException(409)
        if connect:
            # Register while the appointment lock excludes a concurrent end.
            await socket.accept()
            await socket.send_json({"type": "ready", "iceServers": ice_servers()})
            peers = rooms.setdefault(room_id, {})
            previous = peers.get(user.role)
            socket.state.user_id = user.id
            socket.state.microphone = False
            peers[user.role] = socket
            if previous:
                pairs.pop(room_id, None)
                for member in peers.values():
                    member.state.microphone = False
                await asyncio.gather(
                    stop_audio(previous), stop_room_audio(room_id, 4101)
                )
                await notify(previous, {"type": "replaced"}, 4001)
            if len(peers) == 2:
                pair = uuid4().hex
                pairs[room_id] = pair
                for member, peer in list(peers.items()):
                    await notify(
                        peer,
                        {
                            "type": "participant-joined",
                            "pair": pair,
                            "role": Role.PATIENT
                            if member == Role.DOCTOR
                            else Role.DOCTOR,
                        },
                    )
        return user.role


@router.websocket("/api/consultations/{room_id}/signal")
async def signal(socket: WebSocket, room_id: UUID) -> None:
    if socket.headers.get("origin") != settings.origin:
        await socket.close(code=1008)
        return
    role = None
    try:
        role = await authorize(socket, room_id, connect=True)
        other = Role.PATIENT if role == Role.DOCTOR else Role.DOCTOR
        peers = rooms.get(room_id, {})
        if peers.get(role) is not socket:
            return
        check_at = monotonic() + 30
        while peers.get(role) is socket and room_id in rooms:
            if monotonic() >= check_at:
                if await authorize(socket, room_id) != role:
                    raise HTTPException(403)
                check_at = monotonic() + 30
            try:
                async with asyncio.timeout(max(0, check_at - monotonic())):
                    packet = await socket.receive()
            except TimeoutError:
                continue
            if packet["type"] == "websocket.disconnect":
                break
            raw = packet.get("text")
            if not raw or len(raw) > 70000:
                raise HTTPException(400)
            msg = Signal.model_validate_json(raw)
            if msg.type == "microphone":
                if msg.enabled is None or msg.sdp is not None or msg.candidate:
                    raise HTTPException(400)
                if pairs.get(room_id) == msg.pair and peers.get(role) is socket:
                    socket.state.microphone = msg.enabled
                    if not msg.enabled:
                        await stop_audio(socket)
                continue
            if msg.type == "ice":
                if not msg.candidate or msg.sdp is not None:
                    raise HTTPException(400)
            elif (
                not msg.sdp
                or msg.candidate
                or (msg.type == "offer") != (role == Role.DOCTOR)
            ):
                raise HTTPException(400)
            if (
                peers.get(role) is socket
                and pairs.get(room_id) == msg.pair
                and other in peers
            ):
                await notify(peers[other], msg.model_dump(exclude_none=True))
    except (HTTPException, ValidationError):
        with suppress(RuntimeError, WebSocketDisconnect):
            await socket.close(code=1008)
    except (WebSocketDisconnect, RuntimeError, OSError):
        pass
    finally:
        peers = rooms.get(room_id, {})
        if role and peers.get(role) is socket:
            del peers[role]
            pairs.pop(room_id, None)
            if not peers:
                rooms.pop(room_id, None)
                await stop_audio(socket)
            else:
                remaining = next(iter(peers.values()))
                remaining.state.microphone = False
                await asyncio.gather(
                    stop_audio(socket),
                    stop_audio(remaining),
                    notify(
                        remaining, {"type": "participant-disconnected", "role": role}
                    ),
                )
