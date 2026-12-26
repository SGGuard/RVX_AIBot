import logging

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from .config import ConfigurationError, Settings
from .handlers import help_command, start

logger = logging.getLogger("rvx_bot")


async def log_update_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Telegram handler failed (%s)", type(context.error).__name__)


def build_application(settings: Settings) -> Application:
    application = Application.builder().token(settings.telegram_token).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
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
            allowed_updates=[Update.MESSAGE],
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
