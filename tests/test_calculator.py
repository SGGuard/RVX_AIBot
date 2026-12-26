from decimal import Decimal
from unittest import TestCase

from rvx_bot.calculator import average_purchase, format_value, parse_value, price_change, spot_trade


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
