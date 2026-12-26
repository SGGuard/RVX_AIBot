import asyncio
from html import escape
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update, User
from telegram.constants import ChatType, ParseMode
from telegram.ext import ContextTypes

from .language_store import LanguageStore
from .locales import COPY, LANGUAGE_NAMES, NEWS_COPY, language_from_telegram

WELCOME_IMAGE = Path(__file__).with_name("assets") / "welcome.png"


def language_store(context: ContextTypes.DEFAULT_TYPE) -> LanguageStore:
    return context.bot_data["language_store"]


async def user_language(user: User | None, context: ContextTypes.DEFAULT_TYPE) -> str:
    if user is None:
        return language_from_telegram(None)
    saved = await asyncio.to_thread(language_store(context).get, user.id)
    return saved or language_from_telegram(user.language_code)


def language_keyboard(active: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(
            f"✓ {name}" if code == active else name,
            callback_data=f"language:{code}",
        )]
        for code, name in LANGUAGE_NAMES.items()
    ])


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    if context.user_data is not None:
        context.user_data.pop("news_until", None)
    language = await user_language(update.effective_user, context)
    copy = COPY[language]
    keyboard = None
    if message.chat.type == ChatType.PRIVATE:
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton(NEWS_COPY[language].button, callback_data="news:open")],
            [InlineKeyboardButton(copy.settings_button, callback_data="language:open")]
        ])
    caption = f"<b>RVX</b>\n\n{escape(copy.welcome)}"
    try:
        photo = WELCOME_IMAGE.open("rb")
    except OSError:
        await message.reply_text(caption, parse_mode=ParseMode.HTML, reply_markup=keyboard)
        return
    with photo:
        await message.reply_photo(
            photo,
            caption=caption,
            parse_mode=ParseMode.HTML,
            reply_markup=keyboard,
            write_timeout=30,
        )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_message is not None:
        copy = COPY[await user_language(update.effective_user, context)]
        await update.effective_message.reply_text("\n".join((
            f"/start — {copy.start_description}",
            f"/help — {copy.help_description}",
            f"/settings — {copy.settings_description}",
        )))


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
    message = query.message
    if (
        not isinstance(message, Message)
        or message.chat.type != ChatType.PRIVATE
        or message.chat.id != query.from_user.id
        or not isinstance(query.data, str)
    ):
        return

    code = query.data.removeprefix("language:")
    if code == "open":
        language = await user_language(query.from_user, context)
        text = COPY[language].language_prompt
        if message.photo:
            await message.reply_text(text, reply_markup=language_keyboard(language))
            return
    elif code in COPY and not message.photo:
        language = code
        await asyncio.to_thread(language_store(context).set, query.from_user.id, language)
        text = COPY[language].language_saved
    else:
        return

    keyboard = language_keyboard(language)
    if message.text != text or message.reply_markup != keyboard:
        await query.edit_message_text(text, reply_markup=keyboard)
