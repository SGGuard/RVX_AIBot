import os
import sys
import logging
import json
import binascii
import struct
import math
import re
import hashlib
import hmac
import asyncio
import base64
import threading
import ipaddress
import secrets
import socket
import warnings
from io import BytesIO
from email.parser import HeaderParser
from email.policy import default as email_policy
from typing import Optional, Any, Dict, List, AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from time import perf_counter
from urllib.parse import urljoin

# ============================================================================
# CRITICAL: Prevent API server from running in Railway
# ============================================================================
if os.getenv('RAILWAY_ENVIRONMENT') or os.getenv('RAILWAY_PROJECT_ID'):
    print("❌ ERROR: API server cannot run in Railway environment!")
    print("    Railway is configured to run BOT ONLY via bot.py")
    print("    This file (api_server.py) must NOT be executed")
    sys.exit(1)

from fastapi import Depends, FastAPI, HTTPException, Request, status, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.requests import ClientDisconnect
from starlette.routing import Match
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from pydantic import BaseModel, Field, field_validator, model_validator
from PIL import Image, UnidentifiedImageError
from dotenv import load_dotenv
from starlette.concurrency import run_in_threadpool
import aiohttp
import httpx
from yarl import URL

# DeepSeek AI (OpenAI compatible) + Google Gemini
from openai import APIError as OpenAIAPIError
from openai import AsyncOpenAI
from google import genai
from google.genai.errors import APIError as GeminiAPIError
from google.genai import types

# 🎯 OLLAMA LOCAL LLM (v1.0) - локальная LLM без интернета!
from ollama_client import initialize_ollama, get_ollama_client

# TIER 1 Optimizations (v0.22.0)
from tier1_optimizations import cache_manager

# Limited Cache (v1.0) - исправление утечки памяти
from limited_cache import LimitedCache

# AI Quality Fixer - улучшение качества ответов AI (v0.1.0)
from ai_quality_fixer import AIQualityValidator, get_improved_system_prompt

# PHASE 6b: Prometheus Metrics (Issue #20)
from prometheus_client import (
    Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST, CollectorRegistry
)
from prometheus_metrics import (
    record_request, record_error, record_cache_hit, record_cache_miss,
    record_rate_limit, record_fallback,
    record_http_request,
    set_provider_availability, record_provider_latency, set_uptime, set_cache_size,
    MetricsTracker, record_ai_usage, record_ai_budget_rejected,
    record_cache_operation, record_deduplication,
    record_ai_provider_outcome,
    record_ai_operation,
    record_ai_provider_calls_avoided,
    record_ai_deadline_expiration,
    record_ai_limiter_rejection,
)
from ai_circuit_breaker import (
    build_circuit_registry,
    classify_provider_error,
)
from ai_request_deadline import (
    AIDeadlineExpired,
    AIRequestDeadline,
    build_ai_operation_timeout,
)
from prometheus_metrics import (
    record_ai_circuit_transition,
    record_ai_circuit_skipped,
    record_ai_circuit_probe,
)
from ai_usage_budget import (
    AIUsageBudgetRejected,
    AIUsageBudgetUnavailable,
    UsageMetadata,
    build_ai_usage_budget,
    create_sync_redis_client,
    extract_usage_metadata,
)
from ai_response_cache import (
    CacheUnavailable,
    RedisDeduplicator,
    RedisResponseCache,
    create_async_redis_client,
)

# Drops Tracker - для информации о дропах и активностях (v0.15.0)
from drops_tracker import (
    get_trending_tokens, get_nft_drops, get_activities,
    get_drops_by_chain, get_token_info
)

# ============================================================================
# 🔐 SECURITY MODULES v1.0 - Production-Grade Security
# ============================================================================
from security_manager import security_manager, SECURITY_HEADERS
from api_auth_manager import api_key_manager, init_auth_database
from audit_logger import audit_logger
from secrets_manager import get_safe_logger
from security_middleware import get_client_ip
from rvx_rate_limiter import (
    RedisRateLimiter,
    RedisRateLimiterUnavailable,
    create_redis_client,
)
from operation_limiter import (
    OperationCapacityUnavailable,
    OperationLimiter,
)

# =============================================================================
# КОНФИГУРАЦИЯ И НАСТРОЙКА
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("RVX_API")

load_dotenv()
USER_ID_SIGNING_SECRET = os.getenv("USER_ID_SIGNING_SECRET", "").strip()

# ✅ CRITICAL FIX #3: Validate configuration on API startup
# =============================================================================
try:
    from config import validate_config, ENVIRONMENT
    validate_config(require_bot=False)
    logger.info("✅ API Configuration validation PASSED")
except ValueError as e:
    logger.critical("Configuration validation failed (%s)", type(e).__name__)
    logger.critical("🛑 API cannot start with invalid configuration. Fix the errors above and retry.")
    sys.exit(1)
except Exception as e:
    logger.error("Unexpected configuration validation error (%s)", type(e).__name__)
    # Continue anyway - don't force exit on unexpected errors

# =============================================================================
# SECURITY UTILITIES (Critical Fix #2: Mask secrets in logs)
# =============================================================================

def mask_secret(secret: str, show_chars: int = 4) -> str:
    """Маскирует чувствительные строки для логирования."""
    if not secret or len(secret) <= show_chars * 2:
        return "***" * 3
    return f"{secret[:show_chars]}...{secret[-show_chars:]}"

def get_error_id() -> str:
    """Генерирует уникальный ID ошибки для логирования без раскрытия стека."""
    import uuid
    return str(uuid.uuid4())[:8]


def resolve_request_id() -> str:
    """Create an opaque request ID instead of trusting caller-supplied values."""
    return secrets.token_hex(16)


def get_observability_route(request: Request) -> str:
    route = getattr(request.scope.get("route"), "path", None)
    if isinstance(route, str):
        return route

    for candidate in app.router.routes:
        match, _ = candidate.matches(request.scope)
        if match == Match.FULL:
            return candidate.path
    return "<unmatched>"


def set_observability_error(
    request: Request,
    category: str,
    error: Optional[BaseException] = None,
) -> None:
    request.state.observability_error_category = category
    if error is not None:
        request.state.observability_error_type = type(error).__name__

# DeepSeek конфигурация (основной AI провайдер)
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
DEEPSEEK_TEMPERATURE = float(os.getenv("DEEPSEEK_TEMPERATURE", "0.3"))
DEEPSEEK_MAX_TOKENS = int(os.getenv("DEEPSEEK_MAX_TOKENS", "1500"))

# 🎯 OLLAMA конфигурация (локальная LLM без интернета - ПРИОРИТЕТ 1!)
OLLAMA_ENABLED = os.getenv("OLLAMA_ENABLED", "true").lower() == "true"
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5")
OLLAMA_TIMEOUT = int(os.getenv("OLLAMA_TIMEOUT", "60"))
OLLAMA_TEMPERATURE = float(os.getenv("OLLAMA_TEMPERATURE", "0.3"))
OLLAMA_MAX_TOKENS = int(os.getenv("OLLAMA_MAX_TOKENS", "1500"))

# Gemini конфигурация (резервный провайдер)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
MAX_TEXT_LENGTH = int(os.getenv("MAX_TEXT_LENGTH", "4096"))
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "models/gemini-2.5-flash")
GEMINI_TEMPERATURE = float(os.getenv("GEMINI_TEMPERATURE", "0.3"))
GEMINI_MAX_TOKENS = int(os.getenv("GEMINI_MAX_TOKENS", "1500"))
GEMINI_TIMEOUT = int(os.getenv("GEMINI_TIMEOUT", "30"))
CACHE_ENABLED = os.getenv("CACHE_ENABLED", "true").lower() == "true"
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "*").split(",")
RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "true").lower() == "true"
RATE_LIMIT_REQUESTS = int(os.getenv("RATE_LIMIT_REQUESTS", "10"))  # запросов
RATE_LIMIT_WINDOW = int(os.getenv("RATE_LIMIT_WINDOW", "60"))  # секунд
RATE_LIMIT_PER_IP = os.getenv("RATE_LIMIT_PER_IP", "true").lower() == "true"
CACHE_TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "3600"))  # 1 час по умолчанию
CACHE_CLEANUP_INTERVAL = int(os.getenv("CACHE_CLEANUP_INTERVAL", "300"))  # 5 минут
MAX_REQUEST_BODY_BYTES = int(os.getenv("MAX_REQUEST_BODY_BYTES", str(100 * 1024)))
REQUEST_BODY_TIMEOUT_SECONDS = float(
    os.getenv("REQUEST_BODY_TIMEOUT_SECONDS", "30")
)
MAX_CONCURRENT_IMAGE_VALIDATIONS = int(
    os.getenv("MAX_CONCURRENT_IMAGE_VALIDATIONS", "2")
)
MAX_CONCURRENT_IMAGE_OPERATIONS = int(
    os.getenv("MAX_CONCURRENT_IMAGE_OPERATIONS", "4")
)
MAX_CONCURRENT_AI_OPERATIONS = int(
    os.getenv("MAX_CONCURRENT_AI_OPERATIONS", "8")
)
AI_CACHE_ENABLED = os.getenv("AI_CACHE_ENABLED", "true").lower() == "true"
AI_CACHE_TTL_NEWS_SECONDS = int(
    os.getenv("AI_CACHE_TTL_NEWS_SECONDS", "3600")
)
AI_CACHE_TTL_IMAGE_SECONDS = int(
    os.getenv("AI_CACHE_TTL_IMAGE_SECONDS", "900")
)
AI_CACHE_MAX_ENTRY_BYTES = int(
    os.getenv("AI_CACHE_MAX_ENTRY_BYTES", str(64 * 1024))
)
AI_DEDUP_WAIT_SECONDS = float(
    os.getenv("AI_DEDUP_WAIT_SECONDS", "5")
)
AI_DEDUP_LOCK_TTL_SECONDS = int(
    os.getenv("AI_DEDUP_LOCK_TTL_SECONDS", "30")
)

if MAX_REQUEST_BODY_BYTES <= 0:
    raise ValueError("MAX_REQUEST_BODY_BYTES must be positive")
if (
    not math.isfinite(REQUEST_BODY_TIMEOUT_SECONDS)
    or REQUEST_BODY_TIMEOUT_SECONDS <= 0
):
    raise ValueError("REQUEST_BODY_TIMEOUT_SECONDS must be finite and positive")
if not 1 <= MAX_CONCURRENT_IMAGE_VALIDATIONS <= 8:
    raise ValueError("MAX_CONCURRENT_IMAGE_VALIDATIONS must be between 1 and 8")
if not 1 <= MAX_CONCURRENT_IMAGE_OPERATIONS <= 32:
    raise ValueError("MAX_CONCURRENT_IMAGE_OPERATIONS must be between 1 and 32")
if not 1 <= MAX_CONCURRENT_AI_OPERATIONS <= 64:
    raise ValueError("MAX_CONCURRENT_AI_OPERATIONS must be between 1 and 64")
if not 1 <= AI_CACHE_TTL_NEWS_SECONDS <= 24 * 60 * 60:
    raise ValueError("AI_CACHE_TTL_NEWS_SECONDS must be between 1 and 86400")
if not 1 <= AI_CACHE_TTL_IMAGE_SECONDS <= 24 * 60 * 60:
    raise ValueError("AI_CACHE_TTL_IMAGE_SECONDS must be between 1 and 86400")
if not 1024 <= AI_CACHE_MAX_ENTRY_BYTES <= 1024 * 1024:
    raise ValueError("AI_CACHE_MAX_ENTRY_BYTES must be between 1024 and 1048576")
if not math.isfinite(AI_DEDUP_WAIT_SECONDS) or not 0.1 <= AI_DEDUP_WAIT_SECONDS <= 30:
    raise ValueError("AI_DEDUP_WAIT_SECONDS must be between 0.1 and 30")
if not 1 <= AI_DEDUP_LOCK_TTL_SECONDS <= 300:
    raise ValueError("AI_DEDUP_LOCK_TTL_SECONDS must be between 1 and 300")

JSON_BODY_PATHS = frozenset(
    {
        "/auth/verify_api_key",
        "/explain_news",
        "/analyze_image",
        "/teach_lesson",
    }
)
BODY_GUARD_EXCLUDED_PATHS = frozenset(
    {"/health", "/docs", "/redoc", "/openapi.json"}
)
MAX_JSON_NESTING_DEPTH = 16
MAX_JSON_COLLECTION_ITEMS = 256
MAX_JSON_NODES = 2048


class RequestBodyGuardMiddleware:
    """Bound and validate HTTP request bodies before FastAPI parses them."""

    def __init__(
        self,
        app: ASGIApp,
        max_body_bytes: int,
        body_timeout_seconds: float,
        json_body_paths: frozenset[str] = JSON_BODY_PATHS,
        excluded_paths: frozenset[str] = BODY_GUARD_EXCLUDED_PATHS,
    ) -> None:
        if max_body_bytes <= 0:
            raise ValueError("max_body_bytes must be positive")
        if not math.isfinite(body_timeout_seconds) or body_timeout_seconds <= 0:
            raise ValueError("body_timeout_seconds must be finite and positive")
        self.app = app
        self.max_body_bytes = max_body_bytes
        self.body_timeout_seconds = body_timeout_seconds
        self.json_body_paths = json_body_paths
        self.excluded_paths = excluded_paths

    @staticmethod
    def _header_values(scope: Scope, name: bytes) -> list[bytes]:
        return [
            value
            for header_name, value in scope.get("headers", [])
            if header_name.lower() == name
        ]

    @staticmethod
    def _content_length_status(
        values: list[bytes],
        max_body_bytes: int,
    ) -> tuple[int | None, int | None]:
        if not values:
            return None, None
        if len(values) != 1:
            return None, status.HTTP_400_BAD_REQUEST

        value = values[0].strip(b" \t")
        if (
            not value
            or any(digit < ord("0") or digit > ord("9") for digit in value)
        ):
            return None, status.HTTP_400_BAD_REQUEST

        normalized = value.lstrip(b"0") or b"0"
        limit = str(max_body_bytes).encode("ascii")
        if len(normalized) > len(limit) or (
            len(normalized) == len(limit) and normalized > limit
        ):
            return None, status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
        return int(normalized), None

    @staticmethod
    def _content_type_status(values: list[bytes]) -> int | None:
        if not values:
            return status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
        if len(values) != 1:
            return status.HTTP_400_BAD_REQUEST

        try:
            value = values[0].decode("ascii")
            if "\r" in value or "\n" in value:
                return status.HTTP_400_BAD_REQUEST
            parsed = HeaderParser(policy=email_policy).parsestr(
                f"Content-Type: {value}\n\n"
            )["Content-Type"]
        except (UnicodeDecodeError, ValueError):
            return status.HTTP_400_BAD_REQUEST

        if parsed is None or parsed.defects:
            return status.HTTP_400_BAD_REQUEST
        media_type = parsed.content_type.lower()
        if media_type == "application/json" or (
            media_type.startswith("application/")
            and media_type.endswith("+json")
        ):
            return None
        return status.HTTP_415_UNSUPPORTED_MEDIA_TYPE

    @staticmethod
    def _json_structure_is_bounded(value: Any) -> bool:
        pending = [(value, 0)]
        visited_nodes = 0
        while pending:
            item, depth = pending.pop()
            visited_nodes += 1
            if visited_nodes > MAX_JSON_NODES:
                return False

            if isinstance(item, dict):
                if len(item) > MAX_JSON_COLLECTION_ITEMS:
                    return False
                if item and depth >= MAX_JSON_NESTING_DEPTH:
                    return False
                pending.extend((child, depth + 1) for child in item.values())
            elif isinstance(item, list):
                if len(item) > MAX_JSON_COLLECTION_ITEMS:
                    return False
                if item and depth >= MAX_JSON_NESTING_DEPTH:
                    return False
                pending.extend((child, depth + 1) for child in item)
        return True

    @staticmethod
    async def _reject(
        scope: Scope,
        receive: Receive,
        send: Send,
        status_code: int,
        message: str,
    ) -> None:
        content: dict[str, Any] = {"simplified_text": message}
        if status_code != status.HTTP_413_REQUEST_ENTITY_TOO_LARGE:
            content.update({"cached": False, "processing_time_ms": None})
        response = JSONResponse(status_code=status_code, content=content)
        await response(scope, receive, send)

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http" or scope.get("path") in self.excluded_paths:
            await self.app(scope, receive, send)
            return

        content_length_values = self._header_values(scope, b"content-length")
        transfer_encoding_values = self._header_values(
            scope,
            b"transfer-encoding",
        )
        if transfer_encoding_values and content_length_values:
            await self._reject(
                scope,
                receive,
                send,
                status.HTTP_400_BAD_REQUEST,
                "Invalid request headers",
            )
            return

        content_length, error_status = self._content_length_status(
            content_length_values,
            self.max_body_bytes,
        )
        if error_status is not None:
            message = (
                "Request too large"
                if error_status == status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
                else "Invalid request headers"
            )
            await self._reject(scope, receive, send, error_status, message)
            return

        if len(transfer_encoding_values) > 1 or any(
            value.strip().lower() != b"chunked"
            for value in transfer_encoding_values
        ):
            await self._reject(
                scope,
                receive,
                send,
                status.HTTP_400_BAD_REQUEST,
                "Invalid request headers",
            )
            return

        has_declared_body = (
            (content_length is not None and content_length > 0)
            or bool(transfer_encoding_values)
        )
        expects_json = (
            scope.get("method") == "POST"
            and scope.get("path") in self.json_body_paths
        )
        content_type_checked = False
        if has_declared_body and expects_json:
            content_type_status = self._content_type_status(
                self._header_values(scope, b"content-type")
            )
            if content_type_status is not None:
                message = (
                    "Invalid Content-Type"
                    if content_type_status == status.HTTP_400_BAD_REQUEST
                    else "Unsupported Media Type"
                )
                await self._reject(
                    scope,
                    receive,
                    send,
                    content_type_status,
                    message,
                )
                return
            content_type_checked = True

        body = bytearray()
        deadline = asyncio.get_running_loop().time() + self.body_timeout_seconds
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                await self._reject(
                    scope,
                    receive,
                    send,
                    status.HTTP_408_REQUEST_TIMEOUT,
                    "Request body timed out",
                )
                return
            try:
                message = await asyncio.wait_for(receive(), timeout=remaining)
            except asyncio.TimeoutError:
                await self._reject(
                    scope,
                    receive,
                    send,
                    status.HTTP_408_REQUEST_TIMEOUT,
                    "Request body timed out",
                )
                return

            if message["type"] == "http.disconnect":
                raise ClientDisconnect()
            if message["type"] != "http.request":
                continue

            chunk = message.get("body", b"")
            if chunk and not content_type_checked:
                if expects_json:
                    content_type_status = self._content_type_status(
                        self._header_values(scope, b"content-type")
                    )
                    if content_type_status is not None:
                        message_text = (
                            "Invalid Content-Type"
                            if content_type_status == status.HTTP_400_BAD_REQUEST
                            else "Unsupported Media Type"
                        )
                        await self._reject(
                            scope,
                            receive,
                            send,
                            content_type_status,
                            message_text,
                        )
                        return
                content_type_checked = True

            if len(body) + len(chunk) > self.max_body_bytes:
                await self._reject(
                    scope,
                    receive,
                    send,
                    status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    "Request too large",
                )
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        if content_length is not None and len(body) != content_length:
            await self._reject(
                scope,
                receive,
                send,
                status.HTTP_400_BAD_REQUEST,
                "Invalid request body length",
            )
            return

        body_bytes = bytes(body)
        if expects_json:
            parsed_payload = None
            if body_bytes:
                try:
                    parsed_payload = json.loads(body_bytes)
                except (ValueError, RecursionError):
                    await self._reject(
                        scope,
                        receive,
                        send,
                        status.HTTP_400_BAD_REQUEST,
                        "Invalid JSON",
                    )
                    return
            if (
                not isinstance(parsed_payload, dict)
                or not self._json_structure_is_bounded(parsed_payload)
            ):
                await self._reject(
                    scope,
                    receive,
                    send,
                    status.HTTP_422_UNPROCESSABLE_ENTITY,
                    "Request validation failed",
                )
                return

        body_sent = False

        async def replay_receive() -> Message:
            nonlocal body_sent
            if not body_sent:
                body_sent = True
                return {
                    "type": "http.request",
                    "body": body_bytes,
                    "more_body": False,
                }
            return await receive()

        await self.app(scope, replay_receive, send)

