import asyncio
import os
import uuid
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from redis.asyncio import Redis
from redis.exceptions import (
    AuthenticationError,
    ConnectionError as RedisConnectionError,
    TimeoutError as RedisTimeoutError,
)

from rvx_rate_limiter import RedisRateLimiter


pytestmark = pytest.mark.integration


@pytest.fixture
def redis_test_url():
    url = os.getenv("RATE_LIMIT_TEST_REDIS_URL")
    if not url:
        pytest.skip("Set RATE_LIMIT_TEST_REDIS_URL to run real Redis tests")

    parsed_url = urlsplit(url)
    test_database = parsed_url.path.strip("/")
    if parsed_url.scheme not in {"redis", "rediss"} or not test_database or test_database == "0":
        pytest.fail(
            "Use RATE_LIMIT_TEST_REDIS_URL with a dedicated nonzero Redis database"
        )
    return url


@pytest_asyncio.fixture
async def redis_client(redis_test_url):
    client = Redis.from_url(
        redis_test_url,
        decode_responses=True,
        socket_connect_timeout=1,
        socket_timeout=1,
    )
    try:
        await client.ping()
    except AuthenticationError:
        await client.aclose()
        pytest.fail("Redis rejected the configured test credentials")
    except (
        RedisConnectionError,
        RedisTimeoutError,
        OSError,
        asyncio.TimeoutError,
    ):
        await client.aclose()
        pytest.skip("The configured Redis test server is unavailable")

    yield client
    await client.aclose()


@pytest_asyncio.fixture
async def redis_test_keys(redis_client):
    keys = set()

    def register(key):
        keys.add(key)

    yield register
    if keys:
        await redis_client.delete(*keys)


@pytest.mark.asyncio
async def test_real_redis_sliding_window_and_stale_record_removal(
    redis_client, redis_test_keys
):
    client_id = f"integration-{uuid.uuid4()}"
    limiter = RedisRateLimiter(1, 2, redis_client=redis_client)
    key = limiter._key_for(client_id)
    redis_test_keys(key)

    assert await limiter.check(client_id) == (True, 0)
    allowed, retry_after = await limiter.check(client_id)
    assert allowed is False
    assert isinstance(retry_after, int)
    assert retry_after > 0

    await redis_client.delete(key)
    seconds, microseconds = await redis_client.time()
    now_ms = int(seconds) * 1000 + int(microseconds) // 1000
    await redis_client.zadd(key, {"boundary-request": now_ms - 1_100})

    allowed, retry_after = await limiter.check(client_id)
    assert allowed is False
    assert retry_after == 1

    await redis_client.zadd(key, {"boundary-request": now_ms - 3_000})

    assert await limiter.check(client_id) == (True, 0)
    assert await redis_client.zcard(key) == 1
    assert await redis_client.pttl(key) > 0


@pytest.mark.asyncio
async def test_independent_limiter_instances_share_redis_state(
    redis_client, redis_test_url, redis_test_keys
):
    client_id = f"shared-{uuid.uuid4()}"
    first = RedisRateLimiter(2, 60, redis_client=redis_client)
    redis_test_keys(first._key_for(client_id))
    second_client = Redis.from_url(
        redis_test_url,
        decode_responses=True,
        socket_connect_timeout=1,
        socket_timeout=1,
    )
    second = RedisRateLimiter(2, 60, redis_client=second_client)

    try:
        assert await first.check(client_id) == (True, 0)
        assert await second.check(client_id) == (True, 0)
        allowed, retry_after = await first.check(client_id)
    finally:
        await second_client.aclose()

    assert allowed is False
    assert retry_after > 0


@pytest.mark.asyncio
async def test_concurrent_real_redis_checks_are_atomic(
    redis_client, redis_test_keys
):
    client_id = f"concurrent-{uuid.uuid4()}"
    limit = 7
    limiter = RedisRateLimiter(limit, 60, redis_client=redis_client)
    redis_test_keys(limiter._key_for(client_id))

    results = await asyncio.gather(
        *(limiter.check(client_id) for _ in range(40))
    )

    assert sum(allowed for allowed, _retry_after in results) == limit
    assert all(
        retry_after > 0
        for allowed, retry_after in results
        if not allowed
    )


@pytest.mark.asyncio
async def test_concurrent_distinct_clients_have_independent_limits(
    redis_client, redis_test_keys
):
    limiter = RedisRateLimiter(1, 60, redis_client=redis_client)
    client_ids = [f"distinct-{uuid.uuid4()}" for _ in range(20)]
    for client_id in client_ids:
        redis_test_keys(limiter._key_for(client_id))

    results = await asyncio.gather(
        *(limiter.check(client_id) for client_id in client_ids)
    )

    assert all(result == (True, 0) for result in results)
