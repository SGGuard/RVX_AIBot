# config.py
# Централизованная конфигурация для RVX Bot
# Version: 0.25.0

import os
import pathlib
import hashlib
import hmac
import tempfile
from urllib.parse import urlsplit, urlunsplit
from dotenv import load_dotenv

load_dotenv()


def resolve_api_url(raw_url: str | None = None) -> str:
    """Normalize a backend URL to the final /explain_news endpoint."""
    candidate = (raw_url or os.getenv("API_URL_NEWS") or os.getenv("API_URL") or "http://localhost:8000").strip()
    if not candidate:
        candidate = "http://localhost:8000"

    parsed = urlsplit(candidate)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("API URL must be an absolute HTTP(S) URL with a hostname")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("API URL must not contain credentials, a query, or a fragment")

    path = parsed.path.rstrip("/")
    if path.endswith("/health"):
        path = path[:-len("/health")]
    if not path.endswith("/explain_news"):
        path = f"{path}/explain_news"

    return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def resolve_api_base_url(raw_url: str | None = None) -> str:
    """Return the base API origin without the /explain_news route."""
    return resolve_api_url(raw_url).removesuffix("/explain_news")


def build_api_headers(user_id: int | None = None) -> dict[str, str]:
    """Create authenticated headers for bot-to-backend requests."""
    if not _is_configured_secret(BOT_API_KEY):
        raise ValueError("BOT_API_KEY is missing or contains an example placeholder")

    headers = {"Authorization": f"Bearer {BOT_API_KEY.strip()}"}
    if user_id is not None:
        if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id < 1:
            raise ValueError("user_id must be a positive integer")
    if user_id is not None and USER_ID_SIGNING_SECRET:
        if not _is_configured_secret(USER_ID_SIGNING_SECRET):
            raise ValueError("USER_ID_SIGNING_SECRET contains an example placeholder")
        user_id_value = str(user_id)
        signature = hmac.new(
            USER_ID_SIGNING_SECRET.encode("utf-8"),
            user_id_value.encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
        headers["X-User-ID"] = user_id_value
        headers["X-User-ID-Signature"] = signature
    return headers


def validate_api_url(url: str, insecure_hosts: set[str] | None = None) -> None:
    """Require HTTPS except for explicitly trusted local/private service hosts."""
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("API URL must be an absolute HTTP(S) URL with a hostname")
    if parsed.scheme == "http":
        allowed_hosts = {"localhost", "127.0.0.1", "::1"}
        allowed_hosts.update(host.lower() for host in (insecure_hosts or set()))
        if parsed.hostname.lower() not in allowed_hosts:
            raise ValueError("Remote API_URL_NEWS must use HTTPS")

# ============================================================================
# TELEGRAM CONFIGURATION
# ============================================================================
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_API_ID = os.getenv("TELEGRAM_API_ID", "")
TELEGRAM_API_HASH = os.getenv("TELEGRAM_API_HASH", "")

# ============================================================================
# API SERVER CONFIGURATION
# ============================================================================
API_URL_NEWS = resolve_api_url(os.getenv("API_URL_NEWS") or os.getenv("API_URL"))
API_BASE_URL = resolve_api_base_url(API_URL_NEWS)
API_EXPLAIN_NEWS_ENDPOINT = API_URL_NEWS
API_HEALTH_ENDPOINT = f"{API_BASE_URL}/health"
API_TIMEOUT_SECONDS = int(float(os.getenv("API_TIMEOUT", "10")))

BOT_API_KEY = os.getenv("BOT_API_KEY", "")
USER_ID_SIGNING_SECRET = os.getenv("USER_ID_SIGNING_SECRET", "").strip()
_CONFIG_SECRET_PLACEHOLDERS = {
    "замени_на_ключ_из_mistral",
    "replace_with_your_telegram_bot_token",
    "replace_with_your_gemini_api_key",
    "replace_with_a_long_random_admin_token",
    "replace_with_a_long_random_bot_api_key",
    "replace_with_at_least_32_random_characters",
    "replace_with_your_coingecko_api_key",
    "admin_token_change_this_to_secure_random_token_in_production",
    "your_telegram_bot_token_here",
    "your_gemini_api_key_here",
    "your_deepseek_api_key_here",
    "your_api_key_here",
    "your_new_key_here",
    "your_api_key",
    "your_coingecko_pro_api_key_here",
}


def _is_configured_secret(value: str | None) -> bool:
    """Return False for empty values and documented example placeholders."""
    normalized = (value or "").strip().casefold()
    return bool(normalized) and normalized not in _CONFIG_SECRET_PLACEHOLDERS


# ============================================================================
# AI MODEL CONFIGURATION
# ============================================================================
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
OLLAMA_ENABLED = os.getenv("OLLAMA_ENABLED", "true").strip().lower() == "true"
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
GEMINI_TIMEOUT = int(os.getenv("GEMINI_TIMEOUT", "30"))

# AI Provider Fallback Chain
AI_PROVIDERS = {
    "groq": {
        "enabled": True,
        "timeout": 5,
        "model": "mixtral-8x7b-32768",
        "api_key": os.getenv("GROQ_API_KEY", ""),
    },
    "mistral": {
        "enabled": True,
        "timeout": 10,
        "model": "mistral-large-latest",
        "api_key": os.getenv("MISTRAL_API_KEY", ""),
    },
    "gemini": {
        "enabled": True,
        "timeout": 30,
        "model": GEMINI_MODEL,
        "api_key": GEMINI_API_KEY,
    },
}

# ============================================================================
# DATABASE CONFIGURATION - CRITICAL FIX #4: Валидировать путь БД
# ============================================================================
_raw_db_path = os.getenv("DATABASE_PATH", "./rvx_bot.db")

def _validate_and_resolve_db_path(path_str: str) -> str:
    """
    Валидирует и резолвит путь к БД для защиты от path traversal атак.
    
    Гарантирует что путь:
    - Разрешается полностью (без .., etc)
    - Находится в текущей рабочей директории или безопасном месте
    - Имеет расширение .db
    
    Args:
        path_str: Путь из переменной окружения
        
    Returns:
        Валидированный абсолютный путь
        
    Raises:
        ValueError: Если путь небезопасен
    """
    try:
        # Резолвим путь (удаляем .., ., etc)
        resolved = pathlib.Path(path_str).resolve()
        
        # Проверяем что путь имеет расширение .db
        if resolved.suffix != '.db':
            raise ValueError(f"Database path must have .db extension: {path_str}")
        
        # Разрешаем: текущую директорию, системную временную директорию и home.
        cwd = pathlib.Path.cwd().resolve()
        safe_roots = (
            cwd,
            pathlib.Path.home().resolve(),
            pathlib.Path(tempfile.gettempdir()).resolve(),
        )
        if not any(resolved == root or resolved.is_relative_to(root) for root in safe_roots):
            raise ValueError(f"Database path is outside safe directories: {resolved}")
        
        return str(resolved)
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(f"Invalid database path '{path_str}': {e}")

# Применяем валидацию (исключение при неправильном пути)
try:
    DATABASE_PATH = _validate_and_resolve_db_path(_raw_db_path)
except ValueError as e:
    raise ValueError(f"DATABASE_PATH validation failed: {e}")

DATABASE_POOL_SIZE = int(os.getenv("DATABASE_POOL_SIZE", "5"))
DATABASE_TIMEOUT = int(os.getenv("DATABASE_TIMEOUT", "30"))

# ============================================================================
# CACHE CONFIGURATION
# ============================================================================
CACHE_ENABLED = os.getenv("CACHE_ENABLED", "true").lower() == "true"
CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL", "86400"))  # 24 hours
CACHE_MAX_SIZE = int(os.getenv("CACHE_MAX_SIZE", "100"))

# Redis configuration (optional)
REDIS_ENABLED = os.getenv("REDIS_ENABLED", "false").lower() == "true"
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", None)

# ============================================================================
# RATE LIMITING
# ============================================================================
RATE_LIMIT_REQUESTS = int(os.getenv("RATE_LIMIT_REQUESTS", "10"))
RATE_LIMIT_PERIOD = int(os.getenv("RATE_LIMIT_PERIOD", "60"))  # seconds
RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "true").lower() == "true"

