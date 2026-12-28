from datetime import datetime, timedelta
from secrets import token_hex
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.schema import CreateSchema

from app.core.settings import settings
from app.main import app
from app.models.entities import Appointment, User
from app.seed import seed

PASSWORD = token_hex(16)
AUTH = "/api/auth"
VISITS = "/api/appointments"
PATIENTS = "/api/patients/"


@pytest.fixture(scope="module")
def api():
    async def prepare():
        from redis.asyncio import Redis

        deps = app.state.dependencies
        # Keep the running Compose worker out of the rolled-back test schema.
        await deps.redis.aclose()
        deps.redis = Redis(host=settings.redis_host, port=settings.redis_port, db=15)
        connection = await deps.engine.connect()
        await connection.begin()
        schema = "test_" + uuid4().hex
        await connection.execute(CreateSchema(schema))
        await connection.execution_options(schema_translate_map={None: schema})
        await connection.run_sync(User.metadata.create_all)
        deps.sessions = async_sessionmaker(
            connection, join_transaction_mode="create_savepoint"
        )
        async with deps.sessions.begin() as db:
            await seed(db, PASSWORD)
            await seed(db, PASSWORD)
            assert await db.scalar(select(func.count()).select_from(User)) == 23
            assert await db.scalar(select(func.count()).select_from(Appointment)) == 20
        return connection

    with TestClient(app, base_url="https://testserver") as client:
        conn = client.portal.call(prepare)
        try:
            yield client
        finally:
            client.portal.call(conn.close)


@pytest.fixture
def client(api):
    api.cookies.clear()
    api.headers["Origin"] = settings.origin
    api.headers["X-CSRF-Protection"] = "1"
    return api


def login(client, alias="doctor1", password=PASSWORD):
    return client.post(
        AUTH + "/login", json={"email": alias + "@example.test", "password": password}
    )


def test_login_me_logout(client):
    result = login(client)
    assert result.status_code == 200
    assert set(result.json()) == {"id", "email", "full_name", "role"}
    assert result.json()["role"] == "DOCTOR"
    cookie = result.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert ("; secure" in cookie) == settings.cookie_secure
    assert client.get(AUTH + "/me").json() == result.json()
    assert client.post(AUTH + "/logout").status_code == 204
    assert client.get(AUTH + "/me").status_code == 401


def test_invalid_credentials(client):
    assert login(client, password="incorrect").status_code == 401
    assert login(client, "missing").status_code == 401
    assert client.get(AUTH + "/me").status_code == 401


def test_csrf(client):
    client.headers["Origin"] = "https://other.example"
    assert login(client).status_code == 403
    client.headers["Origin"] = settings.origin
    del client.headers["X-CSRF-Protection"]
    assert login(client).status_code == 403
    assert client.post(AUTH + "/logout").status_code == 403


def test_unauthenticated(client):
    for url in (
        AUTH + "/me",
        VISITS,
        VISITS + "/" + str(uuid4()),
        PATIENTS + str(uuid4()),
    ):
        assert client.get(url).status_code == 401
    client.cookies.set("access_token", "invalid")
    assert client.get(VISITS).status_code == 401


def test_assignment_boundaries(client):
    login(client)
    visits = client.get(VISITS).json()
    assert visits["total"] == 18
    item = visits["items"][0]
    assert set(item["patient"]) == {"id", "full_name"}
    detail = VISITS + "/" + item["id"]
    profile = PATIENTS + item["patient"]["id"]
    for alias in ("doctor1", "patient01"):
        assert login(client, alias).status_code == 200
        assert client.get(detail).json() == item
        assert client.get(profile).json()["full_name"] == "Asha Rao"
    for alias, count in (("doctor2", 2), ("patient02", 1)):
        assert login(client, alias).status_code == 200
        assert client.get(VISITS).json()["total"] == count
        assert client.get(detail).status_code == 404
        assert client.get(profile).status_code == 404
    assert client.get(VISITS, params={"search": "Rao"}).status_code == 403


def test_filters(client):
    login(client)
    today = datetime.now(settings.app_timezone).date()

    def listing(**params):
        return client.get(VISITS, params=params).json()

    assert listing(date=today)["total"] == 15
    assert listing(date=today + timedelta(days=1))["total"] == 1
    assert listing(date=today, status="WAITING")["total"] == 3
    assert listing(search="asHA", status="COMPLETED")["total"] == 1
    assert listing(search="%")["total"] == 0
    assert listing(page_size=1, page=2)["items"] == listing()["items"][1:2]
    assert client.get(VISITS, params={"page_size": 101}).status_code == 422


def test_validation_omits_password(client):
    result = login(client, password="private" * 50)
    assert result.status_code == 422
    assert "private" not in result.text


def test_expiration(client, monkeypatch):
    from app.services.auth import issue_token

    user = User(id=uuid4())
    monkeypatch.setattr(settings, "access_token_minutes", -1)
    client.cookies.set("access_token", issue_token(user))
    assert client.get(AUTH + "/me").json()["detail"] == "Invalid or expired session"


def test_invalid_database_text(client):
    assert login(client, "bad\x00").status_code == 422
    assert login(client).status_code == 200
    for invalid in ("   ", "a\x00b"):
        assert client.get(VISITS, params={"search": invalid}).status_code == 422


def test_deactivated_session(client):
    from sqlalchemy import update

    async def set_active(active: bool) -> None:
        async with app.state.dependencies.sessions.begin() as db:
            await db.execute(
                update(User)
                .where(User.email == "patient20@example.test")
                .values(is_active=active)
            )

    assert login(client, "patient20").status_code == 200
    client.portal.call(set_active, False)
    try:
        assert client.get(AUTH + "/me").status_code == 401
        assert client.get(VISITS).status_code == 401
        assert login(client, "patient20").status_code == 401
    finally:
        client.portal.call(set_active, True)


def test_dashboard(client):
    summary = VISITS + "/summary"
    assert client.get(summary).status_code == 401
    login(client)
    data = client.get(summary).json()
    assert [data[k] for k in ("total", "waiting", "completed", "upcoming")] == [
        15,
        3,
        5,
        3,
    ]
    row = client.get(VISITS, params={"demographics": True, "page_size": 1}).json()[
        "items"
    ][0]
    assert isinstance(row["age"], int) and row["gender"]
    assert "date_of_birth" not in row and "phone" not in row
    login(client, "doctor2")
    assert client.get(summary).json()["total"] == 2
    login(client, "patient01")
    assert client.get(summary).status_code == 403
    assert client.get(VISITS, params={"demographics": True}).status_code == 403


def test_waiting_room(client):
    from app.models.entities import ConsultationConsent

    login(client, "patient09")
    item = client.get(VISITS + "?active_only=true").json()["items"][0]
    join_url = VISITS + "/" + item["id"] + "/join"
    del client.headers["X-CSRF-Protection"]
    assert client.post(join_url).status_code == 403
    client.headers["X-CSRF-Protection"] = "1"
    joined = client.post(join_url)
    assert joined.status_code == 200
    data = joined.json()
    room = "/api/consultations/" + data["id"]
    assert data["appointment"]["status"] == "WAITING"
    assert data["my_consent"] is None and not data["both_consented"]
    assert client.post(join_url).json()["id"] == data["id"]
    assert client.post(room + "/start").status_code == 403
    assert client.post(room + "/consent", json={"granted": "false"}).status_code == 422
    assert not client.post(room + "/consent", json={"granted": True}).json()[
        "both_consented"
    ]
    assert client.post(room + "/leave").status_code == 204
    assert client.get(VISITS).json()["items"][0]["status"] == "SCHEDULED"
    assert client.post(room + "/consent", json={"granted": True}).status_code == 409
    login(client)
    assert client.post(room + "/start").status_code == 409
    assert client.post(join_url).status_code == 403
    assert client.post(room + "/leave").status_code == 403
    for alias in ("doctor2", "patient10"):
        login(client, alias)
        assert client.get(room).status_code == 404
        assert client.post(room + "/consent", json={"granted": True}).status_code == 404
    assert client.post(join_url).status_code == 404
    login(client, "patient09")
    assert client.post(join_url).json()["id"] == data["id"]
    assert client.get(room).json()["my_consent"] is False
    login(client)
    assert not client.post(room + "/consent", json={"granted": False}).json()[
        "both_consented"
    ]
    started = client.post(room + "/start").json()
    assert started["status"] == started["appointment"]["status"] == "IN_PROGRESS"
    assert not started["both_consented"]
    assert client.post(room + "/start").status_code == 409
    assert not client.post(room + "/consent", json={"granted": True}).json()[
        "both_consented"
    ]
    login(client, "patient09")
    assert client.post(join_url).status_code == 409
    assert client.post(room + "/leave").status_code == 409
    assert client.post(room + "/consent", json={"granted": True}).json()[
        "both_consented"
    ]
    assert not client.post(room + "/consent", json={"granted": False}).json()[
        "both_consented"
    ]
    login(client)
    assert not client.get(room).json()["both_consented"]

    async def history():
        async with app.state.dependencies.sessions() as db:
            return list(
                await db.scalars(
                    select(ConsultationConsent.granted)
                    .where(ConsultationConsent.consultation_id == data["id"])
                    .order_by(ConsultationConsent.recorded_at)
                )
            )

    assert client.portal.call(history) == [True, False, False, True, True, False]


