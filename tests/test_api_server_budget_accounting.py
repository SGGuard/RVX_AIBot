from pathlib import Path


API_SERVER = Path(__file__).parents[1] / "api_server.py"


def _function_source(name: str, next_name: str) -> str:
    source = API_SERVER.read_text(encoding="utf-8")
    start = source.index(f"async def {name}")
    end = source.index(f"async def {next_name}", start)
    return source[start:end]


def test_deepseek_unknown_confirm_is_not_recorded_as_success():
    source = _function_source("call_deepseek_with_retry", "call_gemini_with_retry")
    assert source.count('accounting_outcome = "unknown"') >= 4
    assert '"generation", accounting_outcome' in source


def test_gemini_image_unknown_confirm_is_not_recorded_as_success():
    source = _function_source("call_gemini_with_retry", "_close_provider_clients")
    assert source.count('accounting_outcome = "unknown"') >= 4
    assert '"image_generation",\n        accounting_outcome' in source


def test_release_uncertainty_is_not_treated_as_confirmed_accounting():
    source = API_SERVER.read_text(encoding="utf-8")
    assert "except AIUsageBudgetUnavailable:\n                pass" in source
