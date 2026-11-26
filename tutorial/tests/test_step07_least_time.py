from __future__ import annotations

import pytest

from step07_least_time import Backend, LeastTime


def make_strategy(
    a: float = 50,
    b: float = 100,
    c: float = 150,
    alpha: float = 0.2,
) -> tuple[LeastTime, list[Backend]]:
    backends = [
        Backend("A", estimate_ms=a),
        Backend("B", estimate_ms=b),
        Backend("C", estimate_ms=c),
    ]
    return LeastTime(backends, alpha=alpha), backends


def test_normal_choice_is_min_estimate() -> None:
    strategy, _ = make_strategy()
    assert strategy.select(1).id == "A"


def test_tie_breaks_by_config_order() -> None:
    strategy, _ = make_strategy(a=50, b=50)
    assert strategy.select(1).id == "A"


def test_smoothing_alpha_02() -> None:
    strategy, _ = make_strategy()
    backend = Backend("D", estimate_ms=100)
    strategy.on_result(backend, 200, 300)
    assert backend.estimate_ms == pytest.approx(140)


def test_smoothing_alpha_08() -> None:
    strategy, _ = make_strategy(alpha=0.8)
    backend = Backend("D", estimate_ms=100)
    strategy.on_result(backend, 200, 300)
    assert backend.estimate_ms == pytest.approx(260)


def test_every_tenth_assignment_is_cyclic() -> None:
    strategy, _ = make_strategy()
    assert strategy.select(1).id == "A"    # обычный
    assert strategy.select(10).id == "A"   # циклический, указатель на A
    assert strategy.select(20).id == "B"   # следующий циклический


def test_cyclic_skips_unavailable() -> None:
    strategy, backends = make_strategy()
    backends[1].available = False  # B недоступен
    assert strategy.select(10).id == "A"
    assert strategy.select(20).id == "C"  # B пропущен
