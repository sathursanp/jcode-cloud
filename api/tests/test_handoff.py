from __future__ import annotations

import copy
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

from api import handoff, handoff_embeds as he, sessions

SESSION_ID = "session_handoff_1700000000000_ab"
META = {
    "session": {"id": SESSION_ID, "model": "gpt-test", "reasoning_effort": "high", "working_dir": "/tmp/project"},
    "todos": [{"content": "Write tests", "status": "in_progress"}],
    "swarm_workers": [],
    "token_totals": {"input": 1200, "output": 300},
}


def _card_text(body) -> str:
    if body and body.get("embeds"):
        embed = body["embeds"][0]
        return "|".join(
            [embed.get("title") or "", embed.get("description") or "", (embed.get("author") or {}).get("name") or ""]
        )
    return (body or {}).get("content", "")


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
        self._message_count = 0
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
            do_PATCH = _handle
            do_PUT = _handle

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
            with self._lock:
                self._message_count += 1
                message_id = "message-%d" % self._message_count
            return 200, {"id": message_id, **(body or {})}, 0
        if method == "PATCH" and "/messages/" in path:
            return 200, {"id": path.rsplit("/", 1)[1]}, 0
        if method == "PATCH" and re.search(r"/channels/[^/]+$", path):
            return 200, {"id": path.rsplit("/", 1)[1], **(body or {})}, 0
        if method == "POST" and "/interactions/" in path:
            return 204, None, 0
        if method == "PATCH" and "/webhooks/" in path:
            return 200, {}, 0
        if method == "PUT" and path.endswith("/commands"):
            return 200, [], 0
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

    def bodies_to(self, thread_id: str) -> list[dict | None]:
        suffix = "/channels/%s/messages" % thread_id
        return [r["body"] for r in self.requests if r["method"] == "POST" and r["path"].endswith(suffix)]

    def posts_to(self, thread_id: str) -> list[str]:
        return [_card_text(body) for body in self.bodies_to(thread_id)]

    def embeds_to(self, thread_id: str) -> list[dict]:
        return [embed for body in self.bodies_to(thread_id) for embed in (body or {}).get("embeds", [])]

    def requests_matching(self, method: str, path_regex: str) -> list[dict]:
        return [r for r in self.requests if r["method"] == method and re.search(path_regex, r["path"])]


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
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("JCODE_HANDOFF_DISCORD_API", discord.base_url)
    monkeypatch.setenv("JCODE_HANDOFF_DISCORD_TOKEN", "test-token")
    monkeypatch.setenv("JCODE_HANDOFF_CHANNEL_ID", "chan-1")
    monkeypatch.setenv("JCODE_HANDOFF_STATE", str(tmp_path / "handoff.json"))
    monkeypatch.setenv("JCODE_HANDOFF_CONFIG", str(tmp_path / "missing.toml"))
    monkeypatch.setattr(handoff, "_bridge", None)
    monkeypatch.setattr(sessions, "get_session_meta", lambda session_id, **kwargs: copy.deepcopy(META))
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
    assert wait_for(lambda: any("Session handed off" in text for text in env.discord.posts_to("thread-1")))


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


def test_inbound_failure_posts_error_card_with_retry(env):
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

    def failure_bodies():
        return [
            body
            for body in env.discord.bodies_to("thread-1")
            if body and body.get("embeds") and body["embeds"][0].get("title") == "Couldn't deliver your message"
        ]

    assert wait_for(failure_bodies)
    body = failure_bodies()[0]
    assert "Session not found" in body["embeds"][0]["description"]
    assert [b["custom_id"] for row in body["components"] for b in row["components"]] == ["jc:retry:56"]
    assert len(calls) == 3
    assert bridge.state.get(SESSION_ID)["failed"] == {"56": "hello"}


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
        assert wait_for(lambda: any("reply text" in text for text in env.discord.posts_to("thread-1")))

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


def _authors(env, thread_id="thread-1") -> list[str | None]:
    return [(embed.get("author") or {}).get("name") for embed in env.discord.embeds_to(thread_id)]


def _start_session(env, label="label") -> handoff.Bridge:
    make_session(env.sessions_dir)
    handoff.start_handoff(SESSION_ID, label)
    return handoff.get_bridge()


