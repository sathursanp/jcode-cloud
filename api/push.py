"""APNs push notifications for session events, sent to iOS devices that registered here.

Events (each device chooses which it wants):
- ``turn_finished`` / ``turn_failed``: jcode's ``turn_end`` hook (``POST /internal/turn-end``).
- ``goal``: a goal leaves ``active`` for ``met``, ``failed`` or ``stopped`` (``goals.save_goal``).
- ``session_stopped``: a background watcher sees a session move into a terminal status.

Configuration comes from env first, then the ``[push]`` table in ``~/.jcode/config.toml``:
``JCODE_APNS_KEY_PATH`` (the .p8 auth key), ``JCODE_APNS_KEY_ID``, ``JCODE_APNS_TEAM_ID`` and
``JCODE_APNS_TOPIC`` (the app's bundle id). Without a key everything here is a silent no-op.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

try:
    from . import sessions
    from .config import settings
except ImportError:  # pragma: no cover - supports `cd api` local imports
    import sessions
    from config import settings


logger = logging.getLogger(__name__)
router = APIRouter()

EVENTS = ("turn_finished", "turn_failed", "goal", "session_stopped")
ENVIRONMENTS = {"sandbox": "https://api.sandbox.push.apple.com", "production": "https://api.push.apple.com"}
DEFAULT_TOPIC = "com.jcode.cloud"
TOKEN_RE = re.compile(r"[0-9a-fA-F]{64,200}")
JWT_TTL_SECS = 50 * 60
WATCH_INTERVAL_SECS = 15.0
CRASH_STATUSES = {"crashed", "dead", "error", "failed"}
STOP_STATUSES = {"stopped", "exited", "terminated"}
GOAL_END_STATUSES = {"met", "failed", "stopped"}

_store_lock = threading.Lock()
_jwt_lock = threading.Lock()
_jwt_cache: dict[str, Any] = {}
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="apns")
_watcher: threading.Thread | None = None
_watcher_stop = threading.Event()

# Seams for tests.
http_client_factory = lambda: httpx.Client(http2=True, timeout=10.0)  # noqa: E731
run_async = _executor.submit


# ---------------------------------------------------------------- config


def _toml_push_table() -> dict:
    path = os.path.expanduser(os.environ.get("JCODE_CONFIG_PATH", settings.config_path))
    try:
        with open(path, "rb") as handle:
            data = tomllib.load(handle)
    except (OSError, ValueError):
        return {}
    table = data.get("push") if isinstance(data, dict) else None
    return table if isinstance(table, dict) else {}


def load_config() -> dict | None:
    table = _toml_push_table()

    def pick(env: str, key: str, default: str = "") -> str:
        return str(os.environ.get(env) or table.get(key) or default).strip()

    config = {
        "key_path": os.path.expanduser(pick("JCODE_APNS_KEY_PATH", "apns_key_path")),
        "key_id": pick("JCODE_APNS_KEY_ID", "apns_key_id"),
        "team_id": pick("JCODE_APNS_TEAM_ID", "apns_team_id"),
        "topic": pick("JCODE_APNS_TOPIC", "apns_topic", DEFAULT_TOPIC),
    }
    if not (config["key_path"] and config["key_id"] and config["team_id"]):
        return None
    if not os.path.isfile(config["key_path"]):
        return None
    return config


def is_configured() -> bool:
    return load_config() is not None


# ---------------------------------------------------------------- device store


def _devices_path() -> str:
    return os.path.expanduser(os.environ.get("JCODE_PUSH_DEVICES_PATH", settings.push_devices))


def load_devices() -> dict[str, dict]:
    try:
        with open(_devices_path(), "r", encoding="utf-8") as handle:
            value = json.load(handle)
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _save_devices(devices: dict[str, dict]) -> None:
    path = _devices_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(devices, handle)
    os.replace(tmp, path)


def register_device(token: str, environment: str, events: list[str]) -> dict:
    record = {
        "environment": environment,
        "events": [event for event in EVENTS if event in set(events)],
        "updated_at": int(time.time()),
    }
    with _store_lock:
        devices = load_devices()
        devices[token.lower()] = record
        _save_devices(devices)
    return record


def remove_device(token: str) -> bool:
    with _store_lock:
        devices = load_devices()
        removed = devices.pop(token.lower(), None) is not None
        if removed:
            _save_devices(devices)
    return removed


# ---------------------------------------------------------------- sending


def _provider_token(config: dict) -> str:
    import jwt  # PyJWT, imported lazily so an unconfigured server never needs it

    now = int(time.time())
    with _jwt_lock:
        cached = _jwt_cache.get("token")
        if cached and _jwt_cache.get("key_id") == config["key_id"] and now - _jwt_cache["issued_at"] < JWT_TTL_SECS:
            return cached
        with open(config["key_path"], "r", encoding="utf-8") as handle:
            key = handle.read()
        token = jwt.encode({"iss": config["team_id"], "iat": now}, key, algorithm="ES256", headers={"kid": config["key_id"]})
        _jwt_cache.update(token=token, issued_at=now, key_id=config["key_id"])
        return token


def build_payload(session_id: str, title: str, body: str, event: str) -> dict:
    return {
        "aps": {"alert": {"title": title, "body": body}, "sound": "default", "thread-id": session_id},
        "session_id": session_id,
        "event": event,
    }


def _send_now(event: str, session_id: str, title: str, body: str) -> int:
    """Send to every device that wants ``event``. Returns how many were accepted."""
    config = load_config()
    if config is None:
        return 0
    targets = {token: device for token, device in load_devices().items() if event in device.get("events", [])}
    if not targets:
        return 0
    payload = build_payload(session_id, title, body, event)
    headers = {
        "authorization": f"bearer {_provider_token(config)}",
        "apns-topic": config["topic"],
        "apns-push-type": "alert",
        "apns-priority": "10",
        "apns-collapse-id": session_id[:64],
    }
    accepted = 0
    stale: list[str] = []
    with http_client_factory() as client:
        for token, device in targets.items():
            base = ENVIRONMENTS.get(device.get("environment", ""), ENVIRONMENTS["production"])
            try:
                response = client.post(f"{base}/3/device/{token}", json=payload, headers=headers)
            except httpx.HTTPError as exc:
                logger.warning("APNs send failed: %s", exc)
                continue
            if response.status_code == 200:
                accepted += 1
                continue
            reason = ""
            try:
                reason = str(response.json().get("reason") or "")
            except ValueError:
                pass
            if response.status_code == 410 or reason in {"BadDeviceToken", "Unregistered", "DeviceTokenNotForTopic"}:
                stale.append(token)
            else:
                logger.warning("APNs rejected a push (%s %s)", response.status_code, reason)
    for token in stale:
        remove_device(token)
    return accepted


def send(event: str, session_id: str, body: str) -> None:
    """Queue a push off the caller's thread. Never raises."""
    if event not in EVENTS or load_config() is None or not load_devices():
        return
    title = _session_title(session_id)

    def job() -> None:
        try:
            _send_now(event, session_id, title, body)
        except Exception:  # noqa: BLE001 - a failed push must never break the caller
            logger.exception("APNs push failed")

    run_async(job)


