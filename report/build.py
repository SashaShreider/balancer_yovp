"""Сборка отчёта: графики, таблицы и HTML из report/data и report/report.md.

Запуск из корня репозитория:
    python report/build.py

Результат:
    report/figures/*.svg
    report/dist/report.html
"""

from __future__ import annotations

import json
import math
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = Path(__file__).resolve().parent
DATA = REPORT_DIR / "data"
FIGURES = REPORT_DIR / "figures"
DIST = REPORT_DIR / "dist"

sys.path.insert(0, str(ROOT))

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import markdown
from matplotlib.ticker import MaxNLocator

import diagrams
from checks import collect_checks

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 11,
        "axes.titlesize": 13,
        "axes.labelsize": 11,
        "legend.fontsize": 10,
        "svg.fonttype": "none",
    }
)

COLORS = {"A": "#1f77b4", "B": "#d62728", "C": "#2ca02c"}
BACKENDS = ["A", "B", "C"]


def read_json(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def read_events(name: str) -> list[dict]:
    path = DATA / name
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def event_time(event: dict) -> datetime:
    return datetime.fromisoformat(event["time"])


def scenario_start(events: list[dict]) -> datetime:
    for event in events:
        if event.get("msg") == "scenario" and event.get("phase") == "started":
            return event_time(event)
    return event_time(events[0])


def active_series(events: list[dict]) -> tuple[dict, list, float, dict]:
    start = scenario_start(events)
    active = {backend: 0 for backend in BACKENDS}
    series = {backend: [(0.0, 0)] for backend in BACKENDS}
    markers = []
    max_active = {backend: 0 for backend in BACKENDS}

    for event in events:
        t = (event_time(event) - start).total_seconds()
        if t < -0.05:
            continue
        msg = event.get("msg")
        if msg == "assignment" and event.get("backend") in active:
            backend = event["backend"]
            active[backend] += 1
            max_active[backend] = max(max_active[backend], active[backend])
            for key in BACKENDS:
                series[key].append((max(t, 0.0), active[key]))
        elif (
            msg == "request"
            and event.get("backend") in active
            and "seq" in event
        ):
            backend = event["backend"]
            active[backend] = max(0, active[backend] - 1)
            for key in BACKENDS:
                series[key].append((max(t, 0.0), active[key]))
        elif msg == "scenario_marker":
            markers.append((max(t, 0.0), event["label"]))

    end = max(
        [point[0] for values in series.values() for point in values] + [1.0]
    )
    for key in BACKENDS:
        series[key].append((end + 0.1, active[key]))
    return series, markers, end, max_active


def timeline_max(data: dict) -> dict:
    ids = data["timeline"]["ids"]
    maximum = {backend: 0 for backend in ids}
    for sample in data["timeline"]["samples"]:
        for index, backend in enumerate(ids):
            maximum[backend] = max(
                maximum[backend], sample["values"][index]
            )
    return maximum


def plot_active(
    data_name: str,
    figure_name: str,
    title: str,
    *,
    annotate: bool = True,
) -> dict:
    # Те же samples по 0,2 с, что отдаются графику в UI.
    data = read_json(data_name)
    timeline = data["timeline"]
    ids = timeline["ids"]
    samples = timeline["samples"]
    max_active = timeline_max(data)
    ymax = max(5, math.ceil(max(max_active.values()) / 5) * 5)

    fig, ax = plt.subplots(figsize=(10, 4.1))
    for backend_index, backend in enumerate(ids):
        xs = [sample["t"] for sample in samples]
        ys = [sample["values"][backend_index] for sample in samples]
        ax.step(
            xs,
            ys,
            where="post",
            label=f"Сервер {backend}",
            color=COLORS[backend],
            linewidth=1.8,
        )

    if annotate:
        for marker in timeline.get("markers", []):
            label = marker["label"]
            if label == "Старт сценария":
                continue
            ax.axvline(
                marker["t"],
                color="#374151",
                linestyle=(0, (4, 3)),
                linewidth=1,
            )
            ax.text(
                marker["t"],
                ymax * 0.97,
                label,
                ha="center",
                va="top",
                fontsize=9,
            )

    x_end = max((sample["t"] for sample in samples), default=1)
    ax.set_xlim(0, max(x_end, 1))
    ax.set_ylim(0, ymax)
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set_xlabel("Время от запуска сценария, с")
    ax.set_ylabel("Активные соединения")
    ax.grid(True, color="#e5e7eb", linewidth=0.8)
    ax.legend(loc="upper center", ncol=3, frameon=False, bbox_to_anchor=(0.5, 1.13))
    fig.tight_layout()
    FIGURES.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGURES / figure_name, format="svg", bbox_inches="tight")
    plt.close(fig)
    return max_active


