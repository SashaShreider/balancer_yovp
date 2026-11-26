from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys

from aiohttp import web

from .server import create_app, parse_delay


async def serve(backend_id: str, port: int, delay: str) -> None:
    restart_command = [sys.executable, "-m", "testbackend", *sys.argv[1:]]
    runner: web.AppRunner | None = None

    async def restart() -> None:
        # Даём ответу уйти клиенту, освобождаем порт и запускаем новый
        # процесс. os.execv здесь не подходит: на Windows он не экранирует
        # пробелы в пути к интерпретатору.
        await asyncio.sleep(0.3)
        if runner is not None:
            await runner.cleanup()
        await asyncio.sleep(0.1)
        subprocess.Popen(restart_command, cwd=os.getcwd(), close_fds=True)
        os._exit(0)

    app = create_app(backend_id, parse_delay(delay, 0), restart)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", port)
    await site.start()
    print(
        f"{backend_id}: http://127.0.0.1:{port}, delay={delay}",
        flush=True,
    )
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


def main() -> None:
    parser = argparse.ArgumentParser(description="Test backend")
    parser.add_argument("--id", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--delay", default="100ms")
    args = parser.parse_args()

    try:
        asyncio.run(serve(args.id, args.port, args.delay))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
