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
            "Пришли текст, фото или пересланный пост, и я объясню его простыми словами. "
            "Для разбора отправляю текст и фото в Google Gemini.\n\n"
            "Язык можно изменить в настройках. Список команд — /help."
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
            "Надішли текст, фото або пересланий допис, і я поясню його простими словами. "
            "Для розбору надсилаю текст і фото до Google Gemini.\n\n"
            "Мову можна змінити в налаштуваннях. Список команд — /help."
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
            "Send a text, photo, or forwarded post and I’ll explain it in plain language. "
            "The post’s text and images are sent to Google Gemini for analysis.\n\n"
            "Change your language in Settings. See /help for commands."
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


@dataclass(frozen=True)
class NewsCopy:
    automatic: str
    invalid_length: str
    links: str
    busy: str
    unavailable: str
    no_readable_source: str
    image_skipped: str
    headings: tuple[str, str, str]


NEWS_COPY = {
    "ru": NewsCopy(
        "Просто пришли текст, фото или пересланный пост. Разбор начнётся автоматически.",
        "Пришли непустой текст до {limit} символов.",
        "Пришли сам текст новости без ссылок.",
        "Очередь разбора заполнена. Пришли это сообщение ещё раз чуть позже.",
        "Сейчас не удалось разобрать сообщение. Пришли его ещё раз чуть позже.",
        "Не удалось прочитать текст или фото. Пришли текст новости или обычное фото.",
        "Не все изображения удалось учесть в разборе.",
        ("Что произошло", "Почему это важно", "Чего пока не знаем"),
    ),
    "uk": NewsCopy(
        "Просто надішли текст, фото або пересланий допис. Розбір почнеться автоматично.",
        "Надішли непорожній текст до {limit} символів.",
        "Надішли сам текст новини без посилань.",
        "Черга розбору заповнена. Надішли це повідомлення ще раз трохи пізніше.",
        "Зараз не вдалося розібрати повідомлення. Надішли його ще раз трохи пізніше.",
        "Не вдалося прочитати текст чи фото. Надішли текст новини або звичайне фото.",
        "Не всі зображення вдалося врахувати в розборі.",
        ("Що сталося", "Чому це важливо", "Чого поки не знаємо"),
    ),
    "en": NewsCopy(
        "Just send a text, photo or forwarded post. The explanation starts automatically.",
        "Send some text, up to {limit} characters.",
        "Send the article text without links.",
        "The explanation queue is full. Send this message again in a moment.",
        "I couldn’t explain that message right now. Send it again in a moment.",
        "I couldn’t read any text or photo. Send the article text or a regular photo.",
        "Some images couldn’t be included in this explanation.",
        ("What happened", "Why it matters", "What we don’t know yet"),
    ),
}
