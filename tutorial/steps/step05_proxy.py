r"""Шаг 5. Минимальный proxy: 8080 -> один сервер A на 9101.

Сначала запустите серверы шага 4:
    .\.venv\Scripts\python.exe tutorial\steps\step04_servers.py

Потом proxy:
    .\.venv\Scripts\python.exe tutorial\steps\step05_proxy.py

Проверка в третьем терминале:
    curl.exe -i "http://127.0.0.1:8080/work?request_id=1"
    curl.exe -i "http://127.0.0.1:8080/work?request_id=2&delay=500ms"
    curl.exe -i "http://127.0.0.1:8080/work?request_id=3&status=500"
    curl.exe -i "http://127.0.0.1:8080/work?request_id=4&delay=3s"
"""

from __future__ import annotations

import asyncio
import time

import aiohttp
from aiohttp import web

BACKEND_URL = "http://127.0.0.1:9101"


async def session_ctx(app: web.Application):
    """Создаёт одну клиентскую сессию на всё время жизни proxy."""
    app["session"] = aiohttp.ClientSession()
    yield
    await app["session"].close()


async def handle_work(request: web.Request) -> web.Response:
    request_id = request.query.get("request_id")
    if not request_id:
        return web.Response(status=400, text="request_id is required")

    # Передаём весь query string: request_id, delay, status.
    url = f"{request.app['backend_url']}/work?{request.query_string}"
    started = time.perf_counter()
    timeout = aiohttp.ClientTimeout(total=2)

    try:
        async with request.app["session"].get(url, timeout=timeout) as upstream:
            body = await upstream.read()
            status = upstream.status
            content_type = upstream.content_type
    except asyncio.TimeoutError:
        return web.Response(status=504, text="timeout")
    except aiohttp.ClientError:
        return web.Response(status=502, text="bad gateway")

    elapsed_ms = (time.perf_counter() - started) * 1000
    print(f"{request_id}: A -> {status}, {elapsed_ms:.0f}ms")

    # Ответ сервера передаём клиенту без изменений.
    return web.Response(status=status, body=body, content_type=content_type)


def create_app(backend_url: str = BACKEND_URL) -> web.Application:
    app = web.Application()
    app["backend_url"] = backend_url.rstrip("/")
    app.cleanup_ctx.append(session_ctx)
    app.router.add_get("/work", handle_work)
    return app


def main() -> None:
    print(f"Proxy: http://127.0.0.1:8080 -> {BACKEND_URL}")
    print("Остановка: Ctrl+C")
    web.run_app(create_app(), host="127.0.0.1", port=8080, print=None)


if __name__ == "__main__":
    main()
