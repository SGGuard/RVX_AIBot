import asyncio
from dataclasses import dataclass, field
from html import escape
from secrets import token_hex

from telegram import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.ext import ContextTypes

from .handlers import end_calculator, main_keyboard, private_menu_message, render_menu, user_language, welcome
from .lessons import LESSONS
from .locales import COPY


LESSON_PATTERN = r"^(?:menu:lessons$|edu:)"
LESSON_VIEW = "lesson_view"


@dataclass(frozen=True)
class CourseCopy:
    title: str
    progress: str
    example: str
    question: str
    quiz: str
    correct: str
    incorrect: str
    retry: str
    next_question: str
    finish: str
    completed: str


COURSE_COPY = {
    "ru": CourseCopy(
        "Основы криптовалют", "Прогресс: {done}/{total}", "Пример", "Вопрос {current}/{total}",
        "Проверить себя", "✅ Верно", "Пока неверно", "Попробовать ещё раз", "Следующий вопрос",
        "Завершить урок", "✅ Урок пройден",
    ),
    "uk": CourseCopy(
        "Основи криптовалют", "Прогрес: {done}/{total}", "Приклад", "Запитання {current}/{total}",
        "Перевірити себе", "✅ Правильно", "Поки неправильно", "Спробувати ще раз", "Наступне запитання",
        "Завершити урок", "✅ Урок пройдено",
    ),
    "en": CourseCopy(
        "Cryptocurrency basics", "Progress: {done}/{total}", "Example", "Question {current}/{total}",
        "Test yourself", "✅ Correct", "Not quite", "Try again", "Next question",
        "Finish lesson", "✅ Lesson complete",
    ),
}


@dataclass
class LessonView:
    message_id: int
    token: str = field(default_factory=lambda: token_hex(6))
    screen: str = "catalog"
    lesson_id: str = ""
    question_index: int = 0
    correct: bool = False

    def move(self, screen: str) -> None:
        self.screen = screen
        self.token = token_hex(6)

    def button(self, label: str, action: str) -> InlineKeyboardButton:
        return InlineKeyboardButton(label, callback_data=f"edu:{self.token}:{action}")


def _completed(lesson_id: str, answers: dict[str, set[int]]) -> bool:
    return set(range(len(LESSONS[lesson_id].correct))).issubset(answers.get(lesson_id, set()))


async def _draw(
    query: CallbackQuery, message: Message, view: LessonView, language: str, answers: dict[str, set[int]],
) -> None:
    copy = COURSE_COPY[language]
    back = COPY[language].back_button
    progress = copy.progress.format(done=sum(_completed(key, answers) for key in LESSONS), total=len(LESSONS))
    if view.screen == "catalog":
        text = f"<b>📚 {escape(copy.title)}</b>\n\n{escape(progress)}"
        rows = [
            [view.button(f"{'✅' if _completed(key, answers) else '○'} {lesson.text[language].title}", f"open:{key}")]
            for key, lesson in LESSONS.items()
        ]
        rows.append([view.button(back, "exit")])
    else:
        lesson = LESSONS[view.lesson_id]
        localized = lesson.text[language]
        title = f"<b>{escape(localized.title)}</b>"
        if view.screen == "read":
            text = "\n\n".join((title, escape(localized.explanation), f"<b>{escape(copy.example)}</b>\n{escape(localized.example)}"))
            rows = [[view.button(copy.quiz, "quiz")], [view.button(back, "catalog")]]
        elif view.screen == "done":
            text = "\n\n".join((title, escape(copy.completed), escape(progress)))
            rows = [[view.button(back, "catalog")]]
        else:
            question = localized.questions[view.question_index]
            label = copy.question.format(current=view.question_index + 1, total=len(localized.questions))
            text = f"{title}\n\n{escape(label)}\n{escape(question.text)}"
            if view.screen == "question":
                rows = [
                    [view.button(f"{index + 1}. {choice}", f"answer:{index}")]
                    for index, choice in enumerate(question.choices)
                ]
            else:
                verdict = copy.correct if view.correct else copy.incorrect
                text = f"{text}\n\n<b>{escape(verdict)}</b>\n{escape(question.explanation)}"
                if not view.correct:
                    rows = [[view.button(copy.retry, "retry")]]
                elif view.question_index + 1 < len(localized.questions):
                    rows = [[view.button(copy.next_question, "next")]]
                else:
                    rows = [[view.button(copy.finish, "finish")]]
            rows.append([view.button(back, "read")])
    await render_menu(query, message, text, InlineKeyboardMarkup(rows))


async def lessons_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None or context.user_data is None or not isinstance(query.data, str):
        return

    store = context.bot_data["lesson_store"]
    user_id = query.from_user.id
    view = context.user_data.get(LESSON_VIEW)
    if query.data == "menu:lessons":
        end_calculator(context)
        view = LessonView(message.message_id)
        context.user_data[LESSON_VIEW] = view
        action = "catalog"
    else:
        parts = query.data.split(":", 2)
        if view is None or len(parts) != 3 or parts[1] != view.token or view.message_id != message.message_id:
            return
        action = parts[2]

    language = await user_language(query.from_user, context)
    answers: dict[str, set[int]] = {}
    if action == "exit" and view.screen == "catalog":
        context.user_data.pop(LESSON_VIEW, None)
        await render_menu(query, message, welcome(language), main_keyboard(language))
        return
    if action == "catalog":
        answers = await asyncio.to_thread(store.answers, user_id)
        view.move("catalog")
    elif action.startswith("open:") and view.screen == "catalog" and action[5:] in LESSONS:
        view.lesson_id = action[5:]
        view.move("read")
    elif action == "read" and view.screen in {"question", "feedback"}:
        view.move("read")
    elif action == "quiz" and view.screen == "read":
        answers = await asyncio.to_thread(store.answers, user_id)
        answered = answers.get(view.lesson_id, set())
        view.question_index = next((i for i in range(len(LESSONS[view.lesson_id].correct)) if i not in answered), 0)
        view.move("question")
    elif action in {"answer:0", "answer:1", "answer:2"} and view.screen == "question":
        chosen = int(action[-1])
        view.correct = chosen == LESSONS[view.lesson_id].correct[view.question_index]
        if view.correct:
            await asyncio.to_thread(store.mark_correct, user_id, view.lesson_id, view.question_index)
        view.move("feedback")
    elif view.screen == "feedback" and action == "retry" and not view.correct:
        view.move("question")
    elif view.screen == "feedback" and view.correct:
        last = view.question_index + 1 == len(LESSONS[view.lesson_id].correct)
        if action == "next" and not last:
            view.question_index += 1
            view.move("question")
        elif action == "finish" and last:
            answers = await asyncio.to_thread(store.answers, user_id)
            view.move("done")
        else:
            return
    else:
        return
    await _draw(query, message, view, language, answers)
