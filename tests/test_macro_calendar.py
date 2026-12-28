import asyncio
import unittest
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import httpx

from rvx_bot.macro_calendar import MacroCalendar, SourceData
from rvx_bot.macro_handlers import CalendarView, _event_card, _screen, _sources
from rvx_bot.macro_copy import CALENDAR_COPY
from rvx_bot.macro_sources import (
    BEA_SCHEDULE, BLS_ICS, BLS_MONTH, FED_CALENDAR, Period, Release, parse_bea, parse_bls_ics, parse_fed,
)


def ics(*entries):
    return "BEGIN:VCALENDAR\r\n" + "".join(f"BEGIN:VEVENT\r\n{e}\r\nEND:VEVENT\r\n" for e in entries) + "END:VCALENDAR\r\n"


def entry(uid, start, title="Consumer Price Index", sequence=1, status="CONFIRMED"):
    return f"UID:{uid}\r\nSEQUENCE:{sequence}\r\nDTSTART{start}\r\nSUMMARY:{title}\r\nSTATUS:{status}"


def month_html(month, year, day, title, period, time_label):
    return f'''<h1>{month} {year}</h1><table class="release-calendar">
    <tr><td class="other-month"><p class="day">30</p></td>
    <td><p class="day">{day}</p><p><strong>{title}<br></strong>{period}<br>{time_label}</p></td></tr></table>'''


def bea(year, *entries):
    rows = "".join(
        f'<tr><td class="scheduled-date"><div class="release-date">{day}</div><small>{clock}</small></td>'
        f'<td class="release-title">{title}</td><td><a href="/news/{year}/release">Release</a></td></tr>'
        for day, clock, title in entries
    )
    return f'<table id="release-schedule-table"><tr><th>Year {year}</th></tr>{rows}</table>'


def fed(year, *meetings, note=""):
    rows = "".join(
        f'<div class="fomc-meeting"><div class="fomc-meeting__month">{month}</div>'
        f'<div class="fomc-meeting__date">{days}</div><p>{annotation}</p></div>'
        for month, days, annotation in meetings
    )
    return f'<div class="panel"><div class="panel-heading">{year} FOMC Meetings</div>{rows}</div><p>{note}</p>'


class ParserTests(unittest.TestCase):
    def test_bls_uid_reschedule_and_cancellation_including_out_of_order_entries(self):
        old = entry("changed", ";TZID=US-Eastern:20270107T083000")
        moved = entry("changed", ";TZID=US-Eastern:20270109T083000", sequence=2)
        cancelled = "UID:cancelled\r\nSEQUENCE:2\r\nSTATUS:CANCELLED"
        prev = entry("cancelled", ";TZID=US-Eastern:20270115T100000", "Job Openings and Labor Turnover Survey")
        events, coverage = parse_bls_ics(ics(moved, old, cancelled, prev, moved))
        self.assertEqual(coverage, date(2027, 1, 15))
        self.assertEqual([(event.kind, event.day) for event in events], [("cpi", date(2027, 1, 9))])

    def test_us_kyiv_dst_mismatch_and_unknown_time(self):
        events, _ = parse_bls_ics(ics(
            entry("first", ";TZID=US-Eastern:20270309T083000", "Consumer Price Index"),
            entry("second", ";TZID=US-Eastern:20270316T083000", "Producer Price Index"),
            entry("third", ";TZID=US-Eastern:20270330T083000", "Employment Situation"),
            entry("no-time", ";VALUE=DATE:20270401", "Job Openings and Labor Turnover Survey"),
        ))
        for event, utc, kyiv in zip(events[:3], ("13:30", "12:30", "12:30"), ("15:30", "14:30", "15:30")):
            text = _event_card(event, "en", CALENDAR_COPY["en"])
            self.assertIn(f"{utc} UTC", text)
            self.assertIn(f"{kyiv} Kyiv", text)
        self.assertIsNone(events[-1].at)
        card = _event_card(events[-1], "en", CALENDAR_COPY["en"])
        self.assertIn("time not announced", card)
        self.assertNotIn("00:00", card)

    def test_bea_uses_release_year_and_keeps_previous_year_report_period(self):
        years, _, _ = parse_bea(bea(2027,
            ("January 28", "8:30 AM", "GDP (Advance Estimate), 4th Quarter and Year 2026"),
            ("February 25", "8:30 AM", "GDP (Second Estimate), 4th Quarter and Year 2026"),
            ("March 31", "", "GDP (Third Estimate), 4th Quarter and Year 2026"),
            ("January 28", "8:30 AM", "Personal Income and Outlays, December 2026"),
            ("January 29", "8:30 AM", "GDP (Third Estimate), 3rd Quarter 2026 — Cancelled"),
        ), BEA_SCHEDULE)
        advance, second, third, pce = years[2027]
        self.assertEqual([advance.kind, second.kind, third.kind, pce.kind], ["gdp1", "gdp2", "gdp3", "pce"])
        self.assertEqual(advance.day, date(2027, 1, 28))
        self.assertEqual(advance.period, Period(2026, quarter=4, annual=True))
        self.assertEqual(pce.period, Period(2026, month=12))
        self.assertIsNone(third.at)
        self.assertEqual(advance.url, "https://www.bea.gov/news/2027/release")

    def test_fed_strategy_exclusion_uses_official_revision_and_next_year_note(self):
        events, years = parse_fed(fed(2027,
            ("January", "26-27", ""), ("October", "26-27", ""),
            ("November", "16-17*", ""), ("December", "5-6", "Monetary Policy Strategy Meeting"),
            note="Note: A two-day meeting is scheduled for January 25-26, 2028.",
        ))
        self.assertEqual(years, {2027})
        self.assertEqual([e.day for e in events], [date(2027, 1, 27), date(2027, 11, 17), date(2028, 1, 26)])
        self.assertTrue(all(event.at is None for event in events))


