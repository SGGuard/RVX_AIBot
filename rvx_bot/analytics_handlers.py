import asyncio
import logging
import re
import sqlite3
from html import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.constants import ChatType, MessageEntityType
from telegram.ext import ContextTypes

from .analytics_copy import SECTION_EXTRAS, STATS_COPY, StatsCopy
from .analytics_store import ANALYTICS_STORE, CORE_SECTIONS, Report, Usage
from .analytics_writer import ANALYTICS_WRITER
from .handlers import private_menu_message, render_menu, user_language
from .locales import SECTION_LABELS, language_from_telegram


logger = logging.getLogger("rvx_bot")
STATS_PATTERN = r"^stats:(?:(?:period|refresh):(?:1|7|30)|close)$"
STATS_VIEW = "stats_view"
MENU_SECTIONS = {f"menu:{name}": name for name in (
    "market", "stocks", "portfolio", "journal", "calculator", "bookmarks", "lessons", "quests", "resources", "guide", "profile",
)}
ENTRY_ACTIONS = {
    **MENU_SECTIONS, "menu:continue_learning": "lessons", "language:open": "settings",
    "glossary:lessons": "glossary", "glossary:profile": "glossary",
    "watch:s:0": "watchlist", "alerts:list": "price_alerts",
}
CALENDAR_ENTRY = re.compile(r"^macro:(?:overview|gainers|losers|stocks):open$")
MACRO_ALERT_ENTRY = re.compile(r"^macroalert:(?:overview|gainers|losers|stocks):(?:7|30):[0-9]{1,2}:open$")


def _private_user(update: Update) -> bool:
    user, chat = update.effective_user, update.effective_chat
    return bool(user is not None and not user.is_bot and chat is not None and chat.type == ChatType.PRIVATE and chat.id == user.id)


def _authorized(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    admin = context.bot_data.get("analytics_admin")
    return admin is not None and _private_user(update) and update.effective_user.id == admin


async def observe_usage(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    writer = context.bot_data.get(ANALYTICS_WRITER)
    if writer is None or not _private_user(update):
        return
    query = update.callback_query
    kind = None
    if query is not None:
        if private_menu_message(query) is None or not isinstance(query.data, str):
            return
        kind = ENTRY_ACTIONS.get(query.data)
        if kind is None and CALENDAR_ENTRY.fullmatch(query.data):
            kind = "calendar"
        elif kind is None and MACRO_ALERT_ENTRY.fullmatch(query.data):
            kind = "macro_alerts"
        ref = f"button:{query.id}"
    elif (message := update.message) is not None and message.entities:
        entity = message.entities[0]
        if entity.type != MessageEntityType.BOT_COMMAND or entity.offset != 0:
            return
        command, _, mention = message.parse_entity(entity).lower().partition("@")
        if mention and mention != context.bot.username.lower():
            return
        kind = {"/start": "start", "/settings": "settings", "/help": "help"}.get(command)
        ref = f"command:{message.message_id}"
    else:
        return
    if kind is not None:
        writer.enqueue(update.effective_user.id, kind, ref)


def _counts(usage: Usage, copy: StatsCopy, language: str) -> str:
    counts = usage.counts
    translations = {**SECTION_LABELS[language], **SECTION_EXTRAS[language]}
    ranking = sorted(((translations[key], counts[key]) for key in CORE_SECTIONS if counts[key]), key=lambda item: (-item[1], item[0]))
    top = ", ".join(f"{label} {count}" for label, count in ranking)
    return "\n".join((
        f"{copy.active}: {usage.active}",
        f"{copy.first}: {usage.first_seen}",
        f"{copy.returning}: {usage.active - usage.first_seen}",
        f"{copy.starts}: {counts['start']}",
        copy.results.format(ok=counts["analysis_ok"], error=counts["analysis_error"], timeout=counts["analysis_timeout"]),
        f"{copy.sections}: {top or '—'}",
    ))


def _report_text(report: Report, days: int, language: str) -> str:
    copy = STATS_COPY[language]
    labels = {1: copy.today, 7: copy.seven, 30: copy.thirty}
    lines = [
        f"{copy.title} · {labels[days]}",
        f"{max(report.started, report.since):%Y-%m-%d %H:%M} → {report.until:%Y-%m-%d %H:%M} (Europe/Kyiv)",
        f"{copy.started}: {report.started:%Y-%m-%d %H:%M}",
    ]
    if report.started > report.since:
        lines.append(copy.missing_history)
    return "\n\n".join(("\n".join(lines), f"{copy.real}\n{_counts(report.real, copy, language)}",
                        f"{copy.tests}\n{_counts(report.tests, copy, language)}"))


def _keyboard(days: int, copy: StatsCopy) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(label, callback_data=f"stats:period:{length}") for length, label in (
            (1, copy.today), (7, copy.seven), (30, copy.thirty),
        )],
        [InlineKeyboardButton(copy.refresh, callback_data=f"stats:refresh:{days}"),
         InlineKeyboardButton(copy.close, callback_data="stats:close")],
    ])


async def _report(context: ContextTypes.DEFAULT_TYPE, days: int, language: str) -> str:
    store = context.bot_data.get(ANALYTICS_STORE)
    if store is not None:
        try:
            report = await asyncio.to_thread(store.report, days, context.bot_data["analytics_test_ids"])
            return _report_text(report, days, language)
        except (sqlite3.Error, OSError, ValueError) as error:
            logger.warning("Analytics report unavailable (%s)", type(error).__name__)
    return STATS_COPY[language].unavailable


async def _locale(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    try:
        return await user_language(update.effective_user, context)
    except sqlite3.Error:
        logger.warning("Analytics locale unavailable")
        return language_from_telegram(update.effective_user.language_code)


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _authorized(update, context):
        logger.warning("Analytics command denied")
        if _private_user(update) and update.effective_message is not None:
            locale = language_from_telegram(update.effective_user.language_code)
            await update.effective_message.reply_text(STATS_COPY[locale].denied)
        return
    if update.message is None or context.user_data is None:
        return
    language = await _locale(update, context)
    answer = await update.message.reply_text(
        await _report(context, 1, language), reply_markup=_keyboard(1, STATS_COPY[language]),
        protect_content=True,
    )
    context.user_data[STATS_VIEW] = answer.message_id


async def stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    if (
        not _authorized(update, context)
        or not isinstance(query.message, Message)
        or context.user_data is None
        or query.message.message_id != context.user_data.get(STATS_VIEW)
    ):
        logger.warning("Analytics callback denied")
        await query.answer()
        return
    await query.answer()
    language = await _locale(update, context)
    copy = STATS_COPY[language]
    if query.data == "stats:close":
        context.user_data.pop(STATS_VIEW, None)
        await query.edit_message_text(copy.closed, reply_markup=None)
        return
    days = int(query.data.rsplit(":", 1)[-1])
    text = await _report(context, days, language)
    keyboard = _keyboard(days, copy)
    await render_menu(query, query.message, escape(text), keyboard)
