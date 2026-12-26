from dataclasses import dataclass


@dataclass(frozen=True)
class Copy:
    welcome_title: str
    welcome: str
    start_description: str
    help_description: str
    settings_description: str
    settings_button: str
    guide_button: str
    roadmap_button: str
    back_button: str
    language_prompt: str
    language_saved: str
    guide: str
    roadmap_intro: str
    roadmap_groups: tuple[str, str, str]


LANGUAGE_NAMES = {"ru": "Русский", "uk": "Українська", "en": "English"}
DEFAULT_LANGUAGE = "en"

COPY = {
    "ru": Copy(
        welcome_title="RVX | Криптоассистент",
        welcome=(
            "Разбирайся в криптовалютах, финансах и технологиях без лишнего шума.\n\n"
            "📰 Для начала отправь сюда новость, ссылку или скриншот, чтобы получить понятный разбор.\n"
            "🔖 Сохраняй интересные материалы в закладки.\n\n"
            "Выбери нужный раздел в меню ниже."
        ),
        start_description="Показать приветствие",
        help_description="Показать список команд",
        settings_description="Изменить язык",
        settings_button="⚙️ Настройки",
        guide_button="📖 Как пользоваться",
        roadmap_button="🚧 В разработке",
        back_button="⬅️ Назад",
        language_prompt="🌐 Выбери язык общения:",
        language_saved="✅ Язык сохранён.",
        guide=(
            "📰 Отправь текст новости, пересланный пост, фото или публичную ссылку прямо в чат.\n"
            "📊 Получи объяснение и оценку влияния на криптовалюты и фондовый рынок.\n"
            "🔖 Сохрани полезный разбор в закладках.\n"
            "🎓 Задай вопрос о криптовалютах или финансах и получи простое объяснение.\n\n"
            "Пример новости: «Инфляция в США замедлилась».\n"
            "Пример разбора: ожидания снижения ставок могут косвенно повлиять на акции и криптовалюты. "
            "Заранее предсказать цены нельзя.\n\n"
            "Не все ссылки доступны для чтения. Максимум две ссылки на сообщение."
        ),
        roadmap_intro="Эти функции запланированы и пока недоступны.",
        roadmap_groups=("Обучение", "Инструменты", "Личный кабинет"),
    ),
    "uk": Copy(
        welcome_title="RVX | Криптоасистент",
        welcome=(
            "Розбирайся в криптовалютах, фінансах і технологіях без зайвого шуму.\n\n"
            "📰 Для початку надішли сюди новину, посилання або знімок екрана й отримай зрозумілий розбір.\n"
            "🔖 Зберігай цікаві матеріали в закладках.\n\n"
            "Вибери потрібний розділ у меню нижче."
        ),
        start_description="Показати привітання",
        help_description="Показати список команд",
        settings_description="Змінити мову",
        settings_button="⚙️ Налаштування",
        guide_button="📖 Як користуватися",
        roadmap_button="🚧 У розробці",
        back_button="⬅️ Назад",
        language_prompt="🌐 Вибери мову спілкування:",
        language_saved="✅ Мову збережено.",
        guide=(
            "📰 Надішли текст новини, пересланий допис, фото або публічне посилання прямо в чат.\n"
            "📊 Отримай пояснення й оцінку впливу на криптовалюти та фондовий ринок.\n"
            "🔖 Збережи корисний розбір у закладках.\n"
            "🎓 Запитай про криптовалюти чи фінанси й отримай просте пояснення.\n\n"
            "Приклад новини: «Інфляція у США сповільнилася».\n"
            "Приклад розбору: очікування зниження ставок можуть опосередковано вплинути на акції та криптовалюти. "
            "Заздалегідь передбачити ціни неможливо.\n\n"
            "Не всі посилання доступні для читання. Максимум два посилання на повідомлення."
        ),
        roadmap_intro="Ці функції заплановані й поки недоступні.",
        roadmap_groups=("Навчання", "Інструменти", "Особистий кабінет"),
    ),
    "en": Copy(
        welcome_title="RVX | Crypto Assistant",
        welcome=(
            "Make sense of crypto, finance, and technology without the noise.\n\n"
            "📰 Start by sending a news item, link, or screenshot here for a plain-language breakdown.\n"
            "🔖 Bookmark anything you want to revisit.\n\n"
            "Choose a section from the menu below."
        ),
        start_description="Show the welcome message",
        help_description="Show available commands",
        settings_description="Change your language",
        settings_button="⚙️ Settings",
        guide_button="📖 How to use RVX",
        roadmap_button="🚧 In development",
        back_button="⬅️ Back",
        language_prompt="🌐 Choose your language:",
        language_saved="✅ Language saved.",
        guide=(
            "📰 Send a news article, forwarded post, photo, or public link right in this chat.\n"
            "📊 Get a plain-language explanation and an assessment of the impact on crypto and stock markets.\n"
            "🔖 Save useful explanations to your bookmarks.\n"
            "🎓 Ask a question about crypto or finance for a simple explanation.\n\n"
            "Example headline: “U.S. inflation slows.”\n"
            "Example analysis: expectations of lower interest rates could indirectly affect stocks and crypto. "
            "Future prices remain uncertain.\n\n"
            "Some links are unavailable to read. Send up to two links per message."
        ),
        roadmap_intro="These features are planned and aren’t available yet.",
        roadmap_groups=("Learning", "Tools", "Your account"),
    ),
}


