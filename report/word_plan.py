"""Подготовка плана Word-отчёта и PNG-рисунков для office-word."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "report"
FIGURES = REPORT / "figures"
WORD = REPORT / "word"
WORD_FIGURES = WORD / "figures"
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")

sys.path.insert(0, str(REPORT))
import build  # noqa: E402


def inline(text: str) -> str:
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = text.replace("**", "").replace("__", "")
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def make_figures() -> dict[str, str]:
    WORD_FIGURES.mkdir(parents=True, exist_ok=True)
    result = {}
    for svg in sorted(FIGURES.glob("*.svg")):
        text = svg.read_text(encoding="utf-8")
        width_match = re.search(r'<svg[^>]*width="([\d.]+)', text)
        height_match = re.search(r'<svg[^>]*height="([\d.]+)', text)
        width = float(width_match.group(1)) if width_match else 1000
        height = float(height_match.group(1)) if height_match else 600
        target_width = 1400
        target_height = max(300, round(target_width * height / width))
        html = WORD / f"_{svg.stem}.html"
        html.write_text(
            "<!doctype html><html><head><style>"
            "html,body{margin:0;padding:0;overflow:hidden;background:#fff}"
            "img{display:block;width:100vw;height:auto}"
            "</style></head><body>"
            f'<img src="file:///{svg.as_posix()}">'
            "</body></html>",
            encoding="utf-8",
        )
        png = WORD_FIGURES / f"{svg.stem}.png"
        subprocess.run(
            [
                str(CHROME),
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                "--force-device-scale-factor=2",
                f"--window-size={target_width},{target_height}",
                f"--screenshot={png}",
                html.as_uri(),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        result[svg.name] = str(png)
    ui = FIGURES / "ui-failover.png"
    if ui.exists():
        result["ui-failover.png"] = str(ui)
    return result


def parse_blocks(text: str, figures: dict[str, str]) -> list[dict]:
    figures = dict(figures)

    def figure_repl(match: re.Match) -> str:
        src = match.group(1)
        caption = inline(match.group(2))
        path = figures.get(Path(src).name, "")
        if not path:
            return ""
        return f"\n@@FIGURE|{path}|{caption}@@\n"

    text = re.sub(
        r"<figure>\s*<img\s+src=\"([^\"]+)\"[^>]*>"
        r"\s*<figcaption>(.*?)</figcaption>\s*</figure>",
        figure_repl,
        text,
        flags=re.S,
    )
    text = re.sub(
        r'<p class="caption">(.*?)</p>',
        lambda m: f"\n@@CAPTION|{inline(m.group(1))}@@\n",
        text,
        flags=re.S,
    )
    text = text.replace("[TOC]\n", "")

    blocks: list[dict] = []
    lines = text.splitlines()
    i = 0
    paragraph: list[str] = []
    pending_caption: str | None = None

    def flush() -> None:
        nonlocal paragraph
        if paragraph:
            value = inline(" ".join(paragraph))
            if value:
                blocks.append({"type": "paragraph", "text": value})
            paragraph = []

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            flush()
            i += 1
            continue
        if stripped.startswith("@@FIGURE|"):
            flush()
            _, path, caption = stripped[2:-2].split("|", 2)
            blocks.append(
                {"type": "figure", "path": path, "caption": caption}
            )
            pending_caption = None
            i += 1
            continue
        if stripped.startswith("@@CAPTION|"):
            flush()
            pending_caption = stripped[len("@@CAPTION|") : -2]
            i += 1
            continue
        if stripped.startswith("#"):
            flush()
            match = re.match(r"(#+)\s+(.*)", stripped)
            if match:
                blocks.append(
                    {
                        "type": "heading",
                        "level": len(match.group(1)),
                        "text": inline(match.group(2)),
                    }
                )
            pending_caption = None
            i += 1
            continue
        if stripped.startswith("```"):
            flush()
            i += 1
            code_lines = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            blocks.append({"type": "code", "text": "\n".join(code_lines)})
            pending_caption = None
            i += 1
            continue
        if stripped.startswith("|"):
            flush()
            table_lines = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_lines.append(lines[i].strip())
                i += 1
            rows = []
            for row_index, table_line in enumerate(table_lines):
                cells = [
                    inline(cell)
                    for cell in table_line.strip("|").split("|")
                ]
                if row_index == 1 and all(
                    set(cell) <= {"-", ":"} for cell in cells
                ):
                    continue
                rows.append(cells)
            if rows:
                blocks.append(
                    {
                        "type": "table",
                        "rows": rows,
                        "caption": pending_caption or "",
                    }
                )
            pending_caption = None
            continue
        if stripped.startswith(("* ", "- ")):
            flush()
            blocks.append(
                {"type": "bullet", "text": inline(stripped[2:].strip())}
            )
            pending_caption = None
            i += 1
            continue
        if re.match(r"^\d+\.\s", stripped):
            flush()
            blocks.append({"type": "paragraph", "text": inline(stripped)})
            pending_caption = None
            i += 1
            continue
        paragraph.append(stripped)
        i += 1
    flush()
    return blocks


def main() -> None:
    WORD.mkdir(parents=True, exist_ok=True)
    tables = build.build_tables()
    figures = make_figures()
    text = (REPORT / "report.md").read_text(encoding="utf-8")
    for key, value in tables.items():
        text = text.replace("{{" + key + "}}", value)
    blocks = parse_blocks(text, figures)
    (WORD / "plan.json").write_text(
        json.dumps({"blocks": blocks, "figures": figures}, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"blocks: {len(blocks)}")
    print(f"plan: {WORD / 'plan.json'}")


if __name__ == "__main__":
    main()