def test_closed_visit(client):
    login(client, "patient01")
    visit = client.get(VISITS).json()["items"][0]
    assert client.get(VISITS + "?active_only=true").json()["total"] == 0
    assert client.post(VISITS + "/" + visit["id"] + "/join").status_code == 409


def test_signal_and_end(client):
    from starlette.websockets import WebSocketDisconnect

    login(client, "patient11")
    item = client.get(VISITS).json()["items"][0]
    data = client.post(VISITS + "/" + item["id"] + "/join").json()
    room = "/api/consultations/" + data["id"]
    url = "wss://testserver" + room + "/signal"

    def connect(origin=settings.origin):
        return client.websocket_connect(url, headers={"origin": origin})

    def rejected(origin=settings.origin):
        with pytest.raises(WebSocketDisconnect), connect(origin):
            pytest.fail("Unexpected WebSocket access")

    rejected()
    login(client)
    assert client.post(room + "/end").status_code == 409
    assert client.post(room + "/start").status_code == 200
    rejected("https://other.example")
    rejected("")
    client.cookies.clear()
    rejected()
    for alias in ("doctor2", "patient10"):
        login(client, alias)
        rejected()
    assert client.post(room + "/end").status_code == 403
    login(client, "doctor2")
    assert client.post(room + "/end").status_code == 404
    login(client)
    with connect() as doctor:
        assert doctor.receive_json()["type"] == "ready"
        login(client, "patient11")
        assert client.post(room + "/end").status_code == 403
        with connect() as patient:
            assert patient.receive_json()["type"] == "ready"
            joined = doctor.receive_json()
            assert joined["type"] == "participant-joined"
            pair = joined["pair"]
            assert patient.receive_json()["pair"] == pair
            patient.send_json({"type": "offer", "sdp": "invalid", "pair": pair})
            with pytest.raises(WebSocketDisconnect):
                patient.receive_json()
        assert doctor.receive_json()["type"] == "participant-disconnected"
        with connect() as patient:
            assert patient.receive_json()["type"] == "ready"
            new_pair = patient.receive_json()["pair"]
            assert new_pair != pair and doctor.receive_json()["pair"] == new_pair
            doctor.send_json({"type": "offer", "pair": pair, "sdp": "stale"})
            offer = {"type": "offer", "pair": new_pair, "sdp": "test offer"}
            doctor.send_json(offer)
            assert patient.receive_json() == offer
            login(client)
            result = client.post(room + "/end").json()
            assert result["status"] == "ENDED"
            assert result["ended_at"] >= result["started_at"]
            assert result["appointment"]["status"] == "UNDER_REVIEW"
            for peer in (patient, doctor):
                assert peer.receive_json()["type"] == "consultation-ended"
                with pytest.raises(WebSocketDisconnect):
                    peer.receive_json()
    assert client.post(room + "/end").status_code == 409
    assert client.post(room + "/consent", json={"granted": True}).status_code == 409
    rejected()


def test_listing_query_budget_and_empty_pages(client):
    from sqlalchemy import event

    login(client)
    engine = app.state.dependencies.engine.sync_engine
    reads = []

    def count_reads(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().startswith("SELECT"):
            reads.append(statement)

    event.listen(engine, "before_cursor_execute", count_reads)
    try:
        for page, size in [(1, 8), (3, 2), (4, 0)]:
            reads.clear()
            result = client.get(
                VISITS, params={"demographics": True, "page_size": 8, "page": page}
            ).json()
            assert result["total"] == 18 and len(result["items"]) == size
            assert len(reads) <= (2 if size else 3)
        reads.clear()
        empty = client.get(VISITS, params={"search": "no such patient"}).json()
        assert empty["total"] == 0 and empty["items"] == []
        assert len(reads) <= 2
    finally:
        event.remove(engine, "before_cursor_execute", count_reads)


def test_audio_authorization_separation_and_revocation(client):
    from uuid import UUID

    from starlette.websockets import WebSocketDisconnect

    from app.models.entities import Role
    from app.services.audio import HEADER, purge, result_allowed, stream_key

    login(client, "patient12")
    patient_cookie = client.cookies.get("access_token")
    item = client.get(VISITS).json()["items"][0]
    room_id = UUID(client.post(VISITS + "/" + item["id"] + "/join").json()["id"])
    room = "/api/consultations/" + str(room_id)
    deps = app.state.dependencies
    redis = deps.redis
    call = client.portal.call

    def connect(cookie, channel="audio", origin=settings.origin):
        return client.websocket_connect(
            "wss://testserver" + room + "/" + channel,
            headers={"origin": origin, "cookie": "access_token=" + cookie},
        )

    def reject(cookie, origin=settings.origin):
        with pytest.raises(WebSocketDisconnect), connect(cookie, origin):
            pytest.fail("Unexpected audio access")

    def send(ws, role, sample):
        ready = ws.receive_json()
        assert ready["role"] == role
        ws.send_bytes(
            HEADER.pack(b"MS01", 16000, 1, 16, ready["next"], ready["elapsed"])
            + sample * 3200
        )
        assert ws.receive_json()["received"] == 1
        entries = call(redis.xrevrange, stream_key(room_id, role))
        fields = entries[0][1]
        assert fields[b"role"].decode() == role
        assert fields[b"pcm"] == sample * 3200
        return fields[b"epoch"].decode()

    async def valid(epoch):
        async with deps.sessions() as db:
            return await result_allowed(db, room_id, epoch)

    reject(patient_cookie)
    login(client, "patient13")
    outsider = client.cookies.get("access_token")
    login(client)
    doctor_cookie = client.cookies.get("access_token")
    assert client.post(room + "/start").status_code == 200
    with (
        connect(doctor_cookie, "signal") as doctor,
        connect(patient_cookie, "signal") as patient,
    ):
        doctor.receive_json()
        patient.receive_json()
        pair = doctor.receive_json()["pair"]
        patient.receive_json()
        for speaker in [patient, doctor]:
            speaker.send_json({"type": "microphone", "pair": pair, "enabled": True})
        reject(doctor_cookie)
        assert client.post(room + "/consent", json={"granted": True}).status_code == 200
        reject(patient_cookie)
        login(client, "patient12")
        assert client.post(room + "/consent", json={"granted": True}).json()[
            "both_consented"
        ]
        reject(patient_cookie, "https://other.example")
        reject(outsider)
        reject("invalid")
        with connect(doctor_cookie) as a, connect(patient_cookie) as b:
            epoch = send(a, Role.DOCTOR, b"\x01\x00")
            assert send(b, Role.PATIENT, b"\xff\xff") == epoch
            assert call(valid, epoch)
            doctor.send_json({"type": "microphone", "pair": pair, "enabled": False})
            with pytest.raises(WebSocketDisconnect):
                a.receive_json()
            reject(doctor_cookie)
            assert not client.post(room + "/consent", json={"granted": False}).json()[
                "both_consented"
            ]
            with pytest.raises(WebSocketDisconnect):
                b.receive_json()
            assert not call(valid, epoch)
            for role in Role:
                assert not call(redis.exists, stream_key(room_id, role))
        reject(patient_cookie)
        assert client.post(room + "/consent", json={"granted": True}).json()[
            "both_consented"
        ]
        assert not call(valid, epoch)
        with connect(patient_cookie) as ws:
            current = send(ws, Role.PATIENT, b"\x11\x00")
            assert current != epoch
            login(client)
            assert client.post(room + "/end").status_code == 200
            assert ws.receive_json() == {"type": "flush"}
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
            assert client.get(room + "/draft-status").json()["incomplete"]
        assert call(valid, current) and not call(valid, epoch)
        assert call(redis.xlen, stream_key(room_id, Role.PATIENT)) == 1
        reject(patient_cookie)
        call(purge, redis, room_id)


def start_transcript(client, alias, doctor_alias="doctor1"):
    from uuid import UUID

    from app.models.entities import Role

    patient = login(client, alias).json()
    item = client.get(VISITS).json()["items"][0]
    room = (
        "/api/consultations/"
        + client.post(VISITS + "/" + item["id"] + "/join").json()["id"]
    )
    client.post(room + "/consent", json={"granted": True})
    doctor = login(client, doctor_alias).json()
    assert client.post(room + "/start").status_code == 200
    assert client.post(room + "/consent", json={"granted": True}).json()[
        "both_consented"
    ]
    return room, {Role.PATIENT: UUID(patient["id"]), Role.DOCTOR: UUID(doctor["id"])}


def test_transcript_access_events_order_and_replay(client):
    import json
    from uuid import UUID

    from starlette.websockets import WebSocketDisconnect

    from app.models.entities import Role
    from app.services.transcripts import append, channel

    room, users = start_transcript(client, "patient14")
    rid = UUID(room.split("/")[-1])
    path = room + "/transcript"
    url = "wss://testserver" + path
    deps = app.state.dependencies

    async def write(role, ms):
        async with deps.sessions.begin() as db:
            return await append(
                db, rid, users[role], role, str(rid), ms, 2500, "Synthetic speech"
            )

    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(url, headers={"origin": "https://invalid.test"}),
    ):
        pytest.fail("Wrong origin")
    call = client.portal.call
    with client.websocket_connect(url) as ws:
        assert ws.receive_json()["type"] == "ready"
        assert ws.receive_json()["type"] == "status"
        late = call(write, Role.PATIENT, 1200)
        assert late.sequence_number == 1
        call(
            deps.redis.publish,
            channel(rid),
            json.dumps({"type": "segment", "segment": late.model_dump(mode="json")}),
        )
        event = ws.receive_json()
        assert event["segment"]["id"] == str(late.id)
    assert call(write, Role.PATIENT, 1200) is None
    assert call(write, Role.DOCTOR, 600)
    assert call(write, Role.DOCTOR, 1200).sequence_number == 2
    assert [
        (s["start_time_ms"], s["speaker_role"]) for s in client.get(path).json()
    ] == [(600, "DOCTOR"), (1200, "DOCTOR"), (1200, "PATIENT")]
    client.post(room + "/consent", json={"granted": False})
    client.post(room + "/consent", json={"granted": True})
    assert call(write, Role.DOCTOR, 2200) is None
    for alias, code in [("patient14", 403), ("doctor2", 404)]:
        login(client, alias)
        assert client.get(path).status_code == code
        with pytest.raises(WebSocketDisconnect), client.websocket_connect(url):
            pytest.fail("Unexpected transcript access")


