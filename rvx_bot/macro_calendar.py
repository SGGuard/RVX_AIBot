import asyncio
import logging
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import httpx

from .macro_sources import (
    BEA_SCHEDULE, BLS_ICS, BLS_MONTH, EASTERN, FED_CALENDAR, Release, horizon,
    parse_bea, parse_bls_ics, parse_bls_month, parse_fed,
)


logger = logging.getLogger("rvx_bot")
CACHE_TTL = timedelta(hours=12)
ALERT_VERIFY_TTL = timedelta(minutes=5)
FAILURE_TTL = timedelta(minutes=10)
REQUEST_TIMEOUT = 5
SOURCES = ("BLS", "BEA", "FOMC")
DateRange = tuple[date, date]
Issue = str | int


@dataclass(frozen=True)
class SourceData:
    releases: tuple[Release, ...] = ()
    updated_at: datetime | None = None
    partial: bool = False
    stale: bool = False
    coverage: tuple[DateRange, ...] = ()
    issue: Issue | None = None


@dataclass(frozen=True)
class SourceRead:
    events: list[Release]
    coverage: list[DateRange]
    issue: Issue | None = None


def _reason(error: Exception) -> Issue:
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code
    if isinstance(error, (httpx.TimeoutException, asyncio.TimeoutError)):
        return "timeout"
    return "network" if isinstance(error, httpx.RequestError) else "format"


def _combine_ranges(ranges: list[DateRange], start: date, end: date) -> tuple[DateRange, ...]:
    combined: list[DateRange] = []
    for first, last in sorted(ranges):
        first, last = max(start, first), min(end, last)
        if first > last:
            continue
        if combined and first <= combined[-1][1] + timedelta(days=1):
            prior, through = combined[-1]
            combined[-1] = (prior, max(through, last))
        else:
            combined.append((first, last))
    return tuple(combined)


def _year_ranges(years) -> list[DateRange]:
    return [(date(year, 1, 1), date(year, 12, 31)) for year in years]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def upcoming(releases: list[Release], now: datetime, days: int) -> list[Release]:
    end = now + timedelta(days=days)
    first_day, last_day = now.astimezone(EASTERN).date(), end.astimezone(EASTERN).date()
    active = [
        event for event in releases
        if (now <= event.at <= end if event.at is not None else first_day <= event.day <= last_day)
    ]
    return sorted(active, key=lambda event: (
        event.day, event.at is None, event.at.astimezone(timezone.utc) if event.at is not None else now, event.kind,
    ))


def _months(start: date, end: date) -> list[tuple[int, int]]:
    count = (end.year - start.year) * 12 + end.month - start.month + 1
    return [divmod(start.year * 12 + start.month - 1 + offset, 12) for offset in range(count)]


def _deduplicate(events: list[Release]) -> tuple[Release, ...]:
    unique = {}
    for event in events:
        key = (event.kind, event.period or event.day)
        unique[key] = event
    return tuple(unique.values())


