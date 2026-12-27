from dataclasses import dataclass


@dataclass(frozen=True)
class PortfolioCopy:
    add: str
    edit: str
    delete: str
    confirm_delete: str
    confirm_question: str
    save: str
    empty: str
    no_catalog: str
    quantity: str
    buy_price: str
    current_price: str
    invested: str
    value: str
    pnl: str
    fees: str
    unavailable: str
    incomplete: str
    subtotal: str
    stale: str
    saved: str
    deleted: str
    duplicate: str
    limit: str
    missing: str


PORTFOLIO_COPY = {
    "ru": PortfolioCopy(
        "Добавить", "Редактировать", "Удалить", "Подтвердить удаление", "Удалить эту позицию?", "Сохранить",
        "В портфеле пока нет позиций.", "Нет списка топ-100. Открой «Рынок», чтобы загрузить котировки.",
        "Количество монет", "Средняя цена покупки, USD", "Текущая цена",
        "Вложено", "Стоимость", "Нереализованный PnL", "Расчёт по введённой цене покупки, без автоматического учёта комиссий.",
        "Котировка недоступна.", "⚠️ Итог неполный: нет котировок для {missing} из {total} позиций.",
        "По позициям с котировками", "⚠️ Есть устаревшие котировки или котировки без времени.",
        "Позиция сохранена.", "Позиция удалена.", "Такая монета уже есть в портфеле.",
        "Достигнут лимит позиций.", "Позиция больше не существует.",
    ),
    "uk": PortfolioCopy(
        "Додати", "Редагувати", "Видалити", "Підтвердити видалення", "Видалити цю позицію?", "Зберегти",
        "У портфелі поки немає позицій.", "Немає списку топ-100. Відкрий «Ринок», щоб завантажити котирування.",
        "Кількість монет", "Середня ціна купівлі, USD", "Поточна ціна",
        "Вкладено", "Вартість", "Нереалізований PnL", "Розрахунок за введеною ціною купівлі, без автоматичного обліку комісій.",
        "Котирування недоступне.", "⚠️ Підсумок неповний: немає котирувань для {missing} із {total} позицій.",
        "За позиціями з котируваннями", "⚠️ Є застарілі котирування або котирування без часу.",
        "Позицію збережено.", "Позицію видалено.", "Ця монета вже є в портфелі.",
        "Досягнуто ліміту позицій.", "Цієї позиції більше немає.",
    ),
    "en": PortfolioCopy(
        "Add", "Edit", "Delete", "Confirm deletion", "Delete this position?", "Save",
        "Your portfolio is empty.", "The top 100 is unavailable. Open Market to load quotes.",
        "Coin quantity", "Average purchase price, USD", "Current price",
        "Invested", "Value", "Unrealized PnL", "Based on your purchase price, with no automatic fee adjustment.",
        "Quote unavailable.", "⚠️ Incomplete total: {missing} of {total} positions have no quote.",
        "Positions with quotes", "⚠️ Some quotes are stale or lack a timestamp.",
        "Position saved.", "Position deleted.", "This coin is already in your portfolio.",
        "Position limit reached.", "This position no longer exists.",
    ),
}
