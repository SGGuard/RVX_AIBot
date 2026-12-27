import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Company:
    ticker: str
    cik: int
    name: str
    exchange: str = "Nasdaq"


# SEC https://www.sec.gov/files/company_tickers_exchange.json
COMPANIES = {
    company.ticker: company for company in (
        Company("AAPL", 320193, "Apple Inc."),
        Company("MSFT", 789019, "Microsoft Corporation"),
        Company("NVDA", 1045810, "NVIDIA Corporation"),
        Company("AMZN", 1018724, "Amazon.com, Inc."),
        Company("GOOGL", 1652044, "Alphabet Inc."),
        Company("META", 1326801, "Meta Platforms, Inc."),
        Company("TSLA", 1318605, "Tesla, Inc."),
    )
}
REPORT_FORMS = ("10-K", "10-Q", "8-K")
ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
DOCUMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.(?:htm|html)", re.IGNORECASE)
REVENUE_TAGS = (
    "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
)
INCOME_TAGS = ("NetIncomeLoss", "ProfitLoss")


def _date(value: object) -> date | None:
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    return None


def _column(row: dict, name: str, index: int) -> object:
    column = row.get(name)
    return column[index] if isinstance(column, list) and index < len(column) else None


@dataclass(frozen=True)
class Filing:
    form: str
    accession: str
    filed: date
    period_end: date | None
    url: str


def filings_from(company: Company, submissions: dict) -> tuple[Filing, ...]:
    block = submissions.get("filings")
    recent = block.get("recent") if isinstance(block, dict) else None
    forms = recent.get("form") if isinstance(recent, dict) else None
    if not isinstance(forms, list):
        raise ValueError("SEC submissions lack recent filings")
    result = []
    for index, form in enumerate(forms):
        if form not in (*REPORT_FORMS, "10-K/A"):
            continue
        accession = _column(recent, "accessionNumber", index)
        filed = _date(_column(recent, "filingDate", index))
        if not isinstance(accession, str) or not ACCESSION.fullmatch(accession) or filed is None:
            continue
        document = _column(recent, "primaryDocument", index)
        if not isinstance(document, str) or not DOCUMENT.fullmatch(document):
            document = f"{accession}-index.htm"
        directory = accession.replace("-", "")
        url = f"https://www.sec.gov/Archives/edgar/data/{company.cik}/{directory}/{document}"
        result.append(Filing(form, accession, filed, _date(_column(recent, "reportDate", index)), url))
    return tuple(result)


@dataclass(frozen=True)
class AnnualReport:
    original: Filing
    source: Filing
    start: date | None
    revenue: Decimal | None
    income: Decimal | None
    revenue_tag: str | None
    income_tag: str | None


def _facts_for_tag(gaap: dict, tag: str, filing: Filing) -> set[tuple[date, Decimal]]:
    concept = gaap.get(tag)
    units = concept.get("units") if isinstance(concept, dict) else None
    records = units.get("USD") if isinstance(units, dict) else None
    if not isinstance(records, list) or filing.period_end is None:
        return set()
    results = set()
    for fact in records:
        if not isinstance(fact, dict) or (
            fact.get("accn") != filing.accession or fact.get("form") != filing.form or fact.get("fp") != "FY"
            or _date(fact.get("end")) != filing.period_end or _date(fact.get("filed")) != filing.filed
        ):
            continue
        start = _date(fact.get("start"))
        raw = fact.get("val")
        # Full-year intervals include 52/53-week filers and exclude short transition periods.
        if start is None or not 350 <= (filing.period_end - start).days + 1 <= 380:
            continue
        if type(raw) not in (int, Decimal):
            continue
        value = Decimal(raw)
        if value.is_finite():
            results.add((start, value))
    return results


def _metric_rows(
    gaap: dict, tags: tuple[str, ...], filing: Filing,
) -> tuple[str | None, set[tuple[date, Decimal]]]:
    first_tag = None
    rows: set[tuple[date, Decimal]] = set()
    for tag in tags:
        candidates = _facts_for_tag(gaap, tag, filing)
        if not candidates:
            continue
        if tag == tags[0]:
            # Prefer the broad revenue total or the reported net income over narrower fallback tags.
            return tag, candidates
        first_tag = first_tag or tag
        rows.update(candidates)
    return first_tag, rows


def _annual_for(original: Filing, filing: Filing, gaap: dict) -> AnnualReport:
    revenue_tag, revenues = _metric_rows(gaap, REVENUE_TAGS, filing)
    income_tag, incomes = _metric_rows(gaap, INCOME_TAGS, filing)
    starts = {start for start, _ in revenues | incomes}
    if len(starts) != 1:
        return AnnualReport(original, filing, None, None, None, None, None)
    start = next(iter(starts))
    revenue = next(iter(revenues))[1] if len(revenues) == 1 else None
    income = next(iter(incomes))[1] if len(incomes) == 1 else None
    return AnnualReport(original, filing, start, revenue, income, revenue_tag, income_tag)


def _comparable(original: AnnualReport, amendment: AnnualReport) -> bool:
    return (
        original.revenue is not None and original.income is not None
        and amendment.revenue is not None and amendment.income is not None
        and (amendment.start, amendment.revenue_tag, amendment.income_tag)
        == (original.start, original.revenue_tag, original.income_tag)
    )


def annual_report(filings: tuple[Filing, ...], facts: dict) -> AnnualReport | None:
    originals = [filing for filing in filings if filing.form == "10-K" and filing.period_end is not None]
    if not originals:
        return None
    original = max(originals, key=lambda filing: (filing.period_end, filing.filed))
    taxonomy = facts.get("facts")
    gaap = taxonomy.get("us-gaap") if isinstance(taxonomy, dict) else None
    gaap = gaap if isinstance(gaap, dict) else {}
    base = _annual_for(original, original, gaap)
    amendments = sorted(
        (filing for filing in filings if filing.form == "10-K/A"
         and filing.period_end == original.period_end and filing.filed >= original.filed),
        key=lambda filing: filing.filed, reverse=True,
    )
    for filing in amendments:
        candidate = _annual_for(original, filing, gaap)
        if _comparable(base, candidate):
            return candidate
    return base
