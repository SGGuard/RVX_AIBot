import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

import daily_digest_scheduler as digest_module


class SchedulerDouble:
    def __init__(self, *, fail_start=False):
        self.running = False
        self.paused = False
        self.jobs = []
        self.fail_start = fail_start
        self.pause_calls = 0
        self.shutdown_calls = 0

    def add_job(self, *args, **kwargs):
        self.jobs.append((args, kwargs))

    def start(self):
        if self.fail_start:
            raise RuntimeError("scheduler start failed")
        self.running = True

    def pause(self):
        self.pause_calls += 1
        self.paused = True

    def shutdown(self, wait=False):
        self.shutdown_calls += 1
        self.running = False


def make_bot():
    return SimpleNamespace(
        send_message=AsyncMock(),
        close=AsyncMock(),
    )


def test_digest_scheduler_initialize_and_stop_are_idempotent(monkeypatch):
    scheduler_double = SchedulerDouble()
    bot = make_bot()
    bot_factory = Mock(return_value=bot)
    monkeypatch.setattr(digest_module, "Bot", bot_factory)
    monkeypatch.setattr(digest_module, "AsyncIOScheduler", lambda: scheduler_double)
    monkeypatch.setattr(digest_module, "TELEGRAM_BOT_TOKEN", "test-token")

    async def run():
        scheduler = digest_module.DailyDigestScheduler()
        await scheduler.initialize()
        await scheduler.initialize()
        assert scheduler.is_running
        assert len(scheduler_double.jobs) == 1

        await scheduler.stop()
        await scheduler.stop()
        assert not scheduler.is_running
        assert scheduler.scheduler is None
        assert scheduler.bot is None

    asyncio.run(run())
    bot_factory.assert_called_once_with(token="test-token")
    assert scheduler_double.shutdown_calls == 1
    bot.close.assert_awaited_once()


def test_digest_scheduler_closes_bot_when_startup_fails(monkeypatch):
    scheduler_double = SchedulerDouble(fail_start=True)
    bot = make_bot()
    monkeypatch.setattr(digest_module, "Bot", Mock(return_value=bot))
    monkeypatch.setattr(digest_module, "AsyncIOScheduler", lambda: scheduler_double)

    async def run():
        scheduler = digest_module.DailyDigestScheduler()
        with pytest.raises(RuntimeError, match="scheduler start failed"):
            await scheduler.initialize()
        assert scheduler.scheduler is None
        assert scheduler.bot is None

    asyncio.run(run())
    bot.close.assert_awaited_once()


def test_digest_scheduler_stops_real_apscheduler_without_external_services(monkeypatch):
    bot = make_bot()
    monkeypatch.setattr(digest_module, "Bot", Mock(return_value=bot))
    monkeypatch.setattr(digest_module, "DIGEST_ENABLED", False)

    async def run():
        scheduler = digest_module.DailyDigestScheduler()
        await scheduler.initialize()
        assert scheduler.scheduler is not None
        assert scheduler.scheduler.running

        await scheduler.stop()

        assert scheduler.scheduler is None
        assert not scheduler.is_running

    asyncio.run(run())
    bot.close.assert_awaited_once()


def test_digest_retries_only_the_failed_message_chunk(monkeypatch, caplog):
    scheduler = digest_module.DailyDigestScheduler()
    bot = make_bot()
    bot.send_message.side_effect = [
        None,
        digest_module.NetworkError("secret=do-not-log"),
        None,
    ]
    scheduler.bot = bot
    sleep = AsyncMock()
    monkeypatch.setattr(digest_module, "_sleep", sleep)

    asyncio.run(scheduler.send_message_safe("test-channel", "x" * 4097))

    assert bot.send_message.await_count == 3
    sent_chunks = [call.kwargs["text"] for call in bot.send_message.await_args_list]
    assert len(sent_chunks[0]) == 4096
    assert sent_chunks[0] == "x" * 4096
    assert sent_chunks[1] == sent_chunks[2] == "x"
    sleep.assert_awaited_once_with(2)
    assert "secret=do-not-log" not in caplog.text


def test_digest_retry_after_delay_is_bounded(monkeypatch):
    scheduler = digest_module.DailyDigestScheduler()
    bot = make_bot()
    bot.send_message.side_effect = [
        digest_module.RetryAfter(90),
        None,
    ]
    scheduler.bot = bot
    sleep = AsyncMock()
    monkeypatch.setattr(digest_module, "_sleep", sleep)

    asyncio.run(scheduler.send_message_safe("test-channel", "digest"))

    assert bot.send_message.await_count == 2
    sleep.assert_awaited_once_with(digest_module.MAX_RETRY_DELAY_SECONDS)


def test_digest_does_not_retry_non_network_programming_errors():
    scheduler = digest_module.DailyDigestScheduler()
    bot = make_bot()
    bot.send_message.side_effect = ValueError("unexpected failure")
    scheduler.bot = bot

    with pytest.raises(ValueError, match="unexpected failure"):
        asyncio.run(scheduler.send_message_safe("test-channel", "digest"))

    bot.send_message.assert_awaited_once()


