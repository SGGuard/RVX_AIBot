import asyncio
from dataclasses import dataclass, field
from decimal import Decimal
from html import escape
from secrets import token_hex

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from .alert_store import ALERT_LIMIT, AlertStore
from .alert_text import ALERT_COPY, comparator
from .calculator import format_value, parse_value
from .handlers import ALERT_DRAFT, end_calculator, private_menu_message, render_menu, user_language
from .locales import CALCULATOR_COPY, COPY, SECTION_LABELS
from .market import MarketSnapshot
from .numeric_keypad import edit_number_buffer, keypad_rows, keypad_value
from .price_alerts import fresh_coins, threshold_met
from .watchlist_handlers import _coin_token


ALERT_PATTERN = (
    r"^alerts:(?:list|new:[0-9a-f]{32}|(?:view|delete):[0-9]{1,18}|"
    r"step:[0-9a-f]{12}:(?:up|down|[0-9]|decimal|delete|next|confirm|back))$"
)


@dataclass
class AlertDraft:
    message_id: int
    coin_id: str
    coin_label: str
    token: str = field(default_factory=lambda: token_hex(6))
    screen: str = "direction"
    buffer: str = ""
    direction: str = ""
    threshold: Decimal | None = None

    def move(self, screen: str) -> None:
        self.screen = screen
        self.token = token_hex(6)

    def button(self, label: str, action: str) -> InlineKeyboardButton:
        return InlineKeyboardButton(label, callback_data=f"alerts:step:{self.token}:{action}")


