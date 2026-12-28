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
            "📰 Отправь новость, пересланный пост, фото или публичную ссылку. "
            "Можно задать вопрос о финансах. Не все ссылки доступны для чтения. Максимум две ссылки на сообщение.\n"
            "🔖 Закладки — сохрани разбор, чтобы вернуться к нему.\n"
            "📚 В разделе «Уроки» есть Словарь. 🎯 Задания помогут проверить себя.\n"
            "👤 Профиль — смотри прогресс и число закладок.\n"
            "🧮 Калькулятор — изменение цены, спотовый PnL и средняя цена.\n"
            "📚 Ресурсы — открой проверенные сайты для справки и обучения.\n"
            "📊 Крипторынок — смотри котировки и лидеров за 24 часа. Сохраняй монеты в списке наблюдения "
            "и задавай порог для ценового уведомления. Цены обновляются с задержкой. Бот проверяет пороги примерно раз в 10 минут, уведомления могут прийти позже.\n\n"
            "💼 Портфель — учитывай свои позиции, вложения и PnL.\n"
            "📓 Дневник сделок — записывай закрытые спотовые сделки.\n\n"
            "📈 Фондовый рынок — отчётность SEC, без текущих цен акций.\n\n"
            "Пример: «Инфляция в США замедлилась» может изменить ожидания по ставке."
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
            "📰 Надішли новину, пересланий допис, фото чи публічне посилання. "
            "Можна запитати про фінанси. Не всі посилання доступні для читання. Максимум два посилання на повідомлення.\n"
            "🔖 Закладки — збережи розбір, щоб повернутися до нього.\n"
            "📚 У розділі «Уроки» є Словник. 🎯 Завдання допоможуть перевірити себе.\n"
            "👤 Профіль — переглядай прогрес і кількість закладок.\n"
            "🧮 Калькулятор — зміна ціни, спотовий PnL і середня ціна.\n"
            "📚 Ресурси — відкрий перевірені сайти для довідки й навчання.\n"
            "📊 Крипторинок — переглядай котирування й лідерів за 24 години. Додавай монети до списку спостереження "
            "та задавай поріг для цінового сповіщення. Ціни оновлюються із затримкою. Бот перевіряє пороги приблизно раз на 10 хвилин, сповіщення можуть надійти пізніше.\n\n"
            "💼 Портфель — обліковуй свої позиції, вкладення та PnL.\n"
            "📓 Щоденник угод — записуй закриті спотові угоди.\n\n"
            "📈 Фондовий ринок — звітність SEC, без поточних цін акцій.\n\n"
            "Приклад: «Інфляція сповільнилася» може змінити очікування щодо ставки."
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
            "📰 Send news, a forwarded post, a photo, or a public link for a breakdown and possible market impact. "
            "You can also ask a finance question. Some links can’t be read. Send up to two links per message.\n"
            "🔖 Bookmarks — save a breakdown to revisit it.\n"
            "📚 Find the Glossary in Lessons. 🎯 Try Exercises to test yourself.\n"
            "👤 Profile — see your progress and bookmark count.\n"
            "🧮 Calculator — work out price changes, spot trade results, or average purchase prices.\n"
            "📚 Resources — open reference and learning sites.\n"
            "📊 Crypto market — see quotes and 24-hour movers. Save coins to your watchlist and set a threshold for a price alert. "
            "Quotes may lag. The bot checks thresholds about every 10 minutes, and alerts may arrive later.\n\n"
            "💼 Portfolio — track your positions, cost, and PnL.\n"
            "📓 Trade journal — record closed spot trades.\n\n"
            "📈 Stock market — SEC filings, without live share prices.\n\n"
            "Example: “U.S. inflation slows.” That could shift rate expectations and indirectly affect markets."
        ),
        roadmap_intro="These features are planned and aren’t available yet.",
        roadmap_groups=("Learning", "Tools", "Your account"),
    ),
}


ROADMAP_GROUPS = (
    ("courses",),
    ("airdrops", "activities"),
    ("stats", "leaderboard", "history"),
)
ROADMAP_SECTIONS = frozenset(section for group in ROADMAP_GROUPS for section in group)

