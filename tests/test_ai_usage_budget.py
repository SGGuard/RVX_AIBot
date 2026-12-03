from types import SimpleNamespace

import pytest
import ai_usage_budget as budget_module

from ai_usage_budget import (
    AIUsageBudget,
    AIUsageBudgetRejected,
    AIUsageBudgetUnavailable,
    AIUsageReservation,
    UsageMetadata,
    extract_usage_metadata,
)


class FakeRedis:
    def __init__(self, reserve_result=(1, "reserved")):
        self.reserve_result = reserve_result
        self.eval_calls = []

    def eval(self, *args):
        self.eval_calls.append(args)
        if len(args) > 3 and args[0] == "":  # pragma: no cover
            return [1, 0]
        if args[0].lstrip().startswith("local now"):
            if "local ttl" in args[0]:
                return list(self.reserve_result)
        return 1


@pytest.mark.parametrize(
    ("provider", "response"),
    [
        (
            "deepseek",
            SimpleNamespace(
                usage=SimpleNamespace(
                    prompt_tokens=12,
                    completion_tokens=7,
                    total_tokens=19,
                )
            ),
        ),
        (
            "groq",
            SimpleNamespace(
                usage={
                    "prompt_tokens": 12,
                    "completion_tokens": 7,
                    "total_tokens": 19,
                }
            ),
        ),
        (
            "gemini",
            SimpleNamespace(
                usage_metadata=SimpleNamespace(
                    prompt_token_count=12,
                    candidates_token_count=7,
                    total_token_count=19,
                )
            ),
        ),
    ],
)
def test_extracts_only_provider_reported_usage(provider, response):
    usage = extract_usage_metadata(provider, response)
    assert usage.available
    assert usage.input_tokens == 12
    assert usage.output_tokens == 7
    assert usage.total_tokens == 19


def test_usage_unavailable_is_not_zero():
    usage = extract_usage_metadata("unknown", object())
    assert not usage.available
    assert usage.input_tokens is None
    assert usage.output_tokens is None
    assert usage.total_tokens is None


def test_disabled_budget_never_requires_redis():
    budget = AIUsageBudget(enabled=False)
    reservation = budget.reserve("groq", "dialogue", "test-model")
    assert reservation.allowed
    budget.confirm(reservation, "success", UsageMetadata())


def test_missing_redis_client_fails_closed():
    budget = AIUsageBudget(enabled=True, daily_request_limit=10)
    with pytest.raises(AIUsageBudgetUnavailable):
        budget.reserve("groq", "dialogue", "test-model")


def test_budget_rejection_is_atomic():
    class RejectedRedis:
        def eval(self, *args):
            return [0, "daily_request_budget"]

    budget = AIUsageBudget(
        enabled=True,
        daily_request_limit=1,
        redis_client=RejectedRedis(),
    )
    with pytest.raises(AIUsageBudgetRejected, match="daily_request_budget"):
        budget.reserve("groq", "dialogue", "test-model")


def test_reservation_and_confirmation_split_outcome_and_usage():
    class AtomicRedis:
        def __init__(self):
            self.calls = []

        def eval(self, *args):
            self.calls.append(args)
            if len(args) >= 3 and args[0].lstrip().startswith("local now"):
                return [1, "reserved"]
            return 1

    redis_client = AtomicRedis()
    budget = AIUsageBudget(enabled=True, daily_request_limit=10, redis_client=redis_client)
    reservation = budget.reserve(
        "mistral",
        "dialogue",
        "test-model",
        reserved_output_tokens=100,
    )
    budget.confirm(
        reservation,
        "success",
        UsageMetadata(input_tokens=50, output_tokens=40, total_tokens=90),
        reserved_output_tokens=100,
    )
    assert len(redis_client.calls) == 2


def test_cancelled_reservation_is_released_without_call_accounting():
    class AtomicRedis:
        def __init__(self):
            self.calls = []

        def eval(self, *args):
            self.calls.append(args)
            if args[0].lstrip().startswith("local now"):
                return [1, "reserved"]
            return 1

    redis_client = AtomicRedis()
    budget = AIUsageBudget(enabled=True, daily_request_limit=10, redis_client=redis_client)
    reservation = budget.reserve(
        "gemini",
        "generation",
        "test-model",
        reserved_output_tokens=100,
    )
    budget.release(reservation, reserved_output_tokens=100)

    assert len(redis_client.calls) == 2
    assert "calls_" not in redis_client.calls[1][0]


def test_reservation_id_is_passed_to_each_atomic_script():
    redis_client = FakeRedis()
    budget = AIUsageBudget(enabled=True, redis_client=redis_client)
    reservation = budget.reserve("groq", "dialogue", "model", reserved_output_tokens=8)
    budget.confirm(reservation, "success", UsageMetadata(), reserved_output_tokens=8)

    reserve_call, confirm_call = redis_client.eval_calls
    assert reserve_call[1] == 3
    assert confirm_call[1] == 3
    assert reservation.reservation_id in reserve_call
    assert reservation.reservation_id in confirm_call


def test_confirmation_uses_reserved_amount_when_not_repeated_by_caller():
    redis_client = FakeRedis()
    budget = AIUsageBudget(enabled=True, redis_client=redis_client)
    reservation = budget.reserve(
        "groq", "dialogue", "model", reserved_output_tokens=37
    )

    budget.confirm(reservation, "success", UsageMetadata())

    confirm_call = redis_client.eval_calls[-1]
    assert reservation.reserved_output_tokens == 37
    assert confirm_call[6] == 37


