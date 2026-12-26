import time
from collections import deque
from dataclasses import dataclass
from email.utils import parsedate_to_datetime


RPM_LIMIT = 12
TPM_LIMIT = 200_000
RPD_LIMIT = 450
URL_TOKEN_RESERVE = 80_000


@dataclass
class RequestUsage:
    started_at: float
    tokens: int


class NewsBudget:
    """Per-worker reservations with rolling minute and daily windows."""

    def __init__(self) -> None:
        self.requests: deque[RequestUsage] = deque()
        self.blocked_until = 0.0

    def reserve(self, tokens: int) -> RequestUsage | None:
        now = time.monotonic()
        while self.requests and now - self.requests[0].started_at >= 86_400:
            self.requests.popleft()
        if now < self.blocked_until or len(self.requests) >= RPD_LIMIT:
            return None
        minute = [entry for entry in self.requests if now - entry.started_at < 60]
        if len(minute) >= RPM_LIMIT or sum(entry.tokens for entry in minute) + tokens > TPM_LIMIT:
            return None
        entry = RequestUsage(now, tokens)
        self.requests.append(entry)
        return entry

    def wait_after_429(self, retry_after: str | None) -> None:
        delay = 60.0
        if retry_after:
            try:
                if retry_after.isdecimal():
                    delay = float(int(retry_after))
                else:
                    delay = parsedate_to_datetime(retry_after).timestamp() - time.time()
            except (ValueError, OverflowError, TypeError):
                pass
        self.blocked_until = max(self.blocked_until, time.monotonic() + max(1, delay))

    @staticmethod
    def reconcile(entry: RequestUsage, usage: object) -> None:
        if not isinstance(usage, dict):
            return

        def count(key: str) -> int:
            value = usage.get(key)
            return value if type(value) is int and value >= 0 else 0

        tokens = max(
            count("totalTokenCount"),
            sum(count(key) for key in (
                "promptTokenCount", "toolUsePromptTokenCount", "candidatesTokenCount", "thoughtsTokenCount",
            )),
        )
        if tokens:
            entry.tokens = tokens
