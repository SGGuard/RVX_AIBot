from dataclasses import dataclass
from datetime import date, datetime, timezone
from html import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from .handlers import end_calculator, private_menu_message, render_menu, user_language
from .locales import COPY
from .macro_alert_copy import MACRO_ALERT_COPY
from .macro_calendar import SOURCES, Issue, SourceData, upcoming
from .macro_copy import CALENDAR_COPY, DATE_MONTHS, EVENT_COPY, PERIOD_MONTHS, SOURCE_ISSUES, CalendarCopy
from .macro_sources import BEA_SCHEDULE, FED_CALENDAR, KYIV, Release
from .market_handlers import market_callback
from .stock_handlers import stocks_callback


CALENDAR_PATTERN = r"^macro:(?:overview|gainers|losers|stocks):(?:(?:info:)?(?:7|30):[0-9]{1,2}|open|back)$"
PAGE_SIZE = 2
CALENDAR_VIEW = "macro_view"
SOURCE_URLS = {"BLS": "https://www.bls.gov/schedule/", "BEA": BEA_SCHEDULE, "FOMC": FED_CALENDAR}


@dataclass
class CalendarView:
    origin: str
    message_id: int
    opened_at: datetime
    data: dict[str, SourceData] | None = None


def _date_label(day: date, language: str) -> str:
    month = DATE_MONTHS[language][day.month - 1]
    return f"{month} {day.day}, {day.year}" if language == "en" else f"{day.day} {month} {day.year}"


def _event_day(event: Release) -> tuple[date, bool]:
    if event.at is None:
        return event.day, False
    return event.at.astimezone(KYIV).date(), True


def _event_card(event: Release, language: str, copy: CalendarCopy) -> str:
    title, explanation = EVENT_COPY[language][event.kind]
    if event.at is None:
        published = f"{copy.unknown_time} · {copy.new_york}"
    else:
        utc = event.at.astimezone(timezone.utc)
        kyiv = event.at.astimezone(KYIV)
        utc_day = f" ({_date_label(utc.date(), language)})" if utc.date() != kyiv.date() else ""
        published = f"{kyiv:%H:%M} {copy.kyiv} · {utc:%H:%M} UTC{utc_day}"
    period = event.period
    if event.meeting_start is not None:
        details = f"{copy.meeting}: {_date_label(event.meeting_start, language)} → {_date_label(event.day, language)}"
    elif period is None:
        details = f"{copy.period}: {copy.unknown_period}"
    else:
        if period.quarter is not None:
            label = copy.quarter.format(quarter=period.quarter, year=period.year)
            if period.annual:
                label += " " + copy.full_year.format(year=period.year)
        elif period.month is not None:
            label = f"{PERIOD_MONTHS[language][period.month - 1]} {period.year}"
        else:
            label = str(period.year)
        details = f"{copy.period}: {label}"
    return "\n".join((
        published, f"<b>{escape(title)}</b>", details, f'<a href="{escape(event.url)}">{copy.source}</a>',
        escape(explanation),
    ))


def _source_issue(issue: Issue, language: str) -> str:
    reasons = SOURCE_ISSUES[language]
    if isinstance(issue, str):
        return reasons[issue]
    key = {403: "blocked", 429: "limit"}.get(issue, "server" if issue >= 500 else None)
    return f"{reasons[key]} (HTTP {issue})" if key else f"HTTP {issue}"


def _source_card(name: str, data: SourceData, language: str) -> str:
    copy = CALENDAR_COPY[language]
    flags = []
    if data.updated_at is None:
        flags.append(copy.unavailable)
        updated = "—"
    else:
        last = data.updated_at.astimezone(timezone.utc)
        updated = f"{_date_label(last.date(), language)} · {last:%H:%M} UTC"
    if data.stale:
        flags.append(copy.stale)
    if data.partial:
        flags.append(copy.partial)
    ranges = ", ".join(
        _date_label(start, language) if start == end else f"{_date_label(start, language)} — {_date_label(end, language)}"
        for start, end in data.coverage
    )
    lines = [
        f"<b>{name}</b>" + (" · " + ", ".join(flags) if flags else ""),
        f"{copy.updated}: {updated}",
        f"{copy.coverage}: {ranges or '—'}",
    ]
    if (issue := data.issue or ("gap" if data.partial else None)) is not None:
        lines.append(f"{copy.error}: {_source_issue(issue, language)}")
    lines.append(f'<a href="{SOURCE_URLS[name]}">{copy.source}</a>')
    return "\n".join(lines)