def test_digest_collection_retries_before_sending(monkeypatch):
    scheduler = digest_module.DailyDigestScheduler()
    collect = AsyncMock(
        side_effect=[
            {"market_data": []},
            {"market_data": []},
            {"market_data": [{"symbol": "BTC"}]},
        ]
    )
    send = AsyncMock()
    sleep = AsyncMock()
    monkeypatch.setattr(digest_module, "collect_digest_data", collect)
    monkeypatch.setattr(digest_module, "format_digest", Mock(return_value="<b>digest</b>"))
    monkeypatch.setattr(scheduler, "send_message_safe", send)
    monkeypatch.setattr(digest_module, "_sleep", sleep)

    asyncio.run(scheduler.send_daily_digest())

    assert collect.await_count == 3
    assert send.await_count == 1
    assert [call.args[0] for call in sleep.await_args_list] == [2, 4]
    assert scheduler._active_digest_task is None


def test_digest_job_skips_concurrent_duplicate_run(monkeypatch):
    scheduler = digest_module.DailyDigestScheduler()
    started = asyncio.Event()
    release = asyncio.Event()
    collect = AsyncMock()

    async def wait_for_data():
        started.set()
        await release.wait()
        return {"market_data": [{"symbol": "BTC"}]}

    collect.side_effect = wait_for_data
    monkeypatch.setattr(digest_module, "collect_digest_data", collect)

    async def run():
        task = asyncio.create_task(scheduler.send_daily_digest())
        await started.wait()
        await scheduler.send_daily_digest()
        assert collect.await_count == 1

        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert scheduler._active_digest_task is None

    asyncio.run(run())


def test_digest_job_logs_exception_without_exposing_message(monkeypatch, caplog):
    scheduler = digest_module.DailyDigestScheduler()
    monkeypatch.setattr(
        digest_module,
        "collect_digest_data",
        AsyncMock(side_effect=RuntimeError("token=private-value")),
    )

    with caplog.at_level(logging.ERROR):
        asyncio.run(scheduler.send_daily_digest())

    assert "RuntimeError" in caplog.text
    assert "private-value" not in caplog.text
    assert scheduler._active_digest_task is None


def test_digest_shutdown_cancels_active_job_and_closes_resources(monkeypatch):
    scheduler = digest_module.DailyDigestScheduler()
    scheduler_double = SchedulerDouble()
    scheduler_double.running = True
    scheduler.scheduler = scheduler_double
    scheduler.is_running = True
    bot = make_bot()
    scheduler.bot = bot
    started = asyncio.Event()

    async def wait_for_data():
        started.set()
        await asyncio.Event().wait()

    async def run():
        monkeypatch.setattr(digest_module, "collect_digest_data", wait_for_data)
        monkeypatch.setattr(digest_module, "DIGEST_SHUTDOWN_GRACE_SECONDS", 0.01)
        task = asyncio.create_task(scheduler.send_daily_digest())
        await started.wait()

        await scheduler.stop()

        assert task.done()
        assert task.cancelled()
        assert scheduler._active_digest_task is None
        assert not scheduler.is_running
        assert scheduler.scheduler is None
        assert scheduler.bot is None
        assert scheduler_double.paused

    asyncio.run(run())
    bot.close.assert_awaited_once()


def test_digest_shutdown_allows_active_job_to_finish(monkeypatch):
    scheduler = digest_module.DailyDigestScheduler()
    scheduler_double = SchedulerDouble()
    scheduler_double.running = True
    scheduler.scheduler = scheduler_double
    scheduler.is_running = True
    bot = make_bot()
    scheduler.bot = bot
    started = asyncio.Event()
    release = asyncio.Event()
    send = AsyncMock()

    async def collect():
        started.set()
        await release.wait()
        return {"market_data": [{"symbol": "BTC"}]}

    async def run():
        monkeypatch.setattr(digest_module, "collect_digest_data", collect)
        monkeypatch.setattr(digest_module, "format_digest", Mock(return_value="digest"))
        monkeypatch.setattr(scheduler, "send_message_safe", send)
        task = asyncio.create_task(scheduler.send_daily_digest())
        await started.wait()

        stop_task = asyncio.create_task(scheduler.stop())
        await asyncio.sleep(0)
        assert scheduler_double.paused
        release.set()
        await stop_task

        assert task.done() and not task.cancelled()
        assert send.await_count == 1
        assert scheduler_double.shutdown_calls == 1

    asyncio.run(run())
    bot.close.assert_awaited_once()


def test_global_digest_initialization_deduplicates_concurrent_calls(monkeypatch):
    created = []

    class SingletonDouble:
        def __init__(self):
            self.scheduler = None
            self.bot = None
            self._active_digest_task = None
            self.is_running = False

        async def initialize(self):
            await asyncio.sleep(0)
            self.is_running = True

        async def stop(self):
            self.is_running = False

    def make_scheduler():
        scheduler = SingletonDouble()
        created.append(scheduler)
        return scheduler

    monkeypatch.setattr(digest_module, "DailyDigestScheduler", make_scheduler)
    monkeypatch.setattr(digest_module, "_digest_scheduler", None)

    async def run():
        first, second = await asyncio.gather(
            digest_module.initialize_digest_scheduler(),
            digest_module.initialize_digest_scheduler(),
        )
        assert first is second
        assert len(created) == 1
        await digest_module.stop_digest_scheduler()
        assert digest_module.get_digest_scheduler() is None

    asyncio.run(run())
