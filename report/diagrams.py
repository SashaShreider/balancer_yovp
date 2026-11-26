"""SVG-схемы для отчёта: архитектура, жизненный цикл, алгоритм."""

from __future__ import annotations

from pathlib import Path

FONT = "Segoe UI, Arial, sans-serif"
INK = "#1f2933"
MUTED = "#52606d"
BLUE = "#dbeafe"
BLUE_LINE = "#2563eb"
RED = "#fee2e2"
RED_LINE = "#dc2626"
GREEN = "#dcfce7"
GREEN_LINE = "#16a34a"
GREY = "#f1f5f9"

DEFS = """
<defs>
  <marker id="arrow" markerWidth="10" markerHeight="8" refX="9" refY="4"
          orient="auto" markerUnits="userSpaceOnUse">
    <path d="M0,0 L10,4 L0,8 z" fill="#334155"/>
  </marker>
  <marker id="arrow-blue" markerWidth="10" markerHeight="8" refX="9" refY="4"
          orient="auto" markerUnits="userSpaceOnUse">
    <path d="M0,0 L10,4 L0,8 z" fill="#2563eb"/>
  </marker>
</defs>
"""


def _svg(width: int, height: int, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}" '
        f'font-family="{FONT}">{DEFS}{body}</svg>'
    )


def _rect(
    x: float,
    y: float,
    w: float,
    h: float,
    lines: list[str],
    fill: str = "#ffffff",
    stroke: str = "#64748b",
    radius: int = 8,
    size: int = 14,
    bold_first: bool = False,
) -> str:
    parts = [
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>'
    ]
    line_height = size + 5
    first_y = y + h / 2 - (len(lines) - 1) * line_height / 2 + size * 0.35
    for index, line in enumerate(lines):
        weight = "600" if bold_first and index == 0 else "400"
        parts.append(
            f'<text x="{x + w / 2}" y="{first_y + index * line_height}" '
            f'text-anchor="middle" font-size="{size}" font-weight="{weight}" '
            f'fill="{INK}">{line}</text>'
        )
    return "".join(parts)


def _line(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    *,
    dashed: bool = False,
    color: str = "#334155",
    arrow: bool = True,
) -> str:
    dash = ' stroke-dasharray="6 4"' if dashed else ""
    marker = ' marker-end="url(#arrow)"' if arrow else ""
    return (
        f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
        f'stroke="{color}" stroke-width="1.6"{dash}{marker}/>'
    )


def _text(
    x: float,
    y: float,
    text: str,
    *,
    size: int = 13,
    color: str = INK,
    anchor: str = "start",
    weight: str = "400",
) -> str:
    return (
        f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
        f'font-weight="{weight}" fill="{color}">{text}</text>'
    )


def architecture() -> str:
    body = []
    body.append(_text(500, 28, "Схема взаимодействия компонентов", size=18, anchor="middle", weight="600"))

    body.append(_rect(40, 70, 180, 66, ["Клиент / loadgen"], BLUE, BLUE_LINE, bold_first=True))
    body.append(_rect(40, 250, 180, 66, ["Браузер"], GREEN, GREEN_LINE, bold_first=True))

    body.append(
        _rect(300, 55, 340, 330, [], "#ffffff", "#334155", radius=12)
    )
    body.append(_text(470, 84, "Балансировщик 127.0.0.1:8080", size=15, anchor="middle", weight="600"))
    body.append(_rect(320, 105, 145, 62, ["proxy", "GET /work"], GREY, "#64748b", size=13))
    body.append(_rect(475, 105, 145, 62, ["Pool + LeastTime", "оценки, active"], GREY, "#64748b", size=13))
    body.append(_rect(320, 185, 145, 62, ["health", "/health 1 с"], GREY, "#64748b", size=13))
    body.append(_rect(475, 185, 145, 62, ["events", "JSONL + buffer"], GREY, "#64748b", size=13))
    body.append(_rect(320, 265, 300, 62, ["ui/routes + static", "таблица, график, сценарии"], GREY, "#64748b", size=13))
    body.append(_text(470, 355, "UI на том же порту", size=12, anchor="middle", color=MUTED))

    body.append(_rect(760, 60, 200, 78, ["Сервер A", "127.0.0.1:9001", "50 мс"], "#eff6ff", BLUE_LINE, size=13))
    body.append(_rect(760, 175, 200, 78, ["Сервер B", "127.0.0.1:9002", "100 мс"], "#fef2f2", RED_LINE, size=13))
    body.append(_rect(760, 290, 200, 78, ["Сервер C", "127.0.0.1:9003", "150 мс"], "#f0fdf4", GREEN_LINE, size=13))

    body.append(_line(220, 103, 300, 136))
    body.append(_text(230, 94, "GET /work", size=12, color=BLUE_LINE, weight="600"))
    body.append(_line(220, 283, 300, 290, color=GREEN_LINE))
    body.append(_text(228, 274, "GET /, /ui/*", size=12, color=GREEN_LINE, weight="600"))

    for y in (99, 214, 329):
        body.append(_line(640, 200, 760, y, color="#334155"))
    body.append(_text(668, 150, "GET /work", size=12, color=MUTED))
    body.append(_text(668, 170, "GET /health", size=12, color=MUTED))

    body.append(_line(760, 138, 640, 232, dashed=True, color="#64748b"))
    body.append(_text(668, 250, "ответ JSON", size=12, color=MUTED))
    return _svg(1000, 420, "".join(body))


