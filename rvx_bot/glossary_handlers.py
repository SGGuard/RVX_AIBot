from html import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from .glossary import CATEGORY_TITLES, TERMS
from .handlers import end_calculator, private_menu_message, render_menu, user_language
from .locales import COPY, SECTION_LABELS


GLOSSARY_PATTERN = r"^glossary:(?:lessons|profile)(?::[a-z]+(?::[a-z-]+)?)?$"
GLOSSARY_COPY = {
    "ru": ("Выбери категорию.", "Пример"),
    "uk": ("Вибери категорію.", "Приклад"),
    "en": ("Choose a category.", "Example"),
}


async def glossary_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or not isinstance(query.data, str):
        return

    _, origin, *path = query.data.split(":")
    base = f"glossary:{origin}"
    category_id, _, term_id = ":".join(path).partition(":")
    if category_id and (category_id not in TERMS or term_id and term_id not in TERMS[category_id]):
        return

    end_calculator(context)
    language = await user_language(query.from_user, context)
    choose, example = GLOSSARY_COPY[language]
    if term_id:
        term = TERMS[category_id][term_id][language]
        text = f"<b>{escape(term.title)}</b>\n\n{escape(term.definition)}\n\n<b>{example}</b>\n{escape(term.example)}"
        rows = []
        back = f"{base}:{category_id}"
    elif category_id:
        title = CATEGORY_TITLES[category_id][language]
        text = f"<b>{escape(title)}</b>"
        rows = [
            [InlineKeyboardButton(term[language].title, callback_data=f"{base}:{category_id}:{key}")]
            for key, term in TERMS[category_id].items()
        ]
        back = base
    else:
        title = SECTION_LABELS[language]["glossary"]
        text = f"<b>📚 {escape(title)}</b>\n\n{choose}"
        rows = [
            [InlineKeyboardButton(titles[language], callback_data=f"{base}:{key}")]
            for key, titles in CATEGORY_TITLES.items()
        ]
        back = "menu:continue_learning" if origin == "profile" else "menu:lessons"

    rows.append([InlineKeyboardButton(COPY[language].back_button, callback_data=back)])
    await render_menu(query, message, text, InlineKeyboardMarkup(rows))