def estimate_series(events: list[dict]) -> tuple[dict, list, float, dict]:
    start = scenario_start(events)
    series = {backend: [] for backend in BACKENDS}
    markers = []

    # Пробы перед стартом сценария задают начальные оценки.
    for event in events:
        if event.get("msg") != "probe_ok":
            continue
        t = (event_time(event) - start).total_seconds()
        if t > 0.05:
            break
        backend = event.get("backend")
        if backend in series and event.get("estimate_ms") is not None:
            series[backend] = [(0.0, float(event["estimate_ms"]))]

    for event in events:
        t = (event_time(event) - start).total_seconds()
        if t < -0.05:
            continue
        msg = event.get("msg")
        backend = event.get("backend")
        if msg == "probe_ok" and backend in series:
            value = event.get("estimate_ms")
        elif msg == "estimate_update" and backend in series:
            value = event.get("new_ms")
        elif msg == "scenario_marker":
            markers.append((max(t, 0.0), event["label"]))
            continue
        else:
            continue
        if value is not None:
            series[backend].append((max(t, 0.0), float(value)))

    end = max(
        [point[0] for values in series.values() for point in values] + [1.0]
    )
    final = {}
    for backend in BACKENDS:
        if series[backend]:
            final[backend] = series[backend][-1][1]
            series[backend].append((end + 0.1, series[backend][-1][1]))
    return series, markers, end, final


def plot_estimates(
    data_name: str,
    figure_name: str,
    title: str,
    *,
    annotate: bool = True,
) -> dict:
    events = read_events(data_name)
    series, markers, end, final = estimate_series(events)
    values = [value for points in series.values() for _, value in points]
    ymax = max(200, math.ceil(max(values, default=0) / 100) * 100)

    fig, ax = plt.subplots(figsize=(10, 4.1))
    for backend in BACKENDS:
        points = series[backend]
        if not points:
            continue
        ax.step(
            [point[0] for point in points],
            [point[1] for point in points],
            where="post",
            label=f"Сервер {backend}",
            color=COLORS[backend],
            linewidth=1.8,
        )

    if annotate:
        for t, label in markers:
            if label == "Старт сценария":
                continue
            ax.axvline(t, color="#374151", linestyle=(0, (4, 3)), linewidth=1)
            ax.text(
                t,
                ymax * 0.97,
                label,
                ha="center",
                va="top",
                fontsize=9,
            )

    x_end = max(
        point[0] for values in series.values() for point in values
    )
    ax.set_xlim(0, max(x_end, 1))
    ax.set_ylim(0, ymax)
    ax.set_xlabel("Время от запуска сценария, с")
    ax.set_ylabel("Сглаженная оценка, мс")
    ax.grid(True, color="#e5e7eb", linewidth=0.8)
    ax.legend(loc="upper center", ncol=3, frameon=False, bbox_to_anchor=(0.5, 1.13))
    fig.tight_layout()
    fig.savefig(FIGURES / figure_name, format="svg", bbox_inches="tight")
    plt.close(fig)
    return final


