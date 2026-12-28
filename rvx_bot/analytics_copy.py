from dataclasses import dataclass


@dataclass(frozen=True)
class StatsCopy:
    title: str
    today: str
    seven: str
    thirty: str
    refresh: str
    close: str
    closed: str
    denied: str
    unavailable: str
    started: str
    missing_history: str
    real: str
    tests: str
    active: str
    first: str
    returning: str
    starts: str
    results: str
    sections: str


STATS_COPY = {
    "ru": StatsCopy(
        "Статистика RVX", "Сегодня", "7 дней", "30 дней", "Обновить", "Закрыть", "Статистика закрыта.",
        "Статистика недоступна.", "Не удалось получить статистику. Попробуй позже.", "Начало сбора",
        "Период до начала сбора не учтён.", "Пользователи без владельца и тестовых аккаунтов", "Владелец и тесты",
        "Активные", "Впервые замечены", "Возвращались (замечены до периода)", "Запуски /start",
        "Разборы: успешные {ok}, ошибки {error}, таймауты {timeout}", "Разделы по числу открытий",
    ),
    "uk": StatsCopy(
        "Статистика RVX", "Сьогодні", "7 днів", "30 днів", "Оновити", "Закрити", "Статистику закрито.",
        "Статистика недоступна.", "Не вдалося отримати статистику. Спробуй пізніше.", "Початок збору",
        "Період до початку збору не враховано.", "Користувачі без власника й тестових обліковок", "Власник і тести",
        "Активні", "Вперше помічені", "Повернулися (помічені до періоду)", "Запуски /start",
        "Розбори: успішні {ok}, помилки {error}, тайм-аути {timeout}", "Розділи за кількістю відкриттів",
    ),
    "en": StatsCopy(
        "RVX usage", "Today", "7 days", "30 days", "Refresh", "Close", "Usage report closed.",
        "Usage report unavailable.", "Unable to load the usage report. Try again later.", "Collection started",
        "The period before collection began is excluded.", "Users excluding owner and test accounts", "Owner and tests",
        "Active", "First seen", "Returning (seen before this period)", "/start launches",
        "Analyses: {ok} successful, {error} errors, {timeout} timeouts", "Sections by number of opens",
    ),
}


ANALYTICS_PRIVACY = {
    "ru": "RVX может собирать обезличенные счётчики действий. Содержимое сообщений не попадает в статистику.",
    "uk": "RVX може збирати знеособлені лічильники дій. Вміст повідомлень не потрапляє до статистики.",
    "en": "RVX may count actions using pseudonyms. Message content is excluded from usage statistics.",
}


SECTION_EXTRAS = {
    "ru": {"settings": "Настройки", "guide": "Как пользоваться", "analysis": "Разбор",
           "price_alerts": "Ценовые уведомления", "macro_alerts": "Экономические уведомления",
           "calendar": "Экономический календарь"},
    "uk": {"settings": "Налаштування", "guide": "Як користуватися", "analysis": "Розбір",
           "price_alerts": "Цінові сповіщення", "macro_alerts": "Економічні сповіщення",
           "calendar": "Економічний календар"},
    "en": {"settings": "Settings", "guide": "How to use RVX", "analysis": "Analysis",
           "price_alerts": "Price alerts", "macro_alerts": "Economic alerts", "calendar": "Economic calendar"},
}