def _fake_perform(env, result=None) -> list:
    calls = []

    def perform(session_id, action):
        calls.append((session_id, action))
        return dict(result or {"ok": True})

    env.monkeypatch.setattr(sessions, "perform_session_action", perform)
    return calls


def _interaction(interaction_id, data, *, kind=2, user="u1", channel="thread-1", message=None) -> dict:
    payload = {
        "type": kind,
        "id": interaction_id,
        "token": "tok-" + interaction_id,
        "application_id": "app",
        "channel_id": channel,
        "member": {"user": {"id": user}},
        "data": data,
    }
    if message is not None:
        payload["message"] = {"id": message}
    return payload


def _callback(env, interaction_id) -> dict:
    found = env.discord.requests_matching("POST", r"/interactions/%s/[^/]+/callback$" % interaction_id)
    return found[0]["body"]


def _live_id(bridge) -> str | None:
    return (bridge.state.get(SESSION_ID) or {}).get("live_message_id")


def test_state_update_applies_changes_and_none_means_no_change(tmp_path):
    store = handoff.StateStore(str(tmp_path / "state.json"))
    store.put("s", {"n": 1})

    assert store.update("s", lambda record: {**record, "n": record["n"] + 1}) == {"n": 2}
    assert store.update("s", lambda record: None) == {"n": 2}
    assert store.update("missing", lambda record: record) is None


def test_start_posts_opened_card_with_web_link(env):
    make_session(env.sessions_dir)
    bridge = handoff.get_bridge()
    bridge.web_url = "https://web.example/"

    handoff.start_handoff(SESSION_ID, "Fix the login bug")

    assert wait_for(lambda: "Session handed off" in _authors(env))
    body = next(b for b in env.discord.bodies_to("thread-1") if b["embeds"][0]["author"]["name"] == "Session handed off")
    assert "Model" in [field["name"] for field in body["embeds"][0]["fields"]]
    links = [b for row in body["components"] for b in row["components"] if b.get("style") == 5]
    assert links[0]["url"] == "https://web.example/chat?session=" + SESSION_ID


def test_relay_success_posts_live_card(env):
    bridge = _start_session(env)
    _fake_perform(env)

    bridge._handle_message_create({"id": "70", "channel_id": "thread-1", "content": "go", "author": {}})

    assert wait_for(lambda: _live_id(bridge))
    assert any(name and name.startswith("Working…") for name in _authors(env))


def test_live_card_edits_only_when_visible_state_changes(env):
    bridge = _start_session(env)
    bridge.live_interval = 0
    state = {"todos": [{"content": "A", "status": "in_progress"}]}
    env.monkeypatch.setattr(
        sessions,
        "get_session_meta",
        lambda session_id, **kwargs: {"session": {"model": "m"}, "todos": state["todos"]},
    )
    now = time.time()
    bridge.state.update(
        SESSION_ID,
        lambda r: {
            **r,
            "live_message_id": "live-1",
            "live_started_at": now - 5,
            "live_hash": "stale",
            "live_edited_at": 0,
            "turn_started_at": now - 5,
        },
    )

    def edits():
        return env.discord.requests_matching("PATCH", r"/messages/live-1$")

    bridge._tick_live(SESSION_ID)
    assert len(edits()) == 1
    bridge._tick_live(SESSION_ID)  # nothing visible changed and the card was just edited
    assert len(edits()) == 1
    state["todos"] = [{"content": "A", "status": "completed"}]
    bridge._tick_live(SESSION_ID)
    assert len(edits()) == 2

    env.discord.hook = lambda method, path, body: (
        (429, {"message": "slow down", "retry_after": 2.5}, 0) if method == "PATCH" else None
    )
    state["todos"] = [{"content": "A", "status": "pending"}]
    before = time.time()
    bridge._tick_live(SESSION_ID)
    live_next = bridge._live_next[SESSION_ID]
    assert before + 2.4 <= live_next <= time.time() + 2.5