def plot_alpha_estimates() -> None:
    events = read_events("alpha.jsonl")
    start = scenario_start(events)
    marker_times = {}
    for event in events:
        if event.get("msg") != "scenario_marker":
            continue
        label = event.get("label", "")
        if label.startswith("α = "):
            marker_times[label] = (
                event_time(event) - start
            ).total_seconds()

    boundaries = [
        (0.2, marker_times.get("α = 0,2", 0.0), marker_times.get("α = 0,8", 0.0)),
        (0.8, marker_times.get("α = 0,8", 0.0), None),
    ]
    phases = []
    for alpha, begin, end in boundaries:
        series = {backend: [] for backend in BACKENDS}
        for event in events:
            if event.get("msg") != "probe_ok":
                continue
            t = (event_time(event) - start).total_seconds()
            if t > begin + 0.05:
                break
            backend = event.get("backend")
            if backend in series and event.get("estimate_ms") is not None:
                series[backend] = [(0.0, float(event["estimate_ms"]))]

        for event in events:
            t = (event_time(event) - start).total_seconds()
            if t < begin - 0.05:
                continue
            if end is not None and t > end + 0.05:
                break
            msg = event.get("msg")
            backend = event.get("backend")
            if backend not in series:
                continue
            if msg == "probe_ok":
                value = event.get("estimate_ms")
            elif msg == "estimate_update":
                value = event.get("new_ms")
            else:
                continue
            if value is not None:
                series[backend].append((max(t - begin, 0.0), float(value)))
        phases.append((alpha, series, end))

    values = [
        value
        for _, series, _ in phases
        for points in series.values()
        for _, value in points
    ]
    ymax = max(300, math.ceil(max(values, default=0) / 100) * 100)

    fig, axes = plt.subplots(
        1,
        2,
        figsize=(10, 3.8),
        sharey=True,
    )
    for ax, (alpha, series, end) in zip(axes, phases):
        for backend in BACKENDS:
            points = series[backend]
            if not points:
                continue
            ax.step(
                [point[0] for point in points],
                [point[1] for point in points],
                where="post",
                label=f"Сервер {backend}",
                color=COLORS[backend],
                linewidth=1.7,
            )
        x_end = max(
            [point[0] for values in series.values() for point in values]
            + [1.0]
        )
        ax.set_xlim(0, x_end)
        ax.set_ylim(0, ymax)
        ax.set_title(f"α = {alpha:.1f}".replace(".", ","), fontsize=12)
        ax.set_xlabel("Время фазы, с")
        ax.grid(True, color="#e5e7eb", linewidth=0.8)
    axes[0].set_ylabel("Сглаженная оценка, мс")
    axes[0].legend(loc="upper right", frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(
        FIGURES / "estimates-alpha.svg",
        format="svg",
        bbox_inches="tight",
    )
    plt.close(fig)


def plot_alpha() -> None:
    data = read_json("alpha.json")
    phases = data["result"]["phases"]
    labels = [f"α = {phase['alpha']:.1f}".replace(".", ",") for phase in phases]
    counts = {backend: [phase["backend_counts"].get(backend, 0) for phase in phases] for backend in BACKENDS}

    fig, (left, right) = plt.subplots(
        1,
        2,
        figsize=(10, 3.8),
        gridspec_kw={"width_ratios": [1, 1.15]},
    )
    x = list(range(len(phases)))
    bottom = [0] * len(phases)
    for backend in BACKENDS:
        left.bar(
            x,
            counts[backend],
            bottom=bottom,
            color=COLORS[backend],
            label=f"Сервер {backend}",
            width=0.55,
        )
        bottom = [a + b for a, b in zip(bottom, counts[backend])]
    for index, total in enumerate(bottom):
        left.text(index, total + 5, str(total), ha="center", va="bottom", fontsize=10)
    left.set_xticks(x, labels)
    left.set_ylabel("Назначения")
    left.set_ylim(0, max(bottom) * 1.18)
    left.grid(axis="y", color="#e5e7eb", linewidth=0.8)
    left.legend(loc="upper right", frameon=False, fontsize=9)

    metrics = {
        "Среднее": [phase.get("mean_ms", 0) for phase in phases],
        "Медиана": [phase.get("median_ms", 0) for phase in phases],
    }
    width = 0.28
    metric_colors = ["#64748b", "#0ea5e9"]
    for index, (name, values) in enumerate(metrics.items()):
        positions = [item + (index - 0.5) * width for item in x]
        right.bar(
            positions,
            values,
            width=width,
            label=name,
            color=metric_colors[index],
        )
        for position, value in zip(positions, values):
            right.text(
                position,
                value + 8,
                f"{value:.0f}",
                ha="center",
                va="bottom",
                fontsize=8,
            )
    right.set_xticks(x, labels)
    right.set_ylabel("Время ответа, мс")
    right.set_ylim(0, max(max(values) for values in metrics.values()) * 1.2)
    right.grid(axis="y", color="#e5e7eb", linewidth=0.8)
    right.legend(loc="upper right", frameon=False, fontsize=9)

    fig.tight_layout()
    fig.savefig(FIGURES / "alpha-compare.svg", format="svg", bbox_inches="tight")
    plt.close(fig)


def baseline_assignments_table() -> str:
    events = read_events("baseline.jsonl")
    rows = []
    for event in events:
        if event.get("msg") != "assignment":
            continue
        estimates = event.get("estimates_ms", {})
        rows.append(
            [
                event["seq"],
                event["request_id"],
                "цикл." if event.get("mode") == "cyclic" else "обычный",
                event["backend"],
                ", ".join(
                    "—"
                    if estimates.get(backend) is None
                    else f"{estimates[backend]:.1f}".replace(".", ",")
                    for backend in BACKENDS
                ),
            ]
        )
    return md_table(
        [
            "№",
            "request_id",
            "Режим",
            "Сервер",
            "Оценки A, B, C до выбора, мс",
        ],
        rows,
    )


def md_table(headers: list[str], rows: list[list]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join(["---"] * len(headers)) + "|",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(value) for value in row) + " |")
    return "\n".join(lines)


