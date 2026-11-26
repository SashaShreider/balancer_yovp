"""Шаг 11. Самопроверка конфига, журнала и остановки."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, r"D:\Users\sasha\Desktop\balancer_yovp\tutorial\steps")

import aiohttp
from aiohttp import web

from step04_servers import create_app as create_backend
from step07_least_time import Backend
from step11_balancer import Config, create_app, stop_app


async def main() -> None:
    log_path = Path("logs/step11_check.jsonl")
    log_path.unlink(missing_ok=True)

    runners = []
    backends = []
    for name, delay in (("A", 50), ("B", 100), ("C", 150)):
        runner = web.AppRunner(create_backend(name, delay))
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        backends.append(Backend(name, f"http://127.0.0.1:{port}", available=False))
        runners.append(runner)

    cfg = Config(
        listen="127.0.0.1:0",
        backends=backends,
        request_timeout=2.0,
        shutdown_timeout=2.0,
        health_interval=0.2,
        health_timeout=0.1,
        event_log=log_path,
    )
    app = create_app(cfg)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    base = f"http://127.0.0.1:{port}"

    async with aiohttp.ClientSession() as session:
        for request_id in range(1, 4):
            async with session.get(
                base + "/work", params={"request_id": str(request_id)}
            ) as response:
                data = await response.json()
                print(request_id, response.status, data["backend_id"])
        async with session.get(base + "/_stats") as response:
            print("stats:", await response.json())

    await stop_app(app, runner, site, cfg)
    print("log:")
    print(log_path.read_text(encoding="utf-8"))
    text = log_path.read_text(encoding="utf-8")
    assert "shutting_down" in text
    assert "balancer_stopped" in text

    for backend_runner in runners:
        await backend_runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
