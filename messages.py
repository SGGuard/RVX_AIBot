# messages.py
# Шаблоны сообщений для Telegram бота
# Version: 0.25.0

# ============================================================================
# START & HELP MESSAGES
# ============================================================================
MSG_START = """
Используется в start_command() - более сложное динамичное сообщение
"""

MSG_HELP = """
🤖 Как использовать RVX Bot

📝 ОСНОВНОЕ:
- Отправьте мне любой текст или ссылку → я проанализирую
- Нажимайте кнопки "Полезно" или "Не помогло" → улучшаю ответы
- Нажимайте "Что еще?" → показываю больше информации

🎮 КВЕСТЫ И НАГРАДЫ:
/quest - текущие квесты
/daily - ежедневное задание
/drops - ваши дропы

📊 СТАТИСТИКА:
/stats - ваша статистика
/profile - профиль пользователя

⚙️ ДРУГОЕ:
/settings - настройки
/feedback - отправить отзыв
/support - поддержка

💡 Совет: Каждый анализ улучшает мой AI. Ваш фидбек - критично важен!
"""

MSG_ANALYZING = """
🔍 Анализирую...
"""

MSG_ERROR_GENERIC = """
❌ Ошибка при обработке запроса.

Пожалуйста, попробуйте позже или свяжитесь с поддержкой.
"""

MSG_ERROR_API_TIMEOUT = """
⏱️ Анализ занял слишком долго.

Скорее всего, текст очень большой или сервис временно недоступен.
Попробуйте сократить текст и отправить снова.
"""

MSG_ERROR_INVALID_INPUT = """
❌ Некорректный ввод.

Пожалуйста, отправьте текст для анализа (минимум 10 символов).
"""

# ============================================================================
# ANALYSIS RESULTS
# ============================================================================
MSG_ANALYSIS_HEADER = "📊 АНАЛИЗ НОВОСТИ\n\n"

MSG_ANALYSIS_NO_DATA = """
📭 Не могу проанализировать этот текст.

Причины:
- Текст слишком короткий
- Текст на неподдерживаемом языке
- Текст не содержит финансовой информации

Попробуйте отправить полную новость на русском или английском.
"""

MSG_ANALYSIS_LOADING_MORE = "⏳ Загружаю дополнительную информацию...\n"

# ============================================================================
# FEEDBACK MESSAGES
# ============================================================================
MSG_FEEDBACK_THANKS = """
✅ Спасибо за обратную связь!

Ваше мнение помогает улучшить анализ.
"""

MSG_FEEDBACK_USEFUL = """
👍 Отлично! Рад, что информация оказалась полезной.
"""

MSG_FEEDBACK_NOT_USEFUL = """
👎 Понимаю, не подошло.

Что можно улучшить?
- Добавить больше контекста?
- Другой формат ответа?
- Больше подробностей?

Напишите свой вариант улучшения.
"""

MSG_FEEDBACK_COLLECTED = """
📝 Ваш отзыв записан. Спасибо!
"""

# ============================================================================
# QUEST MESSAGES
# ============================================================================
MSG_QUEST_DAILY_COMPLETE = """
🎉 ЕЖЕДНЕВНОЕ ЗАДАНИЕ ВЫПОЛНЕНО!

✨ +{points} очков
💰 Получено вознаграждение
🔄 Следующее задание завтра в 00:00

Текущий баланс: {balance} очков
"""

MSG_QUEST_NOT_READY = """
⏳ Задание ещё не готово.

Попробуйте позже.
"""

MSG_QUEST_LIST = """
📋 ВАШИ КВЕСТЫ

{quests_list}

💡 Совет: Выполняйте квесты для получения очков и дропов!
"""

MSG_NO_QUESTS = """
📭 У вас нет активных квестов.

Попробуйте /daily или дождитесь новых квестов.
"""

# ============================================================================
# DROPS & REWARDS
# ============================================================================
MSG_DROPS_RECEIVED = """
🎁 ВЫ ПОЛУЧИЛИ ДОП!

📦 {drop_name}
⭐ Редкость: {rarity}
💎 Стоимость: {value} очков

Текущий инвентарь: {total_drops} предметов
"""

MSG_DROPS_LIST = """
🎁 ВАШИ ДРОПЫ

{drops_list}

💼 Всего: {total_count} предметов
💎 Суммарная стоимость: {total_value} очков
"""

MSG_NO_DROPS = """
📭 У вас нет дропов.

Начните выполнять квесты для получения наград!
"""

