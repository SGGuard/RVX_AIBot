import os
import hashlib
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

import redis
from redis.exceptions import (
    ConnectionError as RedisConnectionError,
    InvalidResponse,
    ResponseError,
    TimeoutError as RedisTimeoutError,
)


class AIUsageBudgetRejected(RuntimeError):
    """Raised when an AI request budget has been exhausted."""


class AIUsageBudgetUnavailable(RuntimeError):
    """Raised when the shared budget store cannot be reached."""


@dataclass(frozen=True)
class UsageMetadata:
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None

    @property
    def available(self) -> bool:
        return any(
            value is not None
            for value in (self.input_tokens, self.output_tokens, self.total_tokens)
        )


@dataclass(frozen=True)
class AIUsageReservation:
    allowed: bool
    reservation_id: str
    provider: str
    operation: str
    model: str
    attempt: int
    state: str = "reserved"
    reserved_output_tokens: int = 0

    @property
    def active(self) -> bool:
        return self.state == "reserved"


_RESERVE_SCRIPT = """
local now = tonumber(ARGV[1])
local ttl = tonumber(ARGV[2])
local global_limit = tonumber(ARGV[3])
local provider_limit = tonumber(ARGV[4])
local reserved_output = tonumber(ARGV[5])
local global_token_limit = tonumber(ARGV[6])
local provider_token_limit = tonumber(ARGV[7])
local reservation_id = ARGV[8]

local existing_state = redis.call('GET', KEYS[3])
if existing_state then
    return {2, existing_state}
end

if global_limit > 0 then
    local current = tonumber(redis.call('HGET', KEYS[1], 'requests') or '0')
    if current + 1 > global_limit then
        return {0, 'daily_request_budget'}
    end
end
if provider_limit > 0 then
    local current = tonumber(redis.call('HGET', KEYS[2], 'requests') or '0')
    if current + 1 > provider_limit then
        return {0, 'provider_request_budget'}
    end
end
if global_token_limit > 0 then
    local current = tonumber(redis.call('HGET', KEYS[1], 'reserved_output_tokens') or '0')
    if current + reserved_output > global_token_limit then
        return {0, 'daily_output_token_budget'}
    end
end
if provider_token_limit > 0 then
    local current = tonumber(redis.call('HGET', KEYS[2], 'reserved_output_tokens') or '0')
    if current + reserved_output > provider_token_limit then
        return {0, 'provider_output_token_budget'}
    end
end

redis.call('HINCRBY', KEYS[1], 'requests', 1)
redis.call('HINCRBY', KEYS[1], 'reserved_output_tokens', reserved_output)
redis.call('PEXPIRE', KEYS[1], ttl)
redis.call('HINCRBY', KEYS[2], 'requests', 1)
redis.call('HINCRBY', KEYS[2], 'reserved_output_tokens', reserved_output)
redis.call('PEXPIRE', KEYS[2], ttl)
redis.call('SET', KEYS[3], 'reserved', 'PX', ttl)
return {1, 'reserved'}
"""

_CONFIRM_SCRIPT = """
local ttl = tonumber(ARGV[1])
local reserved_output = tonumber(ARGV[2])
local input_tokens = tonumber(ARGV[3])
local output_tokens = tonumber(ARGV[4])
local total_tokens = tonumber(ARGV[5])
local usage_available = tonumber(ARGV[6])

if redis.call('GET', KEYS[3]) ~= 'reserved' then
    return 0
end
redis.call('SET', KEYS[3], 'confirmed', 'PX', ttl)

redis.call('HINCRBY', KEYS[1], 'reserved_output_tokens', -reserved_output)
redis.call('HINCRBY', KEYS[2], 'reserved_output_tokens', -reserved_output)

redis.call('HINCRBY', KEYS[1], 'calls_' .. ARGV[7], 1)
redis.call('HINCRBY', KEYS[2], 'calls_' .. ARGV[7], 1)

if usage_available == 1 then
    redis.call('HINCRBY', KEYS[1], 'input_tokens', input_tokens)
    redis.call('HINCRBY', KEYS[1], 'output_tokens', output_tokens)
    redis.call('HINCRBY', KEYS[1], 'total_tokens', total_tokens)
    redis.call('HINCRBY', KEYS[2], 'input_tokens', input_tokens)
    redis.call('HINCRBY', KEYS[2], 'output_tokens', output_tokens)
    redis.call('HINCRBY', KEYS[2], 'total_tokens', total_tokens)
else
    redis.call('HINCRBY', KEYS[1], 'usage_unavailable', 1)
    redis.call('HINCRBY', KEYS[2], 'usage_unavailable', 1)
end

redis.call('PEXPIRE', KEYS[1], ttl)
redis.call('PEXPIRE', KEYS[2], ttl)
return 1
"""

