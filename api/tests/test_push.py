from __future__ import annotations

import json

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from api import goals, push, sessions
from api.main import create_app


SESSION = "session_work_1_aaaa"
TOKEN = "ab" * 32


@pytest.fixture
def env(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    (session_dir / f"{SESSION}.json").write_text(json.dumps({"id": SESSION, "title": "Fix the build", "messages": []}), encoding="utf-8")
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "SESSIONS_DB", str(tmp_path / "missing.sqlite3"))
    monkeypatch.setenv("JCODE_GOALS_DIR", str(tmp_path / "goals"))
    monkeypatch.setenv("JCODE_PUSH_DEVICES_PATH", str(tmp_path / "push-devices.json"))
    monkeypatch.setenv("JCODE_CONFIG_PATH", str(tmp_path / "missing.toml"))
    for name in ("JCODE_APNS_KEY_PATH", "JCODE_APNS_KEY_ID", "JCODE_APNS_TEAM_ID", "JCODE_APNS_TOPIC"):
        monkeypatch.delenv(name, raising=False)
    push._jwt_cache.clear()
    # Run queued sends inline so tests can assert on them.
    monkeypatch.setattr(push, "run_async", lambda job: job())
    monkeypatch.setattr(goals, "message_sender", lambda session_id, content: {"ok": True})
    goals._judging.clear()
    return {"tmp": tmp_path, "client": TestClient(create_app())}


@pytest.fixture
def apns(env, monkeypatch):
    """Configure a throwaway APNs key and capture requests instead of sending them."""
    key = ec.generate_private_key(ec.SECP256R1())
    key_path = env["tmp"] / "AuthKey_TEST.p8"
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    monkeypatch.setenv("JCODE_APNS_KEY_PATH", str(key_path))
    monkeypatch.setenv("JCODE_APNS_KEY_ID", "KEYID12345")
    monkeypatch.setenv("JCODE_APNS_TEAM_ID", "TEAMID1234")
    requests: list[httpx.Request] = []
    replies: dict[str, httpx.Response] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return replies.get(request.url.path.rsplit("/", 1)[-1], httpx.Response(200))

    monkeypatch.setattr(push, "http_client_factory", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    return {"requests": requests, "replies": replies}


def _register(client, token=TOKEN, events=None, environment="sandbox"):
    body = {"token": token, "environment": environment}
    if events is not None:
        body["events"] = events
    response = client.post("/api/v2/push/devices", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_status_reports_unconfigured_without_a_key(env):
    assert env["client"].get("/api/v2/push/status").json()["configured"] is False


def test_register_and_delete_device(env):
    record = _register(env["client"], events=["goal", "turn_failed"])
    assert record["events"] == ["turn_failed", "goal"]
    assert push.load_devices()[TOKEN]["environment"] == "sandbox"
    assert env["client"].delete(f"/api/v2/push/devices/{TOKEN}").json() == {"ok": True, "removed": True}
    assert push.load_devices() == {}


def test_register_rejects_bad_input(env):
    client = env["client"]
    assert client.post("/api/v2/push/devices", json={"token": "nope"}).status_code == 400
    assert client.post("/api/v2/push/devices", json={"token": TOKEN, "environment": "beta"}).status_code == 400
    assert client.post("/api/v2/push/devices", json={"token": TOKEN, "events": ["everything"]}).status_code == 400


def test_unconfigured_server_sends_nothing(env, monkeypatch):
    _register(env["client"])
    monkeypatch.setattr(push, "http_client_factory", lambda: pytest.fail("should not send"))
    push.notify_turn_end(SESSION, "ok")


def test_turn_end_pushes_finished_with_session_title(env, apns):
    _register(env["client"])
    response = env["client"].post("/api/v2/internal/turn-end", json={"session_id": SESSION, "status": "ok"})
    assert response.json() == {"result": "ignored"}
    [request] = apns["requests"]
    assert request.url.host == "api.sandbox.push.apple.com"
    assert request.url.path == f"/3/device/{TOKEN}"
    assert request.headers["apns-topic"] == "com.jcode.cloud"
    assert request.headers["apns-push-type"] == "alert"
    assert request.headers["authorization"].startswith("bearer ")
    payload = json.loads(request.content)
    assert payload["aps"]["alert"] == {"title": "Fix the build", "body": "Finished replying."}
    assert payload["session_id"] == SESSION and payload["event"] == "turn_finished"


def test_turn_error_pushes_failed_only_to_devices_that_want_it(env, apns):
    _register(env["client"], events=["turn_finished"])
    _register(env["client"], token="cd" * 32, events=["turn_failed"])
    env["client"].post("/api/v2/internal/turn-end", json={"session_id": SESSION, "status": "error"})
    [request] = apns["requests"]
    assert request.url.path.endswith("cd" * 32)
    assert json.loads(request.content)["event"] == "turn_failed"


def test_turn_finished_is_quiet_while_a_goal_is_running(env, apns, monkeypatch):
    _register(env["client"])
    monkeypatch.setattr(goals, "judge_runner", lambda goal: ("session_judge_1_bbbb", "CONTINUE: keep going"))
    env["client"].put(f"/api/v2/sessions/{SESSION}/goal", json={"objective": "ship it"})
    goals.on_turn_end(SESSION, "ok", background=False)
    push.notify_turn_end(SESSION, "ok")
    assert apns["requests"] == []


def test_goal_met_pushes_once(env, apns, monkeypatch):
    _register(env["client"], events=["goal"])
    monkeypatch.setattr(goals, "judge_runner", lambda goal: ("session_judge_1_bbbb", "STOP: all tests pass"))
    env["client"].put(f"/api/v2/sessions/{SESSION}/goal", json={"objective": "ship it"})
    goals.on_turn_end(SESSION, "ok", background=False)
    assert goals.load_goal(SESSION)["status"] == "met"
    [request] = apns["requests"]
    assert json.loads(request.content)["aps"]["alert"]["body"] == "Goal met: all tests pass"


def test_gone_device_is_removed(env, apns):
    _register(env["client"])
    apns["replies"][TOKEN] = httpx.Response(410, json={"reason": "Unregistered"})
    push.notify_turn_end(SESSION, "ok")
    assert push.load_devices() == {}


def test_watcher_reports_running_sessions_that_end():
    watcher = push.SessionWatcher()
    assert watcher.scan([{"id": "a", "status": "Running"}, {"id": "b", "status": "Running"}, {"id": "c", "status": "crashed"}]) == []
    changes = watcher.scan([
        {"id": "a", "status": "Crashed"},
        {"id": "b", "status": "closed"},
        {"id": "c", "status": "crashed"},
        {"id": "d", "status": "stopped"},
    ])
    assert changes == [("a", "crashed")]
    assert watcher.scan([{"id": "a", "status": "Running"}]) == []
    assert watcher.scan([{"id": "a", "status": "exited"}]) == [("a", "stopped")]


def test_judge_sessions_never_push(env, apns, tmp_path):
    judge = "session_judge_9_cccc"
    (tmp_path / "sessions" / f"{judge}.json").write_text(json.dumps({"id": judge, "title": goals.JUDGE_TITLE}), encoding="utf-8")
    _register(env["client"])
    push.notify_turn_end(judge, "ok")
    assert apns["requests"] == []
