from __future__ import annotations

import asyncio
import time

import aiohttp
from aiohttp import web

from ui.routes import setup_ui

from .config import Config, parse_listen
from .events import EventLog
from .health import Health
from .pool import Pool
from .proxy import handle_work
from .strategy import LeastTime


async def lifespan(app: web.Application):
    """Пробы и health-циклы; после yield — корректное закрытие."""
    cfg: Config = app["config"]
    log: EventLog = app["log"]
    pool: Pool = app["pool"]

    log.emit(
        "balancer_started",
        listen=cfg.listen,
        alpha=cfg.alpha,
        probe_every=cfg.probe_every,
        backends=[backend.spec.id for backend in pool.backends],
    )

    session = aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(force_close=True, limit=0)
    )
    app["session"] = session
    health = Health(pool, cfg, session)
    app["health"] = health

    await health.initial()
    await health.run()
    print("Пробы завершены, балансировщик готов")

    yield

    await health.stop()
    await session.close()
    log.emit("balancer_stopped", backends=pool.snapshot()["backends"])
    log.close()


def create_app(cfg: Config) -> web.Application:
    log = EventLog(cfg.event_log)
    strategy = LeastTime(alpha=cfg.alpha, probe_every=cfg.probe_every)
    pool = Pool(
        cfg.backends,
        strategy,
        log,
        rise=cfg.rise,
        fall=cfg.fall,
    )

    app = web.Application()
    app["config"] = cfg
    app["log"] = log
    app["strategy"] = strategy
    app["pool"] = pool
    app["session"] = None
    app["health"] = None
    app["shutdown"] = asyncio.Event()
    app.cleanup_ctx.append(lifespan)
    app.router.add_get("/work", handle_work)
    app.router.add_post("/_control/shutdown", shutdown_handler)
    setup_ui(app)
    return app


async def shutdown_handler(request: web.Request) -> web.Response:
    """Локальный хук для демонстрации остановки без Ctrl+C."""
    request.app["shutdown"].set()
    return web.json_response({"status": "stopping"})


async def _stop(
    app: web.Application,
    runner: web.AppRunner,
    site: web.TCPSite,
    cfg: Config,
) -> None:
    """Перестать принимать новое, дождаться активных, закрыть всё."""
    app["log"].emit("shutting_down", timeout_s=cfg.shutdown_timeout)
    await site.stop()

    deadline = time.monotonic() + cfg.shutdown_timeout
    while app["pool"].active_count() > 0 and time.monotonic() < deadline:
        await asyncio.sleep(0.05)
    active = app["pool"].active_count()
    if active > 0:
        app["log"].emit("shutdown_timeout", active=active)

    await runner.cleanup()


async def run(cfg: Config) -> None:
    app = create_app(cfg)
    runner = web.AppRunner(app)
    await runner.setup()

    host, port = parse_listen(cfg.listen)
    site = web.TCPSite(runner, host, port)
    await site.start()
    print(f"Балансировщик: http://{cfg.listen}")
    print("Остановка: Ctrl+C")

    try:
        # Ctrl+C отменит ожидание, хук /_control/shutdown установит событие.
        await app["shutdown"].wait()
    except asyncio.CancelledError:
        pass
    finally:
        await _stop(app, runner, site, cfg)