SECTION_LABELS = {
    "ru": {
        "lessons": "Уроки", "glossary": "Словарь", "courses": "Курсы",
        "profile": "Профиль", "quests": "Задания",
        "stats": "Статистика", "leaderboard": "Рейтинг",
        "market": "Крипторынок", "stocks": "Фондовый рынок", "portfolio": "Портфель", "journal": "Дневник сделок", "alerts": "Уведомления", "watchlist": "Список наблюдения", "resources": "Ресурсы", "bookmarks": "Закладки",
        "calculator": "Калькулятор", "airdrops": "Аирдропы",
        "activities": "Активности", "history": "История",
    },
    "uk": {
        "lessons": "Уроки", "glossary": "Словник", "courses": "Курси",
        "profile": "Профіль", "quests": "Завдання",
        "stats": "Статистика", "leaderboard": "Рейтинг",
        "market": "Крипторинок", "stocks": "Фондовий ринок", "portfolio": "Портфель", "journal": "Щоденник угод", "alerts": "Сповіщення", "watchlist": "Список спостереження", "resources": "Ресурси", "bookmarks": "Закладки",
        "calculator": "Калькулятор", "airdrops": "Аірдропи",
        "activities": "Активності", "history": "Історія",
    },
    "en": {
        "lessons": "Lessons", "glossary": "Glossary", "courses": "Courses",
        "profile": "Profile", "quests": "Exercises",
        "stats": "Stats", "leaderboard": "Leaderboard",
        "market": "Crypto market", "stocks": "Stock market", "portfolio": "Portfolio", "journal": "Trade journal", "alerts": "Alerts", "watchlist": "Watchlist", "resources": "Resources", "bookmarks": "Bookmarks",
        "calculator": "Calculator", "airdrops": "Airdrops",
        "activities": "Activities", "history": "History",
    },
}


@dataclass(frozen=True)
class CalculatorCopy:
    choose: str
    operations: dict[str, str]
    fields: dict[str, str]
    invalid: str
    value: str
    next_button: str
    review: str
    add: str
    calculate: str
    cancel: str
    cancelled: str
    again: str
    results: dict[str, str]


