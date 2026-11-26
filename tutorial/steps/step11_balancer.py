r"""Шаг 11. Конфиг, JSONL-журнал и корректная остановка.

Терминал 1 — серверы шага 4:
    .\.venv\Scripts\python.exe tutorial\steps\step04_servers.py

Терминал 2 — балансировщик:
    .\.venv\Scripts\python.exe tutorial\steps\step11_balancer.py --config configs\step11.yaml

Проверка:
    curl.exe -s "http://127.0.0.1:8080/work?request_id=1"
    Get-Content logs\step11.jsonl -Tail 5

Остановка: Ctrl+C или
    Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8080/_control/shutdown
"""

from __future__ import annotations

import argparse
import asyncio
import json
import signal
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import aiohttp
import yaml
from aiohttp import web

from step07_least_time import Backend, LeastTime
from step09_health import health_loop, probe_backend, stats


class ConfigError(ValueError):
    pass


def parse_duration(value) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if text.endswith("ms"):
        return float(text[:-2]) / 1000
    if text.endswith("s"):
        return float(text[:-1])
    return float(text)


def parse_listen(value: str) -> tuple[str, int]:
    host, _, port = str(value).rpartition(":")
    if not host or not port.isdigit():
        raise ConfigError(f"listen must be host:port, got {value!r}")
    return host, int(port)


def _duration(raw: dict, key: str, default: str) -> float:
    try:
        return parse_duration(raw.get(key, default))
    except (TypeError, ValueError):
        raise ConfigError(f"{key}: invalid duration") from None


def _integer(raw: dict, key: str, default: int) -> int:
    try:
        value = int(raw.get(key, default))
    except (TypeError, ValueError):
        raise ConfigError(f"{key}: must be an integer") from None
    if value < 1:
        raise ConfigError(f"{key}: must be at least 1")
    return value


@dataclass
class Config:
    listen: str
    backends: list[Backend]
    request_timeout: float = 2.0
    shutdown_timeout: float = 5.0
    alpha: float = 0.2
    probe_every: int = 10
    health_interval: float = 1.0
    health_timeout: float = 0.3
    fall: int = 2
    rise: int = 2
    event_log: Path = Path("logs/step11.jsonl")


def load_config(path: str | Path) -> Config:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ConfigError("config: must be a mapping")

    try:
        listen = str(raw["listen"])
        backends_raw = raw["backends"]
    except KeyError as exc:
        raise ConfigError(f"{exc.args[0]}: required") from None

    parse_listen(listen)
    if not isinstance(backends_raw, list) or not backends_raw:
        raise ConfigError("backends: at least one is required")

    backends: list[Backend] = []
    for index, item in enumerate(backends_raw):
        if not isinstance(item, dict):
            raise ConfigError(f"backends[{index}]: must be a mapping")
        backend_id = item.get("id")
        url = item.get("url")
        parsed = urlparse(url) if isinstance(url, str) else None
        if not isinstance(backend_id, str) or not backend_id:
            raise ConfigError(f"backends[{index}].id: required")
        if not parsed or parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ConfigError(f"backends[{index}].url: invalid http(s) URL")
        backends.append(
            Backend(backend_id, url.rstrip("/"), available=False)
        )

    ids = [backend.id for backend in backends]
    if len(ids) != len(set(ids)):
        raise ConfigError("backends: duplicate id")

    try:
        alpha = float(raw.get("alpha", 0.2))
    except (TypeError, ValueError):
        raise ConfigError("alpha: must be a number") from None
    if not 0 < alpha <= 1:
        raise ConfigError("alpha: must be in (0, 1]")

    health_interval = _duration(raw, "health_interval", "1s")
    health_timeout = _duration(raw, "health_timeout", "300ms")
    if health_timeout >= health_interval:
        raise ConfigError("health_timeout must be less than health_interval")

    return Config(
        listen=listen,
        backends=backends,
        request_timeout=_duration(raw, "request_timeout", "2s"),
        shutdown_timeout=_duration(raw, "shutdown_timeout", "5s"),
        alpha=alpha,
        probe_every=_integer(raw, "probe_every", 10),
        health_interval=health_interval,
        health_timeout=health_timeout,
        fall=_integer(raw, "fall", 2),
        rise=_integer(raw, "rise", 2),
        event_log=Path(raw.get("event_log", "logs/step11.jsonl")),
    )


