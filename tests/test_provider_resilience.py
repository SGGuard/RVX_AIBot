import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from openai import APIConnectionError, APIStatusError

import embedded_news_analyzer as analyzer
import ollama_client as ollama_module
import teacher


class FakeAsyncOpenAI:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=AsyncMock())
        )
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        self.closed = True


def _completion(content):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


def _valid_analysis_text():
    return "<json>" + json.dumps(
        {
            "summary_text": "x" * 60,
            "impact_points": ["Market impact"],
        }
    ) + "</json>"


def _api_status_error(status_code):
    request = httpx.Request("POST", "https://provider.test/v1/chat/completions")
    response = httpx.Response(status_code, request=request)
    return APIStatusError(
        "provider-token=secret",
        response=response,
        body={"api_key": "provider-secret"},
    )


def test_groq_success_uses_one_async_request_and_closes_client(monkeypatch):
    clients = []

    def create_client(**kwargs):
        client = FakeAsyncOpenAI(**kwargs)
        client.chat.completions.create.return_value = _completion(
            _valid_analysis_text()
        )
        clients.append(client)
        return client

    monkeypatch.setattr(analyzer, "GROQ_API_KEY", "test-key")
    monkeypatch.setattr(analyzer, "AsyncOpenAI", create_client)

    result = asyncio.run(analyzer.analyze_with_groq("Market news"))

    assert result == {
        "summary_text": "x" * 60,
        "impact_points": ["Market impact"],
    }
    client = clients[0]
    client.chat.completions.create.assert_awaited_once()
    assert client.kwargs["max_retries"] == 0
    assert client.kwargs["timeout"] == analyzer.GROQ_TIMEOUT
    assert client.closed is True


@pytest.mark.parametrize(
    ("provider_name", "key_name", "base_url", "timeout_name"),
    [
        (
            "mistral",
            "MISTRAL_API_KEY",
            "https://api.mistral.ai/v1",
            "MISTRAL_TIMEOUT",
        ),
        (
            "deepseek",
            "DEEPSEEK_API_KEY",
            "https://api.deepseek.com/beta",
            "DEEPSEEK_TIMEOUT",
        ),
    ],
)
def test_fallback_openai_providers_make_one_bounded_request(
    monkeypatch, provider_name, key_name, base_url, timeout_name
):
    clients = []

    def create_client(**kwargs):
        client = FakeAsyncOpenAI(**kwargs)
        client.chat.completions.create.return_value = _completion(
            _valid_analysis_text()
        )
        clients.append(client)
        return client

    monkeypatch.setattr(analyzer, key_name, "test-key")
    monkeypatch.setattr(analyzer, "AsyncOpenAI", create_client)

    result = asyncio.run(
        getattr(analyzer, f"analyze_with_{provider_name}")("Market news")
    )

    assert result["summary_text"] == "x" * 60
    client = clients[0]
    client.chat.completions.create.assert_awaited_once()
    assert client.kwargs["base_url"] == base_url
    assert client.kwargs["timeout"] == getattr(analyzer, timeout_name)
    assert client.kwargs["max_retries"] == 0
    assert client.closed is True


