from dataclasses import dataclass, field
from decimal import Decimal
from secrets import token_hex

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from .calculator import (
    MAX_INPUT_LENGTH, MAX_PURCHASES, STEPS, average_purchase, format_value, parse_value, price_change, spot_trade,
)
from .handlers import CALCULATOR_STATE, end_calculator, main_keyboard, private_menu_message, user_language, welcome
from .locales import CALCULATOR_COPY, COPY, SECTION_LABELS


CALCULATOR_PATTERN = r"^(?:menu:calculator$|calc:)"


@dataclass
class CalculatorSession:
    language: str
    target: Message
    token: str = field(default_factory=lambda: token_hex(6))
    screen: str = "menu"
    operation: str = ""
    values: list[Decimal] = field(default_factory=list)
    buffer: str = ""

    def move(self, screen: str) -> None:
        # Buttons from the previous step stay invalid even if Telegram still displays them.
        self.token = token_hex(6)
        self.screen = screen
        self.buffer = ""

    def button(self, label: str, action: str) -> InlineKeyboardButton:
        return InlineKeyboardButton(label, callback_data=f"calc:{self.token}:{action}")

    def clear_values(self) -> None:
        self.operation = ""
        self.values.clear()
        self.buffer = ""

    def step(self) -> str:
        steps = STEPS[self.operation]
        return steps[len(self.values) % len(steps)]

    def back(self) -> bool:
        if not self.values:
            return False
        if self.operation == "average" and self.screen == "entry" and len(self.values) % 2 == 0:
            self.move("review")
        else:
            value = self.values.pop()
            self.move("entry")
            self.buffer = format(value, "f")
        return True


async def _show(
    target: Message, reply_to: Message, text: str, keyboard: InlineKeyboardMarkup, *, parse_mode: str | None = None,
) -> Message:
    edit = target.edit_caption if target.photo else target.edit_text
    try:
        await edit(text, reply_markup=keyboard, parse_mode=parse_mode)
    except BadRequest as error:
        reason = str(error).casefold()
        if reason.startswith("message is not modified"):
            return target
        if reason.startswith(("message to edit not found", "message can't be edited")):
            return await reply_to.reply_text(text, reply_markup=keyboard, parse_mode=parse_mode, do_quote=False)
        raise
    return target


async def _choose(session: CalculatorSession, message: Message, *, cancelled: bool = False) -> None:
    language = session.language
    copy = CALCULATOR_COPY[language]
    rows = [[session.button(label, operation)] for operation, label in copy.operations.items()]
    rows.append([session.button(COPY[language].back_button, "exit")])
    title = f"🧮 {SECTION_LABELS[language]['calculator']}"
    text = "\n\n".join((title, copy.cancelled, copy.choose) if cancelled else (title, copy.choose))
    session.target = await _show(session.target, message, text, InlineKeyboardMarkup(rows))


async def _prompt(session: CalculatorSession, reply_to: Message, *, invalid: bool = False) -> None:
    language = session.language
    copy = CALCULATOR_COPY[language]
    rows = []
    if session.screen == "review":
        count = len(session.values) // 2
        prompt = copy.review.format(count=count, limit=MAX_PURCHASES)
        if count < MAX_PURCHASES:
            rows.append([session.button(copy.add, "add")])
        rows.append([session.button(copy.calculate, "result")])
    else:
        separator = "." if language == "en" else ","
        shown = session.buffer.replace(".", separator) or "—"
        prompt = f"{copy.fields[session.step()]}\n{copy.value}: {shown}"
        if invalid:
            prompt = f"{prompt}\n\n{copy.invalid}"
        rows.extend([[session.button(digit, digit) for digit in row] for row in ("123", "456", "789")])
        rows.append([session.button(separator, "decimal"), session.button("0", "0"), session.button("⌫", "delete")])
        rows.append([session.button(copy.next_button, "next")])
    rows.append([
        session.button(COPY[language].back_button, "back"),
        session.button(copy.cancel, "cancel"),
    ])
    text = f"{copy.operations[session.operation]}\n\n{prompt}"
    session.target = await _show(session.target, reply_to, text, InlineKeyboardMarkup(rows))


