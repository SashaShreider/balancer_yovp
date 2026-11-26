from __future__ import annotations

import json
from collections import deque
from datetime import datetime
from pathlib import Path


class EventLog:
    """Простой JSONL-журнал: одна строка — одно событие."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.file = self.path.open("a", encoding="utf-8")
        self.recent = deque(maxlen=20000)
        self.graph_events = deque(maxlen=20000)

    def clear(self) -> None:
        """Очищает журнал и буфер перед новым сценарием."""
        self.recent.clear()
        self.graph_events.clear()
        self.file.seek(0)
        self.file.truncate()
        self.file.flush()

    def emit(self, msg: str, **fields) -> None:
        event = {
            "time": datetime.now().astimezone().isoformat(),
            "msg": msg,
            **fields,
        }
        self.recent.append(event)
        if msg in (
            "assignment",
            "request",
            "estimate_update",
            "probe_ok",
            "scenario_marker",
        ):
            self.graph_events.append(event)
        self.file.write(json.dumps(event, ensure_ascii=False) + "\n")
        self.file.flush()

    def close(self) -> None:
        self.file.close()