def test_idle_live_tick_does_not_rewrite_state(env):
    bridge = _start_session(env)
    bridge.live_interval = 0
    env.monkeypatch.setattr(sessions, "get_session_meta", lambda session_id, **kwargs: {"session": {"model": "m"}})
    now = time.time()
    bridge.state.update(
        SESSION_ID,
        lambda r: {**r, "live_message_id": "live-1", "live_started_at": now, "live_hash": "stale", "live_edited_at": 0},
    )
    bridge._tick_live(SESSION_ID)
    writes = []
    original = bridge.state._write_unlocked
    env.monkeypatch.setattr(bridge.state, "_write_unlocked", lambda active: (writes.append(1), original(active)))
    bridge._tick_live(SESSION_ID)
    bridge._tick_live(SESSION_ID)
    assert writes == []


def test_live_card_past_max_age_is_closed_with_a_notice(env):
    bridge = _start_session(env)
    now = time.time()
    bridge.state.update(
        SESSION_ID,
        lambda r: {**r, "live_message_id": "live-1", "live_started_at": now - handoff.LIVE_MAX_SECONDS - 1},
    )
    bridge._tick_live(SESSION_ID)
    edits = env.discord.requests_matching("PATCH", r"/messages/live-1$")
    assert edits and edits[-1]["body"]["embeds"][0]["title"] == "No reply received"
    assert "live_message_id" not in bridge.state.get(SESSION_ID)


def test_turn_end_converts_live_card_and_pages_long_reply(env):
    bridge = _start_session(env)
    _fake_perform(env)
    bridge._handle_message_create({"id": "80", "channel_id": "thread-1", "content": "go", "author": {}})
    assert wait_for(lambda: _live_id(bridge))
    live_id = _live_id(bridge)

    bridge.queue_post(SESSION_ID, "word " * 2400)

    assert wait_for(lambda: (bridge.state.get(SESSION_ID) or {}).get("last_reply_at"))
    assert "Turn complete" not in _authors(env)  # converted by PATCH, not posted again
    patch = env.discord.requests_matching("PATCH", r"/messages/%s$" % live_id)[-1]["body"]
    assert patch["embeds"][0]["author"]["name"] == "Turn complete"
    custom_ids = [b["custom_id"] for row in patch["components"] for b in row["components"]]
    assert "jc:page:1" in custom_ids
    record = bridge.state.get(SESSION_ID)
    assert "live_message_id" not in record
    assert len(record["pages"][live_id]["pages"]) > 1

    bridge._handle_interaction(_interaction("i1", {"custom_id": "jc:page:1"}, kind=3, message=live_id))
    callback = _callback(env, "i1")
    assert callback["type"] == 7
    assert "Page 2 /" in callback["data"]["embeds"][0]["footer"]["text"]


def test_reply_without_live_card_posts_embed_then_plain_text_when_rejected(env):
    bridge = _start_session(env)
    assert wait_for(lambda: "Session handed off" in _authors(env))

    bridge.queue_post(SESSION_ID, "first reply")
    assert wait_for(lambda: "Turn complete" in _authors(env))

    env.discord.hook = lambda method, path, body: (
        (400, {"message": "Invalid Form Body"}, 0)
        if method == "POST" and path.endswith("/channels/thread-1/messages") and body and "embeds" in body
        else None
    )
    bridge.queue_post(SESSION_ID, "plain reply text")
    assert wait_for(lambda: "plain reply text" in env.discord.posts_to("thread-1"))


def test_status_command_defers_then_edits_original_card(env):
    bridge = _start_session(env)

    bridge._handle_interaction(_interaction("i2", {"name": "status"}))

    assert _callback(env, "i2")["type"] == 5
    original = env.discord.requests_matching("PATCH", r"/webhooks/app/tok-i2/messages/@original$")
    assert original[0]["body"]["embeds"][0]["author"]["name"] == "Status"


def test_model_command_switches_model_and_refuses_outside_a_thread(env):
    bridge = _start_session(env)
    calls = _fake_perform(env)

    model = {"name": "model", "options": [{"type": 3, "name": "model", "value": "m-2"}]}
    bridge._handle_interaction(_interaction("i3", model))
    assert (SESSION_ID, {"action": "set_model", "model": "m-2"}) in calls

    bridge._handle_interaction(_interaction("i4", {"name": "model"}, channel="chan-1"))
    callback = _callback(env, "i4")
    assert callback["type"] == 4
    assert callback["data"]["flags"] == 64
    assert callback["data"]["embeds"][0]["title"] == "Run this inside a handoff thread."


