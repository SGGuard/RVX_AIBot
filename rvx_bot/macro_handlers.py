from datetime import datetime, timezone
from html import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from .handlers import end_calculator, private_menu_message, render_menu, user_language
from .locales import COPY
from .macro_calendar import SOURCES, SourceData, upcoming
from .macro_copy import CALENDAR_COPY, EVENT_COPY, CalendarCopy
from .macro_sources import KYIV, Release
from .market_handlers import market_callback
from .stock_handlers import stocks_callback


CALENDAR_PATTERN = r"^macro:(?:overview|gainers|losers|stocks):(?:(?:7|30):[0-9]{1,2}|back)$"
PAGE_SIZE = 2
CALENDAR_VIEW = "macro_view"


def _format_time(at: datetime) -> str:
    utc = at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M")
    kyiv = at.astimezone(KYIV).strftime("%Y-%m-%d %H:%M")
    return f"{utc} UTC · {kyiv} Europe/Kyiv"


def _event_card(event: Release, language: str, copy: CalendarCopy) -> str:
    title, explanation = EVENT_COPY[language][event.kind]
    published = _format_time(event.at) if event.at is not None else (
        f"{event.day.isoformat()} (America/New_York) · {copy.unknown_time}"
    )
    period = event.period
    if event.meeting_start is not None:
        details = f"{copy.meeting} · {event.meeting_start.isoformat()} → {event.day.isoformat()}"
    elif period is None:
        details = f"{copy.period} · {copy.unknown_period}"
    else:
        if period.quarter is not None:
            label = copy.quarter.format(quarter=period.quarter, year=period.year)
            if period.annual:
                label += " " + copy.full_year.format(year=period.year)
        else:
            label = f"{period.month:02d}/{period.year}" if period.month else str(period.year)
        details = f"{copy.period} · {label}"
    return "\n".join((
        f"<b>{escape(title)}</b>", published, details, escape(explanation),
        f'<a href="{escape(event.url)}">{copy.source}</a>',
    ))


def _source_status(name: str, data: SourceData, copy: CalendarCopy) -> str:
    if data.updated_at is None:
        return f"{name} · {copy.unavailable}"
    stamp = data.updated_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    flags = [copy.stale] if data.stale else []
    if data.partial:
        flags.append(copy.partial)
    return " · ".join((name, *flags, f"{copy.updated} {stamp}"))


def _keyboard(origin: str, days: int, page: int, pages: int, language: str) -> InlineKeyboardMarkup:
    copy = CALENDAR_COPY[language]
    base = f"macro:{origin}"
    rows = [[
        InlineKeyboardButton(copy.seven, callback_data=f"{base}:7:0"),
        InlineKeyboardButton(copy.thirty, callback_data=f"{base}:30:0"),
    ]]
    if pages > 1:
        arrows = []
        if page > 0:
            arrows.append(InlineKeyboardButton("‹", callback_data=f"{base}:{days}:{page - 1}"))
        if page + 1 < pages:
            arrows.append(InlineKeyboardButton("›", callback_data=f"{base}:{days}:{page + 1}"))
        rows.append(arrows)
    rows.append([InlineKeyboardButton(COPY[language].back_button, callback_data=f"{base}:back")])
    return InlineKeyboardMarkup(rows)


def _screen(data: dict[str, SourceData], origin: str, days: int, page: int, language: str):
    copy = CALENDAR_COPY[language]
    events = upcoming([event for source in data.values() for event in source.releases], datetime.now(timezone.utc), days)
    pages = max(1, (len(events) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, pages - 1)
    period = copy.seven if days == 7 else copy.thirty
    pagination = f" · {page + 1}/{pages}" if pages > 1 else ""
    title = f"<b>{copy.title} · {period}{pagination}</b>"
    statuses = "\n".join(_source_status(name, data.get(name, SourceData()), copy) for name in SOURCES)
    selected = events[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    cards = [_event_card(event, language, copy) for event in selected]
    if any(event.kind == "fomc" for event in selected):
        cards.append(copy.tentative)
    return "\n\n".join((title, statuses, *(cards or [copy.empty]))), _keyboard(origin, days, page, pages, language)


async def economic_calendar_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None or not isinstance(query.data, str):
        return
    message = private_menu_message(query)
    user_data = context.user_data
    if message is None or user_data is None:
        await query.answer()
        return

    _, origin, action, *page_number = query.data.split(":")
    if action == "back":
        user_data.pop(CALENDAR_VIEW, None)
        if origin == "stocks":
            await stocks_callback(update, context, selection="menu:stocks")
        else:
            await market_callback(update, context, selection=f"market:{origin}")
        return

    await query.answer()
    end_calculator(context)
    language = await user_language(query.from_user, context)
    days, page = int(action), int(page_number[0])
    marker = object()
    user_data[CALENDAR_VIEW] = marker
    calendar = context.bot_data.get("macro_calendar")

    async def draw(data, *, force: bool = False):
        text, keyboard = _screen(data, origin, days, page, language)
        await render_menu(query, message, text, keyboard, force=force)

    if calendar is None:
        await draw({})
    elif (data := calendar.cached()) is not None:
        await draw(data)
    else:
        copy = CALENDAR_COPY[language]
        await render_menu(
            query, message, f"<b>{copy.title}</b>\n\n{copy.loading}", _keyboard(origin, days, page, 1, language),
        )

        async def draw_when_ready():
            data = await calendar.snapshot()
            if user_data.get(CALENDAR_VIEW) is marker:
                await draw(data, force=True)

        # Return the update slot before the external fetch so commands in this chat can run.
        context.application.create_task(draw_when_ready(), update=update)
