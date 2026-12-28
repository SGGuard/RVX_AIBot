import asyncio
import sqlite3
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

import httpx
from telegram.error import Forbidden, TimedOut

from rvx_bot.language_store import LanguageStore
from rvx_bot.macro_alerts import MacroAlertMonitor
from rvx_bot.macro_alert_store import MacroAlertStore
from rvx_bot.macro_calendar import MacroCalendar, SourceRead
from rvx_bot.macro_sources import EASTERN, Period, Release, horizon


NOW = datetime(2027, 3, 16, 11, 30, tzinfo=timezone.utc)
URL = "https://www.bls.gov/schedule/news_release/cpi.htm"


def event(kind="cpi", at=NOW + timedelta(hours=1), period=Period(2027, month=2)):
    day = (at or NOW).astimezone(EASTERN).date()
    return Release(kind, day, at, URL, period)


def reading(*events, issue=None):
    today = NOW.astimezone(EASTERN).date()
    return SourceRead(list(events), [(today, horizon(today))], issue)


class StoreTests(unittest.IsolatedAsyncioTestCase):
    async def test_opt_in_isolation_and_one_atomic_claim_across_restarts(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "languages.db"
            languages = LanguageStore(path)
            languages.initialize()
            languages.set(17, "uk")
            store = MacroAlertStore(path)
            store.initialize()
            self.assertFalse(store.active_categories())
            self.assertFalse(store.subscriptions(17))
            self.assertFalse(store.claim(17, "cpi", "cpi:2027:02"))
            for _ in range(2):
                store.set_subscription(17, "cpi", True, "ru")
            store.set_subscription(18, "ppi", True, "en")
            self.assertEqual(store.subscriptions(17), {"cpi"})
            self.assertEqual(store.subscriptions(18), {"ppi"})
            other = MacroAlertStore(path)
            other.initialize()
            claims = await asyncio.gather(*(
                asyncio.to_thread(instance.claim, 17, "cpi", "cpi:2027:02")
                for instance in (store, other, store, other)
            ))
            self.assertEqual(sum(claims), 1)
            self.assertEqual(other.recipients("cpi", "cpi:2027:02"), [])
            self.assertFalse(other.claim(18, "cpi", "cpi:2027:02"))
            store.finish(17, "cpi:2027:02", "sent")
            store.disable_all(17)
            store.set_subscription(17, "cpi", True, "en")
            self.assertFalse(other.claim(17, "cpi", "cpi:2027:02"))
            self.assertTrue(other.claim(17, "cpi", "cpi:2027:03"))
            store.set_subscription(18, "ppi", False, "en")
            self.assertEqual(other.subscriptions(18), set())
            self.assertEqual(languages.get(17), "uk")


class MonitorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "languages.db"
        self.languages = LanguageStore(self.path)
        self.languages.initialize()
        self.store = MacroAlertStore(self.path)
        self.store.initialize()
        self.now = NOW
        for target in ("rvx_bot.macro_alerts._now", "rvx_bot.macro_calendar._now"):
            clock = patch(target, side_effect=lambda: self.now)
            clock.start()
            self.addCleanup(clock.stop)
        self.client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda _: self.fail("Calendar source readers should be controlled by the test"),
        ))
        self.addAsyncCleanup(self.client.aclose)
        self.calendar = MacroCalendar(self.client)
        self.read_bls = AsyncMock(return_value=reading(event()))
        self.read_bea = AsyncMock(return_value=reading())
        self.read_fed = AsyncMock(return_value=reading())
        self.calendar._bls = self.read_bls
        self.calendar._bea = self.read_bea
        self.calendar._fed = self.read_fed
        self.bot = AsyncMock()
        self.monitor = MacroAlertMonitor(self.store, self.languages, self.calendar, self.bot)

    def _status(self):
        with closing(sqlite3.connect(self.path)) as connection:
            return dict(connection.execute("SELECT user_id, status FROM macro_deliveries"))

    async def test_no_source_requests_without_opt_in(self):
        await self.monitor.check_once()
        for reader in (self.read_bls, self.read_bea, self.read_fed):
            reader.assert_not_awaited()
        self.bot.send_message.assert_not_awaited()

    async def test_one_shared_revalidation_and_localized_separate_releases_on_same_day(self):
        self.store.set_subscription(21, "cpi", True, "en")
        self.store.set_subscription(22, "cpi", True, "ru")
        self.store.set_subscription(23, "ppi", True, "en")
        self.languages.set(21, "uk")
        self.read_bls.return_value = reading(event(), event("ppi"))
        self.now -= timedelta(minutes=15)
        await self.calendar.snapshot()  # Cached schedule was fetched before the delivery window.
        self.now = NOW
        await asyncio.gather(self.monitor.check_once(), self.monitor.check_once())
        await self.monitor.check_once()
        self.assertEqual(self.read_bls.await_count, 2)
        self.assertEqual(self.read_bea.await_count, 1)
        self.assertEqual(self.read_fed.await_count, 1)
        delivered = {call.kwargs["chat_id"]: call.kwargs["text"] for call in self.bot.send_message.await_args_list}
        self.assertEqual(self.bot.send_message.await_count, 3)
        for user, words in (
            (21, ("Незабаром", "Київ", "лютий 2027", "Офіційне джерело", "16 березня 2027")),
            (22, ("Скоро", "Киев", "февраль 2027", "Официальный источник", "16 марта 2027")),
            (23, ("coming up", "Kyiv", "February 2027", "Official source", "March 16, 2027", "PPI")),
        ):
            for word in (*words, "12:30 UTC", "14:30", URL):
                self.assertIn(word, delivered[user])
        self.assertEqual(self._status(), {21: "sent", 22: "sent", 23: "sent"})

    async def test_reschedule_uses_latest_time_and_cancellation_does_not_send(self):
        self.store.set_subscription(21, "cpi", True, "en")
        self.store.set_subscription(22, "ppi", True, "en")
        self.read_bls.side_effect = [
            reading(event(), event("ppi")),
            reading(event(at=NOW + timedelta(hours=3))),
            reading(event(at=NOW + timedelta(hours=3))),
        ]
        self.now -= timedelta(minutes=15)
        await self.calendar.snapshot()
        self.now = NOW
        await self.monitor.check_once()
        self.bot.send_message.assert_not_awaited()
        self.now += timedelta(hours=2)
        await self.monitor.check_once()
        self.bot.send_message.assert_awaited_once()
        result = self.bot.send_message.await_args.kwargs
        self.assertEqual(result["chat_id"], 21)
        self.assertIn("14:30 UTC", result["text"])
        self.assertEqual(self._status(), {21: "sent"})

    async def test_does_not_use_expired_missing_time_or_missing_period(self):
        self.store.set_subscription(21, "cpi", True, "en")
        self.store.set_subscription(22, "jobs", True, "en")
        self.store.set_subscription(23, "ppi", True, "en")
        self.store.set_subscription(24, "fomc", True, "en")
        self.read_bls.return_value = reading(
            event(at=NOW - timedelta(seconds=1)),
            event("jobs", at=None),
            event("ppi", period=None),
        )
        self.read_fed.return_value = reading(event("fomc", at=None, period=None))
        await self.monitor.check_once()
        self.bot.send_message.assert_not_awaited()
        self.assertEqual(self.read_bls.await_count, 1)

    async def test_failed_or_incomplete_refresh_cannot_authorize_a_notification(self):
        self.store.set_subscription(21, "cpi", True, "en")
        self.read_bls.side_effect = [
            reading(event()), httpx.ReadTimeout("official feed unavailable"), reading(event(), issue="gap"),
        ]
        self.now -= timedelta(minutes=15)
        await self.calendar.snapshot()
        self.now = NOW
        await self.monitor.check_once()
        self.assertTrue((await self.calendar.snapshot(sources={"BLS"}))["BLS"].stale)
        self.now += timedelta(minutes=10)
        await self.monitor.check_once()
        self.assertTrue((await self.calendar.snapshot(sources={"BLS"}))["BLS"].partial)
        self.bot.send_message.assert_not_awaited()

    async def test_telegram_timeout_and_rejection_do_not_retry_or_block_other_recipients(self):
        for user_id in (21, 22, 23):
            self.store.set_subscription(user_id, "cpi", True, "en")
        async def send(**kwargs):
            if kwargs["chat_id"] == 21:
                raise TimedOut()
            if kwargs["chat_id"] == 22:
                raise Forbidden("recipient unavailable")
        self.bot.send_message.side_effect = send
        await self.monitor.check_once()
        self.assertEqual(self._status(), {21: "unknown", 22: "failed", 23: "sent"})

        # Reopen the same database in a new monitor and shift the release. Its semantic ID stays the same.
        other = MacroAlertStore(self.path)
        other.initialize()
        restarted = MacroAlertMonitor(other, self.languages, self.calendar, self.bot)
        self.now += timedelta(minutes=5)
        self.read_bls.return_value = reading(event(at=NOW + timedelta(minutes=65)))
        await self.calendar.snapshot(verify={"BLS"})
        await restarted.check_once()
        self.assertEqual(self.bot.send_message.await_count, 3)

    async def test_attempt_survives_interruption_between_claim_and_telegram_result(self):
        self.store.set_subscription(21, "cpi", True, "en")
        self.bot.send_message.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await self.monitor.check_once()
        self.assertEqual(self._status(), {21: "attempted"})
        self.read_bls.assert_awaited_once()
        self.read_bea.assert_not_awaited()
        self.read_fed.assert_not_awaited()
        restarted = MacroAlertMonitor(MacroAlertStore(self.path), self.languages, self.calendar, self.bot)
        await restarted.check_once()
        self.bot.send_message.assert_awaited_once()