# ============================================================================
# STATS & PROFILE
# ============================================================================
MSG_STATS_HEADER = """
📊 ВАША СТАТИСТИКА

👤 Пользователь: {username}
📅 Зарегистрирован: {join_date}
⏱️ Активен: {days_active} дней

💫 Уровень: {level}
⭐ Опыт: {experience}/{next_level_exp}

💰 Очки: {points}
🎁 Дропы: {drops_count}
📝 Анализов: {analyses_count}
👍 Полезных: {useful_feedback}

🏆 Достижения: {achievements}
"""

MSG_PROFILE = """
👤 ПРОФИЛЬ {username}

📊 Статистика:
• Анализов: {analyses}
• Рейтинг: {rating}⭐
• Достижения: {achievements}

🎯 Уровень {level} ({experience}%)
💰 {points} очков
🎁 {drops} дропов

📅 Присоединился: {join_date}
"""

# ============================================================================
# ADMIN MESSAGES
# ============================================================================
MSG_ADMIN_PANEL = """
⚙️ ADMIN ПАНЕЛЬ

📊 МЕТРИКИ:
• Активных пользователей: {active_users}
• Всего анализов: {total_analyses}
• Среднее время: {avg_time}s
• Успешных: {success_rate}%

🔴 ОШИБКИ:
• Сегодня: {errors_today}
• Критические: {critical_errors}

💾 БАЗА ДАННЫХ:
• Размер: {db_size}MB
• Последняя резервная копия: {last_backup}

🤖 AI:
• Провайдер: {ai_provider}
• Модель: {ai_model}
• Стоимость: ${cost_today}

🔧 КОМАНДЫ:
/admin_restart - перезагрузить
/admin_backup - резервная копия
/admin_stats - полная статистика
"""

MSG_ADMIN_BROADCAST = """
📢 РАССЫЛКА ОТПРАВЛЕНА

✅ Получено: {received} пользователей
⏭️ Пропущено: {skipped}
❌ Ошибок: {errors}
⏱️ Время: {duration}s
"""

# ============================================================================
# ERRORS & WARNINGS
# ============================================================================
MSG_RATE_LIMITED = """
⏱️ Вы отправляете сообщения слишком часто.

Пожалуйста, подождите {wait_time} секунд.
"""

MSG_NETWORK_ERROR = """
🌐 Ошибка сети.

Не могу подключиться к AI серверу.
Попробуйте позже.
"""

MSG_HALLUCINATION_WARNING = """
⚠️ ВНИМАНИЕ

Я не нашел конкретных данных по этому вопросу.
Моя уверенность: {confidence}%

Рекомендую проверить информацию в официальных источниках.
"""

MSG_UNKNOWN_ERROR = """
🔴 Неизвестная ошибка.

ID ошибки: {error_id}
Время: {timestamp}

Информация отправлена в поддержку.
"""

# ============================================================================
# BUTTON LABELS
# ============================================================================
BUTTON_MORE_INFO = "Что еще?"
BUTTON_USEFUL = "👍 Полезно"
BUTTON_NOT_USEFUL = "👎 Не помогло"
BUTTON_SHARE = "📤 Поделиться"
BUTTON_BACK = "◀️ Назад"
BUTTON_NEXT = "▶️ Дальше"
BUTTON_ANALYZE = "📝 Проанализировать"
BUTTON_DETAILS = "📊 Подробно"

# ============================================================================
# INLINE KEYBOARDS
# ============================================================================
KEYBOARD_YES_NO = [
    [{"text": "✅ Да", "callback_data": "btn_yes"}],
    [{"text": "❌ Нет", "callback_data": "btn_no"}],
]

KEYBOARD_FEEDBACK = [
    [
        {"text": "👍 Полезно", "callback_data": "feedback_useful"},
        {"text": "👎 Не помогло", "callback_data": "feedback_not_useful"},
    ],
    [{"text": "Что еще?", "callback_data": "feedback_more"}],
]

# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================
def format_message(template: str, **kwargs) -> str:
    """Форматировать шаблон сообщения с переменными"""
    try:
        return template.format(**kwargs)
    except KeyError as e:
        return f"❌ Ошибка форматирования: {e}"

def truncate_message(message: str, max_length: int = 4096) -> str:
    """Обрезать сообщение до максимальной длины"""
    if len(message) <= max_length:
        return message
    return message[:max_length-3] + "..."

