import pytest

import config
import api_server


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        ValueError("Invalid test configuration"),
        RuntimeError("Unexpected validation failure"),
    ],
)
async def test_lifespan_stops_startup_when_config_validation_fails(monkeypatch, error):
    def fail_validation(**_kwargs):
        raise error

    monkeypatch.setattr(config, "validate_config", fail_validation)

    with pytest.raises(type(error), match=str(error)):
        async with api_server.lifespan(api_server.app):
            pytest.fail("Application startup continued after validation failure")


@pytest.mark.asyncio
async def test_lifespan_skips_cloud_clients_for_placeholder_keys(monkeypatch):
    from unittest.mock import Mock

    monkeypatch.setattr(config, "ENVIRONMENT", "development")
    monkeypatch.setattr(config, "OLLAMA_ENABLED", False)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "your_gemini_api_key_here")
    monkeypatch.setattr(config, "DEEPSEEK_API_KEY", "your_deepseek_api_key_here")
    monkeypatch.setattr(
        config,
        "AI_PROVIDERS",
        {
            "groq": {"api_key": "test-groq-api-key"},
            "mistral": {"api_key": ""},
            "gemini": {"api_key": "your_gemini_api_key_here"},
        },
    )

    monkeypatch.setattr(api_server, "OLLAMA_ENABLED", False)
    monkeypatch.setattr(api_server, "DEEPSEEK_API_KEY", "your_deepseek_api_key_here")
    monkeypatch.setattr(api_server, "GEMINI_API_KEY", "your_gemini_api_key_here")
    monkeypatch.setattr(api_server, "deepseek_client", None)
    monkeypatch.setattr(api_server, "client", None)
    monkeypatch.setattr(api_server, "CACHE_ENABLED", False)
    monkeypatch.setattr(api_server, "RATE_LIMIT_ENABLED", False)
    monkeypatch.setattr(api_server, "init_auth_database", lambda: None)
    monkeypatch.setattr(api_server, "get_safe_logger", lambda logger: logger)
    monkeypatch.setattr(
        api_server.security_manager,
        "get_security_stats",
        lambda: {
            "total_events": 0,
            "critical_count": 0,
            "high_count": 0,
            "failures": 0,
        },
    )

    deepseek_constructor = Mock()
    gemini_constructor = Mock()
    monkeypatch.setattr(api_server, "OpenAI", deepseek_constructor)
    monkeypatch.setattr(api_server.genai, "Client", gemini_constructor)

    async with api_server.lifespan(api_server.app):
        assert api_server.deepseek_client is None
        assert api_server.client is None

    deepseek_constructor.assert_not_called()
    gemini_constructor.assert_not_called()
