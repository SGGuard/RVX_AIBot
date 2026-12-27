from dataclasses import dataclass
from decimal import Decimal
from html import escape

from .alert_store import PriceAlert
from .calculator import format_value
from .market import MarketCoin
from .market_handlers import ATTRIBUTION, format_updated, format_usd


@dataclass(frozen=True)
class AlertCopy:
    set_alert: str
    choose: str
    up: str
    down: str
    threshold: str
    confirm: str
    empty: str
    guide: str
    notice: str
    unavailable: str
    met: str
    created: str
    duplicate: str
    limit: str
    remove: str
    triggered: str
    actual: str
    as_of: str


ALERT_COPY = {
    "ru": AlertCopy(
        "Установить уведомление", "Выбери условие",
        "Цена достигнет или превысит", "Цена достигнет или опустится ниже",
        "Порог в USD", "Подтвердить", "Активных уведомлений пока нет.",
        "Уведомление можно настроить в карточке монеты из списка наблюдения.",
        "Проверяем примерно раз в 10 минут. Доставка может задержаться.",
        "Нет свежей котировки. Попробуй позже.", "Условие уже выполнено по свежей котировке.",
        "Уведомление установлено.", "Такое уведомление уже есть.", "Лимит: 10 активных уведомлений.",
        "Удалить уведомление", "Ценовое уведомление", "Цена", "Котировка на",
    ),
    "uk": AlertCopy(
        "Установити сповіщення", "Вибери умову",
        "Ціна досягне або перевищить", "Ціна досягне або опуститься нижче",
        "Поріг у USD", "Підтвердити", "Активних сповіщень поки немає.",
        "Сповіщення можна налаштувати в картці монети зі списку спостереження.",
        "Перевіряємо приблизно раз на 10 хвилин. Доставка може затриматися.",
        "Немає свіжого котирування. Спробуй пізніше.", "Умову вже виконано за свіжим котируванням.",
        "Сповіщення встановлено.", "Таке сповіщення вже є.", "Ліміт: 10 активних сповіщень.",
        "Видалити сповіщення", "Цінове сповіщення", "Ціна", "Котирування на",
    ),
    "en": AlertCopy(
        "Set alert", "Choose a condition", "Price reaches or rises above", "Price reaches or falls below",
        "Threshold in USD", "Confirm", "No active alerts yet.",
        "Set an alert from a coin card in your watchlist.",
        "Prices are checked about every 10 minutes. Delivery can be delayed.",
        "No fresh quote is available. Try again later.", "The condition is already met by the latest quote.",
        "Alert created.", "This alert already exists.", "Limit: 10 active alerts.",
        "Delete alert", "Price alert", "Price", "Quote time",
    ),
}


def comparator(direction: str) -> str:
    return "≥" if direction == "up" else "≤"


def alert_notification(language: str, alert: PriceAlert, coin: MarketCoin) -> str:
    copy = ALERT_COPY[language]
    price = format_usd(coin.price, language)
    if coin.price is not None and Decimal("0.000000000001") <= coin.price < 10**15:
        price = "$" + format_value(coin.price, language)
    return "\n".join([
        f"<b>🔔 {copy.triggered} · {escape(coin.symbol)} ({escape(coin.id[:40])})</b>",
        f"{copy.threshold}: {comparator(alert.direction)} ${format_value(alert.threshold, language)}",
        f"{copy.actual}: {price}",
        f"{copy.as_of}: {format_updated(coin.updated)}",
        ATTRIBUTION,
    ])
