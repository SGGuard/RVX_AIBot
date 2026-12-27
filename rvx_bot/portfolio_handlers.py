import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from html import escape
from secrets import token_hex

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from .calculator import format_value, parse_value
from .handlers import (
    ALERT_DRAFT, PORTFOLIO_DRAFT, back_row, end_calculator, private_menu_message, render_menu, user_language,
)
from .locales import CALCULATOR_COPY, COPY, SECTION_LABELS
from .market import CACHE_SECONDS, MarketCoin, MarketSnapshot
from .market_handlers import ATTRIBUTION, MARKET_COPY, format_updated
from .numeric_keypad import edit_number_buffer, keypad_rows, keypad_value
from .portfolio import Holding, Valuation, portfolio_totals, position_value
from .portfolio_copy import PORTFOLIO_COPY
from .portfolio_store import PORTFOLIO_LIMIT, PortfolioStore
from .watchlist_handlers import _coin_token


PORTFOLIO_PATTERN = (
    r"^(?:menu:portfolio|portfolio:(?:refresh|(?:page|catalog):[0-9]|(?:pick|view|edit|delete):[0-9a-f]{32}|"
    r"step:[0-9a-f]{12}:(?:[0-9]|decimal|delete|next|back|save)))$"
)
PAGE_SIZE = 10


