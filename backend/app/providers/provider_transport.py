"""HTTP, SSE and WebSocket plumbing shared by the providers. Keys travel in headers, never in URLs."""
import asyncio
import json
from collections.abc import AsyncIterator

import httpx
import websockets
from websockets.exceptions import ConnectionClosed, InvalidStatus

from app.core.settings import settings
from app.core.errors import AppError, from_status, invalid_key

http = httpx.AsyncClient(
    timeout=httpx.Timeout(20, connect=5),
    limits=httpx.Limits(max_connections=200, max_keepalive_connections=40),
)


def _down(name: str) -> AppError:
    return from_status(name, 503)


async def get_json(name: str, url: str, headers: dict, params: dict | None = None) -> dict:
    return await _json(name, "GET", url, headers=headers, params=params)


async def post_json(name: str, url: str, headers: dict, body: dict) -> dict:
    return await _json(name, "POST", url, headers=headers, json=body)


async def _json(name: str, method: str, url: str, **request) -> dict:
    """One retry for network trouble and provider faults, none for refusals."""
    for attempt in (1, 2):
        try:
            res = await http.request(method, url, timeout=15, **request)
        except httpx.HTTPError:
            if attempt == 2:
                raise _down(name) from None
            continue
        if res.status_code == 200:
            return res.json()
        if res.status_code < 500 or attempt == 2:
            raise from_status(name, res.status_code, res.text)
    raise _down(name)


async def post_sse(name: str, url: str, headers: dict, body: dict) -> AsyncIterator[dict]:
    try:
        async with http.stream("POST", url, headers=headers, json=body) as res:
            if res.status_code != 200:
                raise from_status(name, res.status_code, (await res.aread()).decode(errors="replace"))
            async for line in res.aiter_lines():
                if line.startswith("data:") and (data := line[5:].strip()) and data != "[DONE]":
                    yield json.loads(data)
    except httpx.HTTPError:
        raise _down(name) from None


async def open_socket(name: str, url: str, headers: dict):
    try:
        return await asyncio.wait_for(
            websockets.connect(url, additional_headers=headers, max_size=16 * 1024 * 1024, ping_interval=20, close_timeout=2,
                               compression=None),
            settings.connect_timeout_s,
        )
    except InvalidStatus as exc:
        raise from_status(name, exc.response.status_code, (exc.response.body or b"").decode(errors="replace")) from None
    except (OSError, asyncio.TimeoutError, websockets.WebSocketException):
        raise _down(name) from None


def closed_error(name: str, exc: ConnectionClosed) -> AppError:
    """Providers explain many failures only in the close frame."""
    code = exc.rcvd.code if exc.rcvd else 1006
    reason = (exc.rcvd.reason if exc.rcvd else "").lower()
    if "api key" in reason or "credential" in reason:
        return invalid_key(name)
    if "quota" in reason or "billing" in reason or "credit" in reason:
        return from_status(name, 429)
    if code == 1007 or (code == 1008 and "model" in reason) or "not found" in reason:
        return from_status(name, 404)
    return _down(name)
