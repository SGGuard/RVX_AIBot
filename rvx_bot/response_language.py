"""Conservative checks for clear off-language prose in RU/UK/EN replies."""

import re

from .news_urls import URL_IN_TEXT


_LATIN = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)?")
_CYRILLIC = re.compile(r"[а-яёіїєґ]+(?:['’][а-яёіїєґ]+)?", re.IGNORECASE)
_EN_PROSE = frozenset(
    "is are was were has have had will would can could may might should does did not this that these "
    "those we you they there because which what why means increased fell rose decreased shows "
    "reported remains affects expects announced depends".split()
)
_RU_WORDS = frozenset(
    "это что чтобы который которая которые если также поэтому чем но или нет цена цены цену "
    "рынок рынка рынки вырос выросла выросли рост упал упала снизилась данные влияние "
    "инвесторы считают известно неизвестно согласно после сейчас только может могут".split()
)
_UK_WORDS = frozenset(
    "це що щоб який яка які якщо також тому ніж але або немає ціна ціни ціну "
    "ринок ринку ринки зросла зріс зросли зростання впав впала знизилася дані вплив "
    "інвестори вважають відомо невідомо згідно після зараз лише може можуть".split()
)
# Shared words and named entities are weak evidence. Distinctive letters in
# lowercase prose help distinguish the two languages without flagging names.
_SHARED = _RU_WORDS & _UK_WORDS
# Unambiguous Ukrainian prize inflections in prose, even when the rest of the field is Russian.
_UK_PRIZE_FORMS = frozenset({"призів", "призові", "призовий", "призових"})
# Russian stems paired with reflexive past-tense endings. The endings alone
# are ambiguous (e.g. Ukrainian «зібрались»), so do not match them on their own.
_RU_CHANGE_VERB = re.compile(r"(?:сократи|увеличи|снизи|измени)л[аио]?(?:ся|сь)")


def has_wrong_language(fields: tuple[str, ...], expected: str) -> bool:
    russian: set[str] = set()
    ukrainian: set[str] = set()
    for field in fields:
        text = URL_IN_TEXT.sub("", field)
        latin = [word for word in _LATIN.findall(text) if not word.isupper()]
        english_markers = {word.casefold() for word in latin} & _EN_PROSE
        if expected != "English" and len(latin) >= 3 and english_markers and (
            len(english_markers) >= 2 or sum(word.islower() for word in latin) >= 2
        ):
            return True

        cyrillic = [word for word in _CYRILLIC.findall(text) if not word.isupper()]
        for word in cyrillic:
            lower = word.casefold()
            if expected == "Russian" and lower in _UK_PRIZE_FORMS:
                return True
            if lower in _SHARED:
                continue
            russian_prose = word.islower() and (
                any(letter in lower for letter in "ыэъё") or _RU_CHANGE_VERB.fullmatch(lower)
            )
            if lower in _RU_WORDS or russian_prose:
                russian.add(lower)
            if lower in _UK_WORDS or (word.islower() and any(letter in lower for letter in "іїєґ")):
                ukrainian.add(lower)
        if expected == "English" and sum(word.islower() for word in cyrillic) >= 4:
            return True

    if expected == "English":
        return len(russian | ukrainian) >= 2
    return len(russian if expected == "Ukrainian" else ukrainian) >= 2
