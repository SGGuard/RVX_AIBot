import asyncio
import hmac
import logging
import os
import secrets
import sqlite3
import stat
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo


logger = logging.getLogger("rvx_bot")
ANALYTICS_ZONE = ZoneInfo("Europe/Kyiv")
# Leave time for the hourly sweep while keeping raw records below 90 days.
RAW_RETENTION = timedelta(days=89, hours=23)
PURGE_INTERVAL = 3600
CORE_SECTIONS = (
    "market", "stocks", "portfolio", "journal", "calculator", "bookmarks", "lessons", "quests", "resources",
    "guide", "profile", "settings", "glossary", "watchlist", "price_alerts", "calendar", "macro_alerts", "analysis",
)
NEWS_OUTCOMES = frozenset({"analysis_ok", "analysis_error", "analysis_timeout"})
EVENTS = frozenset((*CORE_SECTIONS, "start", "help", *NEWS_OUTCOMES))
ANALYTICS_STORE = "analytics_store"


@dataclass
class Usage:
    active: int = 0
    first_seen: int = 0
    counts: Counter = field(default_factory=Counter)


@dataclass
class Report:
    started: datetime
    since: datetime
    until: datetime
    real: Usage
    tests: Usage


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _secret_file(path: Path) -> bytes:
    if not path.exists():
        with NamedTemporaryFile(dir=path.parent, prefix=".analytics-key-") as temporary:
            temporary.write(secrets.token_bytes(32))
            temporary.flush()
            os.fsync(temporary.fileno())
            try:
                os.link(temporary.name, path)
            except FileExistsError:
                pass

    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as file:
        details = os.fstat(file.fileno())
        if not stat.S_ISREG(details.st_mode) or details.st_uid != os.geteuid() or details.st_mode & 0o077:
            raise ValueError("Analytics key must be owner-private")
        key = file.read(33)
    if len(key) != 32:
        raise ValueError("Invalid analytics key size")
    return key


class AnalyticsStore:
    def __init__(self, path: Path, secret: bytes) -> None:
        self.path = path
        self._secret = secret

    @classmethod
    def open(cls, path: Path) -> "AnalyticsStore":
        filename = path.with_name(".analytics-hmac")
        if not filename.exists():
            # A restored database must keep its original key to preserve its cohorts.
            with closing(sqlite3.connect(path, timeout=0.2)) as database:
                has_meta = database.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'analytics_meta'"
                ).fetchone()
                if has_meta and database.execute("SELECT 1 FROM analytics_meta LIMIT 1").fetchone() and not filename.exists():
                    raise ValueError("The analytics key for this database is missing")
        result = cls(path, _secret_file(filename))
        result.initialize()
        return result

    def _mac(self, value: str) -> bytes:
        return hmac.digest(self._secret, value.encode("utf-8"), "sha256")

    def _connect(self):
        return closing(sqlite3.connect(self.path, timeout=0.2))

    def initialize(self, now: datetime | None = None) -> None:
        now = now or _now()
        key_check = self._mac("rvx:analytics:key:v1")
        with self._connect() as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS analytics_meta (
                singleton INTEGER PRIMARY KEY CHECK (singleton = 1), started_at INTEGER NOT NULL, key_check BLOB NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS analytics_cohorts (
                subject BLOB PRIMARY KEY, first_day TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS analytics_events (
                token BLOB PRIMARY KEY, subject BLOB NOT NULL, kind TEXT NOT NULL, observed_at INTEGER NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS analytics_events_time ON analytics_events(observed_at)")
            db.execute("INSERT OR IGNORE INTO analytics_meta VALUES (1, ?, ?)", (int(now.timestamp()), key_check))
            if db.execute("SELECT key_check FROM analytics_meta WHERE singleton = 1").fetchone() != (key_check,):
                raise ValueError("Analytics key does not match database")
            self._purge(db, now)

    @staticmethod
    def _purge(db, now: datetime) -> None:
        db.execute("DELETE FROM analytics_events WHERE observed_at < ?", (int((now - RAW_RETENTION).timestamp()),))

    def purge(self) -> None:
        with self._connect() as db, db:
            self._purge(db, _now())

    def record(self, user_id: int, kind: str, ref: str, *, now: datetime | None = None) -> None:
        if type(user_id) is not int or user_id <= 0 or kind not in EVENTS:
            raise ValueError("Invalid analytics event")
        now = now or _now()
        subject = self._mac(f"user:{user_id}")
        slot = "analysis_outcome" if kind in NEWS_OUTCOMES else kind
        token = self._mac(f"event:{user_id}:{slot}:{ref}")
        day = now.astimezone(ANALYTICS_ZONE).date().isoformat()
        with self._connect() as db, db:
            inserted = db.execute("INSERT OR IGNORE INTO analytics_events VALUES (?, ?, ?, ?)",
                                  (token, subject, kind, int(now.timestamp())))
            if inserted.rowcount:
                db.execute("""INSERT INTO analytics_cohorts VALUES (?, ?)
                    ON CONFLICT(subject) DO UPDATE SET first_day = min(first_day, excluded.first_day)
                """, (subject, day))

    def report(self, days: int, test_ids: frozenset[int], *, now: datetime | None = None) -> Report:
        if days not in {1, 7, 30}:
            raise ValueError("Unsupported analytics time range")
        local = (now or _now()).astimezone(ANALYTICS_ZONE)
        first_day = local.date() - timedelta(days=days - 1)
        since = datetime.combine(first_day, time.min, ANALYTICS_ZONE)
        test_subjects = {self._mac(f"user:{value}") for value in test_ids}
        real, tests = Usage(), Usage()
        seen = set()
        with self._connect() as db:
            db.execute("BEGIN")
            started_at, = db.execute("SELECT started_at FROM analytics_meta WHERE singleton = 1").fetchone()
            rows = db.execute("""
                SELECT events.subject, events.kind, cohorts.first_day, count(*)
                FROM analytics_events AS events JOIN analytics_cohorts AS cohorts ON events.subject = cohorts.subject
                WHERE events.observed_at BETWEEN ? AND ?
                GROUP BY events.subject, events.kind
            """, (max(started_at, int(since.timestamp())), int(local.timestamp())))
            for subject, kind, first_seen, count in rows:
                usage = tests if subject in test_subjects else real
                usage.counts[kind] += count
                if subject not in seen:
                    seen.add(subject)
                    usage.active += 1
                    usage.first_seen += int(first_seen >= first_day.isoformat())
        started = datetime.fromtimestamp(started_at, ANALYTICS_ZONE)
        return Report(started, since, local, real, tests)


async def record_event(store: AnalyticsStore | None, user_id: int, kind: str, ref: str) -> None:
    if store is None:
        return
    try:
        await asyncio.to_thread(store.record, user_id, kind, ref)
    except (sqlite3.Error, OSError, ValueError) as error:
        logger.warning("Analytics write unavailable (%s)", type(error).__name__)


async def purge_old_events(store: AnalyticsStore) -> None:
    while True:
        await asyncio.sleep(PURGE_INTERVAL)
        try:
            await asyncio.to_thread(store.purge)
        except (sqlite3.Error, OSError, ValueError) as error:
            logger.warning("Analytics retention unavailable (%s)", type(error).__name__)
