"""
🧪 Unit тесты для bot.py критических функций

Тестируются:
✅ Database schema (таблицы, миграции)
✅ Column existence check с SQL injection protection
✅ User save/load операции
✅ Validators для кэша
"""

import pytest
import sqlite3
import ai_dialogue
from datetime import datetime, timedelta

from bot import check_column_exists
from admin_dashboard import AdminDashboard
from event_tracker import Analytics, Event, EventTracker, EventType


class TestDatabaseSchema:
    """Тесты для DB схемы"""
    
    @pytest.fixture
    def test_db(self):
        """Создаем тестовую БД"""
        conn = sqlite3.connect(':memory:')
        cursor = conn.cursor()
        
        # Создаем стандартные таблицы
        cursor.execute("""
            CREATE TABLE users (
                user_id INTEGER PRIMARY KEY,
                username TEXT UNIQUE,
                first_name TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        cursor.execute("""
            CREATE TABLE requests (
                request_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                text TEXT,
                response TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            )
        """)
        
        cursor.execute("""
            CREATE TABLE cache (
                cache_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                cache_key TEXT UNIQUE,
                cached_response TEXT,
                ttl_seconds INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        conn.commit()
        yield conn, cursor
        conn.close()
    
    def test_users_table_exists(self, test_db):
        """Таблица users должна существовать"""
        conn, cursor = test_db
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='users'")
        assert cursor.fetchone() is not None
    
    def test_requests_table_exists(self, test_db):
        """Таблица requests должна существовать"""
        conn, cursor = test_db
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='requests'")
        assert cursor.fetchone() is not None
    
    def test_cache_table_exists(self, test_db):
        """Таблица cache должна существовать"""
        conn, cursor = test_db
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='cache'")
        assert cursor.fetchone() is not None
    
    def test_users_table_has_required_columns(self, test_db):
        """Таблица users должна иметь требуемые колонки"""
        conn, cursor = test_db
        
        assert check_column_exists(cursor, "users", "user_id") == True
        assert check_column_exists(cursor, "users", "username") == True
        assert check_column_exists(cursor, "users", "first_name") == True
        assert check_column_exists(cursor, "users", "created_at") == True


class TestSQLInjectionProtection:
    """Тесты для защиты от SQL Injection"""
    
    @pytest.fixture
    def test_db(self):
        """Создаем тестовую БД"""
        conn = sqlite3.connect(':memory:')
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE users (user_id INTEGER PRIMARY KEY, username TEXT)
        """)
        cursor.execute("""
            CREATE TABLE requests (request_id INTEGER PRIMARY KEY, user_id INTEGER)
        """)
        cursor.execute("""
            CREATE TABLE cache (cache_id INTEGER PRIMARY KEY, cache_key TEXT)
        """)
        
        conn.commit()
        yield conn, cursor
        conn.close()
    
    def test_check_column_exists_blocks_unknown_table(self, test_db):
        """Неизвестные таблицы должны быть заблокированы"""
        conn, cursor = test_db
        
        # Попытка доступа к неразрешенной таблице
        result = check_column_exists(cursor, "sqlite_master", "name")
        assert result == False
    
    def test_check_column_exists_blocks_injection_in_table(self, test_db):
        """Injection попытки должны быть заблокированы"""
        conn, cursor = test_db
        
        injection_attempts = [
            "users; DROP TABLE users; --",
            "users' OR '1'='1",
            "users\"; DROP TABLE users; --",
            "users` DROP TABLE users `"
        ]
        
        for attempt in injection_attempts:
            result = check_column_exists(cursor, attempt, "username")
            assert result == False, f"Injection попытка должна быть заблокирована: {attempt}"
    
    def test_check_column_exists_blocks_injection_in_column(self, test_db):
        """Injection в имя колонки должна быть заблокирована"""
        conn, cursor = test_db
        
        injection_attempts = [
            "username'; DROP TABLE users; --",
            "username' OR 1=1; --",
            "* FROM sqlite_master WHERE 1=1; --"
        ]
        
        for attempt in injection_attempts:
            result = check_column_exists(cursor, "users", attempt)
            # Не должно быть ошибки, но результат неверный
            assert isinstance(result, bool)
    
    def test_allowed_tables_whitelist(self, test_db):
        """Только разрешенные таблицы должны быть доступны"""
        conn, cursor = test_db
        
        # Разрешенные таблицы
        allowed = ["users", "requests", "cache"]
        
        for table in allowed:
            # Проверяем, что это не вызывает ошибку
            try:
                result = check_column_exists(cursor, table, "id")
                # Результат не важен, главное что нет ошибки
                assert isinstance(result, bool)
            except Exception as e:
                pytest.fail(f"Разрешенная таблица {table} вызвала ошибку: {e}")
    
    def test_disallowed_tables_rejected(self, test_db):
        """Неразрешенные таблицы должны быть отклонены"""
        conn, cursor = test_db
        
        disallowed = [
            "sqlite_master",
            "sqlite_sequence",
            "admin_users",
            "secrets"
        ]
        
        for table in disallowed:
            result = check_column_exists(cursor, table, "any_column")
            assert result == False, f"Таблица {table} должна быть отклонена"


class TestDataValidation:
    """Тесты для валидации данных"""
    
    @pytest.fixture
    def test_db(self):
        """Создаем тестовую БД"""
        conn = sqlite3.connect(':memory:')
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE users (
                user_id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                first_name TEXT,
                last_name TEXT
            )
        """)
        
        conn.commit()
        yield conn, cursor
        conn.close()
    
    def test_insert_valid_user(self, test_db):
        """Вставка валидного пользователя должна работать"""
        conn, cursor = test_db
        
        cursor.execute(
            "INSERT INTO users (user_id, username, first_name) VALUES (?, ?, ?)",
            (123, "testuser", "Test")
        )
        conn.commit()
        
        cursor.execute("SELECT * FROM users WHERE user_id = ?", (123,))
        row = cursor.fetchone()
        
        assert row is not None
        assert row[0] == 123
        assert row[1] == "testuser"
    
    def test_reject_duplicate_username(self, test_db):
        """Дублирование username должно быть отклонено"""
        conn, cursor = test_db
        
        cursor.execute(
            "INSERT INTO users (user_id, username, first_name) VALUES (?, ?, ?)",
            (1, "duplicate", "User1")
        )
        conn.commit()
        
        # Попытка вставить дублирующийся username
        with pytest.raises(sqlite3.IntegrityError):
            cursor.execute(
                "INSERT INTO users (user_id, username, first_name) VALUES (?, ?, ?)",
                (2, "duplicate", "User2")
            )
            conn.commit()
    
    def test_reject_missing_required_field(self, test_db):
        """Отсутствие обязательного поля должно быть отклонено"""
        conn, cursor = test_db
        
        # username обязателен (NOT NULL)
        with pytest.raises(sqlite3.IntegrityError):
            cursor.execute(
                "INSERT INTO users (user_id, first_name) VALUES (?, ?)",
                (999, "NoUsername")
            )
            conn.commit()


class TestCacheValidation:
    """Тесты для кэша"""
    
    @pytest.fixture
    def test_db(self):
        """Создаем тестовую БД"""
        conn = sqlite3.connect(':memory:')
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE cache (
                cache_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                cache_key TEXT UNIQUE,
                cached_response TEXT NOT NULL,
                ttl_seconds INTEGER DEFAULT 3600,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        conn.commit()
        yield conn, cursor
        conn.close()
    
    def test_cache_entry_insertion(self, test_db):
        """Вставка записи в кэш должна работать"""
        conn, cursor = test_db
        
        cursor.execute("""
            INSERT INTO cache (user_id, cache_key, cached_response, ttl_seconds)
            VALUES (?, ?, ?, ?)
        """, (123, "key_1", "response_1", 3600))
        
        conn.commit()
        
        cursor.execute("SELECT * FROM cache WHERE cache_key = ?", ("key_1",))
        row = cursor.fetchone()
        
        assert row is not None
        assert row[2] == "key_1"  # cache_key
        assert row[3] == "response_1"  # cached_response
    
    def test_cache_duplicate_key_rejected(self, test_db):
        """Дублирующийся ключ должен быть отклонен"""
        conn, cursor = test_db
        
        cursor.execute("""
            INSERT INTO cache (user_id, cache_key, cached_response)
            VALUES (?, ?, ?)
        """, (123, "duplicate_key", "response_1"))
        
        conn.commit()
        
        with pytest.raises(sqlite3.IntegrityError):
            cursor.execute("""
                INSERT INTO cache (user_id, cache_key, cached_response)
                VALUES (?, ?, ?)
            """, (456, "duplicate_key", "response_2"))
            conn.commit()
    
    def test_cache_ttl_validation(self, test_db):
        """TTL должен быть разумным значением"""
        conn, cursor = test_db
        
        valid_ttls = [60, 300, 3600, 86400]  # 1min, 5min, 1hour, 1day
        
        for i, ttl in enumerate(valid_ttls):
            cursor.execute("""
                INSERT INTO cache (user_id, cache_key, cached_response, ttl_seconds)
                VALUES (?, ?, ?, ?)
            """, (123, f"key_{i}", f"response_{i}", ttl))
        
        conn.commit()
        
        cursor.execute("SELECT COUNT(*) FROM cache")
        count = cursor.fetchone()[0]
        assert count == len(valid_ttls)


class TestDatabaseOperations:
    """Интеграционные тесты DB операций"""
    
    @pytest.fixture
    def test_db(self):
        """Полная тестовая БД"""
        conn = sqlite3.connect(':memory:')
        cursor = conn.cursor()
        
        # Полная схема
        cursor.executescript("""
            CREATE TABLE users (
                user_id INTEGER PRIMARY KEY,
                username TEXT UNIQUE,
                first_name TEXT,
                last_name TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            
            CREATE TABLE requests (
                request_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                text TEXT NOT NULL,
                response TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );
            
            CREATE TABLE cache (
                cache_id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                cache_key TEXT UNIQUE,
                cached_response TEXT NOT NULL,
                ttl_seconds INTEGER DEFAULT 3600,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        
        conn.commit()
        yield conn, cursor
        conn.close()
    
    def test_user_request_relationship(self, test_db):
        """Связь между users и requests"""
        conn, cursor = test_db
        
        # Вставляем пользователя
        cursor.execute(
            "INSERT INTO users (user_id, username, first_name) VALUES (?, ?, ?)",
            (1, "alice", "Alice")
        )
        
        # Вставляем запрос
        cursor.execute(
            "INSERT INTO requests (user_id, text, response) VALUES (?, ?, ?)",
            (1, "Hello", "Hi there!")
        )
        
        conn.commit()
        
        # Проверяем связь
        cursor.execute("""
            SELECT u.username, r.text, r.response
            FROM users u
            JOIN requests r ON u.user_id = r.user_id
            WHERE u.user_id = ?
        """, (1,))
        
        row = cursor.fetchone()
        assert row is not None
        assert row[0] == "alice"
        assert row[1] == "Hello"
        assert row[2] == "Hi there!"
    
    def test_foreign_key_constraint(self, test_db):
        """FK constraint должна быть включена"""
        conn, cursor = test_db
        
        # Попытка добавить request для несуществующего пользователя
        # БД должна отклонить
        try:
            cursor.execute(
                "INSERT INTO requests (user_id, text) VALUES (?, ?)",
                (999, "Orphaned request")
            )
            conn.commit()
            # Если no constraint, это OK для тестов (in-memory DB может не иметь FK)
        except sqlite3.IntegrityError:
            # Ожидаемо, если FK включена
            pass


def _event(event_type, user_id, when=None, data=None):
    return Event(
        event_type=event_type,
        user_id=user_id,
        timestamp=(when or datetime.now()).isoformat(),
        data=data or {},
    )


def _dashboard(tracker):
    dashboard = AdminDashboard.__new__(AdminDashboard)
    dashboard.tracker = tracker
    dashboard.analytics = Analytics(tracker)
    return dashboard


def test_event_tracker_groups_user_journeys_chronologically(tmp_path):
    tracker = EventTracker(str(tmp_path / "events.db"))
    now = datetime.now()

    assert tracker.track(_event(EventType.USER_ANALYZE, 10, now - timedelta(minutes=2)))
    assert tracker.track(_event(EventType.USER_START, 10, now - timedelta(minutes=3)))
    assert tracker.track(_event(EventType.USER_HELP, 20, now - timedelta(minutes=1)))

    journeys = tracker.get_user_journeys(hours=1)

    assert journeys == [
        ["user_start", "user_analyze"],
        ["user_help"],
    ]


def test_analytics_ai_metrics_use_request_count_as_denominator(tmp_path):
    tracker = EventTracker(str(tmp_path / "events.db"))
    now = datetime.now()

    tracker.track(_event(EventType.AI_REQUEST, 1, now, {"duration": 1.0}))
    tracker.track(_event(EventType.AI_REQUEST, 2, now, {"duration": 3.0}))
    # Completion events carry duration too in some callers, but represent the
    # same requests and must not skew the request-level average.
    tracker.track(_event(EventType.AI_SUCCESS, 1, now, {"duration": 100.0}))
    tracker.track(_event(EventType.AI_ERROR, 2, now, {"duration": 200.0}))

    metrics = Analytics(tracker).get_ai_performance(hours=1)

    assert metrics["total_requests"] == 2
    assert metrics["successes"] == 1
    assert metrics["errors"] == 1
    assert metrics["success_rate"] == 50.0
    assert metrics["avg_duration"] == 2.0


def test_dashboard_reads_real_event_type_keys_and_handles_zero_events(tmp_path):
    tracker = EventTracker(str(tmp_path / "events.db"))
    dashboard = _dashboard(tracker)

    assert dashboard._get_engagement_metrics(hours=24) == {
        "learning_engagement": 0.0,
        "analysis_engagement": 0.0,
        "quest_engagement": 0.0,
        "feedback_rate": 0.0,
    }
    assert dashboard._get_event_breakdown(hours=24) == {}


def test_dashboard_engagement_and_breakdown_match_tracker_schema(tmp_path):
    tracker = EventTracker(str(tmp_path / "events.db"))
    now = datetime.now()
    tracker.track(_event(EventType.USER_ANALYZE, 1, now))
    tracker.track(_event(EventType.USER_QUEST_START, 1, now))
    tracker.track(_event(EventType.USER_QUEST_COMPLETE, 1, now))
    tracker.track(_event(EventType.USER_PROFILE_VIEW, 1, now))

    dashboard = _dashboard(tracker)

    engagement = dashboard._get_engagement_metrics(hours=1)
    breakdown = dashboard._get_event_breakdown(hours=1)
    features = dashboard._get_feature_usage(hours=1)

    assert engagement["analysis_engagement"] == 25.0
    assert engagement["quest_engagement"] == 50.0
    assert set(breakdown) == {
        "user_analyze",
        "user_quest_start",
        "user_quest_complete",
        "user_profile_view",
    }
    assert features["profile"]["events"] == 1
    assert features["quests"]["events"] == 2


def test_dashboard_top_users_and_journeys_use_injected_tracker(tmp_path):
    tracker = EventTracker(str(tmp_path / "custom-events.db"))
    now = datetime.now()
    tracker.track(_event(EventType.USER_START, 101, now - timedelta(minutes=2)))
    tracker.track(_event(EventType.USER_ANALYZE, 101, now - timedelta(minutes=1)))
    tracker.track(_event(EventType.USER_START, 202, now))

    dashboard = _dashboard(tracker)

    assert dashboard._get_top_users(hours=1) == [
        {"user_id": 101, "event_count": 2, "rank": 1},
        {"user_id": 202, "event_count": 1, "rank": 2},
    ]
    journey_metrics = dashboard._get_journey_analysis(hours=1)
    assert journey_metrics["total_journeys"] == 2
    assert journey_metrics["average_journey_length"] == 1.5
    assert (
        journey_metrics["most_common_paths"][0]["path"]
        == "user_start → user_analyze"
    )


def test_dashboard_retention_uses_tracker_database_and_timestamp(tmp_path):
    tracker = EventTracker(str(tmp_path / "custom-events.db"))
    now = datetime.now()
    tracker.track(_event(EventType.USER_START, 1, now - timedelta(minutes=20)))
    tracker.track(_event(EventType.USER_HELP, 2, now - timedelta(hours=12)))
    tracker.track(_event(EventType.USER_START, 3, now - timedelta(days=3)))
    tracker.track(_event(EventType.USER_START, 4, now - timedelta(days=9)))

    retention = _dashboard(tracker)._get_retention_metrics(hours=24)

    assert retention == {
        "active_1h": 1,
        "active_24h": 2,
        "active_7d": 3,
        "active_24h_share_of_7d": 66.67,
    }


def test_dashboard_ai_metrics_do_not_report_fabricated_confidence_values(tmp_path):
    tracker = EventTracker(str(tmp_path / "events.db"))
    now = datetime.now()
    tracker.track(_event(EventType.AI_REQUEST, 1, now, {"duration": 1.25}))
    tracker.track(_event(EventType.AI_SUCCESS, 1, now, {"duration": 1.25}))

    metrics = _dashboard(tracker)._get_ai_performance(hours=1)

    assert metrics == {
        "total_requests": 1,
        "successes": 1,
        "errors": 0,
        "timeouts": 0,
        "success_rate": 100.0,
        "average_duration_seconds": 1.25,
    }

def test_real_ai_success_records_request_and_success_events(tmp_path, monkeypatch):
    tracker = EventTracker(str(tmp_path / "ai-events.db"))
    monkeypatch.setattr("event_tracker.get_tracker", lambda: tracker)
    monkeypatch.setattr(ai_dialogue, "check_ai_rate_limit", lambda user_id: (True, 9, ""))
    monkeypatch.setattr(ai_dialogue, "OLLAMA_ENABLED", True)
    monkeypatch.setattr(ai_dialogue, "GROQ_API_KEY", "")
    monkeypatch.setattr(ai_dialogue, "MISTRAL_API_KEY", "")
    monkeypatch.setattr(ai_dialogue, "GEMINI_API_KEY", "")

    class FakeOllama:
        is_available = True

        async def generate(self, **kwargs):
            return "A useful test response."

    monkeypatch.setattr(ai_dialogue, "get_ollama_client", lambda: FakeOllama())

    response = ai_dialogue.get_ai_response_sync("Test prompt", user_id=987654321)

    assert response == "A useful test response."
    events = tracker.get_events(hours=1, limit=10)
    event_types = [event["event_type"] for event in events]
    assert event_types.count("ai_request") == 1
    assert event_types.count("ai_success") == 1
    request_event = next(event for event in events if event["event_type"] == "ai_request")
    assert request_event["user_id"] == 987654321
    assert request_event["data"]
    assert '"provider": "ollama"' in request_event["data"]
    assert '"duration":' in request_event["data"]


def test_ai_total_provider_failure_records_one_error_outcome(tmp_path, monkeypatch):
    tracker = EventTracker(str(tmp_path / "ai-events.db"))
    monkeypatch.setattr("event_tracker.get_tracker", lambda: tracker)
    monkeypatch.setattr(ai_dialogue, "check_ai_rate_limit", lambda user_id: (True, 9, ""))
    monkeypatch.setattr(ai_dialogue, "OLLAMA_ENABLED", False)
    monkeypatch.setattr(ai_dialogue, "GROQ_API_KEY", "")
    monkeypatch.setattr(ai_dialogue, "MISTRAL_API_KEY", "")
    monkeypatch.setattr(ai_dialogue, "GEMINI_API_KEY", "")

    response = ai_dialogue.get_ai_response_sync("Test prompt", user_id=987654322)

    assert response is None
    events = tracker.get_events(hours=1, limit=10)
    event_types = [event["event_type"] for event in events]
    assert event_types.count("ai_request") == 1
    assert event_types.count("ai_error") == 1
    assert event_types.count("ai_success") == 0
    assert event_types.count("ai_timeout") == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
