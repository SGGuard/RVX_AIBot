import asyncio
import hashlib
import json
import os
import secrets
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, AsyncIterator, Optional

from redis.asyncio import Redis
from redis.exceptions import (
    ConnectionError as RedisConnectionError,
    InvalidResponse,
    ResponseError,
    TimeoutError as RedisTimeoutError,
)


class CacheUnavailable(RuntimeError):
    """Raised when Redis cache cannot be reached."""


@dataclass(frozen=True)
class CacheEntry:
    value: dict[str, Any]
    created_at: float


class RedisResponseCache:
    def __init__(
        self,
        redis_client: Redis | None = None,
        enabled: bool = True,
        max_entry_bytes: int = 64 * 1024,
    ) -> None:
        if max_entry_bytes < 1:
            raise ValueError("max_entry_bytes must be positive")
        self.redis_client = redis_client
        self.enabled = enabled
        self.max_entry_bytes = max_entry_bytes

    def set_client(self, redis_client: Redis | None) -> None:
        self.redis_client = redis_client

    def make_key(
        self,
        operation: str,
        normalized_input: str,
        model: str,
        provider: str,
        language: str,
        context: str,
        prompt_version: str,
        extra: Optional[dict[str, Any]] = None,
    ) -> str:
        payload = {
            "operation": operation,
            "input": normalized_input,
            "model": model,
            "provider": provider,
            "language": language,
            "context": context,
            "prompt_version": prompt_version,
            "extra": extra or {},
        }
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return f"rvx:ai-response-cache:v1:{operation}:{digest}"

    async def get(self, key: str) -> Optional[CacheEntry]:
        if not self.enabled:
            return None
        if self.redis_client is None:
            raise CacheUnavailable("Redis response cache client is not initialized")
        try:
            raw = await self.redis_client.get(key)
        except (
            RedisConnectionError,
            InvalidResponse,
            RedisTimeoutError,
            ResponseError,
            OSError,
            asyncio.TimeoutError,
        ) as error:
            raise CacheUnavailable("Redis response cache is unavailable") from error
        if raw is None:
            return None
        try:
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                return None
            value = parsed.get("value")
            created_at = parsed.get("created_at")
            if not isinstance(value, dict) or type(created_at) not in (int, float):
                return None
            return CacheEntry(value=value, created_at=float(created_at))
        except (json.JSONDecodeError, TypeError, ValueError):
            return None

    async def set(self, key: str, value: dict[str, Any], ttl_seconds: int) -> bool:
        if not self.enabled:
            return False
        if ttl_seconds < 1:
            raise ValueError("ttl_seconds must be positive")
        if self.redis_client is None:
            raise CacheUnavailable("Redis response cache client is not initialized")
        payload = json.dumps(
            {"value": value, "created_at": time.time()},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        if len(payload) > self.max_entry_bytes:
            return False
        try:
            await self.redis_client.set(key, payload, px=ttl_seconds * 1000)
            return True
        except (
            RedisConnectionError,
            InvalidResponse,
            RedisTimeoutError,
            ResponseError,
            OSError,
            asyncio.TimeoutError,
        ) as error:
            raise CacheUnavailable("Redis response cache is unavailable") from error


class RedisDeduplicator:
    def __init__(
        self,
        redis_client: Redis | None = None,
        wait_timeout_seconds: float = 5.0,
        lock_ttl_seconds: int = 30,
    ) -> None:
        if wait_timeout_seconds <= 0:
            raise ValueError("wait_timeout_seconds must be positive")
        if lock_ttl_seconds < 1:
            raise ValueError("lock_ttl_seconds must be positive")
        self.redis_client = redis_client
        self.wait_timeout_seconds = wait_timeout_seconds
        self.lock_ttl_seconds = lock_ttl_seconds

    def set_client(self, redis_client: Redis | None) -> None:
        self.redis_client = redis_client

    def lock_key(self, cache_key: str) -> str:
        return f"{cache_key}:singleflight"

    async def _publish_result(
        self,
        cache_key: str,
        result: dict[str, Any],
        ttl_seconds: float,
    ) -> None:
        payload = json.dumps(
            result,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        try:
            await self.redis_client.set(
                f"{cache_key}:result",
                payload,
                px=max(1000, int(ttl_seconds * 1000)),
            )
        except (
            RedisConnectionError,
            InvalidResponse,
            RedisTimeoutError,
            ResponseError,
            OSError,
            asyncio.TimeoutError,
        ):
            return

    async def execute(
        self,
        cache_key: str,
        operation,
        wait_timeout_seconds: Optional[float] = None,
    ):
        if self.redis_client is None:
            raise CacheUnavailable("Redis deduplication client is not initialized")

        timeout = (
            wait_timeout_seconds
            if wait_timeout_seconds is not None
            else self.wait_timeout_seconds
        )
        if timeout <= 0:
            raise ValueError("wait_timeout_seconds must be positive")

        key = self.lock_key(cache_key)
        owner = secrets.token_hex(16)
        try:
            acquired = await self.redis_client.set(
                key,
                owner,
                nx=True,
                px=self.lock_ttl_seconds * 1000,
            )
        except (
            RedisConnectionError,
            InvalidResponse,
            RedisTimeoutError,
            ResponseError,
            OSError,
            asyncio.TimeoutError,
        ) as error:
            raise CacheUnavailable("Redis deduplication is unavailable") from error

        if acquired:
            try:
                result = await asyncio.wait_for(operation(), timeout=timeout)
                if isinstance(result, dict):
                    await self._publish_result(cache_key, result, timeout)
                elif isinstance(result, str):
                    await self._publish_result(
                        cache_key,
                        {"text": result},
                        timeout,
                    )
                return result
            finally:
                release_script = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""
                try:
                    await self.redis_client.eval(release_script, 1, key, owner)
                except (
                    RedisConnectionError,
                    InvalidResponse,
                    RedisTimeoutError,
                    ResponseError,
                    OSError,
                    asyncio.TimeoutError,
                ):
                    pass

        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            remaining = deadline - asyncio.get_running_loop().time()
            try:
                result = await asyncio.wait_for(
                    self.redis_client.get(f"{cache_key}:result"),
                    timeout=max(0.001, remaining),
                )
            except asyncio.TimeoutError:
                break
            except (
                RedisConnectionError,
                InvalidResponse,
                RedisTimeoutError,
                ResponseError,
                OSError,
            ) as error:
                raise CacheUnavailable(
                    "Redis deduplication wait is unavailable"
                ) from error
            if result is not None:
                try:
                    parsed = json.loads(result)
                    if isinstance(parsed, dict):
                        return parsed
                except (json.JSONDecodeError, TypeError):
                    pass
            await asyncio.sleep(0.05)
        raise CacheUnavailable("Deduplicated operation timed out")


def create_async_redis_client() -> Redis:
    redis_url = os.getenv("REDIS_URL")
    options = {
        "decode_responses": True,
        "socket_connect_timeout": 2,
        "socket_timeout": 2,
    }
    if redis_url:
        return Redis.from_url(redis_url, **options)
    return Redis(
        host=os.getenv("REDIS_HOST", "localhost"),
        port=int(os.getenv("REDIS_PORT", "6379")),
        db=int(os.getenv("REDIS_DB", "0")),
        password=os.getenv("REDIS_PASSWORD") or None,
        **options,
    )