def counts_text(counts: dict) -> str:
    return ", ".join(
        f"{backend} — {counts.get(backend, 0)}" for backend in BACKENDS
    )


def first_assignments(
    data_name: str,
    limit: int = 12,
    skip: int = 0,
) -> list[dict]:
    events = read_events(data_name)
    start = scenario_start(events)
    result = []
    skipped = 0
    for event in events:
        if event.get("msg") != "assignment":
            continue
        if (event_time(event) - start).total_seconds() < -0.05:
            continue
        if skipped < skip:
            skipped += 1
            continue
        result.append(event)
        if len(result) >= limit:
            break
    return result


def probe_table() -> str:
    events = read_events("baseline.jsonl")
    start = scenario_start(events)
    estimates = {}
    for event in events:
        if event.get("msg") != "probe_ok":
            continue
        if (event_time(event) - start).total_seconds() > 0.05:
            continue
        estimates[event["backend"]] = event.get("estimate_ms")
    return md_table(
        ["Сервер", "Проба /work, мс", "Начальная оценка, мс"],
        [
            [
                backend,
                f"{estimates[backend]:.1f}".replace(".", ",")
                if estimates.get(backend) is not None
                else "—",
                f"{estimates[backend]:.1f}".replace(".", ",")
                if estimates.get(backend) is not None
                else "—",
            ]
            for backend in BACKENDS
        ],
    )


