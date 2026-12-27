import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from rvx_bot.portfolio import Holding, portfolio_totals, position_value
from rvx_bot.portfolio_store import PORTFOLIO_LIMIT, PortfolioStore


class PortfolioValueTests(unittest.TestCase):
    def test_requested_btc_eth_and_total_examples(self):
        btc = position_value(Holding("bitcoin", Decimal("0.01"), Decimal("40000")), Decimal("50000"))
        eth = position_value(Holding("ethereum", Decimal("2"), Decimal("2000")), Decimal("1800"))
        self.assertEqual((btc.value, btc.invested, btc.pnl, btc.roi), (500, 400, 100, 25))
        self.assertEqual((eth.value, eth.invested, eth.pnl, eth.roi), (3600, 4000, -400, -10))
        totals = portfolio_totals([btc, eth])
        self.assertEqual(totals.missing, 0)
        self.assertEqual(totals.invested, 4400)
        self.assertEqual((totals.priced.value, totals.priced.pnl), (4100, -300))
        self.assertEqual(totals.priced.roi.quantize(Decimal("0.01")), Decimal("-6.82"))

    def test_missing_price_excludes_the_position_from_pnl_but_keeps_cost(self):
        btc = position_value(Holding("bitcoin", Decimal("0.01"), Decimal("40000")), Decimal("50000"))
        holding = Holding("ethereum", Decimal("2"), Decimal("2000"))
        for price in (None, Decimal("0"), Decimal("-1"), Decimal("NaN")):
            with self.subTest(price=price):
                missing = position_value(holding, price)
                self.assertIsNone(missing.pnl)
                totals = portfolio_totals([btc, missing])
                self.assertEqual(totals.invested, 4400)
                self.assertEqual(totals.missing, 1)
                self.assertEqual((totals.priced.value, totals.priced.pnl, totals.priced.roi), (500, 100, 25))
                self.assertIsNone(portfolio_totals([missing]).priced)

    def test_zero_negative_and_nonfinite_inputs_are_rejected(self):
        for value in (Decimal("0"), Decimal("-0.1"), Decimal("NaN"), Decimal("Infinity")):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    Holding("bitcoin", value, Decimal("1"))
                with self.assertRaises(ValueError):
                    Holding("bitcoin", Decimal("1"), value)


class PortfolioStoreTests(unittest.TestCase):
    def test_limit_duplicate_isolation_and_persistence(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "languages.db"
            store = PortfolioStore(path)
            store.initialize()

            def add(index):
                return store.add(42, Holding(f"coin-{index}", Decimal("0.000000000001"), Decimal("999999999999.999999999999")))

            with ThreadPoolExecutor(max_workers=4) as pool:
                outcomes = list(pool.map(add, range(24)))
            self.assertEqual(outcomes.count("saved"), PORTFOLIO_LIMIT)
            self.assertEqual(outcomes.count("limit"), 4)
            original = store.holdings(42)[0]
            self.assertEqual(original.quantity, Decimal("0.000000000001"))
            self.assertEqual(original.buy_price, Decimal("999999999999.999999999999"))
            edited = Holding(original.coin_id, Decimal("1.23"), Decimal("700"))
            self.assertEqual(store.add(42, edited), "duplicate")
            self.assertFalse(store.update(51, edited))
            self.assertFalse(store.delete(51, edited.coin_id))
            self.assertEqual(store.add(51, edited), "saved")
            self.assertTrue(store.update(42, edited))

            reopened = PortfolioStore(path)
            reopened.initialize()
            self.assertIn(edited, reopened.holdings(42))
            self.assertTrue(reopened.delete(42, edited.coin_id))
            self.assertFalse(reopened.update(42, edited))
            self.assertEqual(reopened.holdings(51), [edited])
            self.assertEqual(len(reopened.holdings(42)), 19)
