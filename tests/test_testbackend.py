from __future__ import annotations

import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer

from testbackend.server import create_app


@pytest.mark.asyncio
async def test_health_reports_state_and_delay() -> None:
    async with TestClient(TestServer(create_app("A", 50))) as client:
        response = await client.get("/health")
        assert response.status == 200
        data = await response.json()
        assert data["backend_id"] == "A"
        assert data["healthy"] is True
        assert data["delay_ms"] == 50


@pytest.mark.asyncio
async def test_control_toggles_health_and_delay() -> None:
    async with TestClient(TestServer(create_app("A", 50))) as client:
        response = await client.post("/_control", json={"healthy": False})
        assert response.status == 200
        down = await client.get("/health")
        assert down.status == 503
        assert (await down.json())["healthy"] is False

        await client.post("/_control", json={"delay_ms": 120})
        up = await client.get("/health")
        assert up.status == 503
        assert (await up.json())["delay_ms"] == 120


@pytest.mark.asyncio
async def test_work_returns_request_and_backend() -> None:
    async with TestClient(TestServer(create_app("B", 10))) as client:
        response = await client.get(
            "/work", params={"request_id": "42", "delay": "5ms"}
        )
        assert response.status == 200
        data = await response.json()
        assert data["request_id"] == "42"
        assert data["backend_id"] == "B"
        assert data["delay_ms"] == 5


@pytest.mark.asyncio
async def test_work_can_return_error_status() -> None:
    async with TestClient(TestServer(create_app("A", 10))) as client:
        response = await client.get(
            "/work", params={"request_id": "1", "status": 500}
        )
        assert response.status == 500
        assert (await response.json())["request_id"] == "1"


@pytest.mark.asyncio
async def test_restart_requires_callback() -> None:
    async with TestClient(TestServer(create_app("A", 10))) as client:
        response = await client.post("/_control/restart")
        assert response.status == 400


@pytest.mark.asyncio
async def test_restart_calls_callback() -> None:
    restarted = asyncio.Event()

    async def restart() -> None:
        restarted.set()

    app = create_app("A", 10, restart)
    async with TestClient(TestServer(app)) as client:
        response = await client.post("/_control/restart")
        assert response.status == 200
        await asyncio.wait_for(restarted.wait(), timeout=1)
