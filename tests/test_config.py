from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from balancer.config import ConfigError, load_config, parse_duration, parse_listen

ROOT = Path(__file__).resolve().parents[1]


def write_config(tmp_path: Path, data: dict) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def base_config() -> dict:
    return {
        "listen": "127.0.0.1:8080",
        "request_timeout": "2s",
        "health_interval": "1s",
        "health_timeout": "300ms",
        "alpha": 0.2,
        "probe_every": 10,
        "backends": [
            {"id": "A", "url": "http://127.0.0.1:9001"},
            {"id": "B", "url": "http://127.0.0.1:9002"},
            {"id": "C", "url": "http://127.0.0.1:9003"},
        ],
    }


def test_shipped_config_loads() -> None:
    cfg = load_config(ROOT / "configs" / "balancer.yaml")
    assert [item.id for item in cfg.backends] == ["A", "B", "C"]
    assert cfg.alpha == 0.2
    assert cfg.health_timeout == 0.3


def test_parse_duration_and_listen() -> None:
    assert parse_duration("2s") == 2
    assert parse_duration("300ms") == 0.3
    assert parse_listen("127.0.0.1:8080") == ("127.0.0.1", 8080)


def test_invalid_alpha(tmp_path) -> None:
    data = base_config()
    data["alpha"] = 0
    with pytest.raises(ConfigError, match="alpha"):
        load_config(write_config(tmp_path, data))


def test_duplicate_backend(tmp_path) -> None:
    data = base_config()
    data["backends"][1]["id"] = "A"
    with pytest.raises(ConfigError, match="duplicate"):
        load_config(write_config(tmp_path, data))


def test_health_timeout_must_be_less_than_interval(tmp_path) -> None:
    data = base_config()
    data["health_timeout"] = "1s"
    with pytest.raises(ConfigError, match="health_timeout"):
        load_config(write_config(tmp_path, data))


def test_invalid_backend_url(tmp_path) -> None:
    data = base_config()
    data["backends"][0]["url"] = "127.0.0.1:9001"
    with pytest.raises(ConfigError, match="url"):
        load_config(write_config(tmp_path, data))