def test_synthetic_transcription(client, synthesize):
    """Opt in to local model inference with two overlapping, in-memory voices."""
    import os

    if os.getenv("RUN_SPEECH_TEST") != "1":
        pytest.skip(
            "Set RUN_SPEECH_TEST=1 with the worker group and espeak-ng installed"
        )

    import asyncio
    from time import monotonic
    from uuid import UUID

    from app.models.entities import Role, TranscriptSegment
    from app.services.audio import HEADER, AudioFeed, purge
    from app.workers.transcription import Recognizer, Worker

    voices = {
        Role.DOCTOR: synthesize("en-us", "Good morning. How are you feeling today?"),
        Role.PATIENT: bytes(12800)
        + synthesize("en-gb", "I have had a cough for three days."),
    }
    deps = app.state.dependencies
    worker = Worker(deps)
    worker.model = Recognizer()
    room, users = start_transcript(client, "patient15")
    rid = UUID(room.split("/")[-1])
    started = datetime.fromisoformat(client.get(room).json()["started_at"])

    async def run():
        feeds = {
            role: AudioFeed(deps.redis, rid, uid, role, str(rid), started)
            for role, uid in users.items()
        }
        for feed in feeds.values():
            await feed.open()

        async def produce():
            clock = monotonic()
            for seq, i in enumerate(
                range(0, max(map(len, voices.values())) + 44800, 6400)
            ):
                await asyncio.sleep(max(0, clock + (seq + 1) * 0.2 - monotonic()))
                for role, feed in feeds.items():
                    pcm = voices[role][i : i + 6400].ljust(6400, b"\x00")
                    await feed.ingest(
                        HEADER.pack(b"MS01", 16000, 1, 16, seq, seq * 200) + pcm
                    )

        producer = asyncio.create_task(produce())
        try:
            while not producer.done():
                for role, feed in feeds.items():
                    await worker.consume(feed.key, rid, role)
                await asyncio.sleep(0.15)
            await producer
            for role, feed in feeds.items():
                await worker.consume(feed.key, rid, role)
        finally:
            producer.cancel()
            await purge(deps.redis, rid)

    client.portal.call(run)

    async def timings():
        async with deps.sessions() as db:
            results = await db.scalars(
                select(TranscriptSegment).where(
                    TranscriptSegment.consultation_id == rid
                )
            )
            for row in results:
                print(
                    row.speaker_role,
                    row.start_time_ms,
                    row.end_time_ms,
                    "end to insert ms",
                    round((row.created_at - started).total_seconds() * 1000)
                    - row.end_time_ms,
                )

    client.portal.call(timings)
    rows = client.get(room + "/transcript").json()
    assert [r["speaker_role"] for r in rows] == ["DOCTOR", "PATIENT"]
    assert rows[1]["start_time_ms"] < rows[0]["end_time_ms"]
    assert all(row["text"].strip() for row in rows)
    assert "morning" in rows[0]["text"].lower()
    assert "days" in rows[1]["text"].lower()


def test_worker_failure_and_end_flush(client, monkeypatch):
    pytest.importorskip("faster_whisper")
    from uuid import UUID

    from app.models.entities import Role
    from app.services.audio import HEADER, AudioFeed, purge
    from app.services.transcripts import channel
    from app.workers.transcription import Worker

    class Model:
        failed = True

        async def transcribe(self, audio, sample_rate):
            if self.failed:
                raise RuntimeError("Synthetic failure")
            assert len(audio) == 6400 and sample_rate == 16000
            return "Rest today"

    room, users = start_transcript(client, "patient13")
    rid = UUID(room.split("/")[-1])
    deps = app.state.dependencies
    call = client.portal.call
    role = Role.DOCTOR
    worker = Worker(deps)
    worker.model = Model()
    import numpy as np

    monkeypatch.setattr(
        "app.workers.speech.get_vad_model", lambda: lambda audio: np.ones(7)
    )
    started = datetime.fromisoformat(client.get(room).json()["started_at"])
    feed = AudioFeed(deps.redis, rid, users[role], role, str(rid), started)
    call(feed.open)
    call(
        feed.ingest,
        HEADER.pack(b"MS01", 16000, 1, 16, 0, 0) + b"\x00\x01\x00\xff" * 1600,
    )
    call(worker.poll)
    worker.streams[feed.key].updated -= settings.vad_min_silence_ms / 1000
    call(worker.poll)
    assert call(deps.redis.get, channel(rid) + ":issue") == b"failed"
    assert client.get(room).json()["status"] == "IN_PROGRESS"
    assert client.post(room + "/end").status_code == 200
    import json
    from unittest.mock import AsyncMock

    from app.models.entities import DraftRun
    from app.services.llm import OpenAIProvider
    from app.services.progressive import finish

    async def final_id():
        async with deps.sessions() as db:
            return await db.scalar(
                select(DraftRun.id).where(DraftRun.consultation_id == rid)
            )

    mock = AsyncMock()
    monkeypatch.setattr(OpenAIProvider, "extract", mock)
    run_id = call(final_id)
    future = client.portal.start_task_soon(finish, deps, rid, users[role], run_id)
    worker.model.failed = False

    async def extract(text, **kwargs):
        last = json.loads(text)[-1]
        assert last["text"] == "Rest today"
        assert last["id"] == f"seg{len(json.loads(text)) - 1}"
        return json.dumps(
            {
                "other_rx": {
                    "value": last["text"],
                    "transcript_segment_ids": [last["id"]],
                    "needs_review": False,
                }
            }
        )

    mock.side_effect = extract
    call(worker.poll)
    worker.streams[feed.key].updated -= settings.vad_min_silence_ms / 1000
    call(worker.poll)
    future.result(timeout=5)
    assert (
        client.get(room + "/document").json()["content"]["other_rx"]["value"]
        == "Rest today"
    )
    status = client.get(room + "/draft-status").json()
    assert (
        status["revision"] == 1
        and status["incomplete"]
        and status["state"] == "completed"
    )
    assert client.get(room + "/transcript").json()[0]["text"] == "Rest today"
    login(client, "admin")
    evaluation = client.post(f"/api/admin/consultations/{rid}/evaluation").json()
    assert evaluation["evaluation_status"] == "INSUFFICIENT_EVIDENCE"
    assert evaluation["overall_score"] is None
    call(purge, deps.redis, rid)


