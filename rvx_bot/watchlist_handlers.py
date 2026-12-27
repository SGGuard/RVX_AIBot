import asyncio
from dataclasses import dataclass
from hashlib import sha256
from html import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from .alert_text import ALERT_COPY
from .handlers import ALERT_DRAFT, end_calculator, private_menu_message, render_menu, user_language
from .locales import COPY, SECTION_LABELS
from .market import MarketCoin, MarketSnapshot
from .market_handlers import ATTRIBUTION, MARKET_COPY, format_change, format_updated, format_usd
from .watchlist_store import WATCHLIST_LIMIT


WATCHLIST_PATTERN = r"^watch:(?:[sc]:[0-9]|(?:open|add|remove):[sc]:[0-9]:[0-9a-f]{32})$"
PAGE_SIZE = 10


@dataclass(frozen=True)
class WatchlistCopy:
    catalog: str
    add: str
    remove: str
    empty: str
    unavailable: str
    cache_empty: str
    limit: str


WATCHLIST_COPY = {
    "ru": WatchlistCopy(
        "Выбрать из топ-100", "Добавить в список", "Удалить из списка", "Список пока пуст.",
        "Данные временно недоступны.", "Чтобы загрузить котировки, вернись в обзор рынка и нажми «Обновить».",
        "В списке уже 20 монет. Удали одну, чтобы добавить новую.",
    ),
    "uk": WatchlistCopy(
        "Вибрати з топ-100", "Додати до списку", "Видалити зі списку", "Список поки порожній.",
        "Дані тимчасово недоступні.", "Щоб завантажити котирування, повернися до огляду ринку й натисни «Оновити».",
        "У списку вже 20 монет. Видали одну, щоб додати нову.",
    ),
    "en": WatchlistCopy(
        "Choose from top 100", "Add to watchlist", "Remove from watchlist", "Your watchlist is empty.",
        "Data temporarily unavailable.", "Return to the market overview and select Refresh to load quotes.",
        "Your watchlist already has 20 coins. Remove one to add another.",
    ),
}


def _coin_token(coin_id: str) -> str:
    # Use a stable short token so long CoinGecko identifiers fit Telegram's 64-byte callbacks.
    return sha256(coin_id.encode()).hexdigest()[:32]


def _label(coin_id: str, coin: MarketCoin | None) -> str:
    if coin is None:
        return coin_id[:36]
    return f"{coin.symbol[:16]} · {coin_id[:32]}"


def _button(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text, callback_data=f"watch:{data}")