# ============================================================================
# BOT BEHAVIOR
# ============================================================================
BOT_MAX_MESSAGE_LENGTH = int(os.getenv("BOT_MAX_MESSAGE_LENGTH", "4096"))
BOT_CHUNK_SIZE = int(os.getenv("BOT_CHUNK_SIZE", "3000"))
BOT_TYPING_SPEED = int(os.getenv("BOT_TYPING_SPEED", "50"))  # chars per second

# 👑 CREATOR: ID 7216426044 - Owner of RVX_AIBot
BOT_ADMIN_IDS = [7216426044] + [int(x) for x in os.getenv("BOT_ADMIN_IDS", "0").split(",") if x.isdigit()]
BOT_OWNER_ID = int(os.getenv("BOT_OWNER_ID", "7216426044"))  # Creator ID

# ============================================================================
# FEATURES
# ============================================================================
FEATURE_QUESTS_ENABLED = os.getenv("FEATURE_QUESTS_ENABLED", "true").lower() == "true"
FEATURE_EDUCATION_ENABLED = os.getenv("FEATURE_EDUCATION_ENABLED", "true").lower() == "true"
FEATURE_ANALYTICS_ENABLED = os.getenv("FEATURE_ANALYTICS_ENABLED", "true").lower() == "true"
FEATURE_FEEDBACK_ENABLED = os.getenv("FEATURE_FEEDBACK_ENABLED", "true").lower() == "true"

