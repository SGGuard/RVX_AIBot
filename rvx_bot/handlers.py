import asyncio
import logging
from html import escape
from pathlib import Path

from telegram import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, Update, User
from telegram.constants import ChatType, ParseMode
from telegram.error import BadRequest, NetworkError
from telegram.ext import ContextTypes

from .language_store import LanguageStore
from .locales import COPY, LANGUAGE_NAMES, SECTION_LABELS, SECTION_ROWS, language_from_telegram

WELCOME_IMAGE = Path(__file__).with_name("assets") / "welcome.png"
WELCOME_PHOTO_TIMEOUT = 6
logger = logging.getLogger("rvx_bot")


def language_store(context: ContextTypes.DEFAULT_TYPE) -> LanguageStore:
    return context.bot_data["language_store"]


async def user_language(user: User | None, context: ContextTypes.DEFAULT_TYPE) -> str:
    if user is None:
        return language_from_telegram(None)
    saved = await asyncio.to_thread(language_store(context).get, user.id)
    return saved or language_from_telegram(user.language_code)


def language_keyboard(active: str) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            f"✓ {name}" if code == active else name,
            callback_data=f"language:{code}",
        )]
        for code, name in LANGUAGE_NAMES.items()
    ]
    rows.append(back_row(active))
    return InlineKeyboardMarkup(rows)


def back_row(language: str) -> list[InlineKeyboardButton]:
    return [InlineKeyboardButton(COPY[language].back_button, callback_data="menu:back")]


def main_keyboard(language: str) -> InlineKeyboardMarkup:
    copy = COPY[language]
    labels = SECTION_LABELS[language]
    rows = [[
        InlineKeyboardButton(copy.settings_button, callback_data="language:open"),
        InlineKeyboardButton(copy.help_button, callback_data="menu:help"),
    ]]
    rows.extend([
        InlineKeyboardButton(
            f"{'🔖' if section == 'bookmarks' else '⏳'} {labels[section]}",
            callback_data=f"menu:{section}",
        )
        for section in row
    ] for row in SECTION_ROWS)
    return InlineKeyboardMarkup(rows)


def welcome(language: str) -> str:
    copy = COPY[language]
    return f"<b>{escape(copy.welcome_title)}</b>\n\n{escape(copy.welcome)}"


def help_text(language: str) -> str:
    copy = COPY[language]
    return "\n".join((
        f"/start — {copy.start_description}",
        f"/help — {copy.help_description}",
        f"/settings — {copy.settings_description}",
    ))


def private_menu_message(query: CallbackQuery) -> Message | None:
    message = query.message
    if (
        isinstance(message, Message)
        and message.chat.type == ChatType.PRIVATE
        and message.chat.id == query.from_user.id
    ):
        return message
    return None


async def render_menu(
    query: CallbackQuery, message: Message, text: str, keyboard: InlineKeyboardMarkup
) -> None:
    current = message.caption_html if message.photo else message.text_html
    if current == text and message.reply_markup == keyboard:
        return
    edit = query.edit_message_caption if message.photo else query.edit_message_text
    try:
        await edit(text, parse_mode=ParseMode.HTML, reply_markup=keyboard)
    except BadRequest as error:
        # A rapid second tap can carry an older copy of the same message.
        if not str(error).casefold().startswith("message is not modified"):
            raise


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    language = await user_language(update.effective_user, context)
    keyboard = main_keyboard(language) if message.chat.type == ChatType.PRIVATE else None
    caption = welcome(language)
    try:
        with WELCOME_IMAGE.open("rb") as photo:
            await asyncio.wait_for(
                message.reply_photo(
                    photo, caption=caption, parse_mode=ParseMode.HTML, reply_markup=keyboard,
                    write_timeout=WELCOME_PHOTO_TIMEOUT,
                ),
                timeout=WELCOME_PHOTO_TIMEOUT,
            )
    except (OSError, NetworkError, asyncio.TimeoutError) as error:
        logger.info("Telegram start photo unavailable (%s); sending text.", type(error).__name__)
        await message.reply_text(caption, parse_mode=ParseMode.HTML, reply_markup=keyboard)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is not None:
        language = await user_language(update.effective_user, context)
        keyboard = InlineKeyboardMarkup([back_row(language)]) if message.chat.type == ChatType.PRIVATE else None
        await message.reply_text(help_text(language), reply_markup=keyboard)


async def settings_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_message is not None:
        language = await user_language(update.effective_user, context)
        await update.effective_message.reply_text(
            COPY[language].language_prompt, reply_markup=language_keyboard(language)
        )


async def language_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or not isinstance(query.data, str):
        return

    code = query.data.removeprefix("language:")
    if code == "open":
        language = await user_language(query.from_user, context)
        text = COPY[language].language_prompt
    elif code in COPY:
        language = code
        await asyncio.to_thread(language_store(context).set, query.from_user.id, language)
        text = COPY[language].language_saved
    else:
        return

    await render_menu(query, message, escape(text), language_keyboard(language))


async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or not isinstance(query.data, str):
        return

    section = query.data.removeprefix("menu:")
    language = await user_language(query.from_user, context)
    if section == "back":
        await render_menu(query, message, welcome(language), main_keyboard(language))
        return
    if section == "help":
        text = escape(help_text(language))
    elif section in SECTION_LABELS[language]:
        title = SECTION_LABELS[language][section]
        text = f"<b>{escape(title)}</b>\n\n{escape(COPY[language].coming_soon)}"
    else:
        return
    await render_menu(query, message, text, InlineKeyboardMarkup([back_row(language)]))
