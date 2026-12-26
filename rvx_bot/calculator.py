import re
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext


MAX_PURCHASES = 20
MAX_INPUT_LENGTH = 32
_NUMBER = re.compile(r"\+?(?:[0-9]{1,12}(?:[.,][0-9]{1,12})?|[.,][0-9]{1,12})")
_FEE_FIELDS = {"buy_fee", "sell_fee"}
_ZERO_FIELDS = _FEE_FIELDS | {"final", "sell"}
_MIN_POSITIVE = Decimal("0.000000000001")
_MAX_VALUE = Decimal("999999999999.999999999999")

STEPS = {
    "change": ("initial", "final"),
    "spot": ("buy", "sell", "quantity", "buy_fee", "sell_fee"),
    "average": ("buy", "quantity"),
}


def parse_value(text: str, field: str) -> Decimal:
    number = text.strip()
    if len(text) > MAX_INPUT_LENGTH or not _NUMBER.fullmatch(number):
        raise ValueError("invalid number")
    value = Decimal(number.replace(",", "."))
    _require_value(value, field)
    return value


def _require_value(value: Decimal, field: str) -> None:
    minimum = Decimal(0) if field in _ZERO_FIELDS else _MIN_POSITIVE
    maximum = Decimal(100) if field in _FEE_FIELDS else _MAX_VALUE
    if not value.is_finite() or not minimum <= value <= maximum or (value and value < _MIN_POSITIVE):
        raise ValueError("number out of range")


@dataclass(frozen=True)
class PriceChange:
    amount: Decimal
    percent: Decimal


@dataclass(frozen=True)
class SpotResult:
    cost: Decimal
    proceeds: Decimal
    fees: Decimal
    pnl: Decimal
    roi: Decimal


@dataclass(frozen=True)
class AverageResult:
    total: Decimal
    quantity: Decimal
    price: Decimal


def price_change(initial: Decimal, final: Decimal) -> PriceChange:
    _require_value(initial, "initial")
    _require_value(final, "final")
    with localcontext() as context:
        context.prec = 80
        amount = final - initial
        return PriceChange(amount, amount / initial * 100)


def spot_trade(
    buy: Decimal, sell: Decimal, quantity: Decimal, buy_fee: Decimal, sell_fee: Decimal,
) -> SpotResult:
    for step, value in zip(STEPS["spot"], (buy, sell, quantity, buy_fee, sell_fee)):
        _require_value(value, step)
    with localcontext() as context:
        context.prec = 80
        purchase, sale = buy * quantity, sell * quantity
        entry_fee, exit_fee = purchase * buy_fee / 100, sale * sell_fee / 100
        cost, proceeds = purchase + entry_fee, sale - exit_fee
        pnl = proceeds - cost
        return SpotResult(cost, proceeds, entry_fee + exit_fee, pnl, pnl / cost * 100)


def average_purchase(values: list[Decimal]) -> AverageResult:
    if not values or len(values) % 2 or len(values) > MAX_PURCHASES * 2:
        raise ValueError("provide complete price and quantity pairs")
    purchases = list(zip(values[::2], values[1::2]))
    for price, count in purchases:
        _require_value(price, "buy")
        _require_value(count, "quantity")
    with localcontext() as context:
        context.prec = 80
        quantity = sum((count for _, count in purchases), Decimal(0))
        total = sum((price * count for price, count in purchases), Decimal(0))
        return AverageResult(total, quantity, total / quantity)


def format_value(value: Decimal, language: str, *, places: int = 12, signed: bool = False) -> str:
    with localcontext() as context:
        context.prec = 80
        rounded = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
        digits = format(abs(rounded), "f")
    if "." in digits:
        digits = digits.rstrip("0").rstrip(".")
    if language != "en":
        digits = digits.replace(".", ",")
    sign = "−" if rounded < 0 else "+" if signed and rounded > 0 else ""
    approximation = "≈" if rounded != value else ""
    return f"{approximation}{sign}{digits}"
