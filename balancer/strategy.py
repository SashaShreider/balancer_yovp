from __future__ import annotations

from .pool import Backend


class LeastTime:
    """Выбор сервера по наименьшей сглаженной оценке времени ответа."""

    def __init__(self, alpha: float = 0.2, probe_every: int = 10):
        self.alpha = alpha
        self.probe_every = probe_every
        self.cyclic_index = 0

    def select(
        self,
        backends: list[Backend],
        seq: int,
    ) -> tuple[Backend | None, str]:
        available = [backend for backend in backends if backend.available]
        if not available:
            return None, "no_backends"

        # Каждое N-е назначение идёт по кругу, чтобы измерить редкие серверы.
        if seq % self.probe_every == 0:
            for offset in range(len(backends)):
                index = (self.cyclic_index + offset) % len(backends)
                backend = backends[index]
                if backend.available:
                    self.cyclic_index = (index + 1) % len(backends)
                    return backend, "cyclic"

        # min возвращает первый минимальный элемент: при равенстве побеждает A.
        best = min(
            available,
            key=lambda backend: (
                backend.estimate_ms
                if backend.estimate_ms is not None
                else float("inf")
            ),
        )
        return best, "normal"

    def on_result(
        self,
        backend: Backend,
        status: int,
        measured_ms: float | None,
    ) -> None:
        # Оценка обновляется только после успешного HTTP 200.
        if status != 200 or measured_ms is None:
            return
        if backend.estimate_ms is None:
            backend.estimate_ms = measured_ms
        else:
            backend.estimate_ms = (
                self.alpha * measured_ms
                + (1 - self.alpha) * backend.estimate_ms
            )

    def on_probe(self, backend: Backend, measured_ms: float) -> None:
        # Успешная проба задаёт начальную оценку.
        backend.estimate_ms = measured_ms