_RELEASE_SCRIPT = """
local reserved_output = tonumber(ARGV[1])
if redis.call('GET', KEYS[3]) ~= 'reserved' then
    return 0
end
redis.call('SET', KEYS[3], 'released', 'PX', 604800000)
redis.call('HINCRBY', KEYS[1], 'reserved_output_tokens', -reserved_output)
redis.call('HINCRBY', KEYS[2], 'reserved_output_tokens', -reserved_output)
return 1
"""


def extract_usage_metadata(provider: str, response: Any) -> UsageMetadata:
    """Extract provider-reported usage only; never estimate token counts."""
    try:
        if provider in {"openai", "deepseek", "groq", "mistral"}:
            usage = getattr(response, "usage", None)
            if usage is None and isinstance(response, dict):
                usage = response.get("usage")
            if isinstance(usage, dict):
                input_value = usage.get("prompt_tokens")
                output_value = usage.get("completion_tokens")
                total_value = usage.get("total_tokens")
            else:
                input_value = getattr(usage, "prompt_tokens", None)
                output_value = getattr(usage, "completion_tokens", None)
                total_value = getattr(usage, "total_tokens", None)
        elif provider == "gemini":
            usage = getattr(response, "usage_metadata", None)
            if usage is None and isinstance(response, dict):
                usage = response.get("usageMetadata")
            if isinstance(usage, dict):
                input_value = usage.get("promptTokenCount")
                output_value = usage.get("candidatesTokenCount")
                total_value = usage.get("totalTokenCount")
            else:
                input_value = getattr(usage, "prompt_token_count", None)
                output_value = getattr(usage, "candidates_token_count", None)
                total_value = getattr(usage, "total_token_count", None)
        elif provider == "ollama":
            if isinstance(response, dict):
                input_value = response.get("prompt_eval_count")
                output_value = response.get("eval_count")
                total_value = None
            else:
                input_value = getattr(response, "prompt_eval_count", None)
                output_value = getattr(response, "eval_count", None)
                total_value = None
        else:
            input_value = output_value = total_value = None
    except (AttributeError, TypeError, ValueError):
        input_value = output_value = total_value = None

    def normalize(value: Any) -> Optional[int]:
        if type(value) is int and value >= 0:
            return value
        return None

    input_tokens = normalize(input_value)
    output_tokens = normalize(output_value)
    total_tokens = normalize(total_value)
    if total_tokens is None and input_tokens is not None and output_tokens is not None:
        total_tokens = input_tokens + output_tokens
    return UsageMetadata(input_tokens, output_tokens, total_tokens)


def _parse_provider_limits(value: str) -> dict[str, int]:
    limits: dict[str, int] = {}
    for item in value.split(","):
        item = item.strip()
        if not item or "=" not in item:
            continue
        provider, limit_text = item.split("=", 1)
        provider = provider.strip().lower()
        if not provider:
            continue
        limit = int(limit_text)
        if limit < 0:
            raise ValueError("AI provider request limits must be non-negative")
        limits[provider] = limit
    return limits