# ============================================================================
# EXTENDED HELP MESSAGE (v0.25.0)
# ============================================================================
MSG_HELP_EXTENDED = """<b>📖 ПОЛНОЕ РУКОВОДСТВО ПО RVX BOT v0.26.5</b>
═══════════════════════════════════════════════════════════

<b>🎯 ЧТО МОЖЕТ ДЕЛАТЬ БОТ:</b>
1. 📰 ПОЛНЫЕ анализы криптоновостей
2. 🎓 ПОДРОБНОЕ обучение 
3. 🎮 ГЕЙМИФИЦИРОВАННОЕ обучение
4. 📊 ДЕТАЛЬНОЕ отслеживание прогресса

<b>🚀 ГЛАВНЫЕ КОМАНДЫ:</b>

<b>/teach [тема] [уровень]</b> - ИНТЕРАКТИВНОЕ ОБУЧЕНИЕ
<b>/learn</b> - ПОЛНЫЕ КУРСЫ
<b>/tasks</b> - ЕЖЕДНЕВНЫЕ КВЕСТЫ  
<b>/stats</b> - СТАТИСТИКА И ДОСТИЖЕНИЯ
"""

# ============================================================================
# FEEDBACK MESSAGES (v0.25.0)
# ============================================================================
MSG_FEEDBACK_HELPFUL = "✅ Спасибо за отзыв! Рад, что помог 🙂"
MSG_FEEDBACK_UNHELPFUL = "😔 Попробуйте отправить новость заново для нового анализа."
MSG_CLARIFY_PROMPT = "🧠 Добавляю информацию..."
MSG_CLARIFY_NOT_FOUND = "❌ Не найден последний вопрос"

# ============================================================================
# ERROR MESSAGES (v0.25.0)
# ============================================================================
MSG_ERROR_BANNED = "⛔ <b>Вы заблокированы</b>\n\nПричина: <i>{reason}</i>"
MSG_ERROR_LIMIT_EXCEEDED = "⚠️ Вы достигли лимита запросов на сегодня"
MSG_ERROR_FLOOD_CONTROL = "🚫 Пожалуйста, подождите {seconds}с перед следующим запросом"
MSG_ERROR_TEXT_TOO_LONG = "📏 Текст слишком длинный. Максимум: {max_length} символов"


def _utf16_length(text: str) -> int:
    """Return the number of UTF-16 code units."""
    return len(text.encode("utf-16-le")) // 2


def split_message(message: str, chunk_size: int = 4090) -> list:
    """
    Split Telegram messages by UTF-16 length while preserving HTML markup.

    Open HTML tags are closed at the end of each chunk and reopened
    at the beginning of the next one.
    """
    from html import unescape
    from html.parser import HTMLParser

    if not isinstance(message, str):
        raise TypeError("message must be str")
    if chunk_size < 1:
        raise ValueError("chunk_size must be positive")
    if not message:
        return [""]

    class Tokenizer(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=False)
            self.tokens = []

        def handle_starttag(self, tag, attrs):
            self.tokens.append(("start", tag, self.get_starttag_text()))

        def handle_startendtag(self, tag, attrs):
            self.tokens.append(("single", tag, self.get_starttag_text()))

        def handle_endtag(self, tag):
            self.tokens.append(("end", tag, f"</{tag}>"))

        def handle_data(self, data):
            self.tokens.append(("data", "", data))

        def handle_entityref(self, name):
            raw = f"&{name};"
            self.tokens.append(("entity", "", raw))

        def handle_charref(self, name):
            raw = f"&#{name};"
            self.tokens.append(("entity", "", raw))

        def handle_comment(self, data):
            self.tokens.append(("raw", "", f"<!--{data}-->"))

    parser = Tokenizer()
    parser.feed(message)
    parser.close()

    void_tags = {"br"}
    chunks = []
    current = ""
    current_units = 0
    stack = []

    def opening_markup():
        return "".join(markup for _, markup in stack)

    def closing_markup():
        return "".join(f"</{tag}>" for tag, _ in reversed(stack))

    def flush():
        nonlocal current, current_units
        if current_units:
            chunks.append(current + closing_markup())
            current = opening_markup()
            current_units = 0

    def append_visible(raw, visible):
        nonlocal current, current_units

        units = _utf16_length(visible)
        if units > chunk_size:
            raise ValueError("A single HTML entity exceeds chunk_size")

        if current_units + units > chunk_size:
            flush()

        current += raw
        current_units += units

    for kind, tag, value in parser.tokens:
        if kind == "start":
            current += value
            if tag not in void_tags:
                stack.append((tag, value))

        elif kind == "single":
            current += value

        elif kind == "end":
            if not stack or stack[-1][0] != tag:
                raise ValueError(f"Unbalanced HTML closing tag: {tag}")
            current += value
            stack.pop()

        elif kind == "data":
            for char in value:
                append_visible(char, char)

        elif kind == "entity":
            append_visible(value, unescape(value))

        else:
            current += value

    if current_units or current:
        chunks.append(current + closing_markup())

    return chunks