def test_embedded_gemini_uses_async_single_attempt_and_closes_client(monkeypatch):
    parsed = {
        "summary_text": "x" * 60,
        "impact_points": ["Market impact"],
    }
    generate_content = AsyncMock(
        return_value=SimpleNamespace(
            text="<json>" + json.dumps(parsed) + "</json>"
        )
    )
    async_close = AsyncMock()
    sync_close = Mock()
    created = {}

    class FakeGeminiClient:
        def __init__(self, **kwargs):
            created.update(kwargs)
            self.aio = SimpleNamespace(
                models=SimpleNamespace(generate_content=generate_content),
                aclose=async_close,
            )

        def close(self):
            sync_close()

    monkeypatch.setattr(analyzer, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(
        analyzer,
        "genai",
        SimpleNamespace(Client=FakeGeminiClient),
    )

    result = asyncio.run(analyzer.analyze_with_gemini("Market news"))

    assert result == parsed
    generate_content.assert_awaited_once()
    async_close.assert_awaited_once()
    sync_close.assert_called_once()
    http_options = created["http_options"]
    assert http_options.timeout == analyzer.GEMINI_TIMEOUT * 1000
    assert http_options.retry_options.attempts == 1


@pytest.mark.parametrize(
    "failure",
    [
        asyncio.TimeoutError(),
        httpx.ConnectTimeout("connection timed out"),
        httpx.ReadTimeout("response timed out"),
        APIConnectionError(
            message="connection refused",
            request=httpx.Request("POST", "https://provider.test"),
        ),
        _api_status_error(429),
        _api_status_error(500),
        _api_status_error(401),
    ],
)
def test_groq_provider_errors_are_not_retried_or_logged(
    monkeypatch, caplog, failure
):
    clients = []

    def create_client(**kwargs):
        client = FakeAsyncOpenAI(**kwargs)
        client.chat.completions.create.side_effect = failure
        clients.append(client)
        return client

    monkeypatch.setattr(analyzer, "GROQ_API_KEY", "test-key")
    monkeypatch.setattr(analyzer, "AsyncOpenAI", create_client)

    result = asyncio.run(analyzer.analyze_with_groq("private prompt text"))

    assert result is None
    clients[0].chat.completions.create.assert_awaited_once()
    assert "provider-secret" not in caplog.text
    assert "private prompt text" not in caplog.text


def test_groq_cancellation_propagates_without_fallback(monkeypatch):
    client = FakeAsyncOpenAI()
    client.chat.completions.create.side_effect = asyncio.CancelledError
    monkeypatch.setattr(analyzer, "GROQ_API_KEY", "test-key")
    monkeypatch.setattr(analyzer, "AsyncOpenAI", lambda **_kwargs: client)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(analyzer.analyze_with_groq("news"))

    client.chat.completions.create.assert_awaited_once()
    assert client.closed is True


def test_unexpected_provider_programming_error_is_not_silently_downgraded(
    monkeypatch,
):
    client = FakeAsyncOpenAI()
    client.chat.completions.create.side_effect = RuntimeError(
        "unexpected application failure"
    )
    monkeypatch.setattr(analyzer, "GROQ_API_KEY", "test-key")
    monkeypatch.setattr(analyzer, "AsyncOpenAI", lambda **_kwargs: client)

    with pytest.raises(RuntimeError, match="unexpected application failure"):
        asyncio.run(analyzer.analyze_with_groq("news"))

    client.chat.completions.create.assert_awaited_once()


@pytest.mark.parametrize(
    "content",
    [
        None,
        "malformed provider response containing private-token=secret",
    ],
)
def test_groq_empty_or_malformed_response_is_rejected_without_leaking(
    monkeypatch, caplog, content
):
    client = FakeAsyncOpenAI()
    client.chat.completions.create.return_value = _completion(content)
    monkeypatch.setattr(analyzer, "GROQ_API_KEY", "test-key")
    monkeypatch.setattr(analyzer, "AsyncOpenAI", lambda **_kwargs: client)

    result = asyncio.run(analyzer.analyze_with_groq("private prompt"))

    assert result is None
    client.chat.completions.create.assert_awaited_once()
    assert "private-token=secret" not in caplog.text
    assert "private prompt" not in caplog.text


def test_news_uses_existing_provider_fallback_order_on_failure(monkeypatch):
    calls = []

    async def unavailable(_text, language):
        calls.append(("groq", language))
        return None

    async def available(_text, language):
        calls.append(("mistral", language))
        return {
            "summary_text": "Mistral response",
            "impact_points": ["Impact"],
        }

    async def should_not_run(_text, language):
        calls.append(("later", language))
        return None

    monkeypatch.setattr(analyzer, "analyze_with_groq", unavailable)
    monkeypatch.setattr(analyzer, "analyze_with_mistral", available)
    monkeypatch.setattr(analyzer, "analyze_with_deepseek", should_not_run)
    monkeypatch.setattr(analyzer, "analyze_with_gemini", should_not_run)

    result = asyncio.run(analyzer.analyze_news("Market news", language="ru"))

    assert result["provider"] == "mistral"
    assert result["simplified_text"] == "Mistral response"
    assert [name for name, _language in calls] == ["groq", "mistral"]


def test_news_fallback_order_and_no_user_or_prompt_data_in_logs(
    monkeypatch, caplog
):
    calls = []

    async def fail(name, _text, language):
        calls.append((name, language))
        raise RuntimeError("provider-token=secret")

    async def groq(text, language):
        return await fail("groq", text, language)

    async def mistral(text, language):
        return await fail("mistral", text, language)

    async def deepseek(text, language):
        return await fail("deepseek", text, language)

    async def gemini(text, language):
        return await fail("gemini", text, language)

    monkeypatch.setattr(analyzer, "analyze_with_groq", groq)
    monkeypatch.setattr(analyzer, "analyze_with_mistral", mistral)
    monkeypatch.setattr(analyzer, "analyze_with_deepseek", deepseek)
    monkeypatch.setattr(analyzer, "analyze_with_gemini", gemini)

    result = asyncio.run(
        analyzer.analyze_news(
            "private market prompt", user_id=987654, language=" RU "
        )
    )

    assert result["provider"] == "fallback"
    assert [name for name, _language in calls] == [
        "groq",
        "mistral",
        "deepseek",
        "gemini",
    ]
    assert all(language == "ru" for _name, language in calls)
    assert "private market prompt" not in caplog.text
    assert "987654" not in caplog.text
    assert "provider-token=secret" not in caplog.text


def test_ollama_success_uses_a_bounded_single_request(monkeypatch):
    response = SimpleNamespace(
        status_code=200,
        json=lambda: {"response": "local answer"},
    )
    calls = []

    class FakeHTTPClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, url, json):
            calls.append((url, json))
            return response

    client = ollama_module.OllamaClient(timeout=30, enable_cache=False)
    client.is_available = True
    monkeypatch.setattr(
        ollama_module.httpx,
        "AsyncClient",
        lambda timeout: (calls.append(("timeout", timeout)) or FakeHTTPClient()),
    )

    result = asyncio.run(client.generate("private prompt", timeout=8))

    assert result == "local answer"
    assert calls[0] == ("timeout", 8)
    assert len([call for call in calls if call[0] != "timeout"]) == 1


