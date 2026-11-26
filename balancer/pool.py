from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .config import BackendSpec
from .events import EventLog

if TYPE_CHECKING:
    from .strategy import LeastTime


@dataclass
class Backend:
    spec: BackendSpec
    estimate_ms: float | None = None
    available: bool = False
    active: int = 0
    health_successes: int = 0
    health_failures: int = 0
    probing: bool = False
    probe_count: int = 0
    last_measured_ms: float | None = None
    last_probe_ms: float | None = None
    healthy: bool | None = None
    base_delay_ms: float | None = None


@dataclass
class Lease:
    pool: "Pool"
    backend: Backend
    seq: int
    request_id: str
    mode: str
    estimate_before: float | None
    done: bool = False

    def finish(self, status: int, result: str, duration_ms: float) -> None:
        # finish может быть вызван из finally и при отмене; второй вызов ничего не делает.
        if self.done:
            return
        self.done = True
        self.pool.finish(self, status, result, duration_ms)


class Pool:
    """Состояние серверов: оценки, доступность, активные запросы и seq."""

    def __init__(
        self,
        specs: list[BackendSpec],
        strategy: "LeastTime",
        log: EventLog,
        rise: int,
        fall: int,
    ):
        self.backends = [Backend(spec=spec) for spec in specs]
        self.strategy = strategy
        self.log = log
        self.rise = rise
        self.fall = fall
        self.seq = 0
        self.lock = threading.Lock()

    def _estimates(self) -> dict:
        return {
            backend.spec.id: (
                round(backend.estimate_ms, 2)
                if backend.estimate_ms is not None
                else None
            )
            for backend in self.backends
        }

    def select(self, request_id: str) -> Lease | None:
        # Под блокировкой только память; сеть начинается после возврата Lease.
        with self.lock:
            if not any(backend.available for backend in self.backends):
                return None
            next_seq = self.seq + 1
            backend, mode = self.strategy.select(self.backends, next_seq)
            if backend is None:
                return None
            self.seq = next_seq
            estimate_before = backend.estimate_ms
            backend.active += 1
            lease = Lease(
                self, backend, next_seq, request_id, mode, estimate_before
            )
            self.log.emit(
                "assignment",
                seq=next_seq,
                request_id=request_id,
                backend=backend.spec.id,
                mode=mode,
                estimates_ms=self._estimates(),
            )
            print(f"{next_seq}: {backend.spec.id} <- {request_id}")
            return lease

    def finish(
        self,
        lease: Lease,
        status: int,
        result: str,
        duration_ms: float,
    ) -> None:
        with self.lock:
            backend = lease.backend
            backend.active = max(0, backend.active - 1)
            old = backend.estimate_ms
            self.strategy.on_result(backend, status, duration_ms)
            new = backend.estimate_ms
            if status == 200:
                backend.last_measured_ms = duration_ms
            if status == 200 and new is not None:
                self.log.emit(
                    "estimate_update",
                    backend=backend.spec.id,
                    old_ms=round(old, 2) if old is not None else None,
                    measured_ms=round(duration_ms, 2),
                    new_ms=round(new, 2),
                    alpha=self.strategy.alpha,
                )
            self.log.emit(
                "request",
                seq=lease.seq,
                request_id=lease.request_id,
                backend=backend.spec.id,
                status=status,
                result=result,
                duration_ms=round(duration_ms, 2),
                mode=lease.mode,
                estimate_before_ms=(
                    round(lease.estimate_before, 2)
                    if lease.estimate_before is not None
                    else None
                ),
                estimate_after_ms=round(new, 2) if new is not None else None,
            )
            print(
                f"{lease.seq}: {backend.spec.id} {status} {result} "
                f"{duration_ms:.0f}ms active={backend.active}"
            )

    def record_measurement(self, backend: Backend, measured_ms: float) -> None:
        """Обновляет оценку после контрольного замера, не сбрасывая её."""
        with self.lock:
            old = backend.estimate_ms
            self.strategy.on_result(backend, 200, measured_ms)
            new = backend.estimate_ms
            backend.last_measured_ms = measured_ms
            if new is not None:
                self.log.emit(
                    "estimate_update",
                    backend=backend.spec.id,
                    old_ms=round(old, 2) if old is not None else None,
                    measured_ms=round(measured_ms, 2),
                    new_ms=round(new, 2),
                    alpha=self.strategy.alpha,
                )

    def record_health(self, backend: Backend, ok: bool) -> bool:
        """Обновляет health-счётчики. True — пора запускать пробу."""
        with self.lock:
            if ok:
                backend.health_successes += 1
                backend.health_failures = 0
            else:
                backend.health_failures += 1
                backend.health_successes = 0
                if backend.available and backend.health_failures >= self.fall:
                    backend.available = False
                    self.log.emit(
                        "backend_down",
                        backend=backend.spec.id,
                        failures=backend.health_failures,
                        active=backend.active,
                    )
                    print(
                        f"{backend.spec.id}: DOWN after {self.fall} failures "
                        f"(active={backend.active})"
                    )
            return (
                not backend.available
                and not backend.probing
                and backend.active == 0
                and backend.health_successes >= self.rise
            )

    def begin_probe(self, backend: Backend) -> bool:
        with self.lock:
            if backend.available or backend.probing:
                return False
            backend.probing = True
            backend.probe_count += 1
            return True

    def finish_probe(self, backend: Backend, ok: bool, measured_ms: float) -> None:
        with self.lock:
            backend.probing = False
            backend.last_probe_ms = measured_ms
            if ok:
                self.strategy.on_probe(backend, measured_ms)
                backend.last_measured_ms = measured_ms
                backend.available = True
                backend.health_failures = 0
                self.log.emit(
                    "probe_ok",
                    backend=backend.spec.id,
                    measured_ms=round(measured_ms, 2),
                    estimate_ms=round(backend.estimate_ms, 2),
                )
                self.log.emit(
                    "backend_up",
                    backend=backend.spec.id,
                    probe_ms=round(measured_ms, 2),
                )
                print(
                    f"{backend.spec.id}: probe OK, {measured_ms:.0f} ms -> UP"
                )
            else:
                backend.available = False
                backend.health_successes = 0
                self.log.emit(
                    "probe_failed",
                    backend=backend.spec.id,
                    measured_ms=round(measured_ms, 2),
                )
                print(
                    f"{backend.spec.id}: probe FAIL, {measured_ms:.0f} ms -> DOWN"
                )

    def active_count(self) -> int:
        with self.lock:
            return sum(backend.active for backend in self.backends)

    def set_alpha(self, alpha: float) -> None:
        with self.lock:
            self.strategy.alpha = alpha

    def reset(self) -> None:
        """Новое состояние алгоритма; активные запросы должны быть завершены."""
        with self.lock:
            self.seq = 0
            self.strategy.cyclic_index = 0
            for backend in self.backends:
                backend.estimate_ms = None
                backend.available = False
                backend.health_successes = 0
                backend.health_failures = 0
                backend.probing = False
                backend.probe_count = 0
                backend.last_measured_ms = None
                backend.last_probe_ms = None
                backend.healthy = None
                backend.base_delay_ms = None

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "seq": self.seq,
                "alpha": self.strategy.alpha,
                "probe_every": self.strategy.probe_every,
                "backends": [
                    {
                        "id": backend.spec.id,
                        "url": backend.spec.url,
                        "state": (
                            "PROBING"
                            if backend.probing
                            else "UP"
                            if backend.available
                            else "DRAINING"
                            if backend.active
                            else "DOWN"
                        ),
                        "available": backend.available,
                        "estimate_ms": (
                            round(backend.estimate_ms, 1)
                            if backend.estimate_ms is not None
                            else None
                        ),
                        "last_measured_ms": (
                            round(backend.last_measured_ms, 1)
                            if backend.last_measured_ms is not None
                            else None
                        ),
                        "last_probe_ms": (
                            round(backend.last_probe_ms, 1)
                            if backend.last_probe_ms is not None
                            else None
                        ),
                        "base_delay_ms": backend.base_delay_ms,
                        "healthy": backend.healthy,
                        "active": backend.active,
                        "health_successes": backend.health_successes,
                        "health_failures": backend.health_failures,
                    }
                    for backend in self.backends
                ],
            }
