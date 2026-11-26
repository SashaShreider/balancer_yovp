from __future__ import annotations

import asyncio
import time

import aiohttp


def _calibrations(app) -> dict[str, asyncio.Task]:
    return app.setdefault("calibrations", {})


def cancel_calibrations(app) -> None:
    tasks = _calibrations(app)
    for task in tasks.values():
        task.cancel()
    tasks.clear()


async def measure(
    backend,
    session: aiohttp.ClientSession,
    timeout: float,
) -> tuple[bool, float]:
    """Контрольный /work без изменения доступности и оценки."""
    url = (
        f"{backend.spec.url}/work"
        f"?request_id=measure-{backend.spec.id}-{time.time_ns()}"
    )
    started = time.perf_counter()
    try:
        async with session.get(
            url,
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as response:
            await response.read()
            ok = response.status == 200
    except Exception:
        ok = False
    return ok, (time.perf_counter() - started) * 1000


def start_calibration(app, backend, count: int = 8, interval: float = 0.5) -> None:
    """Серия замеров для плавного пересчёта оценки после смены задержки."""
    tasks = _calibrations(app)
    backend_id = backend.spec.id
    previous = tasks.pop(backend_id, None)
    if previous is not None:
        previous.cancel()

    async def calibrate() -> None:
        try:
            for _ in range(count):
                if app["health"].stopping:
                    return
                ok, measured_ms = await measure(
                    backend,
                    app["session"],
                    app["config"].request_timeout,
                )
                if not ok:
                    return
                app["pool"].record_measurement(backend, measured_ms)
                await asyncio.sleep(interval)
        finally:
            if tasks.get(backend_id) is asyncio.current_task():
                tasks.pop(backend_id, None)

    tasks[backend_id] = asyncio.create_task(calibrate())


async def reprobe_backend(app, backend) -> bool:
    """Принудительная проверка и проба для UI и сценариев."""
    health = app["health"]
    pool = app["pool"]
    if backend.probing:
        return False
    if not await health.check(backend):
        with pool.lock:
            backend.available = False
            backend.health_successes = 0
        return False
    with pool.lock:
        backend.available = False
        backend.estimate_ms = None
        backend.health_successes = 0
        backend.health_failures = 0
    await health.probe(backend)
    return backend.available
