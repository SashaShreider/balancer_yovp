from __future__ import annotations

import asyncio
import time

import aiohttp
from aiohttp import web


async def handle_work(request: web.Request) -> web.Response:
    request_id = request.query.get("request_id")
    if not request_id:
        return web.Response(status=400, text="request_id is required")

    app = request.app
    pool = app["pool"]
    log = app["log"]
    timeline = app.get("timeline")
    if timeline is not None:
        timeline.start()
    lease = pool.select(request_id)
    if lease is None:
        log.emit(
            "request",
            request_id=request_id,
            status=503,
            result="no_backends",
        )
        print("503 no_backends")
        return web.Response(status=503, text="no backends")

    url = f"{lease.backend.spec.url}/work?{request.query_string}"
    started = time.perf_counter()
    status, result = 502, "bad_gateway"

    try:
        async with app["session"].get(
            url,
            timeout=aiohttp.ClientTimeout(
                total=app["config"].request_timeout
            ),
        ) as upstream:
            body = await upstream.read()
            status = upstream.status
            content_type = upstream.content_type
            result = "ok" if status == 200 else "upstream_error"
    except asyncio.TimeoutError:
        status, result = 504, "timeout"
        body = b"timeout"
        content_type = "text/plain"
    except aiohttp.ClientError:
        status, result = 502, "bad_gateway"
        body = b"bad gateway"
        content_type = "text/plain"
    except asyncio.CancelledError:
        status, result = 499, "client_closed"
        raise
    finally:
        duration_ms = (time.perf_counter() - started) * 1000
        lease.finish(status, result, duration_ms)

    return web.Response(status=status, body=body, content_type=content_type)
