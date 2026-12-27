from dataclasses import dataclass


@dataclass(frozen=True)
class JournalCopy:
    add: str
    history: str
    stats: str
    intro: str
    empty: str
    choose: str
    no_coins: str
    change_coin: str
    date: str
    enter_date: str
    invalid_date: str
    today: str
    save: str
    edit: str
    clear: str
    delete: str
    confirm_delete: str
    removed: str
    missing: str
    saved: str
    columns: tuple[str, str, str, str, str]
    stat_labels: tuple[str, str, str, str, str, str, str]
    cost: str
    proceeds: str
    roi: str


JOURNAL_COPY = {
    "ru": JournalCopy(
        "Добавить сделку", "История", "Статистика", "Записывай закрытые спотовые сделки.",
        "В дневнике пока нет сделок.", "Выбери монету из топ-100.",
        "Список монет пока недоступен. Открой «Рынок», чтобы загрузить его.",
        "Сменить монету", "Дата сделки", "Укажи дату закрытия: ГГГГ-ММ-ДД.",
        "Проверь дату: она должна существовать и не быть в будущем.", "Сегодня (UTC)",
        "Сохранить", "Редактировать", "Очистить", "Удалить", "Подтвердить удаление",
        "Сделка удалена.", "Сделка не найдена.", "Сделка сохранена.",
        ("Количество", "Цена покупки, USD", "Цена продажи, USD", "Комиссия покупки, %", "Комиссия продажи, %"),
        ("Сделок", "Прибыльных", "Убыточных", "Безубыточных", "Чистый PnL", "Суммарные комиссии", "Винрейт"),
        "Себестоимость", "Выручка", "ROI",
    ),
    "uk": JournalCopy(
        "Додати угоду", "Історія", "Статистика", "Записуй закриті спотові угоди.",
        "У щоденнику поки немає угод.", "Вибери монету з топ-100.",
        "Список монет поки недоступний. Відкрий «Ринок», щоб завантажити його.",
        "Змінити монету", "Дата угоди", "Укажи дату закриття: РРРР-ММ-ДД.",
        "Перевір дату: вона має існувати й не бути в майбутньому.", "Сьогодні (UTC)",
        "Зберегти", "Редагувати", "Очистити", "Видалити", "Підтвердити видалення",
        "Угоду видалено.", "Угоду не знайдено.", "Угоду збережено.",
        ("Кількість", "Ціна купівлі, USD", "Ціна продажу, USD", "Комісія купівлі, %", "Комісія продажу, %"),
        ("Угод", "Прибуткових", "Збиткових", "Беззбиткових", "Чистий PnL", "Сумарні комісії", "Вінрейт"),
        "Собівартість", "Виручка", "ROI",
    ),
    "en": JournalCopy(
        "Add trade", "History", "Statistics", "Record closed spot trades.",
        "Your journal is empty.", "Choose a coin from the top 100.",
        "The coin list is unavailable. Open Market to load it.",
        "Change coin", "Trade date", "Enter the closing date: YYYY-MM-DD.",
        "Enter a valid date that is today or earlier.", "Today (UTC)",
        "Save", "Edit", "Clear", "Delete", "Confirm deletion",
        "Trade deleted.", "Trade not found.", "Trade saved.",
        ("Quantity", "Buy price, USD", "Sell price, USD", "Buy fee, %", "Sell fee, %"),
        ("Trades", "Profitable", "Unprofitable", "Break-even", "Net PnL", "Total fees", "Win rate"),
        "Cost basis", "Net proceeds", "ROI",
    ),
}
