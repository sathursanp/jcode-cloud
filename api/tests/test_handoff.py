from __future__ import annotations

import json
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from api import handoff, sessions

SESSION_ID = "session_handoff_1700000000000_ab"


class FakeDiscord:
    """Loopback stand-in for the Discord REST API.

    ``hook(method, path, body)`` may return ``(status, payload, delay_seconds)`` to
    script a response; returning ``None`` uses the default behaviour.
    """

    def __init__(self):
        self.requests: list[dict] = []
        self.hook = None
        self._lock = threading.RLock()
        self._thread_count = 0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, _format, *_args):
                return

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                body = json.loads(raw.decode("utf-8")) if raw else None
                path = urlsplit(self.path).path
                with fake._lock:
                    fake.requests.append({"method": self.command, "path": path, "body": body})
                    scripted = fake.hook(self.command, path, body) if fake.hook else None
                    if scripted is None:
                        status, payload, delay = fake._default(self.command, path, body)
                    else:
                        status, payload, delay = scripted
                if delay:
                    time.sleep(delay)
                data = json.dumps(payload).encode("utf-8") if payload is not None else b""
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            do_GET = _handle
            do_POST = _handle

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.base_url = "http://127.0.0.1:%d/api/v10" % self.server.server_address[1]
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def _default(self, method, path, body):
        if method == "POST" and path.endswith("/threads"):
            with self._lock:
                self._thread_count += 1
                number = self._thread_count
            return 201, {"id": "thread-%d" % number, "name": body["name"], "guild_id": "guild-1", "type": 11}, 0
        if method == "POST" and path.endswith("/messages"):
            return 200, {"id": "message-1", "content": body.get("content")}, 0
        if method == "GET" and re.search(r"/channels/[^/]+$", path):
            channel_id = path.rsplit("/", 1)[1]
            return 200, {"id": channel_id, "guild_id": "guild-1", "name": "handoffs"}, 0
        if method == "GET" and re.search(r"/guilds/[^/]+$", path):
            return 200, {"id": path.rsplit("/", 1)[1], "name": "jcode"}, 0
        return 404, {"message": "Unknown route", "code": 0}, 0

    def start(self):
        self._thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def creates(self) -> list[dict]:
        return [r["body"] for r in self.requests if r["method"] == "POST" and r["path"].endswith("/threads")]

    def posts_to(self, thread_id: str) -> list[str]:
        suffix = "/channels/%s/messages" % thread_id
        return [
            r["body"].get("content", "")
            for r in self.requests
            if r["method"] == "POST" and r["path"].endswith(suffix)
        ]


