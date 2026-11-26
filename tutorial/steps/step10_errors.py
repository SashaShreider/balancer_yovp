r"""Шаг 10. Ошибки, тайм-ауты и отключение клиента.

Терминал 1 — серверы шага 4:
    .\.venv\Scripts\python.exe tutorial\steps\step04_servers.py

Терминал 2 — балансировщик:
    .\.venv\Scripts\python.exe tutorial\steps\step10_errors.py

Самопроверка всех сценариев:
    .\.venv\Scripts\python.exe tutorial\steps\step10_check.py
"""

from __future__ import annotations

import asyncio
import time

import aiohttp
from aiohttp import web

from step07_least_time import Backend, LeastTime
from step09_health import (
    DEFAULT_SERVERS,
    HEALTH_INTERVAL,
    lifespan,
    stats,
)


async def handle_work(request: web.Request) -> web.Response:
    request_id = request.query.get("request_id")
    if not request_id:
        return web.Response(status=400, text="request_id is required")

    app = request.app
    next_seq = app["seq"] + 1
    backend = app["strategy"].select(next_seq)
    if backend is None:
        print(f"request_id={request_id} -> 503 no_backends")
        return web.Response(status=503, text="no backends")
    app["seq"] = next_seq

    backend.active += 1
    url = f"{backend.url}/work?{request.query_string}"
    started = time.perf_counter()

    # result — человекочитаемый итог для журнала.
    status, result = 502, "bad_gateway"
    try:
        async with app["session"].get(
            url, timeout=aiohttp.ClientTimeout(total=2)
        ) as upstream:
            body = await upstream.read()
            status = upstream.status
            content_type = upstream.content_type
            result = "ok" if status == 200 else "upstream_error"
    except asyncio.TimeoutError:
        status, result = 504, "timeout"
        body = b"timeout"
        content_type = "text/plain"
    except aiohttp.ClientError:
        status, result = 502, "bad_gateway"
        body = b"bad gateway"
        content_type = "text/plain"
    except asyncio.CancelledError:
        # Клиент ушёл: ответ отправлять некуда, но слот надо освободить.
        status, result = 499, "client_closed"
        raise
    finally:
        backend.active = max(0, backend.active - 1)
        duration_ms = (time.perf_counter() - started) * 1000
        # Оценка обновится только при 200; ошибки и тайм-ауты не влияют.
        app["strategy"].on_result(backend, status, duration_ms)
        print(
            f"seq={next_seq} request_id={request_id} -> {backend.id} "
            f"status={status} result={result} "
            f"duration={duration_ms:.0f}ms active={backend.active}"
        )

    return web.Response(status=status, body=body, content_type=content_type)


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
    print("Least Time + errors: http://127.0.0.1:8080")
    print("Серверы: A 9101, B 9102, C 9103")
    print("Остановка: Ctrl+C")
    web.run_app(create_app(), host="127.0.0.1", port=8080, print=None)


if __name__ == "__main__":
    main()
