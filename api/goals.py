"""Session goals: keep a session working until an Opus judge says the goal is met.

Flow (no long-lived gateway attach to the user's session):
1. ``PUT /sessions/{id}/goal`` stores the goal and sends the kickoff prompt.
2. jcode's ``turn_end`` hook pings ``POST /internal/turn-end`` for every finished turn.
3. For an active goal, a judge runs in its own fresh session titled ``autojudge``
   (same role as jcode's TUI autojudge) and ends with ``CONTINUE:`` or ``STOP:``.
4. ``CONTINUE`` sends the judge's next steps to the session, which ends another turn.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, HTTPException, Request

try:
    from . import push, sessions
    from .config import settings
    from .models import GoalSetRequest, GoalState
except ImportError:  # pragma: no cover - supports `cd api` local imports
    import push
    import sessions
    from config import settings
    from models import GoalSetRequest, GoalState

try:
    from . import accounting
except ImportError:  # pragma: no cover - supports `cd api` local imports
    try:
        import accounting
    except ImportError:
        accounting = None


logger = logging.getLogger(__name__)
router = APIRouter()

JUDGE_TITLE = "autojudge"
JUDGE_TIMEOUT_SECS = 10 * 60
JUDGE_POLL_SECS = 5
MAX_JUDGE_FAILURES = 3
TRANSCRIPT_EXCERPT_CHARS = 24_000
CONTINUE_PREFIX = "[auto] Goal judge"
SESSION_ID_RE = re.compile(r"session_[A-Za-z0-9_-]+")
VERDICT_RE = re.compile(r"^[\s*_`>#-]*(CONTINUE|STOP)[*_`]*\s*:[*_`]*\s*(.*)$")

_lock = threading.Lock()
_judging: set[str] = set()


def _root() -> Path:
    return Path(os.environ.get("JCODE_GOALS_DIR", settings.goals_dir))


def _path(session_id: str) -> Path:
    if not SESSION_ID_RE.fullmatch(session_id):
        raise ValueError("invalid session id")
    return _root() / f"{session_id}.json"


def load_goal(session_id: str) -> dict | None:
    try:
        with open(_path(session_id), "r", encoding="utf-8") as handle:
            value = json.load(handle)
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def save_goal(goal: dict) -> dict:
    previous = load_goal(goal["session_id"])
    goal["updated_at"] = int(time.time())
    path = _path(goal["session_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(goal, handle, ensure_ascii=False)
    os.replace(tmp, path)
    push.notify_goal_change(
        goal["session_id"],
        previous.get("status") if previous else None,
        goal.get("status"),
        str(goal.get("last_reason") or ""),
    )
    return goal


def delete_goal(session_id: str) -> bool:
    try:
        _path(session_id).unlink()
        return True
    except FileNotFoundError:
        return False


def _update(session_id: str, **fields: Any) -> dict | None:
    with _lock:
        goal = load_goal(session_id)
        if goal is None:
            return None
        goal.update(fields)
        return save_goal(goal)


def is_judge_session(data: dict) -> bool:
    title = str(data.get("custom_title") or data.get("title") or "")
    return title == JUDGE_TITLE


def parse_verdict(text: str) -> tuple[str, str] | None:
    """Return (verdict, reason) from the last CONTINUE:/STOP: line; the reason runs to the end."""
    lines = (text or "").splitlines()
    for index in range(len(lines) - 1, -1, -1):
        match = VERDICT_RE.match(lines[index])
        if match:
            reason = "\n".join([match.group(2), *lines[index + 1 :]]).strip().strip("*_` ")
            return match.group(1), reason
    return None


def _transcript_excerpt(session_id: str) -> str:
    _, messages, _, _ = sessions._load_normalized_session(session_id)
    parts: list[str] = []
    for message in messages[-24:]:
        role = message.get("role", "")
        body = str(message.get("content") or "")[:3000]
        tools = ", ".join(
            f"{call.get('name')}({call.get('intent') or ''})".strip()
            for call in message.get("tool_calls") or []
        )
        line = f"## {role}\n{body}"
        if tools:
            line += f"\n[tools: {tools[:600]}]"
        parts.append(line)
    excerpt = "\n\n".join(parts)
    return excerpt[-TRANSCRIPT_EXCERPT_CHARS:]


def build_judge_prompt(goal: dict, working_dir: str, excerpt: str) -> str:
    return (
        f"You are the automatic goal judge for parent session `{goal['session_id']}`.\n"
        "Decide whether the parent agent has fully met the goal below, and if not, tell it exactly what to do next.\n\n"
        f"GOAL:\n{goal['objective']}\n\n"
        f"Working directory: {working_dir}\n"
        f"Judge pass {goal.get('turns', 0) + 1} of at most {goal.get('max_turns', 20)}.\n\n"
        "Rules:\n"
        "- You are read-only. Do NOT edit, create, or delete files, commit, deploy, or restart anything.\n"
        "- Do NOT message other sessions (no communicate/DM tools). Your reply is read automatically.\n"
        "- Verify claims against reality: use targeted commands such as `git status`, `git diff --stat`, "
        "focused file reads, and quick tests or curl checks when cheap. Do not trust the transcript alone.\n"
        "- Be strict: if anything the goal requires is missing, unverified, or half-done, the verdict is CONTINUE.\n"
        "- Only say STOP when the goal is genuinely and verifiably met.\n\n"
        "End your reply with exactly one verdict line, followed by nothing else except its details:\n"
        "`CONTINUE: <concrete, ordered next steps for the parent agent>`\n"
        "or\n"
        "`STOP: <the evidence that the goal is met>`\n\n"
        "Recent parent transcript (most recent last, may be truncated):\n"
        f"{excerpt}\n"
    )


def _history_last_assistant(history: dict) -> str:
    messages = history.get("messages") if isinstance(history, dict) else None
    for message in reversed(messages or []):
        if isinstance(message, dict) and message.get("role") == "assistant" and str(message.get("content") or "").strip():
            return str(message["content"])
    return ""


def _poll_judge_text(client: sessions.GatewayWebSocket, sent_at: float) -> str:
    """Wait on a re-attached judge socket until its turn is idle, then return the last reply."""
    deadline = sent_at + JUDGE_TIMEOUT_SECS
    while True:
        history = sessions._gateway_history(client, timeout=15)
        if sessions._history_is_processing(history) is not True:
            return _history_last_assistant(history)
        if time.monotonic() >= deadline:
            raise sessions.GatewayError("judge turn did not finish in time")
        time.sleep(JUDGE_POLL_SECS)


def _gateway_judge(goal: dict) -> tuple[str, str]:
    """Run one judge pass in a fresh session. Returns (judge_session_id, final_text)."""
    data = sessions._load_session_file(goal["session_id"])
    working_dir = str(data.get("working_dir") or "/home/ubuntu")
    prompt = build_judge_prompt(goal, working_dir, _transcript_excerpt(goal["session_id"]))
    client = sessions._gateway_connect()
    judge_id = ""
    try:
        judge_id = sessions._gateway_subscribe(client, working_dir=working_dir) or ""
        if not SESSION_ID_RE.fullmatch(judge_id):
            raise sessions.GatewayError("gateway did not return a judge session id")
        _update(goal["session_id"], judge_session_ids=[*goal.get("judge_session_ids", []), judge_id][-50:])
        sessions._gateway_action_request(client, {"type": "rename_session", "id": 10, "title": JUDGE_TITLE})
        sessions._gateway_action_request(client, {"type": "set_model", "id": 20, "model": settings.goal_judge_model})
        sessions._gateway_action_request(
            client, {"type": "set_reasoning_effort", "id": 30, "effort": settings.goal_judge_effort}
        )
        client.send_json({"type": "message", "id": 40, "content": prompt})
        sent_at = time.monotonic()
        try:
            sessions._wait_gateway_done(client, 40, timeout=JUDGE_TIMEOUT_SECS, request_type="message")
            text = _history_last_assistant(sessions._gateway_history(client, timeout=15))
        except sessions.GatewayError as exc:
            # The socket dropped mid-judge. continue_on_disconnect keeps the judge turn running,
            # so re-attach to the same judge session and wait for its reply.
            client.close()
            try:
                client = sessions._connect_and_subscribe(working_dir, judge_id, timeout=10)
            except Exception:
                logger.warning("could not re-attach goal judge %s after: %s", judge_id, exc)
                raise exc
            logger.warning("re-attached goal judge %s after: %s", judge_id, exc)
            text = _poll_judge_text(client, sent_at)
    finally:
        client.close()
    if not text:
        _, messages, _, _ = sessions._load_normalized_session(judge_id)
        text = next(
            (m["content"] for m in reversed(messages) if m.get("role") == "assistant" and m.get("content", "").strip()),
            "",
        )
    return judge_id, text


def _cap_reached() -> str | None:
    if accounting is None:
        return None
    return accounting.cap_exceeded()


def _pause_if_capped(session_id: str) -> bool:
    """Pause the goal and return True when a token cap blocks the next turn."""
    capped = _cap_reached()
    if not capped:
        return False
    _update(session_id, status="paused", last_reason=f"Usage cap reached ({capped})")
    return True


def _send_continue(session_id: str, content: str) -> dict:
    data = sessions._load_session_file(session_id)
    working_dir = str(data.get("working_dir") or "/home/ubuntu")
    with sessions._get_session_dispatch_lock(session_id):
        return sessions._send_message_in_background(session_id, working_dir, content)


# Injection points for tests.
judge_runner: Callable[[dict], tuple[str, str]] = _gateway_judge
message_sender: Callable[[str, str], dict] = _send_continue


def continue_message(goal: dict, steps: str) -> str:
    return (
        f"{CONTINUE_PREFIX} (pass {goal['turns']}/{goal['max_turns']}): the goal is not met yet.\n\n"
        f"Goal: {goal['objective']}\n\n"
        f"Next steps from the judge:\n{steps or 'Keep working toward the goal and verify the result.'}\n\n"
        "Keep working until the goal is fully met, then summarize the evidence."
    )


def kickoff_message(objective: str) -> str:
    return (
        f"Goal: {objective}\n\n"
        "Work toward this goal until it is fully met. A judge will check your work after each turn. "
        "When you believe it is done, summarize the evidence."
    )


def run_judge_cycle(session_id: str) -> None:
    try:
        _run_judge_cycle(session_id)
    except Exception:  # pragma: no cover - defensive: never kill the API thread pool
        logger.exception("goal judge cycle failed for %s", session_id)
        _update(session_id, status="failed", last_reason="Judge crashed; see API logs.")
    finally:
        with _lock:
            _judging.discard(session_id)


def _run_judge_cycle(session_id: str) -> None:
    goal = load_goal(session_id)
    if goal is None or goal.get("status") != "active":
        return
    verdict = None
    reason = ""
    for _attempt in range(2):
        try:
            _judge_id, text = judge_runner(goal)
        except Exception as exc:
            reason = f"Judge error: {exc}"
            continue
        parsed = parse_verdict(text)
        if parsed:
            verdict, reason = parsed
            break
        reason = "Judge reply had no CONTINUE:/STOP: verdict."

    with _lock:
        goal = load_goal(session_id)
        if goal is None:
            return
        if goal.get("status") != "active":
            # Paused or cleared while judging: keep the verdict but do not act on it.
            goal.update(last_verdict=verdict, last_reason=reason)
            save_goal(goal)
            return
        goal["turns"] = int(goal.get("turns", 0)) + 1
        goal["last_verdict"] = verdict
        goal["last_reason"] = reason
        if verdict is None:
            goal["judge_failures"] = int(goal.get("judge_failures", 0)) + 1
            if goal["judge_failures"] >= MAX_JUDGE_FAILURES:
                goal["status"] = "failed"
        else:
            goal["judge_failures"] = 0
            if verdict == "STOP":
                goal["status"] = "met"
        if goal["status"] == "active" and goal["turns"] >= goal["max_turns"]:
            goal["status"] = "stopped"
            goal["last_reason"] = f"Turn cap reached ({goal['max_turns']}). {reason}".strip()
        save_goal(goal)
        snapshot = dict(goal)

    if snapshot["status"] != "active":
        return
    if _pause_if_capped(session_id):
        return
    result = message_sender(session_id, continue_message(snapshot, reason if verdict == "CONTINUE" else ""))
    if result.get("ok") is not True:
        _update(session_id, status="paused", last_reason=f"Could not send the next step: {result.get('detail')}")


def on_turn_end(session_id: str, status: str = "ok", *, background: bool = True) -> str:
    goal = load_goal(session_id)
    if goal is None or goal.get("status") != "active":
        return "ignored"
    if status != "ok":
        _update(session_id, status="paused", last_reason=f"Turn ended with status '{status}'.")
        return "paused"
    with _lock:
        if session_id in _judging:
            return "busy"
        _judging.add(session_id)
    if background:
        threading.Thread(target=run_judge_cycle, args=(session_id,), name=f"goal-judge-{session_id}", daemon=True).start()
    else:
        run_judge_cycle(session_id)
    return "judging"


def pause_for_cancel(session_id: str) -> None:
    goal = load_goal(session_id)
    if goal is not None and goal.get("status") == "active":
        _update(session_id, status="paused", last_reason="Paused because the turn was cancelled.")


def public_goal(goal: dict) -> dict:
    return {**goal, "judging": goal["session_id"] in _judging}


def _require_session(session_id: str) -> dict:
    if not SESSION_ID_RE.fullmatch(session_id):
        raise HTTPException(400, "Invalid session id")
    data = sessions._load_session_file(session_id)
    if not data:
        raise HTTPException(404, "Session not found")
    return data


@router.get("/sessions/{session_id}/goal", response_model=GoalState | None)
def get_goal(session_id: str):
    _require_session(session_id)
    goal = load_goal(session_id)
    return public_goal(goal) if goal else None


@router.put("/sessions/{session_id}/goal", response_model=GoalState)
def put_goal(session_id: str, body: GoalSetRequest):
    data = _require_session(session_id)
    if is_judge_session(data):
        raise HTTPException(400, "Judge sessions cannot have goals")
    objective = body.objective.strip()
    if not objective:
        raise HTTPException(400, "Goal objective is required")
    with _lock:
        goal = save_goal({
            "session_id": session_id,
            "objective": objective,
            "status": "active",
            "turns": 0,
            "max_turns": body.max_turns,
            "last_verdict": None,
            "last_reason": "",
            "judge_failures": 0,
            "judge_session_ids": [],
            "created_at": int(time.time()),
        })
    if body.kickoff:
        if _pause_if_capped(session_id):
            goal = load_goal(session_id) or goal
        else:
            result = message_sender(session_id, kickoff_message(objective))
            if result.get("ok") is not True:
                goal = _update(session_id, status="paused", last_reason=f"Could not send the goal: {result.get('detail')}") or goal
    return public_goal(goal)


@router.post("/sessions/{session_id}/goal/pause", response_model=GoalState)
def pause_goal(session_id: str):
    _require_session(session_id)
    goal = _update(session_id, status="paused", last_reason="Paused by you.")
    if goal is None:
        raise HTTPException(404, "No goal set")
    return public_goal(goal)


@router.post("/sessions/{session_id}/goal/resume", response_model=GoalState)
def resume_goal(session_id: str):
    _require_session(session_id)
    goal = load_goal(session_id)
    if goal is None:
        raise HTTPException(404, "No goal set")
    extra = {}
    if int(goal.get("turns", 0)) >= int(goal.get("max_turns", 20)):
        extra["max_turns"] = int(goal["turns"]) + 5
    goal = _update(session_id, status="active", judge_failures=0, last_reason="Resumed.", **extra)
    on_turn_end(session_id, "ok")
    return public_goal(goal)


@router.delete("/sessions/{session_id}/goal")
def clear_goal(session_id: str):
    _require_session(session_id)
    return {"ok": True, "deleted": delete_goal(session_id)}


@router.post("/internal/turn-end")
async def turn_end(request: Request):
    # Loopback-only: the jcode turn_end hook calls this directly; proxied tailnet requests carry X-Forwarded-For.
    client_host = request.client.host if request.client else ""
    if client_host not in {"127.0.0.1", "::1", "testclient"} or request.headers.get("x-forwarded-for"):
        raise HTTPException(403, "Forbidden")
    try:
        body = await request.json()
    except ValueError:
        body = {}
    session_id = str(body.get("session_id") or "") if isinstance(body, dict) else ""
    if not SESSION_ID_RE.fullmatch(session_id):
        raise HTTPException(400, "Invalid session id")
    status = str(body.get("status") or "ok")
    push.notify_turn_end(session_id, status)
    return {"result": on_turn_end(session_id, status)}
