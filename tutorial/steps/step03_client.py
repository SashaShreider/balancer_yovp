r"""Шаг 3. HTTP-клиент на aiohttp: замер времени и конкурентность.

Сначала запустите сервер шага 2:
    .\.venv\Scripts\python.exe tutorial\steps\step02_server.py

Потом в другом терминале — клиент:
    .\.venv\Scripts\python.exe tutorial\steps\step03_client.py
"""

from __future__ import annotations

import asyncio
import time

import aiohttp

BASE_URL = "http://127.0.0.1:9101"
REQUESTS = 3
DELAY = "300ms"


async def fetch(
    session: aiohttp.ClientSession,
    base_url: str,
    request_id: int,
    delay: str = DELAY,
) -> float:
    """Один GET /work с замером времени от отправки до разбора JSON."""
    url = base_url.rstrip("/") + "/work"
    started = time.perf_counter()

    # async with закрывает ответ и освобождает соединение.
    async with session.get(
        url,
        params={"request_id": str(request_id), "delay": delay},
    ) as response:
        data = await response.json()

    elapsed_ms = (time.perf_counter() - started) * 1000
    print(
        f"  {request_id}: status={response.status}, "
        f"{elapsed_ms:.0f} ms, backend={data.get('backend_id')}"
    )
    return elapsed_ms


async def run_sequential(base_url: str = BASE_URL) -> float:
    """Три запроса по очереди: время складывается."""
    # Одна сессия на все запросы: соединения переиспользуются.
    async with aiohttp.ClientSession() as session:
        started = time.perf_counter()
        for request_id in range(1, REQUESTS + 1):
            await fetch(session, base_url, request_id)
        total_ms = (time.perf_counter() - started) * 1000

    print(f"  sequential total: {total_ms:.0f} ms")
    return total_ms


async def run_concurrent(base_url: str = BASE_URL) -> float:
    """Три запроса одновременно: время ≈ одному запросу."""
    async with aiohttp.ClientSession() as session:
        started = time.perf_counter()
        await asyncio.gather(
            *(fetch(session, base_url, request_id) for request_id in range(1, REQUESTS + 1))
        )
        total_ms = (time.perf_counter() - started) * 1000

    print(f"  concurrent total: {total_ms:.0f} ms")
    return total_ms


async def main() -> None:
    print("=== sequential ===")
    await run_sequential()

    print("=== concurrent ===")
    await run_concurrent()


if __name__ == "__main__":
    asyncio.run(main())
