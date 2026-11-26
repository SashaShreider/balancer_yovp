"""Сбор данных для отчёта: запускает стек и прогоняет UI-сценарии.

Запуск из корня репозитория:
    python report/collect.py

Результаты складываются в report/data:
    <scenario>.json   — итог сценария и снимок timeline
    <scenario>.jsonl  — срез logs/balancer.jsonl за этот сценарий
"""

from __future__ import annotations

import asyncio
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "report" / "data"
SCENARIOS = ["baseline", "slow-a", "failover", "load", "alpha", "errors"]
PORTS = [8080, 9001, 9002, 9003]

sys.path.insert(0, str(ROOT))

import aiohttp

from balancer.config import load_config


def port_busy(port: int) -> bool:
    probe = socket.socket()
    try:
        return probe.connect_ex(("127.0.0.1", port)) == 0
    finally:
        probe.close()


def start_backend(name: str, port: int, delay: str) -> subprocess.Popen:
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "testbackend",
            "--id",
            name,
            "--port",
            str(port),
            "--delay",
            delay,
        ],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def kill_ports(ports: list[int]) -> None:
    output = subprocess.check_output(
        ["netstat", "-ano"], text=True, errors="ignore"
    )
    for line in output.splitlines():
        parts = line.split()
        if len(parts) < 5 or "LISTENING" not in line:
            continue
        for port in ports:
            if parts[1].endswith(f":{port}"):
                subprocess.run(
                    ["taskkill", "/PID", parts[-1], "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )


async def run() -> None:
    busy = [port for port in PORTS if port_busy(port)]
    if busy:
        raise SystemExit(f"ports already in use: {busy}")

    DATA.mkdir(parents=True, exist_ok=True)
    cfg = load_config(ROOT / "configs" / "balancer.yaml")
    log_path = ROOT / cfg.event_log
    log_path.parent.mkdir(parents=True, exist_ok=True)

    backends = [
        start_backend("A", 9001, "50ms"),
        start_backend("B", 9002, "100ms"),
        start_backend("C", 9003, "150ms"),
    ]
    balancer = subprocess.Popen(
        [sys.executable, "-m", "balancer", "--config", "configs/balancer.yaml"],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        await asyncio.sleep(2)
        async with aiohttp.ClientSession() as session:
            async def get_state() -> dict:
                async with session.get(
                    "http://127.0.0.1:8080/ui/state"
                ) as response:
                    response.raise_for_status()
                    return await response.json()

            deadline = time.monotonic() + 15
            while True:
                try:
                    initial = await get_state()
                    break
                except Exception:
                    if time.monotonic() > deadline:
                        raise
                    await asyncio.sleep(0.25)

            async def post(path: str, payload: dict | None = None) -> dict:
                async with session.post(
                    "http://127.0.0.1:8080" + path, json=payload
                ) as response:
                    response.raise_for_status()
                    return await response.json()

            print(
                "stack ready:",
                [backend["state"] for backend in initial["backends"]],
            )

            summary = {}
            for scenario_id in SCENARIOS:
                # Сценарий сам очищает журнал в начале; читаем файл целиком.
                await post(f"/ui/scenario/{scenario_id}")
                started = time.monotonic()
                while True:
                    state = await get_state()
                    current = state["scenarios"]
                    if current["status"] != "running":
                        break
                    if time.monotonic() - started > 90:
                        raise RuntimeError(f"scenario timeout: {scenario_id}")
                    await asyncio.sleep(0.5)

                if current["status"] != "done":
                    raise RuntimeError(
                        f"scenario {scenario_id}: {current['status']} "
                        f"{current['error']}"
                    )

                record = {
                    "id": scenario_id,
                    "elapsed": current["elapsed"],
                    "result": current["result"],
                    "timeline": state["timeline"],
                }
                (DATA / f"{scenario_id}.json").write_text(
                    json.dumps(record, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

                if log_path.exists():
                    (DATA / f"{scenario_id}.jsonl").write_bytes(
                        log_path.read_bytes()
                    )
                summary[scenario_id] = current["result"]
                print(
                    f"{scenario_id}: {current['elapsed']}s",
                    json.dumps(current["result"], ensure_ascii=False),
                )

            # Все серверы недоступны: после двух неудачных /health — 503.
            await post("/ui/logs/clear")
            for backend in initial["backends"]:
                await post(
                    f"/ui/backend/{backend['id']}/health",
                    {"healthy": False},
                )
            await asyncio.sleep(3)
            async with session.get(
                "http://127.0.0.1:8080/work",
                params={"request_id": "alldown-1"},
            ) as response:
                all_down = {
                    "status": response.status,
                    "body": await response.text(),
                }
            (DATA / "all-down.json").write_text(
                json.dumps(all_down, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            if log_path.exists():
                (DATA / "all-down.jsonl").write_bytes(log_path.read_bytes())
            print("all-down:", all_down["status"])

            for backend in initial["backends"]:
                await post(
                    f"/ui/backend/{backend['id']}/health",
                    {"healthy": True},
                )
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                state = await get_state()
                if all(item["available"] for item in state["backends"]):
                    break
                await asyncio.sleep(0.5)
            if not all(item["available"] for item in state["backends"]):
                await post("/ui/probe-all")
                await asyncio.sleep(1)

            # Остановка с активными запросами: они должны завершиться.
            await post("/ui/logs/clear")

            async def stop_request(number: int) -> dict:
                started = time.perf_counter()
                async with session.get(
                    "http://127.0.0.1:8080/work",
                    params={
                        "request_id": f"stop-{number}",
                        "delay": "1500ms",
                    },
                ) as response:
                    await response.read()
                    return {
                        "request_id": f"stop-{number}",
                        "status": response.status,
                        "ms": round(
                            (time.perf_counter() - started) * 1000, 1
                        ),
                    }

            requests = [
                asyncio.create_task(stop_request(number))
                for number in range(1, 6)
            ]
            await asyncio.sleep(0.4)
            await post("/_control/shutdown")
            shutdown_results = await asyncio.gather(*requests)
            (DATA / "shutdown.json").write_text(
                json.dumps(shutdown_results, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            if log_path.exists():
                (DATA / "shutdown.jsonl").write_bytes(log_path.read_bytes())
            print("shutdown requests:", [item["status"] for item in shutdown_results])

            summary["all_down"] = all_down
            summary["shutdown"] = shutdown_results
            (DATA / "summary.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            try:
                balancer.wait(timeout=10)
            except subprocess.TimeoutExpired:
                balancer.terminate()
                balancer.wait(timeout=3)
    finally:
        if balancer.poll() is None:
            balancer.terminate()
            try:
                balancer.wait(timeout=3)
            except subprocess.TimeoutExpired:
                balancer.kill()
        for process in backends:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
        kill_ports(PORTS)


if __name__ == "__main__":
    asyncio.run(run())