def _list_view(
    snapshot: MarketSnapshot, known: dict[str, MarketCoin], saved: list[str], source: str, page: int, language: str,
) -> tuple[list[str], list[list[InlineKeyboardButton]]]:
    copy = WATCHLIST_COPY[language]
    market_copy = MARKET_COPY[language]
    catalog = source == "c"
    ids = list(known) if catalog else saved
    last_page = max(0, (len(ids) - 1) // PAGE_SIZE)
    page = min(page, last_page)
    page_ids = ids[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    title = market_copy.scope if catalog else f"⭐ {SECTION_LABELS[language]['watchlist']} · {len(saved)}/{WATCHLIST_LIMIT}"
    lines = [f"<b>{escape(title)}</b>"]
    if not page_ids:
        lines.append(copy.cache_empty if catalog else copy.empty)
    elif not catalog:
        for coin_id in page_ids:
            coin = known.get(coin_id)
            name = escape(coin.symbol[:16] if coin else coin_id[:24])
            if coin is None or (coin.price is None and coin.change is None):
                lines.append(f"<b>{name}</b> · {copy.unavailable}")
            else:
                lines.append(f"<b>{name}</b> · {format_usd(coin.price, language)} · {format_change(coin.change, language)}")
    shown = [known[coin_id] for coin_id in page_ids if coin_id in known]
    if snapshot.has_stale_quotes(shown):
        lines.insert(1, market_copy.stale)
    timestamps = [coin.updated for coin in shown if coin.updated is not None]
    if timestamps:
        first, last = min(timestamps), max(timestamps)
        interval = format_updated(first) if first == last else f"{format_updated(first)} → {format_updated(last)}"
        lines.append(f"{market_copy.updated} {interval}")
    if last_page:
        lines.append(f"{page + 1}/{last_page + 1}")

    rows = [
        [_button(
            f"{'⭐ ' if catalog and coin_id in saved else ''}{_label(coin_id, known.get(coin_id))}",
            f"open:{source}:{page}:{_coin_token(coin_id)}",
        )]
        for coin_id in page_ids
    ]
    pages = []
    if page:
        pages.append(_button("‹", f"{source}:{page - 1}"))
    if page < last_page:
        pages.append(_button("›", f"{source}:{page + 1}"))
    if pages:
        rows.append(pages)
    if not catalog:
        rows.append([_button(copy.catalog, "c:0")])
    back = COPY[language].back_button
    rows.append([_button(back, "s:0") if catalog else InlineKeyboardButton(back, callback_data="market:cached_overview")])
    return lines, rows


def _coin_view(
    snapshot: MarketSnapshot, coin_id: str, coin: MarketCoin | None, saved: list[str],
    source: str, page: int, language: str, limit_reached: bool,
) -> tuple[list[str], list[list[InlineKeyboardButton]]]:
    copy = WATCHLIST_COPY[language]
    market = MARKET_COPY[language]
    lines = [f"<b>{escape(_label(coin_id, coin))}</b>"]
    if limit_reached:
        lines.append(copy.limit)
    if coin is None or all(value is None for value in (coin.price, coin.change, coin.market_cap, coin.volume)):
        lines.append(copy.unavailable)
    if coin is not None:
        if snapshot.has_stale_quotes((coin,)):
            lines.append(market.stale)
        lines.extend([
            f"{market.price} {format_usd(coin.price, language)} · {market.change} {format_change(coin.change, language)}",
            f"{market.cap} {format_usd(coin.market_cap, language)} · {market.volume} {format_usd(coin.volume, language)}",
            f"{market.updated} {format_updated(coin.updated)}",
        ])
    rows = []
    if coin_id in saved:
        token = _coin_token(coin_id)
        rows.append([_button(copy.remove, f"remove:{source}:{page}:{token}")])
        rows.append([InlineKeyboardButton(ALERT_COPY[language].set_alert, callback_data=f"alerts:new:{token}")])
    elif coin is not None:
        rows.append([_button(copy.add, f"add:{source}:{page}:{_coin_token(coin_id)}")])
    rows.append([_button(COPY[language].back_button, f"{source}:{page}")])
    return lines, rows


async def watchlist_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or not isinstance(query.data, str):
        return

    end_calculator(context)
    if context.user_data is not None:
        context.user_data.pop(ALERT_DRAFT, None)
    language = await user_language(query.from_user, context)
    user_id = query.from_user.id
    market = context.bot_data.get("market_data")
    snapshot = market.cached_snapshot() if market is not None else MarketSnapshot()
    known = {coin.id: coin for coin in snapshot.coins}
    store = context.bot_data["watchlist_store"]
    saved = await asyncio.to_thread(store.list_ids, user_id)
    parts = query.data.split(":")
    if len(parts) == 3:
        _, source, page_text = parts
        lines, rows = _list_view(snapshot, known, saved, source, int(page_text), language)
    else:
        _, action, source, page_text, token = parts
        page = int(page_text)
        candidates = saved if source == "s" else dict.fromkeys([*known, *saved])
        coin_id = next((key for key in candidates if _coin_token(key) == token), None)
        if coin_id is None:
            lines, rows = _list_view(snapshot, known, saved, source, page, language)
        else:
            coin = known.get(coin_id)
            limit_reached = False
            if action == "add" and coin is not None:
                limit_reached = not await asyncio.to_thread(store.add, user_id, coin_id)
                saved = await asyncio.to_thread(store.list_ids, user_id)
            elif action == "remove":
                await asyncio.to_thread(store.remove, user_id, coin_id)
                saved = await asyncio.to_thread(store.list_ids, user_id)
            if action == "remove" and (source == "s" or coin is None):
                lines, rows = _list_view(snapshot, known, saved, source, page, language)
            else:
                lines, rows = _coin_view(snapshot, coin_id, coin, saved, source, page, language, limit_reached)
    text = "\n".join([*lines, "", ATTRIBUTION])
    await render_menu(query, message, text, InlineKeyboardMarkup(rows))
