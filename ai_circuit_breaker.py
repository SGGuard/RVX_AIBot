import os
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional


class CircuitState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass(frozen=True)
class CircuitDecision:
    allowed: bool
    probe: bool
    state: CircuitState


def classify_provider_error(error: Optional[BaseException] = None, status_code: Optional[int] = None) -> str:
    if status_code is not None:
        if status_code in (401, 403):
            return "auth"
        if status_code == 400:
            return "bad_request"
        if status_code == 422:
            return "validation"
        if status_code == 429:
            return "rate_limit"
        if 500 <= status_code <= 599:
            return "server"

    if error is not None:
        error_name = type(error).__name__.lower()
        if "cancel" in error_name:
            return "cancelled"
        if "timeout" in error_name:
            return "timeout"
        if any(
            name in error_name
            for name in (
                "connection",
                "network",
                "connect",
                "disconnect",
                "transport",
            )
        ):
            return "network"
    return "unknown"


def is_transient_error(category: str) -> bool:
    return category in {"timeout", "network", "server"}


class ProviderCircuitBreaker:
    def __init__(
        self,
        failure_threshold: int = 5,
        cooldown_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        provider: str = "unknown",
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1")
        if cooldown_seconds <= 0:
            raise ValueError("cooldown_seconds must be positive")
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._clock = clock
        self.provider = provider.lower()
        self.state = CircuitState.CLOSED
        self.consecutive_failures = 0
        self.opened_at: Optional[float] = None
        self._probe_in_flight = False
        self._lock = threading.RLock()

    def allow_request(self) -> CircuitDecision:
        with self._lock:
            now = self._clock()
            if self.state == CircuitState.CLOSED:
                return CircuitDecision(True, False, self.state)

            if self.state == CircuitState.OPEN:
                if (
                    self.opened_at is not None
                    and now - self.opened_at >= self.cooldown_seconds
                ):
                    self.state = CircuitState.HALF_OPEN
                    return CircuitDecision(False, False, self.state)
                return CircuitDecision(False, False, self.state)

            if self.state == CircuitState.HALF_OPEN:
                if self._probe_in_flight:
                    return CircuitDecision(False, False, self.state)
                self._probe_in_flight = True
                return CircuitDecision(True, True, self.state)

            return CircuitDecision(False, False, self.state)

    def record_success(self, probe: bool = False) -> None:
        with self._lock:
            if probe:
                self._probe_in_flight = False
            self.state = CircuitState.CLOSED
            self.consecutive_failures = 0
            self.opened_at = None

    def record_failure(
        self,
        category: str,
        probe: bool = False,
    ) -> bool:
        if not is_transient_error(category):
            return False

        with self._lock:
            if probe:
                self._probe_in_flight = False
                self.state = CircuitState.OPEN
                self.opened_at = self._clock()
                self.consecutive_failures = self.failure_threshold
                return True

            self.consecutive_failures += 1
            if self.consecutive_failures >= self.failure_threshold:
                self.state = CircuitState.OPEN
                self.opened_at = self._clock()
                return True
            return False

    def record_cancelled(self, probe: bool = False) -> None:
        """Release an in-flight probe without changing circuit health.

        Client cancellation is not a provider failure and must never increase
        the failure count or open the circuit.
        """
        if not probe:
            return
        with self._lock:
            self._probe_in_flight = False


class ProviderCircuitRegistry:
    def __init__(
        self,
        failure_threshold: int = 5,
        cooldown_seconds: float = 60.0,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._circuits: dict[str, ProviderCircuitBreaker] = {}
        self._lock = threading.RLock()

    def for_provider(self, provider: str) -> ProviderCircuitBreaker:
        provider = provider.lower()
        with self._lock:
            circuit = self._circuits.get(provider)
            if circuit is None:
                circuit = ProviderCircuitBreaker(
                    failure_threshold=self.failure_threshold,
                    cooldown_seconds=self.cooldown_seconds,
                    provider=provider,
                )
                self._circuits[provider] = circuit
            return circuit

    def states(self) -> dict[str, str]:
        with self._lock:
            return {
                provider: circuit.state.value
                for provider, circuit in self._circuits.items()
            }


def build_circuit_registry() -> ProviderCircuitRegistry:
    failure_threshold = int(os.getenv("AI_CIRCUIT_FAILURE_THRESHOLD", "5"))
    cooldown_seconds = float(os.getenv("AI_CIRCUIT_COOLDOWN_SECONDS", "60"))
    if failure_threshold < 1:
        raise ValueError("AI_CIRCUIT_FAILURE_THRESHOLD must be at least 1")
    if cooldown_seconds <= 0:
        raise ValueError("AI_CIRCUIT_COOLDOWN_SECONDS must be positive")
    return ProviderCircuitRegistry(
        failure_threshold=failure_threshold,
        cooldown_seconds=cooldown_seconds,
    )
