import asyncio
import sqlite3
import stat
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from rvx_bot.analytics_handlers import _report_text
from rvx_bot.analytics_store import ANALYTICS_ZONE, AnalyticsStore, record_event
from rvx_bot.language_store import LanguageStore


class AnalyticsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "languages.db"
        self.now = datetime(2027, 3, 29, 8, 30, tzinfo=timezone.utc)
        self.store = AnalyticsStore(self.path, b"x" * 32)
        self.store.initialize(self.now - timedelta(days=20))

    async def test_parallel_redelivery_and_final_result_slots(self):
        await asyncio.gather(*(asyncio.to_thread(self.store.record, 101, "start", "command:1", now=self.now)
                               for _ in range(5)))
        self.store.record(101, "analysis", "message:2", now=self.now)
        self.store.record(101, "analysis_ok", "message:2", now=self.now)
        self.store.record(101, "analysis_timeout", "message:2", now=self.now)
        self.store.record(102, "start", "command:1", now=self.now)
        self.store.record(103, "portfolio", "button:1", now=self.now)
        report = self.store.report(1, frozenset({101, 103}), now=self.now)
        self.assertEqual(report.real.active, 1)
        self.assertEqual(report.real.first_seen, 1)
        self.assertEqual(report.tests.active, 2)
        self.assertEqual(report.tests.counts["start"], 1)
        self.assertEqual(report.tests.counts["analysis_ok"], 1)
        self.assertEqual(report.tests.counts["analysis_timeout"], 0)
        self.assertEqual(report.tests.counts["portfolio"], 1)

    def test_kyiv_day_week_month_and_notice_of_missing_history(self):
        # The March 29 start in Kyiv is still March 28 UTC, after the DST switch.
        before = datetime(2027, 3, 28, 20, 59, 59, tzinfo=timezone.utc)
        after = before + timedelta(seconds=1)
        self.store.record(11, "start", "old", now=before)
        self.store.record(11, "profile", "now", now=after)
        self.store.record(12, "start", "now", now=after)
        self.store.record(13, "start", "earlier-week", now=self.now - timedelta(days=8))
        day = self.store.report(1, frozenset(), now=self.now)
        week = self.store.report(7, frozenset(), now=self.now)
        month = self.store.report(30, frozenset(), now=self.now)
        self.assertEqual(day.since.tzinfo, ANALYTICS_ZONE)
        self.assertEqual(day.since.astimezone(timezone.utc), after)
        self.assertEqual((day.real.active, day.real.first_seen, day.real.counts["start"]), (2, 1, 1))
        self.assertEqual((week.real.active, week.real.first_seen), (2, 2))
        self.assertEqual((month.real.active, month.real.first_seen), (3, 3))
        text = _report_text(month, 30, "ru")
        self.assertIn("Период до начала сбора не учтён", text)
        self.assertIn("Europe/Kyiv", text)
        self.assertIn("2027-03-09", text)
        self.assertNotIn("2027-02-28", text)

    def test_retention_first_observation_and_pseudonym_survive_restart(self):
        old = self.now - timedelta(days=95)
        store = AnalyticsStore(self.path, b"x" * 32)
        store.record(12345321, "start", "12345322", now=old)
        restarted = AnalyticsStore(self.path, b"x" * 32)
        restarted.initialize(self.now)
        restarted.record(12345321, "market", "secret-input-reference", now=self.now)
        report = restarted.report(1, frozenset(), now=self.now)
        self.assertEqual((report.real.active, report.real.first_seen), (1, 0))
        self.assertEqual(report.real.counts["start"], 0)
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT token, subject, kind FROM analytics_events").fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][2], "market")
            self.assertEqual(len(rows[0][0]), 32)
            self.assertEqual(len(rows[0][1]), 32)
            self.assertNotEqual(rows[0][0], rows[0][1])
            self.assertNotIn("secret-input-reference", str(list(db.iterdump())))
            self.assertNotIn("12345321", str(list(db.iterdump())))

    def test_real_secret_is_private_stable_and_existing_tables_are_preserved(self):
        path = self.path.with_name("production-fixture.sqlite")
        language_store = LanguageStore(path)
        language_store.initialize()
        language_store.set(55, "uk")
        store = AnalyticsStore.open(path)
        filename = path.with_name(".analytics-hmac")
        self.assertEqual(stat.S_IMODE(filename.stat().st_mode), 0o600)
        key = filename.read_bytes()
        self.assertEqual(len(key), 32)
        store.record(55, "start", "one")
        restarted = AnalyticsStore.open(path)
        restarted.record(55, "start", "one")
        self.assertEqual(restarted.report(1, frozenset()).real.counts["start"], 1)
        self.assertEqual(language_store.get(55), "uk")
        self.assertEqual(filename.read_bytes(), key)
        filename.unlink()
        with self.assertRaisesRegex(ValueError, "key.*missing"):
            AnalyticsStore.open(path)
        self.assertFalse(filename.exists())

    async def test_database_failure_is_contained_and_does_not_log_payload(self):
        with patch.object(self.store, "record", side_effect=sqlite3.OperationalError("private marker")):
            with self.assertLogs("rvx_bot", level="WARNING") as log:
                await record_event(self.store, 12345, "start", "private marker")
        self.assertEqual(log.output, ["WARNING:rvx_bot:Analytics write unavailable (OperationalError)"])
