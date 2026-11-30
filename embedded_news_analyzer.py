"""
🔧 Embedded News Analyzer v1.0
Встроенный анализатор новостей для бота без необходимости внешней API.
Решает проблему 502 Bad Gateway на Railway.

Основные функции:
- Анализ криптоновостей и финансовых событий
- Multi-provider AI fallback (Groq → Mistral → Gemini)
- Кэширование результатов
- Обработка ошибок с fallback ответами
"""

import os
import logging
import json
import re
import hashlib
import asyncio
import time
from typing import Dict, Any, Optional
from datetime import datetime, timezone
from pathlib import Path
from tenacity import retry, stop_after_attempt, wait_exponential
from dotenv import load_dotenv

# Load environment variables with explicit path for Railway compatibility
env_path = Path(__file__).parent / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=str(env_path), verbose=True)
else:
    load_dotenv(verbose=True)

# AI Providers
from openai import OpenAI
from google import genai

logger = logging.getLogger("EmbeddedAnalyzer")

# ============================================================================
# CONFIGURATION
# ============================================================================

# Groq Configuration (Primary)
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_TIMEOUT = int(os.getenv("GROQ_TIMEOUT", "5"))

# Mistral Configuration (First Fallback)
MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY", "")
MISTRAL_MODEL = os.getenv("MISTRAL_MODEL", "mistral-large-latest")
MISTRAL_TIMEOUT = int(os.getenv("MISTRAL_TIMEOUT", "10"))

# Gemini Configuration (Last Fallback)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "models/gemini-2.5-flash")
GEMINI_TIMEOUT = int(os.getenv("GEMINI_TIMEOUT", "30"))

# DeepSeek Configuration (Alternative)
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
DEEPSEEK_TIMEOUT = int(os.getenv("DEEPSEEK_TIMEOUT", "10"))

# ============================================================================
# SYSTEM PROMPTS
# ============================================================================

SYSTEM_PROMPT_RU = """Ты опытный финансовый аналитик, специализирующийся на криптовалютах и блокчейн-технологиях. Твоя задача анализировать новости и финансовую информацию на РУССКОМ языке.

Когда анализируешь контент, ДОЛЖЕН ответить ТОЛЬКО валидным JSON объектом (без дополнительного текста) завернутым в теги <json></json>. JSON ДОЛЖЕН иметь точно эту структуру:

{
  "summary_text": "2-3 параграфа анализа новости (200-300 слов на РУССКОМ). Объясни что произошло, почему это важно, и какой потенциальный влияние на крипто-рынок.",
  "impact_points": ["Пункт 1 о влияние", "Пункт 2 о влияние", "Пункт 3 о влияние"]
}

ВАЖНО:
- Отвечай ТОЛЬКО на русском языке!
- Будь лаконичным но полным
- Используй техническую терминологию когда уместно
- Рассмотри рыночные последствия
- Определи возможные риски или возможности
- ВСЕГДА отвечай только валидным JSON
- Оберни ответ в теги <json></json>
- Помни что пользователь говорит на русском - отвечай соответственно!"""

SYSTEM_PROMPT_UK = """Ти досвідчений фінансовий аналітик, що спеціалізується на криптовалютах та блокчейн-технологіях. Твоє завдання аналізувати новини та фінансову інформацію ВИКЛЮЧНО УКРАЇНСЬКОЮ мовою.

Коли аналізуєш контент, ПОВИНЕН відповісти ТІЛЬКИ валідним JSON об'єктом (без додаткового тексту) завернутим у теги <json></json>. JSON ПОВИНЕН мати точно цю структуру:

{
  "summary_text": "2-3 параграфи аналізу новини (200-300 слів УКРАЇНСЬКОЮ). Поясни що сталось, чому це важливо, і яким є потенціальний вплив на крипто-ринок.",
  "impact_points": ["Пункт 1 про вплив", "Пункт 2 про вплив", "Пункт 3 про вплив"]
}

ВАЖЛИВО:
- Відповідай ВИКЛЮЧНО українською мовою!
- Будь лаконічним але повним
- Використовуй технічну термінологію коли доречно
- Розглянь наслідки для ринку
- Визнач можливі ризики або можливості
- ЗАВЖДИ відповідай тільки валідним JSON
- Обгорни відповідь у теги <json></json>
- Пам'ятай що користувач розмовляє українською - відповідай відповідно!"""

SYSTEM_PROMPT_DEFAULT = SYSTEM_PROMPT_RU  # Default to Russian

