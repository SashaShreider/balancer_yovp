from __future__ import annotations

import argparse
import asyncio
import sys

from .app import run
from .config import ConfigError, load_config


def main() -> None:
    parser = argparse.ArgumentParser(description="Least Time load balancer")
    parser.add_argument("--config", default="configs/balancer.yaml")
    args = parser.parse_args()

    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)

    try:
        asyncio.run(run(cfg))
    except KeyboardInterrupt:
        # Остановка уже выполнена в finally внутри run().
        pass


if __name__ == "__main__":
    main()
