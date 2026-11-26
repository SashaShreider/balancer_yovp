from __future__ import annotations

import asyncio
import json
import statistics
import time
from collections import Counter

import aiohttp


async def run_load(
    url: str,
    requests: int,
    concurrency: int,
    slow_every: int = 5,
    slow_delay_ms: float = 600,
) -> dict:
    """Отправляет N запросов и возвращает краткую сводку."""
    results: list[dict] = []
    semaphore = asyncio.Semaphore(concurrency)

    async with aiohttp.ClientSession() as session:
        async def one(number: int) -> None:
            async with semaphore:
                params = {"request_id": str(number)}
                if slow_every and number % slow_every == 0:
                    params["delay"] = f"{slow_delay_ms}ms"

                started = time.perf_counter()
                try:
                    async with session.get(
                        url.rstrip("/") + "/work",
                        params=params,
                        timeout=aiohttp.ClientTimeout(total=10),
                    ) as response:
                        body = await response.read()
                        latency_ms = (time.perf_counter() - started) * 1000
                        backend = None
                        try:
                            backend = json.loads(body).get("backend_id")
                        except (ValueError, AttributeError):
                            pass
                        results.append(
                            {
                                "status": response.status,
                                "backend": backend,
                                "latency_ms": latency_ms,
                            }
                        )
                except Exception:
                    results.append(
                        {
                            "status": 0,
                            "backend": None,
                            "latency_ms": (time.perf_counter() - started) * 1000,
                        }
                    )

        await asyncio.gather(*(one(number) for number in range(1, requests + 1)))

    statuses = Counter(str(item["status"]) for item in results)
    backends = Counter(item["backend"] for item in results if item["backend"])
    latencies = [item["latency_ms"] for item in results if item["status"] != 0]

    return {
        "total": len(results),
        "statuses": dict(statuses),
        "backends": dict(backends),
        "mean_ms": round(statistics.fmean(latencies), 1) if latencies else None,
        "median_ms": round(statistics.median(latencies), 1) if latencies else None,
    }
