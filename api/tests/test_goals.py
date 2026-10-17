from __future__ import annotations

import base64
import json

import pytest
from fastapi.testclient import TestClient

from api import goals, sessions
from api.main import create_app


PARENT = "session_parent_1_aaaa"
JUDGE = "session_judge_9_cccc"


class _FakeAccounting:
    def __init__(self, capped=None):
        self.capped = capped

    def cap_exceeded(self):
        return self.capped

    def record_tokens(self, input, output):
        pass
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\nfake-png-bytes").decode()


@pytest.fixture
def env(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    (session_dir / f"{PARENT}.json").write_text(
        json.dumps({"id": PARENT, "title": "work", "working_dir": str(tmp_path), "messages": [
            {"role": "user", "content": [{"type": "text", "text": "build the thing"}]},
            {"role": "assistant", "content": [{"type": "text", "text": "done, I think"}]},
        ]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "SESSIONS_DB", str(tmp_path / "missing.sqlite3"))
    monkeypatch.setattr(sessions, "ACTIVE_PIDS_DIR", str(tmp_path / "active"))
    monkeypatch.setattr(sessions, "INTERNAL_PIDS_DIR", str(tmp_path / "internal"))
    monkeypatch.setenv("JCODE_GOALS_DIR", str(tmp_path / "goals"))
    sent: list[tuple[str, str]] = []
    verdicts: list[object] = []

    def fake_sender(session_id, content):
        sent.append((session_id, content))
        return {"ok": True}

    def fake_judge(goal):
        value = verdicts.pop(0)
        if isinstance(value, Exception):
            raise value
        return "session_judge_1_bbbb", value

    monkeypatch.setattr(goals, "message_sender", fake_sender)
    monkeypatch.setattr(goals, "judge_runner", fake_judge)
    monkeypatch.setattr(goals, "accounting", _FakeAccounting())
    monkeypatch.setattr(sessions, "accounting", _FakeAccounting())
    goals._judging.clear()
    return {"dir": session_dir, "sent": sent, "verdicts": verdicts, "client": TestClient(create_app())}


def _set(client, **body):
    response = client.put(f"/api/v2/sessions/{PARENT}/goal", json={"objective": "ship it", **body})
    assert response.status_code == 200, response.text
    return response.json()


def test_parse_verdict_takes_last_line_and_trailing_details():
    assert goals.parse_verdict("looked around\nCONTINUE: run tests\n1. fix x") == ("CONTINUE", "run tests\n1. fix x")
    assert goals.parse_verdict("**STOP:** all green") == ("STOP", "all green")
    assert goals.parse_verdict("STOP: early\nmore\nCONTINUE: later") == ("CONTINUE", "later")
    assert goals.parse_verdict("no verdict here") is None


def test_set_goal_persists_and_sends_kickoff(env):
    goal = _set(env["client"], max_turns=5)
    assert goal["status"] == "active" and goal["turns"] == 0 and goal["max_turns"] == 5
    assert env["sent"][0][0] == PARENT and env["sent"][0][1].startswith("Goal: ship it")
    fetched = env["client"].get(f"/api/v2/sessions/{PARENT}/goal").json()
    assert fetched["objective"] == "ship it"


def test_continue_verdict_sends_judge_steps(env):
    _set(env["client"])
    env["verdicts"].append("checked\nCONTINUE: add the missing test")
    assert goals.on_turn_end(PARENT, "ok", background=False) == "judging"
    goal = goals.load_goal(PARENT)
    assert goal["status"] == "active" and goal["turns"] == 1 and goal["last_verdict"] == "CONTINUE"
    assert "add the missing test" in env["sent"][-1][1]
    assert env["sent"][-1][1].startswith(goals.CONTINUE_PREFIX)
    assert sessions._is_machine_user_message(env["sent"][-1][1])


def test_stop_verdict_marks_goal_met(env):
    _set(env["client"])
    env["verdicts"].append("STOP: tests pass, file exists")
    goals.on_turn_end(PARENT, "ok", background=False)
    goal = goals.load_goal(PARENT)
    assert goal["status"] == "met" and goal["last_reason"] == "tests pass, file exists"
    assert len(env["sent"]) == 1  # only the kickoff


def test_turn_cap_stops_goal(env):
    _set(env["client"], max_turns=2)
    env["verdicts"].extend(["CONTINUE: a", "CONTINUE: b"])
    goals.on_turn_end(PARENT, "ok", background=False)
    goals.on_turn_end(PARENT, "ok", background=False)
    goal = goals.load_goal(PARENT)
    assert goal["status"] == "stopped" and goal["turns"] == 2
    assert len(env["sent"]) == 2  # kickoff + first continue; the capped pass sends nothing


def test_error_turn_and_cancel_pause_goal(env):
    _set(env["client"])
    assert goals.on_turn_end(PARENT, "error", background=False) == "paused"
    assert goals.load_goal(PARENT)["status"] == "paused"
    assert goals.on_turn_end(PARENT, "ok", background=False) == "ignored"

    goals._update(PARENT, status="active")
    goals.pause_for_cancel(PARENT)
    assert goals.load_goal(PARENT)["status"] == "paused"


def test_unparseable_verdict_retries_then_fails(env):
    _set(env["client"])
    env["verdicts"].extend(["nothing", "STOP: ok on retry"])
    goals.on_turn_end(PARENT, "ok", background=False)
    assert goals.load_goal(PARENT)["status"] == "met"

    goals._update(PARENT, status="active", turns=0)
    env["verdicts"].extend(["?", RuntimeError("boom")] * goals.MAX_JUDGE_FAILURES)
    for _ in range(goals.MAX_JUDGE_FAILURES):
        goals.on_turn_end(PARENT, "ok", background=False)
    goal = goals.load_goal(PARENT)
    assert goal["status"] == "failed" and goal["judge_failures"] == goals.MAX_JUDGE_FAILURES


def test_paused_while_judging_does_not_continue(env, monkeypatch):
    _set(env["client"])

    def judge_then_pause(goal):
        goals._update(PARENT, status="paused")
        return "session_judge_1_bbbb", "CONTINUE: more"

    monkeypatch.setattr(goals, "judge_runner", judge_then_pause)
    goals.on_turn_end(PARENT, "ok", background=False)
    goal = goals.load_goal(PARENT)
    assert goal["status"] == "paused" and goal["last_verdict"] == "CONTINUE"
    assert len(env["sent"]) == 1


def test_pause_resume_clear_endpoints(env):
    client = env["client"]
    _set(client)
    assert client.post(f"/api/v2/sessions/{PARENT}/goal/pause").json()["status"] == "paused"
    env["verdicts"].append("CONTINUE: go")
    assert client.post(f"/api/v2/sessions/{PARENT}/goal/resume").json()["status"] == "active"
    assert client.delete(f"/api/v2/sessions/{PARENT}/goal").json()["deleted"] is True
    assert client.get(f"/api/v2/sessions/{PARENT}/goal").json() is None


def test_turn_end_endpoint_rejects_proxied_requests(env):
    client = env["client"]
    _set(client)
    env["verdicts"].append("STOP: done")
    blocked = client.post("/api/v2/internal/turn-end", json={"session_id": PARENT}, headers={"X-Forwarded-For": "100.64.0.9"})
    assert blocked.status_code == 403
    assert client.post("/api/v2/internal/turn-end", json={"session_id": "nope"}).status_code == 400


def test_judge_sessions_cannot_get_goals_and_are_hidden(env):
    judge_id = "session_judge_1_bbbb"
    (env["dir"] / f"{judge_id}.json").write_text(json.dumps({"id": judge_id, "title": "autojudge", "messages": []}))
    response = env["client"].put(f"/api/v2/sessions/{judge_id}/goal", json={"objective": "x"})
    assert response.status_code == 400
    listed = sessions.get_sessions(limit=50)["sessions"]
    assert judge_id not in {item["id"] for item in listed}
    assert PARENT in {item["id"] for item in listed}
    internal = sessions.get_sessions(limit=50, include_internal=True)["sessions"]
    assert next(item for item in internal if item["id"] == judge_id)["is_internal"] is True


def test_judge_prompt_contains_goal_and_rules():
    prompt = goals.build_judge_prompt({"session_id": PARENT, "objective": "ship it", "turns": 2, "max_turns": 9}, "/tmp/w", "## user\nhi")
    assert "ship it" in prompt and "pass 3 of at most 9" in prompt
    assert "read-only" in prompt and "CONTINUE:" in prompt and "STOP:" in prompt and "## user\nhi" in prompt


def _write_image_session(env):
    session_id = "session_img_1_cccc"
    (env["dir"] / f"{session_id}.json").write_text(json.dumps({"id": session_id, "messages": [
        {"role": "assistant", "content": [{"type": "tool_use", "id": "read-1", "name": "read", "input": {"file_path": "/x.png"}}]},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "read-1", "content": "Image: /x.png"},
            {"type": "image", "media_type": "image/png", "data": PNG},
            {"type": "text", "text": "[Attached image associated with the preceding tool result: /x.png]"},
        ]},
        {"role": "user", "content": [
            {"type": "image", "media_type": "image/jpeg", "data": PNG},
            {"type": "text", "text": "whats in this photo"},
        ]},
        {"role": "user", "content": [{"type": "image", "media_type": "image/svg+xml", "data": PNG}]},
    ]}))
    return session_id


