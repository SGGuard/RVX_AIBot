import logging
import re
import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.constants import ChatType, MessageEntityType
from telegram.ext import ContextTypes

from .handlers import user_language
from .locales import NEWS_COPY, NewsCopy
from .news import NEWS_INPUT_LIMIT, GroqNewsExplainer, NewsUnavailable

logger = logging.getLogger("rvx_bot")
INPUT_WINDOW_SECONDS = 300
URL_PATTERN = re.compile(r"https?://|www\.", re.IGNORECASE)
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
    if message is None or user_data is None or "news_until" not in user_data:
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
        explain_news(message, text, language, copy, explainer, user_data), update=update
    )


async def explain_news(
    message: Message,
    text: str,
    language: str,
    copy: NewsCopy,
    explainer: GroqNewsExplainer,
    user_data: dict,
) -> None:
    try:
        explanation = await explainer.explain(text, PROVIDER_LANGUAGE[language])
        sections = (explanation.happened, explanation.matters, explanation.unknown)
        await message.reply_text("\n\n".join(
            f"{heading}\n{section}" for heading, section in zip(copy.headings, sections)
        ))
    except NewsUnavailable:
        logger.warning("News explanation unavailable.")
        await message.reply_text(copy.unavailable, reply_markup=retry_button(copy))
    finally:
        user_data.pop("news_busy", None)