def test_manual_document(client):
    login(client, "patient10")
    item = client.get(VISITS).json()["items"][0]
    room = (
        "/api/consultations/"
        + client.post(VISITS + "/" + item["id"] + "/join").json()["id"]
    )
    path = room + "/document"
    draft = {
        "content": {
            "complaint": {"value": "Synthetic symptom"},
            "comments": {"value": "Temperature 37 C"},
        }
    }
    for alias, code in [("patient10", 403), ("doctor2", 404)]:
        login(client, alias)
        assert client.get(path).status_code == code
        assert client.post(path, json=draft).status_code == code
        assert client.put(path, json=dict(draft, version=1)).status_code == code
    login(client)
    assert client.post(path, json=draft).status_code == 409
    assert client.post(room + "/start").status_code == 200
    assert client.get(path).json() is None
    assert (
        client.post(path, json=draft, headers={"X-CSRF-Protection": "0"}).status_code
        == 403
    )
    for bad in [
        {"unknown": {}},
        {"spo2": {"value": "101"}},
        {"temperature": {"value": "36"}},
        {"pulse": {"value": "fast"}},
        {"other_rx": {"value": "x", "state": "DENIED"}},
        {"other_rx": {"value": "x", "source": "AI"}},
        {"other_rx": {"value": "x", "locked": False}},
        {"follow_up": {"value": "x", "transcript_segment_ids": [str(uuid4())]}},
    ]:
        assert client.post(path, json={"content": bad}).status_code == 422
    assert client.post(path, json=dict(draft, status="APPROVED")).status_code == 422
    saved = client.post(path, json=draft)
    assert saved.status_code == 201
    data = saved.json()
    assert data["status"] == "DRAFT" and data["version"] == 1
    assert client.get(path).json() == data
    assert data["content"]["comments"]["locked"]
    assert data["content"]["comments"]["source"] == "MANUAL"
    assert client.post(path, json=draft).status_code == 409
    update = {"content": data["content"], "version": 1}
    update["content"]["comments"] = {"state": "MISSING"}
    assert (
        client.put(path, json=update, headers={"X-CSRF-Protection": "0"}).status_code
        == 403
    )
    updated = client.put(path, json=update).json()
    assert updated["version"] == 2
    assert updated["content"]["comments"]["locked"]
    assert client.put(path, json=dict(draft, version=1)).status_code == 409
    assert client.get(path).json() == updated
    login(client, "patient10")
    assert client.get(path).status_code == 403


def test_document_evidence_is_consultation_scoped(client):
    from uuid import UUID

    from app.models.entities import Role
    from app.services.transcripts import append

    room, users = start_transcript(client, "patient07")
    rid = UUID(room.split("/")[-1])

    async def add_segment():
        async with app.state.dependencies.sessions.begin() as db:
            return await append(
                db, rid, users[Role.DOCTOR], Role.DOCTOR, str(rid), 0, 400, "Example"
            )

    segment = client.portal.call(add_segment)
    body = {
        "content": {
            "complaint": {
                "value": "Example",
                "transcript_segment_ids": [str(segment.id)],
            }
        }
    }
    assert client.post(room + "/document", json=body).status_code == 201
    other, _ = start_transcript(client, "patient08")
    assert client.post(other + "/document", json=body).status_code == 422
    assert client.get(other + "/document").json() is None


def test_worker_skips_committed_audio_on_replay(client):
    pytest.importorskip("faster_whisper")
    from unittest.mock import AsyncMock
    from uuid import UUID

    from app.models.entities import Role
    from app.workers.transcription import Stream, Worker

    room, users = start_transcript(client, "patient16")
    rid = UUID(room.split("/")[-1])
    worker = Worker(app.state.dependencies)
    worker.model = AsyncMock()
    worker.model.transcribe.return_value = "Synthetic phrase"
    call = client.portal.call
    for role in (Role.DOCTOR, Role.DOCTOR, Role.PATIENT):
        stream = Stream(b"1-0", str(rid), users[role])
        call(worker.finalize, rid, role, stream, (0, 200, bytes(6400)))
    assert worker.model.transcribe.await_count == 2
    assert len(client.get(room + "/transcript").json()) == 2


def test_worker_ignores_invalid_stream_key(client):
    pytest.importorskip("faster_whisper")
    from app.workers.transcription import Worker

    deps = app.state.dependencies
    call = client.portal.call
    bad_key = f"ms:audio:{{{uuid4()}}}:UNKNOWN"
    call(deps.redis.xadd, bad_key, {"seq": "0"})
    try:
        worker = Worker(deps)
        call(worker.poll)
        assert bad_key not in worker.streams
    finally:
        call(deps.redis.delete, bad_key)


def test_unclear_speech_is_temporary_and_never_finalized(client):
    pytest.importorskip("faster_whisper")
    from unittest.mock import AsyncMock
    from uuid import UUID

    from app.models.entities import Role
    from app.services.transcripts import HEARTBEAT, channel
    from app.workers.transcription import Stream, Worker

    room, users = start_transcript(client, "patient17")
    rid = UUID(room.split("/")[-1])
    deps = app.state.dependencies
    worker = Worker(deps)
    worker.model = AsyncMock()
    worker.model.transcribe.side_effect = ["the " * 8, "", "흐" * 12]
    call = client.portal.call
    stream = Stream(b"1-0", str(rid), users[Role.PATIENT])
    key = channel(rid) + ":issue"
    for i in range(3):
        call(
            worker.finalize,
            rid,
            Role.PATIENT,
            stream,
            (i * 500, i * 500 + 400, bytes(12800)),
        )
        assert call(deps.redis.get, key) == b"unclear"
        assert 0 < call(deps.redis.ttl, key) <= 5
    assert client.get(room + "/transcript").json() == []
    # The isolated Redis test database has no background worker.
    call(deps.redis.set, HEARTBEAT, "ready", 6)
    with client.websocket_connect("wss://testserver" + room + "/transcript") as ws:
        assert ws.receive_json()["type"] == "ready"
        assert ws.receive_json() == {"type": "status", "state": "unclear"}
    call(deps.redis.delete, key, HEARTBEAT)


def test_ai_draft(client, monkeypatch):
    import json
    from unittest.mock import AsyncMock
    from uuid import UUID

    from app.models.entities import ConsultationConsent, Role
    from app.services.llm import OpenAIProvider
    from app.services.transcripts import append

    room, users = start_transcript(client, "patient06")
    rid = UUID(room.split("/")[-1])
    doc = room + "/document"
    generate = doc + "/generate"
    mock = AsyncMock()
    monkeypatch.setattr(OpenAIProvider, "extract", mock)
    for alias, status in [("patient06", 403), ("doctor2", 404), ("doctor1", 422)]:
        login(client, alias)
        assert client.post(generate).status_code == status
    mock.assert_not_called()

    async def add(role, start, text):
        async with app.state.dependencies.sessions.begin() as db:
            return str(
                (
                    await append(
                        db, rid, users[role], role, str(rid), start, start + 100, text
                    )
                ).id
            )

    call = client.portal.call
    doctor = call(add, Role.DOCTOR, 200, "Rest today.")
    patient = call(
        add, Role.PATIENT, 0, "Headache since Monday. patient06@example.test"
    )
    content = {"comments": {"value": "Doctor edit"}}
    assert client.post(doc, json={"content": content}).status_code == 201
    assert client.post(generate).status_code == 409
    mock.return_value = "malformed"
    assert client.post(generate + "?version=1").status_code == 502
    assert client.get(doc).json()["version"] == 1
    output = json.dumps(
        {
            key: {
                "value": value,
                "transcript_segment_ids": [ref],
                "needs_review": False,
            }
            for key, value, ref in [
                ("complaint", "Headache since Monday.", "seg0"),
                ("comments", "Monday", "seg0"),
                ("other_rx", "Rest today", "seg1"),
            ]
        }
    )
    mock.return_value = output
    # This fixture uses one rollback connection. Verify the published events here
    # and exercise concurrent authenticated delivery on the independent browser stack.
    from app.services.transcripts import channel

    events = app.state.dependencies.redis.pubsub()
    call(events.subscribe, channel(rid))
    assert call(events.get_message, False, 2)["type"] == "subscribe"
    try:
        response = client.post(generate + "?version=1")
        assert response.status_code == 200
        for name in ("ai_started", "draft_updated", "ai_completed"):
            message = call(events.get_message, True, 2)
            assert json.loads(message["data"])["type"] == name
    finally:
        call(events.aclose)
    sent = mock.call_args.args[0]
    assert [s["id"] for s in json.loads(sent)] == ["seg0", "seg1"]
    assert patient not in sent and doctor not in sent
    assert response.json()["content"]["complaint"]["transcript_segment_ids"] == [
        patient
    ]
    assert response.json()["content"]["other_rx"]["transcript_segment_ids"] == [doctor]
    assert all(x not in sent for x in ("@example", "Doctor edit", "Private", str(rid)))
    data = response.json()["content"]
    assert (
        data["comments"]["value"] == "Doctor edit"
        and data["other_rx"]["source"] == "AI"
    )
    assert response.json()["version"] == 2 and response.json()["status"] == "DRAFT"
    assert client.post(generate + "?version=2").status_code == 425
    data["other_rx"]["value"] = "Revised"
    assert client.put(doc, json={"version": 2, "content": data}).status_code == 422
    data["other_rx"].update(source="MANUAL", locked=True)
    assert client.put(doc, json={"version": 2, "content": data}).status_code == 200
    call(add, Role.PATIENT, 400, "Thank you")

    async def concurrent_edit(_, **kwargs):
        from app.models.entities import ClinicalDocument

        async with app.state.dependencies.sessions.begin() as db:
            draft = await db.scalar(
                select(ClinicalDocument).where(ClinicalDocument.consultation_id == rid)
            )
            draft.version += 1
        return output

    mock.side_effect = concurrent_edit
    assert client.post(generate + "?version=3").status_code == 409
    assert client.get(doc).json()["content"]["other_rx"]["value"] == "Revised"

    async def stale_retry(text, *, before_fallback):
        await concurrent_edit(text)
        await before_fallback()
        pytest.fail("Changed versions must stop follow-up requests")

    mock.side_effect = stale_retry
    assert client.post(generate + "?version=4").status_code == 409

    async def withdraw(_, *, before_fallback):
        async with app.state.dependencies.sessions.begin() as db:
            db.add(
                ConsultationConsent(
                    consultation_id=rid, user_id=users[Role.PATIENT], granted=False
                )
            )
        await before_fallback()
        pytest.fail("Fallback should be blocked after withdrawal")

    mock.side_effect = withdraw
    assert client.post(generate + "?version=5").status_code == 403
    assert client.get(doc).json()["version"] == 5
    status = client.get(room + "/draft-status").json()
    assert status["state"] == "failed" and status["version"] == 2


