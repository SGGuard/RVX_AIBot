import os
import subprocess
import sys
from pathlib import Path

import pytest

import config


def test_config_main_does_not_print_secret_values():
    """Running config.py must never expose API or bot token values."""
    config_path = Path(config.__file__).resolve()
    secrets = {
        "TELEGRAM_BOT_TOKEN": "TEST_TELEGRAM_SECRET_SENTINEL_7391",
        "GEMINI_API_KEY": "TEST_GEMINI_SECRET_SENTINEL_8426",
    }

    env = os.environ.copy()
    env.update(secrets)

    result = subprocess.run(
        [sys.executable, str(config_path)],
        cwd=config_path.parent,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    output = result.stdout + result.stderr

    for secret in secrets.values():
        assert secret not in output


@pytest.mark.parametrize(
    "admin_token",
    [
        None,
        "",
        "replace_with_a_long_random_admin_token",
        "admin_token_change_this_to_secure_random_token_in_production",
    ],
)
def test_non_development_config_rejects_missing_or_example_admin_token(
    monkeypatch, caplog, admin_token
):
    monkeypatch.setattr(config, "ENVIRONMENT", "production")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(config, "DEBUG_MODE", False)
    if admin_token is None:
        monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    else:
        monkeypatch.setenv("ADMIN_TOKEN", admin_token)

    with pytest.raises(ValueError):
        config.validate_config(require_bot=False)
    assert "ADMIN_TOKEN" in caplog.text


def test_non_development_config_accepts_custom_admin_token(monkeypatch):
    monkeypatch.setattr(config, "ENVIRONMENT", "production")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(config, "DEBUG_MODE", False)
    monkeypatch.setenv("ADMIN_TOKEN", "a-custom-production-admin-token")

    assert config.validate_config(require_bot=False) is True


def test_env_example_does_not_override_secure_environment_default():
    env_example = Path(__file__).resolve().parents[1] / ".env.example"

    assert not any(
        line.strip() == "ENVIRONMENT=development"
        for line in env_example.read_text(encoding="utf-8").splitlines()
    )


def test_unset_environment_defaults_to_production_and_disables_docs(tmp_path):
    environment = os.environ.copy()
    environment.pop("ENVIRONMENT", None)
    environment.pop("RAILWAY_ENVIRONMENT", None)
    environment.pop("RAILWAY_PROJECT_ID", None)
    environment.update(
        {
            "ADMIN_TOKEN": "test-production-admin-token",
            "AUTH_DB_PATH": str(tmp_path / "auth_keys.sqlite3"),
            "BOT_API_KEY": "test-api-key",
            "DEBUG_MODE": "false",
            "GEMINI_API_KEY": "test-gemini-key",
            "TELEGRAM_BOT_TOKEN": "test-bot-token",
        }
    )
    script = """
import config
from fastapi.testclient import TestClient
import api_server

assert config.ENVIRONMENT == "production"
assert api_server.app.docs_url is None
assert api_server.app.redoc_url is None
assert api_server.app.openapi_url is None

client = TestClient(api_server.app)
for path in ("/docs", "/redoc", "/openapi.json"):
    assert client.get(path).status_code == 404, path
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "placeholder",
    [
        "ЗАМЕНИ_НА_КЛЮЧ_ИЗ_MISTRAL",
        "replace_with_your_telegram_bot_token",
        "replace_with_your_gemini_api_key",
        "replace_with_a_long_random_admin_token",
        "replace_with_a_long_random_bot_api_key",
        "replace_with_at_least_32_random_characters",
        "replace_with_your_coingecko_api_key",
        "admin_token_change_this_to_secure_random_token_in_production",
        "your_telegram_bot_token_here",
        "your_gemini_api_key_here",
        "your_api_key_here",
        "your_new_key_here",
        "your_api_key",
        "your_coingecko_pro_api_key_here",
    ],
)
def test_config_secret_placeholder_is_not_configured(placeholder):
    assert config._is_configured_secret(placeholder) is False
    assert config._is_configured_secret(f"  {placeholder.upper()}  ") is False


def test_build_api_headers_rejects_placeholder_bot_key(monkeypatch):
    monkeypatch.setattr(
        config, "BOT_API_KEY", "replace_with_a_long_random_bot_api_key"
    )

    with pytest.raises(ValueError, match="placeholder"):
        config.build_api_headers()


def test_build_api_headers_rejects_placeholder_signing_secret(monkeypatch):
    monkeypatch.setattr(config, "BOT_API_KEY", "test-api-key")
    monkeypatch.setattr(
        config, "USER_ID_SIGNING_SECRET",
        "replace_with_at_least_32_random_characters",
    )

    with pytest.raises(ValueError, match="placeholder"):
        config.build_api_headers(user_id=123)


def test_config_accepts_ollama_without_cloud_providers(monkeypatch):
    monkeypatch.setattr(config, "DEEPSEEK_API_KEY", "")
    monkeypatch.setattr(config, "ENVIRONMENT", "development")
    monkeypatch.setattr(config, "OLLAMA_ENABLED", True)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(
        config,
        "AI_PROVIDERS",
        {
            "groq": {"api_key": ""},
            "mistral": {"api_key": ""},
            "gemini": {"api_key": ""},
        },
    )

    assert config.validate_config(require_bot=False) is True



def test_config_accepts_deepseek_without_other_providers(monkeypatch):
    monkeypatch.setattr(config, "ENVIRONMENT", "development")
    monkeypatch.setattr(config, "OLLAMA_ENABLED", False)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "DEEPSEEK_API_KEY", "test-deepseek-api-key")
    monkeypatch.setattr(
        config, "AI_PROVIDERS",
        {
            "groq": {"api_key": ""},
            "mistral": {"api_key": ""},
            "gemini": {"api_key": ""},
        },
    )

    assert config.validate_config(require_bot=False) is True

def test_config_rejects_missing_providers_when_ollama_disabled(monkeypatch):
    monkeypatch.setattr(config, "DEEPSEEK_API_KEY", "")
    monkeypatch.setattr(config, "ENVIRONMENT", "development")
    monkeypatch.setattr(config, "OLLAMA_ENABLED", False)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(
        config,
        "AI_PROVIDERS",
        {
            "groq": {"api_key": ""},
            "mistral": {"api_key": ""},
            "gemini": {"api_key": ""},
        },
    )

    with pytest.raises(ValueError, match="Конфигурация невалидна"):
        config.validate_config(require_bot=False)


def test_config_rejects_ai_provider_placeholders(monkeypatch, caplog):
    monkeypatch.setattr(config, "OLLAMA_ENABLED", False)
    monkeypatch.setattr(config, "ENVIRONMENT", "production")
    monkeypatch.setattr(config, "DEBUG_MODE", False)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "your_gemini_api_key_here")
    monkeypatch.setattr(
        config, "AI_PROVIDERS",
        {
            "groq": {"api_key": ""},
            "mistral": {"api_key": ""},
            "gemini": {"api_key": "your_gemini_api_key_here"},
        },
    )
    monkeypatch.setenv("ADMIN_TOKEN", "test-production-admin-token")

    with pytest.raises(ValueError):
        config.validate_config(require_bot=False)
    assert "Ни один AI провайдер не настроен" in caplog.text


def test_config_rejects_placeholder_signing_secret(monkeypatch, caplog):
    monkeypatch.setattr(config, "ENVIRONMENT", "production")
    monkeypatch.setattr(config, "DEBUG_MODE", False)
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(
        config, "USER_ID_SIGNING_SECRET",
        "replace_with_at_least_32_random_characters",
    )
    monkeypatch.setenv("ADMIN_TOKEN", "test-production-admin-token")

    with pytest.raises(ValueError):
        config.validate_config(require_bot=False)
    assert "USER_ID_SIGNING_SECRET содержит placeholder" in caplog.text