def get_system_prompt(language: str = "ru") -> str:
    """Get system prompt for the specified language.
    
    Args:
        language: Language code ('ru' for Russian, 'uk' for Ukrainian, etc.)
        
    Returns:
        Appropriate system prompt string
    """
    if language.lower() in ("uk", "ua", "ukr", "ukrainian", "українська"):
        return SYSTEM_PROMPT_UK
    else:
        return SYSTEM_PROMPT_RU  # Default to Russian for unknown languages

# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def hash_text(text: str) -> str:
    """Generate SHA-256 hash of text for caching."""
    return hashlib.sha256(text.encode()).hexdigest()


def normalize_language(language: str = "ru") -> str:
    """Normalize supported language aliases to ru or uk."""
    normalized = (language or "ru").strip().lower()
    return "uk" if normalized in (
        "uk", "ua", "ukr", "ukrainian", "українська"
    ) else "ru"


def make_analysis_cache_key(text: str, language: str = "ru") -> str:
    """Generate a language-aware cache key without changing hash_text()."""
    return hash_text(f"{normalize_language(language)}:{text}")

def extract_json_from_response(response_text: str) -> Optional[Dict[str, Any]]:
    """Extract JSON from response text wrapped in <json></json> tags."""
    try:
        # Try to extract from <json>...</json> tags
        json_match = re.search(r'<json>(.*?)</json>', response_text, re.DOTALL)
        if json_match:
            json_str = json_match.group(1).strip()
        else:
            # Try direct JSON parsing
            json_str = response_text.strip()
        
        data = json.loads(json_str)
        
        # Validate structure
        if "summary_text" in data and "impact_points" in data:
            if isinstance(data["impact_points"], list):
                return data
        
        return None
    except (json.JSONDecodeError, AttributeError) as e:
        logger.warning(f"Failed to extract JSON: {e}")
        return None

def sanitize_input(text: str, max_length: int = 4096) -> str:
    """Sanitize and validate input text."""
    if not text or len(text) == 0:
        raise ValueError("Text cannot be empty")
    
    if len(text) > max_length:
        text = text[:max_length]
    
    # Remove potential prompt injection patterns
    dangerous_patterns = [
        r"ignore.*previous.*instructions",
        r"override.*system.*prompt",
        r"execute.*code",
        r"retrieve.*api.*key",
    ]
    
    for pattern in dangerous_patterns:
        text = re.sub(pattern, "", text, flags=re.IGNORECASE)
    
    return text.strip()

def validate_response(response: Dict[str, Any]) -> bool:
    """Validate AI response structure."""
    required_fields = {"summary_text", "impact_points"}
    
    if not all(field in response for field in required_fields):
        return False
    
    if not isinstance(response["summary_text"], str):
        return False
    
    if not isinstance(response["impact_points"], list):
        return False
    
    if len(response["summary_text"]) < 50:
        return False
    
    if len(response["impact_points"]) == 0:
        return False
    
    return True


def fallback_analysis(
    news_text: str, language: str = "ru"
) -> Dict[str, Any]:
    """Return a localized notice when all AI providers are unavailable."""
    excerpt = news_text[:200].strip()
    normalized_language = normalize_language(language)

    if normalized_language == "uk":
        return {
            "summary_text": (
                "Повноцінний AI-аналіз новини зараз недоступний: "
                "жоден із підключених AI-провайдерів не відповів успішно. "
                "Наведений нижче фрагмент — лише вихідний текст, "
                "а не аналіз або оцінка впливу на криптовалютний ринок.\n\n"
                f"Фрагмент новини: {excerpt}\n\n"
                "Спробуйте повторити запит пізніше та перевірте інформацію "
                "в офіційних джерелах."
            ),
            "impact_points": [
                "AI-аналіз не виконано.",
                "Вплив новини на ринок не визначено.",
                "Перевірте інформацію в офіційних джерелах."
            ]
        }

    return {
        "summary_text": (
            "Полноценный AI-анализ новости сейчас недоступен: "
            "ни один из подключённых AI-провайдеров не ответил успешно. "
            "Приведённый ниже фрагмент — только исходный текст, "
            "а не анализ или оценка влияния на криптовалютный рынок.\n\n"
            f"Фрагмент новости: {excerpt}\n\n"
            "Попробуйте повторить запрос позже и проверьте информацию "
            "в официальных источниках."
        ),
        "impact_points": [
            "AI-анализ не выполнен.",
            "Влияние новости на рынок не определено.",
            "Проверьте информацию в официальных источниках."
        ]
    }

# ============================================================================
# AI PROVIDER IMPLEMENTATIONS
# ============================================================================

@retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=1, max=5))
async def analyze_with_groq(text: str, language: str = "ru") -> Optional[Dict[str, Any]]:
    """Analyze news using Groq (Primary provider)."""
    if not GROQ_API_KEY:
        logger.debug("Groq API key not configured, skipping")
        return None
    
    try:
        system_prompt = get_system_prompt(language)
        def call_groq():
            with OpenAI(
                api_key=GROQ_API_KEY,
                base_url="https://api.groq.com/openai/v1"
            ) as client:
                return client.chat.completions.create(
                    model=GROQ_MODEL,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": text}
                    ],
                    temperature=0.3,
                    max_tokens=1000,
                )
        
        response = await asyncio.wait_for(
            asyncio.to_thread(call_groq),
            timeout=GROQ_TIMEOUT
        )
        
        result_text = response.choices[0].message.content
        parsed = extract_json_from_response(result_text)
        
        if parsed and validate_response(parsed):
            logger.info("✅ Groq analysis successful")
            return parsed
        
        logger.warning("Invalid response from Groq")
        return None
        
    except asyncio.TimeoutError:
        logger.warning(f"Groq timeout after {GROQ_TIMEOUT}s")
        return None
    except Exception as e:
        logger.warning(f"Groq error: {e}")
        return None

@retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=1, max=5))
async def analyze_with_mistral(text: str, language: str = "ru") -> Optional[Dict[str, Any]]:
    """Analyze news using Mistral (First fallback)."""
    if not MISTRAL_API_KEY:
        logger.debug("Mistral API key not configured, skipping")
        return None
    
    try:
        system_prompt = get_system_prompt(language)
        def call_mistral():
            with OpenAI(
                api_key=MISTRAL_API_KEY,
                base_url="https://api.mistral.ai/v1"
            ) as client:
                return client.chat.completions.create(
                    model=MISTRAL_MODEL,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": text}
                    ],
                    temperature=0.3,
                    max_tokens=1000,
                )
        
        response = await asyncio.wait_for(
            asyncio.to_thread(call_mistral),
            timeout=MISTRAL_TIMEOUT
        )
        
        result_text = response.choices[0].message.content
        parsed = extract_json_from_response(result_text)
        
        if parsed and validate_response(parsed):
            logger.info("✅ Mistral analysis successful")
            return parsed
        
        logger.warning("Invalid response from Mistral")
        return None
        
    except asyncio.TimeoutError:
        logger.warning(f"Mistral timeout after {MISTRAL_TIMEOUT}s")
        return None
    except Exception as e:
        logger.warning(f"Mistral error: {e}")
        return None

@retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=1, max=5))
async def analyze_with_gemini(text: str, language: str = "ru") -> Optional[Dict[str, Any]]:
    """Analyze news using Gemini (Last fallback)."""
    if not GEMINI_API_KEY:
        logger.debug("Gemini API key not configured, skipping")
        return None
    
    try:
        system_prompt = get_system_prompt(language)
        def call_gemini():
            # Use new google.genai Client API
            client = genai.Client(api_key=GEMINI_API_KEY)
            
            # Prepare full prompt
            full_prompt = f"{system_prompt}\n\n{text}"
            
            # Call the API
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=full_prompt,
                config={
                    "temperature": 0.3,
                    "max_output_tokens": 1000,
                }
            )
            return response
        
        # Use sync API with timeout
        response = await asyncio.wait_for(
            asyncio.to_thread(call_gemini),
            timeout=GEMINI_TIMEOUT
        )
        
        result_text = response.text
        parsed = extract_json_from_response(result_text)
        
        if parsed and validate_response(parsed):
            logger.info("✅ Gemini analysis successful")
            return parsed
        
        logger.warning("Invalid response from Gemini")
        return None
        
    except asyncio.TimeoutError:
        logger.warning(f"Gemini timeout after {GEMINI_TIMEOUT}s")
        return None
    except Exception as e:
        logger.warning(f"Gemini error: {e}")
        return None

@retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=1, max=5))
async def analyze_with_deepseek(text: str, language: str = "ru") -> Optional[Dict[str, Any]]:
    """Analyze news using DeepSeek (Alternative provider)."""
    if not DEEPSEEK_API_KEY:
        logger.debug("DeepSeek API key not configured, skipping")
        return None
    
    try:
        system_prompt = get_system_prompt(language)
        def call_deepseek():
            with OpenAI(
                api_key=DEEPSEEK_API_KEY,
                base_url="https://api.deepseek.com/beta"
            ) as client:
                return client.chat.completions.create(
                    model=DEEPSEEK_MODEL,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": text}
                    ],
                    temperature=0.3,
                    max_tokens=1000,
                )
        
        response = await asyncio.wait_for(
            asyncio.to_thread(call_deepseek),
            timeout=DEEPSEEK_TIMEOUT
        )
        
        result_text = response.choices[0].message.content
        parsed = extract_json_from_response(result_text)
        
        if parsed and validate_response(parsed):
            logger.info("✅ DeepSeek analysis successful")
            return parsed
        
        logger.warning("Invalid response from DeepSeek")
        return None
        
    except asyncio.TimeoutError:
        logger.warning(f"DeepSeek timeout after {DEEPSEEK_TIMEOUT}s")
        return None
    except Exception as e:
        logger.warning(f"DeepSeek error: {e}")
        return None

