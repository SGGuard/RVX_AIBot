import asyncio
import logging
import re
import time
from dataclasses import dataclass, field

from telegram import Document, Message, PhotoSize, Update
from telegram.constants import MessageEntityType
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from .handlers import user_language
from .locales import NEWS_COPY, NewsCopy
from .news import NEWS_INPUT_LIMIT, GeminiNewsExplainer, NewsImage, NewsUnavailable

logger = logging.getLogger("rvx_bot")
URL_PATTERN = re.compile(r"https?://|www\.", re.IGNORECASE)
FORWARD_URL_PATTERN = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
ALBUM_WINDOW_SECONDS = 1
ALBUM_DEDUP_SECONDS = 30
IMAGE_LIMIT_BYTES = 2 * 1024 * 1024
MAX_IMAGES = 2
MAX_PENDING_PER_USER = 5
MAX_PENDING_TOTAL = 32
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
PROVIDER_LANGUAGE = {"ru": "Russian", "uk": "Ukrainian", "en": "English"}


@dataclass
class Inbox:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    pending: int = 0
    albums: dict[str, list[Message]] = field(default_factory=dict)
    recent_albums: dict[str, float] = field(default_factory=dict)

    def merge_album_item(self, message: Message) -> bool:
        album_id = message.media_group_id
        if album_id is None:
            return False
        if album_id in self.albums:
            messages = self.albums[album_id]
            if len(messages) < 10 and all(item.message_id != message.message_id for item in messages):
                messages.append(message)
            return True
        now = time.monotonic()
        self.recent_albums = {
            key: expires for key, expires in self.recent_albums.items() if expires > now
        }
        return album_id in self.recent_albums


async def acknowledge_old_news_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is not None:
        copy = NEWS_COPY[await user_language(query.from_user, context)]
        await query.answer(copy.automatic)


async def receive_news(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user_data = context.user_data
    if message is None or user_data is None:
        return
    inbox = user_data.get("news_inbox")
    if inbox is None:
        inbox = user_data["news_inbox"] = Inbox()
    if inbox.merge_album_item(message):
        return
    language = await user_language(update.effective_user, context)
    copy = NEWS_COPY[language]
    explainer = context.bot_data.get("news_explainer")
    if explainer is None:
        await message.reply_text(copy.unavailable)
        return
    pending_total = context.bot_data.get("news_pending", 0)
    if inbox.pending >= MAX_PENDING_PER_USER or pending_total >= MAX_PENDING_TOTAL:
        await message.reply_text(copy.busy)
        return

    messages = [message]
    if message.media_group_id:
        inbox.albums[message.media_group_id] = messages
    inbox.pending += 1
    context.bot_data["news_pending"] = pending_total + 1
    context.application.create_task(
        process_news(messages, language, copy, explainer, inbox, context.bot_data),
        update=update,
    )


async def process_news(
    messages: list[Message],
    language: str,
    copy: NewsCopy,
    explainer: GeminiNewsExplainer,
    inbox: Inbox,
    bot_data: dict,
) -> None:
    first = messages[0]
    album_id = first.media_group_id
    try:
        async with inbox.lock:
            if album_id:
                await asyncio.sleep(ALBUM_WINDOW_SECONDS)
                inbox.albums.pop(album_id, None)
                inbox.recent_albums[album_id] = time.monotonic() + ALBUM_DEDUP_SECONDS
            await explain_news(messages, language, copy, explainer)
    finally:
        if album_id:
            inbox.albums.pop(album_id, None)
        inbox.pending -= 1
        bot_data["news_pending"] -= 1


async def explain_news(
    messages: list[Message], language: str, copy: NewsCopy, explainer: GeminiNewsExplainer
) -> None:
    message = messages[0]
    if message.text and not message.forward_origin and (
        URL_PATTERN.search(message.text) or any(
            entity.type in {MessageEntityType.URL, MessageEntityType.TEXT_LINK}
            for entity in message.entities
        )
    ):
        await message.reply_text(copy.links)
        return
    text = "\n\n".join(dict.fromkeys(filter(None, (
        FORWARD_URL_PATTERN.sub("", item.text or item.caption or "").strip()
        for item in messages
    ))))
    if len(text) > NEWS_INPUT_LIMIT:
        await message.reply_text(copy.invalid_length.format(limit=NEWS_INPUT_LIMIT))
        return
    images, missing_image = await message_images(messages)
    if not text and not images:
        await message.reply_text(copy.no_readable_source)
        return
    try:
        explanation = await explainer.explain(text, PROVIDER_LANGUAGE[language], images)
    except NewsUnavailable as error:
        logger.warning("Gemini news explanation unavailable (%s).", error)
        await message.reply_text(copy.unavailable)
        return
    sections = (explanation.happened, explanation.matters, explanation.unknown)
    reply = "\n\n".join(
        f"{heading}\n{section}" for heading, section in zip(copy.headings, sections)
    )
    if missing_image:
        reply += f"\n\n{copy.image_skipped}"
    await message.reply_text(reply)


async def message_images(messages: list[Message]) -> tuple[tuple[NewsImage, ...], bool]:
    images = []
    missing_image = False
    for message in messages:
        if not message.photo and (
            message.document is None or message.document.mime_type not in IMAGE_TYPES
        ):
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


async def download_image(media: Document | PhotoSize) -> NewsImage | None:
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
