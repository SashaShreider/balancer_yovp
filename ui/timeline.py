from __future__ import annotations

from datetime import datetime

from aiohttp import web

from .actions import cancel_calibrations


class Timeline:
    """Активные соединения по всем событиям assignment/request."""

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
                "markers": [],
            }

        active = {backend: 0 for backend in self.ids}
        samples = []
        markers = []
        last_time = 0.0

        for event in events:
            t = (datetime.fromisoformat(event["time"]) - self.origin).total_seconds()
            t = max(t, 0.0)
            last_time = max(last_time, t)
            msg = event.get("msg")
            if msg == "assignment":
                backend = event.get("backend")
                if backend in active:
                    active[backend] += 1
                    samples.append(
                        {
                            "t": round(t, 3),
                            "values": [active[key] for key in self.ids],
                        }
                    )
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
            "markers": markers,
        }


async def timeline_lifespan(app: web.Application):
    app["timeline"] = Timeline(app["pool"])
    try:
        yield
    finally:
        cancel_calibrations(app)
        await app["scenarios"].stop()