def _button(label: str, action: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(label, callback_data=f"portfolio:{action}")


def _label(coin_id: str, coin: MarketCoin | None) -> str:
    return f"{coin.symbol[:16]} · {coin_id[:24]}" if coin is not None else coin_id[:32]


def _decimal(value: Decimal, language: str, places: int) -> str:
    if value.adjusted() >= 50 or (value and value.adjusted() < -places):
        digits = f"{value:.6g}"
        return digits if language == "en" else digits.replace(".", ",")
    return format_value(value, language, places=places)


def _amount(value: Decimal, language: str, *, places: int = 2, signed: bool = False, unit: str = "$") -> str:
    sign = "−" if value < 0 else "+" if signed and value > 0 else ""
    digits = _decimal(value.copy_abs(), language, places)
    lead = "≈" if digits.startswith("≈") else ""
    digits = digits.removeprefix("≈")
    return f"{lead}{sign}{unit}{digits}" if unit == "$" else f"{lead}{sign}{digits}{unit}"


def _pnl(valuation: Valuation, language: str) -> str:
    return f"{_amount(valuation.pnl, language, signed=True)} ({_amount(valuation.roi, language, signed=True, unit='%')})"


def _quote_times(coins: list[MarketCoin], snapshot: MarketSnapshot, language: str) -> list[str]:
    if not coins:
        return []
    now = datetime.now(timezone.utc)
    timestamps = [coin.updated for coin in coins if coin.updated is not None]
    stale = snapshot.stale or len(timestamps) != len(coins) or any(
        not 0 <= (now - stamp).total_seconds() <= CACHE_SECONDS for stamp in timestamps
    )
    if not timestamps:
        interval = "—"
    else:
        first, last = min(timestamps), max(timestamps)
        interval = format_updated(first) if first == last else f"{format_updated(first)} → {format_updated(last)}"
    lines = [f"{MARKET_COPY[language].updated} {interval}"]
    if stale:
        lines.append(PORTFOLIO_COPY[language].stale)
    return lines


def _summary(
    holdings: list[Holding], known: dict[str, MarketCoin], snapshot: MarketSnapshot,
    language: str, page: int = 0, notice: str = "",
) -> tuple[list[str], list[list[InlineKeyboardButton]]]:
    copy = PORTFOLIO_COPY[language]
    lines = [f"<b>💼 {SECTION_LABELS[language]['portfolio']} · {len(holdings)}/{PORTFOLIO_LIMIT}</b>"]
    if notice:
        lines.append(notice)
    if not holdings:
        lines.append(copy.empty)
    else:
        positions = [(known.get(holding.coin_id), holding) for holding in holdings]
        valued = [(coin, position_value(holding, coin.price if coin is not None else None)) for coin, holding in positions]
        totals = portfolio_totals(value for _, value in valued)
        lines.append(f"{copy.invested}: {_amount(totals.invested, language)}")
        if totals.missing:
            lines.append(copy.incomplete.format(missing=totals.missing, total=len(holdings)))
        if totals.priced is not None:
            if totals.missing:
                lines.append(f"<b>{copy.subtotal}</b>")
            lines.extend([
                f"{copy.value}: {_amount(totals.priced.value, language)}",
                f"{copy.pnl}: {_pnl(totals.priced, language)}",
            ])
        lines.extend(_quote_times(
            [coin for coin, valuation in valued if coin is not None and valuation.value is not None], snapshot, language,
        ))
        lines.append(copy.fees)
    entries = [
        _button(_label(holding.coin_id, known.get(holding.coin_id)), f"view:{_coin_token(holding.coin_id)}")
        for holding in holdings
    ]
    rows = _page_rows(entries, "page", page, lines)
    rows.append([_button(copy.add, "catalog:0"), _button(MARKET_COPY[language].refresh, "refresh")])
    rows.append(back_row(language))
    return lines, rows


def _page_rows(
    entries: list[InlineKeyboardButton], action: str, page: int, lines: list[str],
) -> list[list[InlineKeyboardButton]]:
    last = max(0, (len(entries) - 1) // PAGE_SIZE)
    page = min(page, last)
    rows = [[button] for button in entries[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]]
    if last:
        lines.append(f"{page + 1}/{last + 1}")
        controls = []
        if page:
            controls.append(_button("‹", f"{action}:{page - 1}"))
        if page < last:
            controls.append(_button("›", f"{action}:{page + 1}"))
        rows.append(controls)
    return rows


def _catalog(
    known: dict[str, MarketCoin], holdings: list[Holding], language: str, page: int,
) -> tuple[list[str], list[list[InlineKeyboardButton]]]:
    lines = [f"<b>{MARKET_COPY[language].scope}</b>"]
    saved = {holding.coin_id for holding in holdings}
    entries = [
        _button(f"{'✓ ' if coin.id in saved else ''}{_label(coin.id, coin)}", f"pick:{_coin_token(coin.id)}")
        for coin in known.values()
    ]
    rows = _page_rows(entries, "catalog", page, lines)
    if not entries:
        lines.append(PORTFOLIO_COPY[language].no_catalog)
        rows.append([InlineKeyboardButton(f"📊 {SECTION_LABELS[language]['market']}", callback_data="menu:market")])
    rows.append([_button(COPY[language].back_button, "page:0")])
    return lines, rows


def _detail(
    holding: Holding, coin: MarketCoin | None, snapshot: MarketSnapshot, language: str,
) -> tuple[list[str], list[list[InlineKeyboardButton]]]:
    copy = PORTFOLIO_COPY[language]
    price = coin.price if coin is not None else None
    valuation = position_value(holding, price)
    lines = [
        f"<b>{escape(_label(holding.coin_id, coin))}</b>",
        f"{copy.quantity}: {_decimal(holding.quantity, language, 12)}",
        f"{copy.buy_price}: {_amount(holding.buy_price, language, places=12)}",
        f"{copy.invested}: {_amount(valuation.invested, language)}",
    ]
    if valuation.value is None:
        lines.append(copy.unavailable)
    else:
        lines.extend([
            f"{copy.current_price}: {_amount(price, language, places=12)}",
            f"{copy.value}: {_amount(valuation.value, language)}",
            f"{copy.pnl}: {_pnl(valuation, language)}",
            *_quote_times([coin], snapshot, language),
        ])
    lines.append(copy.fees)
    token = _coin_token(holding.coin_id)
    rows = [
        [_button(copy.edit, f"edit:{token}"), _button(copy.delete, f"delete:{token}")],
        [_button(COPY[language].back_button, "page:0")],
    ]
    return lines, rows


@dataclass
class Draft:
    message_id: int
    coin_id: str
    mode: str
    screen: str = "quantity"
    token: str = field(default_factory=lambda: token_hex(6))
    buffer: str = ""
    quantity: Decimal | None = None
    buy_price: Decimal | None = None

    def move(self, screen: str, value: Decimal | None = None) -> None:
        self.screen = screen
        self.token = token_hex(6)
        self.buffer = format(value, "f") if value is not None else ""

    def button(self, label: str, action: str) -> InlineKeyboardButton:
        return _button(label, f"step:{self.token}:{action}")


def _editor(
    draft: Draft, coin: MarketCoin | None, language: str, invalid: bool = False,
) -> tuple[list[str], list[list[InlineKeyboardButton]]]:
    copy = PORTFOLIO_COPY[language]
    keypad = CALCULATOR_COPY[language]
    lines = [f"<b>{escape(_label(draft.coin_id, coin))}</b>"]
    if draft.screen == "delete":
        lines.append(copy.confirm_question)
        rows = [[draft.button(copy.confirm_delete, "save")]]
    elif draft.screen == "confirm":
        lines.extend([
            f"{copy.quantity}: {_decimal(draft.quantity, language, 12)}",
            f"{copy.buy_price}: {_amount(draft.buy_price, language, places=12)}",
        ])
        rows = [[draft.button(copy.save, "save")]]
    else:
        label = copy.quantity if draft.screen == "quantity" else copy.buy_price
        lines.append(f"{label}: {keypad_value(draft.buffer, language)}")
        if invalid:
            lines.append(keypad.invalid)
        rows = [*keypad_rows(language, draft.button), [draft.button(keypad.next_button, "next")]]
    parent = f"view:{_coin_token(draft.coin_id)}" if draft.mode != "add" else "catalog:0"
    back = (draft.button(COPY[language].back_button, "back") if draft.screen in {"buy_price", "confirm"}
            else _button(COPY[language].back_button, parent))
    rows.append([back, _button(keypad.cancel, parent)])
    return lines, rows


def _advance(draft: Draft, action: str) -> bool:
    """Update the draft and report invalid input for the current field."""
    if action == "back" and draft.screen in {"buy_price", "confirm"}:
        if draft.screen == "buy_price":
            draft.move("quantity", draft.quantity)
        else:
            draft.move("buy_price", draft.buy_price)
    elif draft.screen in {"quantity", "buy_price"}:
        if action != "next":
            draft.buffer = edit_number_buffer(draft.buffer, action)
            return False
        try:
            number = parse_value(draft.buffer, "quantity" if draft.screen == "quantity" else "buy")
        except ValueError:
            return True
        if draft.screen == "quantity":
            draft.quantity = number
            draft.move("buy_price", draft.buy_price)
        else:
            draft.buy_price = number
            draft.move("confirm")
    return False


async def _save(store: PortfolioStore, user_id: int, draft: Draft) -> str:
    if draft.mode == "delete":
        deleted = await asyncio.to_thread(store.delete, user_id, draft.coin_id)
        return "deleted" if deleted else "missing"
    holding = Holding(draft.coin_id, draft.quantity, draft.buy_price)
    if draft.mode == "edit":
        updated = await asyncio.to_thread(store.update, user_id, holding)
        return "saved" if updated else "missing"
    return await asyncio.to_thread(store.add, user_id, holding)


async def portfolio_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or context.user_data is None or not isinstance(query.data, str):
        return

    end_calculator(context)
    context.user_data.pop(ALERT_DRAFT, None)
    language = await user_language(query.from_user, context)
    user_id = query.from_user.id
    store = context.bot_data["portfolio_store"]
    market = context.bot_data.get("market_data")
    snapshot = market.cached_snapshot() if market is not None else MarketSnapshot()
    known = {coin.id: coin for coin in snapshot.coins}
    holdings = await asyncio.to_thread(store.holdings, user_id)
    _, action, *args = query.data.split(":")
    if action != "step":
        context.user_data.pop(PORTFOLIO_DRAFT, None)

    if action in {"portfolio", "refresh", "page"}:
        lines, rows = _summary(holdings, known, snapshot, language, int(args[0]) if args else 0)
    elif action == "catalog":
        lines, rows = _catalog(known, holdings, language, int(args[0]))
    elif action == "step":
        draft = context.user_data.get(PORTFOLIO_DRAFT)
        token, command = args
        if draft is None or draft.token != token or draft.message_id != message.message_id:
            return
        if command == "save" and draft.screen in {"confirm", "delete"}:
            context.user_data.pop(PORTFOLIO_DRAFT, None)
            result = await _save(store, user_id, draft)
            holdings = await asyncio.to_thread(store.holdings, user_id)
            lines, rows = _summary(holdings, known, snapshot, language, notice=getattr(PORTFOLIO_COPY[language], result))
        else:
            invalid = _advance(draft, command)
            lines, rows = _editor(draft, known.get(draft.coin_id), language, invalid)
    else:
        token = args[0]
        holding = next((entry for entry in holdings if _coin_token(entry.coin_id) == token), None)
        coin = next((entry for entry in known.values() if _coin_token(entry.id) == token), None)
        if action == "pick" and holding is None and coin is not None:
            draft = Draft(message.message_id, coin.id, "add")
            context.user_data[PORTFOLIO_DRAFT] = draft
            lines, rows = _editor(draft, coin, language)
        elif holding is not None:
            coin = known.get(holding.coin_id)
            if action in {"edit", "delete"}:
                draft = Draft(message.message_id, holding.coin_id, action)
                if action == "delete":
                    draft.move("delete")
                else:
                    draft.buy_price = holding.buy_price
                    draft.move("quantity", holding.quantity)
                context.user_data[PORTFOLIO_DRAFT] = draft
                lines, rows = _editor(draft, coin, language)
            else:
                lines, rows = _detail(holding, coin, snapshot, language)
        else:
            lines, rows = _summary(holdings, known, snapshot, language, notice=PORTFOLIO_COPY[language].missing)
    await render_menu(query, message, "\n\n".join([*lines, ATTRIBUTION]), InlineKeyboardMarkup(rows))