def _button(label: str, action: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(label, callback_data=f"alerts:{action}")


def _draft_screen(draft: AlertDraft, language: str, message: str = "") -> tuple[str, InlineKeyboardMarkup]:
    copy = ALERT_COPY[language]
    keypad = CALCULATOR_COPY[language]
    lines = [f"<b>{escape(draft.coin_label)}</b>"]
    if draft.screen == "direction":
        lines.append(copy.choose)
        rows = [[draft.button(copy.up, "up")], [draft.button(copy.down, "down")]]
    elif draft.screen == "threshold":
        lines.append(f"{copy.threshold}: {comparator(draft.direction)} {keypad_value(draft.buffer, language)}")
        rows = keypad_rows(language, draft.button)
        rows.append([draft.button(keypad.next_button, "next")])
    else:
        lines.extend([
            f"{copy.up if draft.direction == 'up' else copy.down}",
            f"{copy.threshold}: {comparator(draft.direction)} ${format_value(draft.threshold, language)}",
            copy.notice,
        ])
        rows = [[draft.button(copy.confirm, "confirm")]]
    if message:
        lines.append(message)
    back = COPY[language].back_button
    rows.append([
        InlineKeyboardButton(back, callback_data="watch:s:0") if draft.screen == "direction" else draft.button(back, "back"),
        _button(keypad.cancel, "list"),
    ])
    return "\n\n".join(lines), InlineKeyboardMarkup(rows)


async def _manage(store: AlertStore, user_id: int, language: str, notice: str = "") -> tuple[str, InlineKeyboardMarkup]:
    alerts = await asyncio.to_thread(store.active, user_id)
    copy = ALERT_COPY[language]
    title = f"<b>🔔 {SECTION_LABELS[language]['alerts']} · {len(alerts)}/{ALERT_LIMIT}</b>"
    lines = [title, notice] if notice else [title]
    if not alerts:
        lines.extend([copy.empty, copy.guide])
    lines.append(copy.notice)
    rows = [
        [_button(f"{alert.coin_id[:30]} · {comparator(alert.direction)} ${format_value(alert.threshold, language)}",
                 f"view:{alert.id}")]
        for alert in alerts
    ]
    rows.append([InlineKeyboardButton(COPY[language].back_button, callback_data="market:cached_overview")])
    return "\n\n".join(lines), InlineKeyboardMarkup(rows)


async def _create(context: ContextTypes.DEFAULT_TYPE, draft: AlertDraft, user_id: int, language: str) -> str:
    saved_ids = await asyncio.to_thread(context.bot_data["watchlist_store"].list_ids, user_id)
    if draft.coin_id not in saved_ids or draft.threshold is None:
        return "unavailable"
    market = context.bot_data.get("market_data")
    snapshot = await market.snapshot() if market is not None else MarketSnapshot()
    coin = fresh_coins(snapshot).get(draft.coin_id)
    if coin is None:
        return "unavailable"
    if threshold_met(draft.direction, draft.threshold, coin.price):
        return "met"
    return await asyncio.to_thread(
        context.bot_data["alert_store"].add, user_id, draft.coin_id, draft.direction, draft.threshold, language,
    )


async def alert_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or context.user_data is None or not isinstance(query.data, str):
        return

    end_calculator(context)
    language = await user_language(query.from_user, context)
    user_id = query.from_user.id
    store = context.bot_data["alert_store"]
    copy = ALERT_COPY[language]
    _, action, *fields = query.data.split(":")
    if action != "step":
        context.user_data.pop(ALERT_DRAFT, None)
    if action == "new":
        saved_ids = await asyncio.to_thread(context.bot_data["watchlist_store"].list_ids, user_id)
        coin_id = next((key for key in saved_ids if _coin_token(key) == fields[0]), None)
        if coin_id is None:
            return
        market = context.bot_data.get("market_data")
        snapshot = market.cached_snapshot() if market is not None else MarketSnapshot()
        coin = next((entry for entry in snapshot.coins if entry.id == coin_id), None)
        label = f"{coin.symbol} · {coin_id[:36]}" if coin is not None else coin_id[:48]
        draft = AlertDraft(message.message_id, coin_id, label)
        context.user_data[ALERT_DRAFT] = draft
        text, keyboard = _draft_screen(draft, language)
    elif action == "view":
        alerts = await asyncio.to_thread(store.active, user_id)
        alert = next((entry for entry in alerts if entry.id == int(fields[0])), None)
        if alert is None:
            text, keyboard = await _manage(store, user_id, language)
        else:
            text = (
                f"<b>🔔 {escape(alert.coin_id[:48])}</b>\n\n"
                f"{copy.threshold}: {comparator(alert.direction)} ${format_value(alert.threshold, language)}"
            )
            keyboard = InlineKeyboardMarkup([
                [_button(copy.remove, f"delete:{alert.id}")], [_button(COPY[language].back_button, "list")],
            ])
    elif action == "step":
        draft = context.user_data.get(ALERT_DRAFT)
        token, key = fields
        if draft is None or draft.message_id != message.message_id or draft.token != token:
            return
        notice = ""
        if draft.screen == "direction" and key in {"up", "down"}:
            draft.direction = key
            draft.move("threshold")
        elif draft.screen == "threshold" and key == "next":
            try:
                draft.threshold = parse_value(draft.buffer, "initial")
            except ValueError:
                notice = CALCULATOR_COPY[language].invalid
            else:
                draft.move("confirm")
        elif key == "back" and draft.screen != "direction":
            draft.move("threshold" if draft.screen == "confirm" else "direction")
        elif draft.screen == "threshold":
            draft.buffer = edit_number_buffer(draft.buffer, key)
        elif draft.screen == "confirm" and key == "confirm":
            result = await _create(context, draft, user_id, language)
            if result in {"created", "duplicate", "limit"}:
                context.user_data.pop(ALERT_DRAFT, None)
                text, keyboard = await _manage(store, user_id, language, getattr(copy, result))
                await render_menu(query, message, text, keyboard)
                return
            notice = getattr(copy, result)
        else:
            return
        text, keyboard = _draft_screen(draft, language, notice)
    else:
        if action == "delete":
            await asyncio.to_thread(store.delete, user_id, int(fields[0]))
        text, keyboard = await _manage(store, user_id, language)
    await render_menu(query, message, text, keyboard)
