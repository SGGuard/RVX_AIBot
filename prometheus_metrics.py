"""
Prometheus metrics collection and monitoring for RVX Backend.

Provides:
- Request counters (total, success, errors, rate-limited, fallback)
- Response time histograms
- Cache hit ratio
- AI provider availability tracking
- Rate limiter statistics
- Error tracking by type

Integration:
    from prometheus_metrics import (
        REQUEST_COUNTER, RESPONSE_TIME, CACHE_HIT_RATIO,
        record_request, record_error, record_cache_hit
    )
    
Usage:
    # Record metrics
    record_request(provider="gemini", success=True, time_ms=150)
    record_error(provider="deepseek", error_type="timeout")
    record_cache_hit(cache_type="response")
"""

from prometheus_client import Counter, Histogram, Gauge, Enum
import time
from typing import Optional, Dict, Any


# ============================================================================
# PROMETHEUS METRICS DEFINITIONS
# ============================================================================

# Request counters
REQUEST_COUNTER = Counter(
    'rvx_requests_total',
    'Total API requests',
    ['endpoint', 'method', 'status']
)

REQUEST_SUCCESS = Counter(
    'rvx_requests_success_total',
    'Successful API requests',
    ['endpoint', 'provider']
)

REQUEST_ERRORS = Counter(
    'rvx_requests_errors_total',
    'Failed API requests',
    ['endpoint', 'error_type']
)

REQUEST_RATE_LIMITED = Counter(
    'rvx_requests_rate_limited_total',
    'Rate-limited requests',
    ['endpoint']
)

REQUEST_FALLBACK = Counter(
    'rvx_requests_fallback_total',
    'Requests using fallback analysis',
    ['endpoint', 'fallback_reason']
)

# HTTP-level metrics are separate from the existing endpoint/provider metrics.
HTTP_REQUESTS = Counter(
    'rvx_http_requests_total',
    'Total HTTP requests by method, route and status code',
    ['method', 'route', 'status_code']
)

HTTP_REQUEST_DURATION = Histogram(
    'rvx_http_request_duration_seconds',
    'HTTP request duration in seconds',
    ['method', 'route'],
)

HTTP_RATE_LIMITED = Counter(
    'rvx_http_rate_limited_total',
    'HTTP requests rejected by rate limiting',
    ['route'],
)

HTTP_SERVICE_UNAVAILABLE = Counter(
    'rvx_http_service_unavailable_total',
    'HTTP requests responded to with status 503',
    ['route'],
)

HTTP_REDIS_ERRORS = Counter(
    'rvx_http_redis_errors_total',
    'HTTP requests rejected due to a Redis rate limiter outage',
    ['route'],
)

HTTP_OPERATIONS = Counter(
    'rvx_http_operations_total',
    'HTTP operations by route and outcome',
    ['route', 'outcome'],
)

HTTP_ERRORS = Counter(
    'rvx_http_errors_total',
    'HTTP errors by route and category',
    ['route', 'error_category'],
)

# Response time metrics
RESPONSE_TIME = Histogram(
    'rvx_response_time_ms',
    'API response time in milliseconds',
    ['endpoint'],
    buckets=[50, 100, 200, 500, 1000, 2000, 5000, 10000]  # milliseconds
)

# Cache metrics
CACHE_HIT_RATIO = Counter(
    'rvx_cache_hits_total',
    'Cache hits by type',
    ['cache_type']  # response, subscription, etc
)

CACHE_MISS_RATIO = Counter(
    'rvx_cache_misses_total',
    'Cache misses by type',
    ['cache_type']
)

CACHE_SIZE = Gauge(
    'rvx_cache_size_bytes',
    'Current cache size in bytes',
    ['cache_type']
)

# AI provider metrics
PROVIDER_AVAILABILITY = Gauge(
    'rvx_provider_available',
    'AI provider availability (1=available, 0=down)',
    ['provider']  # gemini, deepseek, ollama
)

