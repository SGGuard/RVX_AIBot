import pytest

import ai_dialogue
from ai_usage_budget import AIUsageBudgetRejected, AIUsageReservation


def _reservation(provider: str, *, allowed=True, state="reserved"):
    return AIUsageReservation(
        allowed=allowed,
        reservation_id=f"{provider}-reservation",
        provider=provider,
        operation="dialogue",
        model="test-model",
        attempt=1,
        state=state,
        reserved_output_tokens=8,
    )


class _Budget:
    enabled = True

    def __init__(self, reservations):
        self.reservations = list(reservations)
        self.reserve_calls = []
        self.confirm_calls = []

    def reserve(self, **kwargs):
        self.reserve_calls.append(kwargs)
        reservation = self.reservations.pop(0)
        if isinstance(reservation, BaseException):
            raise reservation
        return reservation

    def confirm(self, *args, **kwargs):
        self.confirm_calls.append((args, kwargs))


class _Response:
    def __init__(self, status_code, provider):
        self.status_code = status_code
        self.provider = provider

    def json(self):
        return {"choices": [{"message": {"content": "fallback ok"}}]}


class _Client:
    def __init__(self, calls, responses):
        self.calls = calls
        self.responses = responses

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, *args, **kwargs):
        provider = "groq" if "groq" in kwargs.get("headers", {}).get("Authorization", "") else "mistral"
        self.calls.append(provider)
        return self.responses.pop(0)


def _configure(monkeypatch, budget, calls, responses):
    monkeypatch.setattr(ai_dialogue, "OLLAMA_ENABLED", False)
    monkeypatch.setattr(ai_dialogue, "GROQ_API_KEY", "groq-key")
    monkeypatch.setattr(ai_dialogue, "MISTRAL_API_KEY", "mistral-key")
    monkeypatch.setattr(ai_dialogue, "GEMINI_API_KEY", "")
    monkeypatch.setattr(ai_dialogue, "get_ai_usage_budget", lambda: budget)
    monkeypatch.setattr(
        ai_dialogue.httpx,
        "Client",
        lambda *args, **kwargs: _Client(calls, responses),
    )


def test_provider_failure_uses_new_reservation_for_fallback(monkeypatch):
    calls = []
    budget = _Budget([_reservation("groq"), _reservation("mistral")])
    _configure(monkeypatch, budget, calls, [_Response(500, "groq"), _Response(200, "mistral")])

    result = ai_dialogue.get_ai_response_sync("hello", timeout=1, ai_budget=budget)

    assert result == "fallback ok"
    assert calls == ["groq", "mistral"]
    assert [call["provider"] for call in budget.reserve_calls] == ["groq", "mistral"]
    assert len(budget.confirm_calls) == 2


@pytest.mark.parametrize("state", ["confirmed", "released"])
def test_terminal_first_reservation_never_reaches_fallback(monkeypatch, state):
    calls = []
    budget = _Budget([_reservation("groq", allowed=False, state=state)])
    _configure(monkeypatch, budget, calls, [])

    result = ai_dialogue.get_ai_response_sync("hello", timeout=1, ai_budget=budget)

    assert result is None
    assert calls == []
    assert budget.confirm_calls == []
    assert len(budget.reserve_calls) == 1


def test_denied_second_reservation_does_not_call_fallback_provider(monkeypatch):
    calls = []
    budget = _Budget([
        _reservation("groq"),
        _reservation("mistral", allowed=False, state="released"),
    ])
    _configure(monkeypatch, budget, calls, [_Response(500, "groq")])

    result = ai_dialogue.get_ai_response_sync("hello", timeout=1, ai_budget=budget)

    assert result is None
    assert calls == ["groq"]
    assert len(budget.reserve_calls) == 2
    assert len(budget.confirm_calls) == 1


def test_failed_second_reservation_does_not_call_fallback_provider(monkeypatch):
    calls = []
    budget = _Budget([_reservation("groq"), AIUsageBudgetRejected("budget")])
    _configure(monkeypatch, budget, calls, [_Response(500, "groq")])

    with pytest.raises(AIUsageBudgetRejected):
        ai_dialogue.get_ai_response_sync("hello", timeout=1, ai_budget=budget)

    assert calls == ["groq"]
    assert len(budget.reserve_calls) == 2
    assert len(budget.confirm_calls) == 1