class AIUsageBudget:
    def __init__(
        self,
        enabled: bool,
        daily_request_limit: int = 0,
        daily_output_token_limit: int = 0,
        provider_request_limits: Optional[dict[str, int]] = None,
        provider_output_token_limits: Optional[dict[str, int]] = None,
        redis_client: Any = None,
    ) -> None:
        if daily_request_limit < 0:
            raise ValueError("AI_DAILY_REQUEST_LIMIT must be non-negative")
        if daily_output_token_limit < 0:
            raise ValueError("AI_DAILY_OUTPUT_TOKEN_LIMIT must be non-negative")
        self.enabled = enabled
        self.daily_request_limit = daily_request_limit
        self.daily_output_token_limit = daily_output_token_limit
        self.provider_request_limits = provider_request_limits or {}
        self.provider_output_token_limits = provider_output_token_limits or {}
        self.redis_client = redis_client

    def set_client(self, redis_client: Any) -> None:
        self.redis_client = redis_client

    def _day_keys(self, provider: str) -> tuple[str, str]:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        global_key = f"rvx:ai-budget:v1:global:{day}"
        provider_key = f"rvx:ai-budget:v1:provider:{provider.lower()}:{day}"
        return global_key, provider_key

    def reserve(
        self,
        provider: str,
        operation: str,
        model: str,
        attempt: int = 1,
        reserved_output_tokens: int = 0,
        idempotency_key: Optional[str] = None,
    ) -> AIUsageReservation:
        provider = provider.lower()
        if idempotency_key is not None:
            if not isinstance(idempotency_key, str) or not idempotency_key.strip():
                raise ValueError("idempotency_key must be a non-empty string")
            if len(idempotency_key) > 512:
                raise ValueError("idempotency_key is too long")
        if reserved_output_tokens < 0:
            raise ValueError("reserved_output_tokens must be non-negative")
        if not self.enabled:
            return AIUsageReservation(
                allowed=True,
                reservation_id="disabled",
                provider=provider,
                operation=operation,
                model=model,
                attempt=attempt,
            )
        if self.redis_client is None:
            raise AIUsageBudgetUnavailable("AI usage budget Redis client is not initialized")

        global_key, provider_key = self._day_keys(provider)
        provider_limit = self.provider_request_limits.get(provider, 0)
        provider_token_limit = self.provider_output_token_limits.get(provider, 0)
        ttl_ms = 7 * 24 * 60 * 60 * 1000
        if idempotency_key is None:
            reservation_id = f"{provider}:{secrets.token_hex(16)}"
        else:
            scope = "|".join((provider, operation, model, str(attempt), idempotency_key))
            digest = hashlib.sha256(scope.encode("utf-8")).hexdigest()
            reservation_id = f"{provider}:idem:{digest}"
        reservation_key = f"{global_key}:reservation:{reservation_id}"
        try:
            result = self.redis_client.eval(
                _RESERVE_SCRIPT,
                3,
                global_key,
                provider_key,
                reservation_key,
                int(time.time()),
                ttl_ms,
                self.daily_request_limit,
                provider_limit,
                reserved_output_tokens,
                self.daily_output_token_limit,
                provider_token_limit,
                reservation_id,
            )
        except (
            RedisConnectionError,
            InvalidResponse,
            RedisTimeoutError,
            ResponseError,
            OSError,
        ) as error:
            raise AIUsageBudgetUnavailable(
                "AI usage budget store is unavailable"
            ) from error

        if not isinstance(result, (list, tuple)) or len(result) != 2:
            raise AIUsageBudgetUnavailable("AI usage budget returned an invalid response")
        allowed = result[0]
        reason = result[1]
        if allowed == 0:
            raise AIUsageBudgetRejected(str(reason))
        if allowed not in (1, 2) or reason not in ("reserved", "confirmed", "released"):
            raise AIUsageBudgetUnavailable("AI usage budget returned an invalid reservation state")
        return AIUsageReservation(
            # A recovered reservation that is already terminal must not be
            # treated as permission to invoke the provider again.
            allowed=str(reason) == "reserved",
            reservation_id=reservation_id,
            provider=provider,
            operation=operation,
            model=model,
            attempt=attempt,
            state=str(reason),
            reserved_output_tokens=reserved_output_tokens,
        )

    def confirm(
        self,
        reservation: AIUsageReservation,
        outcome: str,
        usage: UsageMetadata,
        reserved_output_tokens: Optional[int] = None,
    ) -> None:
        if not self.enabled or reservation.reservation_id == "disabled":
            return
        reserved_output_tokens = self._resolve_reserved_output_tokens(
            reservation, reserved_output_tokens
        )
        if self.redis_client is None:
            raise AIUsageBudgetUnavailable("AI usage budget Redis client is not initialized")

        global_key, provider_key = self._day_keys(reservation.provider)
        ttl_ms = 7 * 24 * 60 * 60 * 1000
        reservation_key = f"{global_key}:reservation:{reservation.reservation_id}"
        input_tokens = usage.input_tokens or 0
        output_tokens = usage.output_tokens or 0
        total_tokens = usage.total_tokens or 0
        try:
            result = self.redis_client.eval(
                _CONFIRM_SCRIPT,
                3,
                global_key,
                provider_key,
                reservation_key,
                ttl_ms,
                reserved_output_tokens,
                input_tokens,
                output_tokens,
                total_tokens,
                1 if usage.available else 0,
                outcome,
                reservation.reservation_id,
            )
            if result not in (0, 1):
                raise AIUsageBudgetUnavailable(
                    "AI usage budget returned an invalid confirmation result"
                )
        except (
            RedisConnectionError,
            InvalidResponse,
            RedisTimeoutError,
            ResponseError,
            OSError,
        ) as error:
            raise AIUsageBudgetUnavailable(
                "AI usage budget store is unavailable"
            ) from error

    def release(
        self,
        reservation: AIUsageReservation,
        reserved_output_tokens: Optional[int] = None,
    ) -> None:
        """Release an unused reservation without recording an AI call.

        This path is used for client cancellation before provider completion.
        It removes only the in-flight token reservation; it does not increment
        calls or usage counters.
        """
        if not self.enabled or reservation.reservation_id == "disabled":
            return
        reserved_output_tokens = self._resolve_reserved_output_tokens(
            reservation, reserved_output_tokens
        )
        if self.redis_client is None:
            raise AIUsageBudgetUnavailable("AI usage budget Redis client is not initialized")
        global_key, provider_key = self._day_keys(reservation.provider)
        reservation_key = f"{global_key}:reservation:{reservation.reservation_id}"
        try:
            result = self.redis_client.eval(
                _RELEASE_SCRIPT,
                3,
                global_key,
                provider_key,
                reservation_key,
                reserved_output_tokens,
                reservation.reservation_id,
            )
            if result not in (0, 1):
                raise AIUsageBudgetUnavailable(
                    "AI usage budget returned an invalid release result"
                )
        except (
            RedisConnectionError,
            InvalidResponse,
            RedisTimeoutError,
            ResponseError,
            OSError,
        ) as error:
            raise AIUsageBudgetUnavailable(
                "AI usage budget store is unavailable"
            ) from error

    @staticmethod
    def _resolve_reserved_output_tokens(
        reservation: AIUsageReservation,
        explicit_value: Optional[int],
    ) -> int:
        """Resolve and validate the immutable reservation amount.

        Older callers may construct a reservation without the new field and
        pass the amount explicitly. For reservations created by ``reserve``,
        a conflicting explicit value is rejected instead of silently changing
        the accounting operation.
        """
        if explicit_value is not None:
            if explicit_value < 0:
                raise ValueError("reserved_output_tokens must be non-negative")
            if (
                reservation.reserved_output_tokens > 0
                and explicit_value != reservation.reserved_output_tokens
            ):
                raise ValueError(
                    "reserved_output_tokens does not match the reservation"
                )
            return explicit_value
        return reservation.reserved_output_tokens


