from collections.abc import Callable

from telegram import InlineKeyboardButton

from .calculator import MAX_INPUT_LENGTH


def keypad_rows(language: str, button: Callable[[str, str], InlineKeyboardButton]) -> list[list[InlineKeyboardButton]]:
    rows = [[button(digit, digit) for digit in row] for row in ("123", "456", "789")]
    rows.append([button("." if language == "en" else ",", "decimal"), button("0", "0"), button("⌫", "delete")])
    return rows


def keypad_value(buffer: str, language: str) -> str:
    return (buffer if language == "en" else buffer.replace(".", ",")) or "—"


def edit_number_buffer(buffer: str, action: str) -> str:
    updated = buffer
    if action == "delete":
        updated = buffer[:-1]
    elif action == "decimal" and "." not in buffer:
        updated = f"{buffer or '0'}."
    elif len(action) == 1 and action in "0123456789":
        updated = ("" if buffer == "0" else buffer) + action
    return updated if len(updated) <= MAX_INPUT_LENGTH else buffer
