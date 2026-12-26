from html import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from .handlers import back_row, end_calculator, private_menu_message, render_menu, user_language
from .locales import COPY, SECTION_LABELS
from .resources import RESOURCE_CATALOG, RESOURCE_INTRO


RESOURCE_PATTERN = r"^(?:menu:resources|resources:[a-z]+)$"


async def resource_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or not isinstance(query.data, str):
        return

    language = await user_language(query.from_user, context)
    if query.data == "menu:resources":
        title = SECTION_LABELS[language]["resources"]
        text = f"<b>📚 {escape(title)}</b>\n\n{escape(RESOURCE_INTRO[language])}"
        rows = [
            [InlineKeyboardButton(category.titles[language], callback_data=f"resources:{key}")]
            for key, category in RESOURCE_CATALOG.items()
        ]
        rows.append(back_row(language))
    else:
        category = RESOURCE_CATALOG.get(query.data.removeprefix("resources:"))
        if category is None:
            return
        entries = category.entries
        text = "\n\n".join([
            f"<b>{escape(category.titles[language])}</b>",
            *(f"<b>{escape(resource.name)}</b>\n{escape(resource.descriptions[language])}" for resource in entries),
        ])
        rows = [[InlineKeyboardButton(f"↗ {resource.name}", url=resource.url)] for resource in entries]
        rows.append([InlineKeyboardButton(COPY[language].back_button, callback_data="menu:resources")])

    end_calculator(context)
    await render_menu(query, message, text, InlineKeyboardMarkup(rows))
