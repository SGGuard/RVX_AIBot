import asyncio
import logging
import re
import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, MessageOriginChannel, Update
from telegram.constants import ChatType, MessageEntityType
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from .handlers import user_language
from .locales import NEWS_COPY, NewsCopy
from .news import NEWS_INPUT_LIMIT, GeminiNewsExplainer, NewsImage, NewsUnavailable

logger = logging.getLogger("rvx_bot")
INPUT_WINDOW_SECONDS = 300
URL_PATTERN = re.compile(r"https?://|www\.", re.IGNORECASE)
FORWARD_URL_PATTERN = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
ALBUM_WINDOW_SECONDS = 1
IMAGE_LIMIT_BYTES = 2 * 1024 * 1024
MAX_IMAGES = 2
PROVIDER_LANGUAGE = {"ru": "Russian", "uk": "Ukrainian", "en": "English"}


def retry_button(copy: NewsCopy) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton(copy.button, callback_data="news:open")]])


async def open_news(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    user_data = context.user_data
    if query is None or user_data is None:
        return
    await query.answer()
    message = query.message
    if (
        not isinstance(message, Message)
        or message.chat.type != ChatType.PRIVATE
        or message.chat.id != query.from_user.id
    ):
        return
    copy = NEWS_COPY[await user_language(query.from_user, context)]
    if user_data.get("news_busy"):
        await message.reply_text(copy.busy)
    elif context.bot_data.get("news_explainer") is None:
        await message.reply_text(copy.unavailable)
    else:
        user_data["news_until"] = time.monotonic() + INPUT_WINDOW_SECONDS
        await message.reply_text(copy.prompt.format(limit=NEWS_INPUT_LIMIT))


async def receive_news(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user_data = context.user_data
    if message is None or user_data is None:
        return
    if isinstance(message.forward_origin, MessageOriginChannel):
        await receive_forward(update, context, message, user_data)
        return
    if "news_until" not in user_data:
        return
    language = await user_language(update.effective_user, context)
    copy = NEWS_COPY[language]
    if user_data["news_until"] <= time.monotonic():
        user_data.pop("news_until")
        await message.reply_text(copy.expired, reply_markup=retry_button(copy))
        return
    text = (message.text or "").strip()
    if not text or len(text) > NEWS_INPUT_LIMIT:
        await message.reply_text(copy.invalid_length.format(limit=NEWS_INPUT_LIMIT))
        return
    if URL_PATTERN.search(text) or any(
        entity.type in {MessageEntityType.URL, MessageEntityType.TEXT_LINK}
        for entity in message.entities
    ):
        await message.reply_text(copy.links)
        return

    user_data.pop("news_until")
    explainer = context.bot_data.get("news_explainer")
    if explainer is None:
        await message.reply_text(copy.unavailable, reply_markup=retry_button(copy))
        return
    user_data["news_busy"] = True
    context.application.create_task(
        explain_news(message, text, language, copy, explainer, user_data),
        update=update,
    )


async def receive_forward(
    update: Update, context: ContextTypes.DEFAULT_TYPE, message: Message, user_data: dict
) -> None:
    album_id = message.media_group_id
    if album_id:
        album = user_data.get("news_album")
        if album is not None and album[0] == album_id:
            if len(album[1]) < 10 and all(item.message_id != message.message_id for item in album[1]):
                album[1].append(message)
            return
        recent = user_data.get("news_recent_album")
        if recent is not None and recent[0] == album_id and time.monotonic() < recent[1]:
            return
    language = await user_language(update.effective_user, context)
    copy = NEWS_COPY[language]
    if user_data.get("news_busy"):
        await message.reply_text(copy.busy)
        return
    explainer = context.bot_data.get("news_explainer")
    if explainer is None:
        await message.reply_text(copy.unavailable, reply_markup=retry_button(copy))
        return

    messages = [message]
    if album_id:
        user_data["news_album"] = (album_id, messages)
    user_data.pop("news_until", None)
    user_data["news_busy"] = True
    context.application.create_task(
        explain_news(message, "", language, copy, explainer, user_data, forwarded=messages),
        update=update,
    )


async def explain_news(
    message: Message,
    text: str,
    language: str,
    copy: NewsCopy,
    explainer: GeminiNewsExplainer,
    user_data: dict,
    *,
    forwarded: list[Message] | None = None,
) -> None:
    try:
        images: tuple[NewsImage, ...] = ()
        missing_image = False
        if forwarded is not None:
            if message.media_group_id:
                await asyncio.sleep(ALBUM_WINDOW_SECONDS)
                user_data.pop("news_album", None)
                user_data["news_recent_album"] = (message.media_group_id, time.monotonic() + 30)
            text = "\n\n".join(dict.fromkeys(filter(None, (
                FORWARD_URL_PATTERN.sub("", item.text or item.caption or "").strip()
                for item in forwarded
            ))))
            if len(text) > NEWS_INPUT_LIMIT:
                await message.reply_text(copy.invalid_length.format(limit=NEWS_INPUT_LIMIT))
                return
            images, missing_image = await forwarded_images(forwarded)
            if not text and not images:
                await message.reply_text(copy.no_readable_source)
                return
        explanation = await explainer.explain(text, PROVIDER_LANGUAGE[language], images)
        sections = (explanation.happened, explanation.matters, explanation.unknown)
        reply = "\n\n".join(
            f"{heading}\n{section}" for heading, section in zip(copy.headings, sections)
        )
        if missing_image:
            reply += f"\n\n{copy.image_skipped}"
        await message.reply_text(reply)
    except NewsUnavailable as error:
        logger.warning("Gemini news explanation unavailable (%s).", error)
        await message.reply_text(copy.unavailable, reply_markup=retry_button(copy))
    finally:
        user_data.pop("news_busy", None)
        user_data.pop("news_album", None)


async def forwarded_images(messages: list[Message]) -> tuple[tuple[NewsImage, ...], bool]:
    images = []
    missing_image = False
    for message in messages:
        if not message.photo and not message.document:
            continue
        if len(images) >= MAX_IMAGES:
            missing_image = True
            break
        if message.photo:
            media = next((
                photo for photo in reversed(message.photo)
                if photo.file_size is None or photo.file_size <= IMAGE_LIMIT_BYTES
            ), None)
        else:
            media = message.document
        if media is None or (media.file_size is not None and media.file_size > IMAGE_LIMIT_BYTES):
            missing_image = True
            continue
        try:
            image = await asyncio.wait_for(download_image(media), timeout=6)
        except (TelegramError, asyncio.TimeoutError):
            image = None
        if image is None:
            missing_image = True
        else:
            images.append(image)
    return tuple(images), missing_image


async def download_image(media) -> NewsImage | None:
    file = await media.get_file()
    size = file.file_size if file.file_size is not None else media.file_size
    if size is None or not 0 < size <= IMAGE_LIMIT_BYTES:
        return None
    data = bytes(await file.download_as_bytearray())
    if len(data) > IMAGE_LIMIT_BYTES:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return NewsImage("image/jpeg", data)
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return NewsImage("image/png", data)
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return NewsImage("image/webp", data)
    return None