def test_progressive_coalescing_and_stale_transcript(client, monkeypatch):
    import json
    from unittest.mock import AsyncMock
    from uuid import UUID

    from fastapi import HTTPException

    from app.models.entities import Role
    from app.services import drafting, progressive
    from app.services.llm import OpenAIProvider
    from app.services.transcripts import append

    room, users = start_transcript(client, "patient18")
    rid = UUID(room.split("/")[-1])
    role = Role.PATIENT
    deps = app.state.dependencies
    doctor = users[Role.DOCTOR]
    call = client.portal.call
    monkeypatch.setattr(settings, "draft_demo_mode", True)
    monkeypatch.setattr(settings, "draft_demo_min_words", 4)
    monkeypatch.setattr(settings, "draft_max_intermediate", 1)
    mock = AsyncMock()
    monkeypatch.setattr(OpenAIProvider, "extract", mock)

    async def add(text, start):
        async with deps.sessions.begin() as db:
            return await append(
                db, rid, users[role], role, str(rid), start, start + 100, text
            )

    async def delayed(text, **kwargs):
        assert json.loads(text)[0]["id"] == "seg0"
        assert rid in drafting.busy
        async with deps.sessions() as db:
            with pytest.raises(HTTPException) as exc:
                await drafting.draft(
                    db, await db.get(User, doctor), rid, 0, mock, deps.redis
                )
            assert exc.value.status_code == 425
        await add("More details arrived", 600)
        return json.dumps(
            {
                "complaint": {
                    "value": "Since Monday",
                    "needs_review": False,
                    "transcript_segment_ids": [json.loads(text)[0]["id"]],
                }
            }
        )

    mock.side_effect = delayed
    call(add, "Since Monday", 0)
    insufficient = {}

    async def inspect_short_revision():
        await progressive.process(deps, rid, doctor, None, insufficient=insufficient)

    call(inspect_short_revision)
    assert insufficient == {rid: 1}
    mock.assert_not_called()
    call(add, "I have symptoms", 250)
    call(progressive.process, deps, rid, doctor, None)
    assert client.get(room + "/draft-status").json()["state"] == "stale"
    assert client.get(room + "/document").json() is None
    call(progressive.process, deps, rid, doctor, None)
    mock.assert_awaited_once()
    login(client, "patient18")
    assert client.get(room + "/draft-status").status_code == 403


def test_shared_budget(client, monkeypatch):
    from fastapi import HTTPException

    from app.services.llm import OpenAIProvider

    redis = app.state.dependencies.redis
    call = client.portal.call
    account = str(uuid4())
    monkeypatch.setattr(settings, "llm_requests_per_minute", 2)
    monkeypatch.setattr(settings, "llm_tokens_per_minute", 1000)
    provider = OpenAIProvider(redis)
    reservation = call(provider.reserve, account, 600)
    with pytest.raises(HTTPException) as exc:
        call(OpenAIProvider(redis).reserve, account, 401)
    assert exc.value.status_code == 429
    call(provider.settle, account, reservation, 100)
    call(provider.reserve, account, 899)
    # One token is available but both request slots are still occupied.
    with pytest.raises(HTTPException) as exc:
        call(OpenAIProvider(redis).reserve, account, 1)
    assert exc.value.status_code == 429


