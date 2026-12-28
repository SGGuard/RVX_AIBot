import os
import re
from dataclasses import dataclass, field
from pathlib import Path


_SEC_USER_AGENT = re.compile(r"[ -~]{1,120} [A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}")


def _telegram_id(raw: str) -> int | None:
    value = raw.strip()
    if len(value) <= 16 and value.isascii() and value.isdecimal() and 0 < int(value) < 2**52:
        return int(value)
    return None


class ConfigurationError(ValueError):
    """The process environment is missing a required setting."""


@dataclass(frozen=True)
class Settings:
    telegram_token: str = field(repr=False)
    language_db: Path = Path(".rvx-state/languages.db")
    gemini_api_key: str = field(default="", repr=False)
    welcome_preload_chat_id: int | None = field(default=None, repr=False)

    coingecko_api_key: str = field(default="", repr=False)
    sec_user_agent: str = field(default="", repr=False)
    admin_user_id: int | None = field(default=None, repr=False)
    analytics_test_ids: frozenset[int] = field(default_factory=frozenset, repr=False)

    @classmethod
    def from_env(cls) -> "Settings":
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        if not token:
            raise ConfigurationError("Set TELEGRAM_BOT_TOKEN before starting the bot.")
        gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
        coingecko_key = os.environ.get("COINGECKO_API_KEY", "").strip()
        raw_sec_agent = os.environ.get("SEC_EDGAR_USER_AGENT", "").strip()
        sec_agent = raw_sec_agent if _SEC_USER_AGENT.fullmatch(raw_sec_agent) else ""
        preload_chat_id = _telegram_id(os.environ.get("WELCOME_PRELOAD_CHAT_ID", ""))
        admin_user_id = _telegram_id(os.environ.get("RVX_ADMIN_USER_ID", ""))
        test_ids = frozenset(
            value for token in os.environ.get("RVX_ANALYTICS_TEST_USER_IDS", "").split(",")
            if (value := _telegram_id(token)) is not None
        )
        if os.getenv("RAILWAY_ENVIRONMENT_ID") or os.getenv("RAILWAY_PROJECT_ID"):
            mount = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", "").strip()
            if not mount or not Path(mount).is_dir():
                raise ConfigurationError("Attach a Railway volume for language settings.")
            language_db = Path(mount) / "rvx-bot" / "languages.db"
        else:
            language_db = cls.language_db
        return cls(
            token, language_db, gemini_api_key=gemini_key, welcome_preload_chat_id=preload_chat_id,
            coingecko_api_key=coingecko_key, sec_user_agent=sec_agent,
            admin_user_id=admin_user_id, analytics_test_ids=test_ids,
        )
