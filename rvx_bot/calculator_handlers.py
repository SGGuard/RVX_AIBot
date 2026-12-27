from dataclasses import dataclass, field
from decimal import Decimal
from secrets import token_hex

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from .calculator import (
    MAX_PURCHASES, STEPS, average_purchase, format_value, parse_value, price_change, risk_position, spot_trade,
    validate_risk_step,
)
from .handlers import CALCULATOR_STATE, end_calculator, main_keyboard, private_menu_message, user_language, welcome
from .locales import CALCULATOR_COPY, COPY, SECTION_LABELS
from .numeric_keypad import edit_number_buffer, keypad_rows, keypad_value
from .risk_copy import RISK_COPY, risk_result_text


CALCULATOR_PATTERN = r"^(?:menu:calculator$|calc:)"


@dataclass
class CalculatorSession:
    language: str
    target: Message
    token: str = field(default_factory=lambda: token_hex(6))
    screen: str = "menu"
    operation: str = ""
    values: list[Decimal | None] = field(default_factory=list)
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
            self.buffer = format(value, "f") if value is not None else ""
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
    rows.append([session.button(RISK_COPY[language].title, "risk")])
    rows.append([session.button(COPY[language].back_button, "exit")])
    title = f"🧮 {SECTION_LABELS[language]['calculator']}"
    text = "\n\n".join((title, copy.cancelled, copy.choose) if cancelled else (title, copy.choose))
    session.target = await _show(session.target, message, text, InlineKeyboardMarkup(rows))


async def _prompt(session: CalculatorSession, reply_to: Message, *, invalid: bool = False) -> None:
    language = session.language
    copy = CALCULATOR_COPY[language]
    rows = []
    is_risk = session.operation == "risk"
    title = RISK_COPY[language].title if is_risk else copy.operations[session.operation]
    if session.screen == "review":
        count = len(session.values) // 2
        prompt = copy.review.format(count=count, limit=MAX_PURCHASES)
        if count < MAX_PURCHASES:
            rows.append([session.button(copy.add, "add")])
        rows.append([session.button(copy.calculate, "result")])
    else:
        shown = keypad_value(session.buffer, language)
        step = session.step()
        field_prompt = RISK_COPY[language].fields[step] if is_risk else copy.fields[step]
        prompt = f"{field_prompt}\n{copy.value}: {shown}"
        if invalid:
            prompt = f"{prompt}\n\n{copy.invalid}"
        rows.extend(keypad_rows(language, session.button))
        next_row = [session.button(copy.next_button, "next")]
        if is_risk and step == "take_profit":
            next_row.append(session.button(RISK_COPY[language].skip_take, "skip"))
        elif is_risk and step in {"buy_fee", "sell_fee"}:
            next_row.append(session.button(RISK_COPY[language].skip_fee, "skip"))
        rows.append(next_row)
    rows.append([
        session.button(COPY[language].back_button, "back"),
        session.button(copy.cancel, "cancel"),
    ])
    text = f"{title}\n\n{prompt}"
    session.target = await _show(session.target, reply_to, text, InlineKeyboardMarkup(rows))


def _result_text(session: CalculatorSession) -> str:
    language = session.language
    copy = CALCULATOR_COPY[language]
    operation = session.operation
    if operation == "risk":
        return risk_result_text(risk_position(*session.values), language)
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
    return f"{copy.operations[operation]}\n\n{copy.results[operation].format(**fields)}"


async def _finish(session: CalculatorSession, reply_to: Message) -> None:
    language = session.language
    is_risk = session.operation == "risk"
    text = _result_text(session)
    session.clear_values()
    session.move("result")
    back = COPY[language].back_button
    if is_risk:
        rows = [[session.button(back, "again")]]
    else:
        rows = [[session.button(CALCULATOR_COPY[language].again, "again")], [session.button(back, "exit")]]
    session.target = await _show(session.target, reply_to, text, InlineKeyboardMarkup(rows))


async def _confirm(session: CalculatorSession, message: Message, *, skip: bool = False) -> None:
    step = session.step()
    optional = session.operation == "risk" and step in {"take_profit", "buy_fee", "sell_fee"}
    if skip and not optional:
        return
    try:
        if optional and (skip or not session.buffer):
            value = None if step == "take_profit" else Decimal(0)
        else:
            value = parse_value(session.buffer, step)
            if session.operation == "risk":
                entry = session.values[2] if step in {"stop", "take_profit"} else None
                validate_risk_step(step, value, entry)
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
    if action in {"next", "skip"}:
        await _confirm(session, message, skip=action == "skip")
        return

    updated = edit_number_buffer(session.buffer, action)
    if updated != session.buffer:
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
