import asyncio

from unittest.mock import AsyncMock

import embedded_news_analyzer as analyzer


def test_cache_hit_does_not_mutate_original_result():
    from copy import deepcopy

    news = "Bitcoin market update"
    cache_key = analyzer.hash_text(f"ru:{news}")

    original_result = {
        "simplified_text": "Исходный анализ",
        "impact_points": [
            {
                "title": "Первый пункт",
                "details": ["Исходная деталь"],
            }
        ],
        "provider": "groq",
        "processing_time_ms": 12,
    }
    cache = {cache_key: original_result}
    original_snapshot = deepcopy(original_result)

    result = asyncio.run(analyzer.analyze_news(news, cache=cache, language="ru"))

    assert result["cached"] is True
    assert result is not original_result
    assert result["impact_points"] is not original_result["impact_points"]
    assert result["impact_points"][0] is not original_result["impact_points"][0]

    result["impact_points"][0]["details"].append("Изменённая деталь")
    result["impact_points"][0]["title"] = "Изменённый заголовок"

    assert original_result == original_snapshot
    assert "cached" not in original_result


def test_cache_key_is_separated_by_language(monkeypatch):
    news = "Bitcoin market update"
    ru_key = analyzer.hash_text(f"ru:{news}")

    cache = {
        ru_key: {
            "simplified_text": "Русский анализ",
            "impact_points": ["Русский пункт"],
            "provider": "groq",
            "processing_time_ms": 10,
        }
    }

    ukrainian_result = {
        "summary_text": "Український аналіз",
        "impact_points": ["Український пункт"],
    }
    groq_mock = AsyncMock(return_value=ukrainian_result)
    monkeypatch.setattr(analyzer, "analyze_with_groq", groq_mock)

    result = asyncio.run(analyzer.analyze_news(news, cache=cache, language="uk"))

    groq_mock.assert_awaited_once()
    assert result["simplified_text"] == "Український аналіз"
    assert result["cached"] is False
    assert ru_key in cache
    assert analyzer.hash_text(f"uk:{news}") in cache


def test_provider_receives_normalized_language(monkeypatch):
    news = "Bitcoin market update"
    provider_result = {
        "summary_text": "Русский анализ",
        "impact_points": ["Первый пункт"],
    }
    groq_mock = AsyncMock(return_value=provider_result)
    monkeypatch.setattr(analyzer, "analyze_with_groq", groq_mock)

    result = asyncio.run(analyzer.analyze_news(news, language=" RU "))

    groq_mock.assert_awaited_once_with(news, language="ru")
    assert result["simplified_text"] == "Русский анализ"


def test_ollama_async_generate_runs_from_sync_function(monkeypatch):
    import ai_dialogue as dialogue

    ollama_client = type("FakeOllama", (), {})()
    ollama_client.is_available = True
    ollama_client.generate = AsyncMock(return_value="Локальный ответ")

    monkeypatch.setattr(dialogue, "OLLAMA_ENABLED", True)
    monkeypatch.setattr(dialogue, "get_ollama_client", lambda: ollama_client)
    monkeypatch.setattr(dialogue, "GROQ_API_KEY", "")
    monkeypatch.setattr(dialogue, "MISTRAL_API_KEY", "")
    monkeypatch.setattr(dialogue, "GEMINI_API_KEY", "")
    monkeypatch.setattr(dialogue, "update_metrics", lambda *args, **kwargs: None)
    monkeypatch.setattr(dialogue, "clean_hallucinations", lambda text: text)
    monkeypatch.setattr(dialogue, "trim_response_to_limit", lambda text, mode: text)
    monkeypatch.setattr(
        dialogue, "add_scam_warning_if_needed", lambda message, text: text
    )

    result = dialogue.get_ai_response_sync("Что такое Bitcoin?")

    assert result == "Локальный ответ"
    ollama_client.generate.assert_awaited_once()


def test_ollama_failure_falls_back_to_groq_without_network(monkeypatch):
    import ai_dialogue as dialogue

    ollama_client = type("FakeOllama", (), {})()
    ollama_client.is_available = True
    ollama_client.generate = AsyncMock(side_effect=RuntimeError("Ollama unavailable"))

    response = type(
        "FakeResponse",
        (),
        {
            "status_code": 200,
            "json": lambda self: {
                "choices": [{"message": {"content": "Ответ от Groq"}}]
            },
        },
    )()

    class FakeHTTPClient:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            return response

    monkeypatch.setattr(dialogue, "OLLAMA_ENABLED", True)
    monkeypatch.setattr(dialogue, "get_ollama_client", lambda: ollama_client)
    monkeypatch.setattr(dialogue, "GROQ_API_KEY", "test-key")
    monkeypatch.setattr(dialogue, "MISTRAL_API_KEY", "")
    monkeypatch.setattr(dialogue, "GEMINI_API_KEY", "")
    monkeypatch.setattr(dialogue.httpx, "Client", lambda **kwargs: FakeHTTPClient())
    monkeypatch.setattr(dialogue, "update_metrics", lambda *args, **kwargs: None)
    monkeypatch.setattr(dialogue, "clean_hallucinations", lambda text: text)
    monkeypatch.setattr(dialogue, "trim_response_to_limit", lambda text, mode: text)
    monkeypatch.setattr(
        dialogue, "add_scam_warning_if_needed", lambda message, text: text
    )

    result = dialogue.get_ai_response_sync("Что такое Bitcoin?")

    assert result == "Ответ от Groq"
    ollama_client.generate.assert_awaited_once()


def test_ai_dialogue_does_not_log_prompt_or_provider_exception(monkeypatch, caplog):
    import ai_dialogue as dialogue

    ollama_client = type("FakeOllama", (), {})()
    ollama_client.is_available = True
    ollama_client.generate = AsyncMock(
        side_effect=RuntimeError("GEMINI_API_KEY=provider-secret")
    )

    monkeypatch.setattr(dialogue, "OLLAMA_ENABLED", True)
    monkeypatch.setattr(dialogue, "get_ollama_client", lambda: ollama_client)
    monkeypatch.setattr(dialogue, "GROQ_API_KEY", "")
    monkeypatch.setattr(dialogue, "MISTRAL_API_KEY", "")
    monkeypatch.setattr(dialogue, "GEMINI_API_KEY", "")
    monkeypatch.setattr(dialogue, "update_metrics", lambda *args, **kwargs: None)

    dialogue.get_ai_response_sync("private user prompt")

    assert "private user prompt" not in caplog.text
    assert "provider-secret" not in caplog.text
    ollama_client.generate.assert_awaited_once()
