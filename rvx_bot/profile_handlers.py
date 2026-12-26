import asyncio
from dataclasses import dataclass
from html import escape

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ContextTypes

from .handlers import back_row, end_calculator, private_menu_message, render_menu, user_language
from .lesson_handlers import LESSON_VIEW, MODULES
from .locales import COPY, LANGUAGE_NAMES, SECTION_LABELS
from .practice import EXERCISES
from .practice_handlers import PRACTICE_COPY


@dataclass(frozen=True)
class ProfileCopy:
    name: str
    language: str
    lessons: str
    modules: str
    bookmarks: str
    continue_learning: str


PROFILE_COPY = {
    "ru": ProfileCopy(
        "Имя", "Язык", "Пройдено уроков", "Завершено модулей", "Сохранено разборов", "Продолжить обучение",
    ),
    "uk": ProfileCopy(
        "Ім’я", "Мова", "Пройдено уроків", "Завершено модулів", "Збережено розборів", "Продовжити навчання",
    ),
    "en": ProfileCopy(
        "Name", "Language", "Lessons completed", "Modules completed", "Saved analyses", "Continue learning",
    ),
}


async def profile_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    await query.answer()
    message = private_menu_message(query)
    if message is None:
        return

    user = query.from_user
    end_calculator(context)
    if context.user_data is not None:
        context.user_data.pop(LESSON_VIEW, None)
    language, answers, bookmark_count, completed_exercises = await asyncio.gather(
        user_language(user, context),
        asyncio.to_thread(context.bot_data["lesson_store"].answers, user.id),
        asyncio.to_thread(context.bot_data["bookmark_store"].count, user.id),
        asyncio.to_thread(context.bot_data["practice_store"].completed, user.id),
    )
    copy = PROFILE_COPY[language]
    labels = SECTION_LABELS[language]
    modules = [
        (module.titles[language], module.count_completed(answers), len(module.lessons))
        for module in MODULES.values()
    ]
    lessons_done = sum(done for _, done, _ in modules)
    lessons_total = sum(total for _, _, total in modules)
    modules_done = sum(total > 0 and done == total for _, done, total in modules)
    name = " ".join(user.full_name.split())
    lines = [
        f"{copy.name}: {name}",
        f"{copy.language}: {LANGUAGE_NAMES[language]}",
        "",
        f"{copy.lessons}: {lessons_done}/{lessons_total}",
        *(f"{title} · {done}/{total}" for title, done, total in modules),
        f"{copy.modules}: {modules_done}/{len(modules)}",
        "",
        f"{PRACTICE_COPY[language].progress}: {len(completed_exercises.intersection(EXERCISES))}/{len(EXERCISES)}",
        f"{copy.bookmarks}: {bookmark_count}",
    ]
    text = f"<b>👤 {escape(labels['profile'])}</b>\n\n" + escape("\n".join(lines))
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton(copy.continue_learning, callback_data="menu:continue_learning")],
        [
            InlineKeyboardButton(f"🔖 {labels['bookmarks']}", callback_data="menu:bookmarks"),
            InlineKeyboardButton(COPY[language].settings_button, callback_data="language:open"),
        ],
        back_row(language),
    ])
    await render_menu(query, message, text, keyboard)
