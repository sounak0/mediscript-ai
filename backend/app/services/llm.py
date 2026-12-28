import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import HTTPException
from openai import (
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    BadRequestError,
    OpenAIError,
    RateLimitError,
)
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.settings import settings
from app.services import tracing
from app.services.clinical_prompt import SYSTEM, Extraction

logger = logging.getLogger("mediscribe")

# Reserve each outbound request atomically across all consultations and retries.
_RESERVE = """
local t = redis.call('TIME')
local now = t[1] * 1000 + math.floor(t[2]/1000)
redis.call('ZREMRANGEBYSCORE',KEYS[1],'-inf',now-60000)
local used = redis.call('ZRANGE',KEYS[1],0,-1)
if #used >= tonumber(ARGV[1]) then return 0 end
local total = tonumber(ARGV[3])
for _,item in ipairs(used) do total = total + tonumber(string.match(item,'^%d+')) end
if total > tonumber(ARGV[2]) then return 0 end
redis.call('ZADD',KEYS[1],now,ARGV[3]..':'..ARGV[4])
redis.call('EXPIRE',KEYS[1],61)
return 1
"""


# Replace the estimate without changing the request count, timestamp or key TTL.
_SETTLE = """
local score = redis.call('ZSCORE',KEYS[1],ARGV[1])
if score and ARGV[1] ~= ARGV[2] then
    redis.call('ZADD',KEYS[1],score,ARGV[2])
    redis.call('ZREM',KEYS[1],ARGV[1])
end
"""

_SCHEMA = Extraction.model_json_schema()


class LocalBudgetLimit(HTTPException):
    def __init__(self) -> None:
        super().__init__(429, "Account budget reached")