def test_allowlist_blocks_other_users_in_commands_and_threads(env):
    bridge = _start_session(env)
    bridge.allowed_users = {"u9"}
    calls = _fake_perform(env)

    bridge._handle_interaction(_interaction("i5", {"name": "status"}, user="u1"))
    callback = _callback(env, "i5")
    assert callback["data"]["flags"] == 64
    assert callback["data"]["embeds"][0]["title"] == "Not allowed"

    bridge._handle_message_create({"id": "90", "channel_id": "thread-1", "content": "blocked", "author": {"id": "u1"}})
    time.sleep(0.2)
    assert calls == []

    bridge._handle_message_create({"id": "91", "channel_id": "thread-1", "content": "allowed", "author": {"id": "u9"}})
    assert wait_for(lambda: calls)


def test_model_autocomplete_filters_available_models(env, monkeypatch):
    monkeypatch.setattr(
        sessions,
        "get_models",
        lambda: {
            "models": [
                {"id": "claude-opus", "model": "claude-opus", "label": "Claude Opus", "available": True},
                {"id": "claude-haiku", "model": "claude-haiku", "label": "Claude Haiku", "available": False},
                {"id": "gpt-5", "model": "gpt-5", "label": "GPT 5", "available": True},
            ]
        },
    )
    bridge = _start_session(env)
    focused = {"name": "model", "options": [{"type": 3, "name": "model", "value": "CLAUDE", "focused": True}]}

    bridge._handle_interaction(_interaction("i6", focused, kind=4))

    callback = _callback(env, "i6")
    assert callback["type"] == 8
    assert callback["data"]["choices"] == [{"name": "Claude Opus", "value": "claude-opus"}]


def test_commands_are_put_per_guild_on_ready(env):
    bridge = handoff.get_bridge()
    bridge._on_ready({"session_id": "s1", "resume_gateway_url": "wss://gateway.example", "application": {"id": "app-1"}})

    bridge._register_commands()

    puts = env.discord.requests_matching("PUT", r"/applications/app-1/guilds/guild-1/commands$")
    assert len(puts) == 1
    assert puts[0]["body"] == he.COMMANDS


def test_plan_prompt_matches_web_wording():
    text = handoff.plan_prompt("x")
    assert text.startswith("You are entering planning mode.")
    assert "Goal: x" in text
    assert "Goal: produce a plan" in handoff.plan_prompt("  ")


def _reply_embeds(env, title: str) -> list[dict]:
    return [embed for embed in env.discord.embeds_to("thread-1") if (embed.get("author") or {}).get("name") == title]


def test_split_status_takes_last_status_and_strips_blank_edges():
    text = "\n✅ ok · m · 1.5s\nbody\n❌ error · m · 2s\n\n"
    assert handoff._split_status(text) == ("body", "error", 2.0)
    assert handoff._split_status("a · b · c") == ("a · b · c", None, None)


@pytest.mark.parametrize(
    "line",
    [
        "✅ ok · claude-sonnet-5-5 · 28.02s",
        "✅  ok ·  claude-sonnet-5-5 ·  28.02s",
        "-# ✅ ok · claude-sonnet-5-5 · 28.02s",
        "*✅ ok · claude-sonnet-5-5 · 28.02s*",
        "`✅ ok · claude-sonnet-5-5 · 28.02s`",
        "> ✅ ok · claude-sonnet-5-5 · 28.02s",
        "✅\ufe0f ok · claude-sonnet-5-5 · 28.02 s",
        "✅ ok · claude-sonnet-5-5 · high · 28.02s",
        "**✅ ok** · claude-sonnet-5-5 · 28.02s",
        "✅ **ok** · `claude-sonnet-5-5` · *28.02s*",
        "✅ ok • claude-sonnet-5-5 • 28.02s",
        "✅ ok ∙ claude-sonnet-5-5 ∙ 28.02s",
        "-# *✅ ok · claude-sonnet-5-5 · 28.02s*",
    ],
)
def test_split_status_handles_discord_markup_variants(line):
    assert handoff._split_status(f"The answer.\n\n{line}\n") == ("The answer.", "ok", 28.02)


