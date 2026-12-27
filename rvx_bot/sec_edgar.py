import asyncio
import logging
import math
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime

import httpx

from .sec_filings import AnnualReport, Company, Filing, REPORT_FORMS, annual_report, filings_from


logger = logging.getLogger("rvx_bot")
SEC_ORIGIN = "https://data.sec.gov"
CACHE_SECONDS = 3600
FAILURE_COOLDOWN = 300
REQUEST_SPACING = 0.5
REQUEST_TIMEOUT = 8


@dataclass(frozen=True)
class CompanyReport:
    received_at: datetime
    annual: AnnualReport | None
    recent: dict[str, Filing]
    partial: bool = False
    stale: bool = False


def _checked_payload(response: httpx.Response, cik: int, required: str) -> dict:
    payload = response.json(parse_float=Decimal)
    if not isinstance(payload, dict) or not isinstance(payload.get(required), dict):
        raise ValueError("Invalid SEC payload")
    identity = payload.get("cik")
    if type(identity) not in (int, str) or not str(identity).isascii() or not str(identity).isdecimal() or int(identity) != cik:
        raise ValueError("SEC payload returned a different CIK")
    return payload


def _report(filings: tuple[Filing, ...], facts: dict, *, partial: bool = False) -> CompanyReport:
    recent = {}
    for form in REPORT_FORMS:
        matches = [entry for entry in filings if entry.form == form]
        if matches:
            recent[form] = max(matches, key=lambda entry: entry.filed)
    return CompanyReport(datetime.now(timezone.utc), annual_report(filings, facts), recent, partial=partial)


def _retry_after(value: str) -> float:
    try:
        seconds = float(value)
        return max(FAILURE_COOLDOWN, seconds) if math.isfinite(seconds) else FAILURE_COOLDOWN
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
            return max(FAILURE_COOLDOWN, retry_at.timestamp() - time.time())
        except (TypeError, ValueError, OverflowError, OSError):
            return FAILURE_COOLDOWN


class SecReports:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client
        self._request_lock = asyncio.Lock()
        self._next_request_at = 0.0
        self._blocked_until = 0.0
        self._company_locks: dict[int, asyncio.Lock] = {}
        self._cache: dict[int, CompanyReport] = {}
        self._valid_until: dict[int, float] = {}

    async def _request(self, path: str, cik: int, required: str) -> dict | None:
        try:
            # The shared lock covers request starts and updates to the SEC-wide cooldown.
            async with self._request_lock:
                now = time.monotonic()
                if now < self._blocked_until:
                    return None
                if now < self._next_request_at:
                    await asyncio.sleep(self._next_request_at - now)
                self._next_request_at = time.monotonic() + REQUEST_SPACING
                response = await asyncio.wait_for(self.client.get(SEC_ORIGIN + path), REQUEST_TIMEOUT)
                if response.status_code in {403, 429}:
                    self._blocked_until = time.monotonic() + _retry_after(response.headers.get("Retry-After", ""))
                response.raise_for_status()
            return await asyncio.to_thread(_checked_payload, response, cik, required)
        except httpx.HTTPStatusError as error:
            logger.warning("SEC EDGAR request unavailable status=%d", error.response.status_code)
        except (asyncio.TimeoutError, httpx.RequestError, ValueError, InvalidOperation) as error:
            logger.warning("SEC EDGAR request unavailable (%s)", type(error).__name__)
        return None

    async def company_report(self, company: Company) -> CompanyReport | None:
        cik = company.cik
        lock = self._company_locks.setdefault(cik, asyncio.Lock())
        async with lock:
            previous = self._cache.get(cik)
            if time.monotonic() < self._valid_until.get(cik, 0):
                return previous
            self._valid_until[cik] = time.monotonic() + FAILURE_COOLDOWN
            filename = f"CIK{cik:010d}.json"
            submissions = await self._request(f"/submissions/{filename}", cik, "filings")
            if submissions is None:
                return self._stale(cik, previous)
            try:
                filings = await asyncio.to_thread(filings_from, company, submissions)
            except ValueError:
                return self._stale(cik, previous)

            facts = await self._request(f"/api/xbrl/companyfacts/{filename}", cik, "facts")
            if facts is None and previous is not None and not previous.partial:
                return self._stale(cik, previous)
            result = await asyncio.to_thread(_report, filings, facts or {}, partial=facts is None)
            self._cache[cik] = result
            self._valid_until[cik] = time.monotonic() + CACHE_SECONDS
            return result

    def _stale(self, cik: int, previous: CompanyReport | None) -> CompanyReport | None:
        self._valid_until[cik] = time.monotonic() + FAILURE_COOLDOWN
        if previous is None:
            return None
        self._cache[cik] = replace(previous, stale=True)
        return self._cache[cik]
