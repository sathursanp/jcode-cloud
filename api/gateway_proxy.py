"""Authenticated WebSocket relay between browsers or devices and the jcode gateway.

The gateway token is read on the server and sent upstream as a Bearer header. It
never reaches the client. The proxy adds ``continue_on_disconnect`` to every
``subscribe`` so a turn survives a dropped client, drops message frames over the
usage cap, and counts ``tokens`` events into the ledger.
"""

from __future__ import annotations

import asyncio
import json
import logging
from urllib.parse import urlsplit

from fastapi import APIRouter, WebSocket
from websockets.asyncio.client import ClientConnection
from websockets.asyncio.client import connect as ws_connect

try:
    from . import accounting, auth, config
except ImportError:  # pragma: no cover - supports `cd api` local imports
    import accounting
    import auth
    import config


logger = logging.getLogger(__name__)

router = APIRouter()

DEFAULT_GATEWAY_WS = "ws://127.0.0.1:7643/ws"
LOOPBACK_GATEWAY_HOSTS = {"127.0.0.1", "localhost", "::1"}
CLOSE_UNAUTHENTICATED = 4401
CLOSE_FORBIDDEN = 4403
CLOSE_UPSTREAM_UNAVAILABLE = 1011
# Frames sent to the gateway can carry base64 images, so allow more than the library default.
MAX_FRAME_BYTES = 32 * 1024 * 1024
GUARDED_FRAME_TYPES = {"message", "soft_interrupt"}
# Close codes that must not be sent in a close frame.
RESERVED_CLOSE_CODES = {1005, 1006, 1015}


def _gateway_url() -> str:
    # Mirrors api/sessions.py _gateway_url: only a ws:// URL on loopback is used. Anything else
    # falls back to the default. This is a copy, not an import, because sessions binds
    # config.settings at import time, so it would not see a replaced settings object.
    configured = config.settings.gateway_ws or DEFAULT_GATEWAY_WS
    parsed = urlsplit(configured)
    if parsed.scheme != "ws" or parsed.hostname not in LOOPBACK_GATEWAY_HOSTS:
        return DEFAULT_GATEWAY_WS
    return configured


def _read_token() -> str:
    with open(config.settings.token_file, "r", encoding="utf-8") as fh:
        return fh.read().strip()


def _upstream_close_code(upstream: ClientConnection) -> int | None:
    # websockets 13.1's asyncio client keeps the close code on its protocol object.
    return getattr(upstream.protocol, "close_code", None)


def _as_count(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return max(0, value)


async def _filter_client_text(text: str, ws: WebSocket) -> str | None:
    """Return the frame to forward upstream, or None when it was answered locally."""
    try:
        frame = json.loads(text)
    except ValueError:
        return text
    if not isinstance(frame, dict):
        return text
    frame_type = frame.get("type")
    if frame_type == "subscribe":
        frame["continue_on_disconnect"] = True
        frame.pop("crash_on_disconnect", None)
        return json.dumps(frame)
    if frame_type in GUARDED_FRAME_TYPES:
        exceeded = await asyncio.to_thread(accounting.cap_exceeded)
        if exceeded:
            await ws.send_text(
                json.dumps(
                    {
                        "type": "error",
                        "id": frame.get("id"),
                        "message": f"Usage cap reached ({exceeded})",
                    }
                )
            )
            return None
    return text


async def _record_upstream_text(text: str) -> None:
    # Cheap pre-check: most frames are not token events, so skip parsing them.
    if '"tokens"' not in text:
        return
    try:
        frame = json.loads(text)
    except ValueError:
        return
    if not isinstance(frame, dict) or frame.get("type") != "tokens":
        return
    input_tokens = _as_count(frame.get("input"))
    output_tokens = _as_count(frame.get("output"))
    if input_tokens or output_tokens:
        try:
            await asyncio.to_thread(accounting.record_tokens, input_tokens, output_tokens)
        except Exception:  # noqa: BLE001 - accounting must never break the relay
            logger.exception("failed to record gateway token usage")


async def _pump(ws: WebSocket, upstream: ClientConnection) -> None:
    async def client_to_upstream() -> None:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                return
            text = message.get("text")
            if text is not None:
                outgoing = await _filter_client_text(text, ws)
                if outgoing is not None:
                    await upstream.send(outgoing)
                continue
            data = message.get("bytes")
            if data is not None:
                await upstream.send(data)

    async def upstream_to_client() -> None:
        async for frame in upstream:
            if isinstance(frame, bytes):
                await ws.send_bytes(frame)
                continue
            await _record_upstream_text(frame)
            await ws.send_text(frame)

    tasks = [
        asyncio.create_task(client_to_upstream()),
        asyncio.create_task(upstream_to_client()),
    ]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        # Whichever side ended, stop relaying in both directions.
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def _close_quietly(ws: WebSocket, code: int) -> None:
    try:
        await ws.close(code=code)
    except Exception:  # noqa: BLE001 - the peer may already be gone
        pass


@router.websocket("/gateway/ws")
async def gateway_websocket(ws: WebSocket) -> None:
    origin = ws.headers.get("origin")
    if not auth.request_host_allowed(ws.headers) or (
        origin is not None and not auth.allowed_origin(origin)
    ):
        await ws.accept()
        await _close_quietly(ws, CLOSE_FORBIDDEN)
        return

    principal = auth.authenticate_request(ws.headers, ws.cookies, ws.query_params)
    if principal is None:
        # Accept first so the close code reaches the client.
        await ws.accept()
        await _close_quietly(ws, CLOSE_UNAUTHENTICATED)
        return

    try:
        token = _read_token()
    except OSError:
        logger.warning("gateway token file unreadable")
        await ws.accept()
        await _close_quietly(ws, CLOSE_UPSTREAM_UNAVAILABLE)
        return

    await ws.accept()
    try:
        upstream = await ws_connect(
            _gateway_url(),
            additional_headers={"Authorization": f"Bearer {token}"},
            max_size=MAX_FRAME_BYTES,
            open_timeout=10,
        )
    except Exception:  # noqa: BLE001 - any failure to reach the gateway is a 1011
        logger.warning("gateway upstream unavailable", exc_info=True)
        await _close_quietly(ws, CLOSE_UPSTREAM_UNAVAILABLE)
        return

    try:
        await _pump(ws, upstream)
    finally:
        upstream_code = _upstream_close_code(upstream)
        try:
            await upstream.close()
        except Exception:  # noqa: BLE001
            pass
        if upstream_code is None or upstream_code in RESERVED_CLOSE_CODES:
            upstream_code = 1000
        await _close_quietly(ws, upstream_code)
