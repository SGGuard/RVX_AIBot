"""Check explicit transitions between two values in user-supplied text."""

import re
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext


_NUMBER = r"[+−-]?[0-9]{1,12}(?:[.,][0-9]{1,8})?"
_CODES = r"\b(?:USD|EUR|GBP|UAH|RUB|JPY|CAD|AUD|BTC|ETH)\b"
_CURRENCY = rf"[$€£₽₴¥]|{_CODES}"
_SUFFIX = rf"%|{_CODES}|\b(?:kg|кг|km|км)\b"
_AMOUNT = rf"(?:[+−-]?(?:{_CURRENCY})\s*)?{_NUMBER}(?:\s*(?:{_SUFFIX}))?"
_VALUE = re.compile(
    rf"(?:(?P<sign>[+−-]?)(?P<currency>{_CURRENCY})\s*)?"
    rf"(?P<number>{_NUMBER})(?:\s*(?P<unit>{_SUFFIX}))?",
    re.IGNORECASE,
)
_PAIR = re.compile(
    rf"(?<![\w.,+−$€£₽₴¥-])(?P<start>\b(?:from|с|з|із|зі)\s+)?"
    rf"(?P<old>{_AMOUNT})\s*(?P<connector>→|->|\b(?:to|до)\b)\s*(?P<new>{_AMOUNT})",
    re.IGNORECASE,
)
_CLAIM = re.compile(
    rf"(?:\(\s*|[,;:]?\s*\b(?:claimed|reported|stated|by|заявлено|вказано|указано|на)\s*[:=]?\s*)"
    rf"(?P<quote>(?P<number>{_NUMBER})\s*(?P<unit>%|percentage points?|basis points?|"
    r"pp|bps?|[пбв]\s*\.?\s*п\.?))\s*\)?[.!?]?",
    re.IGNORECASE,
)
_CLAUSE_END = re.compile(r"[\s.!?)»]*")
_INCREASE = (
    r"ris(?:e|es|ing)|rose|grew|increas\w*|climb\w*|"
    r"вырос\w*|выраст\w*|возрос\w*|повыс\w*|увелич\w*|зрос\w*|підвищ\w*"
)
_DECREASE = (
    r"fall\w*|fell|drop\w*|decreas\w*|"
    r"упа[лв]\w*|сниз\w*|сократ\w*|зниз\w*|зменш\w*|скорот\w*|впал\w*"
)
_MOVE = r"chang\w*|mov\w*|измен\w*|зміни\w*"
_CHANGE_WORD = re.compile(rf"\b(?:{_INCREASE}|{_DECREASE}|{_MOVE})\b", re.IGNORECASE)
_LEADING_CLAIM = re.compile(
    rf"\b(?:(?P<rise>{_INCREASE})|(?P<fall>{_DECREASE})|(?:{_MOVE}))\s+(?:by|на)\s+"
    rf"(?P<quote>(?P<number>{_NUMBER})\s*(?P<unit>%))\s*$",
    re.IGNORECASE,
)
_AMBIGUOUS_PREFIX = re.compile(
    r"[\d%±~≈<>]|\b(?:and|or|versus|vs|about|roughly|approximately|ranges?|ranging|between|"
    r"и|или|та|або|против|проти|около|приблизно|примерно|близько|"
    r"диапазон\w*|діапазон\w*|варьиру\w*|колебл\w*|колива\w*)\b",
    re.IGNORECASE,
)
_PERIOD = re.compile(
    r"\b(?:daily|weekly|monthly|quarterly|annual\w*|yearly|"
    r"дневн\w*|денн\w*|тижнев\w*|недельн\w*|месячн\w*|місячн\w*|"
    r"квартальн\w*|годов\w*|річн\w*)\b",
    re.IGNORECASE,
)
_AMBIGUOUS_NUMBER = re.compile(r"[+−-]?[1-9][0-9]{0,2}[.,][0-9]{3}")
_CHECK_LIMIT = 3


@dataclass(frozen=True)
class ChangeCheck:
    old: str
    new: str
    relative: Decimal | None
    percentage_points: Decimal | None = None
    conflicting_claim: str | None = None

    @property
    def basis_points(self) -> Decimal | None:
        if self.percentage_points is None:
            return None
        return self.percentage_points * 100


def _decimal(raw: str) -> Decimal | None:
    if _AMBIGUOUS_NUMBER.fullmatch(raw):
        return None
    return Decimal(raw.replace("−", "-").replace(",", "."))


def _value(raw: str) -> tuple[Decimal, str] | None:
    match = _VALUE.fullmatch(raw)
    if match is None:
        return None
    currency, unit, sign, number = match.group("currency", "unit", "sign", "number")
    if (currency and unit) or (sign and number.startswith(("+", "-", "−"))):
        return None
    value = _decimal((sign or "") + number)
    if value is None:
        return None
    return value, (currency or unit or "").casefold()


