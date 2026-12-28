import asyncio
from html import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from .handlers import end_calculator, private_menu_message, render_menu, user_language
from .locales import COPY
from .macro_alert_copy import MACRO_ALERT_COPY
from .macro_alert_store import CATEGORIES


MACRO_ALERT_PATTERN = r"^macroalert:(?:overview|gainers|losers|stocks):(?:7|30):[0-9]{1,2}:(?:open|clear|(?:on|off):(?:cpi|ppi|jobs|jolts|gdp|pce|fomc))$"


async def macro_alert_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or not isinstance(query.data, str):
        return

    _, origin, days, page, action, *category = query.data.split(":")
    language = await user_language(query.from_user, context)
    end_calculator(context)
    store = context.bot_data["macro_alert_store"]
    user_id = query.from_user.id
    if action == "clear":
        await asyncio.to_thread(store.disable_all, user_id)
    elif action in {"on", "off"}:
        await asyncio.to_thread(store.set_subscription, user_id, category[0], action == "on", language)
    current = await asyncio.to_thread(store.subscriptions, user_id)

    copy = MACRO_ALERT_COPY[language]
    choices = list(zip(CATEGORIES, copy.categories))
    active = ", ".join(label for key, label in choices if key in current)
    text = f"<b>{copy.button}</b>\n\n{escape(copy.intro)}\n\n"
    text += f"{copy.active}: {escape(active)}" if active else copy.empty
    base = f"macroalert:{origin}:{days}:{page}"
    rows = [[InlineKeyboardButton(
        f"{'✅' if key in current else '⬜'} {label}",
        callback_data=f"{base}:{'off' if key in current else 'on'}:{key}",
    )] for key, label in choices]
    rows.append([InlineKeyboardButton(copy.clear, callback_data=f"{base}:clear")])
    rows.append([InlineKeyboardButton(COPY[language].back_button, callback_data=f"macro:{origin}:{days}:{page}")])
    await render_menu(query, message, text, InlineKeyboardMarkup(rows))