def test_ollama_timeout_is_not_retried_or_logged_with_prompt(monkeypatch, caplog):
    calls = []

    class FakeHTTPClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, *_args, **_kwargs):
            calls.append("request")
            raise ollama_module.httpx.ReadTimeout("provider-key=secret")

    client = ollama_module.OllamaClient(timeout=5, enable_cache=False)
    client.is_available = True
    monkeypatch.setattr(
        ollama_module.httpx,
        "AsyncClient",
        lambda **_kwargs: FakeHTTPClient(),
    )

    with pytest.raises(ollama_module.httpx.ReadTimeout):
        asyncio.run(client.generate("private prompt"))

    assert calls == ["request"]
    assert "provider-key=secret" not in caplog.text
    assert "private prompt" not in caplog.text


def test_ollama_cancellation_propagates(monkeypatch):
    started = asyncio.Event()

    class FakeHTTPClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, *_args, **_kwargs):
            started.set()
            await asyncio.Event().wait()

    client = ollama_module.OllamaClient(timeout=10, enable_cache=False)
    client.is_available = True
    monkeypatch.setattr(
        ollama_module.httpx,
        "AsyncClient",
        lambda **_kwargs: FakeHTTPClient(),
    )

    async def run():
        task = asyncio.create_task(client.generate("private prompt"))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())


def test_mistral_teaching_uses_single_bounded_request(monkeypatch):
    clients = []
    lesson = {
        "lesson_title": "Title",
        "content": "x" * 60,
        "key_points": ["one", "two"],
        "real_world_example": "example",
        "practice_question": "question",
        "next_topics": [],
    }

    def create_client(**kwargs):
        client = FakeAsyncOpenAI(**kwargs)
        client.chat.completions.create.return_value = _completion(
            json.dumps(lesson)
        )
        clients.append(client)
        return client

    monkeypatch.setenv("MISTRAL_API_KEY", "test-key")
    monkeypatch.setattr(teacher, "AsyncOpenAI", create_client)

    result = asyncio.run(teacher.teach_lesson_via_mistral("crypto_basics"))

    assert result["lesson_title"] == "Title"
    client = clients[0]
    client.chat.completions.create.assert_awaited_once()
    assert client.kwargs["max_retries"] == 0
    assert client.kwargs["base_url"] == "https://api.mistral.ai/v1"
    assert client.closed is True
