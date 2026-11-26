from __future__ import annotations

import asyncio
import json
import statistics
import time
from collections import Counter, deque

import aiohttp
from aiohttp import web

from .actions import cancel_calibrations, reprobe_backend

SCENARIOS = [
    {
        "id": "baseline",
        "name": "Базовое распределение",
        "description": (
            "Серверы перезапускаются, оценки сбрасываются. "
            "30 последовательных запросов: A должен получить почти все, "
            "B и C — по одному циклическому назначению."
        ),
        "duration": "≈ 4 с",
    },
    {
        "id": "slow-a",
        "name": "Замедление A",
        "description": (
            "Задержка A поднимается до 500 мс, выполняется проба. "
            "12 последовательных запросов должны уйти на B: "
            "оценка A становится выше."
        ),
        "duration": "≈ 8 с",
    },
    {
        "id": "failover",
        "name": "Отказ и возврат A",
        "description": (
            "Идёт нагрузка, самый быстрый сервер A выключается через 1,5 с "
            "и включается через 4,5 с. На графике видно, как его активные "
            "соединения падают до нуля, а после возврата восстанавливаются."
        ),
        "duration": "≈ 12 с",
    },
    {
        "id": "load",
        "name": "Нагрузочный опыт",
        "description": (
            "600 запросов, 20 параллельных, каждый пятый — 600 мс. "
            "Показывает распределение и максимальное число активных "
            "соединений на каждом сервере."
        ),
        "duration": "≈ 12 с",
    },
    {
        "id": "alpha",
        "name": "Сравнение α",
        "description": (
            "Две фазы по 300 запросов: α = 0,2 и α = 0,8. "
            "Перед каждой фазой оценки и seq сбрасываются. "
            "Сравниваются назначения, среднее и медиана."
        ),
        "duration": "≈ 25 с",
    },
    {
        "id": "errors",
        "name": "Ошибки 500 и 504",
        "description": (
            "Последовательно: обычный запрос, status=500 и delay=3s. "
            "Проверяет передачу 500 клиенту и тайм-аут 504 через 2 с."
        ),
        "duration": "≈ 4 с",
    },
]


class ScenarioError(RuntimeError):
    pass


