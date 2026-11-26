from __future__ import annotations

import asyncio
import time

import aiohttp

from .config import Config
from .pool import Backend, Pool


class Health:
    """Периодические /health и пробы /work перед допуском сервера."""

    def __init__(
        self,
        pool: Pool,
        cfg: Config,
        session: aiohttp.ClientSession,
    ):
        self.pool = pool
        self.cfg = cfg
        self.session = session
        self.stopping = False
        self.suspended = False
        self.tasks: list[asyncio.Task] = []
        self.probe_tasks: set[asyncio.Task] = set()

    def suspend(self) -> None:
        """Останавливает проверки на время сброса сценария."""
        self.suspended = True

    def resume(self) -> None:
        self.suspended = False

    async def wait_probes(self) -> None:
        tasks = list(self.probe_tasks)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def check(self, backend: Backend) -> bool:
        try:
            async with self.session.get(
                backend.spec.url + "/health",
                timeout=aiohttp.ClientTimeout(total=self.cfg.health_timeout),
            ) as response:
                try:
                    data = await response.json()
                except Exception:
                    data = {}
                backend.healthy = bool(
                    data.get("healthy", response.status == 200)
                )
                delay = data.get("delay_ms")
                if delay is not None:
                    try:
                        backend.base_delay_ms = float(delay)
                    except (TypeError, ValueError):
                        pass
                return response.status == 200
        except Exception:
            backend.healthy = False
            return False

    async def initial(self) -> None:
        for backend in self.pool.backends:
            if await self.check(backend):
                await self.probe(backend)
            else:
                self.pool.record_health(backend, False)

    async def probe(self, backend: Backend) -> None:
        if not self.pool.begin_probe(backend):
            return
        url = (
            f"{backend.spec.url}/work"
            f"?request_id=probe-{backend.spec.id}-{backend.probe_count}"
        )
        started = time.perf_counter()
        try:
            async with self.session.get(
                url,
                timeout=aiohttp.ClientTimeout(total=self.cfg.request_timeout),
            ) as response:
                await response.read()
                ok = response.status == 200
                measured_ms = (time.perf_counter() - started) * 1000
        except Exception:
            ok = False
            measured_ms = (time.perf_counter() - started) * 1000
        self.pool.finish_probe(backend, ok, measured_ms)

    async def run(self) -> None:
        self.tasks = [
            asyncio.create_task(self._loop(backend))
            for backend in self.pool.backends
        ]

    async def _loop(self, backend: Backend) -> None:
        while not self.stopping:
            await asyncio.sleep(self.cfg.health_interval)
            if self.stopping:
                break
            if self.suspended:
                continue
            ok = await self.check(backend)
            if self.suspended or self.stopping:
                continue
            if self.pool.record_health(backend, ok) and not self.stopping:
                task = asyncio.create_task(self.probe(backend))
                self.probe_tasks.add(task)
                task.add_done_callback(self.probe_tasks.discard)

    async def stop(self) -> None:
        self.stopping = True
        for task in self.tasks:
            task.cancel()
        for task in list(self.probe_tasks):
            task.cancel()
        await asyncio.gather(*self.tasks, *self.probe_tasks, return_exceptions=True)