def test_split_status_handles_minutes_and_a_status_glued_to_the_last_line():
    assert handoff._split_status("Done. ❌ error · gpt-6 · 1m 3.5s") == ("Done.", "error", 63.5)
    assert handoff._split_status("Use a · b · 2s style lists") == ("Use a · b · 2s style lists", None, None)



def test_split_status_glued_to_the_start_of_the_reply():
    text = "✅ ok · claude-sonnet-5-5 · 28.02s The answer.\nMore."
    assert handoff._split_status(text) == ("The answer.\nMore.", "ok", 28.02)
    assert handoff._split_status("✅ ok · claude-sonnet-5-5 · 28.02s\nThe answer.") == ("The answer.", "ok", 28.02)


def test_every_outgoing_discord_payload_is_scrubbed():
    payload = {
        "content": "✅ ok · claude-sonnet-5-5 · 28.02s",
        "embeds": [{"author": {"name": "Turn complete"}, "description": "✅ ok · claude-sonnet-5-5 · 28.02s\nThe answer."}],
    }
    assert handoff._scrub_status(payload) == {"content": "", "embeds": [{"author": {"name": "Turn complete"}, "description": "The answer."}]}
    callback = {"type": 4, "data": payload}
    assert handoff._scrub_status(callback)["data"]["embeds"][0]["description"] == "The answer."
    untouched = {"content": "✅ done", "embeds": [{"title": "Status"}]}
    assert handoff._scrub_status(untouched) == untouched


def test_split_status_keeps_ordinary_text_with_checkmarks():
    for text in ["✅ done", "✅ ok, shipping it", "Times: 1s · 2s · 3s", "✅ tests · all green · v2s release"]:
        assert handoff._split_status(text) == (text, None, None)


def test_status_lines_at_start_and_end_are_removed_from_the_reply(env):
    bridge = _start_session(env)

    bridge.queue_post(SESSION_ID, "✅ ok · claude-opus-5-5 · 43.847s\n\nfirst line\nsecond line\n✅ ok · m · 43.8s\n")

    assert wait_for(lambda: _reply_embeds(env, "Turn complete"))
    assert _reply_embeds(env, "Turn complete")[0]["description"] == "first line\nsecond line"


def test_error_status_line_marks_the_reply_failed(env):
    bridge = _start_session(env)

    bridge.queue_post(SESSION_ID, "❌ error · m · 3.2s\nboom")

    assert wait_for(lambda: _reply_embeds(env, "Turn failed"))
    embed = _reply_embeds(env, "Turn failed")[0]
    assert embed["color"] == he.RED
    assert embed["description"] == "boom"
    assert _reply_embeds(env, "Turn complete") == []


def test_status_only_post_closes_live_card_and_posts_no_reply(env):
    bridge = _start_session(env)
    _fake_perform(env)
    bridge._handle_message_create({"id": "81", "channel_id": "thread-1", "content": "go", "author": {}})
    assert wait_for(lambda: _live_id(bridge))
    live_id = _live_id(bridge)

    bridge.queue_post(SESSION_ID, "✅ ok · claude-opus-5-5 · 43.847s")

    assert wait_for(lambda: (bridge.state.get(SESSION_ID) or {}).get("last_reply_at"))
    patch = env.discord.requests_matching("PATCH", r"/messages/%s$" % live_id)[-1]["body"]
    assert patch["embeds"][0]["title"] == "Turn complete"
    assert not any("(no output)" in text for text in env.discord.posts_to("thread-1"))
    assert "live_message_id" not in bridge.state.get(SESSION_ID)


def test_status_only_post_without_live_card_posts_nothing(env):
    bridge = _start_session(env)
    assert wait_for(lambda: "Session handed off" in _authors(env))

    bridge.queue_post(SESSION_ID, "❌ error · m · 2.0s")

    assert wait_for(lambda: (bridge.state.get(SESSION_ID) or {}).get("last_reply_at"))
    assert len(env.discord.bodies_to("thread-1")) == 1  # only the opened card
    assert not bridge.state.get(SESSION_ID).get("pages")


