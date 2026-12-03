from unittest.mock import Mock

import prometheus_metrics


def test_http_metrics_record_status_latency_and_failure_categories(monkeypatch):
    http_requests = Mock()
    http_duration = Mock()
    service_unavailable = Mock()
    redis_errors = Mock()
    http_errors = Mock()
    operations = Mock()
    monkeypatch.setattr(prometheus_metrics, "HTTP_REQUESTS", http_requests)
    monkeypatch.setattr(prometheus_metrics, "HTTP_REQUEST_DURATION", http_duration)
    monkeypatch.setattr(
        prometheus_metrics,
        "HTTP_SERVICE_UNAVAILABLE",
        service_unavailable,
    )
    monkeypatch.setattr(prometheus_metrics, "HTTP_REDIS_ERRORS", redis_errors)
    monkeypatch.setattr(prometheus_metrics, "HTTP_ERRORS", http_errors)
    monkeypatch.setattr(prometheus_metrics, "HTTP_OPERATIONS", operations)

    prometheus_metrics.record_http_request(
        method="GET",
        route="/get_drops",
        status_code=503,
        duration_seconds=0.25,
        error_category="redis_outage",
    )

    http_requests.labels.assert_called_once_with(
        method="GET",
        route="/get_drops",
        status_code="503",
    )
    http_requests.labels.return_value.inc.assert_called_once_with()
    http_duration.labels.assert_called_once_with(method="GET", route="/get_drops")
    http_duration.labels.return_value.observe.assert_called_once_with(0.25)
    service_unavailable.labels.assert_called_once_with(route="/get_drops")
    redis_errors.labels.assert_called_once_with(route="/get_drops")
    http_errors.labels.assert_called_once_with(
        route="/get_drops",
        error_category="redis_outage",
    )
    operations.labels.assert_called_once_with(
        route="/get_drops",
        outcome="failure",
    )


def test_ai_provider_outcome_records_low_cardinality_metrics(monkeypatch):
    outcome = Mock()
    monkeypatch.setattr(prometheus_metrics, "AI_PROVIDER_OUTCOME", outcome)
    monkeypatch.setattr(
        prometheus_metrics,
        "PROVIDER_LATENCY",
        Mock(),
    )

    prometheus_metrics.record_ai_provider_outcome(
        provider="groq",
        outcome="timeout",
        latency_seconds=1.25,
    )

    outcome.labels.assert_called_once_with(
        provider="groq",
        outcome="timeout",
    )
    outcome.labels.return_value.inc.assert_called_once_with()


def test_ai_fallback_records_bounded_reason(monkeypatch):
    fallback = Mock()
    monkeypatch.setattr(prometheus_metrics, "AI_FALLBACK", fallback)

    prometheus_metrics.record_ai_fallback(
        "groq", "mistral", "provider_unavailable"
    )

    fallback.labels.assert_called_once_with(
        from_provider="groq",
        to_provider="mistral",
        reason="provider_unavailable",
    )
    fallback.labels.return_value.inc.assert_called_once_with()


def test_ai_fallback_normalizes_unknown_reason_without_dynamic_label(monkeypatch):
    fallback = Mock()
    monkeypatch.setattr(prometheus_metrics, "AI_FALLBACK", fallback)

    prometheus_metrics.record_ai_fallback(
        "groq", "mistral", "exception text containing a request id"
    )

    fallback.labels.assert_called_once_with(
        from_provider="groq",
        to_provider="mistral",
        reason="provider_error",
    )


def test_ai_fallback_accepts_all_bounded_reasons(monkeypatch):
    fallback = Mock()
    monkeypatch.setattr(prometheus_metrics, "AI_FALLBACK", fallback)
    reasons = (
        "provider_unavailable", "timeout", "rate_limit", "provider_error",
        "circuit_open", "budget_rejected", "cancelled", "deadline_exceeded",
    )

    for reason in reasons:
        prometheus_metrics.record_ai_fallback("ollama", "groq", reason)

    observed = [call.kwargs["reason"] for call in fallback.labels.call_args_list]
    assert observed == list(reasons)


def test_ai_operation_metrics_and_rejections(monkeypatch):
    operation_outcome = Mock()
    operation_duration = Mock()
    avoided = Mock()
    deadline = Mock()
    limiter = Mock()
    monkeypatch.setattr(prometheus_metrics, "AI_OPERATION_OUTCOME", operation_outcome)
    monkeypatch.setattr(prometheus_metrics, "AI_OPERATION_DURATION", operation_duration)
    monkeypatch.setattr(prometheus_metrics, "AI_PROVIDER_CALLS_AVOIDED", avoided)
    monkeypatch.setattr(prometheus_metrics, "AI_DEADLINE_EXPIRATION", deadline)
    monkeypatch.setattr(prometheus_metrics, "AI_LIMITER_REJECTION", limiter)

    prometheus_metrics.record_ai_operation("explain_news", "success", 0.75)
    prometheus_metrics.record_ai_provider_calls_avoided("explain_news", "cache")
    prometheus_metrics.record_ai_deadline_expiration("explain_news")
    prometheus_metrics.record_ai_limiter_rejection("analyze_image")

    operation_outcome.labels.assert_called_once_with(
        operation="explain_news",
        outcome="success",
    )
    avoided.labels.assert_called_once_with(
        operation="explain_news",
        mechanism="cache",
    )
    deadline.labels.assert_called_once_with(operation="explain_news")
    limiter.labels.assert_called_once_with(operation="analyze_image")
