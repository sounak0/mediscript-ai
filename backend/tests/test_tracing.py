import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from openai import APIStatusError
from pydantic import SecretStr

from app.core.settings import settings
from app.services import llm, tracing
from app.services.clinical_prompt import SYSTEM

PREFIX = "langfuse.observation."


@pytest.mark.parametrize(
    ("env", "capture"),
    [("development", False), ("production", True), ("development", True)],
)
def test_session_and_privacy(trace_export, monkeypatch, env, capture):
    monkeypatch.setattr(settings, "app_env", env)
    monkeypatch.setattr(settings, "langfuse_capture_content", capture)
    monkeypatch.setattr(settings, "groq_api_key", SecretStr("synthetic-key"))
    room = uuid4()
    with (
        tracing.observe("clinical-draft-intermediate", room=room),
        tracing.observe("validate-clinical-facts", rejected={"diagnosis"}) as span,
    ):
        tracing.parsed({"text": "test-input synthetic-key"})
        tracing.validated(span, {"text": "test-output"})
    spans = trace_export()
    assert len(spans) == 2 and {s.attributes["session.id"] for s in spans} == {
        str(room)
    }
    assert len({s.context.trace_id for s in spans}) == 1
    attrs = spans[0].attributes
    assert "diagnosis" in attrs[PREFIX + "metadata.rejected_fields"]
    assert "synthetic-key" not in str(attrs)
    for key in ("input", "output"):
        if env == "development" and capture:
            assert "test-" + key in attrs[PREFIX + key]
        else:
            assert PREFIX + key not in attrs


def test_provider_retry_and_failure_privacy(trace_export, monkeypatch):
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "langfuse_capture_content", True)
    monkeypatch.setattr(settings, "llm_provider", "groq")
    monkeypatch.setattr(settings, "llm_base_url", "https://api.groq.com/openai/v1")
    monkeypatch.setattr(settings, "groq_api_key", SecretStr("private-test-key"))
    monkeypatch.setattr(settings, "nvidia_api_key", SecretStr(""))
    monkeypatch.setattr(settings, "llm_max_retries", 1)
    api = AsyncMock()
    api.__aenter__.return_value = api
    monkeypatch.setattr(llm, "AsyncOpenAI", Mock(return_value=api))
    raw = '{"complaint":[]}'
    api.chat.completions.create.side_effect = [
        APIStatusError(
            "private-failure-body",
            response=SimpleNamespace(status_code=500, request=None, headers={}),
            body=None,
        ),
        SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=raw), finish_reason="stop"
                )
            ],
            usage=SimpleNamespace(
                prompt_tokens=12, completion_tokens=6, total_tokens=18
            ),
        ),
    ]
    with tracing.observe("clinical-draft-manual", room=uuid4()):
        assert (
            asyncio.run(
                llm.OpenAIProvider().extract("synthetic", before_fallback=AsyncMock())
            )
            == raw
        )
    failed, success, root = trace_export()
    assert failed.attributes[PREFIX + "level"] == "ERROR"
    assert not failed.events and "private-failure-body" not in str(failed.attributes)
    assert success.parent.span_id == root.context.span_id
    attrs = success.attributes
    assert attrs[PREFIX + "metadata.retry_count"] == 1
    assert float(attrs[PREFIX + "metadata.latency_ms"]) >= 0
    assert json.loads(attrs[PREFIX + "usage_details"]) == {
        "input": 12,
        "output": 6,
        "total": 18,
    }
    assert [m["content"] for m in json.loads(attrs[PREFIX + "input"])] == [
        SYSTEM,
        "synthetic",
    ]
    assert attrs[PREFIX + "output"] == raw


def test_unavailable_sdk_preserves_execution(monkeypatch):
    sdk = Mock()
    sdk.start_as_current_observation.side_effect = RuntimeError("unavailable")
    monkeypatch.setattr(tracing, "client", lambda: sdk)
    with tracing.observe("clinical-draft-final", room=uuid4()) as span:
        assert span is None
    with (
        pytest.raises(ValueError, match="original"),
        tracing.observe("clinical_facts", model="test"),
    ):
        raise ValueError("original")


def test_invalid_json_does_not_expose_payload(trace_export, monkeypatch):
    monkeypatch.setattr(settings, "langfuse_capture_content", False)
    with (
        pytest.raises(json.JSONDecodeError),
        tracing.observe("validate-clinical-facts"),
    ):
        json.loads("sensitive synthetic example")
    (span,) = trace_export()
    assert span.attributes[PREFIX + "status_message"] == "JSONDecodeError"
    assert not span.events and "sensitive" not in str(span.attributes)
