import asyncio
import logging
import sqlite3
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx
from telegram import BotCommand, BotCommandScopeChat, Update
from telegram.constants import ChatType
from telegram.error import TelegramError
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes, MessageHandler, TypeHandler, filters,
)

from .alert_handlers import ALERT_PATTERN, alert_callback
from .alert_store import AlertStore
from .analytics_copy import STATS_COPY
from .analytics_handlers import STATS_PATTERN, observe_usage, stats_callback, stats_command
from .analytics_store import ANALYTICS_STORE, AnalyticsStore
from .analytics_writer import ANALYTICS_WRITER, AnalyticsWriter
from .bookmark_handlers import BOOKMARK_PATTERN, bookmarks_callback
from .bookmark_store import BookmarkStore
from .calculator_handlers import CALCULATOR_PATTERN, calculator_callback
from .chat_updates import ChatUpdateProcessor
from .config import ConfigurationError, Settings
from .glossary_handlers import GLOSSARY_PATTERN, glossary_callback
from .handlers import (
    WELCOME_IMAGE, help_command, language_callback, menu_callback, preload_welcome, settings_command, start,
)
from .language_store import LanguageStore
from .lesson_handlers import LESSON_PATTERN, lessons_callback
from .lesson_store import LessonStore
from .locales import COPY, DEFAULT_LANGUAGE
from .macro_alert_handlers import MACRO_ALERT_PATTERN, macro_alert_callback
from .macro_alert_store import MacroAlertStore
from .macro_alerts import MacroAlertMonitor
from .macro_calendar import MacroCalendar
from .macro_handlers import CALENDAR_PATTERN, economic_calendar_callback
from .market import MarketData
from .market_handlers import MARKET_PATTERN, market_callback
from .news import GeminiNewsExplainer
from .news_handlers import acknowledge_old_news_button, receive_news
from .portfolio_handlers import PORTFOLIO_PATTERN, portfolio_callback
from .portfolio_store import PortfolioStore
from .practice_handlers import PRACTICE_PATTERN, practice_callback
from .practice_store import PracticeStore
from .price_alerts import AlertMonitor
from .profile_handlers import profile_callback
from .resource_handlers import RESOURCE_PATTERN, resource_callback
from .sec_edgar import SecReports
from .stock_handlers import STOCK_PATTERN, stocks_callback
from .trade_journal_handlers import JOURNAL_PATTERN, discard_journal_confirmation, journal_callback
from .trade_journal_store import TradeJournalStore
from .watchlist_handlers import WATCHLIST_PATTERN, watchlist_callback
from .watchlist_store import WatchlistStore
from .welcome_photo import WelcomePhoto

logger = logging.getLogger("rvx_bot")


async def log_update_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Telegram handler failed (%s)", type(context.error).__name__)


def _remember_stats_scope(path: Path, owner: int) -> None:
    with NamedTemporaryFile(dir=path.parent, prefix=".stats-menu-", delete=False) as temporary:
        staged = Path(temporary.name)
        try:
            temporary.write(str(owner).encode("ascii"))
            temporary.flush()
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


async def register_commands(application: Application, owner: int | None, scope_path: Path) -> None:
    menus = {}
    for language, copy in COPY.items():
        code = None if language == DEFAULT_LANGUAGE else language
        commands = [
            BotCommand("start", copy.start_description),
            BotCommand("help", copy.help_description),
            BotCommand("settings", copy.settings_description),
        ]
        menus[language] = (code, commands)
        try:
            await application.bot.set_my_commands(commands, language_code=code)
        except TelegramError as error:
            logger.warning("Could not update Telegram commands (%s)", type(error).__name__)

    try:
        try:
            previous = int(await asyncio.to_thread(scope_path.read_text, encoding="ascii"))
            if not 0 < previous < 2**52:
                raise ValueError("Invalid Telegram command scope")
        except FileNotFoundError:
            previous = None
        if previous is not None and previous != owner:
            # Telegram retains scoped commands across restarts and configuration changes.
            for code, _ in menus.values():
                await application.bot.delete_my_commands(scope=BotCommandScopeChat(previous), language_code=code)
            await asyncio.to_thread(scope_path.unlink, missing_ok=True)
        if owner is None:
            return
        chat = await application.bot.get_chat(owner)
        if chat.id != owner or chat.type != ChatType.PRIVATE:
            logger.warning("Could not verify a private chat for the Telegram stats menu")
            return

        # Record the scope before registration so that even a partial update can be removed.
        if previous != owner:
            await asyncio.to_thread(_remember_stats_scope, scope_path, owner)
        scope = BotCommandScopeChat(owner)
        for language, (code, commands) in menus.items():
            await application.bot.set_my_commands(
                [*commands, BotCommand("stats", STATS_COPY[language].title)],
                language_code=code,
                scope=scope,
            )
        logger.info("Telegram stats menu registered in the configured private chat.")
    except (TelegramError, OSError, ValueError) as error:
        logger.warning("Could not update the Telegram stats menu (%s)", type(error).__name__)


