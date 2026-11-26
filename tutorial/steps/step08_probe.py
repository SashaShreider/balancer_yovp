r"""Шаг 8. Проба /work перед допуском сервера.

Сначала запустите серверы шага 4:
    .\.venv\Scripts\python.exe tutorial\steps\step04_servers.py

Потом балансировщик:
    .\.venv\Scripts\python.exe tutorial\steps\step08_probe.py

Проверка (30 запросов):
    .\.venv\Scripts\python.exe tutorial\steps\step08_client.py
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


async def probe(
    session: aiohttp.ClientSession,
    backend: Backend,
    strategy: LeastTime,
) -> None:
    """Пробный /work: измеряет сервер и решает, допускать ли его к работе."""
    started = time.perf_counter()
    try:
        async with session.get(
            f"{backend.url}/work?request_id=probe-{backend.id}",
            timeout=aiohttp.ClientTimeout(total=2),
        ) as response:
            await response.read()
            ok = response.status == 200
    except Exception:
        ok = False

    measured_ms = (time.perf_counter() - started) * 1000
    backend.available = ok
    if ok:
        strategy.on_probe(backend, measured_ms)
        print(f"probe {backend.id}: OK, {measured_ms:.0f} ms")
    else:
        print(f"probe {backend.id}: FAIL, {measured_ms:.0f} ms")


async def lifespan(app: web.Application):
    """До старта сервера проверяем все бэкенды; после — закрываем сессию."""
    session = aiohttp.ClientSession()
    app["session"] = session
    strategy = app["strategy"]
    await asyncio.gather(
        *(probe(session, backend, strategy) for backend in app["backends"])
    )
    print("Пробы завершены, можно принимать запросы")
    yield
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

    duration_ms = (time.perf_counter() - started) * 1000
    # on_result сам обновит оценку только для 200.
    app["strategy"].on_result(backend, status, duration_ms)
    print(
        f"seq={next_seq} request_id={request_id} -> {backend.id} "
        f"({status}, {duration_ms:.0f}ms, estimate={backend.estimate_ms:.0f}ms)"
    )
    return web.Response(status=status, body=body, content_type=content_type)


def create_app(backends: list[Backend] | None = None) -> web.Application:
    if backends is None:
        backends = [
            Backend(backend_id, url, available=False)
            for backend_id, url in DEFAULT_SERVERS
        ]

    app = web.Application()
    app["backends"] = backends
    app["strategy"] = LeastTime(backends)
    app["seq"] = 0
    app.cleanup_ctx.append(lifespan)
    app.router.add_get("/work", handle_work)
    return app


def main() -> None:
    print("Least Time + проба: http://127.0.0.1:8080")
    print("Серверы: A 9101, B 9102, C 9103")
    print("Остановка: Ctrl+C")
    web.run_app(create_app(), host="127.0.0.1", port=8080, print=None)


if __name__ == "__main__":
    main()
