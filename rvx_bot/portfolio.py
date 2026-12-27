from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Iterable


@dataclass(frozen=True)
class Holding:
    coin_id: str
    quantity: Decimal
    buy_price: Decimal

    def __post_init__(self) -> None:
        if any(not number.is_finite() or number <= 0 for number in (self.quantity, self.buy_price)):
            raise ValueError("Portfolio quantity and purchase price must be positive")


@dataclass(frozen=True)
class Valuation:
    invested: Decimal
    value: Decimal | None
    pnl: Decimal | None
    roi: Decimal | None


def _valuation(invested: Decimal, value: Decimal | None) -> Valuation:
    if value is None:
        return Valuation(invested, None, None, None)
    pnl = value - invested
    return Valuation(invested, value, pnl, pnl / invested * 100)


def position_value(holding: Holding, price: Decimal | None) -> Valuation:
    with localcontext() as context:
        # Preserve the full precision of the two validated inputs through multiplication.
        context.prec = 80
        invested = holding.quantity * holding.buy_price
        value = holding.quantity * price if price is not None and price.is_finite() and price > 0 else None
        return _valuation(invested, value)


@dataclass(frozen=True)
class PortfolioTotals:
    invested: Decimal
    priced: Valuation | None
    missing: int


def portfolio_totals(positions: Iterable[Valuation]) -> PortfolioTotals:
    with localcontext() as context:
        context.prec = 80
        invested = Decimal(0)
        priced_invested = Decimal(0)
        value = Decimal(0)
        missing = 0
        for position in positions:
            invested += position.invested
            if position.value is None:
                missing += 1
            else:
                priced_invested += position.invested
                value += position.value
        priced = _valuation(priced_invested, value) if priced_invested else None
        return PortfolioTotals(invested, priced, missing)
