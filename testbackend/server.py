from __future__ import annotations

import asyncio
import os
import re

from aiohttp import web


def parse_delay(value: str | None, default_ms: float) -> float:
    if not value:
        return default_ms
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(ms|s)?", str(value).strip())
    if not match:
        raise ValueError(f"invalid delay: {value!r}")
    number = float(match.group(1))
    return number * 1000 if match.group(2) == "s" else number


def create_app(
    backend_id: str,
    delay_ms: float,
    restart_command: list[str] | None = None,
) -> web.Application:
    state = {"healthy": True, "delay_ms": float(delay_ms)}

    async def work(request: web.Request) -> web.Response:
        request_id = request.query.get("request_id", "")
        try:
            delay = parse_delay(request.query.get("delay"), state["delay_ms"])
            status = int(request.query.get("status", 200))
        except ValueError:
            return web.Response(status=400, text="invalid delay or status")

        await asyncio.sleep(delay / 1000)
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
            {
                "status": "ok" if healthy else "down",
                "backend_id": backend_id,
                "healthy": healthy,
                "delay_ms": state["delay_ms"],
            },
            status=200 if healthy else 503,
        )

    async def control(request: web.Request) -> web.Response:
        data = await request.json()
        if "healthy" in data:
            state["healthy"] = bool(data["healthy"])
        if "delay_ms" in data:
            state["delay_ms"] = float(data["delay_ms"])
        return web.json_response(state)

    async def restart(request: web.Request) -> web.Response:
        if restart_command is None:
            return web.json_response(
                {"status": "unsupported"}, status=400
            )

        async def replace_process() -> None:
            # Даём ответу уйти клиенту и только затем заменяем процесс.
            await asyncio.sleep(0.3)
            os.execv(restart_command[0], restart_command)

        asyncio.create_task(replace_process())
        return web.json_response({"status": "restarting"})

    app = web.Application()
    app.router.add_get("/work", work)
    app.router.add_get("/health", health)
    app.router.add_post("/_control", control)
    app.router.add_post("/_control/restart", restart)
    return app