def _conflicting_claim(
    claim: re.Match[str] | None, relative: Decimal | None, points: Decimal | None,
    implied_sign: str = "",
) -> str | None:
    if claim is None:
        return None
    raw, unit, quote = claim.group("number", "unit", "quote")
    if implied_sign and not raw.startswith(("+", "-", "−")):
        raw = implied_sign + raw
        quote = implied_sign + quote
    claimed = _decimal(raw)
    if claimed is None:
        return None
    unit = re.sub(r"[.\s]", "", unit).casefold()
    if unit == "%":
        calculated = relative
    elif points is None:
        return None
    else:
        calculated = points * 100 if unit.startswith(("b", "б")) else points
    if calculated is None:
        return None
    # Match the source's displayed precision. Without a sign it states only a magnitude.
    precision = Decimal(1).scaleb(claimed.as_tuple().exponent)
    compared = calculated if raw.startswith(("+", "-", "−")) else abs(calculated)
    if compared.quantize(precision, rounding=ROUND_HALF_UP) != claimed:
        return " ".join(quote.split())
    return None


def check_changes(text: str) -> tuple[ChangeCheck, ...]:
    """Accept only a self-contained arrow or from–to statement with like units."""
    checks = []
    for statement in re.split(r"[\r\n]+|(?<=[.!?])\s+", text):
        pair = _PAIR.search(statement)
        if pair is None:
            continue
        is_arrow = pair["connector"] in {"→", "->"}
        if not is_arrow and not pair["start"]:
            continue
        prefix, suffix = statement[:pair.start()], statement[pair.end():].strip()
        leading = None if is_arrow else _LEADING_CLAIM.search(prefix)
        if leading is not None:
            # Exempt only the claim immediately attached to this from–to pair.
            prefix = prefix[:leading.start("quote")]
        if _AMBIGUOUS_PREFIX.search(prefix) or len(set(_PERIOD.findall(prefix.casefold()))) > 1:
            continue
        claim = _CLAIM.fullmatch(suffix)
        if leading is not None and claim is not None:
            continue
        if claim is None and _CLAUSE_END.fullmatch(suffix) is None:
            continue
        if not is_arrow and claim is None and not _CHANGE_WORD.search(prefix):
            # A from–to range without a change cue need not describe a change.
            continue
        old, new = _value(pair["old"]), _value(pair["new"])
        if old is None or new is None or old[1] != new[1]:
            continue
        with localcontext() as context:
            context.prec = 40
            delta = new[0] - old[0]
            relative = delta / old[0] * 100 if old[0] else None
            points = delta if old[1] == "%" else None
            if relative is None and points is None:
                continue
            implied_sign = ""
            if leading is not None:
                implied_sign = "+" if leading["rise"] else "−" if leading["fall"] else ""
            conflict = _conflicting_claim(leading or claim, relative, points, implied_sign)
        check = ChangeCheck(" ".join(pair["old"].split()), " ".join(pair["new"].split()), relative, points, conflict)
        if check not in checks:
            checks.append(check)
    # Keep explicit contradictions visible even when the message has many changes.
    checks.sort(key=lambda check: check.conflicting_claim is None)
    return tuple(checks[:_CHECK_LIMIT])


_COPY = {
    "ru": ("Проверка расчёта", "В сообщении заявлено", "п.п.", "б.п.", "от исходного значения"),
    "uk": ("Перевірка розрахунку", "У повідомленні заявлено", "в.п.", "б.п.", "від початкового значення"),
    "en": ("Calculation check", "The message claims", "pp", "bp", "relative to the original value"),
}


def _format(value: Decimal, language: str) -> str:
    rounded = value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    text = format(abs(rounded), "f").rstrip("0").rstrip(".")
    if language != "en":
        text = text.replace(".", ",")
    sign = "+" if value > 0 else "−" if value < 0 else ""
    return ("≈" if rounded != value else "") + sign + text


def format_checks(checks: tuple[ChangeCheck, ...], language: str) -> str:
    if not checks:
        return ""
    heading, reported, pp, bp, relative_to = _COPY[language]
    lines = [heading]
    for check in checks:
        values = []
        if check.percentage_points is not None:
            points = _format(check.percentage_points, language)
            basis = _format(check.percentage_points * 100, language)
            values.append(f"{points} {pp} ({basis} {bp})")
        if check.relative is not None:
            relative = f"{_format(check.relative, language)}%"
            values.append(f"{relative} {relative_to}" if check.percentage_points is not None else relative)
        claim = ""
        if check.conflicting_claim:
            delimiter = "" if check.conflicting_claim.endswith(".") else "."
            claim = f" {reported}: {check.conflicting_claim}{delimiter}"
        lines.append(f"{check.old} → {check.new}: {'; '.join(values)}.{claim}")
    return "\n".join(lines)