def test_transcript_attaches_tool_and_user_images(env):
    session_id = _write_image_session(env)
    _, messages, _, _ = sessions._load_normalized_session(session_id)
    call = messages[0]["tool_calls"][0]
    assert call["output"] == "Image: /x.png"
    assert call["images"] == [{"url": f"/api/v2/sessions/{session_id}/images/1/1", "media_type": "image/png"}]
    photo = next(m for m in messages if m["content"] == "whats in this photo")
    assert photo["images"] == [{"url": f"/api/v2/sessions/{session_id}/images/2/0", "media_type": "image/jpeg"}]
    assert all(m["role"] != "user" or m["content"] for m in messages)  # svg-only and tool-result rows are dropped
    assert "base64" not in json.dumps(messages) and PNG not in json.dumps(messages)


def test_image_endpoint_serves_inline_bytes(env):
    session_id = _write_image_session(env)
    client = env["client"]
    response = client.get(f"/api/v2/sessions/{session_id}/images/1/1")
    assert response.status_code == 200
    assert response.content == base64.b64decode(PNG)
    assert response.headers["content-type"] == "image/png"
    assert response.headers["content-disposition"] == "inline"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert client.get(f"/api/v2/sessions/{session_id}/images/1/0").status_code == 404  # tool_result block
    assert client.get(f"/api/v2/sessions/{session_id}/images/3/0").status_code == 404  # svg not allowed
    assert client.get(f"/api/v2/sessions/{session_id}/images/99/0").status_code == 404
    messages_page = client.get(f"/api/v2/sessions/{session_id}/messages").json()
    assert messages_page["messages"][0]["tool_calls"][0]["images"][0]["media_type"] == "image/png"


