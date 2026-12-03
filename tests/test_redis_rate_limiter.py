from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from redis.exceptions import (
    ConnectionError as RedisConnectionError,
    InvalidResponse,
    ResponseError,
    TimeoutError as RedisTimeoutError,
)

import rvx_rate_limiter
from rvx_rate_limiter import (
    RedisRateLimiter,
    RedisRateLimiterUnavailable,
    create_redis_client,
)


@pytest.mark.asyncio
async def test_check_allows_request_with_a_single_atomic_redis_call():
    redis_client = SimpleNamespace(eval=AsyncMock(return_value=[1, 0]))
    limiter = RedisRateLimiter(10, 60, redis_client=redis_client)
    client_ip = "203.0.113.42"

    allowed, retry_after = await limiter.check(client_ip)

    assert (allowed, retry_after) == (True, 0)
    redis_client.eval.assert_awaited_once()
    script, key_count, redis_key, window_ms, limit, _nonce = (
        redis_client.eval.await_args.args
    )
    assert key_count == 1
    assert client_ip not in redis_key
    assert redis_key == limiter._key_for(client_ip)
    assert (window_ms, limit) == (60_000, 10)
    assert "redis.call('TIME')" in script


@pytest.mark.asyncio
async def test_check_returns_numeric_retry_after_when_limit_is_exceeded():
    redis_client = SimpleNamespace(eval=AsyncMock(return_value=[0, 9]))
    limiter = RedisRateLimiter(1, 60, redis_client=redis_client)

    allowed, retry_after = await limiter.check("203.0.113.43")

    assert allowed is False
    assert retry_after == 9
    assert isinstance(retry_after, int)
    redis_client.eval.assert_awaited_once()


@pytest.mark.asyncio
async def test_check_fails_closed_without_a_redis_client():
    limiter = RedisRateLimiter(1, 60)

    with pytest.raises(RedisRateLimiterUnavailable):
        await limiter.check("203.0.113.44")


@pytest.mark.parametrize(
    ("error_type", "message"),
    [
        (RedisConnectionError, "connection refused"),
        (RedisTimeoutError, "command timed out"),
        (RedisConnectionError, "connection lost during request"),
        (RedisConnectionError, "connection pool is closed"),
        (InvalidResponse, "malformed Redis protocol response"),
        (ResponseError, "Lua execution failed"),
    ],
)
@pytest.mark.asyncio
async def test_check_maps_redis_service_errors_to_unavailable(error_type, message):
    error = error_type(message)
    redis_client = SimpleNamespace(eval=AsyncMock(side_effect=error))
    limiter = RedisRateLimiter(1, 60, redis_client=redis_client)

    with pytest.raises(RedisRateLimiterUnavailable) as raised:
        await limiter.check("203.0.113.45")

    assert raised.value.__cause__ is error


@pytest.mark.parametrize(
    "response",
    [[], [1], [1, 0, 2], ["1", 0], [0, -1], [0, 0], [1, 1]],
)
@pytest.mark.asyncio
async def test_check_maps_malformed_lua_responses_to_unavailable(response):
    redis_client = SimpleNamespace(eval=AsyncMock(return_value=response))
    limiter = RedisRateLimiter(1, 60, redis_client=redis_client)

    with pytest.raises(RedisRateLimiterUnavailable):
        await limiter.check("203.0.113.47")


@pytest.mark.asyncio
async def test_check_does_not_hide_unexpected_programming_errors():
    unexpected_client = SimpleNamespace(
        eval=AsyncMock(side_effect=RuntimeError("programming error"))
    )
    limiter = RedisRateLimiter(1, 60, redis_client=unexpected_client)
    with pytest.raises(RuntimeError, match="programming error"):
        await limiter.check("203.0.113.47")


@pytest.mark.asyncio
async def test_check_can_recover_after_a_temporary_connection_failure():
    redis_client = SimpleNamespace(
        eval=AsyncMock(
            side_effect=[
                RedisConnectionError("temporary disconnect"),
                [1, 0],
            ]
        )
    )
    limiter = RedisRateLimiter(1, 60, redis_client=redis_client)

    with pytest.raises(RedisRateLimiterUnavailable):
        await limiter.check("203.0.113.48")

    assert await limiter.check("203.0.113.48") == (True, 0)
    assert redis_client.eval.await_count == 2


@pytest.mark.asyncio
async def test_check_does_not_access_redis_after_client_is_cleared():
    redis_client = SimpleNamespace(eval=AsyncMock(return_value=[1, 0]))
    limiter = RedisRateLimiter(1, 60, redis_client=redis_client)
    limiter.set_client(None)

    with pytest.raises(RedisRateLimiterUnavailable):
        await limiter.check("203.0.113.49")

    redis_client.eval.assert_not_awaited()


def test_client_keys_are_stable_hashed_identifiers():
    first = RedisRateLimiter(1, 60)
    second = RedisRateLimiter(1, 60)
    client_ip = "203.0.113.46"

    assert first._key_for(client_ip) == second._key_for(client_ip)
    assert client_ip not in first._key_for(client_ip)
    assert len(first._key_for(client_ip)) <= 128


def test_create_redis_client_prefers_url_without_connecting_or_logging_secrets(
    monkeypatch, caplog
):
    fake_client = object()
    from_url = Mock(return_value=fake_client)
    redis_url = "redis://test-user:test-password@redis.test:6379/9"
    monkeypatch.setattr(rvx_rate_limiter.Redis, "from_url", from_url)
    monkeypatch.setenv("REDIS_URL", redis_url)
    monkeypatch.setenv("REDIS_HOST", "ignored")
    monkeypatch.setenv("REDIS_ENABLED", "false")

    assert create_redis_client() is fake_client

    from_url.assert_called_once_with(
        redis_url,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    assert "test-password" not in caplog.text


def test_create_redis_client_uses_host_settings_even_if_redis_cache_is_disabled(
    monkeypatch,
):
    fake_client = object()
    redis_constructor = Mock(return_value=fake_client)
    monkeypatch.setattr(rvx_rate_limiter, "Redis", redis_constructor)
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.setenv("REDIS_HOST", "redis.test")
    monkeypatch.setenv("REDIS_PORT", "6380")
    monkeypatch.setenv("REDIS_DB", "12")
    monkeypatch.setenv("REDIS_PASSWORD", "test-password")
    monkeypatch.setenv("REDIS_ENABLED", "false")

    assert create_redis_client() is fake_client

    redis_constructor.assert_called_once_with(
        host="redis.test",
        port=6380,
        db=12,
        password="test-password",
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
