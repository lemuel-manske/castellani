import asyncio

from capture.supervisor import ConsumerSupervisor


async def test_consumer_supervisor_restarts_after_failure() -> None:
    attempts = 0
    ready = asyncio.Event()
    restarted = asyncio.Event()
    release = asyncio.Event()

    async def consume(ready_event: asyncio.Event | None) -> None:
        nonlocal attempts
        attempts += 1

        if attempts == 1:
            raise RuntimeError("consumer failed")

        if ready_event is not None:
            ready_event.set()

        restarted.set()
        await release.wait()

    supervisor = ConsumerSupervisor(
        name="test-consumer",
        consume_=consume,
        restart_delay=0.01,
    )
    task = asyncio.create_task(supervisor.run(ready=ready))

    try:
        await asyncio.wait_for(ready.wait(), timeout=1)
        await asyncio.wait_for(restarted.wait(), timeout=1)

        assert attempts == 2
    finally:
        supervisor.stop()
        release.set()
        await asyncio.gather(task, return_exceptions=True)


async def test_consumer_supervisor_restarts_after_normal_exit() -> None:
    attempts = 0
    restarted = asyncio.Event()
    release = asyncio.Event()

    async def consume(_: asyncio.Event | None) -> None:
        nonlocal attempts
        attempts += 1

        if attempts == 1:
            return

        restarted.set()
        await release.wait()

    supervisor = ConsumerSupervisor(
        name="test-consumer",
        consume_=consume,
        restart_delay=0.01,
    )
    task = asyncio.create_task(supervisor.run())

    try:
        await asyncio.wait_for(restarted.wait(), timeout=1)

        assert attempts == 2
    finally:
        supervisor.stop()
        release.set()
        await asyncio.gather(task, return_exceptions=True)


async def test_consumer_supervisor_stops_without_restarting() -> None:
    attempts = 0
    started = asyncio.Event()
    release = asyncio.Event()

    async def consume(_: asyncio.Event | None) -> None:
        nonlocal attempts
        attempts += 1
        started.set()
        await release.wait()

    supervisor = ConsumerSupervisor(
        name="test-consumer",
        consume_=consume,
        restart_delay=0.01,
    )
    task = asyncio.create_task(supervisor.run())

    try:
        await asyncio.wait_for(started.wait(), timeout=1)
    finally:
        supervisor.stop()
        release.set()
        await asyncio.gather(task, return_exceptions=True)

    assert attempts == 1
