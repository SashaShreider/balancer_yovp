"""Шаг 8. 30 запросов через балансировщик с пробами."""

from __future__ import annotations

import asyncio
from collections import Counter

import aiohttp

BASE_URL = "http://127.0.0.1:8080"
REQUESTS = 30


async def main() -> None:
    chosen: list[str] = []
    async with aiohttp.ClientSession() as session:
        for request_id in range(1, REQUESTS + 1):
            async with session.get(
                BASE_URL + "/work",
                params={"request_id": str(request_id)},
            ) as response:
                data = await response.json()
                chosen.append(data["backend_id"])

    print("sequence:", " ".join(chosen))
    print("counts:", dict(Counter(chosen)))


if __name__ == "__main__":
    asyncio.run(main())
