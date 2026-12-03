"""
Daily Digest Scheduler v1.0
Отправляет ежедневный крипто-дайджест в Telegram канал в 9:00 утра

Функционал:
- 📊 Обзор рынка (BTC, ETH, топ альты)
- 😱 Fear & Greed Index
- 📈 Топ gainers & losers
- 📰 Последние новости
- ⏰ Календарь ключевых событий
"""

import logging
import asyncio
import os
from datetime import datetime, time as datetime_time
from typing import Optional
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from telegram import Bot
from telegram.error import NetworkError, RetryAfter
from dotenv import load_dotenv

from crypto_digest import collect_digest_data
from digest_formatter import format_digest

load_dotenv()

logger = logging.getLogger(__name__)
_sleep = asyncio.sleep

MAX_SEND_RETRIES = 3
MAX_RETRY_DELAY_SECONDS = 30
DATA_COLLECTION_ATTEMPTS = 3
DIGEST_SHUTDOWN_GRACE_SECONDS = 5
DIGEST_SHUTDOWN_CANCEL_SECONDS = 1

# ============================================================================
# КОНФИГУРАЦИЯ
# ============================================================================

TELEGRAM_BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
DIGEST_CHANNEL_ID = os.getenv('DIGEST_CHANNEL_ID', '@RVX_AI')  # ID или @username канала
DIGEST_HOUR = int(os.getenv('DIGEST_HOUR', 9))  # Час отправки (9:00)
DIGEST_MINUTE = int(os.getenv('DIGEST_MINUTE', 0))  # Минуты отправки
DIGEST_TIMEZONE = os.getenv('DIGEST_TIMEZONE', 'UTC')  # Timezone

# Флаги функций
DIGEST_ENABLED = os.getenv('DIGEST_ENABLED', 'true').lower() == 'true'


