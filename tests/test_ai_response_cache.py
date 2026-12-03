import asyncio
import json
from types import SimpleNamespace

import pytest

from ai_response_cache import RedisDeduplicator, RedisResponseCache


class FakeCacheRedis:
    def __init__(self):
        self.values = {}
        self.ttls = {}

    async def get(self, key):
        if key in self.values:
            return self.values[key]
        return None

    async def set(self, key, value, nx=False, px=None, **kwargs):
        if nx and key in self.values:
            return False
        self.values[key] = value
        if px is not None:
            self.ttls[key] = px
        return True

    async def eval(self, *args):
        key = args[2]
        owner = args[3]
        if self.values.get(key) == owner:
            del self.values[key]
            return 1
        return 0


@pytest.mark.asyncio
async def test_cache_hit_miss_and_ttl_metadata():
    redis_client = FakeCacheRedis()
    cache = RedisResponseCache(redis_client=redis_client, enabled=True)
    key = cache.make_key(
        "explain_news",
        "normalized-input",
        "model",
        "fallback_chain",
        "ru",
        "",
        "prompt-v1",
    )
    assert await cache.get(key) is None
    assert await cache.set(key, {"text": "safe"}, ttl_seconds=10)
    entry = await cache.get(key)
    assert entry is not None
    assert entry.value["text"] == "safe"
    assert redis_client.ttls[key] == 10_000


def test_cache_key_changes_with_sensitive_semantics():
    cache = RedisResponseCache(enabled=True)
    base = cache.make_key("explain_news", "hash-a", "model", "groq", "ru", "", "v1")
    changed_input = cache.make_key("explain_news", "hash-b", "model", "groq", "ru", "", "v1")
    changed_context = cache.make_key("explain_news", "hash-a", "model", "groq", "ru", "context", "v1")
    changed_prompt = cache.make_key("explain_news", "hash-a", "model", "groq", "ru", "", "v2")
    assert len({base, changed_input, changed_context, changed_prompt}) == 4
    assert "sensitive" not in base


@pytest.mark.asyncio
async def test_disabled_cache_never_reads_or_writes():
    cache = RedisResponseCache(enabled=False)
    assert await cache.get("missing") is None
    assert await cache.set("missing", {"text": "no"}, 10) is False


@pytest.mark.asyncio
async def test_same_request_deduplicates_into_one_leader():
    redis_client = FakeCacheRedis()
    dedup = RedisDeduplicator(redis_client=redis_client)
    calls = 0

    async def operation():
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return {"text": "shared"}

    first = asyncio.create_task(dedup.execute("key-one", operation))
    await asyncio.sleep(0.005)
    second = asyncio.create_task(dedup.execute("key-one", operation))

    results = await asyncio.gather(first, second)
    assert calls == 1
    assert results == [{"text": "shared"}, {"text": "shared"}]


@pytest.mark.asyncio
async def test_different_requests_execute_independently():
    redis_client = FakeCacheRedis()
    dedup = RedisDeduplicator(redis_client=redis_client)

    async def one():
        await asyncio.sleep(0.01)
        return {"id": "one"}

    async def two():
        await asyncio.sleep(0.01)
        return {"id": "two"}

    assert await asyncio.gather(
        dedup.execute("key-a", one),
        dedup.execute("key-b", two),
    ) == [{"id": "one"}, {"id": "two"}]


@pytest.mark.asyncio
async def test_cancellation_of_waiter_does_not_cancel_leader():
    redis_client = FakeCacheRedis()
    dedup = RedisDeduplicator(redis_client=redis_client)
    leader_finished = asyncio.Event()

    async def operation():
        await asyncio.sleep(0.05)
        leader_finished.set()
        return {"text": "shared"}

    leader = asyncio.create_task(dedup.execute("key-cancel", operation))
    await asyncio.sleep(0.005)
    waiter = asyncio.create_task(dedup.execute("key-cancel", operation))
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter

    await leader
    assert leader_finished.is_set()


@pytest.mark.asyncio
async def test_leader_failure_releases_lock_and_allows_retry():
    redis_client = FakeCacheRedis()
    dedup = RedisDeduplicator(redis_client=redis_client)
    attempts = 0

    async def operation():
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("provider failed")
        return {"text": "recovered"}

    with pytest.raises(RuntimeError, match="provider failed"):
        await dedup.execute("retry-key", operation)
    assert await dedup.execute("retry-key", operation) == {"text": "recovered"}
    assert attempts == 2


@pytest.mark.asyncio
async def test_leader_cancellation_releases_lock_and_allows_retry():
    redis_client = FakeCacheRedis()
    dedup = RedisDeduplicator(redis_client=redis_client)
    started = asyncio.Event()

    async def blocked_operation():
        started.set()
        await asyncio.sleep(10)

    leader = asyncio.create_task(dedup.execute("cancel-key", blocked_operation))
    await started.wait()
    leader.cancel()
    with pytest.raises(asyncio.CancelledError):
        await leader

    assert await dedup.execute("cancel-key", lambda: _cached_result()) == {
        "text": "retry"
    }


async def _cached_result():
    return {"text": "retry"}