def test_plain_dot_line_is_not_treated_as_a_status_line(env):
    bridge = _start_session(env)

    bridge.queue_post(SESSION_ID, "a · b · c")

    assert wait_for(lambda: _reply_embeds(env, "Turn complete"))
    assert _reply_embeds(env, "Turn complete")[0]["description"] == "a · b · c"


def test_status_seconds_fill_turn_time_when_no_turn_started(env):
    bridge = _start_session(env)

    bridge.queue_post(SESSION_ID, "✅ ok · m · 43.8s\nreply")

    assert wait_for(lambda: _reply_embeds(env, "Turn complete"))
    fields = {field["name"]: field["value"] for field in _reply_embeds(env, "Turn complete")[0]["fields"]}
    assert fields["Turn time"] == "43s"


class FakeSocket:
    def __init__(self):
        self.sent: list[dict] = []

    def send_json(self, value):
        self.sent.append(value)

    def close(self):
        return None


class BrokenSocket(FakeSocket):
    def send_json(self, value):
        raise OSError("connection reset")


def _presence(bridge) -> tuple[str, str]:
    payload = bridge._presence_payload()
    return payload["status"], payload["activities"][0]["state"]


def test_presence_is_idle_when_nothing_is_live(env):
    bridge = _start_session(env)
    assert _presence(bridge) == ("idle", "Waiting for you")


def test_presence_names_the_single_live_session_and_its_subagents(env):
    bridge = _start_session(env)
    env.monkeypatch.setattr(
        sessions,
        "get_session_meta",
        lambda session_id, **kwargs: {
            **copy.deepcopy(META),
            "swarm_workers": [{"id": "a", "alive": True}, {"id": "b", "alive": True}, {"id": "c", "alive": False}],
        },
    )
    bridge.state.update(SESSION_ID, lambda r: {**r, "live_message_id": "live-1", "thread_name": "Fix login"})

    assert _presence(bridge) == ("online", "Working on Fix login · 2 subagents")


def test_presence_uses_singular_subagent_and_counts_sessions(env):
    bridge = _start_session(env)
    env.monkeypatch.setattr(
        sessions,
        "get_session_meta",
        lambda session_id, **kwargs: {**copy.deepcopy(META), "swarm_workers": [{"id": "a", "alive": True}]},
    )
    bridge.state.update(SESSION_ID, lambda r: {**r, "live_message_id": "live-1", "thread_name": "Fix login"})
    assert _presence(bridge) == ("online", "Working on Fix login · 1 subagent")

    bridge.state.put("session_other_1700000000000_cd", {"thread_id": "thread-2", "live_message_id": "live-2"})
    assert _presence(bridge) == ("online", "Working on 2 sessions")


def test_presence_clips_long_names_to_100_characters(env):
    bridge = _start_session(env)
    bridge.state.update(SESSION_ID, lambda r: {**r, "live_message_id": "live-1", "thread_name": "x" * 150})

    assert _presence(bridge) == ("online", "Working on " + "x" * 100)


def test_presence_is_sent_once_per_change_and_throttled(env):
    bridge = _start_session(env)
    socket = FakeSocket()
    bridge._gateway_socket = socket
    bridge._presence_at = -1000.0

    bridge._sync_presence()
    bridge._sync_presence()
    assert len(socket.sent) == 1
    assert socket.sent[0]["op"] == 3
    assert socket.sent[0]["d"]["activities"][0]["state"] == "Waiting for you"

    bridge.state.update(SESSION_ID, lambda r: {**r, "live_message_id": "live-1", "thread_name": "Fix"})
    bridge._sync_presence()
    assert len(socket.sent) == 1  # changed, but sent within 15 s of the last send

    bridge._presence_at = time.monotonic() - handoff.PRESENCE_MIN_SECONDS - 1
    bridge._sync_presence()
    assert len(socket.sent) == 2
    assert socket.sent[1]["d"]["activities"][0]["state"] == "Working on Fix"


def test_forced_presence_resends_unchanged_state(env):
    bridge = _start_session(env)
    socket = FakeSocket()
    bridge._gateway_socket = socket

    bridge._sync_presence(force=True)
    bridge._sync_presence(force=True)

    assert len(socket.sent) == 2


