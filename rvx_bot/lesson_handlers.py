import asyncio
from dataclasses import dataclass, field
from html import escape
from secrets import token_hex

from telegram import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.ext import ContextTypes

from .handlers import end_calculator, main_keyboard, private_menu_message, render_menu, user_language, welcome
from .lessons import LESSONS, Lesson
from .locales import COPY, SECTION_LABELS
from .stock_lessons import STOCK_LESSONS
from .trading_lessons import TRADING_LESSONS


LESSON_PATTERN = r"^(?:menu:(?:lessons|continue_learning)$|edu:)"
LESSON_VIEW = "lesson_view"


@dataclass(frozen=True)
class CourseCopy:
    choose: str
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
        "Выбери учебный модуль.", "Прогресс: {done}/{total}", "Пример", "Вопрос {current}/{total}",
        "Проверить себя", "✅ Верно", "Пока неверно", "Попробовать ещё раз", "Следующий вопрос",
        "Завершить урок", "✅ Урок пройден",
    ),
    "uk": CourseCopy(
        "Вибери навчальний модуль.", "Прогрес: {done}/{total}", "Приклад", "Запитання {current}/{total}",
        "Перевірити себе", "✅ Правильно", "Поки неправильно", "Спробувати ще раз", "Наступне запитання",
        "Завершити урок", "✅ Урок пройдено",
    ),
    "en": CourseCopy(
        "Choose a learning module.", "Progress: {done}/{total}", "Example", "Question {current}/{total}",
        "Test yourself", "✅ Correct", "Not quite", "Try again", "Next question",
        "Finish lesson", "✅ Lesson complete",
    ),
}


@dataclass(frozen=True)
class Module:
    titles: dict[str, str]
    lessons: dict[str, Lesson]

    def completed(self, lesson_id: str, answers: dict[str, set[int]]) -> bool:
        correct_questions = range(len(self.lessons[lesson_id].correct))
        return set(correct_questions).issubset(answers.get(lesson_id, set()))

    def count_completed(self, answers: dict[str, set[int]]) -> int:
        return sum(self.completed(lesson_id, answers) for lesson_id in self.lessons)


# Lesson IDs remain global and stable so the existing SQLite progress needs no migration.
MODULES = {
    "crypto": Module({"ru": "Основы криптовалют", "uk": "Основи криптовалют", "en": "Cryptocurrency basics"}, LESSONS),
    "trading": Module({"ru": "Основы торговли", "uk": "Основи торгівлі", "en": "Trading basics"}, TRADING_LESSONS),
    "stocks": Module({
        "ru": "Основы фондового рынка", "uk": "Основи фондового ринку", "en": "Stock market basics",
    }, STOCK_LESSONS),
}


@dataclass
class LessonView:
    message_id: int
    from_profile: bool = False
    token: str = field(default_factory=lambda: token_hex(6))
    screen: str = "modules"
    module_id: str = ""
    lesson_id: str = ""
    question_index: int = 0
    correct: bool = False

    def move(self, screen: str) -> None:
        self.screen = screen
        self.token = token_hex(6)

    def button(self, label: str, action: str) -> InlineKeyboardButton:
        return InlineKeyboardButton(label, callback_data=f"edu:{self.token}:{action}")


