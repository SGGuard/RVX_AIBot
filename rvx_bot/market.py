import asyncio
import logging
import math
import time
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime

import httpx


logger = logging.getLogger("rvx_bot")
MARKETS_URL = "https://api.coingecko.com/api/v3/coins/markets"
MARKETS_PARAMS = {
    "vs_currency": "usd", "order": "market_cap_desc", "per_page": "100", "page": "1", "sparkline": "false",
}
CACHE_SECONDS = 300
MAX_STALE_SECONDS = 24 * 60 * 60
REQUEST_TIMEOUT = 6


def _number(value: object) -> float | None:
    if type(value) not in (int, float, Decimal):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _price(value: object) -> Decimal | None:
    if type(value) not in (int, float, Decimal):
        return None
    number = Decimal(str(value))
    return number if number.is_finite() else None


def _timestamp(value: object) -> datetime | None:
    if isinstance(value, str):
        try:
            timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if timestamp.utcoffset() is not None:
                return timestamp.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
    return None


@dataclass(frozen=True)
class MarketCoin:
    id: str
    symbol: str
    price: Decimal | None
    change: float | None
    market_cap: float | None
    volume: float | None
    updated: datetime | None


def _parse_markets(payload: object) -> tuple[MarketCoin, ...]:
    if not isinstance(payload, list):
        raise ValueError("Expected a list of markets")
    coins = []
    seen = set()
    for row in payload[:100]:
        if not isinstance(row, dict):
            continue
        coin_id, symbol = row.get("id"), row.get("symbol")
        if not isinstance(coin_id, str) or not coin_id or coin_id in seen or not isinstance(symbol, str):
            continue
        ticker = "".join(symbol.split())[:16].upper()
        if not ticker:
            continue
        seen.add(coin_id)
        coins.append(MarketCoin(
            coin_id, ticker, _price(row.get("current_price")), _number(row.get("price_change_percentage_24h")),
            _number(row.get("market_cap")), _number(row.get("total_volume")), _timestamp(row.get("last_updated")),
        ))
    if not coins:
        raise ValueError("No usable markets")
    return tuple(coins)


def leaders(coins: tuple[MarketCoin, ...], *, rising: bool) -> list[MarketCoin]:
    ranked = [
        (coin.change, coin) for coin in coins
        if coin.change is not None and (coin.change > 0 if rising else coin.change < 0)
    ]
    return [coin for _, coin in sorted(ranked, key=lambda item: item[0], reverse=rising)[:5]]


def _retry_delay(value: str) -> float:
    try:
        return max(CACHE_SECONDS, float(int(value)))
    except OverflowError:
        return math.inf
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
            return max(CACHE_SECONDS, retry_at.timestamp() - time.time())
        except (TypeError, ValueError, OverflowError, OSError):
            return CACHE_SECONDS


def quote_time_is_fresh(updated: datetime | None, now: datetime) -> bool:
    return updated is not None and 0 <= (now - updated).total_seconds() <= CACHE_SECONDS


@dataclass(frozen=True)
class MarketSnapshot:
    coins: tuple[MarketCoin, ...] = ()
    stale: bool = False

    def has_stale_quotes(self, coins: Iterable[MarketCoin]) -> bool:
        now = datetime.now(timezone.utc)
        return any(self.stale or not quote_time_is_fresh(coin.updated, now) for coin in coins)


class MarketData:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client
        self._lock = asyncio.Lock()
        self._last = MarketSnapshot()
        self._received_at = 0.0
        self._retry_at = 0.0

    def _cached(self, now: float) -> MarketSnapshot:
        if now - self._received_at >= MAX_STALE_SECONDS:
            return MarketSnapshot()
        return self._last

    def cached_snapshot(self) -> MarketSnapshot:
        now = time.monotonic()
        snapshot = self._cached(now)
        if snapshot.coins and now - self._received_at >= CACHE_SECONDS:
            return MarketSnapshot(snapshot.coins, stale=True)
        return snapshot

    async def snapshot(self) -> MarketSnapshot:
        # Other chats wait for the same refresh, then read its result.
        async with self._lock:
            now = time.monotonic()
            if now < self._retry_at:
                return self._cached(now)

            # Limit attempts even when the querying chat is cancelled mid-request.
            self._retry_at = now + CACHE_SECONDS
            self._last = MarketSnapshot(self._last.coins, stale=bool(self._last.coins))
            try:
                response = await asyncio.wait_for(
                    self._client.get(MARKETS_URL, params=MARKETS_PARAMS), timeout=REQUEST_TIMEOUT,
                )
                if response.status_code == 429:
                    self._retry_at = time.monotonic() + _retry_delay(response.headers.get("Retry-After", ""))
                response.raise_for_status()
                coins = _parse_markets(response.json(parse_float=Decimal))
            except httpx.HTTPStatusError as error:
                logger.warning("CoinGecko markets unavailable status=%d", error.response.status_code)
            except (asyncio.TimeoutError, httpx.RequestError, ValueError, InvalidOperation) as error:
                logger.warning("CoinGecko markets unavailable (%s)", type(error).__name__)
            else:
                self._received_at = time.monotonic()
                self._retry_at = self._received_at + CACHE_SECONDS
                self._last = MarketSnapshot(coins)
                logger.info("CoinGecko markets fetched assets=%d", len(coins))
            return self._cached(time.monotonic())
