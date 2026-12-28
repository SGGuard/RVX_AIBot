from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from html import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from .handlers import back_row, end_calculator, private_menu_message, render_menu, user_language
from .locales import SECTION_LABELS
from .macro_copy import CALENDAR_COPY
from .market import MarketCoin, MarketSnapshot, leaders


MARKET_PATTERN = r"^(?:menu:market|market:(?:overview|cached_overview|gainers|losers|refresh:(?:overview|gainers|losers)))$"
OVERVIEW = (("bitcoin", "BTC"), ("ethereum", "ETH"), ("solana", "SOL"), ("binancecoin", "BNB"))
ATTRIBUTION = '<a href="https://www.coingecko.com/en/api?utm_source=chatgpt.com">Data provided by CoinGecko</a>'


@dataclass(frozen=True)
class MarketCopy:
    overview: str
    gainers: str
    losers: str
    refresh: str
    price: str
    cap: str
    volume: str
    change: str
    updated: str
    scope: str
    stale: str
    unavailable: str
    empty: str


MARKET_COPY = {
    "ru": MarketCopy(
        "Обзор", "📈 Топ роста 24ч", "📉 Топ падения 24ч", "Обновить",
        "Цена", "Кап.", "Объём 24ч", "За 24ч", "Данные на", "Топ-100 по капитализации",
        "⚠️ Котировки устарели или время обновления неизвестно.", "Рыночные данные пока недоступны.", "Нет активов для этого списка.",
    ),
    "uk": MarketCopy(
        "Огляд", "📈 Топ зростання 24г", "📉 Топ падіння 24г", "Оновити",
        "Ціна", "Кап.", "Обсяг 24г", "За 24г", "Дані на", "Топ-100 за капіталізацією",
        "⚠️ Котирування застаріли або час оновлення невідомий.", "Ринкові дані поки недоступні.", "Немає активів для цього списку.",
    ),
    "en": MarketCopy(
        "Overview", "📈 Top gainers 24h", "📉 Top losers 24h", "Refresh",
        "Price", "Market cap", "24h volume", "24h", "Data as of", "Top 100 by market cap",
        "⚠️ Quotes are stale or missing an update time.", "Market data is currently unavailable.", "No assets match this list.",
    ),
}


def _local_number(value: str, language: str) -> str:
    return value if language == "en" else value.replace(",", " ").replace(".", ",")


def format_usd(value: float | Decimal | None, language: str) -> str:
    if value is None:
        return "—"
    if abs(value) >= 1e15 or 0 < abs(value) < 0.01:
        return "$" + _local_number(f"{value:.4g}", language)
    return "$" + _local_number(f"{value:,.2f}", language)


def format_change(value: float | None, language: str) -> str:
    if value is None:
        return "—"
    if abs(value) >= 100_000 or 0 < abs(value) < 0.01:
        return _local_number(f"{value:+.3g}", language) + "%"
    return _local_number(f"{value:+.2f}", language) + "%"


def format_updated(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M UTC") if value is not None else "—"


def _overview(coins: tuple[MarketCoin, ...], copy: MarketCopy, language: str) -> list[str]:
    by_id = {coin.id: coin for coin in coins}
    rows = []
    for coin_id, symbol in OVERVIEW:
        coin = by_id.get(coin_id)
        if coin is None:
            rows.append(f"<b>{symbol}</b> · —")
            continue
        rows.append(
            f"<b>{symbol}</b> · {copy.price} {format_usd(coin.price, language)} · {copy.change} {format_change(coin.change, language)}\n"
            f"{copy.cap} {format_usd(coin.market_cap, language)} · {copy.volume} {format_usd(coin.volume, language)}\n"
            f"{copy.updated} {format_updated(coin.updated)}"
        )
    return rows


def _render_snapshot(snapshot: MarketSnapshot, screen: str, copy: MarketCopy, language: str) -> list[str]:
    if not snapshot.coins:
        return [copy.unavailable]
    if screen == "overview":
        ids = {coin_id for coin_id, _ in OVERVIEW}
        shown = tuple(coin for coin in snapshot.coins if coin.id in ids)
        warning = [copy.stale] if snapshot.has_stale_quotes(shown) else []
        return warning + _overview(shown, copy, language)
    ranked = leaders(snapshot.coins, rising=screen == "gainers")
    rows = [copy.stale, copy.scope] if snapshot.has_stale_quotes(snapshot.coins) else [copy.scope]
    rows.extend(
        f"{index}. <b>{escape(coin.symbol)}</b> · {format_change(coin.change, language)}\n{copy.updated} {format_updated(coin.updated)}"
        for index, coin in enumerate(ranked, 1)
    )
    if not ranked:
        rows.append(copy.empty)
    return rows


async def market_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE, *, selection: str | None = None, cache_only: bool = False,
) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or not isinstance(query.data, str):
        return

    end_calculator(context)
    language = await user_language(query.from_user, context)
    copy = MARKET_COPY[language]
    action = selection or query.data
    cached_only = action == "market:cached_overview"
    screen = "overview" if cached_only or action == "menu:market" else action.rsplit(":", 1)[-1]
    labels = {"overview": copy.overview, "gainers": copy.gainers, "losers": copy.losers}
    market = context.bot_data.get("market_data")
    if market is None:
        snapshot = MarketSnapshot()
    elif cached_only or cache_only:
        snapshot = market.cached_snapshot()
    else:
        snapshot = await market.snapshot()
    title = f"{SECTION_LABELS[language]['market']} · {labels[screen]}"
    text = "\n\n".join([f"<b>{escape(title)}</b>", *_render_snapshot(snapshot, screen, copy, language), ATTRIBUTION])
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(copy.overview, callback_data="market:overview")],
        [
            InlineKeyboardButton(copy.gainers, callback_data="market:gainers"),
            InlineKeyboardButton(copy.losers, callback_data="market:losers"),
        ],
        [InlineKeyboardButton(f"⭐ {SECTION_LABELS[language]['watchlist']}", callback_data="watch:s:0")],
        [InlineKeyboardButton(f"🔔 {SECTION_LABELS[language]['alerts']}", callback_data="alerts:list")],
        [InlineKeyboardButton(CALENDAR_COPY[language].title, callback_data=f"macro:{screen}:open")],
        [InlineKeyboardButton(copy.refresh, callback_data=f"market:refresh:{screen}"), *back_row(language)],
    ])
    await render_menu(query, message, text, keyboard)