def build_application(settings: Settings) -> Application:
    store = LanguageStore(settings.language_db)
    store.initialize()
    bookmarks = BookmarkStore(settings.language_db)
    bookmarks.initialize()
    lessons = LessonStore(settings.language_db)
    lessons.initialize()
    practice = PracticeStore(settings.language_db)
    practice.initialize()
    watchlist = WatchlistStore(settings.language_db)
    watchlist.initialize()
    alerts = AlertStore(settings.language_db)
    alerts.initialize()
    portfolio = PortfolioStore(settings.language_db)
    portfolio.initialize()
    journal = TradeJournalStore(settings.language_db)
    journal.initialize()
    macro_alerts = MacroAlertStore(settings.language_db)
    macro_alerts.initialize()
    analytics = None
    if settings.admin_user_id is not None:
        try:
            analytics = AnalyticsStore.open(settings.language_db)
        except (sqlite3.Error, OSError, ValueError) as error:
            logger.warning("Analytics startup unavailable (%s)", type(error).__name__)

    analytics_writer = AnalyticsWriter(analytics) if analytics is not None else None

    async def initialize(application: Application) -> None:
        await register_commands(application, settings.admin_user_id, settings.language_db.with_suffix(".stats-menu-owner"))
        if analytics_writer is not None:
            analytics_writer.start()
        calendar_client = httpx.AsyncClient(headers={"User-Agent": "RVX_AIBot/1.0 (public release calendar)"})
        calendar = MacroCalendar(calendar_client)
        application.bot_data["macro_calendar"] = calendar
        macro_monitor = MacroAlertMonitor(macro_alerts, store, calendar, application.bot)
        application.bot_data["macro_alert_monitor_task"] = asyncio.create_task(macro_monitor.run())
        if settings.sec_user_agent:
            sec_client = httpx.AsyncClient(headers={"User-Agent": settings.sec_user_agent, "Accept": "application/json"})
            application.bot_data["sec_reports"] = SecReports(sec_client)
        if settings.coingecko_api_key:
            market_client = httpx.AsyncClient(headers={"x-cg-demo-api-key": settings.coingecko_api_key})
            application.bot_data["market_client"] = market_client
            market = MarketData(market_client)
            application.bot_data["market_data"] = market
            monitor = AlertMonitor(alerts, store, market, application.bot)
            application.bot_data["alert_monitor_task"] = asyncio.create_task(monitor.run())
        if settings.gemini_api_key:
            client = httpx.AsyncClient(
                headers={"x-goog-api-key": settings.gemini_api_key},
                timeout=httpx.Timeout(18, connect=3),
            )
            application.bot_data["news_explainer"] = GeminiNewsExplainer(client)

    async def stop_background_tasks(application: Application) -> None:
        if analytics_writer is not None:
            await analytics_writer.close()
        for key in ("macro_alert_monitor_task", "alert_monitor_task"):
            task = application.bot_data.pop(key, None)
            if task is not None:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    async def close(application: Application) -> None:
        await stop_background_tasks(application)
        calendar = application.bot_data.pop("macro_calendar", None)
        if calendar is not None:
            await calendar.client.aclose()
        sec_reports = application.bot_data.pop("sec_reports", None)
        if sec_reports is not None:
            await sec_reports.client.aclose()
        market_client = application.bot_data.pop("market_client", None)
        if market_client is not None:
            application.bot_data.pop("market_data", None)
            await market_client.aclose()
        explainer = application.bot_data.pop("news_explainer", None)
        if explainer is not None:
            await explainer.client.aclose()

    application = (
        Application.builder()
        .token(settings.telegram_token)
        .concurrent_updates(ChatUpdateProcessor())
        .post_init(initialize)
        .post_stop(stop_background_tasks)
        .post_shutdown(close)
        .build()
    )
    application.bot_data["language_store"] = store
    if settings.admin_user_id is not None:
        application.bot_data["analytics_admin"] = settings.admin_user_id
        application.bot_data["analytics_test_ids"] = settings.analytics_test_ids | {settings.admin_user_id}
    if analytics_writer is not None:
        application.bot_data[ANALYTICS_STORE] = analytics
        application.bot_data[ANALYTICS_WRITER] = analytics_writer
        application.add_handler(TypeHandler(Update, observe_usage), group=1)
    application.bot_data["bookmark_store"] = bookmarks
    application.bot_data["lesson_store"] = lessons
    application.bot_data["practice_store"] = practice
    application.bot_data["watchlist_store"] = watchlist
    application.bot_data["alert_store"] = alerts
    application.bot_data["portfolio_store"] = portfolio
    application.bot_data["trade_journal_store"] = journal
    application.bot_data["macro_alert_store"] = macro_alerts
    application.bot_data["welcome_photo"] = WelcomePhoto(
        WELCOME_IMAGE, settings.language_db.with_suffix(".welcome-photo.json"),
    )
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("settings", settings_command, filters.ChatType.PRIVATE))
    application.add_handler(CommandHandler("stats", stats_command))
    application.add_handler(CallbackQueryHandler(stats_callback, pattern=STATS_PATTERN))
    if settings.welcome_preload_chat_id is not None:
        owner = settings.welcome_preload_chat_id
        application.add_handler(CommandHandler(
            "preload_welcome", preload_welcome,
            filters.ChatType.PRIVATE & filters.Chat(chat_id=owner) & filters.User(user_id=owner),
        ))
    application.add_handler(CallbackQueryHandler(
        language_callback, pattern=r"^language:(?:open|ru|uk|en)$"
    ))
    application.add_handler(CallbackQueryHandler(bookmarks_callback, pattern=r"^menu:bookmarks$"))
    application.add_handler(CallbackQueryHandler(bookmarks_callback, pattern=BOOKMARK_PATTERN))
    application.add_handler(CallbackQueryHandler(calculator_callback, pattern=CALCULATOR_PATTERN))
    application.add_handler(CallbackQueryHandler(lessons_callback, pattern=LESSON_PATTERN))
    application.add_handler(CallbackQueryHandler(glossary_callback, pattern=GLOSSARY_PATTERN))
    application.add_handler(CallbackQueryHandler(practice_callback, pattern=PRACTICE_PATTERN))
    application.add_handler(CallbackQueryHandler(profile_callback, pattern=r"^menu:profile$"))
    application.add_handler(CallbackQueryHandler(resource_callback, pattern=RESOURCE_PATTERN))
    application.add_handler(CallbackQueryHandler(market_callback, pattern=MARKET_PATTERN))
    application.add_handler(CallbackQueryHandler(alert_callback, pattern=ALERT_PATTERN))
    application.add_handler(CallbackQueryHandler(watchlist_callback, pattern=WATCHLIST_PATTERN))
    application.add_handler(CallbackQueryHandler(portfolio_callback, pattern=PORTFOLIO_PATTERN))
    application.add_handler(CallbackQueryHandler(discard_journal_confirmation), group=-1)
    application.add_handler(CallbackQueryHandler(journal_callback, pattern=JOURNAL_PATTERN))
    application.add_handler(CallbackQueryHandler(stocks_callback, pattern=STOCK_PATTERN))
    application.add_handler(CallbackQueryHandler(economic_calendar_callback, pattern=CALENDAR_PATTERN))
    application.add_handler(CallbackQueryHandler(macro_alert_callback, pattern=MACRO_ALERT_PATTERN))
    application.add_handler(CallbackQueryHandler(menu_callback, pattern=r"^menu:[a-z_]+$"))
    application.add_handler(CallbackQueryHandler(acknowledge_old_news_button, pattern=r"^news:open$"))
    application.add_handler(MessageHandler(
        filters.ChatType.PRIVATE
        & ~filters.COMMAND
        & (filters.TEXT | filters.CAPTION | filters.PHOTO | filters.Document.IMAGE),
        receive_news,
    ))
    application.add_error_handler(log_update_error)
    return application


def main() -> int:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    # SDK and HTTP logs can contain request URLs with the bot token.
    handler.addFilter(lambda record: record.name == logger.name)
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    try:
        settings = Settings.from_env()
        application = build_application(settings)
        logger.info("Starting Telegram polling.")
        application.run_polling(
            allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY],
            bootstrap_retries=0,
        )
    except ConfigurationError as error:
        logger.error("%s", error)
        return 1
    except Exception as error:
        logger.error("Telegram bot stopped with an error (%s)", type(error).__name__)
        return 1

    logger.info("Telegram bot stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
