import asyncio
import pytest

from ai_request_deadline import (
    AIDeadlineExpired,
    AIRequestDeadline,
)


def test_deadline_uses_remaining_time():
    now = [100.0]
    deadline = AIRequestDeadline(
        expires_at_monotonic=110.0,
        clock=lambda: now[0],
    )
    assert deadline.remaining_seconds() == 10.0
    assert deadline.remaining_timeout(30.0) == 10.0
    now[0] = 106.0
    assert deadline.remaining_timeout(3.0) == 3.0


def test_deadline_expired_before_provider_call():
    deadline = AIRequestDeadline(
        expires_at_monotonic=100.0,
        clock=lambda: 101.0,
    )
    assert deadline.expired()
    with pytest.raises(AIDeadlineExpired):
        deadline.remaining_timeout(5.0)


@pytest.mark.asyncio
async def test_parallel_deadlines_are_independent():
    async def operation(delay, lifetime):
        deadline = AIRequestDeadline.start(lifetime)
        await asyncio.sleep(delay)
        return deadline.expired()

    first, second = await asyncio.gather(
        operation(0.01, 1.0),
        operation(0.01, 1.0),
    )
    assert first is False
    assert second is False


@pytest.mark.asyncio
async def test_cancellation_does_not_extend_deadline():
    deadline = AIRequestDeadline(
        expires_at_monotonic=100.1,
        clock=lambda: 100.0,
    )
    task = asyncio.create_task(asyncio.sleep(10))
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert deadline.remaining_seconds() == pytest.approx(0.1)