@pytest.mark.parametrize("operation", ["confirm", "release"])
def test_conflicting_explicit_amount_is_rejected(operation):
    budget = AIUsageBudget(enabled=True, redis_client=FakeRedis())
    reservation = budget.reserve(
        "groq", "dialogue", "model", reserved_output_tokens=37
    )

    with pytest.raises(ValueError, match="does not match"):
        if operation == "confirm":
            budget.confirm(reservation, "success", UsageMetadata(), 36)
        else:
            budget.release(reservation, 36)


def test_release_and_confirm_scripts_are_idempotent_by_reservation_key():
    assert "if redis.call('GET', KEYS[3]) ~= 'reserved'" in budget_module._RELEASE_SCRIPT
    assert "if redis.call('GET', KEYS[3]) ~= 'reserved'" in budget_module._CONFIRM_SCRIPT
    assert "redis.call('SET', KEYS[3], 'released'" in budget_module._RELEASE_SCRIPT
    assert "redis.call('SET', KEYS[3], 'confirmed'" in budget_module._CONFIRM_SCRIPT


def test_redis_failure_is_reported_for_release_and_confirm():
    class FailingRedis:
        def eval(self, *args):
            raise OSError("redis unavailable")

    budget = AIUsageBudget(enabled=True, redis_client=FailingRedis())
    reservation = AIUsageReservation(
        allowed=True,
        reservation_id="groq:reservation",
        provider="groq",
        operation="dialogue",
        model="model",
        attempt=1,
    )
    with pytest.raises(AIUsageBudgetUnavailable):
        budget.confirm(reservation, "success", UsageMetadata())
    with pytest.raises(AIUsageBudgetUnavailable):
        budget.release(reservation)


@pytest.mark.parametrize("operation", ["confirm", "release"])
def test_unknown_redis_operation_result_fails_closed(operation):
    class UnknownResultRedis:
        def eval(self, *args):
            return "unexpected"

    budget = AIUsageBudget(enabled=True, redis_client=UnknownResultRedis())
    reservation = AIUsageReservation(
        allowed=True,
        reservation_id="groq:reservation",
        provider="groq",
        operation="dialogue",
        model="model",
        attempt=1,
    )
    with pytest.raises(AIUsageBudgetUnavailable, match="invalid"):
        if operation == "confirm":
            budget.confirm(reservation, "success", UsageMetadata())
        else:
            budget.release(reservation)


def test_unknown_existing_reservation_state_fails_closed():
    class CorruptStateRedis:
        def eval(self, script, key_count, *args):
            if script.lstrip().startswith("local now"):
                return [2, "corrupt-state"]
            return 0

    budget = AIUsageBudget(enabled=True, redis_client=CorruptStateRedis())
    with pytest.raises(AIUsageBudgetUnavailable, match="invalid reservation state"):
        budget.reserve("groq", "dialogue", "model", idempotency_key="request-1")


def test_same_idempotency_key_recovers_reservation_after_lost_response():
    class LostResponseRedis:
        def __init__(self):
            self.state = {}
            self.first_reserve = True

        def eval(self, script, key_count, *args):
            if script.lstrip().startswith("local now"):
                reservation_key = args[2]
                if self.first_reserve:
                    self.first_reserve = False
                    self.state[reservation_key] = "reserved"
                    raise OSError("response lost after Redis execution")
                return [2, self.state[reservation_key]]
            return 1

    redis_client = LostResponseRedis()
    budget = AIUsageBudget(enabled=True, redis_client=redis_client)
    with pytest.raises(AIUsageBudgetUnavailable):
        budget.reserve("groq", "dialogue", "model", idempotency_key="request-1")

    recovered = budget.reserve(
        "groq", "dialogue", "model", idempotency_key="request-1"
    )
    assert recovered.state == "reserved"
    assert recovered.reservation_id.startswith("groq:idem:")
    budget.confirm(recovered, "success", UsageMetadata(), reserved_output_tokens=10)


@pytest.mark.parametrize("terminal_state", ["confirmed", "released"])
def test_repeated_reserve_does_not_reauthorize_terminal_reservation(terminal_state):
    class TerminalRedis:
        def eval(self, script, key_count, *args):
            if script.lstrip().startswith("local now"):
                return [2, terminal_state]
            return 0

    budget = AIUsageBudget(enabled=True, redis_client=TerminalRedis())
    reservation = budget.reserve(
        "groq", "dialogue", "model", idempotency_key="finished-request"
    )

    assert reservation.state == terminal_state
    assert reservation.active is False
    assert reservation.allowed is False


def test_idempotency_key_is_scoped_and_stable():
    budget = AIUsageBudget(enabled=True, redis_client=FakeRedis())
    first = budget.reserve("groq", "dialogue", "model", idempotency_key="request-1")
    repeated = budget.reserve("groq", "dialogue", "model", idempotency_key="request-1")
    different = budget.reserve("groq", "dialogue", "model", idempotency_key="request-2")
    assert first.reservation_id == repeated.reservation_id
    assert first.reservation_id != different.reservation_id
    assert "request-1" not in first.reservation_id


def test_idempotency_key_scope_separates_provider_model_and_attempt():
    budget = AIUsageBudget(enabled=True, redis_client=FakeRedis())
    same_provider = budget.reserve(
        "groq", "dialogue", "model-a", attempt=1, idempotency_key="request-1"
    )
    other_model = budget.reserve(
        "groq", "dialogue", "model-b", attempt=1, idempotency_key="request-1"
    )
    other_attempt = budget.reserve(
        "groq", "dialogue", "model-a", attempt=2, idempotency_key="request-1"
    )
    other_provider = budget.reserve(
        "mistral", "dialogue", "model-a", attempt=1, idempotency_key="request-1"
    )

    assert len({
        same_provider.reservation_id,
        other_model.reservation_id,
        other_attempt.reservation_id,
        other_provider.reservation_id,
    }) == 4