class EventLog:
    """Простой JSONL-журнал: одна строка — одно событие."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.file = self.path.open("a", encoding="utf-8")

    def emit(self, msg: str, **fields) -> None:
        event = {
            "time": datetime.now().astimezone().isoformat(),
            "msg": msg,
            **fields,
        }
        self.file.write(json.dumps(event, ensure_ascii=False) + "\n")
        self.file.flush()

    def close(self) -> None:
        self.file.close()


async def lifespan(app: web.Application):
    log = EventLog(app["event_log_path"])
    app["log"] = log
    log.emit(
        "balancer_started",
        listen=app["listen"],
        backends=[backend.id for backend in app["backends"]],
    )

    session = aiohttp.ClientSession()
    app["session"] = session
    app["stopping"] = False
    app["tasks"] = set()

    await asyncio.gather(
        *(probe_backend(app, backend) for backend in app["backends"])
    )
    print("Начальные пробы завершены")

    for backend in app["backends"]:
        task = asyncio.create_task(health_loop(app, backend))
        app["tasks"].add(task)

    yield

    app["stopping"] = True
    for task in list(app["tasks"]):
        task.cancel()
    await asyncio.gather(*app["tasks"], return_exceptions=True)
    await session.close()
    log.emit(
        "balancer_stopped",
        backends=[
            {
                "id": backend.id,
                "available": backend.available,
                "estimate_ms": (
                    round(backend.estimate_ms, 1)
                    if backend.estimate_ms is not None
                    else None
                ),
            }
            for backend in app["backends"]
        ],
    )
    log.close()


async def handle_work(request: web.Request) -> web.Response:
    request_id = request.query.get("request_id")
    if not request_id:
        return web.Response(status=400, text="request_id is required")

    app = request.app
    next_seq = app["seq"] + 1
    backend = app["strategy"].select(next_seq)
    if backend is None:
        app["log"].emit(
            "request",
            request_id=request_id,
            status=503,
            result="no_backends",
        )
        return web.Response(status=503, text="no backends")
    app["seq"] = next_seq

    backend.active += 1
    url = f"{backend.url}/work?{request.query_string}"
    started = time.perf_counter()
    status, result = 502, "bad_gateway"

    try:
        async with app["session"].get(
            url,
            timeout=aiohttp.ClientTimeout(total=app["request_timeout"]),
        ) as upstream:
            body = await upstream.read()
            status = upstream.status
            content_type = upstream.content_type
            result = "ok" if status == 200 else "upstream_error"
    except asyncio.TimeoutError:
        status, result = 504, "timeout"
        body = b"timeout"
        content_type = "text/plain"
    except aiohttp.ClientError:
        status, result = 502, "bad_gateway"
        body = b"bad gateway"
        content_type = "text/plain"
    except asyncio.CancelledError:
        status, result = 499, "client_closed"
        raise
    finally:
        backend.active = max(0, backend.active - 1)
        duration_ms = (time.perf_counter() - started) * 1000
        app["strategy"].on_result(backend, status, duration_ms)
        app["log"].emit(
            "request",
            seq=next_seq,
            request_id=request_id,
            backend=backend.id,
            status=status,
            result=result,
            duration_ms=round(duration_ms, 2),
            active=backend.active,
        )

    return web.Response(status=status, body=body, content_type=content_type)


async def shutdown_handler(request: web.Request) -> web.Response:
    request.app["shutdown"].set()
    return web.json_response({"status": "stopping"})


def create_app(cfg: Config) -> web.Application:
    app = web.Application()
    app["listen"] = cfg.listen
    app["backends"] = cfg.backends
    app["strategy"] = LeastTime(
        cfg.backends,
        alpha=cfg.alpha,
        probe_every=cfg.probe_every,
    )
    app["seq"] = 0
    app["stopping"] = False
    app["tasks"] = set()
    app["health_interval"] = cfg.health_interval
    app["health_timeout"] = cfg.health_timeout
    app["fall"] = cfg.fall
    app["rise"] = cfg.rise
    app["request_timeout"] = cfg.request_timeout
    app["event_log_path"] = cfg.event_log
    app["shutdown"] = asyncio.Event()
    app.cleanup_ctx.append(lifespan)
    app.router.add_get("/work", handle_work)
    app.router.add_get("/_stats", stats)
    app.router.add_post("/_control/shutdown", shutdown_handler)
    return app


async def stop_app(
    app: web.Application,
    runner: web.AppRunner,
    site: web.TCPSite,
    cfg: Config,
) -> None:
    app["log"].emit("shutting_down", timeout_s=cfg.shutdown_timeout)
    await site.stop()

    deadline = time.monotonic() + cfg.shutdown_timeout
    while (
        sum(backend.active for backend in app["backends"]) > 0
        and time.monotonic() < deadline
    ):
        await asyncio.sleep(0.05)

    active = sum(backend.active for backend in app["backends"])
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
    print(f"Balancer: http://{cfg.listen}")
    print("Остановка: Ctrl+C")

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, app["shutdown"].set)
        except (NotImplementedError, RuntimeError):
            signal.signal(
                sig,
                lambda *_: loop.call_soon_threadsafe(app["shutdown"].set),
            )

    await app["shutdown"].wait()
    await stop_app(app, runner, site, cfg)


def main() -> None:
    parser = argparse.ArgumentParser(description="Tutorial balancer step 11")
    parser.add_argument("--config", default="configs/step11.yaml")
    args = parser.parse_args()

    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)

    asyncio.run(run(cfg))


if __name__ == "__main__":
    main()