def request_lifecycle() -> str:
    body = []
    body.append(_text(500, 28, "Последовательность обработки запроса", size=18, anchor="middle", weight="600"))
    lifelines = [120, 360, 600, 840]
    names = ["Клиент", "proxy", "Pool / LeastTime", "Сервер"]
    for x, name in zip(lifelines, names):
        body.append(_rect(x - 80, 50, 160, 42, [name], "#f8fafc", "#64748b", size=13))
        body.append(
            f'<line x1="{x}" y1="92" x2="{x}" y2="445" stroke="#94a3b8" '
            'stroke-width="1.3" stroke-dasharray="5 5"/>'
        )

    messages = [
        (120, 360, 122, "GET /work?request_id=N", False),
        (360, 600, 160, "select(request_id)", False),
        (600, 360, 198, "Lease: backend, seq, active + 1", True),
        (360, 840, 236, "GET /work?request_id=N, timeout 2 с", False),
        (840, 360, 274, "200 OK, JSON", True),
        (360, 600, 312, "finish(status, duration)", False),
        (600, 360, 350, "active − 1, оценка обновлена", True),
        (360, 120, 388, "ответ сервера клиенту", True),
    ]
    for x1, x2, y, text, dashed in messages:
        body.append(_line(x1, y, x2, y, dashed=dashed))
        body.append(_text((x1 + x2) / 2, y - 8, text, size=12, anchor="middle"))
    body.append(
        _text(
            500,
            425,
            "Сетевой запрос выполняется после снятия Pool.lock; слот освобождается в finally.",
            size=12,
            anchor="middle",
            color=MUTED,
        )
    )
    return _svg(1000, 460, "".join(body))


def algorithm() -> str:
    body = []
    body.append(_text(500, 28, "Алгоритм Least Time", size=18, anchor="middle", weight="600"))
    body.append(_rect(390, 55, 220, 46, ["Запрос GET /work"], BLUE, BLUE_LINE, size=13))
    body.append(_line(500, 101, 500, 125))
    body.append(_rect(390, 125, 220, 46, ["seq += 1; active += 1"], "#f8fafc", "#64748b", size=13))
    body.append(_line(500, 171, 500, 195))

    body.append(
        '<polygon points="500,195 680,240 500,285 320,240" '
        'fill="#fffbeb" stroke="#d97706" stroke-width="1.5"/>'
    )
    body.append(_text(500, 245, "seq % probe_every == 0?", size=13, anchor="middle"))

    body.append(_line(320, 240, 220, 240))
    body.append(_text(270, 232, "да", size=12, anchor="middle", color="#b45309"))
    body.append(_rect(60, 210, 160, 60, ["Циклический", "обход A → B → C"], "#fef3c7", "#d97706", size=13))
    body.append(_text(140, 296, "недоступные пропускаются", size=11, anchor="middle", color=MUTED))

    body.append(_line(680, 240, 760, 240))
    body.append(_text(720, 232, "нет", size=12, anchor="middle", color=MUTED))
    body.append(_rect(760, 210, 180, 60, ["Минимальная", "оценка; при равенстве A"], "#f0fdf4", GREEN_LINE, size=13))

    body.append(_line(140, 270, 140, 330))
    body.append(_line(850, 270, 850, 330))
    body.append(_line(140, 330, 850, 330))
    body.append(_line(500, 330, 500, 355))
    body.append(_rect(360, 355, 280, 48, ["Lease выдан; GET /work на сервер"], "#f8fafc", "#64748b", size=13))

    body.append(_line(500, 403, 500, 425))
    body.append(
        '<polygon points="500,425 650,470 500,515 350,470" '
        'fill="#fffbeb" stroke="#d97706" stroke-width="1.5"/>'
    )
    body.append(_text(500, 475, "HTTP 200?", size=13, anchor="middle"))

    body.append(_line(350, 470, 250, 470))
    body.append(_text(300, 462, "нет", size=12, anchor="middle", color="#b91c1c"))
    body.append(_rect(60, 440, 190, 60, ["Оценка не меняется", "active − 1"], RED, RED_LINE, size=13))

    body.append(_line(650, 470, 750, 470))
    body.append(_text(700, 462, "да", size=12, anchor="middle", color="#15803d"))
    body.append(_rect(750, 440, 190, 60, ["new = α·measured", "+ (1 − α)·old"], GREEN, GREEN_LINE, size=13))

    body.append(_line(155, 500, 155, 550))
    body.append(_line(845, 500, 845, 550))
    body.append(_line(155, 550, 845, 550))
    body.append(_line(500, 550, 500, 575))
    body.append(_rect(350, 575, 300, 50, ["finish: active − 1, запись в журнал"], "#f8fafc", "#64748b", size=13))
    body.append(_text(500, 650, "При 500/502/504/499 оценка не обновляется.", size=12, anchor="middle", color=MUTED))
    return _svg(1000, 680, "".join(body))


def write_all(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "architecture.svg").write_text(architecture(), encoding="utf-8")
    (directory / "request-lifecycle.svg").write_text(
        request_lifecycle(), encoding="utf-8"
    )
    (directory / "algorithm.svg").write_text(algorithm(), encoding="utf-8")
