import asyncio
from dataclasses import dataclass
from html import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from .handlers import back_row, end_calculator, private_menu_message, render_menu, user_language
from .locales import COPY, SECTION_LABELS
from .practice import EXERCISES


PRACTICE_PATTERN = r"^(?:menu:quests$|practice:(?:open:[a-z]+|answer:[a-z]+:[0-2])$)"


@dataclass(frozen=True)
class PracticeCopy:
    progress: str
    hypothetical: str
    correct: str
    incorrect: str
    retry: str


PRACTICE_COPY = {
    "ru": PracticeCopy(
        "Выполнено заданий", "Все примеры условные.", "✅ Верно", "❌ Неверно", "Попробовать ещё раз",
    ),
    "uk": PracticeCopy(
        "Виконано завдань", "Усі приклади умовні.", "✅ Правильно", "❌ Неправильно", "Спробувати ще раз",
    ),
    "en": PracticeCopy(
        "Exercises completed", "All examples are hypothetical.", "✅ Correct", "❌ Incorrect", "Try again",
    ),
}


async def practice_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or not isinstance(query.data, str):
        return

    # An answer must have come from a button on the exercise card.
    if query.data.startswith("practice:answer:") and (
        message.reply_markup is None
        or not any(button.callback_data == query.data for row in message.reply_markup.inline_keyboard for button in row)
    ):
        return

    end_calculator(context)
    language = await user_language(query.from_user, context)
    copy = PRACTICE_COPY[language]
    store = context.bot_data["practice_store"]
    user_id = query.from_user.id

    if query.data == "menu:quests":
        completed = await asyncio.to_thread(store.completed, user_id)
        title = SECTION_LABELS[language]["quests"]
        progress = len(completed.intersection(EXERCISES))
        text = f"<b>🎯 {escape(title)}</b>\n\n{escape(copy.progress)}: {progress}/{len(EXERCISES)}\n{escape(copy.hypothetical)}"
        rows = [
            [InlineKeyboardButton(
                f"{'✅' if key in completed else '○'} {exercise.text[language].title}", callback_data=f"practice:open:{key}",
            )]
            for key, exercise in EXERCISES.items()
        ]
        rows.append(back_row(language))
    else:
        _, action, exercise_id, *answer = query.data.split(":")
        exercise = EXERCISES.get(exercise_id)
        if exercise is None:
            return
        localized = exercise.text[language]
        title = f"<b>{escape(localized.title)}</b>"
        if action == "answer":
            correct = int(answer[0]) == exercise.correct
            if correct:
                await asyncio.to_thread(store.mark_completed, user_id, exercise_id)
            result = copy.correct if correct else copy.incorrect
            text = f"{title}\n\n{escape(result)}\n\n{escape(localized.explanation)}"
            rows = [[InlineKeyboardButton(copy.retry, callback_data=f"practice:open:{exercise_id}")]]
        else:
            text = f"{title}\n\n{escape(localized.question)}"
            rows = [
                [InlineKeyboardButton(choice, callback_data=f"practice:answer:{exercise_id}:{index}")]
                for index, choice in enumerate(localized.choices)
            ]
        rows.append([InlineKeyboardButton(COPY[language].back_button, callback_data="menu:quests")])
    await render_menu(query, message, text, InlineKeyboardMarkup(rows))