def create_sync_redis_client() -> redis.Redis:
    redis_url = os.getenv("REDIS_URL")
    options = {
        "decode_responses": True,
        "socket_connect_timeout": 2,
        "socket_timeout": 2,
    }
    if redis_url:
        return redis.Redis.from_url(redis_url, **options)
    return redis.Redis(
        host=os.getenv("REDIS_HOST", "localhost"),
        port=int(os.getenv("REDIS_PORT", "6379")),
        db=int(os.getenv("REDIS_DB", "0")),
        password=os.getenv("REDIS_PASSWORD") or None,
        **options,
    )


def build_ai_usage_budget() -> AIUsageBudget:
    enabled = os.getenv("AI_BUDGET_ENABLED", "false").lower() == "true"
    daily_request_limit = int(os.getenv("AI_DAILY_REQUEST_LIMIT", "0"))
    daily_output_token_limit = int(os.getenv("AI_DAILY_OUTPUT_TOKEN_LIMIT", "0"))
    provider_request_limits = _parse_provider_limits(
        os.getenv("AI_PROVIDER_DAILY_REQUEST_LIMITS", "")
    )
    provider_output_token_limits = _parse_provider_limits(
        os.getenv("AI_PROVIDER_DAILY_OUTPUT_TOKEN_LIMITS", "")
    )
    if daily_request_limit < 0 or daily_output_token_limit < 0:
        raise ValueError("AI budget limits must be non-negative")
    return AIUsageBudget(
        enabled=enabled,
        daily_request_limit=daily_request_limit,
        daily_output_token_limit=daily_output_token_limit,
        provider_request_limits=provider_request_limits,
        provider_output_token_limits=provider_output_token_limits,
    )


_default_ai_usage_budget: Optional[AIUsageBudget] = None


def get_ai_usage_budget() -> AIUsageBudget:
    global _default_ai_usage_budget
    if _default_ai_usage_budget is None:
        _default_ai_usage_budget = build_ai_usage_budget()
    return _default_ai_usage_budget
