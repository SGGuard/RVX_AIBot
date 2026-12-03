# 📚 RVX Backend - Documentation Hub

**Last Updated:** 8 декабря 2025  
**Current Version:** v0.25.1

---

## 📋 Описание

RVX Bot состоит из двух компонентов:

1. **Telegram Bot** (`bot.py`) — принимает новости от пользователей
2. **FastAPI Backend** (`api_server.py`) — анализирует текст через Gemini AI

### Основные возможности

- ✅ Анализ криптоновостей на понятном языке
- ✅ Оценка влияния на рынок (3-5 ключевых пунктов)
- ✅ Защита от prompt injection
- ✅ Ограниченные таймауты запросов к AI-провайдерам
- ✅ Кэширование ответов
- ✅ Fallback режим при недоступности AI

---

## 🚀 Быстрый старт

### 1. Требования

- Python 3.10 или выше
- Telegram Bot Token (от [@BotFather](https://t.me/BotFather))
- Google Gemini API Key

### 2. Установка

```bash
# Клонируйте репозиторий
git clone https://github.com/yourusername/rvx-bot.git
cd rvx-bot

# Создайте виртуальное окружение
python -m venv venv
source venv/bin/activate  # Linux/Mac
# или
venv\Scripts\activate  # Windows

# Установите зависимости
pip install -r requirements.txt
```

### 3. Настройка

Создайте файл `.env` в корне проекта:

```env
# Telegram
TELEGRAM_BOT_TOKEN=your_telegram_bot_token_here

# Gemini AI
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=models/gemini-2.5-flash
GEMINI_TEMPERATURE=0.3
GEMINI_MAX_TOKENS=1500
GEMINI_TIMEOUT=30

# API Server
PORT=8000
MAX_TEXT_LENGTH=4096
CACHE_ENABLED=true
ALLOWED_ORIGINS=*

# Rate Limiting (новое!)
RATE_LIMIT_ENABLED=true
RATE_LIMIT_REQUESTS=10
RATE_LIMIT_WINDOW=60
RATE_LIMIT_PER_IP=true
REDIS_URL=redis://localhost:6379/0

# HTTP request hardening
MAX_REQUEST_BODY_BYTES=102400
REQUEST_BODY_TIMEOUT_SECONDS=30
MAX_CONCURRENT_IMAGE_VALIDATIONS=2
MAX_CONCURRENT_IMAGE_OPERATIONS=4
MAX_CONCURRENT_AI_OPERATIONS=8

# Cache TTL (новое!)
CACHE_TTL_SECONDS=3600
CACHE_CLEANUP_INTERVAL=300

# Backend URL (для bot.py)
BACKEND_URL=http://localhost:8000
```

### 4. Запуск

**Вариант А: Запуск обоих компонентов вручную**

Терминал 1 (API Backend):
```bash
python api_server.py
```

Терминал 2 (Telegram Bot):
```bash
python bot.py
```

**Вариант Б: Использование главного скрипта**

```bash
python main.py
```

---

## 📁 Структура проекта

```
rvx-bot/
├── api_server.py       # FastAPI бэкенд с Gemini AI
├── bot.py              # Telegram bot логика
├── main.py             # Главный скрипт запуска
├── .env                # Конфигурация (не в Git!)
├── requirements.txt    # Python зависимости
├── README.md           # Документация
├── .gitignore          # Игнорируемые файлы
└── tests/              # Тесты (опционально)
    ├── test_api.py
    └── test_bot.py
```

---

## 🎮 Использование

1. Найдите вашего бота в Telegram
2. Отправьте команду `/start`
3. Пришлите криптоновость текстом
4. Получите анализ через 3-5 секунд

### Примеры команд

- `/start` — приветствие и инструкции
- `/help` — помощь по использованию
- `/stats` — статистика API (опционально)
- `/learn` — начать интерактивный курс
- `/teach <topic> [level]` — **НОВОЕ в v0.7.0** - интерактивный учитель по крипто, AI, Web3, трейдингу
  - Темы: `crypto_basics`, `trading`, `web3`, `ai`, `defi`, `nft`, `security`, `tokenomics`
  - Уровни: `beginner` 🌱, `intermediate` 📚, `advanced` 🚀, `expert` 💎
  - Примеры: `/teach crypto_basics`, `/teach trading intermediate`, `/teach defi advanced`

---

## ⚙️ Конфигурация

### Основные параметры

| Параметр | Описание | По умолчанию |
|----------|----------|--------------|
| `MAX_TEXT_LENGTH` | Максимальная длина новости | 4096 символов |
| `GEMINI_TEMPERATURE` | Креативность AI (0-1) | 0.3 |
| `GEMINI_TIMEOUT` | Таймаут запроса к AI | 30 секунд |
| `CACHE_ENABLED` | Включить кэширование | true |
| `CACHE_TTL_SECONDS` | Время жизни кэша | 3600 сек (1 час) |
| `RATE_LIMIT_ENABLED` | Включить rate limiting | true |
| `RATE_LIMIT_REQUESTS` | Запросов в окне | 10 |
| `RATE_LIMIT_WINDOW` | Окно в секундах | 60 |
| `RATE_LIMIT_PER_IP` | Ограничивать по IP | true |
| `MAX_REQUEST_BODY_BYTES` | Максимальный размер HTTP-тела | 102400 байт |
| `REQUEST_BODY_TIMEOUT_SECONDS` | Общий deadline чтения HTTP-тела | 30 секунд |
| `MAX_CONCURRENT_IMAGE_OPERATIONS` | Активные image-пулы на один process | 4 (1–32) |
| `MAX_CONCURRENT_AI_OPERATIONS` | Активные AI-пулы на один process | 8 (1–64) |

API ограничивает фактически полученные байты тела запроса, даже если
`Content-Length` отсутствует; тело больше лимита отклоняется с HTTP 413.
Некорректная длина или конфликт с `Transfer-Encoding` дают HTTP 400,
неподдерживаемый тип содержимого для JSON-маршрутов — HTTP 415, timeout
чтения — HTTP 408. Некорректный JSON возвращает HTTP 400, а ошибки схемы —
HTTP 422 без диагностических деталей или значений пользовательского ввода.
По умолчанию сохраняется действующий предел 100 KiB. Для передачи более
крупных изображений через base64 нужно явно увеличить `MAX_REQUEST_BODY_BYTES`
до размера всего JSON-тела; альтернатива — передавать изображение по URL.

### Валидация API-входа и изображений

Для входных JSON-маршрутов ограничены вложенность (16 уровней), размер одной
коллекции (256 элементов) и общее число узлов (2048). Новость должна содержать
от 10 до `MAX_TEXT_LENGTH` символов; тема урока — 2–100 символов, уровень —
одно из `beginner`, `intermediate`, `advanced`, `expert`. Контекст изображения
ограничен 500 символами. Пустые после очистки тексты не передаются AI.

`/analyze_image` принимает один источник: URL длиной до 2048 символов либо
base64 до 5 000 000 символов. Скачиваемый или декодированный источник ограничен
10 MiB; фактический формат проверяется Pillow, допустимы JPEG, PNG, GIF и
WebP. Декодирование отклоняет изображения больше 20 миллионов суммарных
пикселей, с размером стороны свыше 16 384, более чем 100 кадрами или оценкой
декодированных данных выше 128 MiB. Лимит пикселей и кадры проверяются до
полной загрузки каждого кадра; изображение полностью декодируется до вызова
Gemini. Декодирование выполняется в worker-потоке, одновременно обрабатывается
не более `MAX_CONCURRENT_IMAGE_VALIDATIONS` изображений (по умолчанию 2; допустимо
1–8). При исчерпании слотов API отвечает HTTP 503. MIME-заголовок URL не
считается доказательством формата.

### Ограничение параллельности операций

Redis rate limiting и concurrency limiting решают разные задачи. Redis
rate limiter ограничивает частоту запросов в общем для экземпляров API
окне; concurrency limiter ограничивает активную работу внутри одного process.
При исчерпании image или AI pool API сразу отвечает HTTP 503 и не вызывает
провайдера. Waiting-очередь не создаётся: запросы либо получают slot, либо
отказываются немедленно с `Retry-After: 1`, где он уместен.

`MAX_CONCURRENT_IMAGE_OPERATIONS` ограничивает активные операции
`/analyze_image` на один process (по умолчанию 4, диапазон 1–32).
`MAX_CONCURRENT_AI_OPERATIONS` ограничивает активные генерации для анализа
новостей и вызовы Gemini (по умолчанию 8, диапазон 1–64).
Оба пула независимы. Слот освобождается после успеха, исключения, timeout или
cancellation. Эти ограничения не являются глобальными: при нескольких workers
суммарная пропускная способность равна сумме настроенных лимитов process.

### Учёт AI usage и бюджетные ограничения

Центральный модуль [ai_usage_budget.py](/home/sv4096/rvx_backend_rvx010/ai_usage_budget.py)
учитывает вызовы провайдеров и provider-reported usage. Поддерживаемые поля —
input, output и total tokens. Если провайдер не возвращает usage, он помечается
как `usage unavailable`; код не создаёт приблизительные токены и не записывает
неизвестное потребление как ноль.

Настройки:

| Параметр | Назначение | По умолчанию |
|----------|------------|--------------|
| `AI_BUDGET_ENABLED` | Включить общий AI budget | false |
| `AI_DAILY_REQUEST_LIMIT` | Максимум AI calls за UTC-день | 0 (не ограничено) |
| `AI_DAILY_OUTPUT_TOKEN_LIMIT` | Резервированный output-token лимит за UTC-день | 0 (не ограничено) |
| `AI_PROVIDER_DAILY_REQUEST_LIMITS` | Лимиты calls по провайдерам в формате `groq=100,mistral=50` | пусто |
| `AI_PROVIDER_DAILY_OUTPUT_TOKEN_LIMITS` | Лимиты output-токенов по провайдерам в формате `groq=100000` | пусто |

Ноль означает отсутствие соответствующего лимита. При включении бюджетного
режима Redis обязателен: outage Redis или ошибка атомарной Lua операции ведёт к
отказу платного вызова до отправки provider request. Локальный fallback-store
для обхода общего лимита не создаётся.

Резервирование выполняется до вызова и уменьшает доступный лимит атомарно.
После ответа используется только подтвержденный provider usage для фактического
учёта. Timeout или потеря ответа помечается как неоднозначное потребление:
резерв освобождается частично для новых попыток не требуется, поскольку повторный
платный вызов не создаётся. Отмена также фиксируется отдельным outcome.

Денежная стоимость не вычисляется: проект не содержит проверяемых тарифных
данных моделей. Поэтому разделения `confirmed cost` и `estimated cost` в денежном
выражении нет до появления актуальных pricing-сведений. Реализованные ограничения
основаны на фактических запросах и provider-reported токенах.

### Кэширование ответов и дедупликация

`AI_CACHE_ENABLED=true` включает shared Redis-кэш для успешных результатов
`/explain_news` и `/analyze_image`. Кэш не используется для authorization
ошибок, временных provider errors или fallback-ответов.

| Параметр | Назначение | По умолчанию |
|----------|------------|--------------|
| `AI_CACHE_ENABLED` | Включить shared AI response cache | true |
| `AI_CACHE_TTL_NEWS_SECONDS` | TTL текста анализа новости | 3600 |
| `AI_CACHE_TTL_IMAGE_SECONDS` | TTL результата анализа изображения | 900 |
| `AI_CACHE_MAX_ENTRY_BYTES` | Максимальный размер одной JSON-записи | 65536 |
| `AI_DEDUP_WAIT_SECONDS` | Максимальное bounded-ожидание waiter | 5 |
| `AI_DEDUP_LOCK_TTL_SECONDS` | TTL Redis lock одинакового запроса | 30 |

Cache key содержит только SHA-256 digest канонического payload с типом операции,
нормализованным входом, моделью, provider chain, языком, контекстом, prompt
version и дополнительными параметрами. Секреты и пользовательские данные в key
не записываются.

Кэш Redis не имеет in-memory fallback. При outage cache operation считается
miss/error и provider call продолжается только через обычный AI budget и
concurrency limiter. Cache hit не резервирует и не списывает AI budget.

Redis singleflight ограничивает одновременный provider call одинакового cache
key и имеет TTL/timeout. Разные ключи выполняются независимо. Cancellation
ожидающего клиента не отменяет существующий leader; cancellation самого
leader предотвращает публикацию успешного результата.

### Circuit Breaker AI-провайдеров

Для облачных AI-провайдеров реализован process-local Circuit Breaker с
независимым состоянием Groq, Mistral и Gemini. Ollama не включён в Circuit
Breaker без обоснованной необходимости менять его локальное behavior.

| Параметр | Назначение | По умолчанию |
|----------|------------|--------------|
| `AI_CIRCUIT_FAILURE_THRESHOLD` | Последовательные transient-ошибки до OPEN | 5 |
| `AI_CIRCUIT_COOLDOWN_SECONDS` | Время перед HALF-OPEN probe | 60 |

Состояния:

- CLOSED — provider вызывается обычным образом.
- OPEN — provider пропускается и fallback переходит к следующему provider.
- HALF-OPEN — ровно один конкурентный probe разрешён после cooldown.

Transient-ошибками считаются timeout, сетевые/connection ошибки и HTTP 5xx.
HTTP 400/401/403/422 не открывают circuit. HTTP 429 классифицируется отдельно
как provider rate limit и не считается стандартной длительной временной
блокировкой. Успешный probe закрывает circuit; неудачный probe повторно открывает
его и запускает новый cooldown.

Circuit Breaker не заменяет Redis rate limiter, AI usage budget, concurrency
limiter или response cache. Open circuit пропускает provider до budget reservation,
сохраняет порядок fallback и не запускает hidden retries.

### Глобальный deadline AI-операции

Каждая AI-операция создаёт независимый monotonic deadline:
`AI_OPERATION_DEADLINE_SECONDS`, по умолчанию 20 секунд, допустимый диапазон
1–300 секунд. Кэш проверяется до создания AI deadline; cache hit не вызывает
provider и не резервирует tokens.

Для каждого provider используется только оставшееся время,
`min(existing_provider_timeout, remaining_deadline)`. OPEN circuit пропускается
без сетевого вызова и не расходует budget reservation. После истечения deadline
новый provider call и budget reservation не начинаются.

Локальный deadline timeout не считается доказательством сбоя удалённого provider
и не открывает Circuit Breaker автоматически. Если provider мог принять запрос,
результат помечается как неизвестный/timeout-семантика существующим usage
контролем. Cancellation освобождает concurrency slot через `finally`.

### Prometheus analytics

Основные метрики AI provider chain:

- `rvx_ai_provider_outcome_total{provider,outcome}`
- `rvx_provider_latency_ms`
- `rvx_ai_calls_total{provider,operation,outcome}`
- `rvx_ai_fallback_total{from_provider,to_provider}`
- `rvx_ai_circuit_skipped_total{provider}`
- `rvx_ai_cache_operations_total{operation,result}`
- `rvx_ai_deduplication_operations_total{result}`
- `rvx_ai_provider_calls_avoided_total{operation,mechanism}`
- `rvx_ai_deadline_expiration_total{operation}`
- `rvx_ai_budget_rejected_total{provider,reason}`
- `rvx_ai_limiter_rejection_total{operation}`
- `rvx_ai_operation_duration_seconds{operation}`
- `rvx_ai_operation_outcome_total{operation,outcome}`

Примеры PromQL:

```promql
sum(rate(rvx_ai_provider_outcome_total{outcome="success"}[5m]))
  / sum(rate(rvx_ai_calls_total[5m]))

sum by (provider) (rate(rvx_ai_provider_outcome_total{outcome="timeout"}[5m]))

sum(rate(rvx_ai_provider_calls_avoided_total[5m]))

sum by (operation) (rate(rvx_ai_deadline_expiration_total[5m]))

sum by (operation) (rate(rvx_ai_limiter_rejection_total[5m]))

histogram_quantile(0.95,
  sum by (le, provider) (rate(rvx_provider_latency_ms_bucket[5m]))
)
```

Некорректный base64 или повреждённое изображение возвращает HTTP 400,
неподдерживаемый фактический формат — 415, превышение лимита размера —
413, ошибки структуры JSON/Pydantic — 422. Ошибки не включают пользовательские
данные, base64, пути или сообщения декодера. Для URL-клиентов используйте
публичный HTTP(S)-адрес; SSRF-проверки и ограничения скачивания сохраняются.

При включённом API rate limiting (`RATE_LIMIT_ENABLED=true` и
`RATE_LIMIT_PER_IP=true`) Redis обязателен. API хранит общие лимиты в Redis и
при его недоступности отклоняет защищённый запрос с HTTP 503; локального
резервного хранилища нет. Подключение задаётся через `REDIS_URL` либо через
`REDIS_HOST`, `REDIS_PORT`, `REDIS_DB` и `REDIS_PASSWORD`. `REDIS_ENABLED`
управляет необязательным кэшем и не отключает API limiter. Совместимая
конфигурация: задать доступный Redis для API, оставив `REDIS_ENABLED=false`,
если Redis-кэш не нужен.

Для API источником окна является `RATE_LIMIT_WINDOW` (по умолчанию 60 секунд).
`RATE_LIMIT_PERIOD` в `config.py` — отдельная настройка конфигурации бота; API
её не читает. Это сохраняет существующее API-окно и устраняет неоднозначность
между двумя именами.

### Надёжность AI-провайдеров

Вызовы Gemini, Groq, Mistral и DeepSeek имеют конечные таймауты. Автоматические
повторы SDK отключены для операций генерации, чтобы не повторять потенциально
платный запрос после неоднозначного сетевого сбоя. Используется прежний порядок
перехода к следующему provider; каждый fallback может создать отдельный запрос
и оплату, если предыдущий провайдер успел принять запрос до потери соединения.
Общая длительность цепочки fallback может быть суммой таймаутов отдельных
провайдеров.

`GEMINI_TIMEOUT` задаёт таймаут Gemini в секундах. Для встроенного анализатора
также используются существующие `GROQ_TIMEOUT` (5 секунд),
`MISTRAL_TIMEOUT` (10 секунд) и `DEEPSEEK_TIMEOUT` (10 секунд). Telegram
обучающий сценарий ограничивает вызовы Groq, Mistral и DeepSeek 15 секундами,
а Gemini — значением `GEMINI_TIMEOUT`.

### API request observability

Each API response includes a server-generated `X-Request-ID`; caller-provided
IDs are not trusted. The API emits one JSON completion log per HTTP request
with the request ID, method, route template, status code, duration, and safe
error category/type fields. It does not include query strings, client
addresses, request bodies, authorization headers, cookies, or exception
messages. The bundled Uvicorn runner disables its raw access log to avoid
duplicate records; deployments using another ASGI server should disable its
raw request-target access log as well.

HTTP-level Prometheus metrics are recorded once per request and are distinct
from existing endpoint/provider business metrics. They include request counts
by method/route/status, latency, 429/503 counts, Redis outage counts, and
success/failure outcomes. Metric labels use route templates and do not contain
request IDs or user-controlled values. Metrics are available from the
API-key-protected `/metrics` endpoint.

### Background jobs

The API cache monitor is owned by the FastAPI lifespan: startup keeps its task
reference in `app.state`, shutdown cancels and waits for it, and Redis cleanup
still runs if the monitor fails. A failed monitor iteration is logged by error
type and retried with bounded backoff.

The daily digest scheduler has idempotent startup/shutdown and allows only one
active digest run. Missing market data is retried up to three times. Telegram
delivery retries only transient network failures and rate-limit responses,
with bounded delays; successful message chunks are not resent when a later
chunk fails. Shutdown waits briefly for the current delivery, then cancels it
and closes the bot client. Retry logs contain error classes, not exception
messages or Telegram credentials.

### Продвинутые настройки

Для production окружения рекомендуется:

```env
# Logging
LOG_LEVEL=INFO

# Rate Limiting
MAX_REQUESTS_PER_MINUTE=30

# Cache
CACHE_MAX_SIZE=100
CACHE_TTL=3600
```

Проверки Lua-атомарности требуют отдельного тестового Redis и запускаются
явно. Укажите непроизводственную базу с ненулевым индексом; тесты удаляют только
собственные уникальные ключи:

```bash
RATE_LIMIT_TEST_REDIS_URL=redis://localhost:6379/15 \
  pytest tests/test_redis_rate_limiter_integration.py -v
```

---

## 🛡️ Безопасность

- ✅ Все секретные ключи в `.env` (не коммитятся в Git)
- ✅ Защита от prompt injection
- ✅ Валидация всех входных данных
- ✅ API rate limiting с общим Redis-хранилищем
- ✅ CORS настройка

**⚠️ Важно:** Никогда не коммитьте `.env` файл в репозиторий!

---

## 📊 Мониторинг

### Health Check

```bash
curl http://localhost:8000/health
```

Ответ:
```json
{
  "status": "healthy",
  "gemini_available": true,
  "requests_total": 142,
  "requests_success": 138,
  "requests_errors": 4,
  "requests_fallback": 2,
  "cache_size": 15,
  "uptime_seconds": 3672.45
}
```

### API Документация

После запуска API доступна по адресу:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

---

## 🐛 Troubleshooting

### Проблема: Bot не отвечает

**Решение:**
1. Проверьте, что API сервер запущен (`http://localhost:8000/health`)
2. Проверьте `TELEGRAM_BOT_TOKEN` в `.env`
3. Убедитесь, что бот не заблокирован в Telegram

### Проблема: Ошибка Gemini API

**Решение:**
1. Проверьте `GEMINI_API_KEY` в `.env`
2. Убедитесь, что у вас есть квота на API
3. Проверьте логи: `tail -f api_server.log`

### Проблема: Таймауты

**Решение:**
1. Увеличьте `GEMINI_TIMEOUT` в `.env`
2. Проверьте интернет соединение
3. Используйте более быструю модель (`gemini-2.0-flash-exp`)

---

## 🧪 Тестирование

```bash
# Установите dev зависимости
pip install pytest pytest-asyncio pytest-cov

# Запустите тесты
pytest tests/ -v

# С покрытием кода
pytest tests/ --cov=. --cov-report=html
```

---

## 📈 Roadmap

- [ ] Поддержка голосовых сообщений
- [ ] Анализ изображений графиков
- [ ] Интеграция с CoinGecko API
- [ ] Мультиязычность (EN, RU, UA)
- [ ] Веб-интерфейс для статистики
- [ ] Docker контейнеризация
- [ ] CI/CD pipeline

---

## 🤝 Contribution

Contributions are welcome! Пожалуйста:

1. Форкните репозиторий
2. Создайте ветку для фичи (`git checkout -b feature/amazing-feature`)
3. Закоммитьте изменения (`git commit -m 'Add amazing feature'`)
4. Запушьте в ветку (`git push origin feature/amazing-feature`)
5. Откройте Pull Request

---

## 📄 Лицензия

Этот проект распространяется под лицензией MIT. См. файл [LICENSE](LICENSE) для деталей.

---

## 👨‍💻 Автор

Создано с ❤️ для крипто-комьюнити

<<<<<<< HEAD
- Telegram: [@RVX_AIBot](https://t.me/RVX_AIBot))
- GitHub: [@SGGuard](https://github.com/SGGuard))
>>>>>>> 0f7d810 (feat: Обновление API до v0.5.0, добавление тестов и кэширования)

---

## 🙏 Благодарности

- [python-telegram-bot](https://github.com/python-telegram-bot/python-telegram-bot)
- [FastAPI](https://fastapi.tiangolo.com/)
- [Google Gemini](https://ai.google.dev/)

---

<<<<<<< HEAD
**⭐ Если проект полезен — поставьте звезду на GitHub!**
=======
**⭐ Если проект полезен — поставьте звезду на GitHub!**
>>>>>>> 0f7d810 (feat: Обновление API до v0.5.0, добавление тестов и кэширования)
