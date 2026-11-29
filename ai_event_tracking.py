"""Best-effort persistence for one logical AI request lifecycle.

A logical request may involve multiple provider retries or fallbacks, but it emits
exactly one request event and one terminal outcome event.
"""

import logging
import time
from datetime import datetime

logger = logging.getLogger(__name__)


def record_ai_lifecycle(
    user_id: int | None,
    request_start_time: float,
    outcome: str,
    provider: str,
) -> None:
    """Persist one AI_REQUEST and one terminal event without affecting callers."""
    try:
        from event_tracker import Event, EventType, get_tracker

        normalized_user_id = user_id if user_id not in (None, 0) else None
        duration = max(time.time() - request_start_time, 0.0)
        request_timestamp = datetime.fromtimestamp(request_start_time).isoformat()
        tracker = get_tracker()
        tracker.track(
            Event(
                event_type=EventType.AI_REQUEST,
                user_id=normalized_user_id,
                timestamp=request_timestamp,
                data={"duration": duration, "provider": provider},
            )
        )
        terminal_type = {
            "success": EventType.AI_SUCCESS,
            "timeout": EventType.AI_TIMEOUT,
            "error": EventType.AI_ERROR,
        }.get(outcome, EventType.AI_ERROR)
        tracker.track(
            Event(
                event_type=terminal_type,
                user_id=normalized_user_id,
                data={"provider": provider},
            )
        )
    except Exception:
        logger.exception("Failed to persist AI lifecycle analytics")