class _JudgeSocket:
    """Scripted judge socket: items that are exceptions are raised by recv_json."""

    def __init__(self, events):
        from types import SimpleNamespace

        self.sock = SimpleNamespace(settimeout=lambda value: None)
        self.events = list(events)
        self.sent = []
        self.closed = False

    def send_json(self, value):
        self.sent.append(value)

    def recv_json(self):
        event = self.events.pop(0)
        if isinstance(event, BaseException):
            raise event
        return event

    def close(self):
        self.closed = True


def _use_real_judge(monkeypatch):
    monkeypatch.setattr(goals, "judge_runner", goals._gateway_judge)
    monkeypatch.setattr(goals, "JUDGE_POLL_SECS", 0)
    monkeypatch.setattr(goals.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(sessions, "_gateway_subscribe", lambda *args, **kwargs: JUDGE)
    monkeypatch.setattr(sessions, "_gateway_action_request", lambda *args, **kwargs: None)
    monkeypatch.setattr(goals, "_transcript_excerpt", lambda session_id: "excerpt")


def test_judge_reattaches_after_socket_drop_and_reads_reply(env, monkeypatch):
    _set(env["client"])
    _use_real_judge(monkeypatch)
    first = _JudgeSocket([sessions.GatewayError("gateway connection lost: reset")])
    second = _JudgeSocket(
        [
            {"type": "history", "id": 1, "activity": {"is_processing": True}, "messages": []},
            {
                "type": "history",
                "id": 1,
                "activity": {"is_processing": False},
                "messages": [{"role": "assistant", "content": "CONTINUE: fix the test"}],
            },
        ]
    )
    reattached = []

    def connect_and_subscribe(working_dir, session_id, timeout=8):
        reattached.append(session_id)
        return second

    monkeypatch.setattr(sessions, "_gateway_connect", lambda timeout=8: first)
    monkeypatch.setattr(sessions, "_connect_and_subscribe", connect_and_subscribe)

    goals.on_turn_end(PARENT, "ok", background=False)

    assert reattached == [JUDGE]
    assert first.closed and second.closed
    goal = goals.load_goal(PARENT)
    assert goal["last_verdict"] == "CONTINUE" and goal["turns"] == 1
    assert "fix the test" in env["sent"][-1][1]


def test_judge_reraises_original_error_when_reattach_fails(env, monkeypatch):
    _set(env["client"])
    _use_real_judge(monkeypatch)
    first = _JudgeSocket([sessions.GatewayError("gateway connection lost: reset")])
    monkeypatch.setattr(sessions, "_gateway_connect", lambda timeout=8: first)

    def refuse(working_dir, session_id, timeout=8):
        raise sessions.GatewayError("gateway socket closed")

    monkeypatch.setattr(sessions, "_connect_and_subscribe", refuse)

    with pytest.raises(sessions.GatewayError, match="connection lost: reset"):
        goals._gateway_judge(goals.load_goal(PARENT))
    assert first.closed


def test_judge_error_sends_retry_nudge_and_counts_failure(env):
    _set(env["client"])
    env["verdicts"].extend([RuntimeError("boom"), RuntimeError("boom")])

    goals.on_turn_end(PARENT, "ok", background=False)

    goal = goals.load_goal(PARENT)
    assert goal["status"] == "active" and goal["judge_failures"] == 1
    assert goal["last_reason"].startswith("Judge error")
    # The empty-steps continue keeps the session turning so the next turn-end re-runs the judge.
    assert len(env["sent"]) == 2
    assert env["sent"][-1][1].startswith(goals.CONTINUE_PREFIX)
    assert "Next steps from the judge:\nKeep working toward the goal" in env["sent"][-1][1]


def test_usage_cap_pauses_goal_instead_of_continuing(env, monkeypatch):
    _set(env["client"])
    monkeypatch.setattr(goals, "accounting", _FakeAccounting("daily"))
    env["verdicts"].append("CONTINUE: keep going")

    goals.on_turn_end(PARENT, "ok", background=False)

    goal = goals.load_goal(PARENT)
    assert goal["status"] == "paused"
    assert goal["last_reason"] == "Usage cap reached (daily)"
    assert len(env["sent"]) == 1  # only the kickoff from before the cap


def test_usage_cap_blocks_kickoff(env, monkeypatch):
    monkeypatch.setattr(goals, "accounting", _FakeAccounting("monthly"))

    goal = _set(env["client"])

    assert env["sent"] == []
    assert goal["status"] == "paused" and goal["last_reason"] == "Usage cap reached (monthly)"

