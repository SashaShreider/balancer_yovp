from __future__ import annotations

import argparse
import asyncio
import json

from .load import run_load


def main() -> None:
    parser = argparse.ArgumentParser(description="Request generator")
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--requests", type=int, default=600)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--slow-every", type=int, default=5)
    parser.add_argument("--slow-delay", default="600ms")
    args = parser.parse_args()
    if args.requests < 1 or args.concurrency < 1:
        parser.error("--requests and --concurrency must be positive")

    slow_delay_ms = 0.0
    if args.slow_delay.endswith("ms"):
        slow_delay_ms = float(args.slow_delay[:-2])
    elif args.slow_delay.endswith("s"):
        slow_delay_ms = float(args.slow_delay[:-1]) * 1000
    else:
        slow_delay_ms = float(args.slow_delay)

    summary = asyncio.run(
        run_load(
            url=args.url,
            requests=args.requests,
            concurrency=args.concurrency,
            slow_every=args.slow_every,
            slow_delay_ms=slow_delay_ms,
        )
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