PROVIDER_LATENCY = Histogram(
    'rvx_provider_latency_ms',
    'Provider response latency in ms',
    ['provider'],
    buckets=[50, 100, 200, 500, 1000, 2000, 5000]
)

AI_CALLS = Counter(
    'rvx_ai_calls_total',
    'AI provider calls by provider, operation and outcome',
    ['provider', 'operation', 'outcome'],
)

AI_USAGE_TOKENS = Counter(
    'rvx_ai_usage_tokens_total',
    'Provider-reported AI tokens',
    ['provider', 'operation', 'token_type'],
)

AI_USAGE_UNAVAILABLE = Counter(
    'rvx_ai_usage_unavailable_total',
    'AI calls whose provider usage metadata is unavailable',
    ['provider', 'operation'],
)

AI_BUDGET_REJECTED = Counter(
    'rvx_ai_budget_rejected_total',
    'AI calls rejected before provider dispatch',
    ['provider', 'reason'],
)

AI_FALLBACK = Counter(
    'rvx_ai_fallback_total',
    'AI fallback attempts',
    ['from_provider', 'to_provider', 'reason'],
)

CACHE_OPERATION = Counter(
    'rvx_ai_cache_operations_total',
    'AI response cache operations',
    ['operation', 'result'],
)

CACHE_LATENCY = Histogram(
    'rvx_ai_cache_latency_seconds',
    'AI response cache lookup and write latency',
    ['operation'],
    buckets=[0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0],
)

DEDUPLICATION_OPERATION = Counter(
    'rvx_ai_deduplication_operations_total',
    'AI deduplication leader and waiter outcomes',
    ['result'],
)

AI_CIRCUIT_TRANSITIONS = Counter(
    'rvx_ai_circuit_transitions_total',
    'AI provider circuit state transitions',
    ['provider', 'from_state', 'to_state'],
)

AI_CIRCUIT_SKIPPED = Counter(
    'rvx_ai_circuit_skipped_total',
    'AI provider calls skipped because circuit is open',
    ['provider'],
)

AI_CIRCUIT_PROBE = Counter(
    'rvx_ai_circuit_probe_total',
    'AI provider circuit probe outcomes',
    ['provider', 'outcome'],
)

AI_CIRCUIT_STATE = Gauge(
    'rvx_ai_circuit_state',
    'AI provider circuit state (0 closed, 1 half-open, 2 open)',
    ['provider'],
)

AI_PROVIDER_OUTCOME = Counter(
    'rvx_ai_provider_outcome_total',
    'Paid AI provider outcome by provider',
    ['provider', 'outcome'],
)

AI_OPERATION_DURATION = Histogram(
    'rvx_ai_operation_duration_seconds',
    'Complete AI operation duration',
    ['operation'],
    buckets=[0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 30],
)

AI_OPERATION_OUTCOME = Counter(
    'rvx_ai_operation_outcome_total',
    'AI operation outcomes',
    ['operation', 'outcome'],
)

AI_PROVIDER_CALLS_AVOIDED = Counter(
    'rvx_ai_provider_calls_avoided_total',
    'Paid AI provider calls avoided by cache or deduplication',
    ['operation', 'mechanism'],
)

AI_DEADLINE_EXPIRATION = Counter(
    'rvx_ai_deadline_expiration_total',
    'AI operations expired by global deadline',
    ['operation'],
)

AI_LIMITER_REJECTION = Counter(
    'rvx_ai_limiter_rejection_total',
    'AI operations rejected by concurrency control',
    ['operation'],
)

# Rate limiter metrics
RATE_LIMITER_STATS = Gauge(
    'rvx_rate_limiter_tracked_ips',
    'Number of IPs currently tracked by rate limiter'
)

RATE_LIMITER_BLOCKED = Gauge(
    'rvx_rate_limiter_blocked_ips',
    'Number of IPs currently blocked by rate limiter'
)

# Database metrics
DB_CONNECTION_POOL_SIZE = Gauge(
    'rvx_db_pool_available_connections',
    'Available database connections in pool'
)

