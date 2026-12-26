from dataclasses import dataclass, field
from decimal import Decimal

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from .calculator import MAX_PURCHASES, STEPS, average_purchase, format_value, parse_value, price_change, spot_trade
from .handlers import CALCULATOR_STATE, back_row, end_calculator, private_menu_message, user_language
from .locales import CALCULATOR_COPY, COPY, SECTION_LABELS


CALCULATOR_PATTERN = r"^(?:menu:calculator|calc:(?:change|spot|average|back|cancel|again|add|result))$"


@dataclass
class CalculatorSession:
    operation: str
    language: str
    target: Message
    values: list[Decimal] = field(default_factory=list)
    reviewing: bool = False

    def step(self) -> str:
        steps = STEPS[self.operation]
        return steps[len(self.values) % len(steps)]

    def back(self) -> bool:
        if not self.values:
            return False
        if self.operation == "average" and not self.reviewing and len(self.values) % 2 == 0:
            self.reviewing = True
        else:
            self.values.pop()
            self.reviewing = False
        return True


async def _show(target: Message, reply_to: Message, text: str, keyboard: InlineKeyboardMarkup) -> Message:
    edit = target.edit_caption if target.photo else target.edit_text
    try:
        await edit(text, reply_markup=keyboard)
    except BadRequest as error:
        reason = str(error).casefold()
        if reason.startswith("message is not modified"):
            return target
        if reason.startswith(("message to edit not found", "message can't be edited")):
            return await reply_to.reply_text(text, reply_markup=keyboard, do_quote=False)
        raise
    return target


async def _choose(message: Message, language: str, *, cancelled: bool = False) -> None:
    copy = CALCULATOR_COPY[language]
    rows = [[InlineKeyboardButton(label, callback_data=f"calc:{operation}")] for operation, label in copy.operations.items()]
    rows.append(back_row(language))
    title = f"🧮 {SECTION_LABELS[language]['calculator']}"
    text = "\n\n".join((title, copy.cancelled, copy.choose) if cancelled else (title, copy.choose))
    await _show(message, message, text, InlineKeyboardMarkup(rows))


async def _prompt(session: CalculatorSession, reply_to: Message, *, invalid: bool = False) -> None:
    language = session.language
    copy = CALCULATOR_COPY[language]
    rows = []
    if session.reviewing:
        count = len(session.values) // 2
        prompt = copy.review.format(count=count, limit=MAX_PURCHASES)
        if count < MAX_PURCHASES:
            rows.append([InlineKeyboardButton(copy.add, callback_data="calc:add")])
        rows.append([InlineKeyboardButton(copy.calculate, callback_data="calc:result")])
    else:
        prompt = copy.fields[session.step()]
        if invalid:
            prompt = f"{prompt}\n\n{copy.invalid}"
    rows.append([
        InlineKeyboardButton(COPY[language].back_button, callback_data="calc:back"),
        InlineKeyboardButton(copy.cancel, callback_data="calc:cancel"),
    ])
    text = f"{copy.operations[session.operation]}\n\n{prompt}"
    session.target = await _show(session.target, reply_to, text, InlineKeyboardMarkup(rows))


async def _finish(session: CalculatorSession, reply_to: Message, context: ContextTypes.DEFAULT_TYPE) -> None:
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
    end_calculator(context)
    text = f"{copy.operations[operation]}\n\n{copy.results[operation].format(**fields)}"
    rows = [[InlineKeyboardButton(copy.again, callback_data="calc:again")], back_row(language)]
    await _show(session.target, reply_to, text, InlineKeyboardMarkup(rows))


async def calculator_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or context.user_data is None or not isinstance(query.data, str):
        return

    action = query.data.split(":", 1)[1]
    session = context.user_data.get(CALCULATOR_STATE)
    if action != "calculator" and session is not None and message.message_id != session.target.message_id:
        return
    if action in {"calculator", "again"}:
        end_calculator(context)
        await _choose(message, await user_language(query.from_user, context))
    elif action in STEPS:
        session = CalculatorSession(action, await user_language(query.from_user, context), message)
        context.user_data[CALCULATOR_STATE] = session
        await _prompt(session, message)
    elif session is not None:
        if action == "cancel" or (action == "back" and not session.back()):
            end_calculator(context)
            await _choose(message, session.language, cancelled=action == "cancel")
        elif action == "back":
            await _prompt(session, message)
        elif session.reviewing:
            if action == "result":
                await _finish(session, message, context)
            elif action == "add" and len(session.values) // 2 < MAX_PURCHASES:
                session.reviewing = False
                await _prompt(session, message)


async def receive_calculator_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    message = update.effective_message
    session = context.user_data.get(CALCULATOR_STATE) if context.user_data is not None else None
    if message is None or session is None:
        return False
    if session.reviewing:
        await _prompt(session, message)
        return True
    try:
        value = parse_value(message.text or "", session.step())
    except ValueError:
        await _prompt(session, message, invalid=True)
        return True
    session.values.append(value)
    if session.operation == "average":
        session.reviewing = len(session.values) % 2 == 0
    elif len(session.values) == len(STEPS[session.operation]):
        await _finish(session, message, context)
        return True
    await _prompt(session, message)
    return True
