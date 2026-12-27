import asyncio
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from html import escape
from secrets import token_hex

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from .calculator import format_value, parse_value
from .handlers import (
    ALERT_DRAFT, JOURNAL_DELETE, JOURNAL_DRAFT, PORTFOLIO_DRAFT, back_row, end_calculator, private_menu_message, render_menu,
    user_language,
)
from .locales import CALCULATOR_COPY, COPY, SECTION_LABELS
from .market import MarketCoin
from .market_picker import market_coin_buttons, market_coin_label
from .numeric_keypad import edit_number_buffer, keypad_rows, keypad_value
from .trade_journal import TRADE_FIELDS, Trade, parse_trade_date, today_utc
from .trade_journal_copy import JOURNAL_COPY
from .trade_journal_store import TradeEntry, TradeJournalStore
from .watchlist_handlers import _coin_token


JOURNAL_PATTERN = (
    r"^(?:menu:journal|journal:(?:add|stats|history:[0-9]{1,9}|(?:view|edit|delete):[0-9]{1,18}|"
    r"remove:[0-9a-f]{12}:[0-9]{1,18}|step:[0-9a-f]{12}:(?:[0-9]|decimal|delete|clear|back|next|today|save|coins|page:[0-9]|pick:[0-9a-f]{32})))$"
)
COIN_PAGE_SIZE = 10
DELETE_PREFIX = "journal:remove:"


@dataclass(frozen=True)
class DeleteConfirmation:
    user_id: int
    message_id: int
    entry_id: int
    token: str = field(default_factory=lambda: token_hex(6))


