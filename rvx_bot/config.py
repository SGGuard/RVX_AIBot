import os
from dataclasses import dataclass, field
from pathlib import Path


class ConfigurationError(ValueError):
    """The process environment is missing a required setting."""


@dataclass(frozen=True)
class Settings:
    telegram_token: str = field(repr=False)
    language_db: Path = Path(".rvx-state/languages.db")
    groq_api_key: str = field(default="", repr=False)

    @classmethod
    def from_env(cls) -> "Settings":
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        if not token:
            raise ConfigurationError("Set TELEGRAM_BOT_TOKEN before starting the bot.")
        groq_key = os.environ.get("GROQ_API_KEY", "").strip()
        if os.getenv("RAILWAY_ENVIRONMENT_ID") or os.getenv("RAILWAY_PROJECT_ID"):
            mount = os.environ.get("RAILWAY_VOLUME_MOUNT_PATH", "").strip()
            if not mount or not Path(mount).is_dir():
                raise ConfigurationError("Attach a Railway volume for language settings.")
            return cls(token, Path(mount) / "rvx-bot" / "languages.db", groq_key)
        return cls(token, groq_api_key=groq_key)
