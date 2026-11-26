from __future__ import annotations

import argparse
import sys

from aiohttp import web

from .server import create_app, parse_delay


def main() -> None:
    parser = argparse.ArgumentParser(description="Test backend")
    parser.add_argument("--id", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--delay", default="100ms")
    args = parser.parse_args()

    restart_command = [sys.executable, "-m", "testbackend", *sys.argv[1:]]
    app = create_app(
        args.id,
        parse_delay(args.delay, 0),
        restart_command=restart_command,
    )
    print(f"{args.id}: http://127.0.0.1:{args.port}, delay={args.delay}")
    web.run_app(app, host="127.0.0.1", port=args.port, print=None)


if __name__ == "__main__":
    main()