CALCULATOR_COPY = {
    "ru": CalculatorCopy(
        choose="Выбери, что посчитать. Цены указывай в одной валюте, без её символа.",
        operations={
            "change": "Изменение цены в процентах",
            "spot": "Прибыль/убыток по спотовой сделке",
            "average": "Средняя цена покупки",
        },
        fields={
            "initial": "Введи начальную цену больше нуля. Например, 0,80.",
            "final": "Введи конечную цену. Ноль допустим.",
            "buy": "Введи цену покупки одной монеты, больше нуля.",
            "sell": "Введи цену продажи одной монеты. Ноль допустим.",
            "quantity": "Введи количество монет, больше нуля.",
            "buy_fee": "Введи комиссию покупки в процентах, от 0 до 100. Например, 0,1 для 0,1%.",
            "sell_fee": "Введи комиссию продажи в процентах, от 0 до 100. Например, 0,1 для 0,1%.",
        },
        invalid="Проверь значение: не больше 12 цифр до запятой и 12 после неё.",
        value="Текущее значение", next_button="Далее",
        review="Добавлено покупок: {count} из {limit}. Можно рассчитать среднюю цену.",
        add="Добавить покупку", calculate="Рассчитать", cancel="Отмена",
        cancelled="Расчёт отменён.", again="Рассчитать ещё",
        results={
            "change": "Абсолютное изменение: {amount}\nИзменение в процентах: {percent}%",
            "spot": (
                "Затраты на покупку с комиссией: {cost}\nСумма продажи после комиссии: {proceeds}\n"
                "Всего комиссий: {fees}\nЧистая прибыль/убыток: {pnl}\n"
                "Доходность от полных затрат: {roi}%\n\nКомиссии считаются в той же валюте, что и цены."
            ),
            "average": (
                "Сумма покупок: {total}\nВсего монет: {quantity}\n"
                "Средневзвешенная цена: {price}\n\nКомиссии не учтены."
            ),
        },
    ),
    "uk": CalculatorCopy(
        choose="Вибери, що порахувати. Вказуй ціни в одній валюті, без її символу.",
        operations={
            "change": "Зміна ціни у відсотках",
            "spot": "Прибуток/збиток спотової угоди",
            "average": "Середня ціна купівлі",
        },
        fields={
            "initial": "Введи початкову ціну, більшу за нуль. Наприклад, 0,80.",
            "final": "Введи кінцеву ціну. Нуль дозволено.",
            "buy": "Введи ціну купівлі однієї монети, більшу за нуль.",
            "sell": "Введи ціну продажу однієї монети. Нуль дозволено.",
            "quantity": "Введи кількість монет, більшу за нуль.",
            "buy_fee": "Введи комісію купівлі у відсотках, від 0 до 100. Наприклад, 0,1 для 0,1%.",
            "sell_fee": "Введи комісію продажу у відсотках, від 0 до 100. Наприклад, 0,1 для 0,1%.",
        },
        invalid="Перевір значення: не більше 12 цифр до коми та 12 після неї.",
        value="Поточне значення", next_button="Далі",
        review="Додано покупок: {count} із {limit}. Можна розрахувати середню ціну.",
        add="Додати купівлю", calculate="Розрахувати", cancel="Скасувати",
        cancelled="Розрахунок скасовано.", again="Розрахувати ще",
        results={
            "change": "Абсолютна зміна: {amount}\nЗміна у відсотках: {percent}%",
            "spot": (
                "Витрати на купівлю з комісією: {cost}\nСума продажу після комісії: {proceeds}\n"
                "Разом комісій: {fees}\nЧистий прибуток/збиток: {pnl}\n"
                "Дохідність від повних витрат: {roi}%\n\nКомісії розраховано в тій самій валюті, що й ціни."
            ),
            "average": (
                "Сума покупок: {total}\nУсього монет: {quantity}\n"
                "Середньозважена ціна: {price}\n\nКомісії не враховано."
            ),
        },
    ),
    "en": CalculatorCopy(
        choose="Choose a calculation. Enter all prices in the same currency, without its symbol.",
        operations={
            "change": "Percentage price change",
            "spot": "Spot trade profit or loss",
            "average": "Average purchase price",
        },
        fields={
            "initial": "Enter an initial price greater than zero. For example, 0.80.",
            "final": "Enter the final price. Zero is allowed.",
            "buy": "Enter the purchase price per coin, greater than zero.",
            "sell": "Enter the sale price per coin. Zero is allowed.",
            "quantity": "Enter the number of coins, greater than zero.",
            "buy_fee": "Enter the purchase fee as a percent from 0 to 100. For example, 0.1 for 0.1%.",
            "sell_fee": "Enter the sale fee as a percent from 0 to 100. For example, 0.1 for 0.1%.",
        },
        invalid="Check the value: use at most 12 digits before the decimal point and 12 after it.",
        value="Current value", next_button="Next",
        review="Purchases added: {count} of {limit}. You can calculate the average price now.",
        add="Add purchase", calculate="Calculate", cancel="Cancel",
        cancelled="Calculation cancelled.", again="Calculate again",
        results={
            "change": "Absolute change: {amount}\nPercentage change: {percent}%",
            "spot": (
                "Purchase cost including fee: {cost}\nSale proceeds after fee: {proceeds}\n"
                "Total fees: {fees}\nNet profit or loss: {pnl}\n"
                "Return on total purchase cost: {roi}%\n\nFees are calculated in the same currency as the prices."
            ),
            "average": (
                "Total purchase cost: {total}\nTotal coins: {quantity}\n"
                "Weighted average price: {price}\n\nFees are excluded."
            ),
        },
    ),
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
    language_unavailable: str
    no_readable_source: str
    image_skipped: str
    headings: tuple[str, str, str, str]
    market_labels: tuple[str, str]
    asset_label: str
    material_headings: dict[str, str]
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
        "Не удалось подготовить ответ целиком на русском. Попробуй отправить сообщение ещё раз.",
        "Не удалось прочитать текст или фото. Пришли текст новости или обычное фото.",
        "Не все изображения удалось учесть в разборе.",
        ("Что произошло", "Почему это важно", "Чего пока не знаем", "Влияние на рынки"),
        ("Криптовалюты", "Фондовый рынок и индексы"),
        "Отдельный актив или компания",
        {
            "analysis": "Что показывает обзор",
            "announcement": "Что объявили",
            "vacancy": "Что предлагают в вакансии",
            "educational_material": "О чём материал",
        },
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
        "Не вдалося підготувати відповідь повністю українською. Спробуй надіслати повідомлення ще раз.",
        "Не вдалося прочитати текст чи фото. Надішли текст новини або звичайне фото.",
        "Не всі зображення вдалося врахувати в розборі.",
        ("Що сталося", "Чому це важливо", "Чого поки не знаємо", "Вплив на ринки"),
        ("Криптовалюти", "Фондовий ринок та індекси"),
        "Окремий актив або компанія",
        {
            "analysis": "Що показує огляд",
            "announcement": "Що оголосили",
            "vacancy": "Що пропонують у вакансії",
            "educational_material": "Про що матеріал",
        },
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
        "I couldn’t prepare the entire reply in English. Please try sending the message again.",
        "I couldn’t read any text or photo. Send the article text or a regular photo.",
        "Some images couldn’t be included in this explanation.",
        ("What happened", "Why it matters", "What we don’t know yet", "Market impact"),
        ("Crypto", "Stocks and indices"),
        "Individual asset or company",
        {
            "analysis": "What the analysis shows",
            "announcement": "What was announced",
            "vacancy": "What the job offers",
            "educational_material": "What the material teaches",
        },
        {"direct": "direct", "indirect": "indirect", "not_established": "no link established"},
        "This explains the author’s idea. RVX is not issuing a trading signal.",
    ),
}
