from __future__ import annotations

import aiohttp
import pytest
from aiohttp.test_utils import TestServer

from balancer.config import BackendSpec, Config
from balancer.events import EventLog
from balancer.health import Health
from balancer.pool import Pool
from balancer.strategy import LeastTime
from testbackend.server import create_app


def make_stack(server: TestServer, tmp_path):
    log = EventLog(tmp_path / "events.jsonl")
    spec = BackendSpec("A", str(server.make_url("")).rstrip("/"))
    cfg = Config(
        listen="127.0.0.1:8080",
        backends=[spec],
        health_timeout=0.3,
        request_timeout=2,
    )
    pool = Pool([spec], LeastTime(), log, rise=2, fall=2)
    return cfg, pool, log


@pytest.mark.asyncio
async def test_check_and_probe_bring_server_up(tmp_path) -> None:
    server = TestServer(create_app("A", 10))
    await server.start_server()
    cfg, pool, log = make_stack(server, tmp_path)
    try:
        async with aiohttp.ClientSession() as session:
            health = Health(pool, cfg, session)
            backend = pool.backends[0]
            assert await health.check(backend) is True
            assert backend.healthy is True
            assert backend.base_delay_ms == 10
            await health.probe(backend)
            assert backend.available is True
            assert backend.estimate_ms is not None
            assert backend.estimate_ms >= 10
    finally:
        await server.close()
        log.close()


@pytest.mark.asyncio
async def test_failed_health_marks_backend_unhealthy(tmp_path) -> None:
    server = TestServer(create_app("A", 10))
    await server.start_server()
    cfg, pool, log = make_stack(server, tmp_path)
    try:
        async with aiohttp.ClientSession() as session:
            health = Health(pool, cfg, session)
            backend = pool.backends[0]
            async with session.post(
                str(server.make_url("/_control")),
                json={"healthy": False},
            ) as response:
                assert response.status == 200
            assert await health.check(backend) is False
            assert backend.healthy is False
    finally:
        await server.close()
        log.close()
