"""Service boundaries for media, transcript and documentation workflows."""

from collections.abc import Awaitable, Callable
from typing import Protocol
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Role
from app.schemas.api import Segment


class AudioIngestion(Protocol):
    """One authenticated participant and consent epoch per instance."""

    async def ingest(self, packet: bytes) -> bool: ...


class SpeechRecognition(Protocol):
    async def transcribe(self, audio: bytes, sample_rate: int) -> str: ...


class TranscriptProcessing(Protocol):
    async def __call__(
        self,
        db: AsyncSession,
        room: UUID,
        participant: UUID,
        role: Role,
        epoch: str,
        start: int,
        end: int,
        text: str,
    ) -> Segment | None: ...


class LLMInference(Protocol):
    async def extract(
        self,
        transcript: str,
        *,
        before_fallback: Callable[[], Awaitable[None]] | None = None,
    ) -> str: ...


class ClinicalDocumentation(Protocol):
    async def draft(self, consultation: UUID) -> BaseModel: ...


class PDFGeneration(Protocol):
    async def render(self, approved_summary: BaseModel) -> bytes: ...
