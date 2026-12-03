import pytest

import ai_dialogue
from ai_usage_budget import AIUsageBudgetUnavailable, AIUsageReservation


def _reservation(*, allowed: bool, state: str) -> AIUsageReservation:
    return AIUsageReservation(
        allowed=allowed,
        reservation_id="provider-auth-test",
        provider="groq",
        operation="dialogue",
        model="test-model",
        attempt=1,
        state=state,
        reserved_output_tokens=8,
    )


class _Budget:
    enabled = True

    def __init__(self, reservation):
        self.reservation = reservation
        self.confirm_calls = []

    def reserve(self, **kwargs):
        return self.reservation

    def confirm(self, *args, **kwargs):
        self.confirm_calls.append((args, kwargs))


class _UncertainConfirmBudget(_Budget):
    def confirm(self, *args, **kwargs):
        self.confirm_calls.append((args, kwargs))
        raise AIUsageBudgetUnavailable("response unknown")


class _Response:
    status_code = 200

    def __init__(self, provider):
        self.provider = provider

    def json(self):
        if self.provider == "gemini":
            return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
        return {"choices": [{"message": {"content": "ok"}}]}


class _Client:
    def __init__(self, calls, provider):
        self.calls = calls
        self.provider = provider

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, *args, **kwargs):
        self.calls.append((self.provider, args, kwargs))
        return _Response(self.provider)


@pytest.mark.parametrize("state", ["confirmed", "released"])
def test_terminal_reservation_blocks_all_provider_http_calls(monkeypatch, state):
    calls = []
    budget = _Budget(_reservation(allowed=False, state=state))
    monkeypatch.setattr(ai_dialogue, "OLLAMA_ENABLED", False)
    monkeypatch.setattr(ai_dialogue, "GROQ_API_KEY", "test-groq")
    monkeypatch.setattr(ai_dialogue, "MISTRAL_API_KEY", "")
    monkeypatch.setattr(ai_dialogue, "GEMINI_API_KEY", "")
    monkeypatch.setattr(ai_dialogue, "get_ai_usage_budget", lambda: budget)
    monkeypatch.setattr(
        ai_dialogue.httpx,
        "Client",
        lambda *args, **kwargs: _Client(calls, "groq"),
    )

    result = ai_dialogue.get_ai_response_sync("hello", timeout=1, ai_budget=budget)

    assert result is None
    assert calls == []
    assert budget.confirm_calls == []


@pytest.mark.parametrize(
    ("provider", "key_name"),
    [("groq", "GROQ_API_KEY"), ("mistral", "MISTRAL_API_KEY"), ("gemini", "GEMINI_API_KEY")],
)
def test_active_reservation_allows_provider_http_call(monkeypatch, provider, key_name):
    calls = []
    budget = _Budget(_reservation(allowed=True, state="reserved"))
    for name in ("GROQ_API_KEY", "MISTRAL_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.setattr(ai_dialogue, name, "test-key" if name == key_name else "")
    monkeypatch.setattr(ai_dialogue, "OLLAMA_ENABLED", False)
    monkeypatch.setattr(ai_dialogue, "get_ai_usage_budget", lambda: budget)
    monkeypatch.setattr(
        ai_dialogue.httpx,
        "Client",
        lambda *args, **kwargs: _Client(calls, provider),
    )

    result = ai_dialogue.get_ai_response_sync("hello", timeout=1, ai_budget=budget)

    assert result == "ok"
    assert len(calls) == 1
    assert calls[0][0] == provider


def test_provider_success_with_uncertain_confirm_is_reported_as_unknown(monkeypatch):
    calls = []
    budget = _UncertainConfirmBudget(_reservation(allowed=True, state="reserved"))
    monkeypatch.setattr(ai_dialogue, "OLLAMA_ENABLED", False)
    monkeypatch.setattr(ai_dialogue, "GROQ_API_KEY", "test-groq")
    monkeypatch.setattr(ai_dialogue, "MISTRAL_API_KEY", "")
    monkeypatch.setattr(ai_dialogue, "GEMINI_API_KEY", "")
    monkeypatch.setattr(ai_dialogue, "get_ai_usage_budget", lambda: budget)
    monkeypatch.setattr(
        ai_dialogue.httpx,
        "Client",
        lambda *args, **kwargs: _Client(calls, "groq"),
    )
    recorded = []
    monkeypatch.setattr(
        ai_dialogue,
        "record_ai_usage",
        lambda provider, operation, outcome, *args: recorded.append(outcome),
    )

    result = ai_dialogue.get_ai_response_sync("hello", timeout=1, ai_budget=budget)

    assert result == "ok"
    assert len(calls) == 1
    assert recorded == ["unknown"]
