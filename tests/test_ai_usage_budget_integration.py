"""Real Redis integration tests for AI usage reservations.

These tests intentionally require a dedicated, empty Redis DB 9. They never
call FLUSHDB/FLUSHALL and delete only keys created by the current test.
"""

import concurrent.futures
import os
import secrets
from urllib.parse import urlsplit

import pytest

redis = pytest.importorskip("redis", reason="redis package is required")
from redis.exceptions import AuthenticationError, ConnectionError as RedisConnectionError

from ai_usage_budget import (
    AIUsageBudget,
    AIUsageReservation,
    UsageMetadata,
)


pytestmark = pytest.mark.integration


def _require_test_url() -> str:
    url = os.getenv("AI_BUDGET_TEST_REDIS_URL")
    if not url:
        pytest.skip("Set AI_BUDGET_TEST_REDIS_URL to a dedicated Redis DB 9")
    parsed = urlsplit(url)
    if parsed.scheme not in {"redis", "rediss"} or parsed.path.strip("/") != "9":
        pytest.fail("AI_BUDGET_TEST_REDIS_URL must target dedicated Redis DB 9")
    if parsed.hostname in {"localhost", "127.0.0.1", "::1"} and parsed.port != 6389:
        pytest.fail("Use the isolated Redis test port 6389, not the default Redis port")
    return url


@pytest.fixture
def budget_redis():
    url = _require_test_url()
    client = redis.Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=1,
        socket_timeout=1,
    )
    try:
        client.ping()
        if client.dbsize() != 0:
            pytest.fail("Dedicated Redis DB 9 is not empty; refusing to touch unknown keys")
    except AuthenticationError:
        client.close()
        pytest.fail("Redis rejected the configured test credentials")
    except (RedisConnectionError, OSError, TimeoutError) as error:
        client.close()
        pytest.skip(f"Dedicated Redis test instance is unavailable: {type(error).__name__}")

    created_keys: set[str] = set()
    lock_key = "rvx:ai-budget-integration:lock"
    lock_token = secrets.token_hex(16)
    try:
        acquired = client.set(lock_key, lock_token, nx=True, ex=3600)
    except (RedisConnectionError, OSError, TimeoutError) as error:
        client.close()
        pytest.skip(f"Dedicated Redis test instance is unavailable: {type(error).__name__}")
    if not acquired:
        client.close()
        pytest.fail("Another AI budget integration run is using Redis DB 9")
    created_keys.add(lock_key)

    def register_reservation(reservation: AIUsageReservation) -> None:
        global_key, provider_key = AIUsageBudget(
            enabled=True, redis_client=client
        )._day_keys(reservation.provider)
        created_keys.update(
            {
                global_key,
                provider_key,
                f"{global_key}:reservation:{reservation.reservation_id}",
            }
        )

    yield client, register_reservation

    try:
        if created_keys - {lock_key}:
            # The DB lock guarantees that this run is the sole owner of the
            # otherwise shared global/provider counter keys.
            client.delete(*(created_keys - {lock_key}))
        client.eval(
            "if redis.call('GET', KEYS[1]) == ARGV[1] then "
            "return redis.call('DEL', KEYS[1]) else return 0 end",
            1,
            lock_key,
            lock_token,
        )
    finally:
        client.close()


def _budget(client, **kwargs) -> AIUsageBudget:
    return AIUsageBudget(enabled=True, redis_client=client, **kwargs)


def test_reserve_confirm_and_counters(budget_redis):
    client, register = budget_redis
    budget = _budget(client)
    reservation = budget.reserve("groq", "dialogue", "model", reserved_output_tokens=8)
    register(reservation)
    budget.confirm(
        reservation,
        "success",
        UsageMetadata(input_tokens=3, output_tokens=5, total_tokens=8),
    )
    global_key, provider_key = budget._day_keys("groq")
    assert client.hget(global_key, "requests") == "1"
    assert client.hget(global_key, "reserved_output_tokens") == "0"
    assert client.hget(global_key, "total_tokens") == "8"
    assert client.hget(provider_key, "requests") == "1"
    assert client.hget(provider_key, "calls_success") == "1"
    assert client.get(f"{global_key}:reservation:{reservation.reservation_id}") == "confirmed"


def test_reserve_release_and_repeated_terminal_operations(budget_redis):
    client, register = budget_redis
    budget = _budget(client)
    reservation = budget.reserve("groq", "dialogue", "model", reserved_output_tokens=9)
    register(reservation)
    budget.release(reservation)
    budget.release(reservation)
    budget.confirm(reservation, "late", UsageMetadata())
    global_key, provider_key = budget._day_keys("groq")
    assert client.hget(global_key, "reserved_output_tokens") == "0"
    assert client.hget(global_key, "requests") == "1"
    assert client.hget(global_key, "calls_late") is None
    assert client.hget(provider_key, "calls_late") is None


def test_idempotent_reserve_reuses_one_reservation(budget_redis):
    client, register = budget_redis
    budget = _budget(client)
    first = budget.reserve("groq", "dialogue", "model", 1, 10, "request-1")
    register(first)
    repeated = budget.reserve("groq", "dialogue", "model", 1, 10, "request-1")
    assert repeated.reservation_id == first.reservation_id
    global_key, provider_key = budget._day_keys("groq")
    assert client.hget(global_key, "requests") == "1"
    assert client.hget(global_key, "reserved_output_tokens") == "10"
    assert client.hget(provider_key, "requests") == "1"


def test_concurrent_reserve_is_limited_atomically(budget_redis):
    client, register = budget_redis
    budget = _budget(client, daily_request_limit=3)

    def reserve_one(index):
        try:
            reservation = budget.reserve("groq", "dialogue", "model", idempotency_key=f"r-{index}")
            register(reservation)
            return True
        except Exception:
            return False

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(reserve_one, range(20)))
    assert sum(results) == 3


def test_concurrent_confirm_and_release_are_single_completion(budget_redis):
    client, register = budget_redis
    budget = _budget(client)
    reservation = budget.reserve("groq", "dialogue", "model", reserved_output_tokens=12)
    register(reservation)

    def confirm():
        budget.confirm(reservation, "success", UsageMetadata(output_tokens=12))

    def release():
        budget.release(reservation)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _: (confirm(), release()), range(8)))
    global_key, provider_key = budget._day_keys("groq")
    assert client.hget(global_key, "reserved_output_tokens") == "0"
    assert client.hget(global_key, "calls_success") in {None, "1"}
    assert client.hget(provider_key, "calls_success") in {None, "1"}


def test_fallback_attempts_use_distinct_reservations(budget_redis):
    client, register = budget_redis
    budget = _budget(client)
    first = budget.reserve("groq", "dialogue", "model", idempotency_key="attempt-1")
    second = budget.reserve("mistral", "dialogue", "model", idempotency_key="attempt-2")
    register(first)
    register(second)
    assert first.reservation_id != second.reservation_id
    budget.release(first)
    budget.confirm(second, "success", UsageMetadata())


