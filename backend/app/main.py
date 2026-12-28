import asyncio
import json
import logging
from contextlib import asynccontextmanager
from time import monotonic
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import admin, appointments, auth, consultations
from app.api.health import router
from app.core.settings import settings
from app.services import tracing
from app.services.health import Dependencies
from app.services.progressive import scheduler
from app.websocket import audio, signaling, transcript

logger = logging.getLogger("mediscribe")
logger.addHandler(logging.StreamHandler())
logger.setLevel(logging.INFO)
logger.propagate = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.dependencies = Dependencies(settings)
    await asyncio.to_thread(tracing.client)
    task = asyncio.create_task(scheduler(app.state.dependencies))
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await app.state.dependencies.close()
        await asyncio.to_thread(tracing.flush)


app = FastAPI(title="MediScribe AI", lifespan=lifespan)
app.include_router(router)
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(appointments.router)
app.include_router(consultations.router)
app.include_router(signaling.router)
app.include_router(audio.router)
app.include_router(transcript.router)


@app.middleware("http")
async def observe(request: Request, call_next):
    request_id = uuid4().hex
    start = monotonic()
    try:
        response = await call_next(request)
    except Exception:  # noqa: BLE001 - sanitize unexpected failures at the HTTP boundary
        response = JSONResponse({"detail": "Internal server error"}, status_code=500)
    response.headers["X-Request-ID"] = request_id
    response.headers["Cache-Control"] = "no-store"
    logger.info(
        json.dumps(
            {
                "event": "request",
                "id": request_id,
                "status": response.status_code,
                "route": getattr(request.scope.get("route"), "name", "unknown"),
                "duration_ms": round((monotonic() - start) * 1000, 1),
            }
        )
    )
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.origin],
    allow_methods=["GET", "POST", "PUT"],
    allow_credentials=True,
    allow_headers=["X-CSRF-Protection"],
)


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError) -> JSONResponse:
    # FastAPI validation errors can include the submitted password.
    errors = [{"loc": error["loc"], "type": error["type"]} for error in exc.errors()]
    return JSONResponse({"detail": errors}, status_code=422)
