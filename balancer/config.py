from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import yaml


class ConfigError(ValueError):
    """Ошибка конфигурации: запуск должен остановиться."""


def parse_duration(value) -> float:
    """Разбирает 2s, 300ms, 1m или число (секунды)."""
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(ms|s|m)?", text)
    if not match:
        raise ConfigError(f"invalid duration: {value!r}")
    number = float(match.group(1))
    unit = match.group(2) or "s"
    if unit == "ms":
        return number / 1000
    if unit == "m":
        return number * 60
    return number


def parse_listen(value: str) -> tuple[str, int]:
    host, separator, port_text = str(value).rpartition(":")
    if not separator or not host or not port_text.isdigit():
        raise ConfigError(f"listen must be host:port, got {value!r}")
    port = int(port_text)
    if not 1 <= port <= 65535:
        raise ConfigError(f"listen port out of range: {port}")
    return host, port


@dataclass
class BackendSpec:
    id: str
    url: str


@dataclass
class Config:
    listen: str
    backends: list[BackendSpec]
    request_timeout: float = 2.0
    shutdown_timeout: float = 5.0
    alpha: float = 0.2
    probe_every: int = 10
    health_interval: float = 1.0
    health_timeout: float = 0.3
    fall: int = 2
    rise: int = 2
    event_log: Path = Path("logs/balancer.jsonl")


def _duration(raw: dict, key: str, default: str) -> float:
    try:
        return parse_duration(raw.get(key, default))
    except ConfigError as exc:
        raise ConfigError(f"{key}: {exc}") from None


def _integer(raw: dict, key: str, default: int) -> int:
    try:
        value = int(raw.get(key, default))
    except (TypeError, ValueError):
        raise ConfigError(f"{key}: must be an integer") from None
    if value < 1:
        raise ConfigError(f"{key}: must be at least 1")
    return value


def load_config(path: str | Path) -> Config:
    """Читает YAML и проверяет параметры. Первая ошибка — ConfigError."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ConfigError("config: must be a mapping")

    try:
        listen = str(raw["listen"])
        backends_raw = raw["backends"]
    except KeyError as exc:
        raise ConfigError(f"{exc.args[0]}: required") from None

    parse_listen(listen)
    if not isinstance(backends_raw, list) or not backends_raw:
        raise ConfigError("backends: at least one is required")

    backends: list[BackendSpec] = []
    for index, item in enumerate(backends_raw):
        if not isinstance(item, dict):
            raise ConfigError(f"backends[{index}]: must be a mapping")
        backend_id = item.get("id")
        url = item.get("url")
        parsed = urlparse(url) if isinstance(url, str) else None
        if not isinstance(backend_id, str) or not backend_id:
            raise ConfigError(f"backends[{index}].id: required")
        if not parsed or parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ConfigError(f"backends[{index}].url: invalid http(s) URL")
        backends.append(BackendSpec(backend_id, url.rstrip("/")))

    ids = [backend.id for backend in backends]
    if len(ids) != len(set(ids)):
        raise ConfigError("backends: duplicate id")

    try:
        alpha = float(raw.get("alpha", 0.2))
    except (TypeError, ValueError):
        raise ConfigError("alpha: must be a number") from None
    if not 0 < alpha <= 1:
        raise ConfigError("alpha: must be in (0, 1]")

    health_interval = _duration(raw, "health_interval", "1s")
    health_timeout = _duration(raw, "health_timeout", "300ms")
    if health_timeout >= health_interval:
        raise ConfigError("health_timeout must be less than health_interval")

    return Config(
        listen=listen,
        backends=backends,
        request_timeout=_duration(raw, "request_timeout", "2s"),
        shutdown_timeout=_duration(raw, "shutdown_timeout", "5s"),
        alpha=alpha,
        probe_every=_integer(raw, "probe_every", 10),
        health_interval=health_interval,
        health_timeout=health_timeout,
        fall=_integer(raw, "fall", 2),
        rise=_integer(raw, "rise", 2),
        event_log=Path(raw.get("event_log", "logs/balancer.jsonl")),
    )