class DailyDigestScheduler:
    """Планировщик для ежедневного дайджеста"""
    
    def __init__(self):
        self.scheduler: Optional[AsyncIOScheduler] = None
        self.bot: Optional[Bot] = None
        self.is_running = False
        self._active_digest_task: Optional[asyncio.Task[None]] = None
        self._lifecycle_lock = asyncio.Lock()
        
    async def initialize(self) -> None:
        """Инициализировать планировщик и бота"""
        async with self._lifecycle_lock:
            if self.is_running:
                return

            if self.scheduler is not None or self.bot is not None:
                await self._stop_unlocked()

            try:
                self.bot = Bot(token=TELEGRAM_BOT_TOKEN)
                self.scheduler = AsyncIOScheduler()

                if DIGEST_ENABLED:
                    self.scheduler.add_job(
                        self.send_daily_digest,
                        CronTrigger(
                            hour=DIGEST_HOUR,
                            minute=DIGEST_MINUTE,
                            timezone=DIGEST_TIMEZONE,
                        ),
                        id="daily_digest",
                        name="Daily Crypto Digest",
                        misfire_grace_time=300,
                        max_instances=1,
                        coalesce=True,
                        replace_existing=True,
                    )
                    logger.info(
                        "Daily digest scheduled for %02d:%02d %s",
                        DIGEST_HOUR,
                        DIGEST_MINUTE,
                        DIGEST_TIMEZONE,
                    )
                else:
                    logger.info("Daily digest is disabled")

                self.scheduler.start()
                self.is_running = True
                logger.info("Digest scheduler started")
            except Exception as error:
                logger.error(
                    "Digest scheduler initialization failed (%s)",
                    type(error).__name__,
                )
                try:
                    await self._stop_unlocked()
                except Exception as cleanup_error:
                    logger.error(
                        "Digest scheduler initialization cleanup failed (%s)",
                        type(cleanup_error).__name__,
                    )
                raise
    
    async def send_daily_digest(self) -> None:
        """Собрать и отправить ежедневный дайджест"""
        current_task = asyncio.current_task()
        if current_task is not None:
            active_task = self._active_digest_task
            if active_task is not None and not active_task.done() and active_task is not current_task:
                logger.warning("Skipping duplicate daily digest run")
                return
            self._active_digest_task = current_task

        try:
            logger.info("Starting daily digest collection at %s", datetime.now().isoformat())
            digest_data: Optional[dict] = None
            for attempt in range(1, DATA_COLLECTION_ATTEMPTS + 1):
                digest_data = await collect_digest_data()
                if digest_data.get("market_data"):
                    break
                if attempt < DATA_COLLECTION_ATTEMPTS:
                    retry_delay = min(2 ** attempt, MAX_RETRY_DELAY_SECONDS)
                    logger.warning(
                        "Digest data unavailable (attempt %d/%d); retrying in %ss",
                        attempt,
                        DATA_COLLECTION_ATTEMPTS,
                        retry_delay,
                    )
                    await _sleep(retry_delay)
            else:
                logger.warning("Digest data unavailable after %d attempts", DATA_COLLECTION_ATTEMPTS)
                return

            if digest_data is None:
                return
            formatted_digest = format_digest(digest_data)
            if not formatted_digest:
                logger.warning("Formatted digest is empty; skipping send")
                return

            await self.send_message_safe(
                chat_id=DIGEST_CHANNEL_ID,
                text=formatted_digest,
                parse_mode="HTML",
            )
            logger.info("Daily digest sent successfully")
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.error("Daily digest job failed (%s)", type(error).__name__)
        finally:
            if self._active_digest_task is current_task:
                self._active_digest_task = None

    async def send_message_safe(
        self,
        chat_id: str,
        text: str,
        parse_mode: str = "HTML",
        max_retries: int = MAX_SEND_RETRIES,
    ) -> None:
        """
        Безопасно отправить сообщение с повторными попытками
        
        Args:
            chat_id: ID или @username канала
            text: Текст сообщения
            parse_mode: Режим парсинга (HTML или Markdown)
            max_retries: Максимум попыток отправки
        """
        if self.bot is None:
            raise RuntimeError("Digest bot is not initialized")
        if not text.strip():
            raise ValueError("Digest message cannot be empty")
        if not 1 <= max_retries <= MAX_SEND_RETRIES:
            raise ValueError(f"max_retries must be between 1 and {MAX_SEND_RETRIES}")
        
        # Преобразуем числовой ID группы в правильный формат для Telegram
        # Приватные группы: 1003228919683 -> -1001003228919683
        final_chat_id = chat_id
        if isinstance(chat_id, str) and chat_id.isdigit():
            channel_id_int = int(chat_id)
            if channel_id_int > 0:
                final_chat_id = -100 * (channel_id_int // 1000) - (channel_id_int % 1000)
        
        chunks = self._split_message(text, max_length=4096)

        for chunk_index, chunk in enumerate(chunks, start=1):
            for attempt in range(1, max_retries + 1):
                try:
                    await self.bot.send_message(
                        chat_id=final_chat_id,
                        text=chunk,
                        parse_mode=parse_mode
                    )

                    logger.info("Digest message chunk sent (%d/%d)", chunk_index, len(chunks))
                    break
                except RetryAfter as error:
                    if attempt == max_retries:
                        raise
                    retry_delay = min(max(0, error.retry_after), MAX_RETRY_DELAY_SECONDS)
                except NetworkError:
                    if attempt == max_retries:
                        raise
                    retry_delay = min(2 ** attempt, MAX_RETRY_DELAY_SECONDS)

                logger.warning(
                    "Transient Telegram send failure (%d/%d); retrying chunk %d in %ss",
                    attempt,
                    max_retries,
                    chunk_index,
                    retry_delay,
                )
                await _sleep(retry_delay)

    @staticmethod
    def _split_message(text: str, max_length: int = 4096) -> list[str]:
        """
        Разбить сообщение на части если оно слишком длинное
        """
        if max_length < 1:
            raise ValueError("max_length must be positive")
        if len(text) <= max_length:
            return [text]

        parts = []
        current_part = ""

        for line in text.split("\n"):
            while len(line) > max_length:
                if current_part:
                    parts.append(current_part)
                    current_part = ""
                parts.append(line[:max_length])
                line = line[max_length:]

            if len(current_part) + len(line) + bool(current_part) > max_length:
                if current_part:
                    parts.append(current_part)
                current_part = line
            else:
                current_part += ("\n" if current_part else "") + line

        if current_part:
            parts.append(current_part)

        return parts

    async def stop(self) -> None:
        """Остановить планировщик и дождаться активной отправки."""
        async with self._lifecycle_lock:
            await self._stop_unlocked()

    async def _stop_unlocked(self) -> None:
        failures = []
        shutdown_cancelled = False
        scheduler = self.scheduler
        if scheduler is not None and scheduler.running:
            try:
                scheduler.pause()
            except Exception as error:
                failures.append(type(error).__name__)
                logger.error("Digest scheduler pause failed (%s)", type(error).__name__)
            except asyncio.CancelledError:
                shutdown_cancelled = True
                logger.warning("Digest scheduler pause was cancelled")

        active_task = self._active_digest_task
        if active_task is not None and active_task is not asyncio.current_task():
            try:
                await asyncio.wait_for(
                    asyncio.shield(active_task),
                    timeout=DIGEST_SHUTDOWN_GRACE_SECONDS,
                )
            except asyncio.TimeoutError:
                active_task.cancel()
                done, _ = await asyncio.wait(
                    {active_task},
                    timeout=DIGEST_SHUTDOWN_CANCEL_SECONDS,
                )
                if not done:
                    failures.append("active_task_timeout")
                    logger.error("Active digest task did not stop after cancellation")
            except asyncio.CancelledError:
                if not active_task.cancelled():
                    active_task.cancel()
                    shutdown_cancelled = True
                    logger.warning("Digest shutdown was cancelled while waiting for the active job")
                    done, _ = await asyncio.wait(
                        {active_task},
                        timeout=DIGEST_SHUTDOWN_CANCEL_SECONDS,
                    )
                    if not done:
                        failures.append("active_task_timeout")
                        logger.error("Active digest task did not stop after shutdown cancellation")
            except Exception as error:
                failures.append(type(error).__name__)
                logger.error("Active digest task failed during shutdown (%s)", type(error).__name__)

        if scheduler is not None and scheduler.running:
            try:
                scheduler.shutdown(wait=False)
                await _sleep(0)
                if scheduler.running:
                    raise RuntimeError("scheduler is still running")
                self.scheduler = None
            except Exception as error:
                failures.append(type(error).__name__)
                logger.error("Digest scheduler shutdown failed (%s)", type(error).__name__)
            except asyncio.CancelledError:
                shutdown_cancelled = True
                logger.warning("Digest scheduler shutdown was cancelled")
        elif scheduler is not None and not scheduler.running:
            self.scheduler = None

        bot = self.bot
        if bot is not None:
            try:
                await bot.close()
                self.bot = None
            except Exception as error:
                failures.append(type(error).__name__)
                logger.error("Digest bot close failed (%s)", type(error).__name__)
            except asyncio.CancelledError:
                shutdown_cancelled = True
                logger.warning("Digest bot close was cancelled")

        self.is_running = self.scheduler is not None and self.scheduler.running
        if not self.is_running and self.bot is None:
            logger.info("Digest scheduler stopped")
        if shutdown_cancelled:
            raise asyncio.CancelledError
        if failures:
            raise RuntimeError("Digest scheduler shutdown was incomplete")


# ============================================================================
# ГЛОБАЛЬНАЯ ПЕРЕМЕННАЯ ДЛЯ ДОСТУПА ИЗ BOT.PY
# ============================================================================

_digest_scheduler: Optional[DailyDigestScheduler] = None
_digest_scheduler_lock = asyncio.Lock()


async def initialize_digest_scheduler() -> DailyDigestScheduler:
    """Инициализировать глобальный планировщик дайджеста"""
    global _digest_scheduler

    async with _digest_scheduler_lock:
        if _digest_scheduler is not None and _digest_scheduler.is_running:
            return _digest_scheduler
        if _digest_scheduler is not None:
            await _digest_scheduler.stop()

        scheduler = DailyDigestScheduler()
        await scheduler.initialize()
        _digest_scheduler = scheduler
        return scheduler


async def stop_digest_scheduler():
    """Остановить глобальный планировщик дайджеста"""
    global _digest_scheduler

    async with _digest_scheduler_lock:
        if _digest_scheduler is None:
            return
        scheduler = _digest_scheduler
        await scheduler.stop()
        active_task = scheduler._active_digest_task
        if (
            scheduler.scheduler is None
            and scheduler.bot is None
            and (active_task is None or active_task.done())
        ):
            _digest_scheduler = None


def get_digest_scheduler() -> Optional[DailyDigestScheduler]:
    """Получить текущий планировщик дайджеста"""
    return _digest_scheduler


# ============================================================================
# ТЕСТИРОВАНИЕ
# ============================================================================

async def test_digest():
    """Тестировать сбор и форматирование дайджеста"""
    print("\n📊 Testing digest collection...\n")
    
    try:
        digest_data = await collect_digest_data()
        
        if digest_data.get("market_data"):
            print(f"✅ Market data: {len(digest_data['market_data'])} coins")
        else:
            print("⚠️ No market data")
        
        print(f"Fear & Greed: {digest_data.get('fear_greed', {}).get('value_classification', 'N/A')}")
        print(f"News items: {len(digest_data.get('news', []))}")
        print(f"Events: {len(digest_data.get('events', []))}")
        
        formatted = format_digest(digest_data)
        print(f"\n📝 Formatted digest length: {len(formatted)} chars")
        print(f"\n📄 Preview (first 500 chars):\n")
        print(formatted[:500] + "...")
        
    except Exception as e:
        print(f"❌ Error: {e}")


if __name__ == "__main__":
    # Тест
    asyncio.run(test_digest())
