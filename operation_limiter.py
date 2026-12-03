import threading
from contextlib import asynccontextmanager
from functools import wraps
from typing import AsyncIterator, Callable, ParamSpec, TypeVar


P = ParamSpec("P")
R = TypeVar("R")


class OperationCapacityUnavailable(RuntimeError):
    """Raised immediately when a process-local operation pool has no free slot."""


class OperationLimiter:
    """
    Process-local, immediate-admission limiter.

    It deliberately does not maintain a wait queue.  Requests either acquire
    one of the configured slots or are rejected immediately.
    """

    def __init__(self, max_active: int, name: str) -> None:
        if max_active < 1:
            raise ValueError(f"{name} max_active must be at least 1")

        self.name = name
        self.max_active = max_active
        self._active = 0
        self._closed = False
        self._lock = threading.Lock()

    @property
    def active_count(self) -> int:
        with self._lock:
            return self._active

    @property
    def waiting_count(self) -> int:
        return 0

    def open(self) -> None:
        with self._lock:
            self._closed = False

    def close(self) -> None:
        with self._lock:
            self._closed = True

    def try_acquire(self) -> bool:
        with self._lock:
            if self._closed or self._active >= self.max_active:
                return False
            self._active += 1
            return True

    def release(self) -> None:
        with self._lock:
            if self._active <= 0:
                raise RuntimeError(f"{self.name} slot released without acquisition")
            self._active -= 1

    @asynccontextmanager
    async def slot(self) -> AsyncIterator[None]:
        if not self.try_acquire():
            raise OperationCapacityUnavailable(
                f"{self.name} operation capacity is temporarily unavailable"
            )
        try:
            yield
        finally:
            self.release()


def limit_operation(limiter: OperationLimiter) -> Callable[[Callable[P, R]], Callable[P, R]]:
    def decorate(func: Callable[P, R]) -> Callable[P, R]:
        @wraps(func)
        async def wrapped(*args: P.args, **kwargs: P.kwargs) -> R:
            async with limiter.slot():
                return await func(*args, **kwargs)

        return wrapped

    return decorate