class OpenAIProvider:
    def __init__(self, redis: Redis | None = None):
        self.redis = redis

    async def reserve(self, provider: str, cost: int) -> str | None:
        if self.redis is None:
            return
        if cost > settings.llm_tokens_per_minute:
            raise HTTPException(413, "Draft exceeds token budget")
        request_id = uuid4().hex
        if not await self.redis.eval(
            _RESERVE,
            1,
            "ms:budget:" + provider,
            settings.llm_requests_per_minute,
            settings.llm_tokens_per_minute,
            cost,
            request_id,
        ):
            logger.warning("Draft budget reached locally (%s)", provider)
            raise LocalBudgetLimit()
        return f"{cost}:{request_id}"

    async def settle(self, provider: str, reservation: str, used: int) -> None:
        if self.redis is None or used <= 0:
            return
        request_id = reservation.split(":", 1)[1]
        try:
            await self.redis.eval(
                _SETTLE, 1, "ms:budget:" + provider, reservation, f"{used}:{request_id}"
            )
        except RedisError:
            logger.warning(
                "Draft usage unavailable, keeping reservation (%s)", provider
            )

    @staticmethod
    def _configuration() -> tuple[str, str]:
        groq = settings.llm_provider == "groq"
        key = settings.groq_api_key if groq else settings.llm_api_key
        url = settings.llm_base_url.rstrip("/")
        if not key.get_secret_value().strip() or (
            groq and url != "https://api.groq.com/openai/v1"
        ):
            raise HTTPException(503, "LLM provider is not configured")
        return url, key.get_secret_value()

    async def extract(
        self,
        transcript: str,
        *,
        before_fallback: Callable[[], Awaitable[None]] | None = None,
    ) -> str:
        url, key = self._configuration()
        fallback = (
            settings.nvidia_api_key.get_secret_value().strip()
            if settings.llm_provider == "groq"
            else ""
        )
        try:
            async with asyncio.timeout(settings.llm_timeout_seconds):
                try:
                    # Avoid SDK Retry-After sleeps consuming the fallback time budget.
                    return await self._request(
                        transcript,
                        settings.llm_provider,
                        url,
                        settings.llm_model,
                        key,
                        0 if fallback else settings.llm_max_retries,
                        before_fallback,
                    )
                except (RateLimitError, LocalBudgetLimit):
                    if not fallback:
                        raise
                    if before_fallback:
                        await before_fallback()
                    logger.info("Draft switching to NVIDIA after Groq rate limit")
                    return await self._request(
                        transcript,
                        "nvidia_fallback",
                        "https://integrate.api.nvidia.com/v1",
                        settings.nvidia_model,
                        fallback,
                        settings.llm_max_retries,
                        before_fallback,
                    )
        except (TimeoutError, APITimeoutError):
            raise HTTPException(504, "Draft generation timed out") from None
        except RateLimitError:
            raise HTTPException(429, "Provider rate limit reached") from None
        except BadRequestError as exc:
            if (
                exc.code in ("context_length_exceeded", "context_window_exceeded")
                or "context length" in str(exc).lower()
            ):
                raise HTTPException(413, "Transcript exceeds model context") from None
            raise HTTPException(502, "Provider rejected request") from None
        except APIStatusError as exc:
            if exc.status_code == 413:
                raise HTTPException(413, "Transcript too large") from None
            raise HTTPException(502, "Provider request failed") from None
        except OpenAIError:
            raise HTTPException(502, "Drafting provider unavailable") from None

    async def evaluate(self, transcript: str, *, incomplete: bool = False) -> str:
        from app.services.evaluation_prompt import GAP_INSTRUCTIONS, PROMPT, Assessment

        url, key = self._configuration()
        async with asyncio.timeout(settings.llm_timeout_seconds):
            return await self._request(
                transcript,
                settings.llm_provider,
                url,
                settings.llm_model,
                key,
                0,
                None,
                prompt=PROMPT + GAP_INSTRUCTIONS if incomplete else PROMPT,
                schema=Assessment.model_json_schema(),
                schema_name="consultation_quality",
            )

    async def _request(
        self,
        transcript: str,
        provider: str,
        url: str,
        model: str,
        key: str,
        retries: int,
        recheck: Callable[[], Awaitable[None]] | None,
        *,
        prompt: str = SYSTEM,
        schema: dict = _SCHEMA,
        schema_name: str = "clinical_facts",
    ) -> str:
        options = {}
        if provider == "groq" and model == "openai/gpt-oss-120b":
            options["temperature"] = 0
            options["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": schema,
                },
            }
        else:
            if provider == "nvidia_fallback":
                options["extra_body"] = {
                    "chat_template_kwargs": {"enable_thinking": False}
                }
            else:
                options["response_format"] = {"type": "json_object"}
            prompt += "\nJSON schema: " + json.dumps(schema)
        async with AsyncOpenAI(
            api_key=key,
            base_url=url,
            timeout=settings.llm_timeout_seconds,
            max_retries=0 if self.redis is not None or recheck else retries,
        ) as client:
            messages = [
                {"role": "system", "content": prompt},
                {"role": "user", "content": transcript},
            ]
            # UTF-8 bytes conservatively bound text tokens without adding a tokenizer.
            cost = (
                len(json.dumps([messages, options], ensure_ascii=False).encode())
                + settings.llm_max_output_tokens
                + 128
            )
            for attempt in range(retries + 1):
                reservation = await self.reserve(provider, cost)
                try:
                    with tracing.observe(
                        schema_name,
                        messages=messages,
                        model=model,
                        provider=provider,
                        retry_count=attempt,
                    ) as generation:
                        result = await client.chat.completions.create(
                            model=model,
                            messages=messages,
                            max_tokens=settings.llm_max_output_tokens,
                            **options,
                        )
                        tracing.response(generation, result)
                    break
                except APIStatusError as exc:
                    logger.warning(
                        "Draft provider %s returned HTTP %d", provider, exc.status_code
                    )
                    if (
                        exc.status_code < 500
                        or attempt == retries
                        or (self.redis is None and not recheck)
                    ):
                        raise
                    await asyncio.sleep(2**attempt)
                    if recheck:
                        await recheck()
            if reservation and result.usage:
                await self.settle(provider, reservation, result.usage.total_tokens)
            if not result.choices:
                raise HTTPException(502, "Empty provider response")
            choice = result.choices[0]
            if choice.finish_reason == "length":
                raise HTTPException(413, "Draft exceeds model context")
            return choice.message.content or ""