def wait_for(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def make_session(directory: Path, session_id: str = SESSION_ID, **values) -> str:
    payload = {"status": "Active", "working_dir": "/tmp/project", "messages": [], **values}
    (directory / f"{session_id}.json").write_text(json.dumps(payload), encoding="utf-8")
    return session_id


@pytest.fixture
def discord():
    fake = FakeDiscord()
    fake.start()
    yield fake
    fake.stop()


@pytest.fixture
def env(tmp_path, monkeypatch, discord):
    sessions_dir = tmp_path / "sessions"
    sessions_dir.mkdir()
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(sessions_dir))
    for name in (
        "DISCORD_BOT_TOKEN",
        "DISCORD_CHANNEL_ID",
        "JCODE_HANDOFF_START_TIMEOUT",
        "JCODE_HANDOFF_STREAM_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("JCODE_HANDOFF_DISCORD_API", discord.base_url)
    monkeypatch.setenv("JCODE_HANDOFF_DISCORD_TOKEN", "test-token")
    monkeypatch.setenv("JCODE_HANDOFF_CHANNEL_ID", "chan-1")
    monkeypatch.setenv("JCODE_HANDOFF_STATE", str(tmp_path / "handoff.json"))
    monkeypatch.setenv("JCODE_HANDOFF_CONFIG", str(tmp_path / "missing.toml"))
    monkeypatch.setenv("JCODE_HANDOFF_STREAM_URL", "")
    monkeypatch.setattr(handoff, "_bridge", None)
    yield SimpleNamespace(sessions_dir=sessions_dir, monkeypatch=monkeypatch, discord=discord)
    if handoff._bridge is not None:
        handoff._bridge.shutdown()


def test_invalid_session_id_is_400(env):
    bridge = handoff.get_bridge()
    for bad in ["../etc", "session_", "session_a b", "None", None, 42]:
        with pytest.raises(handoff.HandoffError) as info:
            bridge.start_handoff(bad, "label")
        assert info.value.status == 400
    assert env.discord.creates() == []


def test_unknown_session_is_404(env):
    with pytest.raises(handoff.HandoffError) as info:
        handoff.get_bridge().start_handoff(SESSION_ID, "label")
    assert info.value.status == 404
    assert info.value.message == "session not found"


def test_start_returns_thread_url_with_guild_and_label_name(tmp_path, env):
    make_session(env.sessions_dir)

    result = handoff.start_handoff(SESSION_ID, "Fix the login bug")

    assert result == {
        "thread_id": "thread-1",
        "thread_name": "Fix the login bug",
        "thread_url": "https://discord.com/channels/guild-1/thread-1",
        "channel_name": "handoffs",
        "guild_name": "jcode",
        "already": False,
    }
    assert env.discord.creates() == [{"name": "Fix the login bug", "type": 11}]
    assert wait_for(lambda: any(SESSION_ID in text for text in env.discord.posts_to("thread-1")))


def test_label_is_trimmed_to_100_and_newlines_collapsed(env):
    make_session(env.sessions_dir)
    label = "Line one\r\n  line two\n" + "x" * 150

    result = handoff.start_handoff(SESSION_ID, label)

    expected = ("Line one line two " + "x" * 150)[:100]
    assert env.discord.creates()[0]["name"] == expected
    assert len(expected) == 100
    assert result["thread_name"] == expected


def test_second_start_reuses_the_thread(env):
    make_session(env.sessions_dir)

    first = handoff.start_handoff(SESSION_ID, "label")
    second = handoff.start_handoff(SESSION_ID, "label")

    assert len(env.discord.creates()) == 1
    assert second["already"] is True
    assert second["thread_url"] == first["thread_url"]


def test_deleted_stored_thread_is_recreated(env):
    make_session(env.sessions_dir)
    handoff.start_handoff(SESSION_ID, "label")

    def hook(method, path, body):
        if method == "GET" and path.endswith("/channels/thread-1"):
            return 404, {"message": "Unknown Channel", "code": 10003}, 0
        return None

    env.discord.hook = hook

    result = handoff.start_handoff(SESSION_ID, "label")

    assert result["already"] is False
    assert result["thread_id"] == "thread-2"
    assert len(env.discord.creates()) == 2


def test_missing_token_is_503_naming_the_config(env):
    make_session(env.sessions_dir)
    env.monkeypatch.setenv("JCODE_HANDOFF_DISCORD_TOKEN", "")
    env.monkeypatch.setenv("DISCORD_BOT_TOKEN", "")

    with pytest.raises(handoff.HandoffError) as info:
        handoff.start_handoff(SESSION_ID, "label")

    assert info.value.status == 503
    assert "discord_bot_token" in info.value.message
    assert "JCODE_HANDOFF_DISCORD_TOKEN" in info.value.message
    assert env.discord.requests == []


def test_missing_channel_is_503_naming_the_config(env):
    make_session(env.sessions_dir)
    env.monkeypatch.setenv("JCODE_HANDOFF_CHANNEL_ID", "")

    with pytest.raises(handoff.HandoffError) as info:
        handoff.start_handoff(SESSION_ID, "label")

    assert info.value.status == 503
    assert "discord_channel_id" in info.value.message
    assert env.discord.requests == []


def test_discord_403_is_502_with_discord_message(env):
    make_session(env.sessions_dir)
    env.discord.hook = lambda method, path, body: (
        (403, {"message": "Missing Permissions", "code": 50013}, 0)
        if method == "POST" and path.endswith("/threads")
        else None
    )

    with pytest.raises(handoff.HandoffError) as info:
        handoff.start_handoff(SESSION_ID, "label")

    assert info.value.status == 502
    assert "403" in info.value.message
    assert "Missing Permissions" in info.value.message


def test_slow_discord_past_start_timeout_is_504(env):
    make_session(env.sessions_dir)
    env.monkeypatch.setenv("JCODE_HANDOFF_START_TIMEOUT", "0.3")
    env.monkeypatch.setattr(handoff, "_bridge", None)
    env.discord.hook = lambda method, path, body: (
        (201, {"id": "thread-slow", "guild_id": "guild-1"}, 1.5)
        if method == "POST" and path.endswith("/threads")
        else None
    )

    with pytest.raises(handoff.HandoffError) as info:
        handoff.start_handoff(SESSION_ID, "label")

    assert info.value.status == 504


def test_guild_is_resolved_from_channel_when_thread_omits_it(env):
    make_session(env.sessions_dir)

    def hook(method, path, body):
        if method == "POST" and path.endswith("/threads"):
            return 201, {"id": "thread-9", "name": body["name"]}, 0
        if method == "GET" and path.endswith("/channels/chan-1"):
            return 200, {"id": "chan-1", "guild_id": "guild-7"}, 0
        return None

    env.discord.hook = hook

    result = handoff.start_handoff(SESSION_ID, "label")

    assert result["thread_url"] == "https://discord.com/channels/guild-7/thread-9"
    assert "@me" not in result["thread_url"]


def test_unresolvable_guild_is_502_not_an_me_url(env):
    make_session(env.sessions_dir)

    def hook(method, path, body):
        if method == "POST" and path.endswith("/threads"):
            return 201, {"id": "thread-9", "name": body["name"]}, 0
        if method == "GET" and path.endswith("/channels/chan-1"):
            return 200, {"id": "chan-1"}, 0
        return None

    env.discord.hook = hook

    with pytest.raises(handoff.HandoffError) as info:
        handoff.start_handoff(SESSION_ID, "label")

    assert info.value.status == 502


def test_inbound_message_relays_in_process_with_client_op_id(env):
    make_session(env.sessions_dir)
    handoff.start_handoff(SESSION_ID, "label")
    calls = []

    def perform(session_id, action):
        calls.append((session_id, action))
        return {"ok": True}

    env.monkeypatch.setattr(sessions, "perform_session_action", perform)

    handoff.get_bridge()._handle_message_create(
        {"id": "55", "channel_id": "thread-1", "content": "hey there", "author": {"id": "u1"}}
    )

    assert wait_for(lambda: calls)
    assert calls == [
        (
            SESSION_ID,
            {"action": "message", "content": "hey there", "client_op_id": "discord-55"},
        )
    ]


def test_inbound_failure_posts_error_text_to_thread(env):
    make_session(env.sessions_dir)
    handoff.start_handoff(SESSION_ID, "label")
    bridge = handoff.get_bridge()
    bridge.relay_backoff = 0.0
    calls = []

    def perform(session_id, action):
        calls.append(action)
        return {"ok": False, "detail": "Session not found"}

    env.monkeypatch.setattr(sessions, "perform_session_action", perform)

    bridge._handle_message_create({"id": "56", "channel_id": "thread-1", "content": "hello", "author": {}})

    expected = "[handoff] Unable to deliver that message (Session not found)"
    assert wait_for(lambda: expected in env.discord.posts_to("thread-1"))
    assert len(calls) == 3


def test_bang_and_empty_messages_are_ignored(env):
    make_session(env.sessions_dir)
    handoff.start_handoff(SESSION_ID, "label")
    bridge = handoff.get_bridge()
    calls = []

    def perform(session_id, action):
        calls.append(action["content"])
        return {"ok": True}

    env.monkeypatch.setattr(sessions, "perform_session_action", perform)

    bridge._handle_message_create({"id": "1", "channel_id": "thread-1", "content": "!private", "author": {}})
    bridge._handle_message_create({"id": "2", "channel_id": "thread-1", "content": "   ", "author": {}})
    bridge._handle_message_create({"id": "3", "channel_id": "thread-1", "content": "", "author": {}})
    bridge._handle_message_create({"id": "4", "channel_id": "thread-1", "content": "bot", "author": {"bot": True}})
    bridge._handle_message_create({"id": "5", "channel_id": "thread-1", "content": "real", "author": {}})

    assert wait_for(lambda: calls)
    time.sleep(0.2)
    assert calls == ["real"]


def test_resume_url_gets_version_and_encoding_query(env):
    bridge = handoff.get_bridge()

    bridge._on_ready({"session_id": "s1", "resume_gateway_url": "wss://gateway-us-east1-b.discord.gg"})
    assert bridge._resume_url == "wss://gateway-us-east1-b.discord.gg?v=10&encoding=json"

    bridge._on_ready({"session_id": "s1", "resume_gateway_url": "wss://resume.example?v=10&encoding=json"})
    assert bridge._resume_url == "wss://resume.example?v=10&encoding=json"


def test_compat_listener_routes(env):
    make_session(env.sessions_dir)
    bridge = handoff.get_bridge()
    server = handoff.start_compat_listener(bridge, 0)
    assert server is not None
    base = "http://127.0.0.1:%d" % server.server_address[1]

    def call(method, path, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(base + path, data=data, method=method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    try:
        assert call("GET", "/health")[0] == 200

        status, body = call("POST", "/handoff/post", {"session_id": SESSION_ID, "text": "hi"})
        assert (status, body) == (404, {"ok": False, "error": "no active handoff"})

        status, body = call("POST", "/handoff/start", {"session_id": "../bad", "label": "x"})
        assert (status, body) == (400, {"ok": False, "error": "Invalid session id"})

        status, body = call("POST", "/handoff/start", {"session_id": SESSION_ID, "label": "x"})
        assert status == 200
        assert body["ok"] is True
        assert body["thread_id"] == "thread-1"
        assert body["thread_url"] == "https://discord.com/channels/guild-1/thread-1"
        assert body["thread_name"] == "x"
        assert body["already"] is False

        status, body = call("POST", "/handoff/post", {"session_id": SESSION_ID, "text": "reply text"})
        assert (status, body) == (202, {"ok": True, "queued": True})
        assert wait_for(lambda: "reply text" in env.discord.posts_to("thread-1"))

        status, body = call("POST", "/handoff/stop", {"session_id": SESSION_ID})
        assert (status, body) == (200, {"ok": True, "stopped": True})
    finally:
        server.shutdown()
        server.server_close()


def test_compat_listener_start_errors_map_to_status(env):
    make_session(env.sessions_dir)
    bridge = handoff.get_bridge()
    server = handoff.start_compat_listener(bridge, 0)
    base = "http://127.0.0.1:%d" % server.server_address[1]
    try:
        env.monkeypatch.setenv("JCODE_HANDOFF_DISCORD_TOKEN", "")
        env.monkeypatch.setattr(bridge.rest, "token", "")
        request = urllib.request.Request(
            base + "/handoff/start",
            data=json.dumps({"session_id": SESSION_ID, "label": "x"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as info:
            urllib.request.urlopen(request, timeout=10)
        assert info.value.code == 503
        body = json.loads(info.value.read().decode("utf-8"))
        assert body["ok"] is False
        assert "discord_bot_token" in body["error"]
    finally:
        server.shutdown()
        server.server_close()


def test_compat_listener_unexpected_error_is_500_json(env):
    make_session(env.sessions_dir)
    bridge = handoff.get_bridge()

    def boom(session_id, label=""):
        raise RuntimeError("boom")

    env.monkeypatch.setattr(bridge, "start_handoff", boom)
    server = handoff.start_compat_listener(bridge, 0)
    base = "http://127.0.0.1:%d" % server.server_address[1]
    try:
        request = urllib.request.Request(
            base + "/handoff/start",
            data=json.dumps({"session_id": SESSION_ID}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as info:
            urllib.request.urlopen(request, timeout=10)
        assert info.value.code == 500
        assert json.loads(info.value.read().decode("utf-8")) == {"ok": False, "error": "internal error"}
    finally:
        server.shutdown()
        server.server_close()


def test_compat_listener_bind_failure_returns_none(env):
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    try:
        port = blocker.getsockname()[1]
        assert handoff.start_compat_listener(handoff.get_bridge(), port) is None
    finally:
        blocker.close()


def test_status_endpoint_is_loopback_only(env):
    from fastapi.testclient import TestClient

    from api.main import create_app

    client = TestClient(create_app())
    response = client.get("/api/v2/handoff/status")
    assert response.status_code == 200
    assert set(response.json()) == {"gateway_connected", "active"}

    forwarded = client.get("/api/v2/handoff/status", headers={"x-forwarded-for": "100.64.0.9"})
    assert forwarded.status_code == 403


def test_ensure_log_handler_adds_one_handler_and_is_idempotent(monkeypatch):
    import logging

    logger = logging.getLogger("jcode.handoff.test-handler")
    monkeypatch.setattr(logger, "handlers", [])
    monkeypatch.setattr(logger, "propagate", True)
    monkeypatch.setattr(logger, "level", logging.NOTSET)
    monkeypatch.setattr(handoff, "LOG", logger)

    handoff.ensure_log_handler()
    handoff.ensure_log_handler()

    assert len(logger.handlers) == 1
    assert logger.propagate is False
    assert logger.level == logging.INFO


def test_place_lookup_failure_still_hands_off_and_retries_later(env):
    make_session(env.sessions_dir)
    failing = {"on": True}

    def hook(method, path, body):
        if failing["on"] and method == "GET" and path.endswith("/guilds/guild-1"):
            return 500, {"message": "boom"}, 0
        return None

    env.discord.hook = hook

    first = handoff.start_handoff(SESSION_ID, "label")
    assert first["thread_url"] == "https://discord.com/channels/guild-1/thread-1"
    assert (first["channel_name"], first["guild_name"]) == ("", "")

    failing["on"] = False
    second = handoff.start_handoff(SESSION_ID, "label")
    assert second["already"] is True
    assert (second["channel_name"], second["guild_name"]) == ("handoffs", "jcode")


def test_place_names_are_looked_up_once(env):
    make_session(env.sessions_dir)
    make_session(env.sessions_dir, "session_other_1700000000000_cd")

    handoff.start_handoff(SESSION_ID, "one")
    handoff.start_handoff("session_other_1700000000000_cd", "two")

    guild_gets = [r for r in env.discord.requests if r["method"] == "GET" and "/guilds/" in r["path"]]
    assert len(guild_gets) == 1
