import asyncio
import unittest
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from rvx_bot.sec_edgar import CACHE_SECONDS, REQUEST_SPACING, SecReports
from rvx_bot.sec_filings import COMPANIES, annual_report, filings_from


CIK = 320193
ANNUAL = "0000320193-23-000106"
AMENDED = "0000320193-23-000120"
QUARTER = "0000320193-24-000006"
CURRENT = "0000320193-24-000003"


def submissions(cik=CIK, *, amendment=False):
    columns = dict(
        form=["10-Q", "8-K", "10-K"],
        accessionNumber=[QUARTER, CURRENT, ANNUAL],
        filingDate=["2024-02-02", "2024-01-29", "2023-11-03"],
        reportDate=["2023-12-30", "2024-01-29", "2023-09-30"],
        primaryDocument=["aapl-q.htm", "aapl-current.htm", "aapl-annual.htm"],
    )
    if amendment:
        for key, value in zip(columns, ("10-K/A", AMENDED, "2023-11-20", "2023-09-30", "aapl-amended.htm")):
            columns[key].append(value)
    return {"cik": f"{cik:010d}", "filings": {"recent": columns}}


def annual_fact(value, **overrides):
    return {
        "start": "2022-09-25", "end": "2023-09-30", "val": value, "accn": ANNUAL,
        "fp": "FY", "form": "10-K", "filed": "2023-11-03", **overrides,
    }


def facts(cik=CIK, revenue=None, income=None):
    return {"cik": cik, "facts": {"us-gaap": {
        "RevenueFromContractWithCustomerExcludingAssessedTax": {
            "units": {"USD": [annual_fact(383_285_000_000)] if revenue is None else revenue},
        },
        "NetIncomeLoss": {"units": {"USD": [annual_fact(96_995_000_000)] if income is None else income}},
    }}}


class AnnualReportTests(unittest.TestCase):
    def setUp(self):
        self.company = COMPANIES["AAPL"]

    def test_directory_entries_match_the_sec_ticker_cik_mappings(self):
        self.assertEqual({ticker: (entry.cik, entry.exchange) for ticker, entry in COMPANIES.items()}, {
            "AAPL": (320193, "Nasdaq"), "MSFT": (789019, "Nasdaq"), "NVDA": (1045810, "Nasdaq"),
            "AMZN": (1018724, "Nasdaq"), "GOOGL": (1652044, "Nasdaq"), "META": (1326801, "Nasdaq"),
            "TSLA": (1318605, "Nasdaq"),
        })

    def test_53_week_year_ignores_quarters_comparatives_and_other_accessions(self):
        filings = filings_from(self.company, submissions())
        revenue = [
            annual_fact(123, form="10-Q", fp="Q4", start="2023-07-01"),
            annual_fact(456, end="2022-09-24", start="2021-09-26"),
            annual_fact(789, accn=QUARTER),
            annual_fact(999, start="2023-01-01"),
            annual_fact(100, frame="CY2022"),
            annual_fact(100),
        ]
        report = annual_report(filings, facts(revenue=revenue))
        self.assertEqual(report.start, date(2022, 9, 25))
        self.assertEqual(report.original.period_end, date(2023, 9, 30))
        self.assertEqual(report.original.filed, date(2023, 11, 3))
        self.assertEqual((report.revenue, report.income), (Decimal(100), Decimal(96_995_000_000)))
        self.assertEqual(report.original.url, "https://www.sec.gov/Archives/edgar/data/320193/000032019323000106/aapl-annual.htm")
        self.assertEqual([entry.form for entry in filings], ["10-Q", "8-K", "10-K"])

    def test_mismatched_periods_and_conflicting_values_stay_unknown(self):
        filings = filings_from(self.company, submissions())
        report = annual_report(filings, facts(income=[annual_fact(10, start="2022-10-02")]))
        self.assertIsNone(report.start)
        self.assertIsNone(report.revenue)
        self.assertIsNone(report.income)
        report = annual_report(filings, facts(revenue=[annual_fact(10), annual_fact(20)]))
        self.assertIsNone(report.revenue)
        self.assertEqual(report.income, Decimal(96_995_000_000))

    def test_missing_exact_accession_or_usd_never_fills_from_another_report(self):
        filings = filings_from(self.company, submissions())
        payload = facts(income=[annual_fact(10, accn=QUARTER)])
        payload["facts"]["us-gaap"]["RevenueFromContractWithCustomerExcludingAssessedTax"]["units"] = {"EUR": [annual_fact(10)]}
        report = annual_report(filings, payload)
        self.assertIsNone(report.revenue)
        self.assertIsNone(report.income)
        report = annual_report(filings, facts(revenue=[annual_fact(0)], income=[annual_fact(-12)]))
        self.assertEqual((report.revenue, report.income), (0, -12))

    def test_complete_comparable_amendment_only(self):
        filings = filings_from(self.company, submissions(amendment=True))
        changes = {"accn": AMENDED, "filed": "2023-11-20", "form": "10-K/A"}
        base_revenue, base_income = annual_fact(100), annual_fact(10)
        revised_revenue, revised_income = annual_fact(150, **changes), annual_fact(15, **changes)
        for income in ([], [annual_fact(15, start="2022-10-02", **changes)]):
            with self.subTest(income=income):
                report = annual_report(filings, facts(revenue=[base_revenue, revised_revenue], income=[base_income, *income]))
                self.assertEqual((report.source.accession, report.revenue, report.income), (ANNUAL, 100, 10))
        report = annual_report(filings, facts(revenue=[base_revenue, revised_revenue], income=[base_income, revised_income]))
        self.assertEqual((report.source.accession, report.revenue, report.income), (AMENDED, 150, 15))
        self.assertEqual(report.original.accession, ANNUAL)

    def test_bad_primary_document_falls_back_to_the_official_filing_index(self):
        payload = submissions()
        payload["filings"]["recent"]["primaryDocument"][0] = "https://example.invalid/not-a-filing.htm"
        quarter = filings_from(self.company, payload)[0]
        self.assertEqual(quarter.url, f"https://www.sec.gov/Archives/edgar/data/320193/{QUARTER.replace('-', '')}/{QUARTER}-index.htm")