class CalendarTests(unittest.IsolatedAsyncioTestCase):
    async def test_official_bea_handoff_and_bls_times_after_new_year(self):
        now = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
        next_link = '<a href="/news/schedule/next-year">2027 schedule</a>'
        january = month_html("January", 2027, 5, "Job Openings and Labor Turnover Survey", "November 2026", "10:00 AM")
        january = january.replace("</table>", (
            '<tr><td><p class="day">8</p><p><strong>Employment Situation</strong><br>December 2026<br>8:30 AM</p></td></tr>'
            '<tr><td><p class="day">13</p><p><strong>Consumer Price Index</strong><br>December 2026<br>8:30 AM</p></td></tr>'
            '<tr><td><p class="day">14</p><p><strong>Producer Price Index</strong><br>December 2026<br>8:30 AM</p></td></tr>'
            '</table>'
        ))
        upcoming_notice = True
        linked_year = 2027
        published = True

        def respond(request):
            url = str(request.url)
            if url == BEA_SCHEDULE:
                fragment = f"<p>See the {next_link} for upcoming releases.</p>" if upcoming_notice else next_link
                return httpx.Response(200, text=fragment)
            bodies = {
                BLS_ICS: ics(entry("year-end", ";TZID=US-Eastern:20261230T083000", "Real Earnings")),
                BLS_MONTH.format(year=2026, month=12): month_html("December", 2026, 24, "Real Earnings", "November 2026", "8:30 AM"),
                BLS_MONTH.format(year=2027, month=1): january,
                BEA_SCHEDULE + "/next-year": (
                    bea(linked_year, ("January 28", "8:30 AM", "Personal Income and Outlays, December 2026"))
                    if published else bea(linked_year)
                ),
                FED_CALENDAR: fed(2026, ("December", "8-9", "")) + fed(2027, ("January", "26-27", "")),
            }
            return httpx.Response(200, text=bodies[url])

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with patch("rvx_bot.macro_calendar._now", return_value=now):
                data = await MacroCalendar(client).snapshot()
                view = CalendarView("stocks", 1, now, data)
                empty, _ = _screen(view, 7, 0, "ru")
                self.assertIn(CALENDAR_COPY["ru"].empty, empty)
                self.assertNotIn(CALENDAR_COPY["ru"].warning, empty)
                self.assertFalse(data["BEA"].partial)
                self.assertEqual(data["BEA"].coverage, ((date(2026, 12, 28), date(2027, 1, 28)),))
                for language, labels in (
                    ("ru", ("5 января 2027", "17:00 Киев", "15:30 Киев", "ноябрь 2026")),
                    ("uk", ("5 січня 2027", "17:00 Київ", "15:30 Київ", "листопад 2026")),
                    ("en", ("January 5, 2027", "17:00 Kyiv", "15:30 Kyiv", "November 2026")),
                ):
                    page, _ = _screen(view, 30, 0, language)
                    for label in (*labels, "15:00 UTC", "13:30 UTC", "JOLTS", "NFP"):
                        self.assertIn(label, page)
                    self.assertNotIn("Europe/Kyiv", page)
                rest, _ = _screen(view, 30, 1, "ru")
                self.assertIn("13 января 2027", rest)
                self.assertIn("14 января 2027", rest)
                self.assertIn("CPI", rest)
                self.assertIn("PPI", rest)

                upcoming_notice = False
                generic = await MacroCalendar(client).snapshot()
                self.assertTrue(generic["BEA"].partial)
                self.assertEqual(generic["BEA"].coverage[0][0], date(2027, 1, 1))
                upcoming_notice = True
                linked_year = 2028
                wrong_year = await MacroCalendar(client).snapshot()
                self.assertIsNone(wrong_year["BEA"].updated_at)
                self.assertEqual(wrong_year["BEA"].issue, "format")
                linked_year, published = 2027, False
                empty_table = await MacroCalendar(client).snapshot()
                self.assertIsNone(empty_table["BEA"].updated_at)
                self.assertFalse(empty_table["BEA"].coverage)

    def test_day_grouping_and_source_details_keep_reports_separate(self):
        now = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)
        late = datetime(2027, 1, 5, 23, 30, tzinfo=timezone.utc)
        view = CalendarView("overview", 1, now, {
            "BLS": SourceData((
                Release("cpi", late.date(), late, BLS_ICS, Period(2026, month=11)),
                Release("ppi", late.date(), late, BLS_ICS, Period(2026, month=12)),
            ), now, coverage=((date(2027, 1, 1), date(2027, 1, 31)),)),
            "BEA": SourceData(partial=True, updated_at=now),
            "FOMC": SourceData(issue=429),
        })
        text, _ = _screen(view, 30, 0, "en")
        self.assertEqual(text.count("📅 January 6, 2027"), 1)
        self.assertIn("01:30 Kyiv · 23:30 UTC (January 5, 2027)", text)
        self.assertIn("Period: November 2026", text)
        self.assertIn("Period: December 2026", text)
        self.assertIn("Limited data — BEA, FOMC", text)
        self.assertNotIn("Last updated", text)
        details, markup = _sources(view, 30, 0, "en")
        for expected in ("January 1, 2027", "January 31, 2027", "Last updated", "partial coverage",
                         "request limit (HTTP 429)", BEA_SCHEDULE, FED_CALENDAR):
            self.assertIn(expected, details)
        self.assertEqual(markup.inline_keyboard[0][0].callback_data, "macro:overview:30:0")

    async def test_three_sources_share_ttl_and_fallback_at_new_year(self):
        now = datetime(2026, 12, 29, 13, tzinfo=timezone.utc)
        urls = Counter()

        def respond(request):
            url = str(request.url)
            urls[url] += 1
            bodies = {
                BLS_ICS: ics(entry("prior", ";TZID=US-Eastern:20261230T083000")),
                BLS_MONTH.format(year=2026, month=12): month_html("December", 2026, 30, "Consumer Price Index", "November 2026", "8:30 AM"),
                BLS_MONTH.format(year=2027, month=1): month_html("January", 2027, 5, "Employment Situation", "December 2026", "8:30 AM"),
                BEA_SCHEDULE: bea(2026, ("December 30", "8:30 AM", "Personal Income and Outlays, November 2026"))
                + '<a href="/news/schedule/next-year">2027 Schedule</a>',
                BEA_SCHEDULE + "/next-year": bea(2027, ("January 28", "8:30 AM", "GDP (Advance Estimate), 4th Quarter 2026")),
                FED_CALENDAR: fed(2026, ("December", "8-9", "")) + fed(2027, ("January", "26-27", "")),
            }
            return httpx.Response(200, text=bodies[url])

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with patch("rvx_bot.macro_calendar._now", side_effect=lambda: now):
                calendar = MacroCalendar(client)
                results = await asyncio.gather(*(calendar.snapshot() for _ in range(5)))
                self.assertTrue(all(result == results[0] for result in results))
                result = results[0]
                self.assertTrue(all(not data.partial and not data.stale for data in result.values()))
                self.assertEqual([e.period.month for e in result["BLS"].releases], [11, 12])
                self.assertEqual([e.kind for e in result["BEA"].releases], ["pce", "gdp1"])
                self.assertEqual(len(urls), 6)
                self.assertTrue(all(count == 1 for count in urls.values()))
                now += timedelta(hours=11, minutes=59)
                self.assertEqual(calendar.cached(), result)
                self.assertEqual(await calendar.snapshot(), result)
                self.assertTrue(all(count == 1 for count in urls.values()))
                now += timedelta(minutes=1)
                self.assertIsNone(calendar.cached())
                await calendar.snapshot()
                self.assertTrue(all(count == 2 for count in urls.values()))

    async def test_bls_timeout_does_not_hide_successful_sources(self):
        now = datetime(2027, 2, 1, 12, tzinfo=timezone.utc)

        def respond(request):
            if request.url.host == "www.bls.gov":
                raise httpx.ReadTimeout("fixture timeout", request=request)
            if str(request.url) == BEA_SCHEDULE:
                return httpx.Response(200, text=bea(2027, ("February 25", "8:30 AM", "GDP (Second Estimate), 4th Quarter 2026")))
            return httpx.Response(200, text=fed(2027, ("March", "16-17", "")))

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with patch("rvx_bot.macro_calendar._now", return_value=now):
                data = await MacroCalendar(client).snapshot()
        self.assertIsNone(data["BLS"].updated_at)
        self.assertFalse(data["BLS"].releases)
        self.assertTrue(data["BEA"].releases)
        self.assertEqual(data["FOMC"].updated_at, now)

    async def test_partial_failures_preserve_only_last_success_and_recover(self):
        now = datetime(2027, 3, 1, 12, tzinfo=timezone.utc)
        errors = True
        urls = Counter()

        def respond(request):
            url = str(request.url)
            urls[url] += 1
            if url == BLS_ICS:
                return httpx.Response(403)
            if url.startswith("https://www.bls.gov/"):
                month = "March" if "03_sched" in url else "April"
                return httpx.Response(200, text=month_html(month, 2027, 2, "Consumer Price Index", "February 2027", "8:30 AM"))
            if url == BEA_SCHEDULE:
                if errors:
                    return httpx.Response(429, headers={"Retry-After": "900"})
                return httpx.Response(200, text=bea(2027, ("March 2", "", "Personal Income and Outlays, January 2027")))
            if errors and urls[url] > 1:
                return httpx.Response(503)
            return httpx.Response(200, text=fed(2027, ("March", "16-17", "")))

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            with patch("rvx_bot.macro_calendar._now", side_effect=lambda: now):
                calendar = MacroCalendar(client)
                first = await calendar.snapshot()
                self.assertTrue(first["BLS"].releases)
                self.assertIsNone(first["BEA"].updated_at)
                self.assertTrue(first["FOMC"].releases)
                now += timedelta(minutes=11)
                await calendar.snapshot()
                self.assertEqual(urls[BEA_SCHEDULE], 1)
                now += timedelta(hours=12)
                errors_before = await calendar.snapshot()
                self.assertTrue(errors_before["FOMC"].stale)
                self.assertEqual(errors_before["FOMC"].updated_at, first["FOMC"].updated_at)
                self.assertEqual(errors_before["FOMC"].releases, first["FOMC"].releases)
                errors = False
                now += timedelta(minutes=15)
                recovered = await calendar.snapshot()
                self.assertIsNotNone(recovered["BEA"].updated_at)
                self.assertFalse(recovered["FOMC"].stale)