class MacroCalendar:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self._data: dict[str, SourceData] = {}
        self._until: dict[str, datetime] = {}
        self._lock = asyncio.Lock()

    def cached(self) -> dict[str, SourceData] | None:
        now = _now()
        if all(name in self._until and now < self._until[name] for name in SOURCES):
            return self._data.copy()
        return None

    async def snapshot(
        self, *, sources: set[str] | None = None, verify: set[str] | None = None,
    ) -> dict[str, SourceData]:
        async with self._lock:
            now = _now()
            today = now.astimezone(EASTERN).date()
            readers = {"BLS": self._bls, "BEA": self._bea, "FOMC": self._fed}
            selected = [name for name in SOURCES if sources is None or name in sources]
            await asyncio.gather(*(
                self._refresh(name, readers[name], today) for name in selected
                if name not in self._until or now >= self._until[name]
                or (verify is not None and name in verify and self._needs_verification(name, now))
            ))
            return {name: self._data[name] for name in selected}

    def _needs_verification(self, name: str, now: datetime) -> bool:
        data = self._data[name]
        return (
            data.updated_at is not None and not data.stale and not data.partial
            and now - data.updated_at >= ALERT_VERIFY_TTL
        )

    async def _refresh(self, name, read, today: date) -> None:
        try:
            result = await read(today, horizon(today))
        except (httpx.HTTPError, asyncio.TimeoutError, ValueError, RecursionError) as error:
            status = _reason(error)
            logger.warning("Economic calendar source=%s unavailable (%s)", name, status)
            old = self._data.get(name, SourceData())
            self._data[name] = replace(old, stale=old.updated_at is not None, issue=status)
            delay = FAILURE_TTL
            if status == 429:
                retry_after = error.response.headers.get("Retry-After", "")
                if retry_after.isascii() and retry_after.isdecimal() and len(retry_after) <= 7:
                    delay = max(delay, timedelta(seconds=int(retry_after)))
                else:
                    try:
                        retry_at = parsedate_to_datetime(retry_after)
                        if retry_at.tzinfo is not None:
                            delay = max(delay, retry_at - _now())
                    except (TypeError, ValueError, OverflowError):
                        pass
        else:
            end = horizon(today)
            events = [event for event in result.events if today <= event.day <= end]
            coverage = _combine_ranges(result.coverage, today, end)
            partial = coverage != ((today, end),) or result.issue is not None
            self._data[name] = SourceData(
                _deduplicate(events), _now(), partial=partial, coverage=coverage, issue=result.issue,
            )
            delay = CACHE_TTL
        self._until[name] = _now() + delay

    async def _get(self, url: str) -> str:
        response = await asyncio.wait_for(self.client.get(url), REQUEST_TIMEOUT)
        response.raise_for_status()
        return response.text

    async def _bls(self, today: date, end: date) -> SourceRead:
        primary_error = None
        try:
            primary, coverage = await asyncio.to_thread(parse_bls_ics, await self._get(BLS_ICS))
        except (httpx.HTTPError, asyncio.TimeoutError, ValueError) as error:
            if _reason(error) == 429:
                raise
            primary_error = error
            primary, coverage = [], None

        events = [event for event in primary if today <= event.day <= end]
        by_date = {(event.kind, event.day): event for event in events}
        ranges = [(today, coverage)] if coverage is not None and today <= coverage else []
        html_error = None
        for year, index in _months(today, end):
            month = index + 1
            first = date(year, month, 1)
            following = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
            last = following - timedelta(days=1)
            has_gap = coverage is None or coverage < min(end, last)
            needs_period = any(event.day.year == year and event.day.month == month and event.period is None for event in events)
            if not has_gap and not needs_period:
                continue
            try:
                html = await self._get(BLS_MONTH.format(year=year, month=month))
                supplemental = await asyncio.to_thread(parse_bls_month, html, year, month)
            except (httpx.HTTPError, asyncio.TimeoutError, ValueError, RecursionError) as error:
                html_error = error
                if _reason(error) == 429:
                    break
            else:
                ranges.append((first, last))
                for event in supplemental:
                    key = (event.kind, event.day)
                    if key in by_date:
                        by_date[key] = replace(by_date[key], period=by_date[key].period or event.period)
                    elif coverage is None or event.day > coverage:
                        by_date[key] = event
        if not ranges:
            raise html_error or primary_error or ValueError("No usable BLS calendar")
        current = [event for event in by_date.values() if today <= event.day <= end]
        issue = _reason(html_error) if html_error is not None else None
        return SourceRead(current, ranges, issue or ("period" if any(event.period is None for event in current) else None))

    async def _bea(self, today: date, end: date) -> SourceRead:
        years, links, handoff = await asyncio.to_thread(parse_bea, await self._get(BEA_SCHEDULE), BEA_SCHEDULE)
        wanted = set(range(today.year, end.year + 1))
        page_error = None
        for year in sorted(wanted - years.keys()):
            link = links.get(year)
            if link is None or link == BEA_SCHEDULE:
                continue
            try:
                found, _, _ = await asyncio.to_thread(parse_bea, await self._get(link), link)
            except (httpx.HTTPError, asyncio.TimeoutError, ValueError, RecursionError) as error:
                page_error = error
                if _reason(error) == 429:
                    break
            else:
                if year in found:
                    years[year] = found[year]
                else:
                    page_error = ValueError("BEA schedule year does not match the link")

        if not wanted.intersection(years):
            raise page_error or ValueError("No BEA schedule for requested years")
        ranges = _year_ranges(wanted.intersection(years))
        if handoff == today.year + 1 and handoff in years and today.year not in years:
            # The primary page explicitly points all upcoming releases to the verified next-year table.
            ranges.append((today, date(today.year, 12, 31)))
        events = [event for year in sorted(wanted) for event in years.get(year, [])]
        return SourceRead(events, ranges, _reason(page_error) if page_error is not None else None)

    async def _fed(self, today: date, end: date) -> SourceRead:
        events, years = await asyncio.to_thread(parse_fed, await self._get(FED_CALENDAR))
        wanted = set(range(today.year, end.year + 1))
        if not wanted.intersection(years.union(event.day.year for event in events)):
            raise ValueError("No FOMC calendar for requested years")
        ranges = _year_ranges(wanted.intersection(years))
        ranges.extend((event.day, event.day) for event in events if event.day.year not in years)
        return SourceRead(events, ranges)
