import asyncio
import time

import pytest

import ai_event_tracking
import embedded_news_analyzer
import teacher
from event_tracker import EventTracker


@pytest.fixture
def event_store(tmp_path, monkeypatch):
    tracker = EventTracker(str(tmp_path / "ai-events.sqlite3"))
    monkeypatch.setattr("event_tracker.get_tracker", lambda: tracker)
    return tracker


def _event_types(tracker):
    return [event["event_type"] for event in tracker.get_events(hours=24, limit=100)]


def test_record_ai_lifecycle_writes_one_request_and_one_outcome(event_store):
    ai_event_tracking.record_ai_lifecycle(123, time.time() - 1, "success", "groq")

    events = event_store.get_events(hours=24, limit=100)
    assert sorted(event["event_type"] for event in events) == [
        "ai_request",
        "ai_success",
    ]
    request = next(event for event in events if event["event_type"] == "ai_request")
    assert request["user_id"] == 123
    assert '"provider": "groq"' in request["data"]
    assert "duration" in request["data"]


def test_record_ai_lifecycle_is_best_effort(monkeypatch):
    def fail_tracker():
        raise RuntimeError("analytics database unavailable")

    monkeypatch.setattr("event_tracker.get_tracker", fail_tracker)
    ai_event_tracking.record_ai_lifecycle(123, time.time() - 1, "error", "none")


def test_teaching_fallback_chain_records_one_logical_ai_request(
    event_store, monkeypatch
):
    import embedded_teacher

    monkeypatch.setattr(
        embedded_teacher,
        "get_difficulties_for_topic",
        lambda topic: [],
    )
    monkeypatch.setattr(
        teacher,
        "teach_lesson_via_groq",
        lambda topic, difficulty: _async_result(
            {"lesson_title": "Test lesson", "ai_provider": "groq"}
        ),
    )

    result = asyncio.run(teacher.teach_lesson("crypto_basics", user_id=456))

    assert result["lesson_title"] == "Test lesson"
    assert sorted(_event_types(event_store)) == ["ai_request", "ai_success"]
    event = event_store.get_events(hours=24, limit=100)[0]
    assert event["user_id"] == 456


def test_teaching_gemini_fallback_is_not_counted_as_ai_success(
    event_store, monkeypatch
):
    import embedded_teacher

    monkeypatch.setattr(
        embedded_teacher,
        "get_difficulties_for_topic",
        lambda topic: [],
    )
    monkeypatch.setattr(
        teacher,
        "teach_lesson_via_groq",
        lambda *args: _async_result(None),
    )
    monkeypatch.setattr(
        teacher,
        "teach_lesson_via_mistral",
        lambda *args: _async_result(None),
    )
    monkeypatch.setattr(
        teacher,
        "teach_lesson_via_deepseek",
        lambda *args: _async_result(None),
    )
    monkeypatch.setattr(
        teacher,
        "teach_lesson_via_gemini_direct",
        lambda *args: _async_result(
            {"lesson_title": "Embedded fallback", "is_fallback": True}
        ),
    )
    monkeypatch.setattr(
        teacher,
        "_get_fallback_lesson",
        lambda *args: {"lesson_title": "Embedded fallback", "is_fallback": True},
    )

    result = asyncio.run(teacher.teach_lesson("crypto_basics", user_id=457))

    assert result["is_fallback"] is True
    assert sorted(_event_types(event_store)) == ["ai_error", "ai_request"]


def test_teaching_unexpected_provider_exception_records_error(
    event_store, monkeypatch
):
    import embedded_teacher

    monkeypatch.setattr(
        embedded_teacher,
        "get_difficulties_for_topic",
        lambda topic: [],
    )

    async def fail_provider(*args):
        raise RuntimeError("unexpected provider failure")

    monkeypatch.setattr(teacher, "teach_lesson_via_groq", fail_provider)
    monkeypatch.setattr(
        teacher,
        "_get_fallback_lesson",
        lambda *args: {"lesson_title": "Embedded fallback", "is_fallback": True},
    )

    result = asyncio.run(teacher.teach_lesson("crypto_basics", user_id=458))

    assert result["is_fallback"] is True
    assert sorted(_event_types(event_store)) == ["ai_error", "ai_request"]


def _async_result(value):
    async def result():
        return value

    return result()


def test_embedded_news_analyzer_records_one_request_across_provider_chain(
    event_store, monkeypatch
):
    async def fake_groq(text, language="ru"):
        return {
            "summary_text": (
                "A sufficiently detailed test summary about the cryptocurrency news "
                "and its market implications."
            ),
            "impact_points": ["Market impact"],
        }

    monkeypatch.setattr(embedded_news_analyzer, "analyze_with_groq", fake_groq)

    result = asyncio.run(
        embedded_news_analyzer.analyze_news(
            "Bitcoin market news for testing", user_id=789
        )
    )

    assert result["provider"] == "groq"
    assert sorted(_event_types(event_store)) == ["ai_request", "ai_success"]
    events = event_store.get_events(hours=24, limit=100)
    assert {event["user_id"] for event in events} == {789}