def test_review_approval_and_summary(client, monkeypatch):
    import json
    from unittest.mock import AsyncMock
    from uuid import UUID

    from app.models.entities import ClinicalDocumentRevision, DraftRun, Role
    from app.services.llm import OpenAIProvider
    from app.services.progressive import finish
    from app.services.transcripts import append

    room, users = start_transcript(client, "patient19", "doctor2")
    rid = UUID(room.split("/")[-1])
    doc = room + "/document"
    approve = doc + "/approve"
    review = doc + "/review"
    summary = room + "/summary"
    pdf = summary + ".pdf"
    history_url = "/api/history"
    call = client.portal.call
    deps = app.state.dependencies

    async def speech():
        async with deps.sessions.begin() as db:
            return await append(
                db,
                rid,
                users[Role.DOCTOR],
                Role.DOCTOR,
                str(rid),
                0,
                400,
                "Rest today. Follow up next week.",
            )

    segment = call(speech)
    output = {
        path: {
            "value": value,
            "transcript_segment_ids": [str(segment.id)],
            "needs_review": False,
        }
        for path, value in [("other_rx", "Rest today"), ("follow_up", "next week")]
    }
    monkeypatch.setattr(
        OpenAIProvider, "extract", AsyncMock(return_value=json.dumps(output))
    )
    initial = {
        "private_notes": {"value": "synthetic private text"},
        "examination_findings": {
            "value": "Line <test> & observation.\n" * 140 + "Last finding"
        },
        "existing_conditions": {
            "value": "Example",
            "verification_warning": "Check conflicting statements",
        },
        "allergies": [{"allergen": {"value": "synthetic allergen"}}],
    }
    from app.models.entities import ClinicalDocument
    from app.schemas.documents import ClinicalField

    async def seed_legacy():
        for key in ("private_notes", "existing_conditions", "examination_findings"):
            initial[key] = ClinicalField(**initial[key]).model_dump(
                mode="json", exclude_none=True
            )
        initial["allergies"][0]["allergen"] = ClinicalField(
            value="synthetic allergen"
        ).model_dump(mode="json", exclude_none=True)
        async with deps.sessions.begin() as db:
            db.add(ClinicalDocument(consultation_id=rid, content=initial))

    call(seed_legacy)
    assert "synthetic private text" in client.get(doc).json()["original_notes"]

    def submit(version, confirmed=True, verified=()):
        return client.post(
            approve,
            json={
                "version": version,
                "confirmed": confirmed,
                "verified_fields": verified,
            },
        )

    assert submit(1).status_code == 409
    assert client.post(room + "/end").json()["appointment"]["status"] == "UNDER_REVIEW"
    assert submit(1).status_code == 409

    async def final_id():
        async with deps.sessions() as db:
            return await db.scalar(
                select(DraftRun.id).where(DraftRun.consultation_id == rid)
            )

    call(finish, deps, rid, users[Role.DOCTOR], call(final_id))
    assert client.get(doc).json()["version"] == 2
    assert client.get(pdf).status_code == 404
    assert any(
        item["consultation_id"] == str(rid) and item["status"] != "APPROVED"
        for item in client.get(history_url).json()["items"]
    )
    login(client, "patient19")
    assert client.get(pdf).status_code == 404
    assert client.get(history_url).json()["total"] == 0
    assert client.get(summary).status_code == 404
    assert submit(2).status_code == 403
    assert (
        client.post(review, json={"version": 2, "action": "snapshot"}).status_code
        == 403
    )
    login(client)
    assert submit(2).status_code == 404
    login(client, "doctor2")
    assert submit(1).status_code == 409
    assert submit(2).status_code == 422
    assert (
        client.post(
            review,
            json={"version": 2, "path": "comments", "action": "verify"},
        ).status_code
        == 422
    )

    def act(version, action, path=None):
        response = client.post(
            review, json={"version": version, "action": action, "path": path}
        )
        assert response.status_code == 200, response.text
        return response.json()

    assert submit(2, verified=["comments", "follow_up"]).status_code == 422
    act(2, "resolve", "comments")
    assert submit(3).status_code == 422
    state = act(3, "reject", "other_rx")
    body = state["content"]
    assert body["other_rx"]["state"] == "MISSING"
    body["comments"]["value"] = body["comments"]["value"].replace(
        "synthetic allergen", "revised"
    )
    assert client.put(doc, json={"version": 4, "content": body}).status_code == 422
    body["comments"]["review_status"] = "UNREVIEWED"
    assert client.put(doc, json={"version": 4, "content": body}).status_code == 200
    assert submit(5, verified=["comments", "follow_up"]).status_code == 422
    act(5, "resolve", "comments")
    assert submit(6).status_code == 422
    saved = act(6, "snapshot")
    assert saved["status"] == "UNDER_REVIEW"
    assert submit(7, False).status_code == 422 and submit(7, "true").status_code == 422
    result = submit(7, verified=["follow_up"])
    assert result.status_code == 200, result.text
    final = result.json()
    assert final["approved_by"] == str(users[Role.DOCTOR]) and final["approved_at"]
    assert final["status"] == "APPROVED" and final["version"] == 8
    assert client.get(room).json()["appointment"]["status"] == "COMPLETED"
    assert submit(8).status_code == 409
    assert client.put(doc, json={"version": 8, "content": {}}).status_code == 409
    assert (
        client.post(review, json={"version": 8, "action": "snapshot"}).status_code
        == 409
    )
    assert client.get(doc).json() == final

    async def revisions():
        async with deps.sessions() as db:
            return (
                await db.scalars(
                    select(ClinicalDocumentRevision)
                    .where(ClinicalDocumentRevision.document_id == UUID(final["id"]))
                    .order_by(ClinicalDocumentRevision.version)
                )
            ).all()

    history = call(revisions)
    assert [(r.version, r.change_type) for r in history] == [
        (2, "AI_DRAFT"),
        (7, "DOCTOR_REVIEW"),
        (8, "APPROVAL"),
    ]
    assert (
        history[0].changed_by is None and history[-1].changed_by == users[Role.DOCTOR]
    )
    assert history[0].content["other_rx"]["value"] == "Rest today"
    from io import BytesIO

    from pypdf import PdfReader

    record = client.get(history_url).json()["items"][0]
    assert record["consultation_id"] == str(rid) and record["status"] == "APPROVED"
    assert record["duration_seconds"] >= 0
    day = (
        datetime.fromisoformat(record["started_at"])
        .astimezone(settings.app_timezone)
        .date()
    )
    params = {"search": record["patient_name"], "date": day, "page_size": 1}
    assert client.get(history_url, params=params).json()["items"] == [record]
    for override in [
        {"page": 2},
        {"search": "nonexistent"},
        {"date": day - timedelta(days=1)},
    ]:
        assert client.get(history_url, params=params | override).json()["items"] == []
    download = client.get(pdf)
    assert download.headers["content-type"] == "application/pdf"
    assert "attachment" in download.headers["content-disposition"]
    pages = [page.extract_text() for page in PdfReader(BytesIO(download.content)).pages]
    assert len(pages) > 1 and all("DEMONSTRATION ONLY" in page for page in pages)
    text = " ".join(pages)
    for expected in (
        record["doctor_name"],
        record["patient_name"],
        "Last finding",
        "next week",
        "revised",
        "Line <test> & observation.",
        "Approved",
    ):
        assert expected in text
    for excluded in (
        "private",
        "Rest today",
        "Check conflicting",
        str(segment.id),
        "REVIEWED",
        "synthetic allergen",
    ):
        assert excluded not in text
    login(client)
    assert client.get(pdf).status_code == 404
    assert record not in client.get(history_url).json()["items"]
    login(client, "patient19")
    response = client.get(summary)
    assert response.status_code == 200
    assert response.json()["content"]["follow_up"] == {
        "value": "next week",
        "state": "PRESENT",
    }
    assert all(
        key not in response.text
        for key in (
            "private",
            "verification_warning",
            "transcript_segment_ids",
            "other_rx",
            "review_status",
        )
    )
    assert client.get(doc).status_code == 403
    login(client, "patient18")
    assert client.get(summary).status_code == 404

    assert client.get(pdf).status_code == 404
    assert record not in client.get(history_url).json()["items"]
    login(client, "patient19")
    assert client.get(history_url).json()["items"] == [record]
    assert client.get(pdf).content.startswith(b"%PDF")
    client.cookies.clear()
    assert client.get(history_url).status_code == client.get(pdf).status_code == 401


def test_new_consultation_isolated_from_partial_draft(client, monkeypatch):
    import json
    from unittest.mock import AsyncMock
    from uuid import UUID

    from app.models.entities import DraftRun, Role
    from app.services.llm import OpenAIProvider
    from app.services.transcripts import append

    room, users = start_transcript(client, "patient20", "doctor2")
    rid = UUID(room.split("/")[-1])

    async def prepare():
        async with app.state.dependencies.sessions.begin() as db:
            for _ in range(4):
                db.add(
                    DraftRun(consultation_id=rid, kind="intermediate", state="failed")
                )
            return await append(
                db,
                rid,
                users[Role.PATIENT],
                Role.PATIENT,
                str(rid),
                0,
                1000,
                "Blood pressure is 125 by 75.",
            )

    row = client.portal.call(prepare)
    output = {
        key: {
            "value": value,
            "transcript_segment_ids": [str(row.id)],
            "needs_review": False,
        }
        for key, value in [
            ("comments", "Blood pressure 125/75."),
            ("diagnosis", "Unstated"),
        ]
    }
    monkeypatch.setattr(
        OpenAIProvider, "extract", AsyncMock(return_value=json.dumps(output))
    )
    doc = client.post(room + "/document/generate").json()
    assert doc["content"]["comments"]["value"] == "Blood pressure 125/75."
    assert "diagnosis" not in doc["content"]
    assert client.get(room + "/draft-status").json()["skipped_fields"] == ["diagnosis"]
    fresh = room + "/end?new_appointment=true"
    login(client, "patient20")
    assert client.post(fresh).status_code == 403
    login(client)
    assert client.post(fresh).status_code == 404
    login(client, "doctor2")
    assert client.post(fresh).status_code == 200
    assert client.post(fresh).status_code == 409
    assert client.get(room + "/document").json() == doc
    assert len(client.get(room + "/transcript").json()) == 1
    login(client, "patient20")
    visits = client.get(VISITS + "?active_only=true").json()
    assert visits["total"] == 1
    joined = client.post(VISITS + "/" + visits["items"][0]["id"] + "/join").json()
    new = "/api/consultations/" + joined["id"]
    assert new != room and joined["my_consent"] is None
    login(client, "doctor2")
    started = client.post(new + "/start").json()
    assert not started["both_consented"] and started["my_consent"] is None
    assert client.get(new + "/transcript").json() == []
    assert client.get(new + "/document").json() is None
    status = client.get(new + "/draft-status").json()
    assert (
        status["state"] == "idle"
        and status["revision"] == 0
        and status["skipped_fields"] == []
    )


