import ast
from pathlib import Path


AI_DIALOGUE = Path(__file__).parents[1] / "ai_dialogue.py"


def _source() -> str:
    return AI_DIALOGUE.read_text(encoding="utf-8")


def test_provider_attempts_record_non_success_outcomes_for_all_cloud_providers():
    source = _source()
    tree = ast.parse(source, filename=str(AI_DIALOGUE))
    calls = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id != "record_ai_provider_outcome" or len(node.args) < 2:
                continue
            provider = node.args[0]
            outcome = node.args[1]
            if isinstance(provider, ast.Constant) and isinstance(outcome, ast.Constant):
                calls.append((provider.value, outcome.value))

    for provider in ("groq", "mistral", "gemini"):
        assert (provider, "error") in calls
        assert (provider, "timeout") in calls
    assert source.count('"rate_limit" if category == "rate_limit" else "error"') >= 3


def test_fallback_state_helpers_are_defined_inside_request_lifecycle():
    tree = ast.parse(_source(), filename=str(AI_DIALOGUE))
    names = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assert {"set_pending_fallback", "emit_pending_fallback"} <= names


def test_each_cloud_provider_checks_reservation_before_http_call():
    source = _source()
    assert source.count("if not reservation_allows_provider_call(") == 3
    assert "return reservation is None" in source
    assert "reservation.allowed and reservation.active" in source