def _sources(view: CalendarView, days: int, page: int, language: str):
    copy = CALENDAR_COPY[language]
    data = view.data or {}
    text = "\n\n".join((f"<b>{copy.sources}</b>", *(
        _source_card(name, data.get(name, SourceData()), language) for name in SOURCES
    )))
    back = InlineKeyboardButton(COPY[language].back_button, callback_data=f"macro:{view.origin}:{days}:{page}")
    return text, InlineKeyboardMarkup([[back]])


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
    rows.append([
        InlineKeyboardButton(copy.sources, callback_data=f"{base}:info:{days}:{page}"),
        InlineKeyboardButton(MACRO_ALERT_COPY[language].button, callback_data=f"macroalert:{origin}:{days}:{page}:open"),
    ])
    rows.append([InlineKeyboardButton(COPY[language].back_button, callback_data=f"{base}:back")])
    return InlineKeyboardMarkup(rows)


def _screen(view: CalendarView, days: int, page: int, language: str):
    copy = CALENDAR_COPY[language]
    data = view.data or {}
    events = upcoming([event for source in data.values() for event in source.releases], view.opened_at, days)
    pages = max(1, (len(events) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(page, pages - 1)
    period = copy.seven if days == 7 else copy.thirty
    pagination = f" · {page + 1}/{pages}" if pages > 1 else ""
    title = f"<b>{copy.title} · {period}{pagination}</b>"
    limited = [name for name in SOURCES if (source := data.get(name, SourceData())).updated_at is None or source.stale or source.partial]
    blocks = [title]
    if limited:
        blocks.append(f"{copy.warning} — {', '.join(limited)}")
    selected = events[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
    last_day = None
    for event in selected:
        day = _event_day(event)
        card = _event_card(event, language, copy)
        if day != last_day:
            card = f"<b>📅 {_date_label(day[0], language)}</b>\n\n{card}"
            last_day = day
        blocks.append(card)
    if not selected:
        blocks.append(copy.empty)
    if any(event.kind == "fomc" for event in selected):
        blocks.append(copy.tentative)
    return "\n\n".join(blocks), _keyboard(view.origin, days, page, pages, language)


async def economic_calendar_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None or not isinstance(query.data, str):
        return
    message = private_menu_message(query)
    user_data = context.user_data
    if message is None or user_data is None:
        await query.answer()
        return

    _, origin, action, *values = query.data.split(":")
    if action == "back":
        user_data.pop(CALENDAR_VIEW, None)
        if origin == "stocks":
            await stocks_callback(update, context, selection="menu:stocks")
        else:
            await market_callback(update, context, selection=f"market:{origin}", cache_only=True)
        return

    await query.answer()
    end_calculator(context)
    language = await user_language(query.from_user, context)
    if action == "open":
        days, page = 7, 0
    elif action == "info":
        days, page = map(int, values)
    else:
        days, page = int(action), int(values[0])
    renderer = _sources if action == "info" else _screen
    view = user_data.get(CALENDAR_VIEW)
    same_view = view is not None and view.origin == origin and view.message_id == message.message_id
    if action != "open" and same_view:
        if view.data is not None:
            text, keyboard = renderer(view, days, page, language)
            await render_menu(query, message, text, keyboard)
        return

    view = CalendarView(origin, message.message_id, datetime.now(timezone.utc))
    user_data[CALENDAR_VIEW] = view
    calendar = context.bot_data.get("macro_calendar")
    view.data = calendar.cached() if calendar is not None else {}
    if view.data is None and action != "open":
        view.data = {}  # A pre-restart pagination button cannot start a refresh.
    if view.data is not None:
        text, keyboard = renderer(view, days, page, language)
        await render_menu(query, message, text, keyboard)
        return

    copy = CALENDAR_COPY[language]
    back = InlineKeyboardButton(COPY[language].back_button, callback_data=f"macro:{origin}:back")
    await render_menu(query, message, f"<b>{copy.title}</b>\n\n{copy.loading}", InlineKeyboardMarkup([[back]]))

    async def draw_when_ready():
        view.data = await calendar.snapshot()
        if user_data.get(CALENDAR_VIEW) is view:
            text, keyboard = renderer(view, days, page, language)
            await render_menu(query, message, text, keyboard, force=True)

    # Keep this message's data and time window stable while navigating.
    context.application.create_task(draw_when_ready(), update=update)
