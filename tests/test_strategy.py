from __future__ import annotations

import pytest

from balancer.config import BackendSpec
from balancer.pool import Backend
from balancer.strategy import LeastTime


def backend(backend_id: str, estimate: float | None, available: bool = True) -> Backend:
    return Backend(
        spec=BackendSpec(backend_id, f"http://127.0.0.1:900{backend_id}"),
        estimate_ms=estimate,
        available=available,
    )


def test_selects_minimum_estimate() -> None:
    backends = [backend("A", 50), backend("B", 100), backend("C", 150)]
    selected, mode = LeastTime().select(backends, 1)
    assert selected is backends[0]
    assert mode == "normal"


def test_tie_uses_config_order() -> None:
    backends = [backend("A", 50), backend("B", 50), backend("C", 150)]
    selected, mode = LeastTime().select(backends, 1)
    assert selected is backends[0]
    assert mode == "normal"


def test_smoothing_alpha_02() -> None:
    item = backend("A", 100)
    LeastTime(alpha=0.2).on_result(item, 200, 300)
    assert item.estimate_ms == pytest.approx(140)


def test_smoothing_alpha_08() -> None:
    item = backend("A", 100)
    LeastTime(alpha=0.8).on_result(item, 200, 300)
    assert item.estimate_ms == pytest.approx(260)


def test_first_result_sets_estimate() -> None:
    item = backend("A", None)
    LeastTime().on_result(item, 200, 75)
    assert item.estimate_ms == 75


def test_error_does_not_update_estimate() -> None:
    item = backend("A", 100)
    LeastTime().on_result(item, 500, 300)
    assert item.estimate_ms == 100


def test_probe_sets_initial_estimate() -> None:
    item = backend("A", None)
    LeastTime().on_probe(item, 250)
    assert item.estimate_ms == 250


def test_every_tenth_assignment_is_cyclic() -> None:
    backends = [backend("A", 10), backend("B", 20), backend("C", 30)]
    strategy = LeastTime(probe_every=10)
    assert strategy.select(backends, 10)[0] is backends[0]
    assert strategy.select(backends, 20)[0] is backends[1]
    assert strategy.select(backends, 30)[0] is backends[2]
    assert strategy.select(backends, 40)[0] is backends[0]


def test_cyclic_skips_unavailable() -> None:
    backends = [backend("A", 10), backend("B", 20), backend("C", 30)]
    strategy = LeastTime(probe_every=10)
    strategy.select(backends, 10)
    backends[1].available = False
    selected, mode = strategy.select(backends, 20)
    assert selected is backends[2]
    assert mode == "cyclic"


def test_no_backends() -> None:
    backends = [
        backend("A", 10, available=False),
        backend("B", 20, available=False),
        backend("C", 30, available=False),
    ]
    selected, mode = LeastTime().select(backends, 1)
    assert selected is None
    assert mode == "no_backends"
