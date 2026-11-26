"""Шаг 10. Самопроверка: 500, 504, 503, 502 и отключение клиента."""

from __future__ import annotations

import asyncio
import sys
from unittest.mock import patch

sys.path.insert(0, r"D:\Users\sasha\Desktop\balancer_yovp\tutorial\steps")

import aiohttp
from aiohttp import web

from step04_servers import create_app as create_backend
from step07_least_time import Backend
from step10_errors import create_app as create_balancer


async def main() -> None:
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

    balancer_app = create_balancer(backends, health_interval=0.2)
    balancer_runner = web.AppRunner(balancer_app)
    await balancer_runner.setup()
    balancer_site = web.TCPSite(balancer_runner, "127.0.0.1", 0)
    await balancer_site.start()
    port = balancer_site._server.sockets[0].getsockname()[1]
    base = f"http://127.0.0.1:{port}"

    async with aiohttp.ClientSession() as session:
        async def request(path: str):
            async with session.get(base + path) as response:
                body = await response.text()
                return response.status, body[:60]

        async def stats():
            async with session.get(base + "/_stats") as response:
                return await response.json()

        print("500:", await request("/work?request_id=1&status=500"))
        print("504:", await request("/work?request_id=2&delay=3s"))

        for backend in backends:
            backend.available = False
        print("503:", await request("/work?request_id=3"))
        for backend in backends:
            backend.available = True

        with patch.object(
            balancer_app["session"],
            "get",
            side_effect=aiohttp.ClientConnectionError("connection failed"),
        ):
            print("502:", await request("/work?request_id=4"))

        # Клиент уходит, не дожидаясь ответа.
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(
            b"GET /work?request_id=5&delay=1000ms HTTP/1.1\r\n"
            b"Host: 127.0.0.1\r\nConnection: close\r\n\r\n"
        )
        await writer.drain()
        await asyncio.sleep(0.2)
        writer.close()
        try:
            await writer.wait_closed()
        except OSError:
            pass
        await asyncio.sleep(1.2)
        state = await stats()
        print("client closed, active:", [b["active"] for b in state["backends"]])
        assert all(b["active"] == 0 for b in state["backends"])

    await balancer_runner.cleanup()
    for runner in runners:
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
