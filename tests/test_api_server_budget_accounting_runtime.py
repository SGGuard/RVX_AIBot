from types import SimpleNamespace

import httpx
import pytest

pytest.importorskip("PIL", reason="Pillow is required to import api_server")
import api_server
from ai_circuit_breaker import ProviderCircuitRegistry
from ai_usage_budget import AIUsageBudgetUnavailable, AIUsageReservation


def _reservation(provider, *, active=True):
    return AIUsageReservation(
        allowed=active,
        reservation_id=f"{provider}-runtime",
        provider=provider,
        operation="generation",
        model="test-model",
        attempt=1,
        state="reserved" if active else "confirmed",
        reserved_output_tokens=8,
    )


class _Budget:
    enabled = True

    def __init__(self, reservation, *, confirm_error=None, release_error=None):
        self.reservation = reservation
        self.confirm_error = confirm_error
        self.release_error = release_error
        self.confirm_calls = []
        self.release_calls = []

    def reserve(self, **kwargs):
        return self.reservation

    def confirm(self, *args, **kwargs):
        self.confirm_calls.append((args, kwargs))
        if self.confirm_error:
            raise self.confirm_error

    def release(self, *args, **kwargs):
        self.release_calls.append((args, kwargs))
        if self.release_error:
            raise self.release_error


class _DeepSeekClient:
    def __init__(self, *, error=None):
        self.calls = 0
        self.error = error
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    async def create(self, **kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="deepseek ok"))],
            usage=SimpleNamespace(prompt_tokens=2, completion_tokens=3, total_tokens=5),
        )


class _GeminiModels:
    def __init__(self, *, error=None):
        self.calls = 0
        self.error = error

    async def generate_content(self, **kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        return SimpleNamespace(
            text="gemini ok",
            usage_metadata=SimpleNamespace(
                prompt_token_count=2,
                candidates_token_count=3,
                total_token_count=5,
            ),
        )


class _GeminiClient:
    def __init__(self, *, error=None):
        self.aio = SimpleNamespace(models=_GeminiModels(error=error))


def _patch_common(monkeypatch, budget, outcomes):
    monkeypatch.setattr(api_server, "ai_usage_budget", budget)
    monkeypatch.setattr(api_server, "ai_circuit_registry", ProviderCircuitRegistry())
    monkeypatch.setattr(
        api_server,
        "record_ai_usage",
        lambda provider, operation, outcome, *args: outcomes.append(
            (provider, operation, outcome)
        ),
    )


@pytest.mark.asyncio
async def test_deepseek_success_and_uncertain_confirm_record_unknown(monkeypatch):
    outcomes = []
    budget = _Budget(
        _reservation("deepseek"),
        confirm_error=AIUsageBudgetUnavailable("response unknown"),
    )
    provider = _DeepSeekClient()
    _patch_common(monkeypatch, budget, outcomes)
    monkeypatch.setattr(api_server, "deepseek_client", provider)

    result = await api_server.call_deepseek_with_retry("system", "hello")

    assert result == "deepseek ok"
    assert provider.calls == 1
    assert outcomes == [("deepseek", "generation", "unknown")]
    assert len(budget.confirm_calls) == 1


@pytest.mark.asyncio
async def test_gemini_success_and_confirm_success_record_execution_outcome(monkeypatch):
    outcomes = []
    budget = _Budget(_reservation("gemini"))
    provider = _GeminiClient()
    _patch_common(monkeypatch, budget, outcomes)

    result = await api_server.call_gemini_with_retry(
        provider, "test-model", ["hello"], {}
    )

    assert result.text == "gemini ok"
    assert provider.aio.models.calls == 1
    assert outcomes == [("gemini", "image_generation", "success")]
    assert len(budget.confirm_calls) == 1


@pytest.mark.asyncio
async def test_deepseek_provider_error_with_uncertain_confirm_has_one_call(monkeypatch):
    outcomes = []
    budget = _Budget(
        _reservation("deepseek"),
        confirm_error=AIUsageBudgetUnavailable("response unknown"),
    )
    provider = _DeepSeekClient(error=httpx.HTTPError("provider failed"))
    _patch_common(monkeypatch, budget, outcomes)
    monkeypatch.setattr(api_server, "deepseek_client", provider)

    result = await api_server.call_deepseek_with_retry("system", "hello")

    assert result is None
    assert provider.calls == 1
    assert outcomes == [("deepseek", "generation", "unknown")]


@pytest.mark.asyncio
async def test_gemini_terminal_reservation_blocks_provider_call(monkeypatch):
    outcomes = []
    budget = _Budget(_reservation("gemini", active=False))
    provider = _GeminiClient()
    _patch_common(monkeypatch, budget, outcomes)

    result = await api_server.call_gemini_with_retry(
        provider, "test-model", ["hello"], {}
    )

    assert result is None
    assert provider.aio.models.calls == 0
    assert outcomes == []
    assert budget.confirm_calls == []