DB_QUERY_TIME = Histogram(
    'rvx_db_query_time_ms',
    'Database query time in milliseconds',
    ['query_type'],  # select, insert, update, delete
    buckets=[10, 50, 100, 200, 500, 1000]
)

# Error tracking
ERROR_COUNTER = Counter(
    'rvx_errors_total',
    'Total errors by type',
    ['error_type', 'severity']  # severity: info, warning, error, critical
)

# System health
UPTIME_SECONDS = Gauge(
    'rvx_uptime_seconds',
    'Application uptime in seconds'
)


# ============================================================================
# METRIC RECORDING FUNCTIONS
# ============================================================================

def record_http_request(
    method: str,
    route: str,
    status_code: int,
    duration_seconds: float,
    error_category: Optional[str] = None,
) -> None:
    """Record one HTTP request without user-controlled metric labels."""
    HTTP_REQUESTS.labels(
        method=method,
        route=route,
        status_code=str(status_code),
    ).inc()
    HTTP_REQUEST_DURATION.labels(method=method, route=route).observe(
        max(0.0, duration_seconds)
    )

    if status_code == 429:
        HTTP_RATE_LIMITED.labels(route=route).inc()
    if status_code == 503:
        HTTP_SERVICE_UNAVAILABLE.labels(route=route).inc()
    if error_category == "redis_outage":
        HTTP_REDIS_ERRORS.labels(route=route).inc()
    if error_category:
        HTTP_ERRORS.labels(route=route, error_category=error_category).inc()

    outcome = (
        "success"
        if 200 <= status_code < 400
        and error_category not in {
            "application_error",
            "external_api_failure",
            "redis_outage",
        }
        else "failure"
    )
    HTTP_OPERATIONS.labels(route=route, outcome=outcome).inc()


def record_request(
    endpoint: str,
    method: str = "POST",
    status: int = 200,
    response_time_ms: float = 0.0,
    provider: Optional[str] = None
) -> None:
    """
    Record API request metrics.
    
    Args:
        endpoint: API endpoint path (e.g., '/explain_news')
        method: HTTP method (default: POST)
        status: HTTP status code
        response_time_ms: Response time in milliseconds
        provider: AI provider used (gemini, deepseek, ollama)
    """
    REQUEST_COUNTER.labels(endpoint=endpoint, method=method, status=status).inc()
    RESPONSE_TIME.labels(endpoint=endpoint).observe(response_time_ms)
    
    if 200 <= status < 300:
        if provider:
            REQUEST_SUCCESS.labels(endpoint=endpoint, provider=provider).inc()


def record_error(
    endpoint: str,
    error_type: str,
    severity: str = "error"
) -> None:
    """
    Record error metrics.
    
    Args:
        endpoint: API endpoint where error occurred
        error_type: Type of error (timeout, validation, database, etc.)
        severity: Error severity (info, warning, error, critical)
    """
    REQUEST_ERRORS.labels(endpoint=endpoint, error_type=error_type).inc()
    ERROR_COUNTER.labels(error_type=error_type, severity=severity).inc()


def record_rate_limit(endpoint: str) -> None:
    """Record rate-limited request."""
    REQUEST_RATE_LIMITED.labels(endpoint=endpoint).inc()


def record_fallback(endpoint: str, reason: str = "all_providers_failed") -> None:
    """
    Record fallback analysis usage.
    
    Args:
        endpoint: API endpoint
        reason: Reason for fallback (all_providers_failed, timeout, etc.)
    """
    REQUEST_FALLBACK.labels(endpoint=endpoint, fallback_reason=reason).inc()


def record_cache_hit(cache_type: str = "response") -> None:
    """
    Record cache hit.
    
    Args:
        cache_type: Type of cache (response, subscription, etc.)
    """
    CACHE_HIT_RATIO.labels(cache_type=cache_type).inc()