# ============================================================================
# QUEST CONFIGURATION
# ============================================================================
QUEST_DAILY_REWARD_POINTS = int(os.getenv("QUEST_DAILY_REWARD", "50"))
QUEST_WEEKLY_REWARD_POINTS = int(os.getenv("QUEST_WEEKLY_REWARD", "200"))
QUEST_MAX_ACTIVE_QUESTS = int(os.getenv("QUEST_MAX_ACTIVE", "5"))
QUEST_MIN_COMPLETE_TIME = int(os.getenv("QUEST_MIN_TIME", "300"))  # 5 minutes

# ============================================================================
# DROPS CONFIGURATION
# ============================================================================
DROPS_MIN_AMOUNT = int(os.getenv("DROPS_MIN_AMOUNT", "1"))
DROPS_MAX_AMOUNT = int(os.getenv("DROPS_MAX_AMOUNT", "1000"))
DROPS_DEFAULT_RARITY = os.getenv("DROPS_DEFAULT_RARITY", "common")

# ============================================================================
# LOGGING CONFIGURATION
# ============================================================================
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
LOG_FORMAT = os.getenv("LOG_FORMAT", "json")  # json or text
LOG_TO_FILE = os.getenv("LOG_TO_FILE", "false").lower() == "true"
LOG_FILE_PATH = os.getenv("LOG_FILE_PATH", "./logs/bot.log")

# ============================================================================
# DEVELOPMENT / PRODUCTION
# ============================================================================
ENVIRONMENT = os.getenv("ENVIRONMENT", "production").strip().lower()
DEBUG_MODE = os.getenv("DEBUG_MODE", "true").lower() == "true"
PORT = int(os.getenv("PORT", "8000"))

