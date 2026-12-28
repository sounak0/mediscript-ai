import subprocess
import wave
from io import BytesIO

import pytest


@pytest.fixture
def synthesize():
    """Generate synthetic mono PCM in memory for opt-in speech tests."""

    def generate(lang: str, text: str, gain: float = 1.0) -> bytes:
        import numpy as np

        data = subprocess.check_output(
            ["espeak-ng", "--stdout", "-s", "145", "-v", lang, text]
        )
        with wave.open(BytesIO(data)) as wav:
            raw = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
            samples = np.interp(
                np.arange(0, len(raw), wav.getframerate() / 16000),
                np.arange(len(raw)),
                raw,
            )
        return (samples * gain).astype("<i2").tobytes()

    return generate


@pytest.fixture(scope="session", autouse=True)
def isolate_drafting():
    # No TestClient lifespan should schedule jobs against a developer's database.
    from unittest.mock import AsyncMock, patch

    # Never send test observations to a configured Cloud account.
    with (
        patch("app.main.scheduler", new=AsyncMock()),
        patch("app.services.tracing.client", return_value=None),
    ):
        yield


@pytest.fixture
def trace_export(monkeypatch):
    from uuid import uuid4

    from langfuse import Langfuse
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )

    from app.services import tracing

    exporter = InMemorySpanExporter()
    sdk = Langfuse(
        public_key="pk-lf-" + uuid4().hex,
        secret_key=uuid4().hex,
        span_exporter=exporter,
        mask=tracing.mask,
    )
    monkeypatch.setattr(tracing, "client", lambda: sdk)

    def observations():
        sdk.flush()
        return exporter.get_finished_spans()

    return observations
