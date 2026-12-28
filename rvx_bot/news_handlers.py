import asyncio
import logging
import time
from dataclasses import dataclass, field

from telegram import Document, LinkPreviewOptions, Message, PhotoSize, Update
from telegram.constants import ChatType
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from .analytics_store import ANALYTICS_STORE, record_event
from .bookmark_handlers import save_keyboard
from .handlers import user_language
from .locales import NEWS_COPY, NewsCopy
from .news import (
    NEWS_INPUT_LIMIT, TEMPORARY_FAILURES, DirectAnswer, GeminiNewsExplainer, MarketImpact, NewsImage, NewsUnavailable,
)
from .news_urls import select_public_links, split_message_links
from .numeric_checks import check_changes, format_checks

logger = logging.getLogger("rvx_bot")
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


async def _news_event(bot_data: dict, message: Message, kind: str) -> None:
    store = bot_data.get(ANALYTICS_STORE)
    user = message.from_user
    if store is None or user is None or user.is_bot or message.chat.type != ChatType.PRIVATE or message.chat.id != user.id:
        return
    ref = f"album:{message.media_group_id}" if message.media_group_id else f"message:{message.message_id}"
    await record_event(store, user.id, kind, ref)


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
    await _news_event(context.bot_data, message, "analysis")
    explainer = context.bot_data.get("news_explainer")
    if explainer is None:
        await message.reply_text(copy.unavailable)
        await _news_event(context.bot_data, message, "analysis_error")
        return
    pending_total = context.bot_data.get("news_pending", 0)
    if inbox.pending >= MAX_PENDING_PER_USER or pending_total >= MAX_PENDING_TOTAL:
        await message.reply_text(copy.busy)
        await _news_event(context.bot_data, message, "analysis_error")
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
            outcome = await explain_news(messages, language, copy, explainer)
            if outcome is not None:
                await _news_event(bot_data, first, outcome)
    finally:
        if album_id:
            inbox.albums.pop(album_id, None)
        inbox.pending -= 1
        bot_data["news_pending"] -= 1


async def explain_news(
    messages: list[Message], language: str, copy: NewsCopy, explainer: GeminiNewsExplainer
) -> str | None:
    message = messages[0]
    inputs = [split_message_links(item) for item in messages]
    text = "\n\n".join(dict.fromkeys(part for part, _ in inputs if part))
    if len(text) > NEWS_INPUT_LIMIT:
        await message.reply_text(copy.invalid_length.format(limit=NEWS_INPUT_LIMIT))
        return
    calculation = format_checks(check_changes(text), language)
    candidates = [link for _, links in inputs for link in links]
    links = await select_public_links(candidates)
    notes = []
    if links.rejected:
        notes.append(copy.links_rejected.format(count=links.rejected))
    if links.excess:
        notes.append(copy.links_limit)
    images, missing_image = await message_images(messages)
    if not text and not images and not links.urls:
        if links.unreachable:
            notes.append(copy.links_unavailable.format(count=links.unreachable))
        await message.reply_text("\n\n".join([
            *notes, copy.links_send_text if candidates else copy.no_readable_source,
        ]))
        return
    try:
        result = await explainer.explain(text, PROVIDER_LANGUAGE[language], images, links.urls)
    except NewsUnavailable as error:
        reason = str(error)
        logger.warning("Gemini news explanation unavailable (%s).", reason)
        if reason in {"http_429", "rate_limit"}:
            failure = copy.rate_limited
        elif reason == "language_mismatch":
            failure = copy.language_unavailable
        elif reason in TEMPORARY_FAILURES:
            failure = copy.temporarily_unavailable
        else:
            failure = copy.unavailable
        if links.urls or links.unreachable:
            notes.append(copy.links_unavailable.format(count=len(links.urls) + links.unreachable))
        response = [failure, *notes]
        if calculation:
            response.append(calculation)
        await message.reply_text("\n\n".join(response))
        return "analysis_timeout" if error.timed_out else "analysis_error"
    unavailable = links.unreachable + len(links.urls) - len(result.sources)
    if unavailable:
        notes.append(copy.links_unavailable.format(count=unavailable))
    explanation = result.explanation
    if explanation is None:
        await message.reply_text("\n\n".join([*notes, copy.links_send_text]))
        return
    if isinstance(explanation, DirectAnswer):
        paragraphs = [explanation.text]
        if explanation.kind == "trade":
            paragraphs.append(copy.trade_note)
    else:
        markets = [
            market_line(label, impact, copy)
            for label, impact in zip(copy.market_labels, (explanation.crypto, explanation.stocks))
        ]
        if explanation.asset is not None and explanation.asset.relation != "not_established":
            markets.insert(0, market_line(copy.asset_label, explanation.asset, copy))
        headings = (copy.material_headings.get(explanation.kind, copy.headings[0]), *copy.headings[1:])
        sections = (explanation.happened, explanation.matters, explanation.unknown)
        facts = [
            fact for fact in explanation.key_facts.splitlines()
            if fact.strip() and all(fact.strip().casefold() not in section.casefold() for section in sections)
        ]
        opening = "\n".join((explanation.happened, *facts[:3]))
        sections = (opening, explanation.matters, explanation.unknown, "\n".join(markets))
        paragraphs = [f"{heading}\n{section}" for heading, section in zip(headings, sections)]
    if calculation:
        paragraphs.append(calculation)
    if missing_image:
        notes.append(copy.image_skipped)
    if result.sources:
        paragraphs.append("\n".join((copy.read_sources, *result.sources)))
    await message.reply_text(
        "\n\n".join([*paragraphs, *notes]),
        reply_markup=save_keyboard(language),
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )
    return "analysis_ok"


def market_line(label: str, impact: MarketImpact, copy: NewsCopy) -> str:
    classification = f"{label} — {copy.market_relations[impact.relation]}."
    return f"{classification} {impact.mechanism}" if impact.mechanism else classification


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