def build_tables() -> dict[str, str]:
    baseline = read_json("baseline.json")
    slow = read_json("slow-a.json")
    failover = read_json("failover.json")
    load = read_json("load.json")
    alpha = read_json("alpha.json")
    errors = read_json("errors.json")
    all_down = read_json("all-down.json")
    shutdown = read_json("shutdown.json")

    checks = collect_checks()
    checks_table = md_table(
        ["Проверка", "Результат", "Получено"],
        [
            [name, "OK" if ok else "FAIL", value]
            for name, ok, value in checks
        ],
    )

    load_result = load["result"]
    load_max = timeline_max(load)
    failover_max = timeline_max(failover)
    load_rows = [
        ["Назначения", *[load_result["backend_counts"].get(b, 0) for b in BACKENDS]],
        [
            "Доля",
            *[
                f"{load_result['backend_counts'].get(b, 0) / load_result['total'] * 100:.1f} %".replace(
                    ".", ","
                )
                for b in BACKENDS
            ],
        ],
        [
            "Успешные ответы",
            *[load_result["backend_counts"].get(b, 0) for b in BACKENDS],
        ],
        ["Наибольшее число активных", *[load_max.get(b, 0) for b in BACKENDS]],
    ]
    load_table = md_table(["Показатель", "A", "B", "C"], load_rows)

    assignments = [
        event
        for event in read_events("load.jsonl")
        if event.get("msg") == "assignment"
    ]
    start = next(
        (
            index
            for index, event in enumerate(assignments)
            if event.get("backend") != "A"
            and event.get("mode") == "normal"
        ),
        20,
    )
    first12 = assignments[start : start + 12]
    first12_table = md_table(
        [
            "№",
            "request_id",
            "Режим",
            "Сервер",
            "Оценки A, B, C до выбора, мс",
        ],
        [
            [
                event["seq"],
                event["request_id"],
                "цикл." if event.get("mode") == "cyclic" else "обычный",
                event["backend"],
                ", ".join(
                    "—"
                    if event["estimates_ms"].get(b) is None
                    else f"{event['estimates_ms'][b]:.1f}".replace(".", ",")
                    for b in BACKENDS
                ),
            ]
            for event in first12
        ],
    )

    alpha_rows = []
    for phase in alpha["result"]["phases"]:
        alpha_rows.append(
            [
                f"{phase['alpha']:.1f}".replace(".", ","),
                *[phase["backend_counts"].get(b, 0) for b in BACKENDS],
                f"{phase['mean_ms']:.1f}".replace(".", ",")
                if phase.get("mean_ms") is not None
                else "—",
                f"{phase['median_ms']:.1f}".replace(".", ",")
                if phase.get("median_ms") is not None
                else "—",
            ]
        )
    alpha_table = md_table(
        ["α", "A", "B", "C", "Среднее, мс", "Медиана, мс"],
        alpha_rows,
    )

    error_table = md_table(
        ["Запрос", "Код", "Сервер", "Длительность, мс"],
        [
            [
                item["label"],
                item["status"],
                item["backend"] or "—",
                f"{item['ms']:.1f}".replace(".", ","),
            ]
            for item in errors["result"]["requests"]
        ],
    )

    scenario_rows = [
        [item["name"], item["description"], item["duration"]]
        for item in __import__("ui.scenarios", fromlist=["SCENARIOS"]).SCENARIOS
    ]
    scenarios_table = md_table(
        ["Сценарий", "Что делает", "Длительность"], scenario_rows
    )

    shutdown_table = md_table(
        ["Запрос", "Код", "Длительность, мс"],
        [
            [
                item["request_id"],
                item["status"],
                f"{item['ms']:.1f}".replace(".", ","),
            ]
            for item in shutdown
        ],
    )

    phases = alpha["result"]["phases"]
    phase_02, phase_08 = phases[0], phases[1]
    return {
        "checks_table": checks_table,
        "probe_table": probe_table(),
        "baseline_assignments_table": baseline_assignments_table(),
        "load_table": load_table,
        "first12_table": first12_table,
        "alpha_table": alpha_table,
        "errors_table": error_table,
        "shutdown_table": shutdown_table,
        "scenarios_table": scenarios_table,
        "baseline_counts": counts_text(baseline["result"]["backend_counts"]),
        "baseline_mean": f"{baseline['result']['mean_ms']:.1f}".replace(".", ","),
        "baseline_median": f"{baseline['result']['median_ms']:.1f}".replace(".", ","),
        "slow_counts": counts_text(slow["result"]["backend_counts"]),
        "slow_mean": f"{slow['result']['mean_ms']:.1f}".replace(".", ","),
        "slow_max": f"{slow['result']['max_ms']:.1f}".replace(".", ","),
        "failover_counts": counts_text(failover["result"]["backend_counts"]),
        "failover_total": str(failover["result"]["total"]),
        "failover_mean": f"{failover['result']['mean_ms']:.1f}".replace(".", ","),
        "failover_max_a": str(failover_max.get("A", 0)),
        "failover_max_b": str(failover_max.get("B", 0)),
        "failover_max_c": str(failover_max.get("C", 0)),
        "load_total": str(load_result["total"]),
        "load_mean": f"{load_result['mean_ms']:.1f}".replace(".", ","),
        "load_median": f"{load_result['median_ms']:.1f}".replace(".", ","),
        "load_max_a": str(load_max.get("A", 0)),
        "load_max_b": str(load_max.get("B", 0)),
        "load_max_c": str(load_max.get("C", 0)),
        "alpha_02_counts": counts_text(phase_02["backend_counts"]),
        "alpha_08_counts": counts_text(phase_08["backend_counts"]),
        "alpha_02_mean": f"{phase_02['mean_ms']:.1f}".replace(".", ","),
        "alpha_08_mean": f"{phase_08['mean_ms']:.1f}".replace(".", ","),
        "alpha_02_median": f"{phase_02['median_ms']:.1f}".replace(".", ","),
        "alpha_08_median": f"{phase_08['median_ms']:.1f}".replace(".", ","),
        "all_down_status": str(all_down["status"]),
        "shutdown_count": str(len(shutdown)),
        "shutdown_ok": str(sum(1 for item in shutdown if item["status"] == 200)),
    }


