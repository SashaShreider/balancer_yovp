"""Быстрые проверки формулы и выбора Least Time для отчёта.

Запуск из корня репозитория:
    python report/checks.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from balancer.config import BackendSpec
from balancer.pool import Backend
from balancer.strategy import LeastTime


def make_backend(
    backend_id: str,
    estimate: float | None,
    available: bool = True,
) -> Backend:
    return Backend(
        spec=BackendSpec(backend_id, f"http://127.0.0.1:900{backend_id}"),
        estimate_ms=estimate,
        available=available,
    )


def collect_checks() -> list[tuple[str, bool, str]]:
    checks: list[tuple[str, bool, str]] = []

    backend = make_backend("A", 100.0)
    LeastTime(alpha=0.2).on_result(backend, 200, 300.0)
    checks.append(
        (
            "Сглаживание 100 мс + 300 мс, α=0,2",
            abs(backend.estimate_ms - 140.0) < 1e-9,
            f"{backend.estimate_ms:.1f} мс",
        )
    )

    backends = [
        make_backend("A", 100.0),
        make_backend("B", 200.0),
        make_backend("C", 300.0),
    ]
    selected, mode = LeastTime(alpha=0.2).select(backends, 1)
    checks.append(
        (
            "При равных условиях выбирается A",
            selected is backends[0] and mode == "normal",
            f"{selected.spec.id}, {mode}",
        )
    )

    strategy = LeastTime(alpha=0.2, probe_every=10)
    cyclic = [
        make_backend("A", 10.0),
        make_backend("B", 20.0),
        make_backend("C", 30.0),
    ]
    order = []
    for seq in (10, 20, 30, 40):
        selected, mode = strategy.select(cyclic, seq)
        order.append(f"{selected.spec.id}/{mode}")
    checks.append(
        (
            "Каждое 10-е назначение — циклический обход",
            order == ["A/cyclic", "B/cyclic", "C/cyclic", "A/cyclic"],
            ", ".join(order),
        )
    )

    strategy = LeastTime(alpha=0.2, probe_every=10)
    strategy.select(cyclic, 10)
    cyclic[1].available = False
    selected, mode = strategy.select(cyclic, 20)
    checks.append(
        (
            "Недоступный сервер пропускается в цикле",
            selected is cyclic[2] and mode == "cyclic",
            f"{selected.spec.id}, {mode}",
        )
    )

    backend = make_backend("A", 100.0)
    LeastTime(alpha=0.2).on_result(backend, 500, 300.0)
    checks.append(
        (
            "Ошибка 500 не меняет оценку",
            backend.estimate_ms == 100.0,
            f"{backend.estimate_ms:.1f} мс",
        )
    )

    backend = make_backend("A", None)
    LeastTime(alpha=0.2).on_probe(backend, 250.0)
    checks.append(
        (
            "Успешная проба задаёт начальную оценку",
            backend.estimate_ms == 250.0,
            f"{backend.estimate_ms:.1f} мс",
        )
    )

    return checks


def run() -> int:
    checks = collect_checks()
    print("Проверка | Результат | Получено")
    print("---|---|---")
    for name, ok, value in checks:
        print(f"{name} | {'OK' if ok else 'FAIL'} | {value}")
    return 0 if all(ok for _, ok, _ in checks) else 1


if __name__ == "__main__":
    raise SystemExit(run())
