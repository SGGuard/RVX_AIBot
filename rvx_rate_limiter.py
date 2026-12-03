import asyncio
import hashlib
import os
import secrets
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import (
    ConnectionError as RedisConnectionError,
    InvalidResponse,
    ResponseError,
    TimeoutError as RedisTimeoutError,
)


_SLIDING_WINDOW_SCRIPT = """
local redis_time = redis.call('TIME')
local now_ms = tonumber(redis_time[1]) * 1000
    + math.floor(tonumber(redis_time[2]) / 1000)
local window_ms = tonumber(ARGV[1])
local limit = tonumber(ARGV[2])
local cutoff_ms = now_ms - window_ms

redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', cutoff_ms)
local request_count = redis.call('ZCARD', KEYS[1])

if request_count >= limit then
    local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
    local retry_after = math.max(
        1,
        math.ceil((tonumber(oldest[2]) + window_ms - now_ms) / 1000)
    )
    return {0, retry_after}
end

local member = tostring(now_ms) .. ':' .. ARGV[3]
redis.call('ZADD', KEYS[1], now_ms, member)
redis.call('PEXPIRE', KEYS[1], window_ms)
return {1, 0}
"""


class RedisRateLimiterUnavailable(RuntimeError):
    """Raised when the shared Redis rate-limit store cannot be reached."""


class RedisRateLimiter:
    def __init__(
        self,
        requests_per_window: int,
        window_seconds: int,
        redis_client: Redis | None = None,
    ) -> None:
        if requests_per_window < 1:
            raise ValueError("requests_per_window must be at least 1")
        if window_seconds < 1:
            raise ValueError("window_seconds must be at least 1")

        self.requests_per_window = requests_per_window
        self.window_seconds = window_seconds
        self.redis_client = redis_client

    def set_client(self, redis_client: Redis | None) -> None:
        self.redis_client = redis_client

    def _key_for(self, client_identifier: str) -> str:
        hashed_identifier = hashlib.sha256(
            client_identifier.encode("utf-8")
        ).hexdigest()
        return f"rvx:api:rate-limit:v1:{hashed_identifier}"

    async def check(self, client_identifier: str) -> tuple[bool, int]:
        if self.redis_client is None:
            raise RedisRateLimiterUnavailable(
                "Redis rate limiter client is not initialized"
            )

        try:
            result = await self.redis_client.eval(
                _SLIDING_WINDOW_SCRIPT,
                1,
                self._key_for(client_identifier),
                self.window_seconds * 1000,
                self.requests_per_window,
                secrets.token_hex(16),
            )
        except (
            RedisConnectionError,
            InvalidResponse,
            RedisTimeoutError,
            ResponseError,
            OSError,
            asyncio.TimeoutError,
        ) as error:
            raise RedisRateLimiterUnavailable(
                "Redis rate limiter is unavailable"
            ) from error

        if not isinstance(result, (list, tuple)) or len(result) != 2:
            raise RedisRateLimiterUnavailable(
                "Redis returned an invalid rate-limit response"
            )
        allowed, retry_after = result
        if (
            type(allowed) is not int
            or allowed not in (0, 1)
            or type(retry_after) is not int
            or retry_after < 0
            or (allowed == 1 and retry_after != 0)
            or (allowed == 0 and retry_after == 0)
        ):
            raise RedisRateLimiterUnavailable(
                "Redis returned an invalid rate-limit response"
            )

        return bool(allowed), retry_after


def create_redis_client() -> Redis:
    redis_url = os.getenv("REDIS_URL")
    client_options: dict[str, Any] = {
        "decode_responses": True,
        "socket_connect_timeout": 2,
        "socket_timeout": 2,
    }

    if redis_url:
        return Redis.from_url(redis_url, **client_options)

    return Redis(
        host=os.getenv("REDIS_HOST", "localhost"),
        port=int(os.getenv("REDIS_PORT", "6379")),
        db=int(os.getenv("REDIS_DB", "0")),
        password=os.getenv("REDIS_PASSWORD") or None,
        **client_options,
    )