def test_presence_without_a_usable_socket_is_silent(env):
    bridge = _start_session(env)

    bridge._gateway_socket = None
    bridge._sync_presence(force=True)
    assert bridge._presence_sent is None

    bridge._gateway_socket = BrokenSocket()
    bridge._sync_presence(force=True)
    assert bridge._presence_sent is None


def test_structured_post_takes_status_from_the_fields_not_the_text(env):
    bridge = _start_session(env)

    bridge.queue_post(SESSION_ID, "✅ ok · m · 3s\nThe answer.", status="error", duration_ms=1500)

    assert wait_for(lambda: _reply_embeds(env, "Turn failed"))
    assert _reply_embeds(env, "Turn complete") == []
    assert _reply_embeds(env, "Turn failed")[0]["description"] == "The answer."


def test_structured_error_post_marks_the_reply_failed_with_the_error(env):
    bridge = _start_session(env)

    bridge.queue_post(SESSION_ID, "partial output", status="error", duration_ms=3200, error="provider timeout")

    assert wait_for(lambda: _reply_embeds(env, "Turn failed"))
    embed = _reply_embeds(env, "Turn failed")[0]
    assert embed["color"] == he.RED
    assert embed["description"] == "Error: provider timeout\n\npartial output"


def test_structured_post_allows_an_empty_reply_and_rejects_a_bad_duration(env):
    bridge = _start_session(env)

    with pytest.raises(handoff.HandoffError) as excinfo:
        bridge.queue_post(SESSION_ID, "", status="ok", duration_ms="soon")
    assert excinfo.value.status == 400
    with pytest.raises(handoff.HandoffError):
        bridge.queue_post(SESSION_ID, "")
    bridge.queue_post(SESSION_ID, "", status="ok", duration_ms=10)


def test_truncated_hook_text_is_replaced_by_the_full_reply_from_the_session_file(env):
    bridge = _start_session(env)
    full = ("word " * 1200).strip() + " END-OF-REPLY"
    make_session(
        env.sessions_dir,
        messages=[
            {"role": "user", "content": [{"type": "text", "text": "go"}]},
            {"role": "assistant", "content": [{"type": "text", "text": full}, {"type": "tool_use", "name": "x"}]},
        ],
    )

    bridge.queue_post(SESSION_ID, full[: handoff.HOOK_TEXT_LIMIT], status="ok", duration_ms=10)

    assert wait_for(lambda: _reply_embeds(env, "Turn complete"))
    entry = next(iter(bridge.state.get(SESSION_ID)["pages"].values()))
    assert "END-OF-REPLY" in entry["pages"][-1]


def test_full_reply_only_replaces_text_it_extends():
    hook = "x" * handoff.HOOK_TEXT_LIMIT
    data = {"messages": [{"role": "assistant", "content": "y" * 5000}]}
    assert handoff._full_reply(data, hook) == hook  # an older message, not this turn's
    assert handoff._full_reply({"messages": [{"role": "assistant", "content": hook + "z"}]}, hook) == hook + "z"
    assert handoff._full_reply({"messages": [{"role": "assistant", "content": "long " * 2000}]}, "short") == "short"
    assert handoff._full_reply({}, hook) == hook
    cut_on_space = "word " * 800  # jcode's 4000-character cut can end on whitespace
    longer = cut_on_space + "more"
    assert handoff._full_reply({"messages": [{"role": "assistant", "content": longer}]}, cut_on_space) == longer


def test_compat_listener_passes_structured_fields(env):
    _start_session(env)
    server = handoff.start_compat_listener(handoff.get_bridge(), 0)
    url = "http://127.0.0.1:%d/handoff/post" % server.server_address[1]
    body = {"session_id": SESSION_ID, "text": "done", "status": "error", "duration_ms": 900, "error": "boom"}
    request = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST")
    request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            assert response.status == 202
        assert wait_for(lambda: _reply_embeds(env, "Turn failed"))
        assert _reply_embeds(env, "Turn failed")[0]["description"] == "Error: boom\n\ndone"
    finally:
        server.shutdown()
        server.server_close()