class SecCacheTests(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def respond(request):
        cik = int(request.url.path.rsplit("CIK", 1)[1].removesuffix(".json"))
        return httpx.Response(200, json=submissions(cik) if request.url.path.startswith("/submissions/") else facts(cik))

    async def test_shared_hour_cache_and_parallel_requests_for_same_cik(self):
        calls = []
        clock = SimpleNamespace(monotonic=lambda: now, time=lambda: 1_700_000_000)
        now = 100.0

        def respond(request):
            calls.append(request)
            return self.respond(request)

        with self.mock_clock(clock):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(respond), headers={"User-Agent": "RVX_AIBot sec-contact@example.test"},
            ) as client:
                reports = SecReports(client)
                company = COMPANIES["AAPL"]
                self.assertEqual(len(calls), 0)
                results = await asyncio.gather(*(reports.company_report(company) for _ in range(6)))
                self.assertTrue(all(report is results[0] for report in results))
                self.assertEqual([request.url.path for request in calls], [
                    "/submissions/CIK0000320193.json", "/api/xbrl/companyfacts/CIK0000320193.json",
                ])
                self.assertTrue(all(call.headers["User-Agent"] == "RVX_AIBot sec-contact@example.test" for call in calls))
                now += CACHE_SECONDS - 1
                self.assertIs(await reports.company_report(company), results[0])
                self.assertEqual(len(calls), 2)
                now += 1
                self.assertIsNot(await reports.company_report(company), results[0])
                self.assertEqual(len(calls), 4)

    @contextmanager
    def mock_clock(self, clock):
        with patch("rvx_bot.sec_edgar.time", clock), patch("rvx_bot.sec_edgar.REQUEST_SPACING", 0):
            yield

    async def test_different_companies_share_one_request_rate_limit(self):
        calls = []
        loop = asyncio.get_running_loop()

        def respond(request):
            calls.append(loop.time())
            return self.respond(request)

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            reports = SecReports(client)
            results = await asyncio.gather(*(reports.company_report(COMPANIES[ticker]) for ticker in ("AAPL", "MSFT")))
        self.assertTrue(all(report is not None and not report.partial for report in results))
        self.assertEqual(len(calls), 4)
        self.assertTrue(all(later - earlier >= REQUEST_SPACING - 0.015 for earlier, later in zip(calls, calls[1:])))

    async def test_403_429_503_timeout_and_bad_payload_have_no_immediate_retry(self):
        for failure in (403, 429, 503, "timeout", "invalid", "mismatched"):
            with self.subTest(failure=failure):
                calls = []

                def respond(request):
                    calls.append(request)
                    if failure == "timeout":
                        raise httpx.ReadTimeout("contact-check-placeholder")
                    if failure == "invalid":
                        return httpx.Response(200, text="not JSON")
                    if failure == "mismatched":
                        return httpx.Response(200, json=submissions(cik=1))
                    return httpx.Response(failure, headers={"Retry-After": "900"})

                async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                    reports = SecReports(client)
                    with self.assertLogs("rvx_bot", level="WARNING") as logs:
                        self.assertIsNone(await reports.company_report(COMPANIES["AAPL"]))
                    self.assertNotIn("contact-check-placeholder", str(logs.output))
                    self.assertIsNone(await reports.company_report(COMPANIES["AAPL"]))
                    if failure in {403, 429}:
                        self.assertIsNone(await reports.company_report(COMPANIES["NVDA"]))
                    self.assertEqual(len(calls), 1)

    async def test_partial_payload_and_failed_refresh_use_appropriate_cached_values(self):
        events = []
        now = 1000.0
        clock = SimpleNamespace(monotonic=lambda: now, time=lambda: 1_700_000_000)

        def respond(request):
            events.append(request)
            if request.url.path.startswith("/api/") and (now >= 1000 + CACHE_SECONDS or "0000789019" in request.url.path):
                return httpx.Response(503)
            return self.respond(request)

        with self.mock_clock(clock):
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                reports = SecReports(client)
                fresh = await reports.company_report(COMPANIES["AAPL"])
                with self.assertLogs("rvx_bot", level="WARNING"):
                    partial = await reports.company_report(COMPANIES["MSFT"])
                self.assertTrue(partial.partial)
                self.assertIn("10-Q", partial.recent)
                self.assertIsNone(partial.annual.revenue)
                self.assertIs(partial, await reports.company_report(COMPANIES["MSFT"]))
                now += CACHE_SECONDS
                with self.assertLogs("rvx_bot", level="WARNING"):
                    stale = await reports.company_report(COMPANIES["AAPL"])
                self.assertTrue(stale.stale)
                self.assertEqual(stale.received_at, fresh.received_at)
                self.assertEqual(stale.annual, fresh.annual)
                self.assertEqual(await reports.company_report(COMPANIES["AAPL"]), stale)
                self.assertEqual(len(events), 6)