def build_html(tables: dict[str, str]) -> None:
    figures = {
        "architecture.svg",
        "request-lifecycle.svg",
        "algorithm.svg",
        "active-failover.svg",
        "active-load.svg",
        "estimates-slow.svg",
        "estimates-load.svg",
        "estimates-alpha.svg",
        "alpha-compare.svg",
        "ui-failover.png",
    }
    DIST.mkdir(parents=True, exist_ok=True)
    (DIST / "figures").mkdir(exist_ok=True)
    for name in figures:
        source = FIGURES / name
        if source.exists():
            shutil.copy2(source, DIST / "figures" / name)

    text = (REPORT_DIR / "report.md").read_text(encoding="utf-8")
    for key, value in tables.items():
        text = text.replace("{{" + key + "}}", value)
    content = markdown.markdown(
        text,
        extensions=["tables", "fenced_code", "toc", "sane_lists"],
    )
    template = (REPORT_DIR / "template.html").read_text(encoding="utf-8")
    html = template.replace("{{content}}", content)
    (DIST / "report.html").write_text(html, encoding="utf-8")


def clean_svg_files() -> None:
    for path in FIGURES.glob("*.svg"):
        text = path.read_text(encoding="utf-8")
        cleaned = "\n".join(line.rstrip() for line in text.splitlines()) + "\n"
        if cleaned != text:
            path.write_text(cleaned, encoding="utf-8")


def main() -> None:
    FIGURES.mkdir(parents=True, exist_ok=True)
    diagrams.write_all(FIGURES)

    plot_active(
        "failover.json",
        "active-failover.svg",
        "Активные соединения при отказе и возврате сервера B",
    )
    plot_active(
        "load.json",
        "active-load.svg",
        "Активные соединения в нагрузочном опыте",
        annotate=False,
    )
    plot_estimates(
        "slow-a.jsonl",
        "estimates-slow.svg",
        "Оценки при замедлении и возврате сервера A",
    )
    plot_estimates(
        "load.jsonl",
        "estimates-load.svg",
        "Сглаженные оценки в нагрузочном опыте",
        annotate=False,
    )
    plot_alpha()
    plot_alpha_estimates()
    clean_svg_files()

    tables = build_tables()
    build_html(tables)
    print(f"report: {DIST / 'report.html'}")


if __name__ == "__main__":
    main()
