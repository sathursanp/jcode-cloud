from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from datetime import datetime
from typing import Any

try:
    from .config import settings
except ImportError:  # pragma: no cover - supports `cd api` local imports
    from config import settings


SESSIONS_DIR = settings.sessions_dir
ACTIVE_PIDS_DIR = settings.active_pids_dir
INTERNAL_PIDS_DIR = settings.internal_pids_dir
SESSIONS_DB = settings.sessions_db
FOCUSED_SESSION_FILE = settings.focused_session_file
SESSION_CAP = 10

TERMINAL_STATUSES = {
    "cancelled",
    "closed",
    "completed",
    "crashed",
    "dead",
    "error",
    "exited",
    "failed",
    "stopped",
    "terminated",
}


def _unix_seconds(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return int(value / 1000) if abs(value) >= 100000000000 else int(value)
        except (OverflowError, ValueError):
            return None
    if not isinstance(value, str):
        return None
    try:
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError, OverflowError):
        return None


def _load_session_file(session_id: str, sessions_dir: str | None = None) -> dict:
    if not session_id or os.path.basename(session_id) != session_id:
        return {}
    sessions_dir = sessions_dir or SESSIONS_DIR
    try:
        with open(os.path.join(sessions_dir, f"{session_id}.json"), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}


def _session_status(value: Any) -> str:
    if isinstance(value, str) and value:
        return value
    if isinstance(value, dict) and value:
        return str(next(iter(value)))
    return "Unknown"


def _terminal_status(status: Any) -> bool:
    return str(status).lower() in TERMINAL_STATUSES


def _is_internal(session_id: str, data: dict, internal_pids_dir: str | None = None) -> bool:
    internal_pids_dir = internal_pids_dir or INTERNAL_PIDS_DIR
    return bool(
        os.path.exists(os.path.join(internal_pids_dir, session_id))
        or data.get("is_debug")
        or data.get("parent_id")
    )


def _focused_attachable_session(
    focused_session_file: str | None = None,
    sessions_dir: str | None = None,
) -> str | None:
    focused_session_file = focused_session_file or FOCUSED_SESSION_FILE
    try:
        with open(focused_session_file, "r", encoding="utf-8") as fh:
            session_id = fh.read().strip()
    except OSError:
        return None
    if not re.fullmatch(r"session_[A-Za-z0-9_-]+", session_id):
        return None
    data = _load_session_file(session_id, sessions_dir)
    if not data or _terminal_status(_session_status(data.get("status"))):
        return None
    return session_id


def _active_pid(session_id: str, active_pids_dir: str | None = None) -> int | None:
    if not session_id or os.path.basename(session_id) != session_id:
        return None
    active_pids_dir = active_pids_dir or ACTIVE_PIDS_DIR
    try:
        with open(os.path.join(active_pids_dir, session_id), "r", encoding="utf-8") as fh:
            pid = int(fh.read().strip())
        if pid <= 0:
            return None
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def _scan_session_processes(
    sessions: list[dict],
    *,
    proc_root: str = "/proc",
    active_pids_dir: str | None = None,
) -> None:
    active = [session for session in sessions if not _terminal_status(session["status"])]
    by_id = {session["id"]: session for session in active}
    short_names: dict[str, list[dict]] = {}
    for session in active:
        short_name = session.get("short_name") or ""
        if short_name:
            short_names.setdefault(short_name, []).append(session)
    unique_short_names = {
        name: values[0] for name, values in short_names.items() if len(values) == 1
    }
    matched: dict[str, int] = {}
    try:
        with os.scandir(proc_root) as entries:
            for entry in entries:
                if not entry.name.isdigit():
                    continue
                try:
                    pid = int(entry.name)
                    with open(os.path.join(entry.path, "cmdline"), "rb") as fh:
                        cmdline = fh.read()
                except (OSError, ValueError):
                    continue
                if b"jcode" not in cmdline:
                    continue
                args = [arg for arg in cmdline.split(b"\0") if arg]
                candidates = []
                for session_id, session in by_id.items():
                    if session_id.encode() in cmdline:
                        candidates.append(session)
                for short_name, session in unique_short_names.items():
                    short = short_name.encode()
                    if any(arg == short or arg == b"--resume=" + short for arg in args):
                        candidates.append(session)
                    if any(
                        args[index] == b"--resume" and args[index + 1] == short
                        for index in range(len(args) - 1)
                    ):
                        candidates.append(session)
                for session in candidates:
                    previous = matched.get(session["id"])
                    if previous is None or pid < previous:
                        matched[session["id"]] = pid
    except OSError:
        pass

    active_pids = {
        session["id"]: _active_pid(session["id"], active_pids_dir) for session in active
    }
    for session in sessions:
        pid = active_pids.get(session["id"]) or matched.get(session["id"])
        session["pid"] = pid
        session["alive"] = pid is not None