# ============================================================================
# VALIDATION
# ============================================================================
def validate_config(require_bot: bool = True):
    """
    Проверить критические значения конфигурации.
    
    Гарантирует:
    - Все обязательные переменные окружения установлены
    - HTTPS используется для remote URLs
    - Хотя бы один AI провайдер доступен
    
    Raises:
        ValueError: Если критические параметры отсутствуют или невалидны
    """
    import logging
    logger = logging.getLogger("config")
    errors = []
    warnings = []
    
    # CRITICAL CHECKS
    if require_bot:
        if not _is_configured_secret(TELEGRAM_BOT_TOKEN):
            errors.append("❌ TELEGRAM_BOT_TOKEN не установлен или содержит placeholder")
        if not _is_configured_secret(BOT_API_KEY):
            errors.append("❌ BOT_API_KEY не установлен или содержит placeholder")

    if USER_ID_SIGNING_SECRET:
        if not _is_configured_secret(USER_ID_SIGNING_SECRET):
            errors.append("❌ USER_ID_SIGNING_SECRET содержит placeholder")
        elif len(USER_ID_SIGNING_SECRET) < 32:
            errors.append("❌ USER_ID_SIGNING_SECRET должен содержать не менее 32 символов")
    else:
        warnings.append("⚠️ USER_ID_SIGNING_SECRET не установлен: атрибуция X-User-ID отключена")
    
    # Check at least one AI provider is configured
    providers_configured = sum([
        _is_configured_secret(AI_PROVIDERS["groq"].get("api_key", "")),
        _is_configured_secret(AI_PROVIDERS["mistral"].get("api_key", "")),
        _is_configured_secret(GEMINI_API_KEY),
        _is_configured_secret(DEEPSEEK_API_KEY),
        OLLAMA_ENABLED,
    ])
    
    if providers_configured == 0:
        errors.append("❌ Ни один AI провайдер не настроен (требуется Ollama или GROQ_API_KEY, MISTRAL_API_KEY, GEMINI_API_KEY, DEEPSEEK_API_KEY)")
    
    # HTTPS CHECK for remote APIs
    if require_bot:
        insecure_hosts = {
            host.strip().lower()
            for host in os.getenv("API_INSECURE_HOSTS", "").split(",")
            if host.strip()
        }
        try:
            validate_api_url(API_URL_NEWS, insecure_hosts=insecure_hosts)
        except ValueError as e:
            errors.append(f"❌ SECURITY: {e}")
    
    # Non-development deployments must not start with a missing or example admin token.
    if ENVIRONMENT != "development":
        admin_token = os.getenv("ADMIN_TOKEN", "").strip()
        if not admin_token:
            errors.append("❌ ADMIN_TOKEN не установлен для рабочего окружения")
        elif not _is_configured_secret(admin_token):
            errors.append("❌ ADMIN_TOKEN содержит стандартное значение; замените его случайным секретом")

    # PRODUCTION CHECKS
    if ENVIRONMENT == "production":
        if not _is_configured_secret(GEMINI_API_KEY):
            warnings.append("⚠️ PRODUCTION: GEMINI_API_KEY не установлен (fallback использует другие провайдеры)")
        
        if DEBUG_MODE:
            warnings.append("⚠️ PRODUCTION: DEBUG_MODE включен (отключить для продакшена)")
    
    # Log errors and warnings
    if errors or warnings:
        logger.warning("\n" + "="*70)
        if errors:
            logger.error("❌ КРИТИЧЕСКИЕ ОШИБКИ КОНФИГУРАЦИИ:")
            for error in errors:
                logger.error(f"  {error}")
        if warnings:
            logger.warning("⚠️ ПРЕДУПРЕЖДЕНИЯ КОНФИГУРАЦИИ:")
            for warning in warnings:
                logger.warning(f"  {warning}")
        logger.warning("="*70 + "\n")
    
    # Raise on critical errors
    if errors:
        raise ValueError(f"Конфигурация невалидна. Найдено {len(errors)} критических ошибок.")
    
    return True

# ============================================================================
# EXPORT
# ============================================================================
if __name__ == "__main__":
    print("✅ Конфигурация загружена успешно")
    print(f"📍 Окружение: {ENVIRONMENT}")
    print(f"📊 Database: {DATABASE_PATH}")
    print(f"💾 Cache: {'✅ Включен' if CACHE_ENABLED else '❌ Отключен'}")
    print(f"🔴 Redis: {'✅ Включен' if REDIS_ENABLED else '❌ Отключен'}")
