from __future__ import annotations

import asyncio
import time
from pathlib import Path

from aiohttp import ClientTimeout, web

from .actions import (
    cancel_calibrations,
    measure,
    reprobe_backend,
    start_calibration,
)
from .scenarios import ScenarioRunner
from .timeline import timeline_lifespan

STATIC = Path(__file__).with_name("static")


def _find_backend(app: web.Application, backend_id: str):
    for backend in app["pool"].backends:
        if backend.spec.id == backend_id:
            return backend
    raise web.HTTPNotFound(text=f"unknown backend: {backend_id}")


async def index(request: web.Request) -> web.Response:
    return web.FileResponse(STATIC / "index.html")


async def state(request: web.Request) -> web.Response:
    app = request.app
    data = app["pool"].snapshot()
    data["logs"] = list(app["log"].recent)
    data["timeline"] = app["timeline"].snapshot(app["log"].graph_events)
    data["scenarios"] = app["scenarios"].state()
    return web.json_response(data)


async def run_scenario(request: web.Request) -> web.Response:
    scenario_id = request.match_info["scenario_id"]
    return web.json_response(
        await request.app["scenarios"].start(scenario_id)
    )


async def clear_logs(request: web.Request) -> web.Response:
    request.app["log"].clear()
    return web.json_response({"ok": True})


async def reset_view(request: web.Request) -> web.Response:
    app = request.app
    await app["scenarios"].cancel()
    cancel_calibrations(app)
    deadline = time.monotonic() + 1.0
    while app["pool"].active_count() > 0 and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    app["log"].clear()
    app["timeline"].reset()
    return web.json_response({"ok": True})


async def _control(
    app: web.Application,
    backend,
    payload: dict,
) -> None:
    try:
        async with app["session"].post(
            backend.spec.url + "/_control",
            json=payload,
            timeout=ClientTimeout(total=app["config"].request_timeout),
        ) as response:
            await response.read()
            if response.status != 200:
                raise web.HTTPBadGateway(
                    text=f"backend returned {response.status}"
                )
    except web.HTTPException:
        raise
    except Exception as exc:
        raise web.HTTPBadGateway(text=str(exc)) from exc


async def backend_health(request: web.Request) -> web.Response:
    backend = _find_backend(request.app, request.match_info["backend_id"])
    data = await request.json()
    healthy = data.get("healthy")
    if not isinstance(healthy, bool):
        raise web.HTTPBadRequest(text="healthy must be boolean")
    await _control(request.app, backend, {"healthy": healthy})
    return web.json_response({"ok": True, "healthy": healthy})


async def backend_delay(request: web.Request) -> web.Response:
    backend = _find_backend(request.app, request.match_info["backend_id"])
    data = await request.json()
    try:
        delay_ms = float(data["delay_ms"])
    except (KeyError, TypeError, ValueError):
        raise web.HTTPBadRequest(text="delay_ms must be a number") from None
    if delay_ms < 0:
        raise web.HTTPBadRequest(text="delay_ms must be non-negative")
    await _control(request.app, backend, {"delay_ms": delay_ms})
    backend.base_delay_ms = delay_ms
    ok, measured_ms = await measure(
        backend,
        request.app["session"],
        request.app["config"].request_timeout,
    )
    if ok:
        request.app["pool"].record_measurement(backend, measured_ms)
        if backend.available:
            start_calibration(request.app, backend)
    return web.json_response(
        {
            "ok": ok,
            "delay_ms": delay_ms,
            "estimate_ms": (
                round(backend.estimate_ms, 1)
                if backend.estimate_ms is not None
                else None
            ),
        }
    )


async def backend_probe(request: web.Request) -> web.Response:
    backend = _find_backend(request.app, request.match_info["backend_id"])
    ok = await reprobe_backend(request.app, backend)
    return web.json_response({"ok": ok})


async def probe_all(request: web.Request) -> web.Response:
    app = request.app
    results = {}
    for backend in app["pool"].backends:
        results[backend.spec.id] = await reprobe_backend(app, backend)
    return web.json_response(results)


async def set_alpha(request: web.Request) -> web.Response:
    data = await request.json()
    try:
        alpha = float(data["alpha"])
    except (KeyError, TypeError, ValueError):
        raise web.HTTPBadRequest(text="alpha must be a number") from None
    if not 0 < alpha <= 1:
        raise web.HTTPBadRequest(text="alpha must be in (0, 1]")
    request.app["pool"].set_alpha(alpha)
    return web.json_response({"alpha": alpha})


def setup_ui(app: web.Application) -> None:
    app["scenarios"] = ScenarioRunner(app)
    app.cleanup_ctx.append(timeline_lifespan)
    app.router.add_get("/", index)
    app.router.add_get("/ui", index)
    app.router.add_get("/ui/state", state)
    app.router.add_post("/ui/backend/{backend_id}/health", backend_health)
    app.router.add_post("/ui/backend/{backend_id}/delay", backend_delay)
    app.router.add_post("/ui/backend/{backend_id}/probe", backend_probe)
    app.router.add_post("/ui/probe-all", probe_all)
    app.router.add_post("/ui/alpha", set_alpha)
    app.router.add_post("/ui/logs/clear", clear_logs)
    app.router.add_post("/ui/reset-view", reset_view)
    app.router.add_post("/ui/scenario/{scenario_id}", run_scenario)
    app.router.add_static("/ui/static", STATIC)