class ScenarioRunner:
    """Автоматические демонстрационные сценарии для UI."""

    def __init__(self, app: web.Application):
        self.app = app
        self.task: asyncio.Task | None = None
        self.scenario_id: str | None = None
        self.status = "idle"
        self.step = ""
        self.error: str | None = None
        self.result: dict | None = None
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self.run_number = 0
        self.session: aiohttp.ClientSession | None = None

    def state(self) -> dict:
        elapsed = None
        if self.started_at is not None:
            end = self.finished_at or time.monotonic()
            elapsed = round(end - self.started_at, 1)
        return {
            "status": self.status,
            "id": self.scenario_id,
            "step": self.step,
            "error": self.error,
            "result": self.result,
            "elapsed": elapsed,
            "items": SCENARIOS,
        }

    async def start(self, scenario_id: str) -> dict:
        spec = next(
            (item for item in SCENARIOS if item["id"] == scenario_id),
            None,
        )
        if spec is None:
            raise web.HTTPNotFound(text=f"unknown scenario: {scenario_id}")
        if self.task is not None and not self.task.done():
            raise web.HTTPConflict(text="a scenario is already running")
        if self.app["pool"].active_count() > 0:
            raise web.HTTPConflict(text="balancer has active requests")

        self.run_number += 1
        self.scenario_id = scenario_id
        self.status = "running"
        self.step = "Подготовка"
        self.error = None
        self.result = None
        self.started_at = time.monotonic()
        self.finished_at = None
        self.task = asyncio.create_task(self._run(spec))
        return self.state()

    async def stop(self) -> None:
        if self.task is not None and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        self.status = "idle"

    async def cancel(self) -> None:
        task = self.task
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self.status = "idle"
        self.scenario_id = None
        self.step = ""
        self.error = None
        self.result = None
        self.started_at = None
        self.finished_at = None

    def _set_step(self, text: str) -> None:
        self.step = text

    def _mark(self, label: str) -> None:
        self.app["log"].emit(
            "scenario_marker",
            scenario=self.scenario_id,
            label=label,
        )

    async def _run(self, spec: dict) -> None:
        try:
            self.app["log"].clear()
            async with aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(force_close=True, limit=64)
            ) as session:
                self.session = session
                await self._reset_stack()
                self.app["timeline"].reset()
                self.app["timeline"].start()
                self.app["log"].emit(
                    "scenario",
                    scenario=spec["id"],
                    phase="started",
                )
                self._mark("Старт сценария")
                await self._dispatch(spec["id"])
                self.app["log"].emit(
                    "scenario",
                    scenario=spec["id"],
                    phase="finished",
                    result=self.result,
                )
            self.status = "done"
        except asyncio.CancelledError:
            self.status = "idle"
            raise
        except Exception as exc:
            self.status = "error"
            self.error = str(exc)
        finally:
            if self.status in ("done", "error"):
                self.app["timeline"].freeze()
            self.session = None
            self.finished_at = time.monotonic()
            self.step = ""

    async def _dispatch(self, scenario_id: str) -> None:
        handlers = {
            "baseline": self._baseline,
            "slow-a": self._slow_a,
            "failover": self._failover,
            "load": self._load_scenario,
            "alpha": self._alpha,
            "errors": self._errors,
        }
        await handlers[scenario_id]()

    def _backend(self, backend_id: str):
        for backend in self.app["pool"].backends:
            if backend.spec.id == backend_id:
                return backend
        raise ScenarioError(f"unknown backend: {backend_id}")

    async def _reset_stack(self) -> None:
        health = self.app["health"]
        pool = self.app["pool"]
        self._set_step("Остановка health-проверок")
        cancel_calibrations(self.app)
        health.suspend()
        try:
            await health.wait_probes()
            await self._wait_idle()
            self._set_step("Перезапуск тестовых серверов")
            await self._restart_backends()
            self._set_step("Ожидание /health")
            await self._wait_healthy()
            self._set_step("Сброс оценок и счётчиков")
            pool.reset()
            pool.set_alpha(self.app["config"].alpha)
            self._set_step("Пробы /work")
            if not await self._probe_all():
                raise ScenarioError("не все серверы прошли пробу")
        finally:
            health.resume()

    async def _wait_idle(self) -> None:
        deadline = time.monotonic() + 6
        while self.app["pool"].active_count() > 0:
            if time.monotonic() > deadline:
                raise ScenarioError("есть незавершённые запросы")
            await asyncio.sleep(0.1)

    async def _restart_backends(self) -> None:
        assert self.session is not None
        for backend in self.app["pool"].backends:
            try:
                async with self.session.post(
                    backend.spec.url + "/_control/restart",
                    timeout=aiohttp.ClientTimeout(total=3),
                ) as response:
                    await response.read()
                    if response.status != 200:
                        raise ScenarioError(
                            f"{backend.spec.id}: restart {response.status}"
                        )
            except ScenarioError:
                raise
            except Exception as exc:
                raise ScenarioError(
                    f"{backend.spec.id}: restart failed: {exc}"
                ) from exc
        await asyncio.sleep(0.5)

    async def _wait_healthy(self) -> None:
        health = self.app["health"]
        deadline = time.monotonic() + 10
        while True:
            checks = [
                await health.check(backend)
                for backend in self.app["pool"].backends
            ]
            if all(checks):
                return
            if time.monotonic() > deadline:
                raise ScenarioError("тестовые серверы не поднялись")
            await asyncio.sleep(0.2)

    async def _probe_all(self) -> bool:
        for backend in self.app["pool"].backends:
            if not await reprobe_backend(self.app, backend):
                return False
        return True

    async def _control(self, backend_id: str, payload: dict) -> None:
        assert self.session is not None
        backend = self._backend(backend_id)
        try:
            async with self.session.post(
                backend.spec.url + "/_control",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=3),
            ) as response:
                await response.read()
                if response.status != 200:
                    raise ScenarioError(
                        f"{backend_id}: control {response.status}"
                    )
        except ScenarioError:
            raise
        except Exception as exc:
            raise ScenarioError(
                f"{backend_id}: control failed: {exc}"
            ) from exc

    async def _load(
        self,
        count: int,
        concurrency: int,
        *,
        prefix: str,
        slow_every: int = 0,
        slow_delay_ms: int = 600,
        status: int | None = None,
        delay: str | None = None,
    ) -> list[dict]:
        assert self.session is not None
        base = f"http://{self.app['config'].listen}/work"
        numbers = deque(range(1, count + 1))
        results: list[dict] = []

        async def worker() -> None:
            while numbers:
                number = numbers.popleft()
                request_id = f"{prefix}-{self.run_number}-{number}"
                params = {"request_id": request_id}
                if delay is not None:
                    params["delay"] = delay
                elif slow_every and number % slow_every == 0:
                    params["delay"] = f"{slow_delay_ms}ms"
                if status is not None:
                    params["status"] = str(status)

                started = time.perf_counter()
                try:
                    async with self.session.get(
                        base,
                        params=params,
                        timeout=aiohttp.ClientTimeout(total=10),
                    ) as response:
                        body = await response.read()
                        try:
                            backend_id = json.loads(body)["backend_id"]
                        except Exception:
                            backend_id = ""
                        results.append(
                            {
                                "n": number,
                                "status": response.status,
                                "backend": backend_id,
                                "ms": round(
                                    (time.perf_counter() - started) * 1000, 1
                                ),
                            }
                        )
                except Exception as exc:
                    results.append(
                        {
                            "n": number,
                            "status": 0,
                            "backend": "",
                            "ms": round(
                                (time.perf_counter() - started) * 1000, 1
                            ),
                            "error": str(exc),
                        }
                    )

        await asyncio.gather(
            *(asyncio.create_task(worker()) for _ in range(concurrency))
        )
        results.sort(key=lambda item: item["n"])
        return results

    @staticmethod
    def _summary(results: list[dict]) -> dict:
        statuses = Counter(str(item["status"]) for item in results)
        backends = Counter(
            item["backend"] or "—"
            for item in results
            if item["status"] == 200
        )
        times = sorted(item["ms"] for item in results if item["status"] == 200)
        summary = {
            "total": len(results),
            "status_counts": dict(statuses),
            "backend_counts": dict(backends),
        }
        if times:
            summary.update(
                {
                    "mean_ms": round(statistics.mean(times), 1),
                    "median_ms": round(statistics.median(times), 1),
                    "max_ms": round(max(times), 1),
                }
            )
        return summary

    async def _baseline(self) -> None:
        self._set_step("30 последовательных запросов")
        results = await self._load(30, 1, prefix="baseline")
        self.result = self._summary(results)
        self.result["note"] = "Ожидается A ≈ 28, B = 1, C = 1"

    async def _slow_a(self) -> None:
        backend = self._backend("A")
        default_delay = backend.base_delay_ms
        self._set_step("Задержка A = 500 мс")
        await self._control("A", {"delay_ms": 500})
        self._mark("A замедлен")
        await reprobe_backend(self.app, backend)
        self._set_step("12 последовательных запросов")
        results = await self._load(12, 1, prefix="slow")
        self.result = self._summary(results)
        self.result["note"] = "Ожидается переход обычных запросов на B"
        self._set_step("Возврат задержки A")
        if default_delay is not None:
            await self._control("A", {"delay_ms": default_delay})
            await reprobe_backend(self.app, backend)
        self._mark("A восстановлен")

    async def _failover(self) -> None:
        self._set_step("Нагрузка 360 запросов, 8 параллельных")
        load = asyncio.create_task(
            self._load(360, 4, prefix="failover")
        )
        await asyncio.sleep(1.5)
        self._set_step("A выключен")
        await self._control("A", {"healthy": False})
        self._mark("A выключен")
        await asyncio.sleep(3.0)
        self._set_step("A включён")
        await self._control("A", {"healthy": True})
        self._mark("A возвращён")
        results = await load
        self.result = self._summary(results)
        self.result["note"] = (
            "Пока A исключён, его активные соединения падают до нуля"
        )

    async def _load_scenario(self) -> None:
        self._set_step("600 запросов, 20 параллельных, каждый 5-й медленный")
        results = await self._load(
            600,
            20,
            prefix="load",
            slow_every=5,
            slow_delay_ms=600,
        )
        self.result = self._summary(results)
        self.result["note"] = "Каждый пятый запрос обрабатывается 600 мс"

    async def _reset_pool(self) -> None:
        health = self.app["health"]
        health.suspend()
        try:
            await self._wait_idle()
            await health.wait_probes()
            self.app["pool"].reset()
            if not await self._probe_all():
                raise ScenarioError("не все серверы прошли пробу")
        finally:
            health.resume()

    async def _alpha(self) -> None:
        phases = []
        for alpha in (0.2, 0.8):
            self._set_step(f"Сброс оценок для α = {alpha}")
            await self._reset_pool()
            self.app["pool"].set_alpha(alpha)
            self._mark(f"α = {str(alpha).replace('.', ',')}")
            self._set_step(
                f"α = {alpha}: 300 запросов, 15 параллельных"
            )
            results = await self._load(
                300,
                15,
                prefix=f"alpha-{str(alpha).replace('.', '')}",
                slow_every=5,
                slow_delay_ms=600,
            )
            summary = self._summary(results)
            summary["alpha"] = alpha
            phases.append(summary)
        self.result = {"phases": phases}
        self.result["note"] = "Сравнение α = 0,2 и α = 0,8"

    async def _errors(self) -> None:
        requests = []
        for label, params in (
            ("обычный", {}),
            ("status=500", {"status": 500}),
            ("delay=3s", {"delay": "3000ms"}),
        ):
            self._set_step(f"Запрос: {label}")
            assert self.session is not None
            url = f"http://{self.app['config'].listen}/work"
            request_id = f"errors-{self.run_number}-{len(requests) + 1}"
            started = time.perf_counter()
            try:
                async with self.session.get(
                    url,
                    params={"request_id": request_id, **params},
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as response:
                    body = await response.read()
                    try:
                        backend_id = json.loads(body)["backend_id"]
                    except Exception:
                        backend_id = ""
                    status = response.status
                    error = None
            except Exception as exc:
                status = 0
                backend_id = ""
                error = str(exc)
            requests.append(
                {
                    "label": label,
                    "request_id": request_id,
                    "status": status,
                    "backend": backend_id,
                    "ms": round((time.perf_counter() - started) * 1000, 1),
                    "error": error,
                }
            )
            self._mark(label)
        self.result = {"requests": requests}
        self.result["note"] = "500 передаётся, delay=3s даёт 504 через 2 с"
