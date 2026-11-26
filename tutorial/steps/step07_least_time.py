r"""Шаг 7. Least Time без сети: чистый выбор сервера и сглаживание.

Запуск демонстрации:
    .\.venv\Scripts\python.exe tutorial\steps\step07_least_time.py

Запуск тестов:
    .\.venv\Scripts\python.exe -m pytest tutorial\tests -q
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Backend:
    id: str
    url: str = ""
    estimate_ms: float | None = None
    available: bool = True
    active: int = 0
    health_successes: int = 0
    health_failures: int = 0
    probing: bool = False


class LeastTime:
    """Выбор сервера с минимальной сглаженной оценкой времени ответа."""

    def __init__(
        self,
        backends: list[Backend],
        alpha: float = 0.2,
        probe_every: int = 10,
    ):
        self.backends = backends
        self.alpha = alpha
        self.probe_every = probe_every
        self.cyclic_index = 0

    def select(self, seq: int) -> Backend | None:
        """Возвращает сервер для назначения с номером seq.

        Обычный выбор — минимальная оценка. Каждое probe_every-е назначение
        идёт по кругу A -> B -> C, чтобы измерить редко выбираемые серверы.
        """
        available = [backend for backend in self.backends if backend.available]
        if not available:
            return None

        if seq % self.probe_every == 0:
            for offset in range(len(self.backends)):
                index = (self.cyclic_index + offset) % len(self.backends)
                backend = self.backends[index]
                if backend.available:
                    self.cyclic_index = (index + 1) % len(self.backends)
                    return backend

        # min возвращает первый минимальный элемент, поэтому при равенстве
        # побеждает A, затем B, затем C — порядок из списка backends.
        return min(
            available,
            key=lambda backend: (
                backend.estimate_ms
                if backend.estimate_ms is not None
                else float("inf")
            ),
        )

    def on_result(
        self,
        backend: Backend,
        status: int,
        measured_ms: float | None,
    ) -> None:
        """Обновляет оценку только после успешного HTTP 200."""
        if status != 200 or measured_ms is None:
            return

        if backend.estimate_ms is None:
            backend.estimate_ms = measured_ms
        else:
            # alpha — доля нового измерения: 0.2 = 20% нового, 80% старого.
            backend.estimate_ms = (
                self.alpha * measured_ms
                + (1 - self.alpha) * backend.estimate_ms
            )

    def on_probe(self, backend: Backend, measured_ms: float) -> None:
        """Успешная проба задаёт начальную оценку."""
        backend.estimate_ms = measured_ms


def main() -> None:
    backends = [
        Backend("A", estimate_ms=50),
        Backend("B", estimate_ms=100),
        Backend("C", estimate_ms=150),
    ]
    strategy = LeastTime(backends)

    print("seq 1  ->", strategy.select(1).id)   # обычный выбор: A
    print("seq 10 ->", strategy.select(10).id)  # циклический: A
    print("seq 20 ->", strategy.select(20).id)  # циклический: B

    demo = Backend("D", estimate_ms=100)
    strategy.on_result(demo, 200, 300)
    print("100 + 300, alpha=0.2 ->", demo.estimate_ms)  # 140


if __name__ == "__main__":
    main()