def record_cache_miss(cache_type: str = "response") -> None:
    """
    Record cache miss.
    
    Args:
        cache_type: Type of cache
    """
    CACHE_MISS_RATIO.labels(cache_type=cache_type).inc()


def set_cache_size(cache_type: str, size_bytes: int) -> None:
    """
    Update cache size metric.
    
    Args:
        cache_type: Type of cache
        size_bytes: Current cache size in bytes
    """
    CACHE_SIZE.labels(cache_type=cache_type).set(size_bytes)


def set_provider_availability(provider: str, available: bool) -> None:
    """
    Update provider availability status.
    
    Args:
        provider: Provider name (gemini, deepseek, ollama)
        available: True if provider is available
    """
    PROVIDER_AVAILABILITY.labels(provider=provider).set(1 if available else 0)


def record_provider_latency(provider: str, latency_ms: float) -> None:
    """
    Record AI provider response latency.
    
    Args:
        provider: Provider name
        latency_ms: Latency in milliseconds
    """
    PROVIDER_LATENCY.labels(provider=provider).observe(latency_ms)


def record_ai_usage(
    provider: str,
    operation: str,
    outcome: str,
    input_tokens: Optional[int] = None,
    output_tokens: Optional[int] = None,
    total_tokens: Optional[int] = None,
    usage_available: bool = False,
) -> None:
    """Record provider-reported usage without prompts or personal data."""
    provider = provider.lower()
    operation = operation.lower()
    AI_CALLS.labels(
        provider=provider,
        operation=operation,
        outcome=outcome,
    ).inc()
    if usage_available:
        if input_tokens is not None:
            AI_USAGE_TOKENS.labels(
                provider=provider,
                operation=operation,
                token_type="input",
            ).inc(input_tokens)
        if output_tokens is not None:
            AI_USAGE_TOKENS.labels(
                provider=provider,
                operation=operation,
                token_type="output",
            ).inc(output_tokens)
        if total_tokens is not None:
            AI_USAGE_TOKENS.labels(
                provider=provider,
                operation=operation,
                token_type="total",
            ).inc(total_tokens)
    else:
        AI_USAGE_UNAVAILABLE.labels(provider=provider, operation=operation).inc()


def record_ai_budget_rejected(provider: str, reason: str) -> None:
    AI_BUDGET_REJECTED.labels(provider=provider, reason=reason).inc()


_AI_FALLBACK_REASONS = frozenset({
    "provider_unavailable",
    "timeout",
    "rate_limit",
    "provider_error",
    "circuit_open",
    "budget_rejected",
    "cancelled",
    "deadline_exceeded",
})


def record_ai_fallback(
    from_provider: str,
    to_provider: str,
    reason: str = "provider_error",
) -> None:
    if reason not in _AI_FALLBACK_REASONS:
        reason = "provider_error"
    AI_FALLBACK.labels(
        from_provider=from_provider,
        to_provider=to_provider,
        reason=reason,
    ).inc()


def record_cache_operation(operation: str, result: str, latency_seconds: float) -> None:
    CACHE_OPERATION.labels(operation=operation, result=result).inc()
    CACHE_LATENCY.labels(operation=operation).observe(max(0.0, latency_seconds))


def record_deduplication(result: str) -> None:
    DEDUPLICATION_OPERATION.labels(result=result).inc()


def record_ai_circuit_transition(
    provider: str,
    from_state: str,
    to_state: str,
) -> None:
    AI_CIRCUIT_TRANSITIONS.labels(
        provider=provider,
        from_state=from_state,
        to_state=to_state,
    ).inc()
    state_value = {
        "closed": 0,
        "half_open": 1,
        "open": 2,
    }.get(to_state, 0)
    AI_CIRCUIT_STATE.labels(provider=provider).set(state_value)


def record_ai_circuit_skipped(provider: str) -> None:
    AI_CIRCUIT_SKIPPED.labels(provider=provider).inc()


def record_ai_circuit_probe(provider: str, outcome: str) -> None:
    AI_CIRCUIT_PROBE.labels(provider=provider, outcome=outcome).inc()


