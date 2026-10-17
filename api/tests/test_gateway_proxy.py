from __future__ import annotations

import asyncio
import dataclasses
import json
import socket
import threading

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from websockets.asyncio.server import serve

from api import accounting, auth, config as api_config, gateway_proxy
from api.main import create_app


GATEWAY_TOKEN = "gateway-secret-token-" + "ab" * 16
PATH = "/api/v2/gateway/ws"


class FakeGateway:
    """A jcode gateway stand-in that records what the proxy sends it."""

    def __init__(self) -> None:
        self.auth_headers: list[str | None] = []
        self.received: list[dict] = []
        self.port = 0
        self._ready = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop: asyncio.Future | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()
        assert self._ready.wait(10), "fake gateway did not start"

    def stop(self) -> None:
        if self._loop is not None and self._stop is not None:
            self._loop.call_soon_threadsafe(lambda: self._stop.done() or self._stop.set_result(None))
        self._thread.join(10)

    def _run(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._serve())
        self._loop.close()

    async def _serve(self) -> None:
        self._stop = asyncio.get_running_loop().create_future()
        async with serve(self._handler, "127.0.0.1", 0) as server:
            self.port = server.sockets[0].getsockname()[1]
            self._ready.set()
            await self._stop

    async def _handler(self, conn) -> None:
        self.auth_headers.append(conn.request.headers.get("Authorization"))
        async for raw in conn:
            frame = json.loads(raw)
            self.received.append(frame)
            if frame.get("type") == "emit_tokens":
                await conn.send(
                    json.dumps({"type": "tokens", "input": 5, "output": 7, "id": frame.get("id")})
                )


@pytest.fixture
def gateway(tmp_path, monkeypatch):
    token_file = tmp_path / "ui-token"
    token_file.write_text(GATEWAY_TOKEN + "\n", encoding="utf-8")
    upstream = FakeGateway()
    upstream.start()
    monkeypatch.setattr(
        api_config,
        "settings",
        dataclasses.replace(
            api_config.settings,
            gateway_ws=f"ws://127.0.0.1:{upstream.port}/ws",
            token_file=str(token_file),
        ),
    )
    yield upstream
    upstream.stop()


def _read_until(ws, frame_type: str) -> dict:
    while True:
        frame = ws.receive_json()
        if frame.get("type") == frame_type:
            return frame


def test_upstream_gets_bearer_token_and_subscribe_survives_disconnect(gateway):
    client = TestClient(create_app())
    with client.websocket_connect(PATH) as ws:
        ws.send_json(
            {"type": "subscribe", "id": 1, "session_id": "session_a", "crash_on_disconnect": True}
        )
        ws.send_json({"type": "emit_tokens", "id": 2})
        _read_until(ws, "tokens")

    assert gateway.auth_headers == [f"Bearer {GATEWAY_TOKEN}"]
    subscribe = gateway.received[0]
    assert subscribe == {"type": "subscribe", "id": 1, "session_id": "session_a", "continue_on_disconnect": True}
    assert "crash_on_disconnect" not in subscribe


def test_gateway_token_never_reaches_the_client(gateway):
    client = TestClient(create_app())
    with client.websocket_connect(PATH) as ws:
        ws.send_json({"type": "emit_tokens", "id": 3})
        frame = _read_until(ws, "tokens")
    assert GATEWAY_TOKEN not in json.dumps(frame)


def test_upstream_tokens_events_are_counted(gateway):
    accounting.set_caps(daily=None, monthly=None)
    client = TestClient(create_app())
    with client.websocket_connect(PATH) as ws:
        ws.send_json({"type": "emit_tokens", "id": 4})
        _read_until(ws, "tokens")
    assert accounting.usage_summary()["day"] == {"input": 5, "output": 7, "total": 12}


def test_message_over_daily_cap_is_dropped_with_error(gateway):
    accounting.set_caps(daily=1, monthly=None)
    accounting.record_tokens(1, 0)
    client = TestClient(create_app())
    with client.websocket_connect(PATH) as ws:
        ws.send_json({"type": "message", "id": 7, "content": "hello"})
        error = ws.receive_json()
        assert error == {"type": "error", "id": 7, "message": "Usage cap reached (daily)"}
        # A later frame proves the blocked message never reached the gateway.
        ws.send_json({"type": "emit_tokens", "id": 8})
        _read_until(ws, "tokens")

    assert [frame["type"] for frame in gateway.received] == ["emit_tokens"]


