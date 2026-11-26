r"""Шаг 4. Клиент измеряет три сервера и выбирает самый быстрый.

Сначала запустите серверы:
    .\.venv\Scripts\python.exe tutorial\steps\step04_servers.py

Потом клиент:
    .\.venv\Scripts\python.exe tutorial\steps\step04_client.py
"""

from __future__ import annotations

import asyncio
import time

import aiohttp

SERVERS = {
    "A": "http://127.0.0.1:9101",
    "B": "http://127.0.0.1:9102",
    "C": "http://127.0.0.1:9103",
}


async def measure(
    session: aiohttp.ClientSession,
    name: str,
    base_url: str,
) -> tuple[str, float]:
    """Один запрос к серверу с замером полного времени ответа."""
    started = time.perf_counter()
    async with session.get(
        base_url.rstrip("/") + "/work",
        params={"request_id": name},
    ) as response:
        data = await response.json()
    elapsed_ms = (time.perf_counter() - started) * 1000

    print(
        f"{name}: status={response.status}, {elapsed_ms:.0f} ms, "
        f"backend={data.get('backend_id')}"
    )
    return name, elapsed_ms


async def measure_all(
    servers: dict[str, str] = SERVERS,
) -> list[tuple[str, float]]:
    """Измеряет все серверы одновременно через одну клиентскую сессию."""
    async with aiohttp.ClientSession() as session:
        return await asyncio.gather(
            *(measure(session, name, url) for name, url in servers.items())
        )


async def main() -> None:
    results = await measure_all()
    fastest_name, fastest_ms = min(results, key=lambda item: item[1])
    print(f"fastest: {fastest_name} ({fastest_ms:.0f} ms)")


if __name__ == "__main__":
    asyncio.run(main())
