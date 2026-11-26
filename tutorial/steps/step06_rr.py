r"""Шаг 6. Round Robin: выбор A -> B -> C.

Сначала запустите серверы шага 4:
    .\.venv\Scripts\python.exe tutorial\steps\step04_servers.py

Потом балансировщик:
    .\.venv\Scripts\python.exe tutorial\steps\step06_rr.py

Проверка в третьем терминале:
    1..6 | ForEach-Object { curl.exe -s "http://127.0.0.1:8080/work?request_id=$_" }
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Protocol

import aiohttp
from aiohttp import web


@dataclass(frozen=True)
class Backend:
    id: str
    url: str


BACKENDS = [
    Backend("A", "http://127.0.0.1:9101"),
    Backend("B", "http://127.0.0.1:9102"),
    Backend("C", "http://127.0.0.1:9103"),
]


class Strategy(Protocol):
    """Общий интерфейс выбора сервера."""

    def select(self, seq: int) -> Backend: ...


class RoundRobin:
    """Выбирает серверы по кругу: A, B, C, A, B, C, ..."""

    def __init__(self, backends: list[Backend]):
        self.backends = backends
        self.index = 0

    def select(self, seq: int) -> Backend:
        # seq здесь не нужен, но входит в общий интерфейс:
        # Least Time будет использовать его для каждого 10-го назначения.
        backend = self.backends[self.index]
        self.index = (self.index + 1) % len(self.backends)
        return backend


async def session_ctx(app: web.Application):
    app["session"] = aiohttp.ClientSession()
    yield
    await app["session"].close()


async def handle_work(request: web.Request) -> web.Response:
    request_id = request.query.get("request_id")
    if not request_id:
        return web.Response(status=400, text="request_id is required")

    # seq — порядковый номер назначения. В одном event loop между этими
    # строками нет await, поэтому состояние не может измениться посередине.
    seq = request.app["seq"] + 1
    request.app["seq"] = seq

    # Ровно один выбор и ровно один исходящий запрос: клиентский запрос
    # не дублируется на другие серверы.
    backend = request.app["strategy"].select(seq)
    url = f"{backend.url}/work?{request.query_string}"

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
    print(
        f"seq={seq} request_id={request_id} -> {backend.id} "
        f"({status}, {elapsed_ms:.0f}ms)"
    )
    return web.Response(status=status, body=body, content_type=content_type)


def create_app(backends: list[Backend] | None = None) -> web.Application:
    if backends is None:
        backends = BACKENDS

    app = web.Application()
    app["seq"] = 0
    app["strategy"] = RoundRobin(backends)
    app["backends"] = backends
    app.cleanup_ctx.append(session_ctx)
    app.router.add_get("/work", handle_work)
    return app


def main() -> None:
    print("Round Robin: http://127.0.0.1:8080")
    print("Серверы: A 9101, B 9102, C 9103")
    print("Остановка: Ctrl+C")
    web.run_app(create_app(), host="127.0.0.1", port=8080, print=None)


if __name__ == "__main__":
    main()