def derive_last_active(data: dict, row: tuple | list | None = None) -> int | None:
    """Use the freshest file timestamp, then the SQLite timestamp as a last resort."""
    timestamps = [
        _unix_seconds(data.get("last_active_at")),
        _unix_seconds(data.get("updated_at")),
        *[
            _unix_seconds(message.get("timestamp"))
            for message in data.get("messages") or []
            if isinstance(message, dict)
        ],
    ]
    last_active_at = max((value for value in timestamps if value is not None), default=None)
    if last_active_at is None and row is not None and len(row) > 5:
        last_active_at = _unix_seconds(row[5])
    return last_active_at


def _created_at(session_id: str, data: dict) -> int | None:
    for key in ("created_at", "created_at_ms", "created"):
        value = _unix_seconds(data.get(key))
        if value is not None:
            return value
    match = re.match(r"^session_[^_]+_(\d{10,})(?:_|$)", session_id)
    return _unix_seconds(int(match.group(1))) if match else None


def _read_rows(db_path: str, sessions_dir: str) -> list[tuple]:
    rows = []
    conn = None
    try:
        uri = f"file:{os.path.abspath(db_path)}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=1)
        rows = conn.execute(
            "SELECT session_id, working_dir, generated_title, custom_title, "
            "updated_at_ms, last_active_at_ms, saved FROM recent_sessions"
        ).fetchall()
    except (OSError, sqlite3.Error):
        rows = []
    finally:
        if conn is not None:
            conn.close()

    if rows:
        return rows
    # A fresh install can have session files before the metadata DB is created.
    try:
        names = sorted(name for name in os.listdir(sessions_dir) if name.endswith(".json"))
    except OSError:
        return rows
    for name in names:
        session_id = name[:-5]
        data = _load_session_file(session_id, sessions_dir)
        rows.append(
            (
                session_id,
                data.get("working_dir", ""),
                data.get("title", ""),
                "",
                data.get("updated_at"),
                data.get("last_active_at"),
                data.get("saved", False),
            )
        )
    return rows


def get_sessions(
    limit: int = SESSION_CAP,
    include_internal: bool = False,
    *,
    db_path: str | None = None,
    sessions_dir: str | None = None,
    active_pids_dir: str | None = None,
    internal_pids_dir: str | None = None,
    proc_root: str = "/proc",
) -> dict:
    db_path = db_path or SESSIONS_DB
    sessions_dir = sessions_dir or SESSIONS_DIR
    active_pids_dir = active_pids_dir or ACTIVE_PIDS_DIR
    internal_pids_dir = internal_pids_dir or INTERNAL_PIDS_DIR
    rows = _read_rows(db_path, sessions_dir)

    sessions = []
    for row in rows:
        session_id = row[0] if row else None
        if not isinstance(session_id, str) or not session_id:
            continue
        data = _load_session_file(session_id, sessions_dir)
        is_internal = _is_internal(session_id, data, internal_pids_dir)
        if is_internal and not include_internal:
            continue
        custom_title = row[3] or "" if len(row) > 3 else ""
        generated_title = row[2] or "" if len(row) > 2 else ""
        title = custom_title or data.get("title") or generated_title or ""
        short_name = data.get("short_name") or ""
        if not short_name:
            parts = session_id.split("_", 2)
            short_name = parts[1] if len(parts) > 1 else session_id
        sessions.append(
            {
                "id": session_id,
                "short_name": short_name,
                "title": title,
                "working_dir": data.get("working_dir") or (row[1] if len(row) > 1 else "") or "",
                "provider": data.get("provider_key") or "",
                "model": data.get("model") or "",
                "status": _session_status(data.get("status")),
                "last_active_at": derive_last_active(data, row),
                "created_at": _created_at(session_id, data),
                "is_internal": is_internal,
                "pid": None,
                "alive": False,
                "saved": bool(data["saved"] if "saved" in data else (row[6] if len(row) > 6 else False)),
            }
        )
    _scan_session_processes(
        sessions,
        proc_root=proc_root,
        active_pids_dir=active_pids_dir,
    )
    sessions.sort(
        key=lambda item: (
            not item["alive"],
            item["last_active_at"] is None,
            -(item["last_active_at"] or 0),
            item["id"],
        )
    )
    total = len(sessions)
    alive = sum(1 for session in sessions if session["alive"])
    try:
        requested = int(limit)
    except (TypeError, ValueError):
        requested = SESSION_CAP
    requested = max(0, min(requested, SESSION_CAP))
    return {
        "counts": {"total": total, "alive": alive},
        "sessions": sessions[:requested],
        "fetched_at": int(time.time()),
    }
