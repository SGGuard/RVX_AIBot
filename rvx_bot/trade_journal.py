from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext
from typing import Iterable

from .calculator import SpotResult, spot_trade


TRADE_FIELDS = ("quantity", "buy", "sell", "buy_fee", "sell_fee")


def today_utc() -> date:
    return datetime.now(timezone.utc).date()


def parse_trade_date(text: str) -> date:
    if len(text) != 8 or not text.isascii() or not text.isdecimal():
        raise ValueError("Expected YYYYMMDD")
    traded_on = date(int(text[:4]), int(text[4:6]), int(text[6:]))
    if traded_on > today_utc():
        raise ValueError("A closed trade cannot have a future date")
    return traded_on


@dataclass(frozen=True)
class Trade:
    coin_id: str
    quantity: Decimal
    buy: Decimal
    sell: Decimal
    buy_fee: Decimal
    sell_fee: Decimal
    traded_on: date

    def result(self) -> SpotResult:
        return spot_trade(self.buy, self.sell, self.quantity, self.buy_fee, self.sell_fee)


@dataclass(frozen=True)
class TradeStats:
    count: int
    winners: int
    losers: int
    breakeven: int
    pnl: Decimal
    fees: Decimal
    win_rate: Decimal | None


def trade_stats(trades: Iterable[Trade]) -> TradeStats:
    with localcontext() as context:
        context.prec = 80
        count = winners = losers = 0
        pnl = fees = Decimal(0)
        for trade in trades:
            result = trade.result()
            count += 1
            winners += result.pnl > 0
            losers += result.pnl < 0
            pnl += result.pnl
            fees += result.fees
        win_rate = Decimal(winners) * 100 / count if count else None
        return TradeStats(count, winners, losers, count - winners - losers, pnl, fees, win_rate)
