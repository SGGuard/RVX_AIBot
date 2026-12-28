import asyncio
import logging
import time
from html import escape
from pathlib import Path

from telegram import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, InputFile, Message, Update, User
from telegram.constants import ChatType, ParseMode
from telegram.error import BadRequest, NetworkError
from telegram.ext import ContextTypes

from .language_store import LanguageStore
from .analytics_copy import ANALYTICS_PRIVACY
from .locales import COPY, LANGUAGE_NAMES, ROADMAP_GROUPS, ROADMAP_SECTIONS, SECTION_LABELS, language_from_telegram
from .welcome_photo import WelcomePhoto

WELCOME_IMAGE = Path(__file__).with_name("assets") / "welcome.png"
WELCOME_PHOTO_TIMEOUT = 1.0
WELCOME_UPLOAD_COOLDOWN = 30
WELCOME_PRELOAD_TIMEOUT = 30
CALCULATOR_STATE = "calculator_input"
ALERT_DRAFT = "alert_draft"
PORTFOLIO_DRAFT = "portfolio_draft"
JOURNAL_DRAFT = "journal_draft"
JOURNAL_DELETE = "journal_delete"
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
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(f"📊 {labels['market']}", callback_data="menu:market"),
            InlineKeyboardButton(f"📈 {labels['stocks']}", callback_data="menu:stocks"),
        ],
        [
            InlineKeyboardButton(f"💼 {labels['portfolio']}", callback_data="menu:portfolio"),
            InlineKeyboardButton(f"📓 {labels['journal']}", callback_data="menu:journal"),
        ],
        [
            InlineKeyboardButton(f"🧮 {labels['calculator']}", callback_data="menu:calculator"),
            InlineKeyboardButton(f"🔖 {labels['bookmarks']}", callback_data="menu:bookmarks"),
        ],
        [
            InlineKeyboardButton(f"📚 {labels['lessons']}", callback_data="menu:lessons"),
            InlineKeyboardButton(f"🎯 {labels['quests']}", callback_data="menu:quests"),
        ],
        [
            InlineKeyboardButton(f"📚 {labels['resources']}", callback_data="menu:resources"),
            InlineKeyboardButton(copy.guide_button, callback_data="menu:guide"),
        ],
        [
            InlineKeyboardButton(f"👤 {labels['profile']}", callback_data="menu:profile"),
            InlineKeyboardButton(copy.settings_button, callback_data="language:open"),
        ],
    ])


def welcome(language: str) -> str:
    copy = COPY[language]
    return f"<b>{escape(copy.welcome_title)}</b>\n\n{escape(copy.welcome)}"


def help_text(language: str) -> str:
    copy = COPY[language]
    return "\n".join((
        f"/start — {copy.start_description}",
        f"/help — {copy.help_description}",
        f"/settings — {copy.settings_description}",
        "",
        ANALYTICS_PRIVACY[language],
    ))


def roadmap_text(language: str) -> str:
    copy = COPY[language]
    labels = SECTION_LABELS[language]
    groups = [
        f"<b>{escape(title)}</b>\n{escape(', '.join(labels[section] for section in sections))}"
        for title, sections in zip(copy.roadmap_groups, ROADMAP_GROUPS)
    ]
    return "\n\n".join([f"<b>{escape(copy.roadmap_button)}</b>", escape(copy.roadmap_intro), *groups])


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
    query: CallbackQuery, message: Message, text: str, keyboard: InlineKeyboardMarkup, *, force: bool = False,
) -> None:
    current = message.caption_html if message.photo else message.text_html
    if not force and current == text and message.reply_markup == keyboard:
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
    if message.chat.type == ChatType.PRIVATE:
        end_calculator(context)
        if context.user_data is not None:
            context.user_data.pop(ALERT_DRAFT, None)
            context.user_data.pop(PORTFOLIO_DRAFT, None)
            context.user_data.pop(JOURNAL_DRAFT, None)
            context.user_data.pop(JOURNAL_DELETE, None)
    started = time.monotonic()
    try:
        language = await user_language(update.effective_user, context)
        keyboard = main_keyboard(language) if message.chat.type == ChatType.PRIVATE else None
        caption = welcome(language)
        cache = context.bot_data["welcome_photo"]
        if await send_welcome_photo(message, context.bot.id, cache, caption, keyboard):
            return
        text_started = time.monotonic()
        try:
            await message.reply_text(caption, parse_mode=ParseMode.HTML, reply_markup=keyboard)
        finally:
            logger.info("Telegram start text duration_ms=%d", (time.monotonic() - text_started) * 1000)
    finally:
        logger.info("Telegram start duration_ms=%d", (time.monotonic() - started) * 1000)