# ---------------------------------------------------------------- events


def _session_data(session_id: str) -> dict:
    try:
        return sessions._load_session_file(session_id) or {}
    except Exception:  # noqa: BLE001
        return {}


def _session_title(session_id: str) -> str:
    data = _session_data(session_id)
    title = str(data.get("custom_title") or data.get("title") or "").strip()
    if title:
        return title
    parts = session_id.split("_", 2)
    return parts[1] if len(parts) > 1 else session_id


def _skip_session(session_id: str, data: dict | None = None) -> bool:
    try:
        from . import goals
    except ImportError:  # pragma: no cover
        import goals
    data = data if data is not None else _session_data(session_id)
    return goals.is_judge_session(data)


def notify_turn_end(session_id: str, status: str) -> None:
    try:
        from . import goals
    except ImportError:  # pragma: no cover
        import goals
    if _skip_session(session_id):
        return
    if status == "ok":
        # While a goal is running, every turn ends and the next starts; the goal's own end is what matters.
        goal = goals.load_goal(session_id)
        if goal is not None and goal.get("status") == "active":
            return
        send("turn_finished", session_id, "Finished replying.")
    else:
        send("turn_failed", session_id, f"Turn failed ({status}).")


def notify_goal_change(session_id: str, before: str | None, after: str | None, reason: str = "") -> None:
    if before != "active" or after not in GOAL_END_STATUSES:
        return
    label = {"met": "Goal met", "failed": "Goal failed", "stopped": "Goal stopped"}[after]
    reason = " ".join((reason or "").split())
    if len(reason) > 160:
        reason = reason[:157] + "…"
    send("goal", session_id, f"{label}: {reason}" if reason else f"{label}.")


