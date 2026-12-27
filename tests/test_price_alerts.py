import asyncio
import sqlite3
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from telegram.error import Forbidden, TimedOut

from rvx_bot.alert_store import ALERT_LIMIT, AlertStore
from rvx_bot.language_store import LanguageStore
from rvx_bot.market import CACHE_SECONDS, MarketData, MarketSnapshot, _parse_markets
from rvx_bot.price_alerts import AlertMonitor
from test_market import market_row


def quotes(price="100", *, ago=0, coin_id="bitcoin"):
    row = market_row(coin_id, 0, symbol="btc")
    row["current_price"] = Decimal(price)
    row["last_updated"] = (datetime.now(timezone.utc) - timedelta(seconds=ago)).isoformat()
    return MarketSnapshot(_parse_markets([row]))


class AlertTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "languages.db"
        self.store = AlertStore(self.path)
        self.store.initialize()
        self.languages = LanguageStore(self.path)
        self.languages.initialize()
        self.market = AsyncMock()
        self.bot = AsyncMock()
        self.monitor = AlertMonitor(self.store, self.languages, self.market, self.bot)

    def add(self, user, coin, side, threshold="100", language="en"):
        with patch("rvx_bot.alert_store.time", SimpleNamespace(time=lambda: time.time() - 60)):
            return self.store.add(user, coin, side, Decimal(threshold), language)

    def statuses(self):
        with sqlite3.connect(self.path) as db:
            return db.execute("SELECT user_id, status FROM price_alerts ORDER BY id").fetchall()

    def test_duplicate_decimal_limit_and_owner_delete_are_atomic(self):
        self.assertEqual(self.add(42, "bitcoin", "up", "100.00"), "created")
        self.assertEqual(self.add(42, "bitcoin", "up", "100.000"), "duplicate")
        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(lambda index: self.store.add(42, f"other-{index}", "up", Decimal(100), "en"), range(12)))
        self.assertEqual(statuses.count("created"), ALERT_LIMIT - 1)
        self.assertEqual(statuses.count("limit"), 3)
        self.assertEqual(self.add(42, "bitcoin", "up"), "duplicate")
        self.assertEqual(self.add(51, "bitcoin", "up"), "created")
        target = self.store.active(42)[0]
        self.store.delete(51, target.id)
        self.assertEqual(len(self.store.active(42)), 10)
        self.store.delete(42, target.id)
        self.assertEqual(len(self.store.active(42)), 9)
        self.assertEqual(len(self.store.active(51)), 1)
        self.assertEqual(self.add(42, "bitcoin", "up"), "created")

    async def test_reaches_up_and_down_inclusively_and_each_claim_survives_restart(self):
        self.add(42, "bitcoin", "up", "100", language="ru")
        self.add(51, "bitcoin", "down", "100")
        self.add(52, "bitcoin", "up", "101")
        self.add(53, "bitcoin", "down", "99")
        self.languages.set(42, "uk")
        self.market.snapshot.return_value = quotes()
        other_worker = AlertMonitor(AlertStore(self.path), self.languages, self.market, self.bot)
        await asyncio.gather(self.monitor.check_once(), other_worker.check_once())
        called = {item.kwargs["chat_id"]: item.kwargs["text"] for item in self.bot.send_message.await_args_list}
        self.assertEqual(set(called), {42, 51})
        self.assertEqual(self.bot.send_message.await_count, 2)
        self.assertIn("Цінове сповіщення", called[42])
        self.assertIn("≥ $100", called[42])
        self.assertIn("Котирування на", called[42])
        self.assertIn("≤ $100", called[51])
        self.assertIn("Data provided by CoinGecko", called[51])
        self.assertEqual(self.statuses(), [(42, "sent"), (51, "sent"), (52, "active"), (53, "active")])

        reopened = AlertStore(self.path)
        reopened.initialize()
        await AlertMonitor(reopened, self.languages, self.market, self.bot).check_once()
        self.assertEqual(self.bot.send_message.await_count, 2)

    async def test_missing_stale_future_and_pre_activation_quotes_do_not_trigger(self):
        self.add(42, "bitcoin", "down", "100")
        snapshots = [
            MarketSnapshot(),
            MarketSnapshot(quotes("50").coins, stale=True),
            quotes("50", ago=CACHE_SECONDS + 1),
            quotes("50", ago=61),
            quotes("50", ago=-60),
            quotes("50", coin_id="solana"),
            quotes("0"), quotes("-1"), quotes("NaN"),
        ]
        for snapshot in snapshots:
            with self.subTest(snapshot=snapshot):
                self.market.snapshot.return_value = snapshot
                await self.monitor.check_once()
        self.bot.send_message.assert_not_awaited()
        self.assertEqual(self.statuses(), [(42, "active")])
        self.market.snapshot.return_value = quotes("50")
        await self.monitor.check_once()
        self.assertEqual(self.statuses(), [(42, "sent")])

    async def test_definite_error_and_unknown_delivery_do_not_retry_or_block_other_users(self):
        for user_id in (42, 51, 52):
            self.add(user_id, "bitcoin", "up", "100")
        self.market.snapshot.return_value = quotes()
        self.bot.send_message.side_effect = [Forbidden("not accessible"), TimedOut("timed out"), None]
        with self.assertLogs("rvx_bot", level="WARNING") as messages:
            await self.monitor.check_once()
        self.assertNotIn("not accessible", str(messages.output))
        self.assertEqual(self.statuses(), [(42, "failed"), (51, "unknown"), (52, "sent")])
        restarted = AlertMonitor(AlertStore(self.path), self.languages, self.market, self.bot)
        await restarted.check_once()
        self.assertEqual(self.bot.send_message.await_count, 3)
        self.market.snapshot.assert_awaited_once()

    async def test_cancelled_send_remains_claimed_after_restart(self):
        self.add(42, "bitcoin", "up")
        self.market.snapshot.return_value = quotes()
        started = asyncio.Event()

        async def send(**kwargs):
            started.set()
            await asyncio.Event().wait()

        self.bot.send_message.side_effect = send
        task = asyncio.create_task(self.monitor.check_once())
        await asyncio.wait_for(started.wait(), timeout=2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.statuses(), [(42, "attempted")])
        await AlertMonitor(AlertStore(self.path), self.languages, self.market, self.bot).check_once()
        self.bot.send_message.assert_awaited_once()

    async def test_active_users_share_single_coingecko_request_and_idle_does_not_fetch(self):
        reads = []

        def respond(request):
            reads.append(request)
            now = datetime.now(timezone.utc).isoformat()
            return httpx.Response(200, json=[
                market_row("bitcoin", 0, current_price=100, last_updated=now),
                market_row("solana", 0, current_price=30, last_updated=now),
            ])

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            market = MarketData(client)
            monitor = AlertMonitor(self.store, self.languages, market, self.bot)
            await monitor.check_once()
            self.assertEqual(len(reads), 0)
            self.add(42, "bitcoin", "up", "100")
            self.add(51, "solana", "up", "29")
            self.add(52, "bitcoin", "up", "500")
            await monitor.check_once()
            await market.snapshot()
            await monitor.check_once()
            self.assertEqual(len(reads), 1)
            self.assertEqual(self.bot.send_message.await_count, 2)
            self.assertEqual(self.statuses(), [(42, "sent"), (51, "sent"), (52, "active")])

    async def test_source_price_keeps_decimal_precision_at_threshold(self):
        now = datetime.now(timezone.utc).isoformat()
        payload = '[{"id":"bitcoin","symbol":"btc","current_price":99.9999999999999999,"last_updated":"' + now + '"}]'
        async with httpx.AsyncClient(transport=httpx.MockTransport(
            lambda _: httpx.Response(200, content=payload),
        )) as client:
            self.add(42, "bitcoin", "up", "100")
            market = MarketData(client)
            await AlertMonitor(self.store, self.languages, market, self.bot).check_once()
            self.assertEqual((await market.snapshot()).coins[0].price, Decimal("99.9999999999999999"))
            self.bot.send_message.assert_not_awaited()
