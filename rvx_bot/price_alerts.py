import asyncio
import logging
from datetime import datetime, timezone
from decimal import Decimal

from telegram import Bot, LinkPreviewOptions
from telegram.constants import ParseMode
from telegram.error import BadRequest, NetworkError, TelegramError

from .alert_store import AlertStore, PriceAlert
from .alert_text import alert_notification
from .language_store import LanguageStore
from .market import CACHE_SECONDS, MarketCoin, MarketData, MarketSnapshot


logger = logging.getLogger("rvx_bot")
CHECK_INTERVAL = 600
SEND_TIMEOUT = 12


def _fresh_quote(coin: MarketCoin, now: datetime) -> bool:
    return (
        coin.price is not None and coin.price.is_finite() and coin.price > 0
        and coin.updated is not None and 0 <= (now - coin.updated).total_seconds() <= CACHE_SECONDS
    )


def fresh_coins(snapshot: MarketSnapshot) -> dict[str, MarketCoin]:
    if snapshot.stale:
        return {}
    now = datetime.now(timezone.utc)
    return {coin.id: coin for coin in snapshot.coins if _fresh_quote(coin, now)}


def threshold_met(direction: str, threshold: Decimal, price: Decimal) -> bool:
    return price >= threshold if direction == "up" else price <= threshold


class AlertMonitor:
    def __init__(self, store: AlertStore, languages: LanguageStore, market: MarketData, bot: Bot) -> None:
        self.store = store
        self.languages = languages
        self.market = market
        self.bot = bot

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        due = loop.time() + CHECK_INTERVAL
        while True:
            await asyncio.sleep(max(0, due - loop.time()))
            due = loop.time() + CHECK_INTERVAL
            try:
                await self.check_once()
            except Exception as error:
                logger.error("Price alert check failed (%s)", type(error).__name__)
            if due <= loop.time():
                due = loop.time() + CHECK_INTERVAL

    async def check_once(self) -> None:
        active = await asyncio.to_thread(self.store.active)
        if not active:
            return
        coins = fresh_coins(await self.market.snapshot())
        for alert in active:
            coin = coins.get(alert.coin_id)
            if coin is not None and coin.updated.timestamp() >= alert.created_at and threshold_met(
                alert.direction, alert.threshold, coin.price,
            ):
                await self._deliver(alert, coin)

    async def _deliver(self, alert: PriceAlert, coin: MarketCoin) -> None:
        language = await asyncio.to_thread(self.languages.get, alert.user_id) or alert.language
        text = alert_notification(language, alert, coin)
        if not _fresh_quote(coin, datetime.now(timezone.utc)):
            return
        # Commit the claim before Telegram I/O. An interrupted or ambiguous send is never retried.
        if not await asyncio.to_thread(self.store.claim, alert.id):
            return
        try:
            await asyncio.wait_for(self.bot.send_message(
                chat_id=alert.user_id, text=text, parse_mode=ParseMode.HTML,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            ), timeout=SEND_TIMEOUT)
        except BadRequest as error:
            status = "failed"
            logger.warning("Price alert delivery rejected (%s)", type(error).__name__)
        except (asyncio.TimeoutError, NetworkError) as error:
            status = "unknown"
            logger.warning("Price alert delivery unknown (%s)", type(error).__name__)
        except TelegramError as error:
            status = "failed"
            logger.warning("Price alert delivery rejected (%s)", type(error).__name__)
        else:
            status = "sent"
        await asyncio.to_thread(self.store.finish, alert.id, status)