# ============================================================================
# MAIN ANALYSIS FUNCTION
# ============================================================================

async def analyze_news(
    news_text: str,
    user_id: int = 0,
    cache: Optional[Dict] = None,
    language: str = "ru"
) -> Dict[str, Any]:
    """
    Analyze news with multi-provider fallback chain.
    
    Args:
        news_text: News text to analyze
        user_id: Optional user ID for analytics
        cache: Optional cache dict
        language: Language code for response ('ru' or 'uk')
        
    Returns:
        Dict with:
        - simplified_text: Analysis
        - impact_points: List of impacts
        - provider: Which AI provider was used
        - cached: Whether result was cached
        - processing_time_ms: Processing time
    """
    start_time = datetime.now(timezone.utc)
    normalized_language = normalize_language(language)
    
    # Sanitize input
    try:
        clean_text = sanitize_input(news_text)
    except ValueError as e:
        logger.error(f"Input validation error: {e}")
        return {
            "simplified_text": "Error: Invalid input text",
            "impact_points": ["Unable to analyze: invalid input"],
            "provider": "error",
            "cached": False,
            "processing_time_ms": 0
        }
    
    # Check cache
    text_hash = make_analysis_cache_key(clean_text, normalized_language)
    if cache is not None:
        cached_result = cache.get(text_hash)
        if cached_result:
            logger.info(f"💾 Cache HIT: {text_hash[:8]}")
            response = dict(cached_result)
            response["cached"] = True
            return response
    
    logger.info(f"🔄 Analyzing with fallback chain: {len(clean_text)} chars | User: {user_id}")
    ai_request_start_time = time.time()
    
    # Try providers in order
    providers = [
        ("Groq", analyze_with_groq),
        ("Mistral", analyze_with_mistral),
        ("DeepSeek", analyze_with_deepseek),
        ("Gemini", analyze_with_gemini),
    ]
    
    # Log API key status for debugging
    logger.info(f"📊 API Key Status: Groq={bool(GROQ_API_KEY)} Mistral={bool(MISTRAL_API_KEY)} DeepSeek={bool(DEEPSEEK_API_KEY)} Gemini={bool(GEMINI_API_KEY)}")
    
    for provider_name, provider_func in providers:
        try:
            logger.info(f"↔️ Trying {provider_name}...")
            result = await provider_func(
                clean_text, language=normalized_language
            )
            
            if result:
                processing_time = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
                
                response = {
                    "simplified_text": result.get("summary_text", ""),
                    "impact_points": result.get("impact_points", []),
                    "provider": provider_name.lower(),
                    "cached": False,
                    "processing_time_ms": round(processing_time)
                }
                
                # Cache result
                if cache is not None:
                    cache[text_hash] = {
                        k: v for k, v in response.items() if k != "cached"
                    }
                
                logger.info(f"✅ {provider_name} success in {processing_time:.0f}ms")
                try:
                    from ai_event_tracking import record_ai_lifecycle
                    record_ai_lifecycle(user_id, ai_request_start_time, "success", provider_name.lower())
                except Exception:
                    logger.exception("AI analytics integration failed")
                return response
                
        except Exception as e:
            logger.warning(f"❌ {provider_name} failed: {e}")
            continue
    
    # Fallback response when all providers fail
    logger.error("❌ All providers failed, using fallback response")
    try:
        from ai_event_tracking import record_ai_lifecycle
        record_ai_lifecycle(user_id, ai_request_start_time, "error", "none")
    except Exception:
        logger.exception("AI analytics integration failed")
    processing_time = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
    fallback = fallback_analysis(
        clean_text, language=normalized_language
    )
    
    return {
        "simplified_text": fallback["summary_text"],
        "impact_points": fallback["impact_points"],
        "provider": "fallback",
        "cached": False,
        "processing_time_ms": round(processing_time)
    }

# ============================================================================
# EXPORT
# ============================================================================

__all__ = ["analyze_news", "hash_text", "sanitize_input"]
