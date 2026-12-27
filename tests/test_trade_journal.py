import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from rvx_bot.trade_journal import Trade, parse_trade_date, trade_stats
from rvx_bot.trade_journal_store import TradeJournalStore


def spot(coin_id="bitcoin", quantity="2", buy="100", sell="110", buy_fee="0.1", sell_fee="0.1", traded_on=date(2024, 2, 29)):
    return Trade(coin_id, *map(Decimal, (quantity, buy, sell, buy_fee, sell_fee)), traded_on)


class TradeJournalTests(unittest.TestCase):
    def test_pnl_roi_fees_and_win_rate_include_break_even_trades(self):
        gain = spot()
        loss = spot(quantity="1", sell="90", buy_fee="0", sell_fee="0")
        flat = spot(quantity="1", sell="100", buy_fee="0", sell_fee="0")
        result = gain.result()
        self.assertEqual(result.cost, Decimal("200.20"))
        self.assertEqual(result.proceeds, Decimal("219.78"))
        self.assertEqual(result.pnl, Decimal("19.58"))
        self.assertEqual(result.roi.quantize(Decimal("0.01")), Decimal("9.78"))
        self.assertEqual(loss.result().pnl, Decimal("-10"))
        self.assertEqual(flat.result().pnl, Decimal("0"))

        stats = trade_stats([gain, loss, flat])
        self.assertEqual((stats.count, stats.winners, stats.losers, stats.breakeven), (3, 1, 1, 1))
        self.assertEqual(stats.pnl, Decimal("9.58"))
        self.assertEqual(stats.fees, Decimal("0.42"))
        self.assertEqual(stats.win_rate.quantize(Decimal("0.01")), Decimal("33.33"))
        self.assertIsNone(trade_stats([]).win_rate)

    def test_date_validates_leap_days_and_uses_today_in_utc(self):
        with patch("rvx_bot.trade_journal.today_utc", return_value=date(2024, 3, 1)):
            self.assertEqual(parse_trade_date("20240229"), date(2024, 2, 29))
            self.assertEqual(parse_trade_date("20240301"), date(2024, 3, 1))
            for invalid in ("", "2024-02-29", "20230229", "20240431", "20240302", "00000101", "２０２４０２２９"):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    parse_trade_date(invalid)


class JournalStoreTests(unittest.TestCase):
    def test_duplicate_save_revision_pagination_restart_and_isolation(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "languages.db"
            store = TradeJournalStore(path)
            store.initialize()
            self.assertFalse(store.page(42, 0).entries)
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(lambda _: store.add(42, "one-draft", spot()), range(8)))
            self.assertEqual(store.stats(42).count, 1)
            # A separate trade with the same numbers is valid.
            store.add(42, "another-draft", spot())
            store.add(99, "one-draft", spot("ethereum"))
            for day in range(1, 6):
                store.add(42, f"march-{day}", spot(traded_on=date(2024, 3, day)))
            store = TradeJournalStore(path)
            store.initialize()
            self.assertEqual(store.stats(42).count, 7)
            self.assertEqual([entry.trade.traded_on.day for entry in store.page(42, 0).entries], [5, 4, 3, 2, 1])
            second = store.page(42, 1)
            self.assertEqual(second.pages, 2)
            self.assertEqual(len(second.entries), 2)
            newest, oldest = second.entries
            self.assertGreater(newest.id, oldest.id)
            self.assertEqual(store.page(42, 99), second)
            self.assertIsNone(store.get(99, newest.id))
            self.assertFalse(store.update(99, newest.id, spot()))
            self.assertFalse(store.delete(99, newest.id))
            replacement = replace(newest.trade, coin_id="solana", traded_on=date(2024, 3, 10), quantity=Decimal("0.125"))
            self.assertTrue(store.update(42, newest.id, replacement))
            self.assertEqual(store.page(42, 0).entries[0].trade, replacement)
            self.assertTrue(store.delete(42, newest.id))
            self.assertFalse(store.delete(42, newest.id))
            self.assertEqual(store.stats(42).count, 6)
            self.assertEqual(store.stats(99).count, 1)
