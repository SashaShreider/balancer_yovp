from __future__ import annotations

import pytest

from balancer.config import BackendSpec
from balancer.events import EventLog
from balancer.pool import Pool
from balancer.strategy import LeastTime


@pytest.fixture
def pool(tmp_path):
    log = EventLog(tmp_path / "events.jsonl")
    strategy = LeastTime(alpha=0.2)
    result = Pool(
        [
            BackendSpec("A", "http://127.0.0.1:9001"),
            BackendSpec("B", "http://127.0.0.1:9002"),
            BackendSpec("C", "http://127.0.0.1:9003"),
        ],
        strategy,
        log,
        rise=2,
        fall=2,
    )
    for index, item in enumerate(result.backends):
        item.available = True
        item.estimate_ms = 50 + index * 50
    yield result
    log.close()


def test_select_reserves_slot_and_seq(pool) -> None:
    lease = pool.select("r1")
    assert lease is not None
    assert lease.backend.spec.id == "A"
    assert lease.seq == 1
    assert pool.seq == 1
    assert lease.backend.active == 1


def test_finish_releases_slot_and_smooths(pool) -> None:
    lease = pool.select("r1")
    assert lease is not None
    lease.finish(200, "ok", 100)
    assert lease.backend.active == 0
    assert lease.backend.estimate_ms == pytest.approx(60)


def test_finish_is_idempotent(pool) -> None:
    lease = pool.select("r1")
    assert lease is not None
    lease.finish(200, "ok", 100)
    estimate = lease.backend.estimate_ms
    lease.finish(200, "ok", 1000)
    assert lease.backend.active == 0
    assert lease.backend.estimate_ms == estimate


def test_health_fall_then_rise_requires_probe(pool) -> None:
    item = pool.backends[0]
    assert pool.record_health(item, False) is False
    assert pool.record_health(item, False) is False
    assert item.available is False
    assert pool.record_health(item, True) is False
    assert pool.record_health(item, True) is True


def test_probe_requires_unavailable_server(pool) -> None:
    item = pool.backends[0]
    assert pool.begin_probe(item) is False
    item.available = False
    assert pool.begin_probe(item) is True


def test_successful_probe_restores_server(pool) -> None:
    item = pool.backends[0]
    item.available = False
    assert pool.begin_probe(item) is True
    pool.finish_probe(item, True, 90)
    assert item.available is True
    assert item.estimate_ms == 90
    assert item.last_probe_ms == 90


def test_reset_returns_initial_state(pool) -> None:
    pool.select("r1")
    pool.reset()
    assert pool.seq == 0
    assert pool.strategy.cyclic_index == 0
    assert all(item.estimate_ms is None for item in pool.backends)
    assert all(item.available is False for item in pool.backends)


def test_snapshot_contains_ui_fields(pool) -> None:
    data = pool.snapshot()
    assert data["alpha"] == 0.2
    assert data["probe_every"] == 10
    assert data["backends"][0]["state"] == "UP"
    assert data["backends"][0]["estimate_ms"] == 50