ROADMAP_GROUPS = (
    ("lessons", "courses", "quests", "resources"),
    ("calculator", "airdrops", "activities"),
    ("profile", "stats", "leaderboard", "history"),
)
ROADMAP_SECTIONS = frozenset(section for group in ROADMAP_GROUPS for section in group)

SECTION_LABELS = {
    "ru": {
        "lessons": "Уроки", "courses": "Курсы",
        "profile": "Профиль", "quests": "Задания",
        "stats": "Статистика", "leaderboard": "Рейтинг",
        "resources": "Ресурсы", "bookmarks": "Закладки",
        "calculator": "Калькулятор", "airdrops": "Аирдропы",
        "activities": "Активности", "history": "История",
    },
    "uk": {
        "lessons": "Уроки", "courses": "Курси",
        "profile": "Профіль", "quests": "Завдання",
        "stats": "Статистика", "leaderboard": "Рейтинг",
        "resources": "Ресурси", "bookmarks": "Закладки",
        "calculator": "Калькулятор", "airdrops": "Аірдропи",
        "activities": "Активності", "history": "Історія",
    },
    "en": {
        "lessons": "Lessons", "courses": "Courses",
        "profile": "Profile", "quests": "Quests",
        "stats": "Stats", "leaderboard": "Leaderboard",
        "resources": "Resources", "bookmarks": "Bookmarks",
        "calculator": "Calculator", "airdrops": "Airdrops",
        "activities": "Activities", "history": "History",
    },
}


@dataclass(frozen=True)
class BookmarkCopy:
    save: str
    saved: str
    already_saved: str
    empty: str
    page: str
    saved_at: str
    delete: str
    deleted: str
    missing: str


BOOKMARK_COPY = {
    "ru": BookmarkCopy(
        "🔖 Сохранить", "Разбор сохранён.", "Этот разбор уже сохранён.",
        "Закладок пока нет.", "Страница {current} из {total}", "Сохранено {date}",
        "🗑 Удалить", "Закладка удалена.", "Эта закладка или кнопка уже недоступна.",
    ),
    "uk": BookmarkCopy(
        "🔖 Зберегти", "Розбір збережено.", "Цей розбір уже збережено.",
        "Закладок поки немає.", "Сторінка {current} з {total}", "Збережено {date}",
        "🗑 Видалити", "Закладку видалено.", "Ця закладка або кнопка вже недоступна.",
    ),
    "en": BookmarkCopy(
        "🔖 Save", "Explanation saved.", "This explanation is already saved.",
        "No bookmarks yet.", "Page {current} of {total}", "Saved {date}",
        "🗑 Delete", "Bookmark deleted.", "This bookmark or button is no longer available.",
    ),
}


def language_from_telegram(code: str | None) -> str:
    language = (code or "").strip().lower().replace("_", "-").split("-", 1)[0]
    return language if language in COPY else DEFAULT_LANGUAGE


