from decimal import Decimal
from unittest import TestCase

from rvx_bot.calculator import average_purchase, format_value, parse_value, price_change, risk_position, spot_trade


D = Decimal


class CalculatorTests(TestCase):
    def test_price_change_positive_negative_and_zero_final_price(self):
        for initial, final, amount, percent in (
            ("0.80", "1.00", "0.20", "25"),
            ("100", "75", "-25", "-25"),
            ("100", "0", "-100", "-100"),
        ):
            with self.subTest(initial=initial, final=final):
                result = price_change(D(initial), D(final))
                self.assertEqual(result.amount, D(amount))
                self.assertEqual(result.percent, D(percent))
        with self.assertRaises(ValueError):
            price_change(D("0"), D("1"))

    def test_spot_fees_use_quote_currency_and_roi_uses_total_purchase_cost(self):
        result = spot_trade(D("100"), D("110"), D("2"), D("0.1"), D("0.1"))
        self.assertEqual((result.cost, result.proceeds, result.fees, result.pnl), (
            D("200.20"), D("219.78"), D("0.42"), D("19.58"),
        ))
        self.assertEqual(format_value(result.roi, "en", places=2), "≈9.78")
        loss = spot_trade(D("100"), D("75"), D("2"), D("0"), D("0"))
        self.assertEqual(loss.pnl, D("-50"))
        self.assertEqual(loss.roi, D("-25"))
        with self.assertRaises(ValueError):
            spot_trade(D("100"), D("110"), D("0"), D("0"), D("0"))
        for fee in (D("-100"), D("101"), D("NaN"), D("Infinity")):
            with self.subTest(fee=fee), self.assertRaises(ValueError):
                spot_trade(D("100"), D("110"), D("1"), fee, D("0"))

    def test_average_is_weighted_by_quantity(self):
        result = average_purchase([D("100"), D("2"), D("130"), D("1")])
        self.assertEqual((result.total, result.quantity, result.price), (D("330"), D("3"), D("110")))
        for values in ([], [D("1")], [D("1"), D("0")], [D("1"), D("1")] * 21):
            with self.subTest(values=values), self.assertRaises(ValueError):
                average_purchase(values)

    def test_decimal_formats_and_field_boundaries(self):
        for text, field, value in (
            ("0,80", "initial", "0.8"), ("+.125", "quantity", "0.125"),
            ("0", "final", "0"), ("0", "sell", "0"), ("0", "buy_fee", "0"), ("100", "sell_fee", "100"),
            ("999999999999,999999999999", "buy", "999999999999.999999999999"),
        ):
            with self.subTest(text=text, field=field):
                self.assertEqual(parse_value(text, field), D(value))
        for text in ("-1", "−1", "1e3", "NaN", "Infinity", "0,8.0", "10%", "1 000", "$20",
                     "1" * 100, "1000000000000", "0.0000000000001", " " * 33 + "1"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_value(text, "initial")
        for field in ("buy", "initial", "quantity"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                parse_value("0", field)
        with self.assertRaises(ValueError):
            parse_value("100.01", "buy_fee")
        self.assertEqual(format_value(D("-19.580"), "uk", signed=True), "−19,58")

    def test_risk_and_deposit_limited_examples(self):
        result = risk_position(D("1000"), D("1"), D("100"), D("95"), D("110"))
        self.assertEqual((result.risk_budget, result.quantity, result.cost, result.stop_loss), (10, 2, 200, 10))
        self.assertEqual((result.profit, result.reward_per_risk), (20, 2))
        self.assertFalse(result.deposit_limited)

        limited = risk_position(D("1000"), D("5"), D("100"), D("99"))
        self.assertEqual((limited.risk_budget, limited.quantity, limited.cost, limited.stop_loss), (50, 10, 1000, 10))
        self.assertTrue(limited.deposit_limited)
        self.assertIsNone(limited.profit)
        self.assertIsNone(limited.reward_per_risk)

    def test_risk_fees_match_spot_at_both_exit_prices_and_quantity_rounds_down(self):
        result = risk_position(D("1000"), D("1"), D("100"), D("95"), D("110"), D("1"), D("1"))
        self.assertEqual(result.quantity, D("1.438848920863"))
        at_stop = spot_trade(D("100"), D("95"), result.quantity, D("1"), D("1"))
        at_take = spot_trade(D("100"), D("110"), result.quantity, D("1"), D("1"))
        self.assertEqual(result.cost, at_stop.cost)
        self.assertEqual(result.stop_loss, -at_stop.pnl)
        self.assertEqual(result.profit, at_take.pnl)
        self.assertEqual(result.reward_per_risk.quantize(D("0.0001")), D("1.1367"))
        self.assertLessEqual(result.stop_loss, result.risk_budget)
        larger = spot_trade(D("100"), D("95"), result.quantity + D("0.000000000001"), D("1"), D("1"))
        self.assertGreater(-larger.pnl, result.risk_budget)

        capped = risk_position(D("1000"), D("100"), D("100"), D("99"), buy_fee=D("1"))
        self.assertEqual(capped.quantity, D("9.900990099009"))
        self.assertTrue(capped.deposit_limited)
        self.assertLessEqual(capped.cost, D("1000"))

    def test_risk_omits_positive_ratio_for_unprofitable_take_or_zero_position(self):
        net_loss = risk_position(D("1000"), D("1"), D("100"), D("95"), D("101"), D("1"), D("1"))
        self.assertLess(net_loss.profit, 0)
        self.assertIsNone(net_loss.reward_per_risk)
        flat = risk_position(D("1000"), D("1"), D("100"), D("95"), D("200"), D("0"), D("50"))
        self.assertEqual(flat.profit, 0)
        self.assertIsNone(flat.reward_per_risk)
        tiny = risk_position(D("0.000000000001"), D("1"), D("100"), D("95"), D("110"))
        self.assertEqual((tiny.quantity, tiny.cost, tiny.stop_loss, tiny.profit), (0, 0, 0, 0))
        self.assertIsNone(tiny.reward_per_risk)

    def test_risk_rejects_invalid_geometry_and_ranges(self):
        invalid = (
            (0, "0"), (0, "NaN"), (1, "0"), (1, "100.01"), (2, "-1"), (2, "Infinity"),
            (3, "0"), (3, "100"), (3, "101"), (4, "100"), (4, "99"), (4, "0"),
            (5, "-1"), (5, "100"), (6, "100"), (6, "NaN"),
        )
        for index, bad in invalid:
            args = list(map(D, ("1000", "1", "100", "95", "110", "0", "0")))
            args[index] = D(bad)
            with self.subTest(index=index, bad=bad), self.assertRaises(ValueError):
                risk_position(*args)
