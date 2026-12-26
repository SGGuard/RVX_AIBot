import asyncio
from datetime import datetime, timezone

from telegram import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions, Message, Update
from telegram.error import BadRequest
from telegram.ext import ContextTypes

from .bookmark_store import BookmarkStore
from .handlers import back_row, end_calculator, private_menu_message, user_language
from .locales import BOOKMARK_COPY, COPY, NEWS_COPY, SECTION_LABELS


BOOKMARK_PATTERN = r"^book:(?:save|list:[0-9]{1,9}|(?:open|delete):[0-9]{1,19}:[0-9]{1,9})$"
MAX_BOOKMARK_ID = (1 << 63) - 1
PHOTO_CAPTION_LIMIT = 1024
PREVIEWS_OFF = LinkPreviewOptions(is_disabled=True)
NEWS_HEADINGS = {label for copy in NEWS_COPY.values() for label in copy.headings}


def save_keyboard(language: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(BOOKMARK_COPY[language].save, callback_data="book:save"),
    ]])


def _title(body: str) -> str:
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    first = next((line for line in lines if line not in NEWS_HEADINGS), lines[0] if lines else "")
    title = " ".join(first.split())
    return title if len(title) <= 42 else title[:41].rstrip() + "…"


async def _show(
    query: CallbackQuery, message: Message, text: str, keyboard: InlineKeyboardMarkup
) -> None:
    if message.photo:
        # Only full saved analyses that exceed the caption limit need a new message.
        if len(text.encode("utf-16-le")) // 2 > PHOTO_CAPTION_LIMIT:
            await message.reply_text(text, reply_markup=keyboard, link_preview_options=PREVIEWS_OFF)
            return
        current = message.caption
    else:
        current = message.text
    if current == text and message.reply_markup == keyboard:
        return
    try:
        if message.photo:
            await query.edit_message_caption(text, reply_markup=keyboard)
        else:
            await query.edit_message_text(text, reply_markup=keyboard, link_preview_options=PREVIEWS_OFF)
    except BadRequest as error:
        if not str(error).casefold().startswith("message is not modified"):
            raise


async def _listing(
    store: BookmarkStore, query: CallbackQuery, message: Message, language: str, index: int
) -> None:
    copy = BOOKMARK_COPY[language]
    page = await asyncio.to_thread(store.page, query.from_user.id, index)
    title = f"🔖 {SECTION_LABELS[language]['bookmarks']}"
    rows = [[InlineKeyboardButton(
        _title(item.body), callback_data=f"book:open:{item.id}:{page.index}",
    )] for item in page.entries]
    if page.entries:
        text = f"{title}\n\n{copy.page.format(current=page.index + 1, total=page.count)}"
        navigation = []
        if page.index > 0:
            navigation.append(InlineKeyboardButton("‹", callback_data=f"book:list:{page.index - 1}"))
        if page.index + 1 < page.count:
            navigation.append(InlineKeyboardButton("›", callback_data=f"book:list:{page.index + 1}"))
        if navigation:
            rows.append(navigation)
    else:
        text = f"{title}\n\n{copy.empty}"
    rows.append(back_row(language))
    await _show(query, message, text, InlineKeyboardMarkup(rows))


async def bookmarks_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None or not isinstance(query.data, str):
        return
    language = await user_language(query.from_user, context)
    copy = BOOKMARK_COPY[language]
    message = private_menu_message(query)
    if message is None:
        await query.answer(copy.missing, show_alert=True)
        return

    store = context.bot_data["bookmark_store"]
    owner = query.from_user.id
    if query.data == "book:save":
        if (
            not message.text
            or not message.from_user
            or message.from_user.id != context.bot.id
            or message.reply_markup is None
            or not any(
                button.callback_data == "book:save"
                for row in message.reply_markup.inline_keyboard for button in row
            )
        ):
            await query.answer(copy.missing, show_alert=True)
            return
        added = await asyncio.to_thread(store.add, owner, message.message_id, message.text)
        await query.answer(copy.saved if added else copy.already_saved)
        return

    if query.data == "menu:bookmarks" or query.data.startswith("book:list:"):
        end_calculator(context)
        index = 0 if query.data == "menu:bookmarks" else int(query.data.rsplit(":", 1)[1])
        await query.answer()
        await _listing(store, query, message, language, index)
        return

    _, action, raw_id, raw_index = query.data.split(":")
    bookmark_id, index = int(raw_id), int(raw_index)
    if action == "delete":
        deleted = bookmark_id <= MAX_BOOKMARK_ID and await asyncio.to_thread(store.delete, owner, bookmark_id)
        await query.answer(copy.deleted if deleted else copy.missing)
        await _listing(store, query, message, language, index)
        return

    bookmark = await asyncio.to_thread(store.get, owner, bookmark_id) if bookmark_id <= MAX_BOOKMARK_ID else None
    if bookmark is None:
        await query.answer(copy.missing)
        await _listing(store, query, message, language, index)
        return
    await query.answer()
    date_format = "%Y-%m-%d %H:%M UTC" if language == "en" else "%d.%m.%Y %H:%M UTC"
    date = datetime.fromtimestamp(bookmark.saved_at, tz=timezone.utc).strftime(date_format)
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton(copy.delete, callback_data=f"book:delete:{bookmark.id}:{index}"),
        InlineKeyboardButton(COPY[language].back_button, callback_data=f"book:list:{index}"),
    ]])
    await _show(query, message, f"{copy.saved_at.format(date=date)}\n\n{bookmark.body}", keyboard)
