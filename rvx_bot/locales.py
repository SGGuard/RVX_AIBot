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
            "👋 Добро пожаловать в RVX!\n\n"
            "Здесь можно выбрать удобный язык общения с ботом. "
            "Изменить его можно в любой момент в настройках.\n\n"
            "Список команд — /help."
        ),
        start_description="Показать приветствие",
        help_description="Показать список команд",
        settings_description="Изменить язык",
        settings_button="⚙️ Настройки языка",
        language_prompt="🌐 Выбери язык общения:",
        language_saved="✅ Язык сохранён. Используй /start, чтобы увидеть приветствие.",
    ),
    "uk": Copy(
        welcome=(
            "👋 Вітаю в RVX!\n\n"
            "Тут можна вибрати зручну мову спілкування з ботом. "
            "Змінити її можна будь-коли в налаштуваннях.\n\n"
            "Список команд — /help."
        ),
        start_description="Показати привітання",
        help_description="Показати список команд",
        settings_description="Змінити мову",
        settings_button="⚙️ Налаштування мови",
        language_prompt="🌐 Вибери мову спілкування:",
        language_saved="✅ Мову збережено. Скористайся /start, щоб побачити привітання.",
    ),
    "en": Copy(
        welcome=(
            "👋 Welcome to RVX!\n\n"
            "Choose the language you want to use with the bot. "
            "You can change it anytime in settings.\n\n"
            "See /help for available commands."
        ),
        start_description="Show the welcome message",
        help_description="Show available commands",
        settings_description="Change your language",
        settings_button="⚙️ Language settings",
        language_prompt="🌐 Choose your language:",
        language_saved="✅ Language saved. Use /start to see the welcome message.",
    ),
}


def language_from_telegram(code: str | None) -> str:
    language = (code or "").strip().lower().replace("_", "-").split("-", 1)[0]
    return language if language in COPY else DEFAULT_LANGUAGE
