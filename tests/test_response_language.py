from unittest import TestCase

from rvx_bot.response_language import has_wrong_language


class ResponseLanguageTests(TestCase):
    def test_clear_russian_and_ukrainian_prose_are_distinguished(self):
        russian = ("Цена выросла после публикации новых данных.",)
        ukrainian = ("Ціна зросла після публікації нових даних.",)
        self.assertFalse(has_wrong_language(russian, "Russian"))
        self.assertFalse(has_wrong_language(ukrainian, "Ukrainian"))
        for language, fields in (("Russian", ukrainian), ("Ukrainian", russian), ("English", russian), ("English", ukrainian)):
            with self.subTest(language=language, fields=fields):
                self.assertTrue(has_wrong_language(fields, language))

    def test_mixed_prose_is_detected_in_a_single_section_or_across_fields(self):
        for language, fields in (
            ("Russian", ("Цена выросла.", "The market has reacted to the announcement.")),
            ("Ukrainian", ("Ринок зріс, але цена выросла после отчёта.",)),
            ("Russian", ("Цена выросла, але інвестори очікують нових даних.",)),
            ("English", ("The market reacted after the report.", "Рынок вырос после публикации данных.")),
        ):
            with self.subTest(language=language, fields=fields):
                self.assertTrue(has_wrong_language(fields, language))

    def test_neutral_fragments_proper_names_tickers_and_technical_terms_are_allowed(self):
        neutral = (
            "Bitcoin, Київстар, Apple Inc., Московская Биржа",
            "BTC ETF +12,5%",
            "funding rate, proof of stake, P&L",
            "OK. 2026. https://example.org/russian-prices",
            "Контекст",
        )
        for language in ("Russian", "Ukrainian", "English"):
            with self.subTest(language=language):
                self.assertFalse(has_wrong_language(neutral, language))
        self.assertFalse(has_wrong_language(("Ставка funding rate може змінюватися.",), "Ukrainian"))
        self.assertFalse(has_wrong_language(
            ("Інвестори зібрались, але ціни залишились незмінними. Apple Inc., BTC ETF та Київстар: +12,5%.",),
            "Ukrainian",
        ))
        self.assertFalse(has_wrong_language(("The company Київстар is listed on Nasdaq.",), "English"))
