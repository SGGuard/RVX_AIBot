import asyncio

import pytest

from operation_limiter import OperationCapacityUnavailable, OperationLimiter


@pytest.mark.asyncio
async def test_parallel_limit_and_immediate_rejection():
    limiter = OperationLimiter(2, "test")
    entered = asyncio.Event()
    release = asyncio.Event()

    async def operation():
        async with limiter.slot():
            entered.set()
            await release.wait()

    first = asyncio.create_task(operation())
    second = asyncio.create_task(operation())
    await asyncio.sleep(0)
    await entered.wait()

    with pytest.raises(OperationCapacityUnavailable):
        async with limiter.slot():
            pass

    release.set()
    await asyncio.gather(first, second)
    assert limiter.active_count == 0
    assert limiter.waiting_count == 0


@pytest.mark.asyncio
async def test_slot_released_after_exception():
    limiter = OperationLimiter(1, "test")

    with pytest.raises(RuntimeError):
        async with limiter.slot():
            raise RuntimeError("boom")

    assert limiter.active_count == 0
    async with limiter.slot():
        assert limiter.active_count == 1


@pytest.mark.asyncio
async def test_slot_released_after_cancellation():
    limiter = OperationLimiter(1, "test")

    async def operation():
        async with limiter.slot():
            await asyncio.Event().wait()

    task = asyncio.create_task(operation())
    await asyncio.sleep(0)
    assert limiter.active_count == 1
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert limiter.active_count == 0


@pytest.mark.asyncio
async def test_slot_released_after_timeout():
    limiter = OperationLimiter(1, "test")

    async def operation():
        async with limiter.slot():
            await asyncio.sleep(1)

    with pytest.raises(asyncio.TimeoutError):
        await asyncio.wait_for(operation(), timeout=0.01)
    assert limiter.active_count == 0


@pytest.mark.asyncio
async def test_close_rejects_and_open_restores_admission():
    limiter = OperationLimiter(1, "test")
    limiter.close()
    with pytest.raises(OperationCapacityUnavailable):
        async with limiter.slot():
            pass

    limiter.open()
    async with limiter.slot():
        assert limiter.active_count == 1
    assert limiter.active_count == 0


@pytest.mark.asyncio
async def test_image_and_ai_pools_are_independent():
    image = OperationLimiter(1, "image")
    ai = OperationLimiter(1, "AI")

    async with image.slot():
        async with ai.slot():
            assert image.active_count == 1
            assert ai.active_count == 1

    assert image.active_count == 0
    assert ai.active_count == 0


@pytest.mark.parametrize("max_active", [0, -1])
def test_configuration_rejects_non_positive_limits(max_active):
    with pytest.raises(ValueError):
        OperationLimiter(max_active, "test")
