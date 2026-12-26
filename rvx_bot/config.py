import os
from dataclasses import dataclass, field


class ConfigurationError(ValueError):
    """The process environment is missing a required setting."""


@dataclass(frozen=True)
class Settings:
    telegram_token: str = field(repr=False)

    @classmethod
    def from_env(cls) -> "Settings":
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        if not token:
            raise ConfigurationError("Set TELEGRAM_BOT_TOKEN before starting the bot.")
        return cls(telegram_token=token)