def test_evaluation_lifecycle(client, monkeypatch, trace_export):
    import json
    from unittest.mock import AsyncMock

    from test_evaluation import response, turns_for

    from app.models.entities import (
        Consultation,
        ConsultationConsent,
        ConsultationEvaluation,
        ConsultationStatus,
        DoctorProfile,
        DraftRun,
        PatientProfile,
        Status,
    )
    from app.services import evaluation, progressive
    from app.services.llm import OpenAIProvider

    deps = app.state.dependencies
    call = client.portal.call
    room = uuid4()

    async def prepare():
        async with deps.sessions.begin() as db:
            doctor = await db.scalar(
                select(DoctorProfile).where(
                    DoctorProfile.registration_number == "DEMO-1"
                )
            )
            patient = await db.scalar(select(PatientProfile).limit(1))
            end = datetime.now(settings.app_timezone)
            start = end - timedelta(minutes=5)
            visit = Appointment(
                doctor_id=doctor.id,
                patient_id=patient.id,
                scheduled_start=start,
                scheduled_end=end,
                reason_for_visit="Synthetic quality test",
                status=Status.UNDER_REVIEW,
            )
            db.add(visit)
            await db.flush()
            db.add(
                Consultation(
                    id=room,
                    appointment_id=visit.id,
                    started_at=start,
                    ended_at=end,
                    status=ConsultationStatus.ENDED,
                )
            )
            await db.flush()
            for uid in (doctor.user_id, patient.user_id):
                db.add(
                    ConsultationConsent(consultation_id=room, user_id=uid, granted=True)
                )
            rows = turns_for("good")
            for i, row in enumerate(rows):
                row.consultation_id = room
                row.participant_id = doctor.user_id if i % 2 == 0 else patient.user_id
                row.sequence_number = i + 1
                row.start_time_ms = i * 1000
                row.end_time_ms = i * 1000 + 900
                db.add(row)
            run = DraftRun(consultation_id=room, kind="final", state="queued")
            db.add(run)
            await db.flush()
            return doctor.id, doctor.user_id, run.id, rows[2].id, len(rows)

    doctor, uid, run, ref, count = call(prepare)
    monkeypatch.setattr(progressive, "drained", AsyncMock(return_value=True))
    monkeypatch.setattr(
        progressive.drafting,
        "draft",
        AsyncMock(side_effect=RuntimeError("draft failed")),
    )
    provider = AsyncMock(side_effect=TimeoutError())
    monkeypatch.setattr(OpenAIProvider, "evaluate", provider)
    call(progressive.process, deps, room, uid, run)
    provider.assert_not_called()

    async def duplicate():
        async with deps.sessions.begin() as db:
            assert (
                await db.scalar(
                    select(ConsultationEvaluation.evaluation_status).where(
                        ConsultationEvaluation.consultation_id == room
                    )
                )
                == "QUEUED"
            )
            await evaluation.enqueue(db, room, count, False)
            return await db.scalar(
                select(func.count())
                .select_from(ConsultationEvaluation)
                .where(ConsultationEvaluation.consultation_id == room)
            )

    assert call(duplicate) == 1

    async def set_draft_state(state):
        async with deps.sessions.begin() as db:
            draft = await db.get(DraftRun, run)
            draft.state = state

    call(set_draft_state, "processing")
    call(evaluation.evaluate_next, deps)
    provider.assert_not_called()
    call(set_draft_state, "failed")
    call(evaluation.evaluate_next, deps)
    assert provider.await_count == 1
    url = f"/api/admin/consultations/{room}/evaluation"
    login(client, "doctor1")
    assert client.post(url).status_code == 403
    assert client.post(url + "/retry").status_code == 403
    login(client, "admin")
    assert client.post(url).json()["evaluation_status"] == "FAILED"
    assert client.post(url + "/retry").status_code == 202
    assert client.post(url + "/retry").status_code == 409
    provider.side_effect = None
    data = response()
    data["parameters"][6].update(status="NOT_APPLICABLE", score=None)
    provider.return_value = json.dumps(data)
    call(evaluation.evaluate_next, deps)
    call(evaluation.evaluate_next, deps)
    assert provider.await_count == 2
    spans = trace_export()
    assert [span.name for span in spans] == [
        "doctor-quality-evaluation",
        "validate-doctor-quality",
        "doctor-quality-evaluation",
    ]
    assert all(span.attributes["session.id"] == str(room) for span in spans)
    assert spans[0].attributes["langfuse.observation.level"] == "ERROR"
    result = client.post(url).json()
    assert (
        result["context"][result["turn_order"][3]]["text"] == turns_for("good")[3].text
    )
    assert result["doctor"]["id"] == str(doctor)
    assert result["patient"]["name"]
    assert result["overall_score"] == 8
    assert result["segments"][str(ref)] == {
        "speaker": "DOCTOR",
        "text": turns_for("good")[2].text,
        "start_time_ms": 2000,
        "end_time_ms": 2900,
    }
    assert client.post(url + "/retry").status_code == 409
    averages = client.post(f"/api/admin/doctors/{doctor}/evaluation").json()
    assert averages["overall_score"] == 8 and averages["consultations"] == 1
    assert (
        averages["parameters"]["empathy"] == 8
        and "treatment" not in averages["parameters"]
    )

    dashboard = client.post(
        "/api/admin/quality/dashboard", json={"doctor_id": str(doctor)}
    ).json()
    for metric in ("evaluated", "coverage", "flags", "pending"):
        response = client.post(
            "/api/admin/quality/consultations",
            json={"doctor_id": str(doctor), "metric": metric},
        )
        assert response.status_code == 200
        key = "total" if metric == "coverage" else metric
        assert response.json()["total"] == dashboard["metrics"][key]
    assert dashboard["metrics"]["score"] == averages["overall_score"]
    assert {
        p["name"]: p["score"] for p in dashboard["parameters"] if p["count"]
    } == averages["parameters"]

    async def append_foreign_turn():
        from app.models.entities import TranscriptSegment

        async with deps.sessions.begin() as db:
            db.add(
                TranscriptSegment(
                    consultation_id=room,
                    participant_id=uid,
                    speaker_role="PATIENT",
                    text="Invalid participant",
                    start_time_ms=20000,
                    end_time_ms=20500,
                    sequence_number=100,
                )
            )
            await evaluation.enqueue(db, room, count + 1, False)

    call(append_foreign_turn)
    assert (
        client.post(f"/api/admin/doctors/{doctor}/evaluation").json()["consultations"]
        == 0
    )
    assert (
        client.post(
            "/api/admin/quality/dashboard", json={"doctor_id": str(doctor)}
        ).json()["metrics"]["evaluated"]
        == 0
    )
    call(evaluation.evaluate_next, deps)
    assert provider.await_count == 2
    assert client.post(url).json()["evaluation_status"] == "INSUFFICIENT_EVIDENCE"


def test_admin_portal(client, monkeypatch):
    from app.models.entities import (
        AdminAccess,
        ClinicalDocument,
        Consultation,
        ConsultationStatus,
        DoctorProfile,
        DocumentStatus,
        PatientProfile,
        Role,
        Status,
        TranscriptSegment,
    )

    prefix = "/api/admin/"
    room = uuid4()
    day = "2042-04-02"
    start = datetime.fromisoformat(day + "T09:30").replace(tzinfo=settings.app_timezone)
    filters = {"start": day, "end": day}

    def request(path, **data):
        return client.post(prefix + path, json=data)

    async def prepare():
        async with app.state.dependencies.sessions.begin() as db:
            visit = await db.scalar(select(Appointment).order_by(Appointment.id))
            doctor = await db.get(DoctorProfile, visit.doctor_id)
            patient = await db.get(PatientProfile, visit.patient_id)
            for status in (
                Status.COMPLETED,
                Status.WAITING,
                Status.CANCELLED,
                Status.IN_PROGRESS,
            ):
                appointment = Appointment(
                    patient_id=patient.id,
                    doctor_id=doctor.id,
                    scheduled_start=start,
                    scheduled_end=start + timedelta(minutes=15),
                    status=status,
                    reason_for_visit="Synthetic check",
                )
                db.add(appointment)
                await db.flush()
                if status == Status.IN_PROGRESS:
                    db.add(
                        Consultation(
                            appointment_id=appointment.id,
                            started_at=start,
                            status=ConsultationStatus.IN_PROGRESS,
                        )
                    )
                if status == Status.COMPLETED:
                    db.add(
                        Consultation(
                            id=room,
                            appointment_id=appointment.id,
                            started_at=start,
                            ended_at=start + timedelta(minutes=5),
                            status=ConsultationStatus.ENDED,
                        )
                    )
                    await db.flush()
                    db.add(
                        ClinicalDocument(
                            consultation_id=room,
                            content={},
                            status=DocumentStatus.APPROVED,
                            approved_at=start + timedelta(minutes=7),
                            approved_by=doctor.user_id,
                        )
                    )
                    db.add(
                        TranscriptSegment(
                            consultation_id=room,
                            participant_id=patient.user_id,
                            speaker_role=Role.PATIENT,
                            text="Synthetic speech",
                            start_time_ms=5,
                            end_time_ms=100,
                            sequence_number=1,
                        )
                    )
            return str(doctor.id), doctor.specialization, str(patient.id)

    async def restrict():
        async with app.state.dependencies.sessions.begin() as db:
            reviewer = await db.scalar(select(User).where(User.role == Role.ADMIN))
            assert await db.scalar(
                select(AdminAccess.id).where(
                    AdminAccess.record_id == room,
                    AdminAccess.reviewer_id == reviewer.id,
                    AdminAccess.action == "clinical_review",
                )
            )
            reviewer.can_review = False

    assert request("overview").status_code == 401
    for alias in ("doctor1", "patient01"):
        login(client, alias)
        assert request("overview").status_code == 403
    doctor, specialization, patient = client.portal.call(prepare)
    assert login(client, "admin").status_code == 200
    assert request("options").json()["reviewer"]
    data = request(
        "overview", **filters, doctor_id=doctor, specialization=specialization
    ).json()
    assert data["metrics"] == {
        "total": 2,
        "completed": 1,
        "ongoing": 1,
        "waiting": 1,
        "cancelled": 1,
        "unique": 1,
        "active": 1,
        "duration": 300,
        "documentation": 120,
    }
    assert data["hours"] == [{"name": 9, "count": 2}]
    assert data["daily"] == [{"name": day, "count": 2, "duration": 300}]
    assert (
        request("overview", **filters, specialization="absent").json()["metrics"][
            "total"
        ]
        == 0
    )
    assert request("overview", start=day, end="2020-01-01").status_code == 422
    assert request("overview", start="0001-01-01").status_code == 422
    assert request("overview", specialization="invalid\x00value").status_code == 422
    assert (
        request("quality/consultations", doctor_min=9, doctor_max=5).status_code == 422
    )
    assert request("consultations", **filters, page=3, page_size=1).json() == {
        "items": [],
        "page_size": 1,
        "page": 3,
        "total": 2,
    }
    assert data["doctors"][0]["count"] == 2
    assert {r["name"]: r["count"] for r in data["statuses"]} == {
        "ENDED": 1,
        "IN_PROGRESS": 1,
    }
    assert sum(x["count"] for x in data["daily"]) == data["metrics"]["total"]
    assert (
        request("doctors", **filters, search=specialization).json()["items"][0][
            "documentation"
        ]
        == 120
    )
    assert (
        request("patients", **filters, search=patient).json()["items"][0]["total"] == 2
    )
    pages = [
        request(
            "consultations",
            **filters,
            patient_id=patient,
            page_size=1,
            page=page,
            sort="id",
        ).json()
        for page in (1, 2)
    ]
    assert all(page["total"] == 2 and len(page["items"]) == 1 for page in pages)
    assert pages[0]["items"][0]["id"] < pages[1]["items"][0]["id"]
    assert request("consultations", sort="invalid").status_code == 422
    assert (
        request("overview", **filters, doctor_id=str(uuid4())).json()["metrics"][
            "total"
        ]
        == 0
    )
    assert request(
        "consultations", **filters, search="SYNTHETIC", status="ENDED"
    ).json()["items"][0]["id"] == str(room)
    path = "consultations/" + str(room)
    assert request(path).json()["segments"][0]["text"] == "Synthetic speech"
    client.portal.call(restrict)
    assert request(path).status_code == 403
    assert request(path + "/evaluation").status_code == 403
    assert request(path + "/evaluation/retry").status_code == 403
    assert request("quality/dashboard").status_code == 403
    assert request("quality/consultations").status_code == 403
    assert (
        request(
            path + "/evaluation/review", evaluation_id=str(uuid4()), action="FLAG"
        ).status_code
        == 403
    )
    assert "name" not in request("patients", **filters).json()["items"][0]
    assert "reason" not in request("consultations", **filters).json()["items"][0]
    assert request("consultations", search="synthetic").json()["total"] == 0
    monkeypatch.setattr(settings, "app_env", "production")
    assert request("options").status_code == 401
    assert login(client, "admin").status_code == 401


