from __future__ import annotations

from datetime import datetime

from aiohttp import web

from .actions import cancel_calibrations


class Timeline:
    """Ряды активных соединений и сглаженных оценок для графиков UI."""

    def __init__(self, pool):
        self.ids: list[str] = [backend.spec.id for backend in pool.backends]
        self.origin: datetime | None = None
        self.active = False

    def reset(self) -> None:
        self.origin = None
        self.active = False

    def start(self) -> None:
        if not self.active:
            self.active = True
            if self.origin is None:
                self.origin = datetime.now().astimezone()

    def freeze(self) -> None:
        self.active = False

    def snapshot(self, events) -> dict:
        if not events or self.origin is None:
            return {
                "ids": self.ids,
                "elapsed": 0.0,
                "samples": [],
                "estimates": [],
                "markers": [],
            }

        active = {backend: 0 for backend in self.ids}
        estimates = {backend: None for backend in self.ids}
        samples = []
        estimate_samples = []
        markers = []
        last_time = 0.0
        last_estimates: tuple | None = None

        def add_estimates(t: float) -> None:
            nonlocal last_estimates
            values = [estimates[key] for key in self.ids]
            key = tuple(
                round(value, 2) if value is not None else None
                for value in values
            )
            if key == last_estimates:
                return
            last_estimates = key
            estimate_samples.append(
                {"t": round(t, 3), "values": values}
            )

        for event in events:
            t = (datetime.fromisoformat(event["time"]) - self.origin).total_seconds()
            t = max(t, 0.0)
            last_time = max(last_time, t)
            msg = event.get("msg")
            if msg == "assignment":
                current = event.get("estimates_ms") or {}
                for backend in self.ids:
                    value = current.get(backend)
                    if value is not None:
                        estimates[backend] = value
                add_estimates(t)
                backend = event.get("backend")
                if backend in active:
                    active[backend] += 1
                    samples.append(
                        {
                            "t": round(t, 3),
                            "values": [active[key] for key in self.ids],
                        }
                    )
            elif msg == "estimate_update":
                backend = event.get("backend")
                value = event.get("new_ms")
                if backend in estimates and value is not None:
                    estimates[backend] = value
                    add_estimates(t)
            elif msg == "probe_ok":
                backend = event.get("backend")
                value = event.get("estimate_ms")
                if backend in estimates and value is not None:
                    estimates[backend] = value
                    add_estimates(t)
            elif msg == "request":
                backend = event.get("backend")
                if backend in active and "seq" in event:
                    active[backend] = max(0, active[backend] - 1)
                    samples.append(
                        {
                            "t": round(t, 3),
                            "values": [active[key] for key in self.ids],
                        }
                    )
            elif msg == "scenario_marker":
                markers.append(
                    {"t": round(t, 3), "label": event.get("label", "")}
                )

        return {
            "ids": self.ids,
            "elapsed": round(last_time, 3),
            "samples": samples,
            "estimates": estimate_samples,
            "markers": markers,
        }


async def timeline_lifespan(app: web.Application):
    app["timeline"] = Timeline(app["pool"])
    try:
        yield
    finally:
        cancel_calibrations(app)
        await app["scenarios"].stop()
