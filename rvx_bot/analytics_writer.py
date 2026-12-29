import asyncio
import logging
import sqlite3
from collections import Counter
from collections.abc import Callable
from contextlib import suppress
from functools import partial

from .analytics_store import PURGE_INTERVAL, AnalyticsEvent, AnalyticsStore


logger = logging.getLogger("rvx_bot")
ANALYTICS_WRITER = "analytics_writer"
QUEUE_CAPACITY = 512
BUSY_BACKOFF = (0.05, 0.10, 0.20)
DRAIN_TIMEOUT = 5.0
SQLITE_BUSY = getattr(sqlite3, "SQLITE_BUSY", 5)


def _is_busy(error: Exception) -> bool:
    if not isinstance(error, sqlite3.OperationalError):
        return False
    code = getattr(error, "sqlite_errorcode", None)
    # Python 3.10 does not expose the SQLite result code on the exception.
    return (code & 0xff) == SQLITE_BUSY if code is not None else str(error) in {"database is locked", "database is busy"}


class AnalyticsWriter:
    """Best-effort buffer for pseudonymized events, with one SQLite writer."""

    def __init__(self, store: AnalyticsStore, *, capacity: int = QUEUE_CAPACITY) -> None:
        if capacity < 1:
            raise ValueError("Analytics queue capacity must be positive")
        self._store = store
        self._queue: asyncio.Queue[AnalyticsEvent] = asyncio.Queue(maxsize=capacity)
        self._task: asyncio.Task | None = None
        self._closed = False
        self._writing = False
        self._counters: Counter[str] = Counter()

    def start(self) -> None:
        if self._task is None and not self._closed:
            self._task = asyncio.create_task(self._run(), name="rvx-analytics-writer")

    def metrics(self) -> dict[str, int]:
        return dict(self._counters)

    def enqueue(self, user_id: int, kind: str, ref: str) -> None:
        if self._closed or self._task is None or self._task.done():
            self._count_failure("closed")
            return
        if self._queue.full():
            self._count_failure("queue_full")
            return
        try:
            event = self._store.prepare(user_id, kind, ref)
        except ValueError:
            self._count_failure("invalid_event")
            return
        self._queue.put_nowait(event)

    def _count_failure(self, reason: str, count: int = 1) -> None:
        self._counters[reason] += count
        total = self._counters[reason]
        # Report the first drop and powers of two without logging each overflow.
        if count > 1 or (total & (total - 1)) == 0:
            logger.warning("Analytics writer losses reason=%s total=%d", reason, total)

    async def _execute(self, operation: Callable[[], None], *, purge: bool = False) -> None:
        for attempt in range(len(BUSY_BACKOFF) + 1):
            try:
                await asyncio.to_thread(operation)
                return
            except (sqlite3.Error, OSError, ValueError) as error:
                busy = _is_busy(error)
                if busy and attempt < len(BUSY_BACKOFF):
                    self._counters["busy_retries"] += 1
                    await asyncio.sleep(BUSY_BACKOFF[attempt])
                    continue
                if purge:
                    self._counters["purge_failed"] += 1
                    logger.warning("Analytics retention unavailable total=%d", self._counters["purge_failed"])
                else:
                    self._count_failure("busy_exhausted" if busy else "write_failed")
                return

    async def _run(self) -> None:
        loop = asyncio.get_running_loop()
        purge_at = loop.time() + PURGE_INTERVAL
        while True:
            remaining = purge_at - loop.time()
            if remaining <= 0:
                if not self._closed:
                    await self._execute(self._store.purge, purge=True)
                purge_at = loop.time() + PURGE_INTERVAL
                continue

            try:
                event = await asyncio.wait_for(self._queue.get(), remaining)
            except asyncio.TimeoutError:
                continue
            self._writing = True
            try:
                await self._execute(partial(self._store.write, event))
            finally:
                self._writing = False
                self._queue.task_done()

    async def drain(self) -> None:
        await self._queue.join()

    async def close(self, *, timeout: float = DRAIN_TIMEOUT) -> None:
        if self._closed:
            return
        self._closed = True
        if self._task is None:
            return
        try:
            await asyncio.wait_for(self.drain(), timeout)
        except asyncio.TimeoutError:
            abandoned = self._queue.qsize() + int(self._writing)
            if abandoned:
                self._count_failure("shutdown_unconfirmed", abandoned)
            while not self._queue.empty():
                self._queue.get_nowait()
                self._queue.task_done()
        finally:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
            losses = {reason: count for reason, count in self._counters.items() if reason != "busy_retries"}
            if losses:
                logger.warning("Analytics writer shutdown counters=%s", losses)