@dataclass(frozen=True)
class NewsCopy:
    automatic: str
    invalid_length: str
    links_rejected: str
    links_unavailable: str
    links_limit: str
    links_send_text: str
    read_sources: str
    rate_limited: str
    busy: str
    unavailable: str
    temporarily_unavailable: str
    no_readable_source: str
    image_skipped: str
    headings: tuple[str, str, str, str]
    market_labels: tuple[str, str]
    market_relations: dict[str, str]
    trade_note: str


NEWS_COPY = {
    "ru": NewsCopy(
        "Пришли текст, фото, публичную ссылку или пересланный пост. Разбор начнётся автоматически.",
        "Пришли непустой текст до {limit} символов.",
        "Ссылки, отклонённые проверкой безопасности: {count}.",
        "Ссылки, которые не удалось прочитать: {count}.",
        "Проверяю не больше 2 ссылок за сообщение.",
        "Вставь текст новости в чат, и я его разберу.",
        "Прочитанные источники",
        "Достигнут лимит запросов. Попробуй чуть позже.",
        "Очередь разбора заполнена. Пришли это сообщение ещё раз чуть позже.",
        "Сейчас не удалось разобрать сообщение. Пришли его ещё раз чуть позже.",
        "Сервис разбора временно недоступен. Попробуй отправить сообщение чуть позже.",
        "Не удалось прочитать текст или фото. Пришли текст новости или обычное фото.",
        "Не все изображения удалось учесть в разборе.",
        ("Что произошло", "Почему это важно", "Чего пока не знаем", "Влияние на рынки"),
        ("Криптовалюты", "Фондовый рынок и индексы"),
        {"direct": "прямое", "indirect": "косвенное", "not_established": "связь не установлена"},
        "Это разбор идеи автора поста. RVX не даёт торгового сигнала.",
    ),
    "uk": NewsCopy(
        "Надішли текст, фото, публічне посилання або пересланий допис. Розбір почнеться автоматично.",
        "Надішли непорожній текст до {limit} символів.",
        "Посилання, відхилені перевіркою безпеки: {count}.",
        "Посилання, які не вдалося прочитати: {count}.",
        "Перевіряю не більше 2 посилань за повідомлення.",
        "Встав текст новини в чат, і я його розберу.",
        "Прочитані джерела",
        "Досягнуто ліміту запитів. Спробуй трохи пізніше.",
        "Черга розбору заповнена. Надішли це повідомлення ще раз трохи пізніше.",
        "Зараз не вдалося розібрати повідомлення. Надішли його ще раз трохи пізніше.",
        "Сервіс розбору тимчасово недоступний. Спробуй надіслати повідомлення трохи пізніше.",
        "Не вдалося прочитати текст чи фото. Надішли текст новини або звичайне фото.",
        "Не всі зображення вдалося врахувати в розборі.",
        ("Що сталося", "Чому це важливо", "Чого поки не знаємо", "Вплив на ринки"),
        ("Криптовалюти", "Фондовий ринок та індекси"),
        {"direct": "прямий", "indirect": "непрямий", "not_established": "зв’язок не встановлено"},
        "Це розбір ідеї автора допису. RVX не дає торгового сигналу.",
    ),
    "en": NewsCopy(
        "Send text, a photo, a public link or a forwarded post. The explanation starts automatically.",
        "Send some text, up to {limit} characters.",
        "Links rejected by safety checks: {count}.",
        "Links that could not be read: {count}.",
        "I check up to 2 links per message.",
        "Paste the article text into the chat and I’ll explain it.",
        "Sources read",
        "The request limit was reached. Try again in a moment.",
        "The explanation queue is full. Send this message again in a moment.",
        "I couldn’t explain that message right now. Send it again in a moment.",
        "The analysis service is temporarily unavailable. Please try again in a moment.",
        "I couldn’t read any text or photo. Send the article text or a regular photo.",
        "Some images couldn’t be included in this explanation.",
        ("What happened", "Why it matters", "What we don’t know yet", "Market impact"),
        ("Crypto", "Stocks and indices"),
        {"direct": "direct", "indirect": "indirect", "not_established": "no link established"},
        "This explains the author’s idea. RVX is not issuing a trading signal.",
    ),
}