def session_end_kind(before: str, after: str) -> str | None:
    """Return "crashed"/"stopped" when a session moved from running into a terminal status we report."""
    before, after = before.lower(), after.lower()
    if before in sessions.TERMINAL_STATUSES:
        return None
    if after in CRASH_STATUSES:
        return "crashed"
    if after in STOP_STATUSES:
        return "stopped"
    return None


class SessionWatcher:
    """Remembers each session's last status and reports running → crashed/stopped moves."""

    def __init__(self) -> None:
        self.statuses: dict[str, str] | None = None

    def scan(self, listed: list[dict]) -> list[tuple[str, str]]:
        current = {
            str(item.get("id")): str(item.get("status") or "")
            for item in listed
            if item.get("id") and not item.get("is_internal")
        }
        if self.statuses is None:  # first pass: learn, don't notify
            self.statuses = current
            return []
        changes = []
        for session_id, status in current.items():
            before = self.statuses.get(session_id)
            kind = session_end_kind(before, status) if before is not None else None
            if kind:
                changes.append((session_id, kind))
        self.statuses = current
        return changes


def _watch_loop() -> None:
    watcher = SessionWatcher()
    while not _watcher_stop.wait(WATCH_INTERVAL_SECS):
        try:
            if load_config() is None or not load_devices():
                continue
            listed = sessions.get_sessions(limit=200).get("sessions", [])
            for session_id, kind in watcher.scan(listed):
                if _skip_session(session_id):
                    continue
                body = "Session crashed. The worker exited unexpectedly." if kind == "crashed" else "Session stopped."
                send("session_stopped", session_id, body)
        except Exception:  # noqa: BLE001 - keep watching
            logger.exception("push session watcher failed")


def start_watcher() -> None:
    global _watcher
    if _watcher is not None and _watcher.is_alive():
        return
    _watcher_stop.clear()
    _watcher = threading.Thread(target=_watch_loop, name="push-session-watcher", daemon=True)
    _watcher.start()


def stop_watcher() -> None:
    _watcher_stop.set()


# ---------------------------------------------------------------- endpoints


class PushDeviceRequest(BaseModel):
    token: str
    environment: str = "production"
    events: list[str] = Field(default_factory=lambda: list(EVENTS))


@router.get("/push/status")
def push_status():
    return {"configured": is_configured(), "events": list(EVENTS)}


@router.post("/push/devices")
def put_device(body: PushDeviceRequest):
    if not TOKEN_RE.fullmatch(body.token):
        raise HTTPException(400, "Invalid device token")
    if body.environment not in ENVIRONMENTS:
        raise HTTPException(400, "environment must be sandbox or production")
    unknown = sorted(set(body.events) - set(EVENTS))
    if unknown:
        raise HTTPException(400, f"Unknown events: {', '.join(unknown)}")
    record = register_device(body.token, body.environment, body.events)
    return {"ok": True, "configured": is_configured(), **record}


@router.delete("/push/devices/{token}")
def delete_device(token: str):
    if not TOKEN_RE.fullmatch(token):
        raise HTTPException(400, "Invalid device token")
    return {"ok": True, "removed": remove_device(token)}
