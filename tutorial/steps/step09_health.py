r"""Шаг 9. Health-check, отказ и восстановление.

Терминал 1 — серверы шага 4:
    .\.venv\Scripts\python.exe tutorial\steps\step04_servers.py

Терминал 2 — балансировщик:
    .\.venv\Scripts\python.exe tutorial\steps\step09_health.py

Проверка:
    curl.exe -s http://127.0.0.1:8080/_stats
    curl.exe -s "http://127.0.0.1:8080/work?request_id=1"

Отказ A:
    Invoke-RestMethod -Method Post -Uri http://127.0.0.1:9101/_control `
      -ContentType application/json -Body '{"healthy":false}'

Возврат A:
    Invoke-RestMethod -Method Post -Uri http://127.0.0.1:9101/_control `
      -ContentType application/json -Body '{"healthy":true}'
"""

from __future__ import annotations

import asyncio
import time

import aiohttp
from aiohttp import web

from step07_least_time import Backend, LeastTime

DEFAULT_SERVERS = [
    ("A", "http://127.0.0.1:9101"),
    ("B", "http://127.0.0.1:9102"),
    ("C", "http://127.0.0.1:9103"),
]

HEALTH_INTERVAL = 1.0
HEALTH_TIMEOUT = 0.3
FALL = 2
RISE = 2


async def check_health(
    session: aiohttp.ClientSession,
    backend: Backend,
    timeout: float = HEALTH_TIMEOUT,
) -> bool:
    """Health-check: только факт ответа 200."""
    try:
        async with session.get(
            backend.url + "/health",
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as response:
            await response.read()
            return response.status == 200
    except Exception:
        return False


async def probe_backend(app: web.Application, backend: Backend) -> None:
    """Проба /work перед допуском сервера."""
    if backend.probing or backend.available:
        return
    backend.probing = True

    started = time.perf_counter()
    ok = False
    try:
        async with app["session"].get(
            f"{backend.url}/work?request_id=probe-{backend.id}",
            timeout=aiohttp.ClientTimeout(
                total=app.get("request_timeout", 2)
            ),
        ) as response:
            await response.read()
            ok = response.status == 200
    except Exception:
        ok = False

    measured_ms = (time.perf_counter() - started) * 1000
    backend.probing = False

    if ok:
        app["strategy"].on_probe(backend, measured_ms)
        backend.available = True
        backend.health_failures = 0
        print(f"{backend.id}: probe OK, {measured_ms:.0f} ms -> UP")
    else:
        backend.available = False
        backend.health_successes = 0
        print(f"{backend.id}: probe FAIL, {measured_ms:.0f} ms -> DOWN")


def record_health(
    backend: Backend,
    ok: bool,
    fall: int = FALL,
    rise: int = RISE,
) -> bool:
    """Обновляет счётчики. True означает: можно запускать пробу."""
    if ok:
        backend.health_successes += 1
        backend.health_failures = 0
    else:
        backend.health_failures += 1
        backend.health_successes = 0
        if backend.available and backend.health_failures >= fall:
            backend.available = False
            print(
                f"{backend.id}: DOWN after {fall} failures "
                f"(active={backend.active})"
            )

    return (
        not backend.available
        and not backend.probing
        and backend.active == 0
        and backend.health_successes >= rise
    )


async def health_loop(app: web.Application, backend: Backend) -> None:
    while not app["stopping"]:
        await asyncio.sleep(app["health_interval"])
        if app["stopping"]:
            break

        ok = await check_health(
            app["session"],
            backend,
            app.get("health_timeout", HEALTH_TIMEOUT),
        )
        if record_health(
            backend,
            ok,
            app.get("fall", FALL),
            app.get("rise", RISE),
        ):
            task = asyncio.create_task(probe_backend(app, backend))
            app["tasks"].add(task)
            task.add_done_callback(app["tasks"].discard)


async def lifespan(app: web.Application):
    """Начальные пробы, затем health-циклы; при остановке всё отменяем."""
    session = aiohttp.ClientSession()
    app["session"] = session
    app["stopping"] = False
    app["tasks"] = set()

    await asyncio.gather(
        *(probe_backend(app, backend) for backend in app["backends"])
    )
    print("Начальные пробы завершены")

    for backend in app["backends"]:
        task = asyncio.create_task(health_loop(app, backend))
        app["tasks"].add(task)

    yield

    app["stopping"] = True
    for task in list(app["tasks"]):
        task.cancel()
    await asyncio.gather(*app["tasks"], return_exceptions=True)
    await session.close()


async def handle_work(request: web.Request) -> web.Response:
    request_id = request.query.get("request_id")
    if not request_id:
        return web.Response(status=400, text="request_id is required")

    app = request.app
    next_seq = app["seq"] + 1
    backend = app["strategy"].select(next_seq)
    if backend is None:
        return web.Response(status=503, text="no backends")
    app["seq"] = next_seq

    # Слот занимается до сети и освобождается ровно один раз в finally.
    backend.active += 1
    url = f"{backend.url}/work?{request.query_string}"
    started = time.perf_counter()
    status = 502

    try:
        async with app["session"].get(
            url, timeout=aiohttp.ClientTimeout(total=2)
        ) as upstream:
            body = await upstream.read()
            status = upstream.status
            content_type = upstream.content_type
    except asyncio.TimeoutError:
        status = 504
        body = b"timeout"
        content_type = "text/plain"
    except aiohttp.ClientError:
        status = 502
        body = b"bad gateway"
        content_type = "text/plain"
    finally:
        backend.active = max(0, backend.active - 1)
        duration_ms = (time.perf_counter() - started) * 1000
        app["strategy"].on_result(backend, status, duration_ms)
        print(
            f"seq={next_seq} request_id={request_id} -> {backend.id} "
            f"({status}, {duration_ms:.0f} ms, active={backend.active})"
        )

    return web.Response(status=status, body=body, content_type=content_type)


async def stats(request: web.Request) -> web.Response:
    return web.json_response(
        {
            "seq": request.app["seq"],
            "backends": [
                {
                    "id": backend.id,
                    "available": backend.available,
                    "estimate_ms": (
                        round(backend.estimate_ms, 1)
                        if backend.estimate_ms is not None
                        else None
                    ),
                    "active": backend.active,
                    "health_successes": backend.health_successes,
                    "health_failures": backend.health_failures,
                }
                for backend in request.app["backends"]
            ],
        }
    )


def create_app(
    backends: list[Backend] | None = None,
    health_interval: float = HEALTH_INTERVAL,
) -> web.Application:
    if backends is None:
        backends = [
            Backend(backend_id, url, available=False)
            for backend_id, url in DEFAULT_SERVERS
        ]

    app = web.Application()
    app["backends"] = backends
    app["strategy"] = LeastTime(backends)
    app["seq"] = 0
    app["stopping"] = False
    app["tasks"] = set()
    app["health_interval"] = health_interval
    app.cleanup_ctx.append(lifespan)
    app.router.add_get("/work", handle_work)
    app.router.add_get("/_stats", stats)
    return app


def main() -> None:
    print("Least Time + health: http://127.0.0.1:8080")
    print("Серверы: A 9101, B 9102, C 9103")
    print("Остановка: Ctrl+C")
    web.run_app(create_app(), host="127.0.0.1", port=8080, print=None)


if __name__ == "__main__":
    main()
