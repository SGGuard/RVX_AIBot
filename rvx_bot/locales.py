from dataclasses import dataclass


@dataclass(frozen=True)
class Copy:
    welcome: str
    start_description: str
    help_description: str
    settings_description: str
    settings_button: str
    language_prompt: str
    language_saved: str


LANGUAGE_NAMES = {"ru": "Русский", "uk": "Українська", "en": "English"}
DEFAULT_LANGUAGE = "en"

COPY = {
    "ru": Copy(
        welcome=(
            "Привет! Рад знакомству 👋\n\n"
            "Выбирай удобный язык в настройках. Если захочешь снова открыть "
            "это приветствие, отправь /start. Список команд — /help."
        ),
        start_description="Показать приветствие",
        help_description="Показать список команд",
        settings_description="Изменить язык",
        settings_button="⚙️ Настройки",
        language_prompt="🌐 Выбери язык общения:",
        language_saved="✅ Язык сохранён. Используй /start, чтобы увидеть приветствие.",
    ),
    "uk": Copy(
        welcome=(
            "Привіт! Радий знайомству 👋\n\n"
            "Вибирай зручну мову в налаштуваннях. Щоб знову відкрити "
            "це привітання, надішли /start. Список команд — /help."
        ),
        start_description="Показати привітання",
        help_description="Показати список команд",
        settings_description="Змінити мову",
        settings_button="⚙️ Налаштування",
        language_prompt="🌐 Вибери мову спілкування:",
        language_saved="✅ Мову збережено. Скористайся /start, щоб побачити привітання.",
    ),
    "en": Copy(
        welcome=(
            "Hi! Nice to meet you 👋\n\n"
            "Pick your language in Settings. You can return to this screen "
            "with /start. For available commands, use /help."
        ),
        start_description="Show the welcome message",
        help_description="Show available commands",
        settings_description="Change your language",
        settings_button="⚙️ Settings",
        language_prompt="🌐 Choose your language:",
        language_saved="✅ Language saved. Use /start to see the welcome message.",
    ),
}


def language_from_telegram(code: str | None) -> str:
    language = (code or "").strip().lower().replace("_", "-").split("-", 1)[0]
    return language if language in COPY else DEFAULT_LANGUAGE
