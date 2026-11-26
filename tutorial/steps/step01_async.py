r"""Шаг 1. Основы asyncio: корутины, await и gather.

Запуск из корня проекта:
    .\.venv\Scripts\python.exe tutorial\steps\step01_async.py
"""

from __future__ import annotations

import asyncio
import time

SERVERS = [("A", 0.3), ("B", 0.6), ("C", 0.9)]


async def fake_server(name: str, delay: float) -> str:
    """Имитация сервера: ждёт delay секунд и возвращает своё имя."""
    print(f"  {name}: start, delay={delay:.1f}s")
    # asyncio.sleep не блокирует event loop: пока эта корутина ждёт,
    # event loop может выполнять другие корутины.
    await asyncio.sleep(delay)
    print(f"  {name}: done")
    return name


async def blocking_server(name: str, delay: float) -> str:
    """Плохой вариант: time.sleep блокирует весь event loop."""
    print(f"  {name}: start (blocking), delay={delay:.1f}s")
    time.sleep(delay)
    print(f"  {name}: done (blocking)")
    return name


async def run_sequential() -> None:
    """Запускаем серверы по очереди: время складывается."""
    started = time.perf_counter()
    for name, delay in SERVERS:
        fake_server(name, delay)
    print(f"  total: {time.perf_counter() - started:.2f}s")


async def run_concurrent() -> None:
    """Запускаем все корутины сразу: время ≈ максимальной задержке."""
    started = time.perf_counter()
    # gather создаёт задачи и ждёт их все. Результаты возвращаются
    # в том же порядке, в котором переданы корутины.
    results = await asyncio.gather(
        *(fake_server(name, delay) for name, delay in SERVERS)
    )
    print(f"  total: {time.perf_counter() - started:.2f}s")
    print(f"  results: {results}")


async def main() -> None:
    print("=== sequential ===")
    await run_sequential()

    print("=== concurrent ===")
    await run_concurrent()

    print()
    print("Упражнение: замените fake_server на blocking_server в run_concurrent")
    print("и посмотрите, как изменится total.")


if __name__ == "__main__":
    asyncio.run(main())
