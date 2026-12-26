from decimal import Decimal
from unittest import TestCase

from rvx_bot.numeric_checks import ChangeCheck, check_changes, format_checks


class NumericChecksTests(TestCase):
    def test_token_growth_preserves_the_reported_value_as_a_quote(self):
        result, = check_changes("Токен X: $0,80 → $1,00, заявлено +35%.")
        self.assertEqual(result, ChangeCheck("$0,80", "$1,00", Decimal("25"), conflicting_claim="+35%"))
        self.assertEqual(format_checks((result,), "ru"), (
            "Проверка расчёта\n$0,80 → $1,00: +25%. В сообщении заявлено: +35%."
        ))

    def test_rate_delta_uses_three_distinct_measures(self):
        result, = check_changes("Безработица: 12% → 9%.")
        self.assertEqual(result.percentage_points, Decimal("-3"))
        self.assertEqual(result.basis_points, Decimal("-300"))
        self.assertEqual(result.relative, Decimal("-25"))
        self.assertIn("−3 в.п. (−300 б.п.); −25% від початкового значення", format_checks((result,), "uk"))
        self.assertIn("−3 pp (−300 bp); −25% relative to the original value", format_checks((result,), "en"))

    def test_claims_compare_only_matching_measures_and_displayed_precision(self):
        for text, conflict in (
            ("Unemployment fell from 12% to 9%, reported −3 percentage points.", None),
            ("Unemployment fell from 12% to 9%, reported −300 bps.", None),
            ("Unemployment fell from 12% to 9%, reported −3%.", "−3%"),
            ("Безробіття з 12% до 9%, заявлено −2 в.п.", "−2 в.п."),
            ("Вартість з €20 до €30, заявлено +40%.", "+40%"),
            ("Price from $0.30 to $0.40 (+33%).", None),
            ("Price from $0.30 to $0.40 (+33.0%).", "+33.0%"),
            ("Price from $40 to $20 by 50%.", None),
            ("Price from $40 to $20 by +50%.", "+50%"),
        ):
            with self.subTest(text=text):
                result, = check_changes(text)
                self.assertEqual(result.conflicting_claim, conflict)

    def test_decimal_signs_units_and_zero_base(self):
        for text, expected in (
            ("Charge fell from USD 10 to USD 9.", Decimal("-10")),
            ("Маса зросла з 1,5 кг до 2,25 кг.", Decimal("50")),
            ("Balance: −$20 → −$10.", Decimal("-50")),
            ("Token: $0.080 -> $0.100.", Decimal("25")),
            ("Rate: +2.5% → −0,5%.", Decimal("-120")),
        ):
            with self.subTest(text=text):
                result, = check_changes(text)
                self.assertEqual(result.relative, expected)
        self.assertEqual(check_changes("Price: $0 → $1, claimed +100%."), ())
        result, = check_changes("Rate: 0% → 2.75%, claimed +200 bp.")
        self.assertIsNone(result.relative)
        self.assertEqual(result.basis_points, Decimal("275"))
        self.assertEqual(result.conflicting_claim, "+200 bp")
        self.assertIn("+2.75 pp (+275 bp)", format_checks((result,), "en"))

    def test_does_not_pair_unrelated_values_currencies_periods_or_units(self):
        samples = (
            "Apple revenue $80; Microsoft revenue $100; the index added 35%.",
            "USD 80 → EUR 100, claimed +35%.",
            "Ціна $80 → €100, заявлено +35%.",
            "Доля: 12% → 9 кг.",
            "Выручка: $1,20 → $2,00 млрд.",
            "From $80 in 2024 to $100 in 2025, claimed +35%.",
            "Monthly growth 12% → 9% annualized.",
            "Q1: 12% → Q2: 9%.",
            "Q1 12% → 9% Q2.",
            "Monthly and quarterly rates: 12% → 9%.",
            "Price ranges from $80 to $100.",
            "Available from 10 to 20.",
            "Ticket price from $80 to $100.",
            "Price from $1,000 to $1,250, claimed 35%.",
            "ВВП +4,3% в годовом пересчёте против +2,2%; оценка прироста снижена на $5,2 млрд до $200,9 млрд.",
            "ЕЦБ: 2,75%, 2,90%, 3,15%.",
            "BTC: 60% предложения в убытке.",
            "Algorand: исследование Q-Day.",
        )
        for text in samples:
            with self.subTest(text=text):
                self.assertEqual(check_changes(text), ())

    def test_conflicts_take_priority_when_the_message_has_multiple_transitions(self):
        result = check_changes("A: $1 → $2. B: $3 → $4. C: $5 → $6. D: $1 → $2, claimed +50%.")
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0].conflicting_claim, "+50%")
