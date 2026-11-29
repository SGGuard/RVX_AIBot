from datetime import datetime, timedelta

from admin_dashboard import AdminDashboard
from event_tracker import Analytics, Event, EventTracker, EventType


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

    assert tracker.track(
        _event(EventType.USER_ANALYZE, 10, now - timedelta(minutes=2))
    )
    assert tracker.track(
        _event(EventType.USER_START, 10, now - timedelta(minutes=3))
    )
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
    tracker.track(_event(EventType.AI_REQUEST, 2, now, {"duration": 2.0}))
    tracker.track(_event(EventType.AI_SUCCESS, 1, now, {"duration": 1.0}))
    tracker.track(_event(EventType.AI_ERROR, 2, now, {"duration": 2.0}))

    metrics = Analytics(tracker).get_ai_performance(hours=1)

    assert metrics["total_requests"] == 2
    assert metrics["successes"] == 1
    assert metrics["errors"] == 1
    assert metrics["success_rate"] == 50.0
    assert metrics["avg_duration"] == 1.5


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
        "retention_24h": 66.67,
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