async def _finish(session: CalculatorSession, reply_to: Message) -> None:
    language = session.language
    copy = CALCULATOR_COPY[language]
    operation = session.operation
    if operation == "change":
        change = price_change(*session.values)
        fields = dict(
            amount=format_value(change.amount, language, signed=True),
            percent=format_value(change.percent, language, places=2, signed=True),
        )
    elif operation == "spot":
        spot = spot_trade(*session.values)
        fields = dict(
            cost=format_value(spot.cost, language),
            proceeds=format_value(spot.proceeds, language),
            fees=format_value(spot.fees, language),
            pnl=format_value(spot.pnl, language, signed=True),
            roi=format_value(spot.roi, language, places=2, signed=True),
        )
    else:
        average = average_purchase(session.values)
        fields = dict(
            total=format_value(average.total, language),
            quantity=format_value(average.quantity, language),
            price=format_value(average.price, language),
        )
    text = f"{copy.operations[operation]}\n\n{copy.results[operation].format(**fields)}"
    session.clear_values()
    session.move("result")
    rows = [[session.button(copy.again, "again")], [session.button(COPY[language].back_button, "exit")]]
    session.target = await _show(session.target, reply_to, text, InlineKeyboardMarkup(rows))


async def _confirm(session: CalculatorSession, message: Message) -> None:
    try:
        value = parse_value(session.buffer, session.step())
    except ValueError:
        await _prompt(session, message, invalid=True)
        return
    session.values.append(value)
    if session.operation == "average":
        session.move("entry" if len(session.values) % 2 else "review")
    elif len(session.values) == len(STEPS[session.operation]):
        await _finish(session, message)
        return
    else:
        session.move("entry")
    await _prompt(session, message)


async def _keypad(session: CalculatorSession, message: Message, action: str) -> None:
    if action == "next":
        await _confirm(session, message)
        return

    updated = session.buffer
    if action == "delete":
        updated = updated[:-1]
    elif action == "decimal" and "." not in updated:
        updated = f"{updated or '0'}."
    elif len(action) == 1 and action in "0123456789":
        updated = ("" if updated == "0" else updated) + action
    if updated != session.buffer and len(updated) <= MAX_INPUT_LENGTH:
        session.buffer = updated
        await _prompt(session, message)


async def calculator_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or context.user_data is None or not isinstance(query.data, str):
        return

    session = context.user_data.get(CALCULATOR_STATE)
    if query.data == "menu:calculator":
        if session is not None and message.message_id == session.target.message_id:
            return
        session = CalculatorSession(await user_language(query.from_user, context), message)
        context.user_data[CALCULATOR_STATE] = session
        await _choose(session, message)
        return

    parts = query.data.split(":", 2)
    if session is None or len(parts) != 3 or parts[1] != session.token or message.message_id != session.target.message_id:
        return
    action = parts[2]
    if action == "exit" and session.screen in {"menu", "result"}:
        end_calculator(context)
        await _show(session.target, message, welcome(session.language), main_keyboard(session.language), parse_mode=ParseMode.HTML)
    elif action == "again" and session.screen == "result":
        session.move("menu")
        await _choose(session, message)
    elif action in STEPS and session.screen == "menu":
        session.operation = action
        session.move("entry")
        await _prompt(session, message)
    elif session.screen in {"entry", "review"}:
        if action == "cancel" or (action == "back" and not session.back()):
            session.clear_values()
            session.move("menu")
            await _choose(session, message, cancelled=action == "cancel")
        elif action == "back":
            await _prompt(session, message)
        elif session.screen == "review":
            if action == "result":
                await _finish(session, message)
            elif action == "add" and len(session.values) // 2 < MAX_PURCHASES:
                session.move("entry")
                await _prompt(session, message)
        else:
            await _keypad(session, message, action)
