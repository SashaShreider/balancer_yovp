r"""Шаг 2. HTTP-сервер на aiohttp.

Запуск из корня проекта:
    .\.venv\Scripts\python.exe tutorial\steps\step02_server.py

Проверка в другом терминале:
    curl.exe -i "http://127.0.0.1:9101/health"
    curl.exe -i "http://127.0.0.1:9101/work?request_id=1"
    curl.exe -i "http://127.0.0.1:9101/work?request_id=2&delay=500ms"
    curl.exe -i "http://127.0.0.1:9101/work?request_id=3&status=500"
"""

from __future__ import annotations

import asyncio

from aiohttp import web

PORT = 9101


def parse_delay(value: str | None) -> float:
    """Разбирает 500ms, 0.5s или 500 в миллисекунды."""
    if not value:
        return 0.0
    if value.endswith("ms"):
        return float(value[:-2])
    if value.endswith("s"):
        return float(value[:-1]) * 1000
    return float(value)


async def work(request: web.Request) -> web.Response:
    """Рабочий запрос: ждёт delay и возвращает JSON с backend_id."""
    request_id = request.query.get("request_id", "")
    try:
        delay = parse_delay(request.query.get("delay"))
        status = int(request.query.get("status", 200))
    except ValueError:
        return web.json_response(
            {"error": "invalid delay or status"}, status=400
        )

    print(f"{request_id}: start, delay={delay:.0f}ms")
    # Пока эта корутина спит, aiohttp может обслуживать другие запросы.
    await asyncio.sleep(delay / 1000)
    print(f"{request_id}: done")

    return web.json_response(
        {
            "request_id": request_id,
            "backend_id": "A",
            "delay_ms": delay,
        },
        status=status,
    )


async def health(request: web.Request) -> web.Response:
    """Проверка доступности: отвечает сразу, без задержки."""
    return web.json_response({"status": "ok", "backend_id": "A"})


def create_app() -> web.Application:
    """Фабрика приложения: пригодится в следующих шагах и тестах."""
    app = web.Application()
    app.router.add_get("/work", work)
    app.router.add_get("/health", health)
    return app


def main() -> None:
    print(f"Сервер A: http://127.0.0.1:{PORT}")
    print("Остановка: Ctrl+C")
    web.run_app(create_app(), host="127.0.0.1", port=PORT, print=None)


if __name__ == "__main__":
    main()