async def _draw(
    query: CallbackQuery, message: Message, view: LessonView, language: str, answers: dict[str, set[int]],
) -> None:
    copy = COURSE_COPY[language]
    back = COPY[language].back_button
    if view.screen == "modules":
        text = f"<b>📚 {escape(SECTION_LABELS[language]['lessons'])}</b>\n\n{escape(copy.choose)}"
        rows = [
            [view.button(
                f"{module.titles[language]} · {module.count_completed(answers)}/{len(module.lessons)}", f"module:{key}",
            )]
            for key, module in MODULES.items()
        ]
        origin = "profile" if view.from_profile else "lessons"
        rows.append([InlineKeyboardButton(f"📚 {SECTION_LABELS[language]['glossary']}", callback_data=f"glossary:{origin}")])
        button = InlineKeyboardButton(back, callback_data="menu:profile") if view.from_profile else view.button(back, "exit")
        rows.append([button])
        await render_menu(query, message, text, InlineKeyboardMarkup(rows))
        return

    module = MODULES[view.module_id]
    progress = copy.progress.format(done=module.count_completed(answers), total=len(module.lessons))
    if view.screen == "catalog":
        text = f"<b>📚 {escape(module.titles[language])}</b>\n\n{escape(progress)}"
        rows = [
            [view.button(f"{'✅' if module.completed(key, answers) else '○'} {lesson.text[language].title}", f"open:{key}")]
            for key, lesson in module.lessons.items()
        ]
        rows.append([view.button(back, "modules")])
    else:
        lesson = module.lessons[view.lesson_id]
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
    if query.data in {"menu:lessons", "menu:continue_learning"}:
        end_calculator(context)
        view = LessonView(message.message_id, from_profile=query.data == "menu:continue_learning")
        context.user_data[LESSON_VIEW] = view
        action = "continue" if view.from_profile else "modules"
    else:
        parts = query.data.split(":", 2)
        if view is None or len(parts) != 3 or parts[1] != view.token or view.message_id != message.message_id:
            return
        action = parts[2]

    language = await user_language(query.from_user, context)
    answers: dict[str, set[int]] = {}
    if action == "exit" and view.screen == "modules":
        context.user_data.pop(LESSON_VIEW, None)
        await render_menu(query, message, welcome(language), main_keyboard(language))
        return
    command, _, selection = action.partition(":")
    module = MODULES.get(view.module_id)
    lesson = module.lessons.get(view.lesson_id) if module is not None else None
    if action == "continue" and view.screen == "modules":
        answers = await asyncio.to_thread(store.answers, user_id)
        unfinished = [
            (module_id, lesson_id)
            for module_id, entry in MODULES.items()
            for lesson_id in entry.lessons
            if not entry.completed(lesson_id, answers)
        ]
        if unfinished:
            view.module_id, view.lesson_id = next(
                (pair for pair in unfinished if answers.get(pair[1])), unfinished[0],
            )
            view.move("read")
    elif action == "modules" and view.screen in {"modules", "catalog"}:
        answers = await asyncio.to_thread(store.answers, user_id)
        view.move("modules")
    elif command == "module" and view.screen == "modules" and selection in MODULES:
        answers = await asyncio.to_thread(store.answers, user_id)
        view.module_id = selection
        view.lesson_id = ""
        view.move("catalog")
    elif action == "catalog" and view.screen in {"read", "done"}:
        answers = await asyncio.to_thread(store.answers, user_id)
        view.move("catalog")
    elif command == "open" and view.screen == "catalog" and module is not None and selection in module.lessons:
        view.lesson_id = selection
        view.move("read")
    elif action == "read" and view.screen in {"question", "feedback"}:
        view.move("read")
    elif action == "quiz" and view.screen == "read" and lesson is not None:
        answers = await asyncio.to_thread(store.answers, user_id)
        answered = answers.get(view.lesson_id, set())
        view.question_index = next((i for i in range(len(lesson.correct)) if i not in answered), 0)
        view.move("question")
    elif action in {"answer:0", "answer:1", "answer:2"} and view.screen == "question" and lesson is not None:
        chosen = int(action[-1])
        view.correct = chosen == lesson.correct[view.question_index]
        if view.correct:
            await asyncio.to_thread(store.mark_correct, user_id, view.lesson_id, view.question_index)
        view.move("feedback")
    elif view.screen == "feedback" and action == "retry" and not view.correct:
        view.move("question")
    elif view.screen == "feedback" and view.correct and lesson is not None:
        last = view.question_index + 1 == len(lesson.correct)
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
