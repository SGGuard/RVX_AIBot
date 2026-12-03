import asyncio
import httpx
import pytest

from ai_circuit_breaker import (
    CircuitState,
    ProviderCircuitBreaker,
    ProviderCircuitRegistry,
    classify_provider_error,
)


def test_closed_circuit_allows_requests():
    circuit = ProviderCircuitBreaker(failure_threshold=3)
    assert circuit.allow_request().allowed
    assert circuit.state == CircuitState.CLOSED


def test_transient_failures_open_after_threshold():
    circuit = ProviderCircuitBreaker(failure_threshold=3)
    assert not circuit.record_failure("timeout")
    assert not circuit.record_failure("network")
    assert circuit.record_failure("server")
    assert circuit.state == CircuitState.OPEN


def test_open_circuit_skips_requests_until_cooldown():
    now = [100.0]
    circuit = ProviderCircuitBreaker(
        failure_threshold=1,
        cooldown_seconds=10,
        clock=lambda: now[0],
    )
    assert circuit.record_failure("timeout")
    assert not circuit.allow_request().allowed
    now[0] = 110.0
    decision = circuit.allow_request()
    assert decision.state == CircuitState.HALF_OPEN
    assert not decision.allowed


def test_half_open_allows_exactly_one_probe():
    now = [100.0]
    circuit = ProviderCircuitBreaker(
        failure_threshold=1,
        cooldown_seconds=1,
        clock=lambda: now[0],
    )
    circuit.record_failure("network")
    now[0] = 101.0
    circuit.allow_request()
    probe = circuit.allow_request()
    assert probe.allowed
    assert probe.probe
    competing = circuit.allow_request()
    assert not competing.allowed


def test_successful_probe_returns_closed():
    now = [100.0]
    circuit = ProviderCircuitBreaker(
        failure_threshold=1,
        cooldown_seconds=1,
        clock=lambda: now[0],
    )
    circuit.record_failure("server")
    now[0] = 101.0
    circuit.allow_request()
    probe = circuit.allow_request()
    circuit.record_success(probe=probe.probe)
    assert circuit.state == CircuitState.CLOSED
    assert circuit.allow_request().allowed


def test_failed_probe_reopens_circuit():
    now = [100.0]
    circuit = ProviderCircuitBreaker(
        failure_threshold=1,
        cooldown_seconds=1,
        clock=lambda: now[0],
    )
    circuit.record_failure("server")
    now[0] = 101.0
    circuit.allow_request()
    probe = circuit.allow_request()
    circuit.record_failure("timeout", probe=probe.probe)
    assert circuit.state == CircuitState.OPEN
    assert not circuit.allow_request().allowed


@pytest.mark.parametrize(
    ("status_code", "category"),
    [
        (400, "bad_request"),
        (401, "auth"),
        (403, "auth"),
        (422, "validation"),
        (429, "rate_limit"),
    ],
)
def test_non_transient_status_codes_do_not_open(status_code, category):
    circuit = ProviderCircuitBreaker(failure_threshold=1)
    assert classify_provider_error(status_code=status_code) == category
    assert not circuit.record_failure(category)
    assert circuit.state == CircuitState.CLOSED


@pytest.mark.parametrize(
    ("status_code", "category"),
    [(500, "server"), (502, "server"), (503, "server"), (504, "server")],
)
def test_server_errors_open(status_code, category):
    circuit = ProviderCircuitBreaker(failure_threshold=1)
    assert classify_provider_error(status_code=status_code) == category
    assert circuit.record_failure(category)
    assert circuit.state == CircuitState.OPEN


@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectError("network"),
        httpx.TimeoutException("timeout"),
    ],
)
def test_network_and_timeout_are_transient(error):
    category = classify_provider_error(error=error)
    assert category in {"network", "timeout"}


@pytest.mark.asyncio
async def test_concurrent_requests_one_half_open_probe_only():
    now = [100.0]
    circuit = ProviderCircuitBreaker(
        failure_threshold=1,
        cooldown_seconds=1,
        clock=lambda: now[0],
    )
    circuit.record_failure("network")
    now[0] = 101.0
    circuit.allow_request()

    async def request():
        return circuit.allow_request()

    decisions = await asyncio.gather(*(request() for _ in range(20)))
    probes = [decision for decision in decisions if decision.probe]
    assert len(probes) == 1


@pytest.mark.asyncio
async def test_cancellation_does_not_leave_probe_locked():
    now = [100.0]
    circuit = ProviderCircuitBreaker(
        failure_threshold=1,
        cooldown_seconds=1,
        clock=lambda: now[0],
    )
    circuit.record_failure("timeout")
    now[0] = 101.0
    circuit.allow_request()
    probe = circuit.allow_request()
    assert probe.allowed

    async def cancelled_probe():
        await asyncio.sleep(10)

    task = asyncio.create_task(cancelled_probe())
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    circuit.record_cancelled(probe=True)
    retry = circuit.allow_request()
    assert retry.allowed
    assert retry.probe
    assert circuit.state == CircuitState.HALF_OPEN


def test_deepseek_closed_to_open_and_open_skip():
    now = [100.0]
    registry = ProviderCircuitRegistry(
        failure_threshold=2,
        cooldown_seconds=10,
    )
    circuit = registry.for_provider("deepseek")
    circuit._clock = lambda: now[0]

    assert not circuit.record_failure("timeout")
    assert circuit.record_failure("server")
    assert circuit.state == CircuitState.OPEN
    assert not circuit.allow_request().allowed

    now[0] = 110.0
    assert circuit.allow_request().state == CircuitState.HALF_OPEN
    probe = circuit.allow_request()
    assert probe.allowed
    assert probe.probe


def test_deepseek_successful_probe_closes():
    now = [100.0]
    circuit = ProviderCircuitBreaker(
        failure_threshold=1,
        cooldown_seconds=5,
        clock=lambda: now[0],
        provider="deepseek",
    )
    circuit.record_failure("timeout")
    now[0] = 105.0
    circuit.allow_request()
    probe = circuit.allow_request()
    circuit.record_success(probe=probe.probe)
    assert circuit.state == CircuitState.CLOSED


def test_provider_open_skips_budget_reservation_and_calls_next():
    registry = ProviderCircuitRegistry(
        failure_threshold=1,
        cooldown_seconds=60,
    )
    open_circuit = registry.for_provider("groq")
    open_circuit.record_failure("server")

    reservations = []

    def reserve(provider):
        circuit = registry.for_provider(provider)
        if not circuit.allow_request().allowed:
            return None
        reservations.append(provider)
        return object()

    assert reserve("groq") is None
    assert reserve("mistral") is not None
    assert reservations == ["mistral"]


def test_deepseek_failed_probe_reopens():
    now = [100.0]
    circuit = ProviderCircuitBreaker(
        failure_threshold=1,
        cooldown_seconds=5,
        clock=lambda: now[0],
        provider="deepseek",
    )
    circuit.record_failure("server")
    now[0] = 105.0
    circuit.allow_request()
    probe = circuit.allow_request()
    circuit.record_failure("timeout", probe=probe.probe)
    assert circuit.state == CircuitState.OPEN


@pytest.mark.parametrize("provider", ["groq", "mistral", "gemini", "deepseek"])
def test_every_paid_provider_has_separate_circuit(provider):
    registry = ProviderCircuitRegistry(
        failure_threshold=2,
        cooldown_seconds=10,
    )
    circuit = registry.for_provider(provider)
    circuit.record_failure("timeout")
    assert circuit.state == CircuitState.CLOSED
    assert registry.for_provider(provider) is circuit
