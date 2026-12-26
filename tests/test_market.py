import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from rvx_bot.market import CACHE_SECONDS, MAX_STALE_SECONDS, MarketData, _parse_markets, leaders


def market_row(coin_id, change, **fields):
    return {
        "id": coin_id,
        "symbol": coin_id,
        "current_price": 20.25,
        "price_change_percentage_24h": change,
        "market_cap": 2_000_000,
        "total_volume": 100_000,
        "last_updated": "2026-10-02T15:00:00+02:00",
        **fields,
    }


class MarketTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = 1_000.0
        clock = SimpleNamespace(monotonic=lambda: self.now, time=lambda: 1_800_000_000)
        patcher = patch("rvx_bot.market.time", clock)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_one_request_for_concurrent_users_then_refresh_after_five_minutes(self):
        requests = []
        release = asyncio.Event()
        started = asyncio.Event()

        async def respond(request):
            requests.append(request)
            started.set()
            await release.wait()
            return httpx.Response(200, json=[market_row("bitcoin", 1)])

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            market = MarketData(client)
            self.assertFalse(requests)
            tasks = [asyncio.create_task(market.snapshot()) for _ in range(6)]
            await started.wait()
            await asyncio.sleep(0)
            self.assertEqual(len(requests), 1)
            self.assertTrue(all(not task.done() for task in tasks))
            release.set()
            snapshots = await asyncio.gather(*tasks)
            self.assertTrue(all(snapshot.coins == snapshots[0].coins and not snapshot.stale for snapshot in snapshots))
            self.assertEqual(len(snapshots[0].coins), 1)
            request = requests[0]
            self.assertEqual(request.method, "GET")
            self.assertEqual(str(request.url), (
                "https://api.coingecko.com/api/v3/coins/markets"
                "?vs_currency=usd&order=market_cap_desc&per_page=100&page=1&sparkline=false"
            ))
            self.now += CACHE_SECONDS - 1
            self.assertEqual(await market.snapshot(), snapshots[0])
            self.assertEqual(len(requests), 1)
            self.now += 1
            self.assertEqual(await market.snapshot(), snapshots[0])
            self.assertEqual(len(requests), 2)

    async def test_429_respects_retry_after_uses_stale_data_and_recovers(self):
        responses = iter([
            httpx.Response(200, json=[market_row("bitcoin", 1)]),
            httpx.Response(429, headers={"Retry-After": "900"}),
            httpx.Response(200, json=[market_row("bitcoin", 2)]),
        ])
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: next(responses))) as client:
            market = MarketData(client)
            fresh = await market.snapshot()
            self.now += CACHE_SECONDS
            with self.assertLogs("rvx_bot", level="WARNING"):
                results = await asyncio.gather(market.snapshot(), market.snapshot())
            self.assertTrue(all(result.stale and result.coins == fresh.coins for result in results))
            self.now += 899
            self.assertTrue((await market.snapshot()).stale)
            self.now += 1
            recovered = await market.snapshot()
            self.assertFalse(recovered.stale)
            self.assertEqual(recovered.coins[0].change, 2)

    async def test_timeout_and_bad_responses_are_unavailable_without_a_snapshot(self):
        def timeout(_):
            raise httpx.ReadTimeout("private diagnostic")

        cases = (
            timeout,
            lambda _: httpx.Response(403, text="private diagnostic"),
            lambda _: httpx.Response(200, text="private diagnostic"),
            lambda _: httpx.Response(200, json={"status": "error"}),
        )
        for respond in cases:
            with self.subTest(respond=respond):
                async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    market = MarketData(client)
                    with self.assertLogs("rvx_bot", level="WARNING") as logs:
                        snapshot = await market.snapshot()
                    self.assertFalse(snapshot.coins)
                    self.assertFalse(snapshot.stale)
                    self.assertNotIn("private diagnostic", str(logs.output))

    async def test_expired_snapshot_is_withheld_on_failure(self):
        responses = iter([
            httpx.Response(200, json=[market_row("bitcoin", 1)]), httpx.Response(503),
        ])
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: next(responses))) as client:
            market = MarketData(client)
            self.assertTrue((await market.snapshot()).coins)
            self.now += MAX_STALE_SECONDS
            with self.assertLogs("rvx_bot", level="WARNING"):
                self.assertFalse((await market.snapshot()).coins)

    def test_rankings_only_include_five_correctly_signed_top_100_assets(self):
        changes = [None, 0, -3, 4, -5, 2, 1, -1, 7, -7, -2, 3, 5, -6, -4]
        payload = [market_row(f"coin{index}", change) for index, change in enumerate(changes)]
        payload += [market_row(f"coin{index}", None) for index in range(len(payload), 100)]
        payload.append(market_row("outside-top-100", 100))
        coins = _parse_markets(payload)
        self.assertEqual([coin.change for coin in leaders(coins, rising=True)], [7, 5, 4, 3, 2])
        self.assertEqual([coin.change for coin in leaders(coins, rising=False)], [-7, -6, -5, -4, -3])
        self.assertEqual(leaders(coins[:2], rising=False), [])
        self.assertIsNone(coins[0].change)
        self.assertEqual(coins[0].updated.isoformat(), "2026-10-02T13:00:00+00:00")