async def send_welcome_photo(
    message: Message, bot_id: int, cache: WelcomePhoto, caption: str, keyboard: InlineKeyboardMarkup | None,
) -> bool:
    file_id = cache.file_id(bot_id)
    if file_id is None:
        if not cache.image or cache.uploading or time.monotonic() < cache.upload_after:
            return False
        cache.uploading = True
    started = time.monotonic()
    elapsed = None
    outcome = "failed"
    try:
        sent = await asyncio.wait_for(
            message.reply_photo(
                file_id or InputFile(cache.image, filename="welcome.png"),
                caption=caption, parse_mode=ParseMode.HTML, reply_markup=keyboard,
                write_timeout=WELCOME_PHOTO_TIMEOUT,
            ),
            timeout=WELCOME_PHOTO_TIMEOUT,
        )
    except (NetworkError, asyncio.TimeoutError) as error:
        elapsed = time.monotonic() - started
        outcome = type(error).__name__
        if file_id is None:
            cache.upload_after = time.monotonic() + WELCOME_UPLOAD_COOLDOWN
        elif isinstance(error, BadRequest) and any(
            marker in str(error).casefold()
            for marker in ("file identifier", "file_id", "file id", "file reference", "file_reference", "file not found")
        ):
            await cache.remember(bot_id, None, replacing=file_id)
        return False
    except asyncio.CancelledError:
        outcome = "cancelled"
        raise
    else:
        elapsed = time.monotonic() - started
        outcome = "success"
        if file_id is None and sent.photo:
            await cache.remember(bot_id, sent.photo[-1].file_id)
        return True
    finally:
        if file_id is None:
            cache.uploading = False
        if elapsed is None:
            elapsed = time.monotonic() - started
        logger.info(
            "Telegram start photo mode=%s outcome=%s duration_ms=%d",
            "cached" if file_id else "upload", outcome, elapsed * 1000,
        )


async def preload_welcome(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is None:
        return
    cache = context.bot_data["welcome_photo"]
    bot_id = context.bot.id
    file_id = cache.file_id(bot_id)
    if file_id is not None:
        if await cache.remember(bot_id, file_id, replacing=file_id):
            logger.info("Telegram welcome preload outcome=already_cached")
            await message.reply_text("Фото уже сохранено. Можно проверить /start.")
        else:
            await message.reply_text("Не удалось подтвердить сохранение фото. Повтори /preload_welcome.")
        return
    if not cache.image or cache.uploading:
        await message.reply_text(
            "Загрузка фото уже идёт. Повтори команду чуть позже." if cache.uploading
            else "Файл приветствия недоступен.",
        )
        return

    cache.uploading = True
    started = time.monotonic()
    try:
        sent = await asyncio.wait_for(
            message.reply_photo(
                InputFile(cache.image, filename="welcome.png"), write_timeout=WELCOME_PRELOAD_TIMEOUT,
            ),
            timeout=WELCOME_PRELOAD_TIMEOUT,
        )
        saved = bool(sent.photo) and await cache.remember(bot_id, sent.photo[-1].file_id)
        logger.info(
            "Telegram welcome preload outcome=%s duration_ms=%d",
            "stored" if saved else "write_failed", (time.monotonic() - started) * 1000,
        )
    except (NetworkError, asyncio.TimeoutError) as error:
        logger.warning(
            "Telegram welcome preload outcome=%s duration_ms=%d",
            type(error).__name__, (time.monotonic() - started) * 1000,
        )
        await message.reply_text("Telegram не принял фото. Можно повторить /preload_welcome.")
        return
    finally:
        cache.uploading = False
    await message.reply_text(
        "Фото сохранено. Можно проверить /start." if saved
        else "Не удалось сохранить фото на диск. Повтори /preload_welcome.",
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    if message is not None:
        if message.chat.type == ChatType.PRIVATE:
            end_calculator(context)
            if context.user_data is not None:
                context.user_data.pop(JOURNAL_DELETE, None)
        language = await user_language(update.effective_user, context)
        keyboard = InlineKeyboardMarkup([back_row(language)]) if message.chat.type == ChatType.PRIVATE else None
        await message.reply_text(help_text(language), reply_markup=keyboard)


async def settings_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_message is not None:
        end_calculator(context)
        if context.user_data is not None:
            context.user_data.pop(JOURNAL_DELETE, None)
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

    end_calculator(context)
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
        end_calculator(context)
        await render_menu(query, message, welcome(language), main_keyboard(language))
        return
    copy = COPY[language]
    rows = [back_row(language)]
    if section == "help":
        text = escape(help_text(language))
    elif section == "guide":
        text = f"<b>{escape(copy.guide_button)}</b>\n\n{escape(copy.guide)}"
        rows.insert(0, [InlineKeyboardButton(copy.roadmap_button, callback_data="menu:guide_roadmap")])
    elif section in {"roadmap", "guide_roadmap"} or section in ROADMAP_SECTIONS:
        text = roadmap_text(language)
        if section == "guide_roadmap":
            rows = [[InlineKeyboardButton(copy.back_button, callback_data="menu:guide")]]
    else:
        return
    end_calculator(context)
    await render_menu(query, message, text, InlineKeyboardMarkup(rows))


def end_calculator(context: ContextTypes.DEFAULT_TYPE) -> None:
    if context.user_data is not None:
        context.user_data.pop(CALCULATOR_STATE, None)