def test_soft_interrupt_over_monthly_cap_is_dropped(gateway):
    accounting.set_caps(daily=None, monthly=3)
    accounting.record_tokens(2, 2)
    client = TestClient(create_app())
    with client.websocket_connect(PATH) as ws:
        ws.send_json({"type": "soft_interrupt", "id": 9, "content": "more"})
        error = ws.receive_json()
        assert error == {"type": "error", "id": 9, "message": "Usage cap reached (monthly)"}


def test_message_under_cap_is_forwarded(gateway):
    accounting.set_caps(daily=1000, monthly=None)
    client = TestClient(create_app())
    with client.websocket_connect(PATH) as ws:
        ws.send_json({"type": "message", "id": 10, "content": "hello"})
        ws.send_json({"type": "emit_tokens", "id": 11})
        _read_until(ws, "tokens")
    assert [frame.get("id") for frame in gateway.received] == [10, 11]


@pytest.mark.real_auth
def test_unauthenticated_socket_is_closed_with_4401(gateway):
    client = TestClient(create_app())
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect(PATH) as ws:
            ws.receive_json()
    assert excinfo.value.code == 4401
    assert gateway.auth_headers == []


@pytest.mark.real_auth
def test_invalid_bearer_is_closed_with_4401(gateway):
    client = TestClient(create_app())
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect(PATH, headers={"Authorization": "Bearer nope"}) as ws:
            ws.receive_json()
    assert excinfo.value.code == 4401


@pytest.mark.real_auth
@pytest.mark.parametrize("method", ["bearer", "query", "cookie"])
def test_real_credentials_open_the_relay(gateway, method):
    auth.create_user("admin", "correct-horse-battery")
    token = auth.login("admin", "correct-horse-battery", "device", "phone")
    assert token is not None
    client = TestClient(create_app())
    path = PATH
    kwargs: dict = {}
    if method == "bearer":
        kwargs["headers"] = {"Authorization": f"Bearer {token}"}
    elif method == "query":
        path = f"{PATH}?access_token={token}"
    else:
        kwargs["headers"] = {"Cookie": f"jcode_session={token}"}
    with client.websocket_connect(path, **kwargs) as ws:
        ws.send_json({"type": "emit_tokens", "id": 12})
        _read_until(ws, "tokens")
    assert gateway.auth_headers == [f"Bearer {GATEWAY_TOKEN}"]


@pytest.mark.real_auth
def test_disallowed_origin_is_closed_with_4403(gateway):
    client = TestClient(create_app())
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect(PATH, headers={"Origin": "https://evil.example.com"}) as ws:
            ws.receive_json()
    assert excinfo.value.code == 4403


def test_unreachable_upstream_is_closed_with_1011(tmp_path, monkeypatch):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    token_file = tmp_path / "ui-token"
    token_file.write_text(GATEWAY_TOKEN, encoding="utf-8")
    monkeypatch.setattr(
        api_config,
        "settings",
        dataclasses.replace(
            api_config.settings,
            gateway_ws=f"ws://127.0.0.1:{port}/ws",
            token_file=str(token_file),
        ),
    )
    client = TestClient(create_app())
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect(PATH) as ws:
            ws.receive_json()
    assert excinfo.value.code == 1011


@pytest.mark.parametrize(
    "configured",
    [
        "ws://192.0.2.10:7643/ws",  # non-loopback host
        "ws://jcode.internal:7643/ws",  # a name, not loopback
        "wss://127.0.0.1:7643/ws",  # not a plain ws:// URL
        "http://127.0.0.1:7643/ws",  # wrong scheme
    ],
)
def test_non_loopback_gateway_ws_is_ignored(monkeypatch, configured):
    monkeypatch.setenv("JCODE_GATEWAY_WS", configured)
    monkeypatch.setattr(api_config, "settings", api_config.load_settings())
    assert gateway_proxy._gateway_url() == "ws://127.0.0.1:7643/ws"


def test_loopback_gateway_ws_is_used(monkeypatch):
    monkeypatch.setenv("JCODE_GATEWAY_WS", "ws://[::1]:9001/ws")
    monkeypatch.setattr(api_config, "settings", api_config.load_settings())
    assert gateway_proxy._gateway_url() == "ws://[::1]:9001/ws"
