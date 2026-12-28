"""Best-effort Langfuse observations. Never send provider exception bodies."""

from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, suppress
from functools import lru_cache
from time import perf_counter
from typing import Any
from uuid import UUID

from pydantic import SecretStr, ValidationError

from app.core.settings import settings


def mask(*, data: Any) -> Any:
    """Keep configured credentials out of opt-in payloads as well as metadata."""
    if isinstance(data, dict):
        return {k: mask(data=v) for k, v in data.items()}
    if isinstance(data, list):
        return [mask(data=v) for v in data]
    if isinstance(data, str):
        for secret in vars(settings).values():
            if isinstance(secret, SecretStr) and (value := secret.get_secret_value()):
                data = data.replace(value, "[redacted]")
    return data


@lru_cache(maxsize=1)
def client() -> Any:
    public = settings.langfuse_public_key.get_secret_value().strip()
    secret = settings.langfuse_secret_key.get_secret_value().strip()
    url = settings.langfuse_base_url.rstrip("/")
    if (
        not settings.langfuse_enabled
        or not public
        or not secret
        or url
        not in {
            "https://cloud.langfuse.com",
            "https://us.cloud.langfuse.com",
            "https://jp.cloud.langfuse.com",
            "https://hipaa.cloud.langfuse.com",
        }
    ):
        return None
    with suppress(Exception):
        from langfuse import Langfuse

        return Langfuse(
            public_key=public, secret_key=secret, base_url=url, timeout=5, mask=mask
        )
    return None


def capture() -> bool:
    return settings.app_env == "development" and settings.langfuse_capture_content


def parsed(value: Any) -> None:
    if capture() and (sdk := client()):
        with suppress(Exception):
            sdk.update_current_span(input=value)


def rejection(field: str, reason: str) -> None:
    # Both names and reason codes are application-defined, never exception strings.
    if sdk := client():
        with suppress(Exception):
            sdk.update_current_span(metadata={f"rejected_{field}": reason})


def validated(span: Any, value: Any) -> None:
    if span and capture():
        with suppress(Exception):
            span.update(output=value)


def response(span: Any, result: Any) -> None:
    if span is None:
        return
    with suppress(Exception):
        usage = result.usage
        tokens = {
            key: count
            for key, count in (
                ("input", getattr(usage, "prompt_tokens", None)),
                ("output", getattr(usage, "completion_tokens", None)),
                ("total", getattr(usage, "total_tokens", None)),
            )
            if isinstance(count, int)
        }
        choice = result.choices[0] if result.choices else None
        span.update(
            usage_details=tokens or None,
            output=choice.message.content if capture() and choice else None,
            metadata={"finish_reason": choice.finish_reason if choice else "empty"},
        )


@contextmanager
def observe(
    name: str,
    *,
    room: UUID | None = None,
    rejected: set[str] | None = None,
    messages: list | None = None,
    model: str | None = None,
    **metadata: Any,
) -> Iterator[Any]:
    sdk = client()
    if sdk is None:
        yield None
        return
    stack = ExitStack()
    span = None
    with suppress(Exception):
        from langfuse import propagate_attributes

        if room:
            stack.enter_context(
                propagate_attributes(session_id=str(room), trace_name=name)
            )
        span = stack.enter_context(
            sdk.start_as_current_observation(
                name=name,
                as_type="generation" if model else "chain",
                model=model,
                input=messages if capture() else None,
                metadata=metadata,
            )
        )
    start = perf_counter()
    error = None
    try:
        yield span
    except BaseException as exc:
        error = type(exc).__name__
        with suppress(Exception):
            metadata["http_status"] = getattr(exc, "status_code", None)
            if isinstance(exc, ValidationError):
                metadata["validation_errors"] = sorted(
                    {
                        e["type"]
                        for e in exc.errors(
                            include_input=False,
                            include_context=False,
                            include_url=False,
                        )
                    }
                )
        raise
    finally:
        # Close normally so OpenTelemetry never records raw exception text or stack.
        with suppress(Exception):
            if span:
                if rejected:
                    metadata["rejected_fields"] = sorted(rejected)
                    metadata["validation_errors"] = (
                        "Unsupported, invalid or conflicting evidence"
                    )
                metadata["latency_ms"] = round((perf_counter() - start) * 1000, 2)
                metadata["status"] = (
                    "failed" if error else "partial" if rejected else "completed"
                )
                span.update(
                    metadata=metadata,
                    level="ERROR" if error else "WARNING" if rejected else "DEFAULT",
                    status_message=error
                    or ("Validation rejected fields" if rejected else None),
                )
        with suppress(Exception):
            stack.close()


def flush() -> None:
    with suppress(Exception):
        if sdk := client():
            sdk.flush()
