import os
import time
from dataclasses import dataclass
from typing import Callable, Optional


class AIDeadlineExpired(RuntimeError):
    """Raised when no remaining operation time exists for a provider call."""


@dataclass(frozen=True)
class AIRequestDeadline:
    expires_at_monotonic: float
    clock: Callable[[], float]

    @classmethod
    def start(cls, seconds: float) -> "AIRequestDeadline":
        if seconds <= 0:
            raise ValueError("seconds must be positive")
        clock = time.monotonic
        return cls(
            expires_at_monotonic=clock() + seconds,
            clock=clock,
        )

    def remaining_seconds(self) -> float:
        return max(0.0, self.expires_at_monotonic - self.clock())

    def expired(self) -> bool:
        return self.remaining_seconds() <= 0

    def remaining_timeout(self, provider_timeout: float) -> float:
        if provider_timeout <= 0:
            raise ValueError("provider_timeout must be positive")
        remaining = self.remaining_seconds()
        if remaining <= 0:
            raise AIDeadlineExpired("AI operation deadline expired")
        return min(provider_timeout, remaining)


def build_ai_operation_timeout() -> float:
    timeout = float(os.getenv("AI_OPERATION_DEADLINE_SECONDS", "20"))
    if timeout < 1 or timeout > 300:
        raise ValueError(
            "AI_OPERATION_DEADLINE_SECONDS must be between 1 and 300"
        )
    return timeout