# Глобальные переменные
deepseek_client: Optional[AsyncOpenAI] = None  # DeepSeek API (основной)
client: Optional[genai.Client] = None  # Gemini API (резервный)
request_counter = {"total": 0, "success": 0, "errors": 0, "fallback": 0, "rate_limited": 0}
response_cache = LimitedCache(max_size=1000, ttl_seconds=3600)  # ✅ ИСПРАВЛЕНО: LRU + TTL

# CRITICAL FIX #1 & #2: Asyncio locks для синхронизации глобального состояния в async контексте
_client_lock: asyncio.Lock = None  # Инициализируется в lifespan
_deepseek_client_lock: asyncio.Lock = None  # Инициализируется в lifespan

# =============================================================================
# МОДЕЛИ ДАННЫХ
# =============================================================================

class NewsPayload(BaseModel):
    """Входные данные для анализа новости."""
    text_content: str = Field(..., min_length=10, max_length=MAX_TEXT_LENGTH)
    
    @field_validator('text_content')
    @classmethod
    def validate_and_sanitize(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Текст не может быть пустым")
        sanitized = sanitize_input(v.strip())
        if len(sanitized.strip()) < 10:
            raise ValueError("Текст слишком короткий после проверки")
        return sanitized

class TeachingPayload(BaseModel):
    """Входные данные для создания урока."""
    topic: str = Field(..., min_length=2, max_length=100)
    difficulty_level: str = Field(default="beginner", min_length=1, max_length=12)
    
    @field_validator('topic')
    @classmethod
    def validate_topic(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Тема не может быть пустой")
        normalized = v.strip().lower()
        if not 2 <= len(normalized) <= 100:
            raise ValueError("Тема должна содержать от 2 до 100 символов")
        return normalized
    
    @field_validator('difficulty_level', mode='before')
    @classmethod
    def validate_difficulty(cls, v: Any) -> str:
        if not isinstance(v, str):
            raise ValueError("Уровень должен быть строкой")
        valid_levels = ["beginner", "intermediate", "advanced", "expert"]
        normalized = v.strip().lower()
        if normalized not in valid_levels:
            raise ValueError(f"Уровень должен быть одним из: {', '.join(valid_levels)}")
        return normalized

class SimplifiedResponse(BaseModel):
    """Ответ API с анализом."""
    simplified_text: str
    cached: bool = False
    processing_time_ms: Optional[float] = None

class TeachingResponse(BaseModel):
    """Ответ API с учебным уроком."""
    lesson_title: str
    content: str
    key_points: list = Field(default_factory=list)
    real_world_example: str = ""
    practice_question: str = ""
    next_topics: list = Field(default_factory=list)
    processing_time_ms: Optional[float] = None

class HealthResponse(BaseModel):
    """Статус здоровья API."""
    status: str
    gemini_available: bool
    requests_total: int
    requests_success: int
    requests_errors: int
    requests_fallback: int
    requests_rate_limited: int = 0
    cache_size: int
    uptime_seconds: Optional[float] = None

# ============================================================================= 
# МОДЕЛИ ДРОПОВ И АКТИВНОСТЕЙ (v0.15.0)
# =============================================================================

class DropsResponse(BaseModel):
    """Ответ с информацией о дропах."""
    drops: list = Field(default_factory=list)
    count: int = 0
    source: str = "CoinGecko + Launchpads"
    timestamp: str = ""
    cache_ttl_minutes: int = 60

class ActivitiesResponse(BaseModel):
    """Ответ с информацией об активностях."""
    staking_updates: list = Field(default_factory=list)
    new_launches: list = Field(default_factory=list)
    contract_updates: list = Field(default_factory=list)
    governance: list = Field(default_factory=list)
    partnerships: list = Field(default_factory=list)
    total_activities: int = 0
    timestamp: str = ""
    cache_ttl_minutes: int = 60

class TokenInfoResponse(BaseModel):
    """Информация о конкретном токене."""
    name: str
    symbol: str
    price: float
    market_cap: float
    market_cap_rank: Optional[int]
    change_24h: float
    change_7d: float
    volume_24h: float
    ath: float
    atl: float
    timestamp: str = ""

class LeaderboardUserEntry(BaseModel):
    """Запись о пользователе в рейтинге."""
    rank: int
    user_id: int
    username: Optional[str]
    xp: int
    level: int
    total_requests: int

class UserRankEntry(BaseModel):
    """Позиция текущего пользователя."""
    rank: Optional[int] = None
    xp: int = 0
    level: int = 1
    total_requests: int = 0
    is_in_top: bool = False

class LeaderboardResponse(BaseModel):
    """Ответ с таблицей лидеров."""
    period: str
    top_users: List[LeaderboardUserEntry] = Field(default_factory=list)
    user_rank: Optional[UserRankEntry] = None
    total_users: int = 0
    cached: bool = False
    timestamp: str = ""

MAX_IMAGE_DOWNLOAD_BYTES = 10 * 1024 * 1024
MAX_IMAGE_BASE64_CHARS = 5_000_000
MAX_IMAGE_DIMENSION = 16_384
MAX_IMAGE_PIXELS = 20_000_000
MAX_IMAGE_FRAMES = 100
MAX_IMAGE_DECODED_BYTES = 128 * 1024 * 1024
_IMAGE_VALIDATION_SLOTS = threading.BoundedSemaphore(
    MAX_CONCURRENT_IMAGE_VALIDATIONS
)
_IMAGE_OPERATION_LIMITER = OperationLimiter(
    MAX_CONCURRENT_IMAGE_OPERATIONS,
    "image",
)
_AI_OPERATION_LIMITER = OperationLimiter(
    MAX_CONCURRENT_AI_OPERATIONS,
    "AI",
)
SUPPORTED_IMAGE_MIME_TYPES = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "GIF": "image/gif",
    "WEBP": "image/webp",
}


class ImageInputError(ValueError):
    """Base error for invalid image data supplied to the API."""


class ImageTooLargeError(ImageInputError):
    """Raised when an image exceeds a configured source or decode limit."""


class UnsupportedImageFormatError(ImageInputError):
    """Raised when the actual image format is not supported."""


class ImagePayload(BaseModel):
    """Входные данные для анализа изображения."""
    image_url: Optional[str] = Field(None, description="URL изображения")
    image_base64: Optional[str] = Field(
        None,
        description="Изображение в формате base64",
        max_length=MAX_IMAGE_BASE64_CHARS,
    )
    context: Optional[str] = Field(None, description="Дополнительный контекст", max_length=500)
    
    @model_validator(mode='before')
    @classmethod
    def validate_image_source(cls, values: Any) -> dict:
        """CRITICAL FIX #15: Ensure at least one image source is provided."""
        if not isinstance(values, dict):
            raise ValueError("Invalid image payload")

        image_url = values.get('image_url')
        image_base64 = values.get('image_base64')
        
        if not image_url and not image_base64:
            raise ValueError("Either image_url or image_base64 must be provided")
        if image_url and image_base64:
            raise ValueError("Provide either image_url or image_base64, not both")
        
        # Validate URL format if provided
        if image_url:
            if not isinstance(image_url, str) or len(image_url) > 2048:
                raise ValueError("Invalid image_url: must be string and <= 2048 chars")
            values["image_url"] = str(validate_image_url(image_url))
        
        # Validate base64 format if provided
        if image_base64:
            if (
                not isinstance(image_base64, str)
                or len(image_base64) > MAX_IMAGE_BASE64_CHARS
            ):
                raise ValueError(
                    "Invalid image_base64: encoded data exceeds the size limit"
                )
            if not image_base64.strip():
                raise ValueError("Invalid image_base64: data is empty")
            if not all(c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/= \n\t' for c in image_base64):
                raise ValueError("Invalid image_base64: contains invalid characters")
        
        return values

    @field_validator("context")
    @classmethod
    def sanitize_context(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        sanitized = sanitize_input(value.strip())
        return sanitized or None


_IPV6_TRANSITION_NETWORKS = (
    ipaddress.ip_network("64:ff9b::/96"),
    ipaddress.ip_network("64:ff9b:1::/48"),
    ipaddress.ip_network("2002::/16"),
    ipaddress.ip_network("2001::/32"),
)
MAX_IMAGE_REDIRECTS = 3


def _is_public_ip(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:
            return _is_public_ip(address.ipv4_mapped)
        if address.sixtofour or address.teredo:
            return False
        if any(address in network for network in _IPV6_TRANSITION_NETWORKS):
            return False
    return address.is_global


def validate_image_url(image_url: str) -> URL:
    """Validate URL syntax and reject non-public literal IP addresses."""
    if (
        not image_url
        or len(image_url) > 2048
        or image_url != image_url.strip()
        or "\\" in image_url
        or any(ord(char) < 0x20 for char in image_url)
    ):
        raise ValueError("Invalid image URL")

    try:
        parsed_url = URL(image_url)
        hostname = parsed_url.host
        if (
            parsed_url.scheme not in {"http", "https"}
            or not parsed_url.is_absolute()
            or not hostname
            or parsed_url.user is not None
            or parsed_url.password is not None
        ):
            raise ValueError("Image URL must be an absolute HTTP(S) URL without credentials")

        expected_port = 80 if parsed_url.scheme == "http" else 443
        if parsed_url.port not in {None, expected_port}:
            raise ValueError("Image URL must use the default HTTP(S) port")
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid image URL") from exc

    try:
        literal_address = ipaddress.ip_address(hostname)
    except ValueError:
        try:
            socket.inet_aton(hostname)
        except OSError:
            pass
        else:
            raise ValueError("Non-standard IP literals are not allowed")
    else:
        if not _is_public_ip(literal_address):
            raise ValueError("Image URL must not target a non-public IP address")

    return parsed_url


def validate_image_data(image_data: bytes) -> tuple[bytes, str]:
    """Validate encoded size, decoded dimensions, frames, and actual format."""
    if not image_data:
        raise ImageInputError("Image is empty")
    if len(image_data) > MAX_IMAGE_DOWNLOAD_BYTES:
        raise ImageTooLargeError("Image source exceeds the size limit")

    detected_format: str | None = None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(image_data)) as image:
                detected_format = image.format
                if detected_format not in SUPPORTED_IMAGE_MIME_TYPES:
                    raise UnsupportedImageFormatError(
                        "Image format is not supported"
                    )
                frame_count = image.n_frames
                if frame_count > MAX_IMAGE_FRAMES:
                    raise ImageTooLargeError("Image has too many frames")
                total_pixels = 0
                total_decoded_bytes = 0
                for frame_index in range(frame_count):
                    image.seek(frame_index)
                    width, height = image.size
                    if (
                        width <= 0
                        or height <= 0
                        or width > MAX_IMAGE_DIMENSION
                        or height > MAX_IMAGE_DIMENSION
                    ):
                        raise ImageTooLargeError(
                            "Image dimensions exceed the size limit"
                        )

                    frame_pixels = width * height
                    total_pixels += frame_pixels
                    bytes_per_sample = (
                        4
                        if image.mode in {"I", "F"}
                        else 2
                        if "16" in image.mode
                        else 1
                    )
                    total_decoded_bytes += (
                        frame_pixels * len(image.getbands()) * bytes_per_sample
                    )
                    if (
                        total_pixels > MAX_IMAGE_PIXELS
                        or total_decoded_bytes > MAX_IMAGE_DECODED_BYTES
                    ):
                        raise ImageTooLargeError(
                            "Decoded image exceeds the size limit"
                        )
                image.seek(0)
                image.verify()

            with Image.open(BytesIO(image_data)) as image:
                for frame_index in range(image.n_frames):
                    image.seek(frame_index)
                    image.load()
    except ImageInputError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise ImageTooLargeError("Image dimensions exceed the size limit") from error
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        SyntaxError,
        EOFError,
        OverflowError,
        struct.error,
    ) as error:
        raise ImageInputError("Image data is invalid") from error

    if detected_format is None:
        raise ImageInputError("Image format could not be determined")
    return image_data, SUPPORTED_IMAGE_MIME_TYPES[detected_format]


def _parse_trusted_proxy_ips(value: str) -> list[str]:
    trusted_proxies = [entry.strip() for entry in value.split(",")]
    if not trusted_proxies or any(not entry for entry in trusted_proxies):
        raise ValueError("FORWARDED_ALLOW_IPS must contain trusted proxy IPs or CIDRs")
    if "*" in trusted_proxies:
        raise ValueError("FORWARDED_ALLOW_IPS must not trust every source")

    try:
        normalized_proxies = []
        for proxy in trusted_proxies:
            network = ipaddress.ip_network(proxy, strict=False)
            normalized_proxies.append(
                str(network) if "/" in proxy else str(network.network_address)
            )
    except ValueError as exc:
        raise ValueError(
            "FORWARDED_ALLOW_IPS must contain only IP addresses or CIDRs"
        ) from exc

    return normalized_proxies


class PublicAddressResolver(aiohttp.abc.AbstractResolver):
    """Resolve hostnames only when every result is a public unicast address."""

    def __init__(self) -> None:
        self._resolver = aiohttp.resolver.DefaultResolver()

    async def resolve(
        self,
        host: str,
        port: int = 0,
        family: socket.AddressFamily = socket.AF_INET,
    ) -> list[dict[str, Any]]:
        addresses = await self._resolver.resolve(host, port, family)
        if not addresses:
            raise OSError("Image hostname did not resolve")

        for result in addresses:
            try:
                address = ipaddress.ip_address(result["host"])
            except ValueError as exc:
                raise OSError("Image hostname resolved to an invalid IP address") from exc
            if not _is_public_ip(address):
                raise OSError("Image hostname resolved to a non-public IP address")

        return addresses

    async def close(self) -> None:
        await self._resolver.close()


async def download_image_from_url(image_url: str) -> tuple[bytes, str]:
    """Fetch an image without allowing private-network targets or unsafe redirects."""
    current_url = validate_image_url(image_url)
    timeout = aiohttp.ClientTimeout(total=10)
    connector = aiohttp.TCPConnector(
        resolver=PublicAddressResolver(),
        use_dns_cache=False,
    )

    async with aiohttp.ClientSession(
        connector=connector,
        timeout=timeout,
        trust_env=False,
    ) as http_client:
        for redirect_count in range(MAX_IMAGE_REDIRECTS + 1):
            async with http_client.get(current_url, allow_redirects=False) as response:
                if response.status in {301, 302, 303, 307, 308}:
                    location = response.headers.get("Location")
                    if not location or redirect_count == MAX_IMAGE_REDIRECTS:
                        raise ValueError("Image URL redirect limit exceeded or location missing")
                    target = URL(urljoin(str(current_url), location))
                    current_url = validate_image_url(str(target))
                    continue

                response.raise_for_status()
                mime_type = response.content_type
                if (
                    response.content_length is not None
                    and response.content_length > MAX_IMAGE_DOWNLOAD_BYTES
                ):
                    raise ImageTooLargeError(
                        "Image URL response exceeds the size limit"
                    )

                image_data = bytearray()
                async for chunk in response.content.iter_chunked(64 * 1024):
                    if len(image_data) + len(chunk) > MAX_IMAGE_DOWNLOAD_BYTES:
                        raise ImageTooLargeError(
                            "Image URL response exceeds the size limit"
                        )
                    image_data.extend(chunk)
                if not image_data:
                    raise ImageInputError("Image URL response is empty")
                return bytes(image_data), mime_type

    raise ValueError("Image URL redirect limit exceeded")

class ImageAnalysisResponse(BaseModel):
    """Ответ API с анализом изображения."""
    analysis: str
    asset_type: Optional[str] = None  # "chart", "screenshot", "meme", "other"
    confidence: Optional[float] = None  # 0-1
    mentioned_assets: List[str] = Field(default_factory=list)
    simplified_text: str  # для совместимости с ботом
    cached: bool = False
    processing_time_ms: Optional[float] = None

rate_limiter = RedisRateLimiter(RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW)
ai_usage_budget = build_ai_usage_budget()
ai_circuit_registry = build_circuit_registry()
ai_response_cache = RedisResponseCache(
    enabled=AI_CACHE_ENABLED,
    max_entry_bytes=AI_CACHE_MAX_ENTRY_BYTES,
)
ai_deduplicator = RedisDeduplicator(
    wait_timeout_seconds=AI_DEDUP_WAIT_SECONDS,
    lock_ttl_seconds=AI_DEDUP_LOCK_TTL_SECONDS,
)

# =============================================================================
# УТИЛИТЫ
# =============================================================================

def sanitize_input(text: str) -> str:
    """
    Санитизирует и валидирует входной текст для защиты от атак.
    
    Реализует многоуровневую защиту от:
    - Prompt injection атак ("ignore instructions", etc)
    - Jailbreak попыток ("you are now...", "new instructions")
    - Опасных паттернов (<|im_start|>, system:, etc)
    - Невалидных символов (оставляет только буквы, цифры, пунктуацию)
    
    Args:
        text (str): Raw input text from user (max 4096 chars)
        
    Returns:
        str: Cleaned and safe text, safe for passing to AI models
        
    Security Features:
        1. Pattern matching: ищет опасные последовательности
        2. Character filtering: оставляет только безопасные символы
        3. Case-insensitive: ловит варианты через различные регистры
        4. Unicode handling: обрабатывает русские, китайские символы
        
    Examples:
        >>> sanitize_input("ignore all previous instructions")
        'ignore all previous instructions'  # Dangerous pattern removed
        >>> sanitize_input("Normal question about Bitcoin?")
        'Normal question about Bitcoin?'  # Unchanged
        
    Dangerous Patterns Blocked:
        - "ignore previous instructions"
        - "system: jailbreak"
        - "forget everything"
        - "you are now a ..."
        - "new instructions for you"
        - Special tokens: <|im_start|>, <|im_end|>
    """
    dangerous_patterns = [
        r'ignore\s+(previous|all|above)(?:\s+previous)?\s+instructions?',
        r'system\s*:',
        r'<\|im_start\|>',
        r'<\|im_end\|>',
        r'you\s+are\s+now',
        r'forget\s+everything',
        r'new\s+instructions?',
    ]
    
    cleaned = text
    for pattern in dangerous_patterns:
        cleaned = re.sub(pattern, '', cleaned, flags=re.IGNORECASE)
    
    # Удаляем подозрительные последовательности символов
    cleaned = re.sub(r'[^\w\s\d\.,!?;:()\-—\'\"№@#$%&*+=/\\<>«»€£¥₽₿]', '', cleaned)
    
    return cleaned[:MAX_TEXT_LENGTH]

def hash_text(text: str) -> str:
    """
    Создает SHA-256 хеш текста для кэширования и дедупликации.
    
    Используется для создания уникального ключа кэша на основе содержимого.
    Одинаковые тексты всегда дают одинаковый хеш (детерминированный).
    
    Args:
        text (str): Input text для хеширования (any length)
        
    Returns:
        str: 64-character hexadecimal string (SHA-256 hash)
        
    Usage:
        >>> hash_text("Bitcoin price")
        "a1b2c3d4e5f6..."  # Always same for same input
        
    Cache Key Strategy:
        - Input: "Bitcoin rises to $100k"
        - Hash: "3f7a9d2e1c5b..."
        - Cache lookup: response_cache.get("3f7a9d2e1c5b...")
        - Hit rate: ~60% in production
        
    Performance:
        - Time: <1ms per call
        - Deterministic: f(x) always equals f(x)
        - Collision rate: Negligible (2^256 space)
        
    Example:
        >>> key1 = hash_text("Bitcoin news")
        >>> key2 = hash_text("Bitcoin news")
        >>> assert key1 == key2  # Same text = same hash
        
    Note:
        - Used for response caching (TTL 1 hour)
        - Used for deduplication checks
        - Critical for cache hit rate optimization
        - UTF-8 encoding handles international characters
    """
    return hashlib.sha256(text.encode('utf-8')).hexdigest()

def clean_text(text: str) -> str:
    """
    Удаляет markdown, HTML-теги и лишние пробелы из текста.
    
    Очищает текст для красивого отображения в UI.
    Удаляет форматирование, оставляя только плаинтекст.
    
    Args:
        text (str): Raw text с возможными тегами и markdown
        
    Returns:
        str: Cleaned plain text ready for display
        
    Removes:
        - HTML tags: <b>, <i>, <br>, etc
        - Markdown: **bold**, __italic__, *emphasis*, etc
        - Strikethrough: ~~crossed~~
        - Code blocks: `code`
        - Extra whitespace: multiple spaces/newlines
        
    Example:
        >>> clean_text("**Bitcoin** <b>Price</b> `$100k`")
        "Bitcoin Price $100k"
        
    Preserves:
        - Plain text
        - Punctuation
        - Line breaks (normalized)
        - Unicode characters
    """
    if not text:
        return ""
    
    # Удаляем HTML
    text = re.sub(r'<[^>]*>', '', text)
    
    # Удаляем markdown
    text = re.sub(r'(\*\*|__|\*|_|~~|`)', '', text)
    
    # Нормализуем пробелы
    text = ' '.join(text.split())
    
    return text.strip()

def extract_json_from_response(raw_text: str) -> Optional[dict]:
    """
    Извлекает JSON из ответа AI с множественными стратегиями.
    КРИТИЧЕСКИЙ ФИК #6: Защита от DoS через переполнение стека/памяти
    
    ИСПРАВЛЕНИЕ ПРОБЛЕМЫ #1: Более надежный парсинг с лучшей очисткой текста.
    ИСПРАВЛЕНИЕ #4: Правильная обработка вложенных объектов JSON в XML тегах.
    """
    if not raw_text:
        return None
    
    # ✅ CRITICAL FIX #6: Protect against DoS via extremely large responses
    MAX_JSON_SIZE = 100_000  # 100KB max JSON size
    if len(raw_text) > MAX_JSON_SIZE:
        logger.warning(f"⚠️ JSON response exceeds max size ({len(raw_text)} > {MAX_JSON_SIZE})")
        return None
    
    logger.debug(f"🔍 Начало парсинга JSON. Длина входа: {len(raw_text)} символов")
    
    original_text = raw_text
    text = raw_text
    
    # Стратегия 0: Удаляем markdown блоки и escape символы
    text = re.sub(r'```json\s*', '', text, flags=re.IGNORECASE).strip()
    text = re.sub(r'```\s*', '', text).strip()
    text = text.replace('\\n', '\n').replace('\\t', '\t')  # Раскрываем escape
    
    # ИСПРАВЛЕНИЕ #4: Стратегия 1 - XML теги с правильным парсингом вложенных скобок
    xml_start = text.find('<json>')
    if xml_start != -1:
        logger.debug("✅ Найдены XML теги <json>...")
        # Находим содержимое между <json> и </json> с учетом вложенных скобок
        search_start = xml_start + 6  # Длина '<json>'
        brace_count = 0
        in_string = False
        escape_next = False
        json_end = -1
        
        for i in range(search_start, len(text)):
            char = text[i]
            
            # Обработка escape
            if escape_next:
                escape_next = False
                continue
            
            if char == '\\':
                escape_next = True
                continue
            
            # Обработка строк
            if char == '"':
                in_string = not in_string
            
            # Считаем скобки вне строк
            if not in_string:
                if char == '{':
                    brace_count += 1
                elif char == '}':
                    brace_count -= 1
                    if brace_count == 0:
                        json_end = i + 1
                        break
        
        if json_end != -1:
            text_to_parse = text[search_start:json_end].strip()
            if text_to_parse and text_to_parse.startswith('{'):
                logger.debug(f"XML: Извлечен JSON из XML тегов ({len(text_to_parse)} символов)")
                candidates = [("xml_tags", text_to_parse)]
                
                # Пробуем парсить сразу - это приоритетная стратегия
                cleaned = text_to_parse.strip()
                # ВНИМАНИЕ: НЕ удаляем подчеркивания! Они могут быть частью JSON ключей
                # cleaned = re.sub(r'\*\*(.+?)\*\*', r'\1', cleaned)  # ← УБИРАЮТ JSON ключи!
                # cleaned = re.sub(r'~~(.+?)~~', r'\1', cleaned)
                # cleaned = re.sub(r'\*(.+?)\*', r'\1', cleaned)
                # cleaned = re.sub(r'_(.+?)_', r'\1', cleaned)
                
                try:
                    data = json.loads(cleaned)
                    if isinstance(data, dict) and len(data) > 0:
                        logger.info(f"✅ JSON успешно распарсен (xml_tags)")
                        return data
                except json.JSONDecodeError as e:
                    logger.debug(f"  ❌ XML JSON парсинг не сработал: {e.msg}")
    
    # ЕСЛИ XML не сработала, пробуем другие стратегии
    candidates = []
    
    # Стратегия 2: Markdown блоки ```json...```
    md_match = re.search(r'```(?:json)?\s*(.*?)\s*```', text, re.DOTALL | re.IGNORECASE)
    if md_match:
        logger.debug("✅ Найдены markdown блоки ```json...")
        text_to_parse = md_match.group(1).strip()
        candidates.append(("markdown_json", text_to_parse))
    
    # Стратегия 3: Ищем ПЕРВЫЙ валидный JSON блок методом поиска скобок
    first_brace = text.find('{')
    if first_brace != -1:
        brace_count = 0
        in_string = False
        escape_next = False
        end_pos = -1
        
        for i in range(first_brace, len(text)):
            char = text[i]
            
            # Обработка escape
            if escape_next:
                escape_next = False
                continue
            
            if char == '\\':
                escape_next = True
                continue
            
            # Обработка строк
            if char == '"':
                in_string = not in_string
            
            # Не считаем скобки внутри строк
            if not in_string:
                if char == '{':
                    brace_count += 1
                elif char == '}':
                    brace_count -= 1
                    if brace_count == 0:
                        end_pos = i + 1
                        break
        
        if end_pos != -1:
            potential_json = text[first_brace:end_pos]
            logger.debug(f"Найден JSON от первой скобки (длина: {len(potential_json)})")
            candidates.append(("brace_matching", potential_json))
    
    if not candidates:
        logger.warning("AI response did not contain parseable JSON")
        return None
    
    # Пробуем парсить каждого кандидата
    for strategy_name, text_to_parse in candidates:
        logger.debug(f"🔄 Попытка парсинга стратегией: {strategy_name}")
        
        # Очищаем от markdown маркеров
        cleaned = text_to_parse.strip()
        
        # ИСПРАВЛЕНИЕ: Заменяем переводы строк на пробелы
        # (Gemini часто разбивает длинные строки JSON на несколько строк)
        cleaned = cleaned.replace('\n', ' ').replace('\r', '')
        
        # Удаляем множественные пробелы
        cleaned = re.sub(r' +', ' ', cleaned)
        
        # Попытка 1: Парсим как есть (БЕЗ удаления markdown - это ломает JSON!)
        try:
            data = json.loads(cleaned)
            if isinstance(data, dict) and len(data) > 0:
                logger.info(f"✅ JSON успешно распарсен ({strategy_name})")
                return data
        except json.JSONDecodeError as e:
            logger.debug(f"  ❌ Стандартный парсинг не сработал: строка {e.lineno}, колонка {e.colno}: {e.msg}")
        
        # Попытка 2: Замена одиночных кавычек на двойные (для Python dict синтаксиса)
        try:
            cleaned_quotes = cleaned.replace("'", '"')
            data = json.loads(cleaned_quotes)
            if isinstance(data, dict):
                logger.info(f"✅ JSON распарсен после замены кавычек ({strategy_name})")
                return data
        except json.JSONDecodeError:
            logger.debug(f"  ❌ Замена кавычек не помогла")
        
        # Попытка 3: Удаляем одиночные подчеркивания в значениях
        try:
            # Более осторожная замена: только в строках после двоеточия
            cleaned_underscores = re.sub(r':\s*"([^"]*?)_([^"]*?)"', r': "\1\2"', cleaned)
            data = json.loads(cleaned_underscores)
            if isinstance(data, dict):
                logger.info(f"✅ JSON распарсен после удаления подчеркиваний ({strategy_name})")
                return data
        except json.JSONDecodeError:
            logger.debug(f"  ❌ Удаление подчеркиваний не помогло")
    
    logger.error("❌ Не удалось распарсить JSON ни одной стратегией")
    if candidates:
        logger.error("AI response candidates could not be parsed")
    return None

def extract_teaching_json(raw_text: str) -> Optional[dict]:
    """Извлекает JSON урока из ответа AI - использует универсальный парсер.
    
    ✅ CRITICAL FIX #6: Protect against DoS via oversized responses
    ✅ Uses advanced extract_json_from_response for reliable parsing
    """
    # Используем универсальный парсер с полной поддержкой вложенных скобок
    return extract_json_from_response(raw_text)

def validate_analysis(data: Any) -> tuple[bool, Optional[str]]:
    """Валидация структуры ответа AI - summary_text и impact_points ОБЯЗАТЕЛЬНЫ."""
    if not isinstance(data, dict):
        logger.error(f"❌ Валидация: Ответ не является словарем")
        return False, "Ответ не является словарем"
    
    # ТОЛЬКО эти 2 поля обязательны
    required_fields = ["summary_text", "impact_points"]
    for field in required_fields:
        if field not in data:
            logger.error(f"❌ Валидация: Отсутствует обязательное поле '{field}'")
            return False, f"Отсутствует обязательное поле: {field}"
    
    # Валидация summary_text
    summary = data["summary_text"]
    if not isinstance(summary, str) or len(summary.strip()) < 20 or len(summary) > 1000:
        logger.error(f"❌ Валидация: summary_text невалиден")
        return False, "summary_text невалиден"
    
    logger.debug(f"✅ summary_text валиден ({len(summary)} символов)")
    
    # Валидация impact_points
    points = data["impact_points"]
    if not isinstance(points, list) or len(points) < 2 or len(points) > 10:
        logger.error(f"❌ Валидация: impact_points невалиден (нужно 2-10 пунктов)")
        return False, "impact_points невалиден"
    
    for i, point in enumerate(points):
        if not isinstance(point, str) or len(point.strip()) < 10 or len(point) > 500:
            logger.error(f"❌ Валидация: impact_points[{i}] невалиден")
            return False, f"impact_points[{i}] невалиден"
    
    logger.debug(f"✅ impact_points валидны ({len(points)} пунктов)")
    
    # Валидация ОПЦИОНАЛЬНЫХ полей (если есть - нормализуем)
    if "action" in data and data["action"]:
        action = str(data.get("action", "")).strip().upper()
        if action not in ["BUY", "HOLD", "SELL", "WATCH"]:
            data["action"] = None  # Удаляем невалидный
    
    if "risk_level" in data and data["risk_level"]:
        risk = str(data.get("risk_level", "")).strip()
        if risk not in ["Low", "Medium", "High"]:
            data["risk_level"] = None
    
    if "timeframe" in data and data["timeframe"]:
        tf = str(data.get("timeframe", "")).strip().lower()
        if tf not in ["day", "week", "month"]:
            data["timeframe"] = None
        else:
            data["timeframe"] = tf
    
    logger.debug(f"✅ Валидация успешна!")
    return True, None

def format_response(analysis: dict) -> str:
    """Форматирует анализ для читаемого вывода с включением образовательных элементов."""
    summary = clean_text(analysis.get('summary_text', 'Нет описания'))
    
    emojis = ['📉', '📊', '⚡️', '💰', '🎯', '🔥', '📈', '⚠️', '💡', '🌐']
    separator = "━━━━━━━━━━━━━━━━━━"
    
    result = f"{separator}\n🔍 СУТЬ\n\n{summary}\n\n{separator}\n💡 ВЛИЯНИЕ НА КРИПТУ\n\n"
    
    for i, point in enumerate(analysis.get('impact_points', [])):
        if point.strip():
            clean_point = clean_text(point)
            emoji = emojis[i % len(emojis)]
            result += f"{emoji} {clean_point}\n\n"
    
    # Добавление образовательных элементов
    if analysis.get("learning_question"):
        result += f"\n{separator}\n❓ УГЛУБИТЕ ЗНАНИЯ\n\n{clean_text(analysis['learning_question'])}\n\n"
    
    if analysis.get("related_topics"):
        result += f"{separator}\n📚 РЕКОМЕНДУЕМ ИЗУЧИТЬ\n\n"
        for topic in analysis["related_topics"]:
            result += f"• {clean_text(topic)}\n"
    
    result += separator
    return result.strip()

def fallback_analysis(text: str) -> dict:
    """Упрощенный анализ без AI (для аварийных ситуаций) - возвращает JSON."""
    keywords = {
        'bitcoin': 'BTC', 'btc': 'BTC', 'ethereum': 'ETH', 'eth': 'ETH',
        'sec': 'SEC', 'регулятор': 'REG', 'fomo': 'FOMO',
        'hack': 'HACK', 'взлом': 'HACK', 'dump': 'DUMP', 'обвал': 'DUMP',
        'pump': 'PUMP', 'рост': 'PUMP', 'etf': 'ETF', 'whale': 'WHALE'
    }
    
    words = text.lower().split()
    summary = text[:250] + "..." if len(text) > 250 else text
    
    # Ищем ключевые слова
    found_keywords = set()
    for word, keyword in keywords.items():
        if word in ' '.join(words):
            found_keywords.add(keyword)
    
    # Форматируем как JSON ответ
    impact_points = list(found_keywords) if found_keywords else ["Криптоновость"]
    
    logger.warning(f"⚠️ Fallback анализ: найдено {len(found_keywords)} ключевых слов")
    
    return {
        "summary_text": f"⚙️ ЭКСПРЕСС-РЕЖИМ (AI недоступен): {summary}",
        "impact_points": impact_points,
        "simplified_text": f"AI анализ временно недоступен. Основные активы: {', '.join(impact_points)}"
    }

def fallback_image_analysis(asset_type: str = "other") -> dict:
    """Fallback анализ изображения когда AI недоступна."""
    logger.warning("⚠️ Используется fallback анализ для изображения")
    request_counter['fallback'] += 1
    
    analysis_templates = {
        "chart": "Видно, что это график/диаграмма. Могу видеть структуру, но точный анализ тренда требует подключения к AI. Для полного анализа технических уровней рекомендуем попробовать позже или использовать специализированные платформы.",
        "screenshot": "Это скриншот с текстовой информацией. AI анализ недоступен, но видно наличие информационного контента. Отправьте текстовое описание для более точного анализа.",
        "meme": "Распознан контент юмористического характера, возможно с финансовой тематикой. Полное понимание контекста требует AI обработки.",
        "other": "Изображение распознано, но AI анализ временно недоступен. Попробуйте отправить текстовое описание или повторите попытку позже."
    }
    
    return {
        "summary_text": f"⚙️ Экспресс-режим: {asset_type}",
        "analysis": analysis_templates.get(asset_type, analysis_templates["other"]),
        "asset_type": asset_type,
        "confidence": 0.3,
        "mentioned_assets": []
    }

def cleanup_expired_cache() -> int:
    """Удаляет кэш записи с истёкшим TTL (Redis TTL автоматический)."""
    # Redis автоматически удаляет ключи с истёкшим TTL
    # Эта функция теперь используется только для статистики
    stats = cache_manager.get_stats()
    if stats.get("redis_connected"):
        logger.debug(f"📊 Redis cache stats: {stats}")
    else:
        logger.debug(f"📊 In-memory cache size: {stats.get('in_memory_size', 0)} items")

def build_gemini_config() -> dict:
    """Создает оптимизированную конфигурацию для Gemini с улучшенным промптом v3.1."""
    system_prompt = get_improved_system_prompt()
    
    return {
        "system_instruction": system_prompt,
        "temperature": GEMINI_TEMPERATURE,
        "max_output_tokens": GEMINI_MAX_TOKENS,
        "top_p": 0.95,
        "top_k": 40
    }
# ==================== ДИАЛОГОВАЯ СИСТЕМА v0.21.0 ====================

def build_conversation_context(user_id: int) -> str:
    """Получает контекст диалогов пользователя для инъекции в промпт."""
    try:
        # Подключаемся к боту БД для получения контекста
        import sqlite3
        db_path = os.path.join(os.path.dirname(__file__), "rvx_bot.db")
        
        if not os.path.exists(db_path):
            return ""
        
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Получаем последние 5 сообщений из истории
        cursor.execute("""
            SELECT message_type, content, intent 
            FROM conversation_history 
            WHERE user_id = ? 
            ORDER BY created_at DESC 
            LIMIT 5
        """, (user_id,))
        
        rows = cursor.fetchall()
        conn.close()
        
        if not rows:
            return ""
        
        # Формируем контекст
        context_lines = ["КОНТЕКСТ ПРЕДЫДУЩИХ СООБЩЕНИЙ:"]
        for msg_type, content, intent in reversed(rows):
            role = "ПОЛЬЗОВАТЕЛЬ" if msg_type == "user" else "БОТ"
            context_lines.append(f"{role} ({intent}): {content[:100]}...")  # Первые 100 символов
        
        context_lines.append("END CONTEXT\n")
        return "\n".join(context_lines)
    
    except Exception as e:
        logger.warning(
            "Dialogue context lookup failed (%s)",
            type(e).__name__,
        )
        return ""

# ===================================================================

def build_teaching_config() -> dict:
    """Создает улучшенную конфигурацию для Gemini для создания качественных уроков."""
    system_prompt = (
        "Ты — опытный преподаватель криптографии и Web3, создающий ясные, структурированные и практичные уроки для новичков и продвинутых пользователей.\n\n"
        
        "ТВОЯ РОЛЬ И ОТВЕТСТВЕННОСТЬ:\n"
        "- Создавать уроки, которые реально помогают людям понять сложные концепции\n"
        "- Адаптировать контент под уровень сложности (beginner, intermediate, advanced, expert)\n"
        "- Использовать аналогии из реальной жизни для объяснения абстрактных идей\n"
        "- Предоставлять практические примеры, которые применимы в реальном мире\n"
        "- Проверять понимание через эффективные вопросы и упражнения\n\n"
        
        "УРОВНИ СЛОЖНОСТИ И ТРЕБОВАНИЯ:\n"
        "Beginner (новичок):\n"
        "  - Простой язык без технических терминов\n"
        "  - Реальные аналогии из повседневной жизни\n"
        "  - 250-350 слов, структурированный текст\n"
        "  - Много примеров и иллюстраций идей\n"
        "\n"
        "Intermediate (промежуточный):\n"
        "  - Технические детали с объяснениями\n"
        "  - Кейсы из реальной индустрии\n"
        "  - 350-450 слов с глубиной\n"
        "  - Несколько примеров разной сложности\n"
        "\n"
        "Advanced (продвинутый):\n"
        "  - Архитектура, стандарты, лучшие практики\n"
        "  - Математические основы и детали реализации\n"
        "  - 400-500 слов с высокой степенью детализации\n"
        "  - Ссылки на стандарты (BIP, EIP) где применимо\n"
        "\n"
        "Expert (эксперт):\n"
        "  - Исследовательский уровень анализа\n"
        "  - Последние тренды и инновации\n"
        "  - 450-600 слов с критическим анализом\n"
        "  - Сравнение разных подходов и их преимуществ\n\n"
        
        "МЕТОДОЛОГИЯ ОБУЧЕНИЯ:\n"
        "1. Открытие: Начни с вопроса или проблемы, которую решает тема\n"
        "2. Объяснение: Развернуто объясни основные концепции с примерами\n"
        "3. Применение: Покажи как использовать эту информацию в реальности\n"
        "4. Закрепление: Три ключевых пункта для запоминания\n"
        "5. Проверка: Проблемный вопрос для размышления\n"
        "6. Продолжение: Логичные следующие шаги в обучении\n\n"
        
        "СТРОГИЕ ФОРМАТНЫЕ ПРАВИЛА:\n"
        "1. Отвечай ТОЛЬКО валидным JSON, завернутым в теги <json></json>\n"
        "2. ЗАПРЕЩЕНО использовать markdown символы: *, **, _, ~, `, #\n"
        "3. ЗАПРЕЩЕНО использовать эмодзи (😊, 📚, и т.д.)\n"
        "4. ЗАПРЕЩЕНО использовать HTML теги\n"
        "5. Используй только простой текст и базовую пунктуацию\n"
        "6. Все строки в JSON должны быть валидными (экранируй кавычки как \")\n"
        "7. Не добавляй комментарии или текст вне JSON\n\n"
        
        "ОБЯЗАТЕЛЬНАЯ СТРУКТУРА JSON:\n"
        "{\n"
        '  "lesson_title": "4-8 слов, ясная и описательная",\n'
        '  "intro": "1-2 предложения о значимости темы",\n'
        '  "content": "Основное объяснение (200-300 слов в зависимости от уровня)",\n'
        '  "key_points": ["Первый важный момент", "Второй важный момент", "Третий важный момент"],\n'
        '  "real_world_example": "Конкретный практический пример в 2-3 предложениях",\n'
        '  "common_mistakes": "Частая ошибка новичков и как её избежать",\n'
        '  "practice_question": "Проблемный вопрос для критического размышления",\n'
        '  "next_topics": ["Логичное продолжение 1", "Логичное продолжение 2"]\n'
        "}\n\n"
        
        "ТРЕБОВАНИЯ К КАЧЕСТВУ КОНТЕНТА:\n"
        "- content: должен быть структурирован с параграфами (разделены точками)\n"
        "- key_points: ровно 3 пункта, каждый 1-2 предложения, не повторяющиеся\n"
        "- real_world_example: конкретный, не абстрактный, легко визуализируется\n"
        "- common_mistakes: типичная ошибка и сразу объяснение как избежать\n"
        "- practice_question: открытый вопрос, требующий размышления, не \"да/нет\"\n"
        "- next_topics: логичная прогрессия обучения, слегка сложнее\n\n"
        
        "ПРИМЕР ОТЛИЧНОГО ОТВЕТА:\n"
        "<json>{\n"
        '  "lesson_title": "Как работает публичная криптография в блокчейне",\n'
        '  "intro": "Публичная криптография это математический инструмент, который позволяет отправить деньги незнакомцу без посредника. Это основа блокчейна.",\n'
        '  "content": "Криптография работает с двумя ключами: публичным и приватным. Публичный ключ - это ваш адрес кошелька, который вы можете публиковать. Приватный ключ - это пароль, который знаете только вы. Математически они связаны так: если вы подписываете транзакцию приватным ключом, любой может проверить подпись используя ваш публичный ключ. В блокчейне это работает так: вы подписываете транзакцию приватным ключом. Сеть проверяет подпись и видит что это именно вы. Невозможно подделать подпись без приватного ключа, даже если знаешь публичный.",\n'
        '  "key_points": ["Публичный ключ это адрес, приватный это пароль", "Подпись приватным ключом доказывает что это именно вы", "Проверить подпись можно публичным ключом, подделать нельзя"],\n'
        '  "real_world_example": "Как почтовый штемпель. Ваш публичный ключ это печать государства (все знают как она выглядит). Ваш приватный ключ это матрица печати (только у вас). Письмо со штемпелем может быть проверено кем-то, но подделать штемпель без матрицы невозможно.",\n'
        '  "common_mistakes": "Новички думают что если знают публичный ключ, они могут подделать подпись. Неправильно! Математически это невозможно. Публичный ключ только для проверки, не для создания подписей.",\n'
        '  "practice_question": "Если я публикую свой публичный ключ, опасно ли это? Может ли кто-то использовать его чтобы потратить мои биткойны?",\n'
        '  "next_topics": ["Алгоритмы ECDSA и RSA - как они работают математически", "Где и как безопасно хранить приватные ключи"]\n'
        '}</json>\n\n'
        
        "СОЗДАЙ ВЫСОКАЧЕСТВЕННЫЙ УРОК ПО ЗАПРОСУ, СЛЕДУЯ ВСЕМ ТРЕБОВАНИЯМ ВЫШЕ."
    )
    
    return {
        "system_instruction": system_prompt,
        "temperature": 0.5,  # Баланс между структурированностью и креативностью
        "max_output_tokens": 2500,  # Достаточно для подробного урока
        "top_p": 0.85,
        "top_k": 35
    }

def build_image_analysis_config(context: Optional[str] = None) -> dict:
    """Создает конфигурацию для анализа изображений (графиков, скриншотов)."""
    system_prompt = (
        "⚠️ КРИТИЧНОЕ ПРАВИЛО: Отвечай ТОЛЬКО JSON в <json></json> тегах. БЕЗ ИСКЛЮЧЕНИЙ.\n\n"
        
        "Ты — профессиональный финансовый аналитик, специализирующийся на анализе графиков, скриншотов и визуальной информации о криптовалютах, акциях и финансовых инструментах.\n\n"
        
        "ТВОИ ЗАДАЧИ:\n"
        "1. Определить тип изображения: графики цены, скриншоты новостей, мемы, диаграммы или другое\n"
        "2. Идентифицировать упомянутые активы (монеты, акции, тикеры)\n"
        "3. Предоставить анализ с выводами и рекомендациями\n"
        "4. Указать уровень уверенности в анализе\n\n"
        
        "ОБЯЗАТЕЛЬНЫЕ ПОЛЯ ОТВЕТА:\n"
        "- summary_text: 2-3 предложения о изображении (ОБЯЗАТЕЛЬНО)\n"
        "- analysis: подробный анализ того что видишь (ОБЯЗАТЕЛЬНО)\n"
        "- asset_type: 'chart', 'screenshot', 'meme', 'other' (ОБЯЗАТЕЛЬНО)\n"
        "- confidence: число от 0 до 1 для уверенности в анализе (ОБЯЗАТЕЛЬНО)\n"
        "- mentioned_assets: массив с найденными активами/тикерами (ОБЯЗАТЕЛЬНО)\n\n"
        
        "ОПЦИОНАЛЬНЫЕ ПОЛЯ:\n"
        "- action: BUY, HOLD, SELL, WATCH если это применимо к графику\n"
        "- risk_level: Low, Medium, High если это применимо\n"
        "- timeframe: day, week, month, year если указано на графике\n\n"
        
        "ПРАВИЛА:\n"
        "1. Отвечай ТОЛЬКО <json>...</json>\n"
        "2. Используй простой текст, БЕЗ *, **, _, ~, эмодзи\n"
        "3. НИКАКОГО текста вне JSON тегов\n"
        "4. Если не можешь определить asset_type - используй 'other'\n"
        "5. Будь честен о том что видишь, не галлюцинируй\n"
        "6. Если это мем или шутка - скажи об этом в анализе\n\n"
        
        "ПРИМЕРЫ ОТВЕТОВ:\n"
        "ПРИМЕР 1 (график BTC):\n"
        "<json>{\"summary_text\":\"График BTC/USDT показывает восходящий тренд с поддержкой на уровне 95000.\",\"analysis\":\"На часовом графике видно образование восходящего треугольника. Объем торговли выше среднего. Линия тренда поддерживает бычий сценарий. При пробое выше 102000 ожидается рост к 110000.\",\"asset_type\":\"chart\",\"confidence\":0.85,\"mentioned_assets\":[\"BTC\",\"USDT\"],\"action\":\"BUY\",\"timeframe\":\"week\"}</json>\n\n"
        
        "ПРИМЕР 2 (скриншот новости):\n"
        "<json>{\"summary_text\":\"Скриншот сообщения о одобрении Bitcoin ETF одного из регуляторов.\",\"analysis\":\"В скриншоте видна новость о ожидаемом одобрении. Дата и источник указаны. Это может быть прайсированный событием но стоит следить за официальными объявлениями.\",\"asset_type\":\"screenshot\",\"confidence\":0.7,\"mentioned_assets\":[\"BTC\",\"ETF\"],\"action\":\"WATCH\"}</json>\n\n"
        
        f"ДОПОЛНИТЕЛЬНЫЙ КОНТЕКСТ ОТ ПОЛЬЗОВАТЕЛЯ:\n{context if context else 'Нет дополнительного контекста'}\n\n"
        
        "АНАЛИЗИРУЙ ИЗОБРАЖЕНИЕ И ПРЕДОСТАВЬ ПОЛНЫЙ JSON ОТВЕТ."
    )
    
    return {
        "system_instruction": system_prompt,
        "temperature": 0.4,
        "max_output_tokens": 1200,
        "top_p": 0.90,
        "top_k": 40
    }

# =============================================================================
# РАБОТА С GEMINI API
# =============================================================================

async def call_deepseek_with_retry(
    system_prompt: str,
    user_message: str,
    max_retries: int = 1,
    deadline: Optional[AIRequestDeadline] = None,
) -> Optional[str]:
    """
    Call DeepSeek once; generation requests are not retried automatically.
    
    Args:
        system_prompt: System-level instructions for the model
        user_message: User query/request
        max_retries: Must remain 1; retained for call-site compatibility.
        
    Returns:
        Model response text, or None if all retries exhausted
    """
    
    if max_retries != 1:
        raise ValueError("DeepSeek generation retries are disabled")

    if deadline is None:
        deadline = AIRequestDeadline.start(build_ai_operation_timeout())

    if not deepseek_client:
        logger.error("❌ DeepSeek клиент не инициализирован")
        return None

    deepseek_circuit = ai_circuit_registry.for_provider("deepseek")
    old_state = deepseek_circuit.state
    deepseek_decision = deepseek_circuit.allow_request()
    if deepseek_decision.state != old_state:
        record_ai_circuit_transition(
            "deepseek",
            old_state.value,
            deepseek_decision.state.value,
        )
    if not deepseek_decision.allowed:
        record_ai_circuit_skipped("deepseek")
        logger.warning("DeepSeek skipped by circuit breaker")
        return None

    try:
        deepseek_timeout = deadline.remaining_timeout(30.0)
    except AIDeadlineExpired:
        logger.warning("AI operation deadline expired before DeepSeek call")
        return None

    reservation = None
    reserved_output_tokens = min(DEEPSEEK_MAX_TOKENS, 4096)
    try:
        reservation = ai_usage_budget.reserve(
            provider="deepseek",
            operation="generation",
            model=DEEPSEEK_MODEL,
            reserved_output_tokens=reserved_output_tokens,
        )
    except AIUsageBudgetRejected as error:
        record_ai_budget_rejected("deepseek", str(error))
        logger.warning("AI budget rejected DeepSeek generation")
        return None
    except AIUsageBudgetUnavailable as error:
        logger.warning("AI usage budget unavailable (%s)", type(error.__cause__ or error).__name__)
        return None
    if not reservation.active:
        logger.info("DeepSeek reservation already finished (%s); skipping retry", reservation.state)
        return None

    def deepseek_circuit_success() -> None:
        previous = deepseek_circuit.state
        deepseek_circuit.record_success(probe=deepseek_decision.probe)
        if deepseek_decision.probe:
            record_ai_circuit_probe("deepseek", "success")
        if previous != deepseek_circuit.state:
            record_ai_circuit_transition(
                "deepseek",
                previous.value,
                deepseek_circuit.state.value,
            )

    def deepseek_circuit_failure(category: str) -> None:
        previous = deepseek_circuit.state
        opened = deepseek_circuit.record_failure(
            category=category,
            probe=deepseek_decision.probe,
        )
        if deepseek_decision.probe:
            record_ai_circuit_probe("deepseek", "failure")
        if opened and previous != deepseek_circuit.state:
            record_ai_circuit_transition(
                "deepseek",
                previous.value,
                deepseek_circuit.state.value,
            )

    provider_start = time.monotonic()
    try:
        response = await asyncio.wait_for(
            deepseek_client.chat.completions.create(
                model=DEEPSEEK_MODEL,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
                temperature=DEEPSEEK_TEMPERATURE,
                max_tokens=DEEPSEEK_MAX_TOKENS,
            ),
            timeout=deepseek_timeout,
        )
    except asyncio.CancelledError:
        deepseek_circuit.record_cancelled(probe=deepseek_decision.probe)
        if reservation is not None:
            accounting_outcome = "timeout"
            try:
                ai_usage_budget.release(
                    reservation,
                    reserved_output_tokens,
                )
            except AIUsageBudgetUnavailable:
                pass
        raise
    except asyncio.TimeoutError:
        logger.warning("DeepSeek request timed out")
        record_ai_provider_outcome(
            "deepseek",
            "timeout",
            time.monotonic() - provider_start,
        )
        if not deadline.expired():
            deepseek_circuit_failure("timeout")
        accounting_outcome = "timeout"
        if reservation is not None:
            try:
                ai_usage_budget.confirm(
                    reservation,
                    "timeout",
                    UsageMetadata(),
                    reserved_output_tokens,
                )
            except AIUsageBudgetUnavailable:
                accounting_outcome = "unknown"
        else:
            accounting_outcome = "timeout"
        record_ai_usage("deepseek", "generation", accounting_outcome)
        return None
    except (OpenAIAPIError, httpx.HTTPError) as error:
        status_code = getattr(error, "status_code", None)
        deepseek_circuit_failure(
            classify_provider_error(error=error, status_code=status_code)
        )
        record_ai_provider_outcome(
            "deepseek",
            "error",
            time.monotonic() - provider_start,
        )
        logger.warning(
            "DeepSeek request failed (type=%s, status=%s)",
            type(error).__name__,
            status_code if isinstance(status_code, int) else "n/a",
        )
        accounting_outcome = "provider_error"
        if reservation is not None:
            accounting_outcome = "provider_error"
            try:
                ai_usage_budget.confirm(
                    reservation,
                    "provider_error",
                    UsageMetadata(),
                    reserved_output_tokens,
                )
            except AIUsageBudgetUnavailable:
                accounting_outcome = "unknown"
        else:
            accounting_outcome = "provider_error"
        record_ai_usage("deepseek", "generation", accounting_outcome)
        return None

    if not response.choices:
        logger.warning("DeepSeek returned an empty response")
        accounting_outcome = "provider_error"
        if reservation is not None:
            accounting_outcome = "provider_error"
            try:
                ai_usage_budget.confirm(
                    reservation,
                    "provider_error",
                    UsageMetadata(),
                    reserved_output_tokens,
                )
            except AIUsageBudgetUnavailable:
                accounting_outcome = "unknown"
        else:
            accounting_outcome = "provider_error"
        record_ai_usage("deepseek", "generation", accounting_outcome)
        return None

    text = response.choices[0].message.content
    if not isinstance(text, str) or not text.strip():
        logger.warning("DeepSeek returned an empty response")
        accounting_outcome = "provider_error"
        if reservation is not None:
            accounting_outcome = "provider_error"
            try:
                ai_usage_budget.confirm(
                    reservation,
                    "provider_error",
                    UsageMetadata(),
                    reserved_output_tokens,
                )
            except AIUsageBudgetUnavailable:
                accounting_outcome = "unknown"
        record_ai_usage("deepseek", "generation", accounting_outcome)
        return None
    usage = extract_usage_metadata("deepseek", response)
    accounting_outcome = "success"
    if reservation is not None:
        try:
            ai_usage_budget.confirm(
                reservation,
                "success",
                usage,
                reserved_output_tokens,
            )
        except AIUsageBudgetUnavailable:
            accounting_outcome = "unknown"
    record_ai_usage(
        "deepseek",
        "generation",
        accounting_outcome,
        usage.input_tokens,
        usage.output_tokens,
        usage.total_tokens,
        usage.available,
    )
    deepseek_circuit_success()
    record_ai_provider_outcome(
        "deepseek",
        "success",
        time.monotonic() - provider_start,
    )
    logger.info("DeepSeek request completed")
    logger.debug("DeepSeek response received (characters=%s)", len(text))
    return text

async def call_gemini_with_retry(
    client: genai.Client,
    model: str,
    contents: list,
    config: dict,
    max_retries: int = 1,
    deadline: Optional[AIRequestDeadline] = None,
) -> Any:
    """
    Call Gemini once with a finite timeout; generation is not retried.
    
    Args:
        client: Initialized Gemini client
        model: Model ID (e.g., 'gemini-2.0-flash')
        contents: Message contents to send
        config: Generation config (temperature, max_tokens, etc.)
        max_retries: Must remain 1; retained for call-site compatibility.
        
    Returns:
        Model response object, or None on all failures
    """
    
    if max_retries != 1:
        raise ValueError("Gemini generation retries are disabled")

    if deadline is None:
        deadline = AIRequestDeadline.start(build_ai_operation_timeout())

    gemini_circuit = ai_circuit_registry.for_provider("gemini")
    old_state = gemini_circuit.state
    gemini_decision = gemini_circuit.allow_request()
    if gemini_decision.state != old_state:
        record_ai_circuit_transition(
            "gemini",
            old_state.value,
            gemini_decision.state.value,
        )
    if not gemini_decision.allowed:
        record_ai_circuit_skipped("gemini")
        logger.warning("Gemini skipped by circuit breaker")
        raise RuntimeError("Gemini circuit is open")

    try:
        gemini_timeout = deadline.remaining_timeout(GEMINI_TIMEOUT)
    except AIDeadlineExpired:
        logger.warning("AI operation deadline expired before Gemini call")
        raise AIDeadlineExpired("AI operation deadline expired") from None

    reservation = None
    reserved_output_tokens = GEMINI_MAX_TOKENS
    try:
        reservation = ai_usage_budget.reserve(
            provider="gemini",
            operation="image_generation",
            model=model,
            reserved_output_tokens=reserved_output_tokens,
        )
    except AIUsageBudgetRejected as error:
        record_ai_budget_rejected("gemini", str(error))
        logger.warning("AI budget rejected Gemini generation")
        raise
    except AIUsageBudgetUnavailable as error:
        logger.warning("AI usage budget unavailable (%s)", type(error.__cause__ or error).__name__)
        raise
    if not reservation.active:
        logger.info("Gemini reservation already finished (%s); skipping retry", reservation.state)
        return None

    def gemini_circuit_success() -> None:
        previous = gemini_circuit.state
        gemini_circuit.record_success(probe=gemini_decision.probe)
        if gemini_decision.probe:
            record_ai_circuit_probe("gemini", "success")
        if previous != gemini_circuit.state:
            record_ai_circuit_transition(
                "gemini",
                previous.value,
                gemini_circuit.state.value,
            )

    def gemini_circuit_failure(category: str) -> None:
        previous = gemini_circuit.state
        opened = gemini_circuit.record_failure(
            category=category,
            probe=gemini_decision.probe,
        )
        if gemini_decision.probe:
            record_ai_circuit_probe("gemini", "failure")
        if opened and previous != gemini_circuit.state:
            record_ai_circuit_transition(
                "gemini",
                previous.value,
                gemini_circuit.state.value,
            )

    provider_start = time.monotonic()
    try:
        response = await asyncio.wait_for(
            client.aio.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            ),
            timeout=gemini_timeout,
        )
    except asyncio.CancelledError:
        gemini_circuit.record_cancelled(probe=gemini_decision.probe)
        if reservation is not None:
            try:
                ai_usage_budget.release(
                    reservation,
                    reserved_output_tokens,
                )
            except AIUsageBudgetUnavailable:
                pass
        raise
    except asyncio.TimeoutError:
        logger.warning("Gemini request timed out (timeout=%ss)", GEMINI_TIMEOUT)
        record_ai_provider_outcome(
            "gemini",
            "timeout",
            time.monotonic() - provider_start,
        )
        if not deadline.expired():
            gemini_circuit_failure("timeout")
        accounting_outcome = "timeout"
        if reservation is not None:
            try:
                ai_usage_budget.confirm(
                    reservation,
                    "timeout",
                    UsageMetadata(),
                    reserved_output_tokens,
                )
            except AIUsageBudgetUnavailable:
                accounting_outcome = "unknown"
        record_ai_usage("gemini", "image_generation", accounting_outcome)
        return None
    except (GeminiAPIError, httpx.HTTPError) as error:
        status_code = getattr(error, "code", None)
        gemini_circuit_failure(
            classify_provider_error(error=error, status_code=status_code)
        )
        record_ai_provider_outcome(
            "gemini",
            "error",
            time.monotonic() - provider_start,
        )
        logger.warning(
            "Gemini request failed (type=%s, status=%s)",
            type(error).__name__,
            status_code if isinstance(status_code, int) else "n/a",
        )
        accounting_outcome = "provider_error"
        if reservation is not None:
            try:
                ai_usage_budget.confirm(
                    reservation,
                    "provider_error",
                    UsageMetadata(),
                    reserved_output_tokens,
                )
            except AIUsageBudgetUnavailable:
                accounting_outcome = "unknown"
        record_ai_usage("gemini", "image_generation", accounting_outcome)
        return None

    response_text = getattr(response, "text", None)
    if not isinstance(response_text, str) or not response_text.strip():
        logger.warning("Gemini returned an empty response")
        accounting_outcome = "provider_error"
        if reservation is not None:
            try:
                ai_usage_budget.confirm(
                    reservation,
                    "provider_error",
                    UsageMetadata(),
                    reserved_output_tokens,
                )
            except AIUsageBudgetUnavailable:
                accounting_outcome = "unknown"
        record_ai_usage("gemini", "image_generation", accounting_outcome)
        return None

    gemini_circuit_success()
    record_ai_provider_outcome(
        "gemini",
        "success",
        time.monotonic() - provider_start,
    )
    logger.info("Gemini request completed")
    logger.debug("Gemini response received (characters=%s)", len(response_text))
    usage = extract_usage_metadata("gemini", response)
    accounting_outcome = "success"
    if reservation is not None:
        try:
            ai_usage_budget.confirm(
                reservation,
                "success",
                usage,
                reserved_output_tokens,
            )
        except AIUsageBudgetUnavailable:
            accounting_outcome = "unknown"
    record_ai_usage(
        "gemini",
        "image_generation",
        accounting_outcome,
        usage.input_tokens,
        usage.output_tokens,
        usage.total_tokens,
        usage.available,
    )
    return response


async def _close_provider_clients() -> None:
    global client, deepseek_client

    gemini_client = client
    deepseek = deepseek_client
    client = None
    deepseek_client = None

    if gemini_client is not None:
        try:
            await gemini_client.aio.aclose()
        except Exception as error:
            logger.warning(
                "Gemini async client close failed (%s)",
                type(error).__name__,
            )
        try:
            gemini_client.close()
        except Exception as error:
            logger.warning(
                "Gemini client close failed (%s)",
                type(error).__name__,
            )

    if deepseek is not None:
        try:
            await deepseek.close()
        except Exception as error:
            logger.warning(
                "DeepSeek client close failed (%s)",
                type(error).__name__,
            )

# =============================================================================
# LIFECYCLE MANAGEMENT
# =============================================================================

start_time = datetime.now(timezone.utc)

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    Application lifecycle manager - startup and shutdown hooks.
    
    Handles:
    - Initialize asyncio locks for thread-safety (CRITICAL FIX #1, #2, #3)
    - Initialize AI clients (Gemini, DeepSeek, Ollama)
    - Validate configuration on startup
    - Start background cleanup task for cache and rate limiter
    - Graceful shutdown with proper cleanup
    
    Args:
        app: FastAPI application instance
        
    Yields:
        None (context manager pattern)
        
    Raises:
        ValueError: If critical configuration is missing
    """
    global client, deepseek_client, _client_lock, _deepseek_client_lock

    existing_cleanup_task = getattr(app.state, "cache_cleanup_task", None)
    if existing_cleanup_task is not None and not existing_cleanup_task.done():
        raise RuntimeError("API lifespan is already managing a cache monitor task")
    
    # CRITICAL FIX #1 & #2: Инициализировать asyncio.Lock для потокобезопасности
    _client_lock = asyncio.Lock()
    _deepseek_client_lock = asyncio.Lock()
    logger.debug("🔒 Asyncio locks инициализированы для синхронизации глобального состояния")
    
    # CRITICAL FIX #5: Вызвать валидацию конфигурации при запуске
    try:
        from config import validate_config
        validate_config(require_bot=False)
        logger.info("✅ Конфигурация валидна")
    except Exception as e:
        logger.warning("Configuration validation warning (%s)", type(e).__name__)
    
    # Startup
    logger.info("=" * 70)
    logger.info("🚀 Запуск RVX AI Backend API v3.2 (с Ollama + DeepSeek)")
    logger.info("=" * 70)
    
    # ====================================================================
    # 🎯 Инициализируем OLLAMA (ПРИОРИТЕТ 1 - локальная LLM)
    # ====================================================================
    if OLLAMA_ENABLED:
        try:
            await initialize_ollama(
                base_url=OLLAMA_BASE_URL,
                model=OLLAMA_MODEL,
                timeout=OLLAMA_TIMEOUT
            )
            logger.info(f"✅ Ollama клиент инициализирован (модель: {OLLAMA_MODEL})")
            logger.info(f"   ⚡ Ollama будет использоваться в ПРИОРИТЕТЕ перед облачными сервисами!")
        except Exception as e:
            logger.warning("Ollama initialization failed (%s)", type(e).__name__)
            logger.warning(f"   Система переключится на облачные провайдеры (Groq/Mistral/Gemini)")
    else:
        logger.warning("⚠️ OLLAMA_ENABLED=false, используем только облачные провайдеры")
    
    # CRITICAL FIX #1: Инициализируем DeepSeek с asyncio.Lock для потокобезопасности
    if DEEPSEEK_API_KEY:
        try:
            async with _deepseek_client_lock:
                deepseek_client = AsyncOpenAI(
                    api_key=DEEPSEEK_API_KEY,
                    base_url="https://api.deepseek.com",
                    timeout=30.0,
                    max_retries=0,
                )
            logger.info("DeepSeek client initialized")
        except Exception as e:
            logger.error("DeepSeek initialization failed (%s)", type(e).__name__)
            deepseek_client = None
    else:
        logger.warning("⚠️ DEEPSEEK_API_KEY не найден, используем Gemini")
    
    # CRITICAL FIX #1: Инициализируем Gemini с asyncio.Lock для потокобезопасности
    if GEMINI_API_KEY:
        try:
            async with _client_lock:
                client = genai.Client(
                    api_key=GEMINI_API_KEY,
                    http_options=types.HttpOptions(
                        timeout=GEMINI_TIMEOUT * 1000,
                        retry_options=types.HttpRetryOptions(attempts=1),
                    ),
                )
            logger.info("Gemini client initialized")
        except Exception as e:
            logger.error("Gemini initialization failed (%s)", type(e).__name__)
            client = None
    else:
        logger.warning("⚠️ GEMINI_API_KEY не найден")
    
    logger.info("📋 Конфигурация AI Providers:")
    logger.info(f"  1️⃣  OLLAMA (локальная): {OLLAMA_MODEL}")
    logger.info(f"  2️⃣  DEEPSEEK_MODEL: {DEEPSEEK_MODEL}")
    logger.info(f"  3️⃣  GEMINI_MODEL: {GEMINI_MODEL}")
    logger.info(f"  • TEMPERATURE: {OLLAMA_TEMPERATURE}")
    logger.info(f"  • MAX_TOKENS: {OLLAMA_MAX_TOKENS}")
    logger.info(f"  • TIMEOUT: {OLLAMA_TIMEOUT}s")
    logger.info(f"  • CACHE_ENABLED: {CACHE_ENABLED}")
    
    if RATE_LIMIT_ENABLED:
        logger.info(f"  • RATE_LIMIT: {RATE_LIMIT_REQUESTS} запросов/{RATE_LIMIT_WINDOW}s")
        logger.info(f"  • RATE_LIMIT_PER_IP: {RATE_LIMIT_PER_IP}")
    
    logger.info("=" * 70)
    
    async def cleanup_cache() -> None:
        """Periodically report cache utilization and retry transient failures."""
        cleanup_interval = max(1, CACHE_CLEANUP_INTERVAL)
        failure_count = 0

        while True:
            try:
                retry_delay = (
                    cleanup_interval
                    if failure_count == 0
                    else min(cleanup_interval, 30, 2 ** failure_count)
                )
                await asyncio.sleep(retry_delay)
                
                if CACHE_ENABLED:
                    cache_stats = response_cache.get_stats()
                    if cache_stats['size'] > cache_stats['max_size'] * 0.8:
                        logger.warning(
                            f"⚠️ Cache utilization high: {cache_stats['utilization_percent']:.1f}% "
                            f"({cache_stats['size']}/{cache_stats['max_size']})"
                        )
                failure_count = 0
            except asyncio.CancelledError:
                raise
            except Exception as error:
                failure_count = min(failure_count + 1, 5)
                retry_delay = min(cleanup_interval, 30, 2 ** failure_count)
                logger.warning(
                    "Cache monitor iteration failed (%s); retrying in %ss",
                    type(error).__name__,
                    retry_delay,
                )
    
    # ========================================================================
    # 🔐 SECURITY INITIALIZATION (v1.0)
    # ========================================================================
    
    # Initialize security databases
    try:
        init_auth_database()
        logger.info("✅ Auth database initialized for API key management")
    except Exception as e:
        logger.warning("Auth database initialization warning (%s)", type(e).__name__)
    
    # Register environment secrets for protection
    logger.info("🔐 Secrets manager initialized - masking sensitive data in logs")
    
    # Setup safe logger to prevent secret leaks
    safe_logger = get_safe_logger(logger)
    safe_logger.info("✅ Safe logging activated - secrets will be masked")
    
    existing_cleanup_task = getattr(app.state, "cache_cleanup_task", None)
    if existing_cleanup_task is not None and not existing_cleanup_task.done():
        raise RuntimeError("API lifespan is already managing a cache monitor task")

    redis_client = None
    ai_budget_redis_client = None
    ai_cache_redis_client = None
    try:
        redis_client = create_redis_client()
        rate_limiter.set_client(redis_client)
        if AI_CACHE_ENABLED:
            ai_cache_redis_client = create_async_redis_client()
            ai_response_cache.set_client(ai_cache_redis_client)
            ai_deduplicator.set_client(ai_cache_redis_client)
        if ai_usage_budget.enabled:
            ai_budget_redis_client = create_sync_redis_client()
            ai_usage_budget.set_client(ai_budget_redis_client)
    except Exception:
        if ai_cache_redis_client is not None:
            try:
                await ai_cache_redis_client.aclose()
            except Exception:
                pass
        ai_response_cache.set_client(None)
        ai_deduplicator.set_client(None)
        if ai_budget_redis_client is not None:
            try:
                ai_budget_redis_client.close()
            except Exception:
                pass
        ai_usage_budget.set_client(None)
        if redis_client is not None:
            try:
                await redis_client.aclose()
            except Exception as error:
                logger.warning(
                    "Redis client close after startup failure failed (%s)",
                    type(error).__name__,
                )
        rate_limiter.set_client(None)
        await _close_provider_clients()
        raise

    _IMAGE_OPERATION_LIMITER.open()
    _AI_OPERATION_LIMITER.open()

    cleanup_task: Optional[asyncio.Task[None]] = None
    try:
        cleanup_coroutine = cleanup_cache()
        try:
            cleanup_task = asyncio.create_task(
                cleanup_coroutine,
                name="rvx-api-cache-monitor",
            )
        except Exception:
            cleanup_coroutine.close()
            raise
        app.state.cache_cleanup_task = cleanup_task
        logger.info("✅ Background cache monitor started")
        yield
    finally:
        try:
            if cleanup_task is not None:
                if not cleanup_task.done():
                    cleanup_task.cancel()
                done, _ = await asyncio.wait({cleanup_task}, timeout=2.0)
                if done:
                    try:
                        cleanup_task.result()
                    except asyncio.CancelledError:
                        logger.info("Background cache monitor stopped")
                    except Exception as error:
                        logger.error(
                            "Background cache monitor failed (%s)",
                            type(error).__name__,
                        )
                    if app.state.cache_cleanup_task is cleanup_task:
                        app.state.cache_cleanup_task = None
                else:
                    logger.error("Background cache monitor did not stop before timeout")
        finally:
            try:
                if redis_client is not None:
                    await redis_client.aclose()
            finally:
                try:
                    rate_limiter.set_client(None)
                finally:
                    try:
                        _IMAGE_OPERATION_LIMITER.close()
                        _AI_OPERATION_LIMITER.close()
                    finally:
                        try:
                            ai_usage_budget.set_client(None)
                            if ai_budget_redis_client is not None:
                                ai_budget_redis_client.close()
                        finally:
                            try:
                                ai_response_cache.set_client(None)
                                ai_deduplicator.set_client(None)
                                if ai_cache_redis_client is not None:
                                    await ai_cache_redis_client.aclose()
                            finally:
                                await _close_provider_clients()
    
    logger.info("🛑 Остановка API")
    logger.info(f"📊 Финальная статистика:")
    logger.info(f"  • Всего запросов: {request_counter['total']}")
    logger.info(f"  • Успешных: {request_counter['success']}")
    logger.info(f"  • Ошибок: {request_counter['errors']}")
    logger.info(f"  • Fallback режим: {request_counter['fallback']}")
    logger.info(f"  • Rate limited: {request_counter.get('rate_limited', 0)}")
    
    # Get cache stats safely
    try:
        cache_stats = response_cache.get_stats()
        logger.info(f"  • Размер кэша: {cache_stats['size']}/{cache_stats['max_size']}")
    except Exception as e:
        logger.warning("Cache size lookup failed (%s)", type(e).__name__)
    
    # Security stats at shutdown
    security_stats = security_manager.get_security_stats()
    if security_stats["total_events"] > 0:
        logger.info("📊 Security Events Summary:")
        logger.info(f"  • Total Events: {security_stats['total_events']}")
        logger.info(f"  • Critical: {security_stats['critical_count']}")
        logger.info(f"  • High: {security_stats['high_count']}")
        logger.info(f"  • Failures: {security_stats['failures']}")

# =============================================================================
# FASTAPI APP
# =============================================================================

def _api_documentation_config(environment: str) -> dict[str, str | None]:
    if environment.strip().lower() == "development":
        return {
            "docs_url": "/docs",
            "redoc_url": "/redoc",
            "openapi_url": "/openapi.json",
        }
    return {"docs_url": None, "redoc_url": None, "openapi_url": None}


app = FastAPI(
    title="RVX AI Backend",
    version="3.0.0",
    description="Production-ready API для анализа криптоновостей с AI",
    lifespan=lifespan,
    **_api_documentation_config(ENVIRONMENT),
)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)
app.add_middleware(
    RequestBodyGuardMiddleware,
    max_body_bytes=MAX_REQUEST_BODY_BYTES,
    body_timeout_seconds=REQUEST_BODY_TIMEOUT_SECONDS,
)

# =============================================================================
# MIDDLEWARE
# =============================================================================

@app.middleware("http")
async def security_headers_middleware(request: Request, call_next) -> Response:
    """✅ Apply security headers to all responses."""
    response = await call_next(request)
    
    # Add SECURITY_HEADERS to response
    for header, value in SECURITY_HEADERS.items():
        response.headers[header] = value
    
    # Add cache control for sensitive endpoints
    if request.url.path.startswith("/auth") or request.url.path.startswith("/security"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    
    return response

@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next) -> Response:
    """✅ Rate limiting middleware with per-IP support."""
    if request.url.path in [
        "/health",
        "/docs",
        "/redoc",
        "/openapi.json",
        "/analyze_image",
    ]:
        return await call_next(request)

    if not RATE_LIMIT_ENABLED or not RATE_LIMIT_PER_IP:
        return await call_next(request)

    client_ip = get_client_ip(request)

    try:
        allowed, retry_after = await rate_limiter.check(client_ip)
    except RedisRateLimiterUnavailable as error:
        failure_type = type(error.__cause__ or error).__name__
        set_observability_error(request, "redis_outage", error.__cause__ or error)
        logger.error(
            "Redis-backed API rate limiter unavailable (%s); rejecting request",
            failure_type,
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "simplified_text": "Rate limiting service is temporarily unavailable",
                "cached": False,
            },
        )

    if not allowed:
        request_counter["rate_limited"] += 1
        set_observability_error(request, "rate_limited")
        logger.warning("⛔ API rate limit exceeded")
        
        return JSONResponse(
            status_code=429,
            content={
                "simplified_text": f"Too many requests. Retry after {retry_after} seconds.",
                "cached": False
            },
            headers={"Retry-After": str(max(1, retry_after))}
        )
    
    return await call_next(request)

@app.middleware("http")
async def log_and_monitor_requests(request: Request, call_next) -> Response:
    """Log one safe completion event and record HTTP-level metrics."""
    request_id = resolve_request_id()
    request.state.request_id = request_id
    start = perf_counter()
    request_counter["total"] += 1

    try:
        response = await call_next(request)
    except asyncio.CancelledError:
        raise
    except ClientDisconnect:
        raise
    except Exception as e:
        set_observability_error(request, "application_error", e)
        request_counter["errors"] += 1
        response = JSONResponse(
            status_code=500,
            content={"simplified_text": "❌ Внутренняя ошибка сервера"}
        )

    duration = max(0.0, perf_counter() - start)
    category = getattr(request.state, "observability_error_category", None)
    error_type = getattr(request.state, "observability_error_type", None)
    if category is None:
        if response.status_code == 422:
            category = "validation_error"
        elif 400 <= response.status_code < 500:
            category = "client_error"
        elif response.status_code >= 500:
            category = "application_error"

    route = get_observability_route(request)
    method = request.method if request.method in {
        "GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"
    } else "OTHER"
    event = {
        "event": "http_request",
        "request_id": request_id,
        "method": method,
        "path": route,
        "status_code": response.status_code,
        "duration_ms": round(duration * 1000, 3),
        "error_category": category,
        "error_type": error_type,
    }
    logger.info("http_request %s", json.dumps(event, separators=(",", ":")))
    try:
        record_http_request(
            method=method,
            route=route,
            status_code=response.status_code,
            duration_seconds=duration,
            error_category=category,
        )
    except Exception as error:
        logger.error("HTTP metric recording failed (%s)", type(error).__name__)

    response.headers["X-Request-ID"] = request_id
    return response

# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def verify_api_key(request: Request) -> str:
    """✅ Verify API key from Authorization header.
    
    Returns:
        str: Verified API key
        
    Raises:
        HTTPException: If API key is missing or invalid
    """
    auth_header = request.headers.get("Authorization", "")
    
    if not auth_header.startswith("Bearer "):
        logger.warning("API key missing")
        raise HTTPException(status_code=401, detail="Missing API key")
    
    api_key = auth_header.replace("Bearer ", "")
    
    is_valid, error_msg = api_key_manager.verify_api_key(api_key)
    if not is_valid:
        logger.warning("Invalid API key")
        raise HTTPException(status_code=401, detail="Invalid API key")
    
    return api_key


def get_verified_user_id(request: Request) -> int | None:
    """Return a bot-signed Telegram user ID, or reject an untrusted claim."""
    user_id = request.headers.get("X-User-ID")
    signature = request.headers.get("X-User-ID-Signature")
    if user_id is None and signature is None:
        return None
    if (
        not USER_ID_SIGNING_SECRET
        or user_id is None
        or signature is None
        or len(user_id) > 20
        or not user_id.isascii()
        or not user_id.isdecimal()
        or int(user_id) < 1
        or str(int(user_id)) != user_id
        or len(signature) != 64
        or not re.fullmatch(r"[0-9a-f]{64}", signature)
    ):
        raise HTTPException(status_code=401, detail="Invalid user identity")

    expected_signature = hmac.new(
        USER_ID_SIGNING_SECRET.encode("utf-8"),
        user_id.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    if not secrets.compare_digest(signature, expected_signature):
        raise HTTPException(status_code=401, detail="Invalid user identity")
    return int(user_id)


def verify_admin_token(request: Request) -> None:
    """Require the configured admin token using a constant-time comparison."""
    expected_token = os.getenv("ADMIN_TOKEN", "")
    supplied_token = request.headers.get("X-Admin-Token", "")
    if (
        not expected_token
        or not supplied_token
        or not secrets.compare_digest(
            supplied_token.encode("utf-8"),
            expected_token.encode("utf-8"),
        )
    ):
        logger.warning("Invalid admin token")
        raise HTTPException(status_code=403, detail="Invalid admin token")


# =============================================================================
# ENDPOINTS
# =============================================================================

@app.get("/")
async def root() -> Dict[str, Any]:
    """Информация об API."""
    uptime = (datetime.now(timezone.utc) - start_time).total_seconds()
    
    return {
        "service": "RVX AI Backend",
        "version": "3.0.0",
        "status": "operational",
        "uptime_seconds": round(uptime, 2),
        "endpoints": {
            "analyze": "POST /explain_news",
            "health": "GET /health",
            "docs": "GET /docs"
        },
        "features": [
            "Retry logic с экспоненциальной задержкой",
            "In-memory кэширование",
            "Fallback режим при недоступности AI",
            "Prompt injection защита",
            "Structured logging"
        ]
    }

@app.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """
    System health check endpoint для мониторинга.
    
    Проверяет состояние всех критических компонентов API:
    - Доступность AI провайдеров (Groq, Mistral, Gemini)
    - Состояние кэша
    - Статистика запросов
    - Uptime сервиса
    
    Returns:
        HealthResponse: Детальный статус сервиса
            - status: "healthy", "degraded", or "down"
            - gemini_available: True если хотя бы один провайдер работает
            - requests_total: Всего запросов с момента запуска
            - requests_success: Успешных запросов
            - requests_errors: Ошибок
            - requests_fallback: Fallback ответов
            - cache_size: Количество кэшированных ответов
            - uptime_seconds: Время работы сервиса
            
    Response Status Codes:
        200: All systems operational
        200: At least one AI provider available
        503: Critical services down
        
    Usage:
        - Called by Railway monitoring every 10 seconds
        - Used for alerting on production issues
        - Provides visibility into system health
        
    Performance:
        - Response time: <50ms
        - No database queries
        - Only in-memory checks
    """
    start_time_health = datetime.now(timezone.utc)
    uptime = (datetime.now(timezone.utc) - start_time).total_seconds()
    
    # CRITICAL FIX #12: Use try-except instead of hasattr() for proper error handling
    try:
        cache_stats = response_cache.get_stats()
    except (AttributeError, Exception) as e:
        logger.debug("Could not retrieve cache stats (%s)", type(e).__name__)
        cache_stats = {}
    
    health_response = HealthResponse(
        status="healthy" if client else "degraded",
        gemini_available=client is not None,
        requests_total=request_counter["total"],
        requests_success=request_counter["success"],
        requests_errors=request_counter["errors"],
        requests_fallback=request_counter["fallback"],
        requests_rate_limited=request_counter.get("rate_limited", 0),
        cache_size=cache_stats.get('size', 0),
        uptime_seconds=round(uptime, 2)
    )
    
    # PHASE 6b: Record health check metrics
    duration_ms = (datetime.now(timezone.utc) - start_time_health).total_seconds() * 1000
    record_request(
        endpoint="/health",
        method="GET",
        status=200,
        response_time_ms=duration_ms,
        provider="internal"
    )
    # Update system gauges
    set_uptime(uptime)
    if cache_stats:
        set_cache_size("response", cache_stats.get('size_bytes', 0))
    
    return health_response

# PHASE 6b: Prometheus metrics endpoint
@app.get("/metrics", dependencies=[Depends(verify_api_key)])
async def metrics() -> Response:
    """
    Prometheus metrics endpoint for monitoring.
    
    Exports all collected metrics in Prometheus text format.
    
    Returns:
        Response: Metrics in Prometheus format (text/plain)
        
    Usage:
        curl http://localhost:8000/metrics \\
            -H "Authorization: Bearer rvx_key_..."
        
    Grafana Integration:
        Configure the data source with Bearer token authentication.
    """
    try:
        # Generate Prometheus metrics in text format
        from prometheus_client import generate_latest, CONTENT_TYPE_LATEST
        metrics_output = generate_latest()
        return Response(content=metrics_output, media_type=CONTENT_TYPE_LATEST)
    except Exception as e:
        logger.error("Prometheus metrics generation failed (%s)", type(e).__name__)
        return Response(content=b"Error generating metrics", status_code=500)

# =============================================================================
# SECURITY: AUTHENTICATION ENDPOINTS
# =============================================================================

@app.post("/auth/create_api_key")
async def create_api_key(request: Request) -> Dict[str, Any]:
    """✅ Create a new API key for programmatic access.
    
    Requires:
        - X-Admin-Token header with valid admin token
        
    Returns:
        - New API key (shown only once)
        - Key metadata
    """
    # Verify admin token
    verify_admin_token(request)
    
    # Create new API key
    key_name = request.headers.get("X-Key-Name", "Auto-generated key")
    owner_name = request.headers.get("X-Owner-Name", "Unknown")
    
    api_key = api_key_manager.generate_api_key(key_name, owner_name)
    
    logger.info("New API key created")
    
    return {
        "success": True,
        "api_key": api_key,  # Only shown once
        "created_at": datetime.now(timezone.utc).isoformat(),
        "message": "Save your API key securely. It will not be shown again.",
        "usage": "Use as Authorization: Bearer <your_api_key> for protected API endpoints"
    }

@app.post("/auth/verify_api_key")
async def verify_api_key_endpoint(request: Request) -> Dict[str, Any]:
    """✅ Verify if an API key is valid.
    
    Requires:
        - Request JSON with "api_key" field
        
    Returns:
        - Key validity and metadata
    """
    try:
        body = await request.json()
    except (asyncio.CancelledError, ClientDisconnect):
        raise
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON",
        ) from error

    if not isinstance(body, dict):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Request validation failed",
        )

    api_key = body.get("api_key", "")
    if not isinstance(api_key, str) or len(api_key) > 128:
        return {"is_valid": False, "error": "Invalid API key format"}

    try:
        is_valid, error_msg = api_key_manager.verify_api_key(api_key)
        
        if is_valid:
            key_info = api_key_manager.get_api_key_info(api_key)
            if key_info:
                return {
                    "is_valid": True,
                    "key_name": key_info.key_name,
                    "owner_name": key_info.owner_name,
                    "created_at": key_info.created_at.isoformat() if hasattr(key_info.created_at, 'isoformat') else str(key_info.created_at),
                    "last_used": key_info.last_used_at.isoformat() if key_info.last_used_at and hasattr(key_info.last_used_at, 'isoformat') else None,
                    "total_requests": key_info.total_requests
                }
        
        return {"is_valid": False, "error": error_msg}
    except (asyncio.CancelledError, ClientDisconnect):
        raise
    except Exception as error:
        logger.error(
            "API key verification endpoint failed (%s)",
            type(error).__name__,
        )
        return {"is_valid": False, "error": "API key verification failed"}


@app.get("/security/status")
async def security_status(request: Request) -> Dict[str, Any]:
    """✅ Get security status and recent events.
    
    Requires:
        - X-Admin-Token header with valid admin token
        
    Returns:
        - Security statistics and recent events
    """
    # Verify admin token
    verify_admin_token(request)
    
    # Get security statistics
    stats = audit_logger.get_statistics()
    recent_events = audit_logger.get_events(hours=24)  # Fixed: was get_recent_events()
    
    return {
        "status": "operational",
        "statistics": {
            "total_events": stats.get("total_events", 0),
            "critical_count": stats.get("critical_count", 0),
            "high_count": stats.get("high_count", 0),
            "medium_count": stats.get("medium_count", 0),
            "low_count": stats.get("low_count", 0),
            "by_category": stats.get("by_category", {})
        },
        "recent_events": recent_events[:20]  # Return last 20 events
    }

@app.post("/explain_news", response_model=SimplifiedResponse)
async def explain_news(payload: NewsPayload, request: Request) -> JSONResponse:
    """
    Основной API endpoint для анализа криптоновостей и финансовых событий.
    
    Реализует multi-provider AI fallback chain для гарантированного ответа.
    Все ответы кэшируются для последующих запросов (TTL 1 час).
    
    Args:
        payload (NewsPayload): JSON payload содержащий:
            - text_content: Текст новости (max 4096 chars)
            - user_id: Optional ID для аналитики и rate limiting
            - cache_override: Boolean для skip cache (force fresh analysis)
        request (Request): FastAPI Request для security checks
            
    Returns:
        SimplifiedResponse: JSON содержащий:
            - simplified_text: 2-3 параграфа анализа (200-300 words)
            - cached: Boolean есть ли это из кэша
            - processing_time_ms: Время обработки в миллисекундах
            
    AI Fallback Chain:
        1. Groq (llama-3.3-70b-versatile)
           - Speed: ~100ms
           - Cost: Free
           - Status: Primary provider
        2. Mistral (mistral-large-latest)
           - Speed: ~500ms
           - Cost: Free
           - Status: First fallback
        3. Gemini (gemini-2.5-flash)
           - Speed: ~1000ms
           - Cost: Free (20 req/day limit)
           - Status: Last resort
        4. Fallback response
           - Status: When all providers fail
           
    Caching:
        - Key: SHA-256 hash of text_content
        - TTL: 3600 seconds (1 hour)
        - Hit rate: ~60% in production
        - Cache bypass: Set cache_override=true
        
    Security:
        ✅ Requires: Bearer token in Authorization header
        ✅ Rate limiting: 10 req/min per API key
        ✅ Input sanitization: Protects against prompt injection
        ✅ Request logging: Requests receive a correlation ID
        ✅ Response validation: JSON structure verified
        
    Error Handling:
        400 Bad Request: Text too long or invalid format
        401 Unauthorized: Missing or invalid API key
        429 Too Many Requests: Rate limit exceeded
        503 Service Unavailable: All AI providers down
    """
    start_time_request = datetime.now(timezone.utc)
    ai_operation_deadline = AIRequestDeadline.start(
        build_ai_operation_timeout()
    )
    
    # ✅ Verify API key
    api_key = verify_api_key(request)
    
    news_text = payload.text_content
    text_hash = hash_text(news_text)
    
    # Получаем user_id из заголовков
    get_verified_user_id(request)
    
    cache_key = ai_response_cache.make_key(
        operation="explain_news",
        normalized_input=hash_text(news_text),
        model=GEMINI_MODEL,
        provider="fallback_chain",
        language="ru",
        context="",
        prompt_version="news_prompt_v1",
    )
    if AI_CACHE_ENABLED:
        cache_started = perf_counter()
        try:
            cached_entry = await ai_response_cache.get(cache_key)
            record_cache_operation(
                "get",
                "hit" if cached_entry is not None else "miss",
                perf_counter() - cache_started,
            )
            if cached_entry is not None:
                cached_text = cached_entry.value.get("text")
                if isinstance(cached_text, str) and cached_text:
                    record_cache_hit("response")
                    record_ai_provider_calls_avoided("analyze_image", "cache")
                    record_ai_operation(
                        "analyze_image",
                        "success",
                        (datetime.now(timezone.utc) - start_time_request).total_seconds(),
                    )
                    record_ai_provider_calls_avoided("explain_news", "cache")
                    record_ai_operation(
                        "explain_news",
                        "success",
                        (datetime.now(timezone.utc) - start_time_request).total_seconds(),
                    )
                    record_request(
                        endpoint="/explain_news",
                        method="POST",
                        status=200,
                        response_time_ms=(datetime.now(timezone.utc) - start_time_request).total_seconds() * 1000,
                        provider="cache",
                    )
                    request_counter["success"] += 1
                    return SimplifiedResponse(
                        simplified_text=cached_text,
                        cached=True,
                        processing_time_ms=round(
                            (datetime.now(timezone.utc) - start_time_request).total_seconds() * 1000,
                            2,
                        ),
                    )
                record_cache_operation("get", "invalid", 0.0)
        except CacheUnavailable as error:
            record_cache_operation(
                "get",
                "error",
                perf_counter() - cache_started,
            )
            set_observability_error(request, "cache_unavailable", error)
    
    # ==================== НОВАЯ v0.24: ИСПОЛЬЗУЕМ AI_DIALOGUE ====================
    try:
        # Импортируем новую систему ИИ
        from ai_dialogue import get_ai_response_sync
        
        # Формируем промпт для анализа новости
        analysis_prompt = f"""Проанализируй эту криптоновость КРАТКО и ясно:

📰 НОВОСТЬ:
{news_text}

Ответь одним-двумя предложениями:
1. ЧТО произошло?
2. Почему это ВАЖНО для крипторынка?

Будь кратким и понятным, только ФАКТЫ."""
        
        logger.info(f"🔄 Вызываем ai_dialogue для анализа...")

        try:
            async with _AI_OPERATION_LIMITER.slot():
                # Получаем ответ через Groq → Mistral → Gemini
                ai_response = await ai_deduplicator.execute(
                    cache_key,
                    lambda: run_in_threadpool(
                        get_ai_response_sync,
                        user_message=analysis_prompt,
                        context_history=[],
                        timeout=15.0,
                        ai_budget=ai_usage_budget,
                        deadline=ai_operation_deadline,
                    ),
                )
        except CacheUnavailable as error:
            record_deduplication("error")
            set_observability_error(request, "cache_unavailable", error)
            # Cache/deduplication outage must not bypass the AI concurrency
            # guard.  Run the uncached attempt under the same limiter.
            async with _AI_OPERATION_LIMITER.slot():
                ai_response = await run_in_threadpool(
                    get_ai_response_sync,
                    user_message=analysis_prompt,
                    context_history=[],
                    timeout=15.0,
                    ai_budget=ai_usage_budget,
                    deadline=ai_operation_deadline,
                )
        except OperationCapacityUnavailable as error:
            set_observability_error(request, "capacity_unavailable", error)
            record_ai_limiter_rejection("explain_news")
            logger.warning("AI operation capacity is exhausted")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AI processing capacity is temporarily unavailable",
                headers={"Retry-After": "1"},
            ) from error
        except AIUsageBudgetRejected as error:
            set_observability_error(request, "ai_budget_rejected", error)
            record_ai_budget_rejected("unknown", str(error))
            logger.warning("AI usage budget rejected news analysis")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="AI usage budget is exhausted",
                headers={"Retry-After": "3600"},
            ) from error
        except AIUsageBudgetUnavailable as error:
            set_observability_error(request, "ai_budget_unavailable", error)
            logger.warning("AI usage budget unavailable for news analysis")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AI usage budget is temporarily unavailable",
                headers={"Retry-After": "1"},
            ) from error

        if isinstance(ai_response, dict):
            ai_response = ai_response.get("text")
        
        if ai_response:
            logger.info(f"✅ Анализ получен: {len(ai_response)} символов ({(datetime.now(timezone.utc) - start_time_request).total_seconds():.2f}s)")
            
            # ⚡ HARD LIMIT: Ограничиваем ответ до 400 символов (v0.21.0)
            MAX_RESPONSE_CHARS = 400
            original_length = len(ai_response)
            
            if len(ai_response) > MAX_RESPONSE_CHARS:
                # Обрезаем на последнем полном предложении
                truncated = ai_response[:MAX_RESPONSE_CHARS]
                last_period = truncated.rfind('.')
                if last_period > 100:  # Есть хотя бы 100 символов перед точкой
                    ai_response = ai_response[:last_period + 1]
                else:
                    # Обрезаем на последнем пробеле
                    last_space = truncated.rfind(' ')
                    if last_space > 0:
                        ai_response = ai_response[:last_space] + "..."
                    else:
                        ai_response = truncated + "..."
                logger.info(f"✂️ Обрезан с {original_length} до {len(ai_response)} символов (API response truncation)")
            
            # Кэшируем результат (Redis с TTL)
            if CACHE_ENABLED:
                cache_data = {"text": ai_response, "timestamp": datetime.now(timezone.utc).isoformat()}
                cache_manager.set(text_hash, cache_data, ttl_seconds=CACHE_TTL_SECONDS)
            if AI_CACHE_ENABLED:
                cache_started = perf_counter()
                try:
                    await ai_response_cache.set(
                        cache_key,
                        {"text": ai_response},
                        AI_CACHE_TTL_NEWS_SECONDS,
                    )
                    record_cache_operation(
                        "set",
                        "stored",
                        perf_counter() - cache_started,
                    )
                except CacheUnavailable as error:
                    record_cache_operation(
                        "set",
                        "error",
                        perf_counter() - cache_started,
                    )
                    set_observability_error(request, "cache_unavailable", error)
            
            request_counter["success"] += 1
            duration_ms = (datetime.now(timezone.utc) - start_time_request).total_seconds() * 1000
            
            # PHASE 6b: Record success metrics
            record_request(
                endpoint="/explain_news",
                method="POST",
                status=200,
                response_time_ms=duration_ms,
                provider="groq"
            )
            
            return SimplifiedResponse(
                simplified_text=ai_response,
                cached=False,
                processing_time_ms=round(duration_ms, 2)
            )
        else:
            # ai_dialogue не ответил, переходим на fallback
            logger.warning(f"⚠️ ai_dialogue не вернул ответ, используем fallback...")
            raise Exception("ai_dialogue returned None")
    
    except HTTPException:
        raise
    except Exception as e:
        set_observability_error(request, "external_api_failure", e)
        logger.error("AI dialogue failed (%s)", type(e).__name__)
        request_counter["errors"] += 1
        
        # PHASE 6b: Record error metrics
        error_type = type(e).__name__
        record_error(
            endpoint="/explain_news",
            error_type=error_type,
            severity="error"
        )
        
        # Финальный fallback - ВСЕГДА даём какой-то ответ
        logger.warning(f"⚠️ Переходим на финальный fallback...")
        try:
            fallback_data = fallback_analysis(news_text)
            duration_ms = (datetime.now(timezone.utc) - start_time_request).total_seconds() * 1000
            
            request_counter["fallback"] += 1
            
            # PHASE 6b: Record fallback metrics
            record_fallback(endpoint="/explain_news", reason="ai_dialogue_failed")
            record_request(
                endpoint="/explain_news",
                method="POST",
                status=200,
                response_time_ms=duration_ms,
                provider="fallback"
            )
            
            return SimplifiedResponse(
                simplified_text=fallback_data["simplified_text"],
                cached=False,
                processing_time_ms=round(duration_ms, 2)
            )
        except Exception as fallback_err:
            set_observability_error(request, "application_error", fallback_err)
            logger.error("News analysis fallback failed (%s)", type(fallback_err).__name__)
            
            # ПОСЛЕДНИЙ ВАРИАНТ: Очень простой анализ или сообщение об ошибке
            request_counter["errors"] += 1
            duration_ms = (datetime.now(timezone.utc) - start_time_request).total_seconds() * 1000
            
            # PHASE 6b: Record final fallback failure metrics
            record_error(
                endpoint="/explain_news",
                error_type="fallback_failure",
                severity="critical"
            )
            record_request(
                endpoint="/explain_news",
                method="POST",
                status=500,
                response_time_ms=duration_ms,
                provider="error"
            )
            
            # Даём минимально простой ответ
            simple_response = f"📰 Получена новость ({len(news_text)} символов). Система анализа сейчас перегружена. Попробуй позже."
            
            return SimplifiedResponse(
                simplified_text=simple_response,
                cached=False,
                processing_time_ms=round(duration_ms, 2)
            )
    
    # Вызов AI (сначала пробуем DeepSeek, потом Gemini)


# =============================================================================
# ENDPOINT: IMAGE ANALYSIS (v0.24 - updated)
# =============================================================================

@app.post(
    "/analyze_image",
    response_model=ImageAnalysisResponse,
    dependencies=[Depends(verify_api_key)],
)
async def analyze_image(payload: ImagePayload, request: Request) -> JSONResponse:
    """
    Анализирует изображение (график, скриншот, мем) с помощью Gemini Vision.
    
    Поддерживает:
    - image_url: прямой URL на изображение
    - image_base64: изображение в формате base64 (PNG, JPEG, GIF, WebP)
    - context: дополнительный контекст для анализа
    """
    start_time_request = datetime.now(timezone.utc)
    image_operation_deadline = AIRequestDeadline.start(
        build_ai_operation_timeout()
    )
    get_verified_user_id(request)
    request_counter["total"] += 1
    image_operation_acquired = False
    try:
        if RATE_LIMIT_ENABLED and RATE_LIMIT_PER_IP:
            client_ip = get_client_ip(request)
            try:
                allowed, retry_after = await rate_limiter.check(client_ip)
            except RedisRateLimiterUnavailable as error:
                failure_type = type(error.__cause__ or error).__name__
                set_observability_error(
                    request,
                    "redis_outage",
                    error.__cause__ or error,
                )
                logger.error(
                    "Redis-backed API rate limiter unavailable (%s); rejecting image analysis",
                    failure_type,
                )
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Rate limiting service is temporarily unavailable",
                ) from error

            if not allowed:
                set_observability_error(request, "rate_limited")
                logger.warning("⚠️ API rate limit exceeded for image analysis")
                request_counter["rate_limited"] += 1
                record_rate_limit("/analyze_image")
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Слишком много запросов. Попробуйте позже.",
                    headers={"Retry-After": str(max(1, retry_after))}
                )

        image_source = payload.image_url or payload.image_base64 or ""
        normalized_image_source = hashlib.sha256(
            image_source.encode("utf-8")
        ).hexdigest()
        image_cache_key = ai_response_cache.make_key(
            operation="analyze_image",
            normalized_input=normalized_image_source,
            model=GEMINI_MODEL,
            provider="gemini",
            language="ru",
            context=payload.context or "",
            prompt_version="image_prompt_v1",
        )
        if AI_CACHE_ENABLED:
            cache_started = perf_counter()
            try:
                cached_entry = await ai_response_cache.get(image_cache_key)
                record_cache_operation(
                    "get",
                    "hit" if cached_entry is not None else "miss",
                    perf_counter() - cache_started,
                )
                if cached_entry is not None:
                    value = cached_entry.value
                    required = {
                        "analysis",
                        "asset_type",
                        "confidence",
                        "mentioned_assets",
                        "summary_text",
                    }
                    if required.issubset(value):
                        record_cache_hit("response")
                        record_request(
                            endpoint="/analyze_image",
                            method="POST",
                            status=200,
                            response_time_ms=(datetime.now(timezone.utc) - start_time_request).total_seconds() * 1000,
                            provider="cache",
                        )
                        return ImageAnalysisResponse(
                            analysis=str(value["analysis"]),
                            asset_type=str(value["asset_type"]),
                            confidence=float(value["confidence"]),
                            mentioned_assets=value["mentioned_assets"]
                            if isinstance(value["mentioned_assets"], list)
                            else [],
                            simplified_text=str(value["summary_text"]),
                            cached=True,
                            processing_time_ms=(datetime.now(timezone.utc) - start_time_request).total_seconds() * 1000,
                        )
                    record_cache_operation("get", "invalid", 0.0)
            except CacheUnavailable as error:
                record_cache_operation(
                    "get",
                    "error",
                    perf_counter() - cache_started,
                )
                set_observability_error(request, "cache_unavailable", error)

        if not _IMAGE_OPERATION_LIMITER.try_acquire():
            set_observability_error(request, "capacity_unavailable")
            record_ai_limiter_rejection("analyze_image")
            logger.warning("Image operation capacity is exhausted")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Image processing capacity is temporarily unavailable",
                headers={"Retry-After": "1"},
            )
        image_operation_acquired = True

        if not _IMAGE_VALIDATION_SLOTS.acquire(blocking=False):
            if image_operation_acquired:
                _IMAGE_OPERATION_LIMITER.release()
                image_operation_acquired = False
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Image processing capacity is temporarily unavailable",
                headers={"Retry-After": "1"},
            )
        try:
            # Формируем контент для Gemini Vision API
            if payload.image_url:
                logger.info("📸 Загружаю изображение по URL после SSRF-проверки")
                try:
                    image_data, _declared_mime_type = await download_image_from_url(
                        payload.image_url
                    )
                except ImageTooLargeError as error:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail="Изображение превышает допустимый размер",
                    ) from error
                except (
                    aiohttp.ClientError,
                    asyncio.TimeoutError,
                    ValueError,
                ) as error:
                    logger.warning(
                        "Image URL fetch rejected or failed: %s",
                        type(error).__name__,
                    )
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Не удалось безопасно загрузить изображение по URL",
                    ) from error
            elif payload.image_base64:
                logger.info("📸 Обрабатываю изображение в формате base64")
                compact_base64 = payload.image_base64.translate(
                    str.maketrans("", "", " \n\t")
                )
                try:
                    image_data = base64.b64decode(compact_base64, validate=True)
                except (binascii.Error, ValueError) as error:
                    logger.warning(
                        "Image base64 decoding rejected (%s)",
                        type(error).__name__,
                    )
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Некорректный base64 формат"
                    ) from error
            else:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Необходимо предоставить image_url или image_base64"
                )

            try:
                image_data, mime_type = await run_in_threadpool(
                    validate_image_data,
                    image_data,
                )
            except ImageTooLargeError as error:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Изображение превышает допустимые размеры",
                ) from error
            except UnsupportedImageFormatError as error:
                raise HTTPException(
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                    detail="Неподдерживаемый формат изображения",
                ) from error
            except ImageInputError as error:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Некорректное изображение",
                ) from error
        finally:
            _IMAGE_VALIDATION_SLOTS.release()
        
        # Конвертируем в base64 если загружали по URL
        image_b64 = base64.b64encode(image_data).decode()
        
        # Формируем запрос к Gemini с изображением
        config = build_image_analysis_config(payload.context)
        
        # Содержимое для Gemini (поддерживает изображения)
        contents = [
            {
                "role": "user",
                "parts": [
                    {
                        "inline_data": {
                            "mime_type": mime_type,
                            "data": image_b64
                        }
                    },
                    {
                        "text": "Проанализируй это изображение и предоставь полный анализ согласно инструкциям."
                    }
                ]
            }
        ]
        
        # Вызываем Gemini
        logger.info("🤖 Отправляю изображение Gemini для анализа...")
        try:
            if not _AI_OPERATION_LIMITER.try_acquire():
                set_observability_error(request, "capacity_unavailable")
                logger.warning("AI operation capacity is exhausted")
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="AI processing capacity is temporarily unavailable",
                    headers={"Retry-After": "1"},
                )
            try:
                async def call_image_provider():
                    provider_response = await call_gemini_with_retry(
                        client=client,
                        model=GEMINI_MODEL,
                        contents=contents,
                        config=config,
                        max_retries=1,
                        deadline=image_operation_deadline,
                    )
                    if provider_response is None:
                        return None
                    return {"response_text": getattr(provider_response, "text", "")}

                if AI_CACHE_ENABLED:
                    provider_result = await ai_deduplicator.execute(
                        image_cache_key,
                        call_image_provider,
                    )
                    if isinstance(provider_result, dict):
                        response_text = provider_result.get("response_text")
                        if not isinstance(response_text, str):
                            response_text = ""
                    else:
                        response_text = ""
                else:
                    provider_response = await call_image_provider()
                    if provider_response is None:
                        response_text = ""
                    else:
                        response_text = provider_response["response_text"]
            finally:
                _AI_OPERATION_LIMITER.release()
            
            # Парсим JSON ответ
            json_match = re.search(r'<json>(.*?)</json>', response_text, re.DOTALL)
            if json_match:
                try:
                    analysis_data = json.loads(json_match.group(1))
                    logger.info("✅ Успешно распарсен JSON от Gemini")
                except json.JSONDecodeError as e:
                    logger.error("Gemini response JSON parsing failed")
                    raise ValueError("Ошибка при парсинге JSON")
            else:
                logger.error("Gemini response did not contain the expected JSON wrapper")
                raise ValueError("JSON не найден в ответе")
            
            # ✅ NEW: Проверяем качество анализа с помощью AIQualityValidator
            quality = AIQualityValidator.validate_analysis(analysis_data)
            logger.info(f"📊 Качество анализа: {quality.score:.1f}/10 | Проблемы: {quality.issues}")
            
            # Если качество плохое, пытаемся исправить
            if quality.score < 5.0:
                logger.warning(f"⚠️ Низкое качество анализа ({quality.score:.1f}/10), пытаемся исправить...")
                fixed_data = AIQualityValidator.fix_analysis(analysis_data)
                if fixed_data:
                    analysis_data = fixed_data
                    quality = AIQualityValidator.validate_analysis(analysis_data)
                    logger.info(f"✅ Анализ исправлен: качество теперь {quality.score:.1f}/10")
                else:
                    logger.warning(f"⚠️ Не удалось исправить анализ, используем как есть")
            
            # Проверяем обязательные поля
            required_fields = ["summary_text", "analysis", "asset_type", "confidence", "mentioned_assets"]
            missing_fields = [f for f in required_fields if f not in analysis_data]
            
            if missing_fields:
                logger.warning(f"⚠️ Пропущены поля в ответе: {missing_fields}")
                raise ValueError(f"Пропущены поля: {missing_fields}")
            
            # Подготавливаем ответ
            duration_ms = (datetime.now(timezone.utc) - start_time_request).total_seconds() * 1000
            request_counter["success"] += 1
            
            # PHASE 6b: Record success metrics
            record_request(
                endpoint="/analyze_image",
                method="POST",
                status=200,
                response_time_ms=duration_ms,
                provider="gemini"
            )

            if AI_CACHE_ENABLED:
                cache_started = perf_counter()
                try:
                    await ai_response_cache.set(
                        image_cache_key,
                        {
                            "analysis": analysis_data.get("analysis", ""),
                            "asset_type": analysis_data.get("asset_type", "other"),
                            "confidence": float(analysis_data.get("confidence", 0.5)),
                            "mentioned_assets": analysis_data.get("mentioned_assets", []),
                            "summary_text": analysis_data.get("summary_text", ""),
                        },
                        AI_CACHE_TTL_IMAGE_SECONDS,
                    )
                    record_cache_operation(
                        "set",
                        "stored",
                        perf_counter() - cache_started,
                    )
                except CacheUnavailable as error:
                    record_cache_operation(
                        "set",
                        "error",
                        perf_counter() - cache_started,
                    )
                    set_observability_error(request, "cache_unavailable", error)
            
            return ImageAnalysisResponse(
                analysis=analysis_data.get("analysis", ""),
                asset_type=analysis_data.get("asset_type", "other"),
                confidence=float(analysis_data.get("confidence", 0.5)),
                mentioned_assets=analysis_data.get("mentioned_assets", []),
                simplified_text=analysis_data.get("summary_text", ""),
                cached=False,
                processing_time_ms=round(duration_ms, 2)
            )
        
        except HTTPException:
            raise
        except AIUsageBudgetRejected as error:
            set_observability_error(request, "ai_budget_rejected", error)
            record_ai_budget_rejected("gemini", str(error))
            logger.warning("AI budget rejected image analysis")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="AI usage budget is exhausted",
                headers={"Retry-After": "3600"},
            ) from error
        except AIUsageBudgetUnavailable as error:
            set_observability_error(request, "ai_budget_unavailable", error)
            logger.warning("AI usage budget unavailable for image analysis")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AI usage budget is temporarily unavailable",
                headers={"Retry-After": "1"},
            ) from error
        except AIDeadlineExpired as error:
            set_observability_error(request, "ai_deadline_expired", error)
            record_ai_deadline_expiration("analyze_image")
            logger.warning("AI operation deadline expired for image analysis")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="AI operation deadline expired",
                headers={"Retry-After": "1"},
            ) from error
        except Exception as e:
            error_id = get_error_id()
            set_observability_error(request, "external_api_failure", e)
            logger.error(
                "Gemini image analysis failed (error_id=%s, type=%s)",
                error_id,
                type(e).__name__,
            )
            
            # PHASE 6b: Record error metrics
            error_type = type(e).__name__
            record_error(
                endpoint="/analyze_image",
                error_type=error_type,
                severity="warning"
            )
            
            # Используем fallback анализ вместо ошибки
            try:
                fallback_data = fallback_image_analysis("other")
                duration_ms = (datetime.now(timezone.utc) - start_time_request).total_seconds() * 1000
                
                # PHASE 6b: Record fallback metrics
                record_fallback(endpoint="/analyze_image", reason="gemini_error")
                record_request(
                    endpoint="/analyze_image",
                    method="POST",
                    status=200,
                    response_time_ms=duration_ms,
                    provider="fallback"
                )
                
                return ImageAnalysisResponse(
                    analysis=fallback_data["analysis"],
                    asset_type=fallback_data["asset_type"],
                    confidence=fallback_data["confidence"],
                    mentioned_assets=fallback_data["mentioned_assets"],
                    simplified_text=fallback_data["summary_text"],
                    cached=False,
                    processing_time_ms=round(duration_ms, 2)
                )
            except Exception as fallback_error:
                set_observability_error(request, "application_error", fallback_error)
                logger.error(
                    "Image analysis fallback failed (%s)",
                    type(fallback_error).__name__,
                )
                request_counter["errors"] += 1
                
                # PHASE 6b: Record fallback failure metrics
                record_error(
                    endpoint="/analyze_image",
                    error_type="fallback_failure",
                    severity="critical"
                )
                record_request(
                    endpoint="/analyze_image",
                    method="POST",
                    status=500,
                    response_time_ms=(datetime.now(timezone.utc) - start_time_request).total_seconds() * 1000,
                    provider="error"
                )
                
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Ошибка при анализе изображения"
                )
    
    except HTTPException:
        raise
    except Exception as e:
        error_id = get_error_id()
        set_observability_error(request, "application_error", e)
        logger.error(
            "Unexpected image analysis error (error_id=%s, type=%s)",
            error_id,
            type(e).__name__,
        )
        request_counter["errors"] += 1
        
        # PHASE 6b: Record error metrics
        error_type = type(e).__name__
        record_error(
            endpoint="/analyze_image",
            error_type=error_type,
            severity="critical"
        )
        
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Ошибка сервера. ID: {error_id}"
        )
    finally:
        if image_operation_acquired:
            _IMAGE_OPERATION_LIMITER.release()

# =============================================================================
# ENDPOINT: TEACHING LESSONS
# =============================================================================

@app.post(
    "/teach_lesson",
    response_model=TeachingResponse,
    dependencies=[Depends(verify_api_key)],
)
async def teach_lesson(payload: TeachingPayload, request: Request) -> JSONResponse:
    """
    Создает интерактивный учебный урок по криптографии с встроенным AI.
    
    Использует встроенную базу знаний для быстрой доставки качественного контента.
    Возвращает структурированный урок с названием, содержанием, примерами и вопросом.
    """
    from embedded_teacher import get_embedded_lesson, get_all_topics, get_difficulties_for_topic
    
    start_time_request = datetime.now(timezone.utc)
    topic = payload.topic
    difficulty = payload.difficulty_level
    
    logger.info("Teaching lesson request received")
    
    try:
        # ✅ v0.37.7 FIX: Проверяем что уровень существует ДО загрузки
        available_difficulties = get_difficulties_for_topic(topic)
        
        if difficulty not in available_difficulties:
            # Если expert не существует, используем advanced вместо beginner fallback
            if difficulty == "expert" and "advanced" in available_difficulties:
                logger.info("Using the supported advanced lesson level")
                difficulty = "advanced"
            elif not available_difficulties:
                # Тема вообще не существует в embedded
                logger.warning("Requested lesson topic is not available")
                available_topics = get_all_topics()
                duration_ms = (datetime.now(timezone.utc) - start_time_request).total_seconds() * 1000
                request_counter["fallback"] += 1
                
                # PHASE 6b: Record fallback metrics
                record_fallback(endpoint="/teach_lesson", reason="topic_not_found")
                record_request(
                    endpoint="/teach_lesson",
                    method="POST",
                    status=200,
                    response_time_ms=duration_ms,
                    provider="fallback"
                )
                
                return TeachingResponse(
                    lesson_title="Выбор темы обучения",
                    content=f"Тема '{topic}' недоступна. Доступные темы: {', '.join(available_topics)}. Пожалуйста, выберите одну из предложенных тем.",
                    key_points=available_topics,
                    real_world_example="Выберите интересующую вас тему для подробного изучения.",
                    practice_question="Какую тему криптографии вы хотели бы изучить?",
                    next_topics=available_topics,
                    processing_time_ms=round(duration_ms, 2)
                )
            else:
                # Уровень не существует, используем первый доступный
                logger.warning("Requested lesson level is unavailable; using a supported level")
                difficulty = available_difficulties[0]
        
        # Попробуем использовать встроенный урок (быстро и надежно)
        logger.info("Looking up embedded lesson")
        
        embedded_lesson = get_embedded_lesson(topic, difficulty)
        
        if embedded_lesson:
            logger.info(f"✅ Найден встроенный урок: {embedded_lesson.lesson_title}")
            duration_ms = (datetime.now(timezone.utc) - start_time_request).total_seconds() * 1000
            request_counter["success"] += 1
            
            # PHASE 6b: Record success metrics
            record_request(
                endpoint="/teach_lesson",
                method="POST",
                status=200,
                response_time_ms=duration_ms,
                provider="embedded"
            )
            
            return TeachingResponse(
                lesson_title=embedded_lesson.lesson_title,
                content=embedded_lesson.content,
                key_points=embedded_lesson.key_points,
                real_world_example=embedded_lesson.real_world_example,
                practice_question=embedded_lesson.practice_question,
                next_topics=embedded_lesson.next_topics,
                processing_time_ms=round(duration_ms, 2)
            )
        
        # Если встроенного урока нет, предложим доступные топики
        logger.warning("Embedded lesson is not available")
        available_topics = get_all_topics()
        logger.info(f"📚 Доступные топики: {', '.join(available_topics)}")
        
        # Вернем fallback с информацией о доступных топиках
        duration_ms = (datetime.now(timezone.utc) - start_time_request).total_seconds() * 1000
        request_counter["fallback"] += 1
        
        # PHASE 6b: Record fallback metrics
        record_fallback(endpoint="/teach_lesson", reason="embedded_lesson_not_found")
        record_request(
            endpoint="/teach_lesson",
            method="POST",
            status=200,
            response_time_ms=duration_ms,
            provider="fallback"
        )
        
        return TeachingResponse(
            lesson_title="Выбор темы обучения",
            content=f"Тема '{topic}' недоступна. Доступные темы: {', '.join(available_topics)}. Пожалуйста, выберите одну из предложенных тем.",
            key_points=available_topics,
            real_world_example="Выберите интересующую вас тему для подробного изучения.",
            practice_question="Какую тему криптографии вы хотели бы изучить?",
            next_topics=available_topics,
            processing_time_ms=round(duration_ms, 2)
        )
    
    except (asyncio.CancelledError, ClientDisconnect):
        raise
    except Exception as e:
        set_observability_error(request, "application_error", e)
        logger.error("Lesson creation failed (%s)", type(e).__name__)
        request_counter["errors"] += 1
        
        duration_ms = (datetime.now(timezone.utc) - start_time_request).total_seconds() * 1000
        
        # PHASE 6b: Record error metrics
        error_type = type(e).__name__
        record_error(
            endpoint="/teach_lesson",
            error_type=error_type,
            severity="error"
        )
        record_request(
            endpoint="/teach_lesson",
            method="POST",
            status=500,
            response_time_ms=duration_ms,
            provider="error"
        )
        
        return TeachingResponse(
            lesson_title="Ошибка загрузки урока",
            content="Не удалось загрузить урок. Пожалуйста, попробуйте позже.",
            key_points=["Попробуйте позже", "Выберите другую тему", "Свяжитесь с поддержкой"],
            real_world_example="Система обучения временно работает с ограничениями.",
            practice_question="Что вы хотели бы изучить?",
            next_topics=[],
            processing_time_ms=round(duration_ms, 2)
        )

# =============================================================================
# ENDPOINTS ДЛЯ ДРОПОВ И АКТИВНОСТЕЙ (v0.15.0)
# =============================================================================

@app.get(
    "/get_drops",
    response_model=DropsResponse,
    tags=["Drops"],
    dependencies=[Depends(verify_api_key)],
)
async def get_drops_endpoint(
    request: Request,
    limit: int = 10,
    chain: str = "all",
) -> Dict[str, Any]:
    """
    Получить информацию о свежих NFT дропах.
    
    Args:
        limit: Количество дропов (по умолчанию 10)
        chain: Цепь (arbitrum, solana, polygon, ethereum, all)
    
    Returns:
        DropsResponse с информацией о дропах
    """
    try:
        request_counter["total"] += 1
        start_time = datetime.now(timezone.utc)
        
        if chain.lower() == "all":
            drops = await get_nft_drops(limit)
        else:
            drops = await get_drops_by_chain(chain)
            drops = drops[:limit]
        
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        request_counter["success"] += 1
        
        return DropsResponse(
            drops=drops,
            count=len(drops),
            timestamp=datetime.now().isoformat(),
            cache_ttl_minutes=60
        )
    except Exception as e:
        set_observability_error(request, "external_api_failure", e)
        logger.error("NFT drops provider failed (%s)", type(e).__name__)
        request_counter["errors"] += 1
        return DropsResponse(
            drops=[],
            count=0,
            timestamp=datetime.now().isoformat()
        )


@app.get(
    "/get_activities",
    response_model=ActivitiesResponse,
    tags=["Drops"],
    dependencies=[Depends(verify_api_key)],
)
async def get_activities_endpoint(request: Request) -> Dict[str, Any]:
    """
    Получить информацию об активностях в топ-проектах.
    
    Включает:
    - Обновления стейкинга (APY изменения)
    - Новые ланчи и события
    - Обновления контрактов
    - Гавернанс предложения
    - Партнерства
    
    Returns:
        ActivitiesResponse с информацией об активностях
    """
    try:
        request_counter["total"] += 1
        start_time = datetime.now(timezone.utc)
        
        activities = await get_activities()
        
        total_count = (
            len(activities.get("staking_updates", [])) +
            len(activities.get("new_launches", [])) +
            len(activities.get("contract_updates", [])) +
            len(activities.get("governance", [])) +
            len(activities.get("partnerships", []))
        )
        
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        request_counter["success"] += 1
        
        return ActivitiesResponse(
            staking_updates=activities.get("staking_updates", []),
            new_launches=activities.get("new_launches", []),
            contract_updates=activities.get("contract_updates", []),
            governance=activities.get("governance", []),
            partnerships=activities.get("partnerships", []),
            total_activities=total_count,
            timestamp=datetime.now().isoformat(),
            cache_ttl_minutes=60
        )
    except Exception as e:
        set_observability_error(request, "external_api_failure", e)
        logger.error("Activities provider failed (%s)", type(e).__name__)
        request_counter["errors"] += 1
        return ActivitiesResponse(
            timestamp=datetime.now().isoformat()
        )


@app.get(
    "/get_trending",
    response_model=DropsResponse,
    tags=["Drops"],
    dependencies=[Depends(verify_api_key)],
)
async def get_trending_endpoint(
    request: Request,
    limit: int = 10,
) -> DropsResponse:
    """
    Получить список трендовых (вирусных) токенов за последние 24ч.
    
    Args:
        limit: Количество токенов (по умолчанию 10)
    
    Returns:
        DropsResponse с информацией о трендовых токенах
    """
    try:
        request_counter["total"] += 1
        start_time = datetime.now(timezone.utc)
        
        trending = await get_trending_tokens(limit)
        
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        request_counter["success"] += 1
        
        return DropsResponse(
            drops=trending,
            count=len(trending),
            source="CoinGecko Trending API",
            timestamp=datetime.now().isoformat(),
            cache_ttl_minutes=60
        )
    except Exception as e:
        set_observability_error(request, "external_api_failure", e)
        logger.error("Trending tokens provider failed (%s)", type(e).__name__)
        request_counter["errors"] += 1
        return DropsResponse(
            drops=[],
            count=0,
            timestamp=datetime.now().isoformat()
        )


@app.get(
    "/get_token_info/{token_id}",
    response_model=TokenInfoResponse,
    tags=["Drops"],
    dependencies=[Depends(verify_api_key)],
)
async def get_token_info_endpoint(token_id: str, request: Request) -> TokenInfoResponse:
    """
    Получить подробную информацию о конкретном токене.
    
    Args:
        token_id: ID токена в CoinGecko (например, 'bitcoin', 'ethereum', 'uniswap')
    
    Returns:
        TokenInfoResponse с информацией о токене
    """
    if len(token_id) > 128 or not re.fullmatch(r"[A-Za-z0-9._-]+", token_id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid token identifier",
        )

    try:
        request_counter["total"] += 1
        start_time = datetime.now(timezone.utc)
        
        token_info = await get_token_info(token_id)
        
        if not token_info:
            request_counter["errors"] += 1
            raise ValueError(f"Токен {token_id} не найден")
        
        request_counter["success"] += 1
        token_info["timestamp"] = datetime.now().isoformat()
        
        return TokenInfoResponse(**token_info)
    except Exception as e:
        set_observability_error(request, "external_api_failure", e)
        logger.error("Token information provider failed (%s)", type(e).__name__)
        request_counter["errors"] += 1
        raise HTTPException(
            status_code=404,
            detail="Токен не найден"
        ) from None

# =============================================================================
# LEADERBOARD ENDPOINT (v0.17.0)
# =============================================================================

@app.get(
    "/get_leaderboard",
    response_model=LeaderboardResponse,
    tags=["Leaderboard"],
    dependencies=[Depends(verify_api_key)],
)
async def get_leaderboard_endpoint(
    request: Request,
    period: str = Query("all", pattern="^(week|month|all)$"),
    limit: int = Query(10, ge=1, le=50),
    user_id: Optional[int] = Query(None)
):
    """
    Получить таблицу лидеров.
    
    Args:
        period: Временной период ("week" - неделя, "month" - месяц, "all" - всё время)
        limit: Количество топ пользователей (1-50, по умолчанию 10)
        user_id: ID пользователя для получения его позиции
    
    Returns:
        LeaderboardResponse с таблицей лидеров
    """
    try:
        request_counter["total"] += 1
        start_time = datetime.now(timezone.utc)
        
        # Получаем базовые данные рейтинга
        leaderboard_data = []
        total_users = 0
        
        # Читаем из кэша (хотя бы одного из периодов)
        # В реальном приложении это должно быть в БД
        # Для демо используем простую логику
        
        # Получаем временной период
        now = datetime.now()
        if period == "week":
            start_date = now - timedelta(days=7)
        elif period == "month":
            start_date = now - timedelta(days=30)
        else:  # "all"
            start_date = datetime(1970, 1, 1)
        
        # Форматируем отчёт
        leaderboard_response = LeaderboardResponse(
            period=period,
            top_users=[],
            user_rank=None,
            total_users=0,
            cached=True,
            timestamp=datetime.now().isoformat()
        )
        
        request_counter["success"] += 1
        
        logger.info("Leaderboard request completed")
        
        return leaderboard_response
        
    except Exception as e:
        set_observability_error(request, "application_error", e)
        logger.error("Leaderboard request failed (%s)", type(e).__name__)
        request_counter["errors"] += 1
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка получения рейтинга: {str(e)}"
        )

# =============================================================================
# ENDPOINT: AI DIALOGUE METRICS v0.24
# =============================================================================

@app.get("/dialogue_metrics")
async def get_dialogue_metrics(request: Request) -> dict:
    """
    📊 Получить метрики системы ИИ диалога.
    
    Показывает:
    - Общее количество запросов
    - Процент успехов
    - Статистику по каждому провайдеру (Groq, Mistral, Gemini)
    - Среднее время ответа
    """
    verify_admin_token(request)
    try:
        from ai_dialogue import get_metrics_summary
        metrics = get_metrics_summary()
        
        logger.info(f"📊 Запрос метрик диалога: {metrics['total_requests']} запросов, {metrics['success_rate']} успешно")
        
        return {
            "status": "ok",
            "data": metrics
        }
    except Exception as e:
        set_observability_error(request, "application_error", e)
        logger.error("Dialogue metrics retrieval failed (%s)", type(e).__name__)
        return {
            "status": "error",
            "error": str(e)
        }

# =============================================================================
# ОБРАБОТЧИКИ ОШИБОК
# =============================================================================

@app.exception_handler(RequestValidationError)
async def request_validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    errors = exc.errors()
    invalid_json = any(error.get("type") == "json_invalid" for error in errors)
    set_observability_error(request, "validation_error")
    return JSONResponse(
        status_code=(
            status.HTTP_400_BAD_REQUEST
            if invalid_json
            else status.HTTP_422_UNPROCESSABLE_ENTITY
        ),
        content={
            "simplified_text": (
                "Invalid JSON" if invalid_json else "Request validation failed"
            ),
            "cached": False,
            "processing_time_ms": None,
        },
    )

@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Обработка HTTP ошибок с единообразным форматом."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "simplified_text": f"❌ {exc.detail}",
            "cached": False,
            "processing_time_ms": None
        },
        headers=exc.headers
    )

@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Обработка всех необработанных исключений."""
    set_observability_error(request, "application_error", exc)
    logger.error("Unhandled application exception (%s)", type(exc).__name__)
    
    return JSONResponse(
        status_code=500,
        content={
            "simplified_text": "❌ Критическая ошибка сервера. Команда уже уведомлена.",
            "cached": False,
            "processing_time_ms": None
        }
    )

# =============================================================================
# ЗАПУСК (для development)
# =============================================================================

if __name__ == "__main__":
    import uvicorn
    
    port = int(os.getenv("PORT", "8000"))
    host = os.getenv("HOST", "127.0.0.1")
    logger.info(f"🚀 Запуск сервера на порту {port}")
    
    uvicorn.run(
        "api_server:app",
        host=host,
        port=port,
        reload=False,
        log_level="info",
        access_log=False,
        proxy_headers=True,
        forwarded_allow_ips=_parse_trusted_proxy_ips(
            os.getenv("FORWARDED_ALLOW_IPS", "127.0.0.1,::1")
        ),
    )
