import asyncio
import logging
from datetime import datetime, timedelta, timezone

from telegram import Bot, LinkPreviewOptions
from telegram.constants import ParseMode
from telegram.error import BadRequest, NetworkError, TelegramError

from .language_store import LanguageStore
from .locales import DEFAULT_LANGUAGE
from .macro_alert_copy import MACRO_ALERT_COPY
from .macro_alert_store import MacroAlertStore
from .macro_calendar import ALERT_VERIFY_TTL, CACHE_TTL, MacroCalendar, SourceData
from .macro_copy import CALENDAR_COPY
from .macro_handlers import _date_label, _event_card, _event_day
from .macro_sources import Release


logger = logging.getLogger("rvx_bot")
CHECK_INTERVAL = 300
MIN_LEAD = timedelta(minutes=50)
MAX_LEAD = timedelta(hours=1)
SEND_TIMEOUT = 12
CATEGORIES_BY_SOURCE = {"BLS": {"cpi", "ppi", "jobs", "jolts"}, "BEA": {"gdp", "pce"}, "FOMC": {"fomc"}}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _category(event: Release) -> str:
    return "gdp" if event.kind in {"gdp1", "gdp2", "gdp3"} else event.kind


def _event_id(event: Release) -> str | None:
    # Periods survive publisher reschedules and the switch between BLS ICS and HTML.
    # The current FOMC calendar publishes no time or stable identifier for future decisions.
    period = event.period
    if period is None:
        return None
    if period.quarter is not None:
        return f"{event.kind}:{period.year}:Q{period.quarter}"
    if period.month is not None:
        return f"{event.kind}:{period.year}:{period.month:02d}"
    return None


def _eligible(source: SourceData, now: datetime, age: timedelta) -> bool:
    return (
        not source.stale and not source.partial and source.issue is None
        and source.updated_at is not None and timedelta(0) <= now - source.updated_at < age
    )


def _due(event: Release, now: datetime) -> bool:
    return event.at is not None and event.at.tzinfo is not None and MIN_LEAD <= event.at - now <= MAX_LEAD


class MacroAlertMonitor:
    def __init__(self, store: MacroAlertStore, languages: LanguageStore, calendar: MacroCalendar, bot: Bot) -> None:
        self.store = store
        self.languages = languages
        self.calendar = calendar
        self.bot = bot

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            next_check = loop.time() + CHECK_INTERVAL
            try:
                await self.check_once()
            except Exception as error:
                logger.error("Macro alert check failed (%s)", type(error).__name__)
            await asyncio.sleep(max(0, next_check - loop.time()))

    async def check_once(self) -> None:
        categories = await asyncio.to_thread(self.store.active_categories)
        if not categories:
            return
        subscribed_sources = {name for name, kinds in CATEGORIES_BY_SOURCE.items() if kinds & categories}
        snapshots = await self.calendar.snapshot(sources=subscribed_sources)
        now = _now()
        watched_sources = set()
        for name, source in snapshots.items():
            if not _eligible(source, now, CACHE_TTL):
                continue
            for event in source.releases:
                category = _category(event)
                if category not in categories or not _due(event, now):
                    continue
                event_id = _event_id(event)
                if event_id and await asyncio.to_thread(self.store.recipients, category, event_id):
                    watched_sources.add(name)
                    break
        if not watched_sources:
            return

        snapshots = await self.calendar.snapshot(sources=watched_sources, verify=watched_sources)
        now = _now()
        for name in sorted(watched_sources):
            source = snapshots[name]
            if not _eligible(source, now, ALERT_VERIFY_TTL):
                continue
            for event in source.releases:
                category = _category(event)
                if category not in categories or not _due(event, now):
                    continue
                event_id = _event_id(event)
                if event_id is None:
                    continue
                recipients = await asyncio.to_thread(self.store.recipients, category, event_id)
                for user_id, fallback_language in recipients:
                    await self._deliver(user_id, fallback_language, category, event_id, event, source)

    async def _deliver(
        self, user_id: int, fallback_language: str, category: str, event_id: str, event: Release, source: SourceData,
    ) -> None:
        language = await asyncio.to_thread(self.languages.get, user_id) or fallback_language
        if language not in MACRO_ALERT_COPY:
            language = DEFAULT_LANGUAGE
        day = _date_label(_event_day(event)[0], language)
        card = _event_card(event, language, CALENDAR_COPY[language])
        text = f"<b>{MACRO_ALERT_COPY[language].notification}</b>\n\n📅 {day}\n\n{card}"
        now = _now()
        if not _due(event, now) or not _eligible(source, now, ALERT_VERIFY_TTL):
            return
        # Claim before Telegram I/O. An interruption or ambiguous send cannot be retried safely.
        if not await asyncio.to_thread(self.store.claim, user_id, category, event_id):
            return
        now = _now()
        if not _due(event, now) or not _eligible(source, now, ALERT_VERIFY_TTL):
            await asyncio.to_thread(self.store.finish, user_id, event_id, "failed")
            return
        try:
            await asyncio.wait_for(self.bot.send_message(
                chat_id=user_id, text=text, parse_mode=ParseMode.HTML,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            ), timeout=SEND_TIMEOUT)
        except BadRequest as error:
            status = "failed"
            logger.warning("Macro alert delivery rejected (%s)", type(error).__name__)
        except (asyncio.TimeoutError, NetworkError) as error:
            status = "unknown"
            logger.warning("Macro alert delivery unknown (%s)", type(error).__name__)
        except TelegramError as error:
            status = "failed"
            logger.warning("Macro alert delivery rejected (%s)", type(error).__name__)
        else:
            status = "sent"
        await asyncio.to_thread(self.store.finish, user_id, event_id, status)