async def discard_journal_confirmation(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if (
        query is not None and context.user_data is not None and JOURNAL_DELETE in context.user_data
        and isinstance(query.data, str) and not query.data.startswith(DELETE_PREFIX)
        and private_menu_message(query) is not None
    ):
        context.user_data.pop(JOURNAL_DELETE, None)


def _button(label: str, action: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(label, callback_data=f"journal:{action}")


def _usd(value: Decimal, language: str, *, signed: bool = False) -> str:
    formatted = format_value(value, language, places=2, signed=signed)
    prefix = formatted[:len(formatted) - len(formatted.lstrip("≈+−"))]
    return f"{prefix}${formatted[len(prefix):]}"


def _summary(trade: Trade, coin: MarketCoin | None, language: str) -> list[str]:
    copy = JOURNAL_COPY[language]
    result = trade.result()
    values = [format_value(getattr(trade, key), language) for key in TRADE_FIELDS]
    return [
        f"<b>{escape(market_coin_label(trade.coin_id, coin))}</b>",
        f"{copy.date}: {trade.traded_on.isoformat()}",
        "\n".join(f"{label}: {value}" for label, value in zip(copy.columns, values)),
        "\n".join([
            f"{copy.cost}: {_usd(result.cost, language)}",
            f"{copy.proceeds}: {_usd(result.proceeds, language)}",
            f"{copy.stat_labels[5]}: {_usd(result.fees, language)}",
            f"{copy.stat_labels[4]}: {_usd(result.pnl, language, signed=True)}",
            f"{copy.roi}: {format_value(result.roi, language, places=2, signed=True).removeprefix('≈')}%",
        ]),
    ]


@dataclass
class Draft:
    message_id: int
    entry_id: int | None = None
    request_key: str = field(default_factory=lambda: token_hex(16))
    token: str = field(default_factory=lambda: token_hex(6))
    mode: str = "coins"
    coin_id: str = ""
    values: dict[str, Decimal] = field(default_factory=dict)
    traded_on: date | None = None
    index: int = 0
    page: int = 0
    buffer: str = ""

    def move(self, mode: str) -> None:
        self.mode = mode
        self.token = token_hex(6)

    def open_field(self, index: int) -> None:
        self.move("field")
        self.index = index
        if index == len(TRADE_FIELDS):
            self.buffer = self.traded_on.isoformat().replace("-", "") if self.traded_on else ""
        else:
            value = self.values.get(TRADE_FIELDS[index])
            self.buffer = format(value, "f") if value is not None else ""

    def load(self, entry: TradeEntry) -> None:
        self.entry_id = entry.id
        self.coin_id = entry.trade.coin_id
        self.values = {name: getattr(entry.trade, name) for name in TRADE_FIELDS}
        self.traded_on = entry.trade.traded_on
        self.open_field(0)

    def record(self) -> Trade:
        return Trade(self.coin_id, traded_on=self.traded_on, **self.values)

    def button(self, text: str, action: str) -> InlineKeyboardButton:
        return _button(text, f"step:{self.token}:{action}")


def _date_display(text: str) -> str:
    parts = (text[:4], text[4:6], text[6:8])
    return "-".join(part for part in parts if part) or "—"


def _page_controls(page: int, last: int, button) -> list[InlineKeyboardButton]:
    controls = []
    if page > 0:
        controls.append(button("‹", page - 1))
    if page < last:
        controls.append(button("›", page + 1))
    return controls


def _draft_view(draft: Draft, known: dict[str, MarketCoin], language: str, error: str = ""):
    copy = JOURNAL_COPY[language]
    keypad = CALCULATOR_COPY[language]
    back = COPY[language].back_button
    parent = f"view:{draft.entry_id}" if draft.entry_id is not None else "history:0"
    coin = known.get(draft.coin_id)
    title = escape(market_coin_label(draft.coin_id, coin)) if draft.coin_id else SECTION_LABELS[language]["journal"]
    if draft.mode == "coins":
        lines = [f"<b>{title}</b>", copy.choose if known else copy.no_coins]
        coins = list(known.values())
        last = max(0, (len(coins) - 1) // COIN_PAGE_SIZE)
        draft.page = min(draft.page, last)
        start = draft.page * COIN_PAGE_SIZE
        rows = [[button] for button in market_coin_buttons(
            coins[start:start + COIN_PAGE_SIZE], lambda label, coin_id: draft.button(label, f"pick:{_coin_token(coin_id)}"),
        )]
        if last:
            lines.append(f"{draft.page + 1}/{last + 1}")
            rows.append(_page_controls(draft.page, last, lambda label, page: draft.button(label, f"page:{page}")))
        if not known and not draft.coin_id:
            rows.append([InlineKeyboardButton(f"📊 {SECTION_LABELS[language]['market']}", callback_data="menu:market")])
        previous = draft.button(back, "back") if draft.coin_id else InlineKeyboardButton(back, callback_data="menu:journal")
    elif draft.mode == "review":
        lines = _summary(draft.record(), coin, language)
        rows = [[draft.button(copy.save, "save")]]
        previous = draft.button(back, "back")
    else:
        is_date = draft.index == len(TRADE_FIELDS)
        lines = [f"<b>{title}</b>"]
        if is_date:
            lines.extend([copy.enter_date, f"{copy.date}: {_date_display(draft.buffer)}"])
        else:
            name = TRADE_FIELDS[draft.index]
            # A saved sale needs a positive price. Reuse the calculator's positive price prompt.
            if name != "sell":
                lines.append(keypad.fields[name])
            lines.append(f"{copy.columns[draft.index]}: {keypad_value(draft.buffer, language)}")
        if error:
            lines.append(error)
        rows = keypad_rows(language, draft.button, decimal=not is_date)
        rows.append([draft.button(copy.clear, "clear"), draft.button(keypad.next_button, "next")])
        if is_date:
            rows.append([draft.button(copy.today, "today")])
        if draft.index == 0:
            rows.append([draft.button(copy.change_coin, "coins")])
        previous = draft.button(back, "back")
    rows.append([previous, _button(keypad.cancel, parent)])
    return lines, rows


def _edit_field(draft: Draft, command: str, language: str) -> str:
    is_date = draft.index == len(TRADE_FIELDS)
    if command == "back":
        if draft.index == 0:
            draft.move("coins")
        else:
            draft.open_field(draft.index - 1)
    elif command == "coins":
        draft.move("coins")
    elif command == "clear":
        draft.buffer = ""
    elif command == "today" and is_date:
        draft.buffer = today_utc().isoformat().replace("-", "")
    elif command == "next":
        if is_date:
            try:
                draft.traded_on = parse_trade_date(draft.buffer)
            except ValueError:
                return JOURNAL_COPY[language].invalid_date
            draft.move("review")
        else:
            field_name = TRADE_FIELDS[draft.index]
            try:
                draft.values[field_name] = parse_value(draft.buffer, "buy" if field_name == "sell" else field_name)
            except ValueError:
                return CALCULATOR_COPY[language].invalid
            draft.open_field(draft.index + 1)
    elif is_date:
        if command == "delete":
            draft.buffer = draft.buffer[:-1]
        elif len(command) == 1 and command in "0123456789" and len(draft.buffer) < 8:
            draft.buffer += command
    else:
        draft.buffer = edit_number_buffer(draft.buffer, command)
    return ""


def _advance(draft: Draft, command: str, known: dict[str, MarketCoin], language: str) -> str:
    if draft.mode == "coins":
        if command.startswith("page:"):
            draft.page = int(command[-1])
        elif command.startswith("pick:"):
            token = command.removeprefix("pick:")
            coin = next((entry for entry in known.values() if _coin_token(entry.id) == token), None)
            if coin is not None:
                draft.coin_id = coin.id
                draft.open_field(0)
        elif command == "back" and draft.coin_id:
            draft.open_field(0)
    elif draft.mode == "field":
        return _edit_field(draft, command, language)
    elif draft.mode == "review" and command == "back":
        draft.open_field(len(TRADE_FIELDS))
    return ""


async def _history(store: TradeJournalStore, user_id: int, page: int, language: str, notice: str = ""):
    copy = JOURNAL_COPY[language]
    history = await asyncio.to_thread(store.page, user_id, page)
    lines = [f"<b>{copy.history}</b>"]
    if notice:
        lines.append(notice)
    if not history.entries:
        lines.append(copy.empty)
    rows = [[_button(f"{entry.trade.traded_on.isoformat()} · {entry.trade.coin_id[:35]}", f"view:{entry.id}")]
            for entry in history.entries]
    if history.pages > 1:
        lines.append(f"{history.index + 1}/{history.pages}")
        rows.append(_page_controls(history.index, history.pages - 1, lambda label, index: _button(label, f"history:{index}")))
    rows.append([InlineKeyboardButton(COPY[language].back_button, callback_data="menu:journal")])
    return lines, rows


async def _stats(store: TradeJournalStore, user_id: int, language: str):
    copy = JOURNAL_COPY[language]
    stats = await asyncio.to_thread(store.stats, user_id)
    win_rate = f"{format_value(stats.win_rate, language, places=2).removeprefix('≈')}%" if stats.win_rate is not None else "—"
    values = (stats.count, stats.winners, stats.losers, stats.breakeven, _usd(stats.pnl, language, signed=True),
              _usd(stats.fees, language), win_rate)
    lines = [f"<b>{copy.stats}</b>", "\n".join(f"{label}: {value}" for label, value in zip(copy.stat_labels, values))]
    return lines, [[InlineKeyboardButton(COPY[language].back_button, callback_data="menu:journal")]]


async def _persist(draft: Draft, store: TradeJournalStore, user_id: int, language: str) -> str:
    copy = JOURNAL_COPY[language]
    trade = draft.record()
    if draft.entry_id is not None:
        updated = await asyncio.to_thread(store.update, user_id, draft.entry_id, trade)
        return copy.saved if updated else copy.missing
    await asyncio.to_thread(store.add, user_id, draft.request_key, trade)
    return copy.saved


async def journal_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or context.user_data is None or not isinstance(query.data, str):
        return

    user_id = query.from_user.id
    _, action, *args = query.data.split(":", 2)
    if action == "remove":
        pending = context.user_data.get(JOURNAL_DELETE)
        token, entry_id = args[0].split(":")
        if pending is None or (pending.user_id, pending.message_id, pending.entry_id, pending.token) != (
            user_id, message.message_id, int(entry_id), token,
        ):
            return
        context.user_data.pop(JOURNAL_DELETE, None)
    end_calculator(context)
    context.user_data.pop(ALERT_DRAFT, None)
    context.user_data.pop(PORTFOLIO_DRAFT, None)
    if action != "step":
        context.user_data.pop(JOURNAL_DRAFT, None)

    language = await user_language(query.from_user, context)
    store = context.bot_data["trade_journal_store"]
    market = context.bot_data.get("market_data")
    known = {coin.id: coin for coin in market.cached_snapshot().coins} if market is not None else {}
    copy = JOURNAL_COPY[language]
    if action == "remove":
        deleted = await asyncio.to_thread(store.delete, user_id, pending.entry_id)
        lines, rows = await _history(store, user_id, 0, language, copy.removed if deleted else copy.missing)
    elif action == "journal":
        lines = [f"<b>📓 {SECTION_LABELS[language]['journal']}</b>", copy.intro]
        rows = [[_button(copy.add, "add")], [_button(copy.history, "history:0"), _button(copy.stats, "stats")], back_row(language)]
    elif action == "history":
        lines, rows = await _history(store, user_id, int(args[0]), language)
    elif action == "stats":
        lines, rows = await _stats(store, user_id, language)
    elif action == "add":
        draft = Draft(message.message_id)
        context.user_data[JOURNAL_DRAFT] = draft
        lines, rows = _draft_view(draft, known, language)
    elif action == "step":
        draft = context.user_data.get(JOURNAL_DRAFT)
        token, command = args[0].split(":", 1)
        if draft is None or draft.token != token or draft.message_id != message.message_id:
            return
        if command == "save" and draft.mode == "review":
            notice = await _persist(draft, store, user_id, language)
            context.user_data.pop(JOURNAL_DRAFT, None)
            lines, rows = await _history(store, user_id, 0, language, notice)
        else:
            error = _advance(draft, command, known, language)
            lines, rows = _draft_view(draft, known, language, error)
    else:
        entry = await asyncio.to_thread(store.get, user_id, int(args[0]))
        if entry is None:
            lines, rows = await _history(store, user_id, 0, language, copy.missing)
        elif action == "edit":
            draft = Draft(message.message_id)
            draft.load(entry)
            context.user_data[JOURNAL_DRAFT] = draft
            lines, rows = _draft_view(draft, known, language)
        elif action == "delete":
            pending = DeleteConfirmation(user_id, message.message_id, entry.id)
            context.user_data[JOURNAL_DELETE] = pending
            lines = [f"<b>{copy.delete} · {escape(entry.trade.coin_id[:36])}</b>", entry.trade.traded_on.isoformat()]
            rows = [
                [_button(copy.confirm_delete, f"remove:{pending.token}:{entry.id}")],
                [_button(COPY[language].back_button, f"view:{entry.id}")],
            ]
        else:
            lines = _summary(entry.trade, known.get(entry.trade.coin_id), language)
            rows = [[_button(copy.edit, f"edit:{entry.id}"), _button(copy.delete, f"delete:{entry.id}")],
                    [_button(COPY[language].back_button, "history:0")]]
    await render_menu(query, message, "\n\n".join(lines), InlineKeyboardMarkup(rows))