def test_quality_dashboard(client):
    from app.models.entities import Role
    from app.seed_quality import seed as quality_seed

    async def fixtures():
        async with app.state.dependencies.sessions.begin() as db:
            user = await db.scalar(select(User).where(User.role == Role.ADMIN))
            user.can_review = True
            await quality_seed(db)
            await quality_seed(db)

    base = "/api/admin/quality/"

    def dashboard(**filters):
        return client.post(base + "dashboard", json={"simulated": True, **filters})

    assert dashboard().status_code == 401
    login(client, "doctor1")
    assert dashboard().status_code == 403
    login(client, "doctor2")
    assigned = {row["patient"]["id"] for row in client.get(VISITS).json()["items"]}
    login(client, "doctor1")
    before = client.get(VISITS).json()["total"]
    history = client.get("/api/history").json()["total"]
    client.portal.call(fixtures)
    assert client.get(VISITS).json()["total"] == before
    assert client.get("/api/history").json()["total"] == history
    login(client, "admin")
    assert client.get(VISITS).status_code == 403
    data = dashboard().json()
    assert data["metrics"]["total"] == 16 and data["metrics"]["evaluated"] == 15
    second = next(d for d in data["doctors"]["items"] if d["total"] == 4)
    demo = client.post(
        base + "consultations", json={"simulated": True, "doctor_id": second["id"]}
    ).json()
    unassigned = next(
        row["patient_id"] for row in demo["items"] if row["patient_id"] not in assigned
    )
    login(client, "doctor2")
    assert client.get(PATIENTS + unassigned).status_code == 404
    login(client, "admin")
    assert len(data["trend"]) == 15
    for day in data["trend"]:
        visits = client.post(
            base + "consultations", json={"simulated": True, "day": day["name"]}
        ).json()
        assert visits["total"] == 1 and visits["items"][0]["score"] == day["score"]
    assert (
        dashboard(simulated=False).json()["metrics"]["total"]
        == client.post("/api/admin/overview", json={}).json()["metrics"]["completed"]
    )
    assert data["metrics"]["score"] == pytest.approx(
        sum(entry["score"] * entry["evaluated"] for entry in data["doctors"]["items"])
        / 15
    )
    assert sum(band["count"] for band in data["distribution"]) == 16
    assert (
        client.post(
            base + "consultations", json={"doctor_min": 7.9, "simulated": True}
        ).json()["total"]
        == 4
    )
    assert (
        client.post(
            base + "consultations", json={"band": "Unrated", "simulated": True}
        ).json()["total"]
        == 1
    )
    actual = dashboard(simulated=False).json()
    assert actual["metrics"]["evaluated"] < 15
    assert (
        dashboard(simulated=False, minimum=0).json()["metrics"]["evaluated"]
        == actual["metrics"]["evaluated"]
    )
    doctor = dashboard(search="MAYA", specialization="General Medicine").json()[
        "doctors"
    ]["items"][0]
    assert doctor["total"] == 12
    assert dashboard(minimum=10).json()["doctors"]["total"] == 0
    assert (
        dashboard(sort="score", descending=True, page_size=1, page=2).json()["doctors"][
            "items"
        ][0]["score"]
        <= dashboard(sort="score", descending=True).json()["doctors"]["items"][0][
            "score"
        ]
    )
    single = dashboard(doctor_id=doctor["id"]).json()
    assert single["strengths"][0]["count"] == 12
    filters = {"simulated": True, "doctor_id": doctor["id"], "parameter": "empathy"}
    visits = client.post(
        base + "consultations", json={**filters, "page_size": 20}
    ).json()
    assert visits["total"] == 12
    values = [row["score"] for row in visits["items"]]
    assert values == sorted(values)
    empathy = next(p for p in single["parameters"] if p["name"] == "empathy")
    assert empathy["score"] == sum(values) / 12 and empathy["low"] == 3
    assert (
        client.post(base + "consultations", json={**filters, "maximum": 4}).json()[
            "total"
        ]
        == 3
    )
    first = visits["items"][0]
    url = f"/api/admin/consultations/{first['id']}/evaluation"
    report = client.post(url).json()
    assert report["simulated"]
    original = client.post(f"/api/admin/consultations/{first['id']}").json()
    by_id = {row["id"]: row for row in original["segments"]}
    for key, excerpt in (report["segments"] | report["context"]).items():
        row = by_id[key]
        assert excerpt == {
            "speaker": row["speaker_role"],
            "text": row["text"],
            "start_time_ms": row["start_time_ms"],
            "end_time_ms": row["end_time_ms"],
        }
    login(client, "doctor1")
    assert client.get(f"/api/consultations/{first['id']}/transcript").status_code == 404
    login(client, "admin")
    assert report["overall_score"] == round(
        sum(
            p["score"] * weight
            for p, weight in zip(
                report["evaluation_details"]["parameters"],
                [15, 10, 15, 10, 10, 10, 15, 10, 5],
                strict=True,
            )
        )
        / 100,
        2,
    )
    ref = report["evaluation_details"]["parameters"][1]["evidence"][0]["segment_ids"][0]
    assert report["segments"][ref]["start_time_ms"] == 18000
    assert report["segments"][ref]["speaker"] == "PATIENT"
    body = {"evaluation_id": report["id"], "action": "FLAG"}
    assert (
        client.post(
            url + "/review", json={**body, "evaluation_id": str(uuid4())}
        ).status_code
        == 409
    )
    for action in ["FLAG", "COMMENT", "DISPUTE", "CONFIRM", "COMPLETE"]:
        assert (
            client.post(
                url + "/review",
                json={**body, "action": action, "comment": "Synthetic review"},
            ).status_code
            == 204
        )
    after = client.post(url).json()
    assert (
        len(after["reviews"]) == 5 and after["overall_score"] == report["overall_score"]
    )
    assert dashboard(review="completed").json()["metrics"]["total"] == 1
    assert dashboard(start="2050-01-01").json()["metrics"]["total"] == 0
    login(client, "patient01")
    assert client.post(url + "/review", json=body).status_code == 403
