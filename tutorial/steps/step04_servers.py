r"""Шаг 4. Три сервера A/B/C на портах 9101–9103.

Запуск из корня проекта:
    .\.venv\Scripts\python.exe tutorial\steps\step04_servers.py

Остановка: Ctrl+C.
"""

from __future__ import annotations

import asyncio

from aiohttp import web

# id, порт, базовая задержка в миллисекундах
SERVERS = [
    ("A", 9101, 50),
    ("B", 9102, 100),
    ("C", 9103, 150),
]


def parse_delay(value: str | None, default_ms: float) -> float:
    """Разбирает 500ms, 0.5s или 500; без значения — базовую задержку."""
    if not value:
        return float(default_ms)
    if value.endswith("ms"):
        return float(value[:-2])
    if value.endswith("s"):
        return float(value[:-1]) * 1000
    return float(value)


def create_app(backend_id: str, base_delay_ms: float) -> web.Application:
    """Создаёт приложение одного сервера с собственным id и задержкой."""
    state = {"healthy": True}

    async def work(request: web.Request) -> web.Response:
        request_id = request.query.get("request_id", "")
        try:
            delay = parse_delay(request.query.get("delay"), base_delay_ms)
            status = int(request.query.get("status", 200))
        except ValueError:
            return web.json_response(
                {"error": "invalid delay or status"}, status=400
            )

        print(f"{backend_id} {request_id}: start, delay={delay:.0f}ms")
        await asyncio.sleep(delay / 1000)
        print(f"{backend_id} {request_id}: done")

        return web.json_response(
            {
                "request_id": request_id,
                "backend_id": backend_id,
                "delay_ms": delay,
            },
            status=status,
        )

    async def health(request: web.Request) -> web.Response:
        healthy = state["healthy"]
        return web.json_response(
            {"status": "ok" if healthy else "down", "backend_id": backend_id},
            status=200 if healthy else 503,
        )

    async def control(request: web.Request) -> web.Response:
        # /work продолжает работать даже при healthy=false:
        # так активные запросы могут завершиться штатно.
        data = await request.json()
        if "healthy" in data:
            state["healthy"] = bool(data["healthy"])
        return web.json_response(state)

    app = web.Application()
    app.router.add_get("/work", work)
    app.router.add_get("/health", health)
    app.router.add_post("/_control", control)
    return app


async def main() -> None:
    # web.run_app умеет запускать только одно приложение на одном порту.
    # AppRunner + TCPSite позволяют поднять несколько серверов в одном процессе.
    runners: list[web.AppRunner] = []
    for backend_id, port, delay in SERVERS:
        runner = web.AppRunner(create_app(backend_id, delay))
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", port)
        await site.start()
        runners.append(runner)
        print(f"{backend_id}: http://127.0.0.1:{port}, base delay={delay}ms")

    print("Остановка: Ctrl+C")
    try:
        # Ждём вечно; Ctrl+C отменит main и выполнит finally.
        await asyncio.Event().wait()
    finally:
        for runner in runners:
            await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