def record_ai_provider_outcome(
    provider: str,
    outcome: str,
    latency_seconds: float,
) -> None:
    provider = provider.lower()
    AI_PROVIDER_OUTCOME.labels(
        provider=provider,
        outcome=outcome,
    ).inc()
    record_provider_latency(provider, latency_seconds * 1000)


def record_ai_operation(
    operation: str,
    outcome: str,
    duration_seconds: float,
) -> None:
    operation = operation.lower()
    AI_OPERATION_OUTCOME.labels(
        operation=operation,
        outcome=outcome,
    ).inc()
    AI_OPERATION_DURATION.labels(operation=operation).observe(
        max(0.0, duration_seconds)
    )


def record_ai_provider_calls_avoided(
    operation: str,
    mechanism: str,
) -> None:
    AI_PROVIDER_CALLS_AVOIDED.labels(
        operation=operation.lower(),
        mechanism=mechanism,
    ).inc()


def record_ai_deadline_expiration(operation: str) -> None:
    AI_DEADLINE_EXPIRATION.labels(operation=operation.lower()).inc()


def record_ai_limiter_rejection(operation: str) -> None:
    AI_LIMITER_REJECTION.labels(operation=operation.lower()).inc()


def set_rate_limiter_stats(tracked_ips: int, blocked_ips: int) -> None:
    """
    Update rate limiter statistics.
    
    Args:
        tracked_ips: Number of IPs currently tracked
        blocked_ips: Number of IPs currently blocked
    """
    RATE_LIMITER_STATS.set(tracked_ips)
    RATE_LIMITER_BLOCKED.set(blocked_ips)


def set_db_pool_availability(available_connections: int) -> None:
    """
    Update database connection pool availability.
    
    Args:
        available_connections: Number of available connections
    """
    DB_CONNECTION_POOL_SIZE.set(available_connections)


def record_db_query(query_type: str, query_time_ms: float) -> None:
    """
    Record database query time.
    
    Args:
        query_type: Type of query (select, insert, update, delete)
        query_time_ms: Query execution time in milliseconds
    """
    DB_QUERY_TIME.labels(query_type=query_type).observe(query_time_ms)


def set_uptime(uptime_seconds: float) -> None:
    """
    Update application uptime.
    
    Args:
        uptime_seconds: Uptime in seconds
    """
    UPTIME_SECONDS.set(uptime_seconds)


# ============================================================================
# METRIC CONTEXT MANAGERS (for easy tracking)
# ============================================================================

class MetricsTracker:
    """
    Context manager for tracking metrics.
    
    Usage:
        with MetricsTracker(endpoint="/explain_news", provider="gemini") as tracker:
            # do work
            tracker.record_success()  # Automatically records response time
    """
    
    def __init__(self, endpoint: str, provider: Optional[str] = None):
        """Initialize tracker with endpoint and provider."""
        self.endpoint = endpoint
        self.provider = provider
        self.start_time = time.time()
        self.success = False
    
    def __enter__(self):
        """Enter context."""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Exit context and record metrics."""
        elapsed_ms = (time.time() - self.start_time) * 1000
        
        if exc_type is None:
            # No exception - success
            status = 200
            self.record_success()
        else:
            # Exception occurred
            status = 500
            error_type = exc_type.__name__
            record_error(self.endpoint, error_type)
        
        record_request(
            endpoint=self.endpoint,
            method="POST",
            status=status,
            response_time_ms=elapsed_ms,
            provider=self.provider
        )
        
        return False  # Don't suppress exceptions
    
    def record_success(self) -> None:
        """Mark request as successful."""
        self.success = True
    
    def record_cache_hit(self) -> None:
        """Record cache hit for this request."""
        record_cache_hit("response")
    
    def record_fallback(self, reason: str = "all_providers_failed") -> None:
        """Record fallback usage."""
        record_fallback(self.endpoint, reason)
