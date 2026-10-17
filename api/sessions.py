from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import os
import re
import socket
import sqlite3
import struct
import subprocess
import threading
import tomllib
import time
from collections import OrderedDict
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

try:
    from .config import settings
except ImportError:  # pragma: no cover - supports `cd api` local imports
    from config import settings

try:
    from . import handoff
except ImportError:  # pragma: no cover - supports `cd api` local imports
    import handoff

try:
    from .usage_tokens import prompt_tokens_from_usage
except ImportError:  # pragma: no cover - supports `cd api` local imports
    from usage_tokens import prompt_tokens_from_usage

try:
    from . import accounting
except ImportError:  # pragma: no cover - supports `cd api` local imports
    try:
        import accounting
    except ImportError:
        accounting = None


SESSIONS_DIR = settings.sessions_dir
ACTIVE_PIDS_DIR = settings.active_pids_dir
INTERNAL_PIDS_DIR = settings.internal_pids_dir
SESSIONS_DB = settings.sessions_db
FOCUSED_SESSION_FILE = settings.focused_session_file
TODOS_DIR = settings.todos_dir
CONFIG_PATH = settings.config_path
SESSION_CAP = 10
JUDGE_SESSION_TITLE = "autojudge"
# Hard ceiling for `?limit=`. SESSION_CAP stays the default page size.
SESSION_MAX_LIMIT = 50
MESSAGE_PAGE_DEFAULT = 25
# Hard ceiling for `?limit=` on the windowed messages endpoint.
MESSAGE_PAGE_MAX = 100
# Session snapshots open with `{"id":...,"parent_id":...,...}`. Probing that head
# is enough to know whether a file is a child of another session without parsing
# a multi-MB transcript.
SESSION_HEAD_BYTES = 4096
# A snapshot keeps its summary metadata in two regions: `id`/`parent_id`/`title`/
# `created_at`/`updated_at` before the message array and everything else (provider,
# model, status, working_dir, saved, ...) after it. Both are read directly, so a
# session summary never parses a transcript.
SESSION_HEAD_KEYS = ("id", "parent_id", "title", "created_at", "updated_at")
SESSION_TAIL_FIELDS = (
    "provider_key",
    "model",
    "working_dir",
    "short_name",
    "status",
    "last_active_at",
    "is_debug",
    "saved",
)
SESSION_TAIL_BLOCK = b'"provider_key":'
SESSION_TAIL_BYTES = 16384
# Snapshot fields a journal's meta records override, last non-null wins.
SESSION_JOURNAL_FIELDS = ("parent_id", "title", "custom_title", "updated_at")
MODEL_CONTEXT_WINDOWS = {
    "claude:claude-opus-5-5": 1_000_000,
    "claude:claude-sonnet-5-5": 1_000_000,
    "claude:claude-haiku-5-5": 1_000_000,
}
MODELS_CACHE_SECS = 30
_session_summary_lock = threading.Lock()
_SESSION_SUMMARY_CACHE: dict[tuple[str, str], tuple[tuple, dict]] = {}
_models_cache: dict[str, Any] = {"expires": 0.0, "payload": None}
_models_lock = threading.Lock()
_models_compute_lock = threading.Lock()
_models_refreshing = False
_JSON_DECODER = json.JSONDecoder()
_transcript_cache_lock = threading.Lock()
MAX_TRANSCRIPT_CACHE = 16
_TRANSCRIPT_CACHE: OrderedDict[
    tuple[str, str],
    tuple[tuple[int, int, int, int], dict, list[dict], dict[str, int], dict[str, str]],
] = OrderedDict()
_dispatch_locks_guard = threading.Lock()
_session_dispatch_locks: dict[str, threading.Lock] = {}
MAX_OP_LEDGER = 512
_op_ledger: OrderedDict[tuple[str, str], dict] = OrderedDict()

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

MACHINE_USER_PREFIXES = (
    "[auto]",
    "[automated ",
    "[recovered",
    "[scheduled task]",
    "[attached image associated with the preceding tool result:",
    "🐝 **swarm await finished**",
    "**background task**",
    "**background task started**",
    "**background task progress**",
    "**background task stalled**",
    "⚠ file activity:",
    "dm from ",
    "broadcast from ",
    "task assigned to you by coordinator:",
    "plan updated",
    "plan approved by coordinator:",
    "plan attached to this session",
    "your alignment score is not high enough.",
    "understand the user's intent better.",
    "your understanding of the user's intent is not high enough.",
    "improve the goal's feedback loop.",
    "your feedback loop is not closed.",
    "your hill-climbability is not high enough.",
    "before you treat this turn as finished, double-check the weak points",
)


def _is_machine_user_message(text: str, display_role: str | None = None) -> bool:
    if display_role in {"system", "background_task"}:
        return True
    trimmed = text.strip()
    if not trimmed:
        return True
    lower = trimmed.lower()
    if lower.startswith("you have ") and " incomplete todo" in lower and lower.endswith("update the todo tool."):
        return True
    return lower.startswith(MACHINE_USER_PREFIXES)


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


def _file_stat_sig(path: str) -> tuple[int, int]:
    try:
        stat = os.stat(path)
        return stat.st_mtime_ns, stat.st_size
    except OSError:
        return 0, 0


def _session_stat_key(session_id: str, sessions_dir: str) -> tuple[int, int, int, int]:
    return (
        *_file_stat_sig(os.path.join(sessions_dir, f"{session_id}.json")),
        *_file_stat_sig(os.path.join(sessions_dir, f"{session_id}.journal.jsonl")),
    )


def _load_session_file(session_id: str, sessions_dir: str | None = None) -> dict:
    if not session_id or os.path.basename(session_id) != session_id:
        return {}
    sessions_dir = sessions_dir or SESSIONS_DIR
    for attempt in range(2):
        before_sig = _session_stat_key(session_id, sessions_dir)
        snapshot_path = os.path.join(sessions_dir, f"{session_id}.json")
        try:
            with open(snapshot_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            if attempt == 0 and before_sig != _session_stat_key(session_id, sessions_dir):
                continue
            return {}
        if not isinstance(data, dict):
            if attempt == 0 and before_sig != _session_stat_key(session_id, sessions_dir):
                continue
            return {}

        journal_path = os.path.join(sessions_dir, f"{session_id}.journal.jsonl")
        try:
            with open(journal_path, "r", encoding="utf-8") as fh:
                journal_lines = fh.readlines()
        except OSError:
            journal_lines = []
        after_sig = _session_stat_key(session_id, sessions_dir)
        if before_sig != after_sig and attempt == 0:
            continue

        messages = data.get("messages")
        if not isinstance(messages, list):
            messages = []
            data["messages"] = messages
        message_ids = {
            str(message["id"])
            for message in messages
            if isinstance(message, dict) and message.get("id") is not None
        }
        for line in journal_lines:
            try:
                record = json.loads(line)
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(record, dict):
                continue
            meta = record.get("meta")
            if isinstance(meta, dict):
                for field in SESSION_JOURNAL_FIELDS:
                    if meta.get(field) is not None:
                        data[field] = meta[field]
            appended = record.get("append_messages")
            if not isinstance(appended, list):
                continue
            for message in appended:
                if not isinstance(message, dict):
                    continue
                message_id = message.get("id")
                if message_id is not None and str(message_id) in message_ids:
                    continue
                messages.append(message)
                if message_id is not None:
                    message_ids.add(str(message_id))
        return data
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
        row_ids = {row[0] for row in rows}
        try:
            names = sorted(
                name
                for name in os.listdir(sessions_dir)
                if name.startswith("session_") and name.endswith(".json")
            )
        except OSError:
            return rows
        rows.extend(
            (session_id, "", "", "", None, None, False)
            for name in names
            if (session_id := name[:-5]) not in row_ids
        )
        return rows
    # A fresh install can have session files before the metadata DB is created.
    try:
        names = sorted(name for name in os.listdir(sessions_dir) if name.endswith(".json"))
    except OSError:
        return rows
    for name in names:
        session_id = name[:-5]
        data = _probe_summary(session_id, sessions_dir)
        if data is None:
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


def _without_process_state(summary: dict) -> dict:
    """Session/worker summary without the fields that flap between requests."""
    return {key: value for key, value in summary.items() if key not in {"pid", "alive"}}


def _summaries_revision(sessions: list[dict]) -> str:
    """Opaque revision for a list of session summaries.

    `pid`/`alive` are excluded on purpose: the pid changes whenever a session
    restarts and the /proc scan can flip `alive` between two requests without
    any user-visible change, so including them would churn the revision on
    every poll. `fetched_at` is not part of the hashed payload either.
    """
    stable = [_without_process_state(session) for session in sessions]
    encoded = json.dumps(stable, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def _optional_stat_sig(path: str) -> tuple[int, int] | None:
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


def _summary_signature(session_id: str, sessions_dir: str) -> tuple:
    return (
        _optional_stat_sig(os.path.join(sessions_dir, f"{session_id}.json")),
        _optional_stat_sig(os.path.join(sessions_dir, f"{session_id}.journal.jsonl")),
    )


def _cached_session_data(session_id: str, sessions_dir: str) -> dict:
    """Probe-or-load summary fields, reused while the snapshot and journal are unchanged.

    The signature is taken before the read, so a file rewritten mid-read leaves a
    stale signature behind and the next call recomputes instead of trusting it.
    Failed loads (empty dict) are not cached.
    """
    key = (sessions_dir, session_id)
    signature = _summary_signature(session_id, sessions_dir)
    with _session_summary_lock:
        cached = _SESSION_SUMMARY_CACHE.get(key)
    if cached is not None and cached[0] == signature:
        return dict(cached[1])
    data = _probe_summary(session_id, sessions_dir)
    if data is None:
        data = _load_session_file(session_id, sessions_dir)
    if data:
        with _session_summary_lock:
            _SESSION_SUMMARY_CACHE[key] = (signature, data)
        return dict(data)
    return data


def _prune_session_summary_cache(sessions_dir: str, live_ids: set[str]) -> None:
    with _session_summary_lock:
        for key in [
            key
            for key in _SESSION_SUMMARY_CACHE
            if key[0] == sessions_dir and key[1] not in live_ids
        ]:
            del _SESSION_SUMMARY_CACHE[key]


def get_sessions(
    limit: int = SESSION_CAP,
    include_internal: bool = False,
    query: str | None = None,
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
    needle = (query or "").strip().lower()
    _prune_session_summary_cache(
        sessions_dir,
        {row[0] for row in rows if row and isinstance(row[0], str) and row[0]},
    )

    sessions = []
    for row in rows:
        session_id = row[0] if row else None
        if not isinstance(session_id, str) or not session_id:
            continue
        data = _cached_session_data(session_id, sessions_dir)
        is_internal = _is_internal(session_id, data, internal_pids_dir)
        if is_internal and not include_internal:
            continue
        custom_title = row[3] or "" if len(row) > 3 else ""
        generated_title = row[2] or "" if len(row) > 2 else ""
        title = (
            custom_title
            or data.get("custom_title")
            or data.get("title")
            or generated_title
            or ""
        )
        if title == JUDGE_SESSION_TITLE or data.get("title") == JUDGE_SESSION_TITLE:
            # Goal judge passes are internal, like jcode's own autojudge sessions.
            is_internal = True
            if not include_internal:
                continue
        short_name = data.get("short_name") or ""
        if not short_name:
            parts = session_id.split("_", 2)
            short_name = parts[1] if len(parts) > 1 else session_id
        working_dir = data.get("working_dir") or (row[1] if len(row) > 1 else "") or ""
        if needle and needle not in "\n".join(
            (session_id, title, str(data.get("custom_title") or ""), short_name, working_dir)
        ).lower():
            continue
        provider, provider_label = _resolve_session_provider(
            str(data.get("provider_key") or ""), str(data.get("model") or "")
        )
        sessions.append(
            {
                "id": session_id,
                "short_name": short_name,
                "title": title,
                "working_dir": working_dir,
                "provider": provider,
                "provider_label": provider_label,
                "model": data.get("model") or "",
                "parent_id": data.get("parent_id"),
                "reasoning_effort": data.get("reasoning_effort") or "",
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
    requested = max(0, min(requested, SESSION_MAX_LIMIT))
    listed = sessions[:requested]
    return {
        "counts": {"total": total, "alive": alive},
        "sessions": listed,
        "revision": _summaries_revision(listed),
        "fetched_at": int(time.time()),
    }


def _latest_attachable_session(sessions_dir: str | None = None) -> str | None:
    result = get_sessions(limit=1, include_internal=False, sessions_dir=sessions_dir)
    recent = result.get("sessions") or []
    return recent[0].get("id") if recent else None


def _block_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(text for item in value if (text := _block_text(item)))
    if isinstance(value, dict):
        for key in ("text", "content"):
            if key in value:
                return _block_text(value[key])
    return "" if value is None else str(value)


def _content_blocks(content: Any) -> list[Any]:
    if isinstance(content, list):
        return content
    return [content] if content is not None else []


def _strip_system_reminders(text: str) -> str:
    prefix = re.compile(r"^\s*<system-reminder>.*?</system-reminder>\s*", re.DOTALL)
    while prefix.match(text):
        text = prefix.sub("", text, count=1)
    return text


def _tool_intent(value: Any) -> str:
    if not isinstance(value, dict):
        return ""
    for key in ("intent", "label", "command", "file_path", "path", "query", "action"):
        item = value.get(key)
        if item not in (None, ""):
            result = str(item)
            return result[:80] if key == "command" else result
    return ""


def _nested_swarm_labels(value: Any) -> list[str]:
    labels = []
    if isinstance(value, list):
        for item in value:
            labels.extend(_nested_swarm_labels(item))
    elif isinstance(value, dict):
        name = str(value.get("tool") or value.get("name") or "").lower()
        arguments = value.get("input") or value.get("arguments") or value.get("params") or {}
        if name == "swarm":
            if value.get("action") not in (None, "", "spawn"):
                return labels
            if not isinstance(arguments, dict) or not arguments:
                arguments = value
            labels.append(
                str(
                    arguments.get("label")
                    or value.get("label")
                    or arguments.get("intent")
                    or value.get("intent")
                    or ""
                )
            )
        else:
            for item in value.values():
                labels.extend(_nested_swarm_labels(item))
    return labels


def _contains_nested_swarm(value: Any) -> bool:
    if isinstance(value, list):
        return any(_contains_nested_swarm(item) for item in value)
    if isinstance(value, dict):
        if str(value.get("tool") or value.get("name") or "").lower() == "swarm":
            return True
        return any(_contains_nested_swarm(item) for item in value.values())
    return False


TRANSCRIPT_IMAGE_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}


def _transcript_image_url(session_id: str, message_index: int, block_index: int) -> str:
    return f"/api/v2/sessions/{session_id}/images/{message_index}/{block_index}"


def _normalize_transcript(
    raw_messages: Any, session_id: str = ""
) -> tuple[list[dict], dict[str, int], dict[str, str]]:
    normalized: list[dict] = []
    tools: dict[str, dict] = {}
    tool_inputs: dict[str, Any] = {}
    spawned: dict[str, str] = {}
    totals = {"input": 0, "output": 0}
    if not isinstance(raw_messages, list):
        return normalized, totals, spawned

    for index, raw in enumerate(raw_messages):
        if not isinstance(raw, dict):
            continue
        usage = raw.get("token_usage")
        message_input_tokens = None
        if isinstance(usage, dict):
            message_input_tokens = prompt_tokens_from_usage(usage)
            if message_input_tokens is not None:
                totals["input"] += message_input_tokens
            try:
                totals["output"] += max(0, int(usage.get("output_tokens") or 0))
            except (TypeError, ValueError, OverflowError):
                pass

        role = str(raw.get("role") or "").lower()
        if role not in {"user", "assistant", "system"}:
            continue
        raw_display_role = raw.get("display_role")
        display_role = (
            raw_display_role.strip().lower()
            if isinstance(raw_display_role, str)
            and raw_display_role.strip().lower() in {"system", "background_task"}
            else None
        )
        blocks = _content_blocks(raw.get("content"))
        text_blocks = [
            block if isinstance(block, str) else block.get("text", "")
            for block in blocks
            if isinstance(block, str) or (isinstance(block, dict) and block.get("type") == "text")
        ]
        if isinstance(raw.get("content"), str):
            text_blocks = [raw["content"]]
        elif not blocks and isinstance(raw.get("text"), str):
            text_blocks = [raw["text"]]
        internal_reminder = any(str(value).lstrip().startswith("<system-reminder>") for value in text_blocks)
        if internal_reminder:
            embedded_user_text = role == "user" and any(
                _strip_system_reminders(str(value)).strip() for value in text_blocks
            )
            if not embedded_user_text:
                continue

        text: list[str] = []
        reasoning: list[str] = []
        tool_calls: list[dict] = []
        message_images: list[dict] = []
        last_result_call: dict | None = None
        for block_index, block in enumerate(blocks):
            if isinstance(block, str):
                if not re.match(r"^\s*\[Attached image associated with the preceding tool result:", block):
                    text.append(block)
                continue
            if not isinstance(block, dict):
                continue
            kind = str(block.get("type") or "")
            if kind == "text":
                value = str(block.get("text") or "")
                if not re.match(r"^\s*\[Attached image associated with the preceding tool result:", value):
                    text.append(value)
            elif kind == "image":
                media_type = str(block.get("media_type") or "").lower()
                if session_id and media_type in TRANSCRIPT_IMAGE_TYPES and block.get("data"):
                    image = {"url": _transcript_image_url(session_id, index, block_index), "media_type": media_type}
                    # jcode stores a tool's image right after its tool_result in the same message.
                    (last_result_call["images"] if last_result_call is not None else message_images).append(image)
            elif kind in {"reasoning", "reasoning_trace"}:
                reasoning.append(_block_text(block.get("text") or block.get("content")))
            elif kind == "tool_use":
                tool_id = str(block.get("id") or f"tool_{index}_{len(tool_calls)}")
                tool_input = block.get("input")
                try:
                    formatted_input = json.dumps(tool_input, ensure_ascii=False, separators=(",", ":")) if isinstance(tool_input, (dict, list)) else str(tool_input or "")
                except (TypeError, ValueError):
                    formatted_input = str(tool_input)
                call = {
                    "id": tool_id,
                    "name": str(block.get("name") or ""),
                    "intent": _tool_intent(tool_input),
                    "input": formatted_input,
                    "output": "",
                    "error": None,
                    "status": "running",
                    "spawned_session_id": None,
                    "images": [],
                }
                tool_calls.append(call)
                tools[tool_id] = call
                tool_inputs[tool_id] = tool_input
            elif kind == "tool_result":
                tool_id = str(block.get("tool_use_id") or "")
                call = tools.get(tool_id)
                result = block.get("content", "")
                result_text = str(result)
                last_result_call = call
                if call is not None:
                    failed = bool(block.get("is_error"))
                    call["output"] = result_text
                    call["status"] = "failed" if failed else "succeeded"
                    call["error"] = result_text if failed else None
                    matches = re.findall(r"Spawned new agent:\s*(session_[A-Za-z0-9_-]+)", result_text)
                    name = call["name"].lower()
                    label = call["intent"]
                    if name == "swarm":
                        tool_input = tool_inputs.get(tool_id)
                        if isinstance(tool_input, dict):
                            label = str(tool_input.get("label") or tool_input.get("intent") or label)
                    elif name == "batch":
                        labels = _nested_swarm_labels(tool_inputs.get(tool_id))
                        label = (labels[0] if labels else "") or label
                    else:
                        labels = []
                    if matches and (name == "swarm" or (name == "batch" and _contains_nested_swarm(tool_inputs.get(tool_id)))):
                        call["spawned_session_id"] = matches[0]
                        if name == "swarm":
                            spawned[matches[0]] = label
                        else:
                            for child_index, child_id in enumerate(matches):
                                spawned[child_id] = labels[child_index] if child_index < len(labels) else ""

        message_text = "\n".join(part for part in text if part)
        if role == "user":
            message_text = _strip_system_reminders(message_text)
            message_text = re.sub(r"^\[transcription\]\s*", "", message_text)
        if role == "user" and not message_text.strip() and not tool_calls and not message_images:
            continue

        for field in ("reasoning", "reasoning_trace"):
            value = raw.get(field)
            if value:
                reasoning.append(_block_text(value))
        message_id = str(raw.get("id") or f"message_{index}")
        message = {
            "id": message_id,
            "role": role,
            "content": message_text,
            "timestamp": _unix_seconds(raw.get("timestamp")),
            "reasoning": "\n".join(value for value in reasoning if value),
            "tool_calls": tool_calls,
            "images": message_images,
        }
        if message_input_tokens is not None:
            message["input_tokens"] = message_input_tokens
        if display_role is not None:
            message["display_role"] = display_role
        if role == "user" and _is_machine_user_message(message_text, display_role):
            message["is_machine"] = True
        normalized.append(message)
    return normalized, totals, spawned


def get_transcript_image(session_id: str, message_index: int, block_index: int) -> tuple[bytes, str] | None:
    """Decode one image block from a session transcript, or None if it is not a servable image."""
    if not re.fullmatch(r"session_[A-Za-z0-9_-]+", session_id) or message_index < 0 or block_index < 0:
        return None
    messages = _load_session_file(session_id).get("messages") or []
    if message_index >= len(messages) or not isinstance(messages[message_index], dict):
        return None
    blocks = _content_blocks(messages[message_index].get("content"))
    if block_index >= len(blocks) or not isinstance(blocks[block_index], dict):
        return None
    block = blocks[block_index]
    media_type = str(block.get("media_type") or "").lower()
    if block.get("type") != "image" or media_type not in TRANSCRIPT_IMAGE_TYPES:
        return None
    try:
        return base64.b64decode(str(block.get("data") or ""), validate=True), media_type
    except (ValueError, binascii.Error):
        return None


def _load_normalized_session(
    session_id: str, sessions_dir: str | None = None
) -> tuple[dict, list[dict], dict[str, int], dict[str, str]]:
    sessions_dir = sessions_dir or SESSIONS_DIR
    cache_key = (os.path.abspath(sessions_dir), session_id)
    sig = _session_stat_key(session_id, sessions_dir)
    if sig != (0, 0, 0, 0):
        with _transcript_cache_lock:
            cached = _TRANSCRIPT_CACHE.get(cache_key)
            if cached is not None and cached[0] == sig:
                _TRANSCRIPT_CACHE.move_to_end(cache_key)
                _, data, messages, totals, spawned = cached
                return dict(data), messages, dict(totals), dict(spawned)

    loaded = _load_session_file(session_id, sessions_dir)
    sig = _session_stat_key(session_id, sessions_dir)
    messages, totals, spawned = _normalize_transcript(loaded.get("messages"), session_id)
    data = {key: value for key, value in loaded.items() if key != "messages"}
    last_active_at = derive_last_active(loaded)
    if last_active_at is not None:
        data["last_active_at"] = last_active_at
    with _transcript_cache_lock:
        _TRANSCRIPT_CACHE[cache_key] = (sig, data, messages, totals, spawned)
        _TRANSCRIPT_CACHE.move_to_end(cache_key)
        while len(_TRANSCRIPT_CACHE) > MAX_TRANSCRIPT_CACHE:
            _TRANSCRIPT_CACHE.popitem(last=False)
    return data, messages, totals, spawned


def _load_todos(session_id: str, todos_dir: str | None = None) -> list[dict]:
    todos_dir = todos_dir or TODOS_DIR
    if not re.fullmatch(r"session_[A-Za-z0-9_-]+", session_id):
        return []
    try:
        with open(os.path.join(todos_dir, f"{session_id}.json"), "r", encoding="utf-8") as handle:
            value = json.load(handle)
    except (OSError, ValueError, UnicodeDecodeError):
        return []
    return [
        {
            "id": str(item.get("id") or ""),
            "content": str(item["content"]),
            "status": str(item.get("status") or "pending"),
            "priority": str(item.get("priority") or "medium"),
            "confidence": str(item.get("confidence") or ""),
            "group": item.get("group"),
        }
        for item in value
        if isinstance(item, dict) and isinstance(item.get("content"), str)
    ] if isinstance(value, list) else []


def _session_summary(session_id: str, data: dict) -> dict:
    short_name = str(data.get("short_name") or "")
    if not short_name:
        parts = session_id.split("_", 2)
        short_name = parts[1] if len(parts) > 1 else session_id
    provider, provider_label = _resolve_session_provider(
        str(data.get("provider_key") or ""), str(data.get("model") or "")
    )
    return {
        "id": session_id,
        "title": str(data.get("custom_title") or data.get("title") or ""),
        "short_name": short_name,
        "working_dir": str(data.get("working_dir") or ""),
        "status": _session_status(data.get("status")),
        "alive": False,
        "last_active_at": derive_last_active(data),
        "created_at": _created_at(session_id, data),
        "is_internal": bool(data.get("parent_id") or data.get("is_debug")),
        "provider": provider,
        "provider_label": provider_label,
        "model": str(data.get("model") or ""),
        "parent_id": data.get("parent_id"),
        "reasoning_effort": str(data.get("reasoning_effort") or ""),
        "pid": None,
        "saved": bool(data.get("saved", False)),
    }


def _last_assistant_text(messages: list[dict]) -> str:
    for message in reversed(messages):
        if message.get("role") == "assistant" and message.get("content", "").strip():
            return message["content"][-240:]
    return ""


def _read_head_members(session_id: str, sessions_dir: str) -> dict | None:
    """Leading members of a session snapshot, without parsing its transcript.

    Snapshots open with `{"id":...,"parent_id":...,"title":...,"created_at":...,
    "updated_at":...,"messages":[...]`, so every member before the first container
    is readable from the file head. Returns None when the file is unreadable or
    truncated mid-member; the caller then falls back to `_load_session_file`.
    """
    try:
        with open(os.path.join(sessions_dir, f"{session_id}.json"), "rb") as fh:
            head = fh.read(SESSION_HEAD_BYTES)
    except OSError:
        return None
    try:
        text = head.decode("utf-8")
    except UnicodeDecodeError:
        return None
    index = text.find("{")
    if index < 0:
        return None
    members: dict = {}
    index += 1
    while index < len(text):
        while index < len(text) and text[index] in " \t\r\n,":
            index += 1
        if index >= len(text) or text[index] != '"':
            break
        try:
            key, index = _JSON_DECODER.raw_decode(text, index)
            while index < len(text) and text[index].isspace():
                index += 1
            if index >= len(text) or text[index] != ":":
                break
            index += 1
            while index < len(text) and text[index].isspace():
                index += 1
            if index >= len(text) or text[index] in "[{":
                break  # the message array (or another container): stop here
            value, index = _JSON_DECODER.raw_decode(text, index)
        except (json.JSONDecodeError, IndexError):
            break
        members[key] = value
    return members


def _read_tail_members(session_id: str, sessions_dir: str) -> dict | None:
    """Summary members a snapshot writes after its message array.

    They start at `provider_key` and run to the end of the file, so the longest
    suffix of the tail that parses as a JSON object body is exactly that block.
    Anything else (truncated tail, a block without the summary fields) reports
    None and the caller falls back to `_load_session_file`.
    """
    path = os.path.join(sessions_dir, f"{session_id}.json")
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            fh.seek(max(0, size - SESSION_TAIL_BYTES))
            tail = fh.read()
    except OSError:
        return None
    position = tail.rfind(SESSION_TAIL_BLOCK)
    while position >= 0:
        try:
            members = json.loads(b"{" + tail[position:])
        except (json.JSONDecodeError, ValueError, RecursionError):
            members = None
        if isinstance(members, dict) and all(field in members for field in SESSION_TAIL_FIELDS):
            return members
        position = tail.rfind(SESSION_TAIL_BLOCK, 0, position)
    return None


def _read_journal_members(session_id: str, sessions_dir: str) -> dict | None:
    """Snapshot fields a session journal overrides, last non-null value wins.

    Mirrors the journal merge in `_load_session_file` for the fields a summary
    reads. None means the journal could not be read, not that it said nothing.
    """
    path = os.path.join(sessions_dir, f"{session_id}.journal.jsonl")
    merged: dict = {}
    seen = False
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for line in fh:
                if not any(field in line for field in SESSION_JOURNAL_FIELDS):
                    continue
                try:
                    record = json.loads(line)
                except (json.JSONDecodeError, TypeError):
                    continue
                meta = record.get("meta") if isinstance(record, dict) else None
                if not isinstance(meta, dict):
                    continue
                seen = True
                for field in SESSION_JOURNAL_FIELDS:
                    if meta.get(field) is not None:
                        merged[field] = meta[field]
    except (OSError, UnicodeDecodeError):
        return None
    return merged if seen else None


def _probe_summary(session_id: str, sessions_dir: str) -> dict | None:
    """Fields a session summary needs, read without parsing the transcript.

    Returns None whenever the snapshot is not in the shape this fast path
    understands, so the caller can use `_load_session_file` instead. `updated_at`
    is required: without it `derive_last_active` would have to consult message
    timestamps, which only a full load can see.
    """
    head = _read_head_members(session_id, sessions_dir)
    if head is None or head.get("id") != session_id:
        return None
    if any(field not in head for field in SESSION_HEAD_KEYS) or head["updated_at"] is None:
        return None
    members = _read_tail_members(session_id, sessions_dir)
    if members is None:
        return None
    data = {**members, **head}
    journal_path = os.path.join(sessions_dir, f"{session_id}.journal.jsonl")
    if os.path.exists(journal_path):
        journal = _read_journal_members(session_id, sessions_dir)
        if journal is None:
            return None
        for field in SESSION_JOURNAL_FIELDS:
            if journal.get(field) is not None:
                data[field] = journal[field]
    return data


def _probe_parent_id(session_id: str, sessions_dir: str) -> tuple[bool, str | None]:
    """Read a session snapshot's `parent_id` without parsing its transcript.

    Returns `(known, parent_id)`. `known` is false when the file is unreadable or
    does not expose `parent_id` before its message array, in which case the caller
    must fall back to `_load_session_file`.

    The head is authoritative: jcode rewrites the whole snapshot whenever
    `parent_id` changes (`metadata_requires_snapshot` in jcode-base), so the file
    head always carries the current parent even when a journal also records it.
    """
    members = _read_head_members(session_id, sessions_dir)
    if members is None or "parent_id" not in members:
        return False, None
    parent = members["parent_id"]
    return True, parent if isinstance(parent, str) else None


def _swarm_worker_candidates(
    session_id: str,
    spawned: dict[str, str],
    sessions_dir: str,
) -> dict[str, dict]:
    """Session files that may describe an agent delegated to by `session_id`.

    Loading every session file just to read its `parent_id` costs seconds on a
    sessions dir holding hundreds of MB of transcripts, so probe the snapshot
    head first and only load the files that can be candidates. Unprobeable files
    still go through `_load_session_file`, and candidates are re-checked against
    the loaded data, so the result matches the naive full scan.
    """
    try:
        names = os.listdir(sessions_dir)
    except OSError:
        names = []
    candidates: dict[str, dict] = {}
    for name in names:
        if not name.endswith(".json"):
            continue
        worker_id = name[:-5]
        if worker_id == session_id:
            continue
        known, parent_id = _probe_parent_id(worker_id, sessions_dir)
        if known and parent_id != session_id and worker_id not in spawned:
            continue
        worker_data = _load_session_file(worker_id, sessions_dir)
        if worker_data and (worker_data.get("parent_id") == session_id or worker_id in spawned):
            candidates[worker_id] = worker_data
    return candidates


def _swarm_workers(
    session_id: str,
    spawned: dict[str, str],
    *,
    sessions_dir: str,
    todos_dir: str | None,
    proc_root: str = "/proc",
) -> list[dict]:
    """Worker summaries for the agents `session_id` delegated to."""
    workers = []
    for worker_id, worker_data in _swarm_worker_candidates(
        session_id, spawned, sessions_dir
    ).items():
        worker = _session_summary(worker_id, worker_data)
        worker_todos = _load_todos(worker_id, todos_dir)
        worker_messages, _, _ = _normalize_transcript(worker_data.get("messages"))
        worker["label"] = spawned.get(worker_id) or worker["title"] or worker["short_name"]
        worker["todos"] = worker_todos
        worker["todos_total"] = len(worker_todos)
        worker["todos_completed"] = sum(todo["status"] == "completed" for todo in worker_todos)
        worker["output_tail"] = _last_assistant_text(worker_messages)
        workers.append(worker)
    _scan_session_processes(workers, proc_root=proc_root, active_pids_dir=ACTIVE_PIDS_DIR)
    for worker in workers:
        if worker.get("alive") is False and not _terminal_status(worker.get("status")):
            worker["status"] = "stopped"
    workers.sort(key=lambda item: item.get("created_at") or item.get("last_active_at") or 0, reverse=True)
    return workers


def get_session_detail(
    session_id: str,
    *,
    sessions_dir: str | None = None,
    todos_dir: str | None = None,
    proc_root: str = "/proc",
) -> dict | None:
    sessions_dir = sessions_dir or SESSIONS_DIR
    if not re.fullmatch(r"session_[A-Za-z0-9_-]+", session_id):
        return None
    if not os.path.isfile(os.path.join(sessions_dir, f"{session_id}.json")):
        return None
    data, messages, totals, spawned = _load_normalized_session(session_id, sessions_dir)
    session = _session_summary(session_id, data)
    _scan_session_processes([session], proc_root=proc_root, active_pids_dir=ACTIVE_PIDS_DIR)
    todos = _load_todos(session_id, todos_dir)
    return {
        "session": session,
        "messages": messages,
        "todos": todos,
        "swarm_workers": _swarm_workers(
            session_id,
            spawned,
            sessions_dir=sessions_dir,
            todos_dir=todos_dir,
            proc_root=proc_root,
        ),
        "token_totals": totals,
        "fetched_at": int(time.time()),
    }


def _meta_revision(meta: dict) -> str:
    """Opaque revision for a session metadata payload.

    `pid`/`alive` are excluded for the same reason as in `_summaries_revision`,
    and `fetched_at` is not part of the hashed payload either.
    """
    stable = {
        "session": _without_process_state(meta["session"]),
        "todos": meta["todos"],
        "swarm_workers": [
            _without_process_state(worker) for worker in meta["swarm_workers"]
        ],
        "token_totals": meta["token_totals"],
    }
    encoded = json.dumps(stable, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def get_session_meta(
    session_id: str,
    *,
    sessions_dir: str | None = None,
    todos_dir: str | None = None,
    proc_root: str = "/proc",
) -> dict | None:
    """Build fresh session metadata while reusing its normalized transcript cache."""
    sessions_dir = sessions_dir or SESSIONS_DIR
    if not re.fullmatch(r"session_[A-Za-z0-9_-]+", session_id):
        return None
    if not os.path.isfile(os.path.join(sessions_dir, f"{session_id}.json")):
        return None
    data, _, totals, spawned = _load_normalized_session(session_id, sessions_dir)
    session = _session_summary(session_id, data)
    _scan_session_processes([session], proc_root=proc_root, active_pids_dir=ACTIVE_PIDS_DIR)
    meta = {
        "session": session,
        "todos": _load_todos(session_id, todos_dir),
        "swarm_workers": _swarm_workers(
            session_id,
            spawned,
            sessions_dir=sessions_dir,
            todos_dir=todos_dir,
            proc_root=proc_root,
        ),
        "token_totals": totals,
        "fetched_at": int(time.time()),
    }
    meta["revision"] = _meta_revision(meta)
    return meta


class InvalidCursorError(Exception):
    """Cursor is malformed or belongs to another session."""


class StaleCursorError(Exception):
    """Cursor anchor no longer exists (compaction or /clear rewrote the ids)."""


def _encode_cursor(session_id: str, anchor: str, revision: str) -> str:
    payload = json.dumps(
        {"sid": session_id, "anchor": anchor, "rev": revision},
        separators=(",", ":"),
    )
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str, session_id: str) -> str:
    """Return the anchor message id. The cursor itself stays opaque to clients."""
    try:
        # binascii.Error is a ValueError subclass, so one clause covers bad base64.
        payload = json.loads(
            base64.urlsafe_b64decode((cursor + "=" * (-len(cursor) % 4)).encode("ascii")).decode("utf-8")
        )
    except (ValueError, TypeError, UnicodeDecodeError) as exc:
        raise InvalidCursorError("invalid_cursor") from exc
    anchor = payload.get("anchor") if isinstance(payload, dict) else None
    if not isinstance(payload, dict) or payload.get("sid") != session_id or not isinstance(anchor, str) or not anchor:
        raise InvalidCursorError("invalid_cursor")
    return anchor


def _window_revision(session: dict, messages: list[dict]) -> str:
    """Opaque revision of one messages window.

    Covers the session summary (ignoring volatile `pid`/`alive`) plus each
    message id and body size, so appends, removals and length-changing edits
    all move the revision without re-serializing multi-MB tool output on every
    poll. An in-place edit that keeps the id and every length identical is not
    detected, which jcode sessions do not do between compactions.
    """
    stable = {key: value for key, value in session.items() if key not in {"pid", "alive"}}
    fingerprint = [
        [
            message.get("id"),
            len(message.get("content") or ""),
            len(message.get("reasoning") or ""),
            sum(len(call.get("output") or "") for call in message.get("tool_calls") or []),
        ]
        for message in messages
    ]
    encoded = json.dumps(
        {"session": stable, "messages": fingerprint},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def get_session_messages(
    session_id: str,
    *,
    limit: int = MESSAGE_PAGE_DEFAULT,
    before: str | None = None,
    after: str | None = None,
    sessions_dir: str | None = None,
    proc_root: str = "/proc",
) -> dict | None:
    """Windowed transcript page.

    Windows are cut from the normalized transcript, so a tool call and its
    result always travel together (they live in the same normalized message).
    `before` returns the window ending just before the cursor anchor, `after`
    returns strictly newer messages. Raises StaleCursorError when the anchor is
    gone, InvalidCursorError for a malformed or foreign cursor.
    """
    sessions_dir = sessions_dir or SESSIONS_DIR
    if not re.fullmatch(r"session_[A-Za-z0-9_-]+", session_id):
        return None
    if not os.path.isfile(os.path.join(sessions_dir, f"{session_id}.json")):
        return None
    if before and after:
        raise InvalidCursorError("invalid_cursor")
    data, messages, totals, _ = _load_normalized_session(session_id, sessions_dir)
    session = _session_summary(session_id, data)
    _scan_session_processes([session], proc_root=proc_root, active_pids_dir=ACTIVE_PIDS_DIR)

    try:
        requested = int(limit)
    except (TypeError, ValueError):
        requested = MESSAGE_PAGE_DEFAULT
    requested = max(1, min(requested, MESSAGE_PAGE_MAX))

    cursor = before or after
    anchor = None
    if cursor:
        anchor = _decode_cursor(cursor, session_id)
        index = next(
            (position for position, message in enumerate(messages) if message["id"] == anchor),
            None,
        )
        if index is None:
            raise StaleCursorError("cursor_stale")
        if before:
            start, end = max(0, index - requested), index
        else:
            start, end = index + 1, min(len(messages), index + 1 + requested)
    else:
        start, end = max(0, len(messages) - requested), len(messages)

    window = messages[start:end]
    revision = _window_revision(session, window)
    if window:
        next_newer = _encode_cursor(session_id, window[-1]["id"], revision)
    else:
        # Nothing newer yet: hand the same anchor back so delta polling continues.
        next_newer = after
    return {
        "session": session,
        "messages": window,
        "page": {
            "next_older": _encode_cursor(session_id, window[0]["id"], revision) if window and start > 0 else None,
            "next_newer": next_newer,
        },
        "revision": revision,
        "token_totals": totals,
        "fetched_at": int(time.time()),
    }


def _provider_key(value: str, providers: dict) -> str:
    name = value.strip().lower()
    normalized = re.sub(r"[^a-z0-9]", "", name)
    if normalized in {"claude", "anthropic"}:
        return "claude"
    for key, data in providers.items():
        if normalized == re.sub(r"[^a-z0-9]", "", str(key).lower()):
            return str(key)
        if isinstance(data, dict):
            for label in (data.get("name"), data.get("display_name"), data.get("label")):
                if label and normalized == re.sub(r"[^a-z0-9]", "", str(label).lower()):
                    return str(key)
    aliases = {"openai": "openai-oauth", "zai": "zai", "deepseek": "deepseek"}
    return aliases.get(normalized, re.sub(r"[^a-z0-9_-]", "", name).replace(" ", "-"))


def _picker_matches(key: str, display: str, allowed: set[str]) -> bool:
    candidates = {key.lower(), display.lower()}
    normalized = {re.sub(r"[^a-z0-9]", "", value) for value in candidates}
    allowed_normalized = {re.sub(r"[^a-z0-9]", "", value) for value in allowed}
    return bool(normalized & allowed_normalized)


def _provider_label(provider: str) -> str:
    labels = {
        "openai-oauth": "OpenAI",
        "openai": "OpenAI",
        "antigravity-cliproxy": "Antigravity",
        "antigravity": "Antigravity",
        "deepseek": "DeepSeek",
        "zai": "Z.AI",
        "claude": "Claude",
        "claude-oauth": "Claude",
        "anthropic": "Claude",
    }
    if not provider:
        return ""
    return labels.get(provider.lower(), provider.replace("-", " ").replace("_", " ").title())


# Provider profiles from CONFIG_PATH, re-read only when the file's mtime changes.
_provider_profile_cache: dict[str, Any] = {"path": None, "mtime": None, "profiles": {}}
_CLAUDE_PROVIDER_KEYS = {"claude", "claude-oauth", "anthropic"}
_OPENAI_PROVIDER_KEYS = {"openai", "openai-oauth", "openai-api"}
_OPENAI_MODEL_PREFIXES = ("gpt", "o1", "o3", "o4", "codex")


def _provider_profiles() -> dict[str, frozenset[str]]:
    """Map each `[providers.<name>]` profile to the model ids it lists.

    Reads the TOML config directly instead of calling `get_models()`, which spawns
    `jcode model list`. A missing or invalid config yields no profiles.
    """
    path = os.path.expanduser(CONFIG_PATH)
    try:
        mtime = os.stat(path).st_mtime_ns
    except OSError:
        return {}
    cache = _provider_profile_cache
    if cache.get("path") == path and cache.get("mtime") == mtime:
        return cache.get("profiles", {})
    try:
        with open(path, "rb") as handle:
            config = tomllib.load(handle)
    except (OSError, ValueError):
        config = {}
    profiles: dict[str, frozenset[str]] = {}
    providers = config.get("providers") if isinstance(config, dict) else None
    if isinstance(providers, dict):
        for name, data in providers.items():
            models = data.get("models") if isinstance(data, dict) else None
            if not isinstance(models, list):
                continue
            ids = {str(item["id"]) for item in models if isinstance(item, dict) and item.get("id")}
            profiles[str(name)] = frozenset(ids)
    cache.update(path=path, mtime=mtime, profiles=profiles)
    return profiles


def _resolve_session_provider(recorded: str, model: str) -> tuple[str, str]:
    """Return the provider a session actually used, and its display label.

    jcode can record the wrong `provider_key`: Gemini sessions routed through
    `antigravity-cliproxy` are written as `claude` or `openai`. The recorded key
    is kept when it fits the model; otherwise the single profile that lists the
    model wins.
    """
    recorded = str(recorded or "")
    model = str(model or "")
    profiles = _provider_profiles()
    profiles_for_model = sorted(name for name, ids in profiles.items() if model in ids)
    lowered = recorded.strip().lower()
    consistent = (
        _provider_key(recorded, profiles) in profiles_for_model
        or (lowered in _CLAUDE_PROVIDER_KEYS and model.lower().startswith("claude"))
        or (lowered in _OPENAI_PROVIDER_KEYS and model.lower().startswith(_OPENAI_MODEL_PREFIXES))
        or not profiles_for_model
    )
    if consistent:
        provider = recorded
    elif len(profiles_for_model) == 1:
        provider = profiles_for_model[0]
    else:
        provider = recorded
    return provider, _provider_label(provider)


def _model_label(model: str) -> str:
    value = str(model).rsplit(":", 1)[-1]
    web = bool(re.search(r"\[web\]$", value, re.IGNORECASE))
    if web:
        value = value[:-5]
    modifier = None
    match = re.search(r"-(thinking|high|medium|low)$", value, re.IGNORECASE)
    if match:
        modifier = match.group(1).title()
        value = value[:match.start()]
    value = re.sub(
        r"^(claude-(?:opus|sonnet|haiku))-(\d+)-(\d+)$",
        r"\1-\2.\3",
        value,
        flags=re.IGNORECASE,
    )
    special = {
        "gpt": "GPT",
        "glm": "GLM",
        "oss": "OSS",
        "120b": "120B",
        "v4": "V4",
        "deepseek": "DeepSeek",
        "flashx": "FlashX",
    }
    words = [
        special.get(word.lower(), word[:1].upper() + word[1:])
        for word in value.split("-")
        if word
    ]
    if words and words[0] == "GPT":
        if len(words) > 1:
            separator = (
                "-"
                if words[1] == "OSS" or re.fullmatch(r"\d+(?:\.\d+)?", words[1])
                else " "
            )
            label = f"GPT{separator}{words[1]}"
            rest = words[2:]
        else:
            label = "GPT"
            rest = []
        if rest:
            label += " " + " ".join(rest)
    elif words and words[0] == "GLM":
        label = "GLM " + " ".join(words[1:])
    else:
        label = " ".join(words)
    if modifier:
        label += f" ({modifier})"
    if web:
        label += " (Web)"
    return label


def _internal_model(model: str) -> bool:
    return re.match(r"^(?:chat_\d+|tab_)", model) is not None


_CLAUDE_VERSION_RE = re.compile(r"^claude-[a-z]+-(\d+)(?:[-.](\d{1,2})(?!\d))?(?:[-.]|$)")
_GPT_MAJOR_RE = re.compile(r"(?<![a-z0-9])gpt-([56])(?![0-9])")


def _default_context_window(provider: str, model: str) -> int | None:
    """Family-based context window used when neither config nor MODEL_CONTEXT_WINDOWS sets one.

    Matches on the lowercased model id. The Claude 4.6+ rule applies only to the
    native ``claude`` provider; Claude ids routed through other providers (e.g.
    ``antigravity-cliproxy``) keep the family-major rule.
    """
    name = str(model or "").lower()
    if name.endswith("[1m]"):
        return 1_000_000
    claude = _CLAUDE_VERSION_RE.match(name)
    if claude:
        major = int(claude.group(1))
        minor = int(claude.group(2) or 0)
        # 4.6+ is 1M only on the native claude provider; proxied ids keep 200K.
        native = str(provider or "").lower() == "claude"
        if major >= 5 or (native and major == 4 and minor >= 6):
            return 1_000_000
        if major == 4:
            return 200_000
    if "gemini" in name:
        return 1_048_576
    gpt = _GPT_MAJOR_RE.search(name)
    if gpt:
        return 1_050_000 if gpt.group(1) == "6" else 400_000
    return None


def _model_option(
    provider: str,
    model: str,
    available: bool = True,
    context_window: Any = None,
) -> dict:
    source = None
    if type(context_window) is int and context_window > 0:
        source = "configured"
    else:
        context_window = MODEL_CONTEXT_WINDOWS.get(f"{provider}:{model}")
        if type(context_window) is int and context_window > 0:
            source = "configured"
        else:
            context_window = _default_context_window(provider, model)
            if type(context_window) is int and context_window > 0:
                source = "default"
    option = {
        "id": f"{provider}:{model}",
        "model": model,
        "provider": provider,
        "provider_label": _provider_label(provider),
        "label": _model_label(model),
        "available": bool(available),
    }
    if source is not None:
        option["context_window"] = context_window
        option["context_window_source"] = source
    return option


def _build_models_payload() -> dict:
    config: dict = {}
    try:
        with open(os.path.expanduser(CONFIG_PATH), "rb") as handle:
            config = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError):
        pass
    providers = config.get("providers", {}) if isinstance(config.get("providers"), dict) else {}
    provider_cfg = config.get("provider", {}) if isinstance(config.get("provider"), dict) else {}
    configured_context_windows: dict[str, int] = {}
    for provider, data in providers.items():
        if not isinstance(data, dict) or not isinstance(data.get("models"), list):
            continue
        for model_data in data["models"]:
            if not isinstance(model_data, dict):
                continue
            model = model_data.get("id")
            context_window = model_data.get("context_window")
            if isinstance(model, str) and type(context_window) is int and context_window > 0:
                configured_context_windows[f"{provider}:{model}"] = context_window
    selected = str(
        provider_cfg.get("default_model")
        or config.get("default_model")
        or "openai-oauth:gpt-6-luna"
    )
    agents = config.get("agents", {}) if isinstance(config.get("agents"), dict) else {}
    effort = str(agents.get("swarm_effort") or "max")
    picker = provider_cfg.get("model_picker_providers")
    if not isinstance(picker, list):
        picker = config.get("model_picker_providers", [])
    allowed = {str(value) for value in picker} if isinstance(picker, list) else set()

    routes: list[dict] = []
    try:
        result = subprocess.run(
            [settings.jcode_bin, "model", "list", "--json"],
            capture_output=True,
            text=True,
            timeout=4,
            env={**os.environ, "JCODE_RUNTIME_DIR": settings.runtime_dir},
            check=False,
        )
        if result.returncode == 0:
            output = json.loads(result.stdout)
            routes = output.get("routes", []) if isinstance(output, dict) else []
            if not routes and isinstance(output, dict) and isinstance(output.get("models"), list):
                routes = [
                    {"provider": output.get("provider", ""), "model": model, "available": True}
                    for model in output["models"]
                    if isinstance(model, str)
                ]
    except (OSError, subprocess.SubprocessError, ValueError, TypeError):
        routes = []

    route_options: list[dict] = []
    unfiltered_options: list[dict] = []
    route_availability: dict[str, bool] = {}
    for route in routes:
        if not isinstance(route, dict) or not isinstance(route.get("model"), str):
            continue
        display = str(route.get("provider") or "")
        key = _provider_key(display, providers)
        model = route["model"]
        if _internal_model(model):
            continue
        option = _model_option(
            key,
            model,
            route.get("available", True),
            configured_context_windows.get(f"{key}:{model}"),
        )
        route_availability[option["id"]] = (
            route_availability.get(option["id"], False) or option["available"]
        )
        if option["available"] or option["id"] == selected:
            unfiltered_options.append(option)
            if not allowed or _picker_matches(key, display, allowed):
                route_options.append(option)
    effective_allowed = allowed
    if not route_options and allowed:
        effective_allowed = set()
        route_options = unfiltered_options

    options: dict[str, dict] = {}
    for option in route_options:
        previous = options.get(option["id"])
        options[option["id"]] = {
            **option,
            "available": option["available"] or bool(previous and previous["available"]),
        }
    for provider, data in providers.items():
        if not isinstance(data, dict):
            continue
        display = str(data.get("name") or data.get("display_name") or provider)
        if effective_allowed and not _picker_matches(str(provider), display, effective_allowed):
            continue
        models = data.get("models", [])
        if not isinstance(models, list):
            continue
        for model_data in models:
            model = model_data.get("id") if isinstance(model_data, dict) else model_data
            if not isinstance(model, str) or not model or _internal_model(model):
                continue
            model_id = f"{provider}:{model}"
            available = route_availability.get(
                model_id, options.get(model_id, {}).get("available", True)
            )
            if not available and model_id != selected:
                continue
            context_window = model_data.get("context_window") if isinstance(model_data, dict) else None
            option = _model_option(str(provider), model, available, context_window)
            options[option["id"]] = option

    preferred_id = "openai-oauth:gpt-6-luna"
    preferred = options.pop(preferred_id, None)
    if preferred is None and route_availability.get(preferred_id) is not False:
        preferred = _model_option(
            "openai-oauth",
            "gpt-6-luna",
            True,
            configured_context_windows.get(preferred_id),
        )
    ordered = [preferred] if preferred else []
    if selected not in options and (preferred is None or selected != preferred["id"]):
        provider, separator, model = selected.partition(":")
        if separator and provider and model and not _internal_model(model):
            selected_option = _model_option(
                provider,
                model,
                route_availability.get(selected, True),
                configured_context_windows.get(selected),
            )
            options[selected_option["id"]] = selected_option
    if selected in options:
        ordered.append(options.pop(selected))
    ordered.extend(options[key] for key in sorted(options))
    payload = {
        "selected_model": selected,
        "default_effort": effort,
        "efforts": ["none", "minimal", "low", "medium", "high", "xhigh", "max"],
        "models": ordered,
        "fetched_at": int(time.time()),
    }
    return payload


def _store_models_snapshot() -> dict:
    payload = _build_models_payload()
    with _models_lock:
        _models_cache.update(payload=payload, expires=time.monotonic() + MODELS_CACHE_SECS)
    return payload


def _refresh_models_in_background() -> None:
    global _models_refreshing
    try:
        _store_models_snapshot()
    except Exception:
        # Keep serving the previous payload; the next stale read retries.
        logger.exception("Background models refresh failed")
    finally:
        with _models_lock:
            _models_refreshing = False


def _start_models_refresh() -> None:
    """Single-flight: at most one background rebuild is ever in flight."""
    global _models_refreshing
    with _models_lock:
        if _models_refreshing:
            return
        _models_refreshing = True
    try:
        threading.Thread(
            target=_refresh_models_in_background, name="models-refresh", daemon=True
        ).start()
    except RuntimeError:
        with _models_lock:
            _models_refreshing = False
        raise


def get_models() -> dict:
    """Serve the cached models; a stale payload refreshes in the background.

    Only a cold cache builds synchronously.
    """
    with _models_lock:
        payload = _models_cache["payload"]
        stale = time.monotonic() >= _models_cache["expires"]
    if payload is None:
        with _models_compute_lock:
            with _models_lock:
                payload = _models_cache["payload"]
            if payload is None:
                payload = _store_models_snapshot()
    elif stale:
        _start_models_refresh()
    return json.loads(json.dumps(payload))


class GatewayError(RuntimeError):
    pass


class GatewayAttachRejected(GatewayError):
    """The gateway closed the socket instead of attaching to the requested session."""


class GatewayBusy(GatewayError):
    """The gateway refused a request because the session agent is mid-turn; retry after a delay."""

    def __init__(self, message: str, retry_after: float):
        super().__init__(message)
        self.retry_after = retry_after


GATEWAY_BUSY_ATTEMPTS = 3
GATEWAY_BUSY_MAX_WAIT_SECS = 2.0
# How long a REST message waits for the gateway to dispatch it before reporting failure.
DISPATCH_TIMEOUT_SECS = 20


SESSION_OPEN_ELSEWHERE_DETAIL = (
    "This session is open on another device. Close it there or reconnect here."
)


class GatewayWebSocket:
    """Small RFC6455 client for the loopback Jcode gateway."""

    def __init__(self, sock: socket.socket):
        self.sock = sock

    @classmethod
    def connect(cls, url: str, timeout: float = 8, token: str | None = None) -> "GatewayWebSocket":
        parsed = urlsplit(url)
        if parsed.scheme != "ws" or not parsed.hostname:
            raise GatewayError("gateway URL must use ws")
        raw = socket.create_connection((parsed.hostname, parsed.port or 80), timeout=timeout)
        try:
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            auth_header = f"Authorization: Bearer {token}\r\n" if token else ""
            request = (
                f"GET {path} HTTP/1.1\r\nHost: {parsed.netloc}\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                f"{auth_header}"
                f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
            )
            raw.sendall(request.encode("ascii"))
            response = bytearray()
            while b"\r\n\r\n" not in response:
                part = raw.recv(1)
                if not part:
                    raise GatewayError("gateway closed during websocket handshake")
                response.extend(part)
                if len(response) > 65536:
                    raise GatewayError("gateway handshake too large")
            lines = response.decode("latin1").split("\r\n")
            if not lines or len(lines[0].split()) < 2 or lines[0].split()[1] != "101":
                raise GatewayError("gateway websocket handshake failed")
            headers = {}
            for line in lines[1:]:
                if ":" in line:
                    name, value = line.split(":", 1)
                    headers[name.lower().strip()] = value.strip()
            expected = base64.b64encode(
                hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
            ).decode("ascii")
            if headers.get("sec-websocket-accept") != expected:
                raise GatewayError("gateway websocket accept mismatch")
            return cls(raw)
        except Exception:
            raw.close()
            raise

    def _read_exact(self, length: int) -> bytes:
        result = bytearray()
        while len(result) < length:
            try:
                part = self.sock.recv(length - len(result))
            except (socket.timeout, TimeoutError):
                # Timeouts keep their own type: callers' deadlines depend on them.
                raise
            except OSError as exc:
                raise GatewayError(f"gateway connection lost: {exc}") from exc
            if not part:
                raise GatewayError("gateway socket closed")
            result.extend(part)
        return bytes(result)

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        size = len(payload)
        if size < 126:
            header = bytes((0x80 | opcode, 0x80 | size))
        elif size <= 65535:
            header = bytes((0x80 | opcode, 0x80 | 126)) + struct.pack("!H", size)
        else:
            header = bytes((0x80 | opcode, 0x80 | 127)) + struct.pack("!Q", size)
        mask = os.urandom(4)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        try:
            self.sock.sendall(header + mask + masked)
        except (socket.timeout, TimeoutError):
            raise
        except OSError as exc:
            raise GatewayError(f"gateway connection lost: {exc}") from exc

    def send_json(self, value: dict) -> None:
        self._send_frame(1, json.dumps(value, separators=(",", ":")).encode("utf-8"))

    def recv_json(self) -> dict:
        fragments: list[bytes] = []
        while True:
            first, second = self._read_exact(2)
            final = bool(first & 0x80)
            opcode = first & 0x0F
            length = second & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            if length > 16 * 1024 * 1024:
                raise GatewayError("gateway frame too large")
            mask = self._read_exact(4) if second & 0x80 else b""
            payload = bytearray(self._read_exact(length))
            if mask:
                for index in range(length):
                    payload[index] ^= mask[index % 4]
            if opcode == 9:
                self._send_frame(10, bytes(payload))
                continue
            if opcode == 10:
                continue
            if opcode == 8:
                raise GatewayError("gateway sent close")
            if opcode == 0:
                if not fragments:
                    raise GatewayError("orphan websocket continuation")
                fragments.append(bytes(payload))
                if not final:
                    continue
                payload = bytearray(b"".join(fragments))
                fragments = []
                opcode = 1
            elif opcode in {1, 2} and not final:
                fragments = [bytes(payload)]
                continue
            elif opcode not in {1, 2}:
                continue
            try:
                value = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise GatewayError("gateway sent invalid JSON") from exc
            if not isinstance(value, dict):
                raise GatewayError("gateway response was not an object")
            return value

    def close(self) -> None:
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


def _gateway_url() -> str:
    configured = settings.gateway_ws or "ws://127.0.0.1:7643/ws"
    parsed = urlsplit(configured)
    if parsed.scheme != "ws" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        configured = "ws://127.0.0.1:7643/ws"
    return configured


def _gateway_token() -> str:
    try:
        with open(settings.token_file, "r", encoding="utf-8") as handle:
            token = handle.read().strip()
    except OSError as exc:
        raise GatewayError("gateway token unavailable") from exc
    if not token:
        raise GatewayError("gateway token unavailable")
    return token


def _gateway_connect(timeout: float = 8) -> GatewayWebSocket:
    # The jcode gateway restarts for a few seconds at a time; retry refused or reset connects.
    deadline = time.monotonic() + 10
    while True:
        try:
            # The token travels in the Authorization header, never in the URL.
            return GatewayWebSocket.connect(_gateway_url(), timeout, token=_gateway_token())
        except (ConnectionRefusedError, ConnectionResetError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.5)


def _gateway_error(event: dict) -> str | None:
    if event.get("type") != "error":
        return None
    return str(event.get("message") or event.get("detail") or "Gateway request failed")


def _gateway_busy(event: dict) -> GatewayBusy | None:
    message = _gateway_error(event) or ""
    retry_after = event.get("retry_after_secs")
    if "while the session is busy" not in message:
        return None
    if isinstance(retry_after, bool) or not isinstance(retry_after, (int, float)):
        return None
    return GatewayBusy(message, float(retry_after))


def _record_token_usage(event: dict) -> None:
    if accounting is None:
        return
    try:
        accounting.record_tokens(int(event.get("input") or 0), int(event.get("output") or 0))
    except Exception:
        logger.warning("could not record gateway token usage", exc_info=True)


def _wait_gateway_done(
    client: GatewayWebSocket,
    request_id: int,
    timeout: float = 8,
    request_type: str | None = None,
) -> dict | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        client.sock.settimeout(max(0.1, deadline - time.monotonic()))
        event = client.recv_json()
        event_type = event.get("type")
        if event_type == "tokens":
            _record_token_usage(event)
        matching_request = event.get("id") == request_id
        if event_type == "error" and event.get("id") in (None, request_id):
            if busy := _gateway_busy(event):
                raise busy
            raise GatewayError(_gateway_error(event) or "Gateway request failed")
        if event_type == "interrupted" and request_type in {"soft_interrupt", "cancel"}:
            return event
        if matching_request:
            if error := _gateway_error(event):
                raise GatewayError(error)
            if event_type in {"model_changed", "reasoning_effort_changed"} and event.get("error"):
                raise GatewayError(str(event["error"]))
            if event_type == "compact_result" and event.get("success") is False:
                raise GatewayError(str(event.get("message") or "Compaction failed"))
            if event_type in {"model_changed", "reasoning_effort_changed", "compact_result"}:
                return event
            if event_type == "done" or (
                request_type in {"soft_interrupt", "cancel"} and event_type == "ack"
            ):
                return event
    raise GatewayError("gateway request timed out")


def _gateway_subscribe(
    client: GatewayWebSocket,
    *,
    working_dir: str = "",
    target_session_id: str | None = None,
    timeout: float = 8,
    takeover: bool = False,
) -> str | None:
    request = {
        "type": "subscribe",
        "id": 1,
        "working_dir": working_dir,
        "allow_session_takeover": False,
        # Keep a running turn alive when this socket closes (crash_on_disconnect is ignored by the gateway).
        "continue_on_disconnect": True,
    }
    if takeover:
        request["allow_session_takeover"] = True
        request["client_has_local_history"] = True
    if target_session_id:
        request["target_session_id"] = target_session_id
    client.send_json(request)
    deadline = time.monotonic() + timeout
    session_id = None
    done = False
    while time.monotonic() < deadline and not done:
        client.sock.settimeout(max(0.1, deadline - time.monotonic()))
        try:
            event = client.recv_json()
        except GatewayError as exc:
            # The gateway silently closes the socket when it refuses the attach.
            if str(exc) == "gateway socket closed":
                raise GatewayAttachRejected("session attach rejected") from exc
            raise
        if event.get("type") == "session":
            session_id = event.get("session_id") or session_id
        if event.get("id") == 1:
            if error := _gateway_error(event):
                raise GatewayError(error)
            done = event.get("type") == "done"
        elif event.get("type") == "error" and event.get("id") is None:
            raise GatewayError(_gateway_error(event) or "Gateway subscribe failed")
    if not done:
        raise GatewayError("gateway subscribe timed out")
    return str(session_id) if session_id else None


def _connect_and_subscribe(working_dir: str, session_id: str, timeout: float = 8) -> GatewayWebSocket:
    """Open a gateway socket attached to session_id.

    If another connection holds the session, retry once on a fresh socket with
    takeover enabled. Raises GatewayError with the friendly detail if both fail.
    """
    client = _gateway_connect(timeout=8)
    try:
        _gateway_subscribe(client, working_dir=working_dir, target_session_id=session_id, timeout=timeout)
        return client
    except GatewayAttachRejected:
        client.close()
    except BaseException:
        client.close()
        raise

    client = _gateway_connect(timeout=8)
    try:
        _gateway_subscribe(
            client,
            working_dir=working_dir,
            target_session_id=session_id,
            timeout=timeout,
            takeover=True,
        )
        return client
    except GatewayAttachRejected as exc:
        client.close()
        raise GatewayError(SESSION_OPEN_ELSEWHERE_DETAIL) from exc
    except BaseException:
        client.close()
        raise


def _gateway_history(client: GatewayWebSocket, timeout: float = 8) -> dict:
    request_id = 1
    client.send_json({"type": "get_history", "id": request_id})
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        client.sock.settimeout(max(0.1, deadline - time.monotonic()))
        event = client.recv_json()
        if event.get("type") == "history" and event.get("id") == request_id:
            return event
        if event.get("type") == "error" and event.get("id") in (None, request_id):
            raise GatewayError(_gateway_error(event) or "Gateway history request failed")
    raise GatewayError("gateway history timed out")


def create_session(working_dir: str = "/home/ubuntu", title: str | None = None) -> dict:
    session_title = (title or "").strip() or "New session"
    client = _gateway_connect()
    try:
        session_id = _gateway_subscribe(client, working_dir=working_dir)
        if not session_id:
            raise GatewayError("gateway did not return a session id")
        if not re.fullmatch(r"session_[A-Za-z0-9_-]+", session_id):
            raise GatewayError("gateway returned an invalid session id")
        client.send_json({"type": "rename_session", "id": 2, "title": session_title})
        _wait_gateway_done(client, 2)
        session_path = os.path.join(SESSIONS_DIR, f"{session_id}.json")
        for _ in range(10):
            if os.path.isfile(session_path):
                break
            time.sleep(0.025)
        if os.path.isdir(SESSIONS_DIR) and not os.path.isfile(session_path):
            initial = {
                "id": session_id,
                "title": session_title,
                "custom_title": session_title,
                "working_dir": working_dir,
                "status": "Active",
                "messages": [],
            }
            try:
                with open(session_path, "x", encoding="utf-8") as handle:
                    json.dump(initial, handle, ensure_ascii=False, separators=(",", ":"))
                    handle.write("\n")
            except FileExistsError:
                pass
        return {"session_id": session_id, "working_dir": working_dir}
    finally:
        client.close()


def _history_is_processing(history: dict | None) -> bool | None:
    if not isinstance(history, dict):
        return None
    activity = history.get("activity")
    if isinstance(activity, dict) and isinstance(activity.get("is_processing"), bool):
        return activity["is_processing"]
    if isinstance(history.get("is_processing"), bool):
        return history["is_processing"]
    # The gateway omits activity when idle and emits a snapshot only while processing.
    return False


def _gateway_action_request(client: GatewayWebSocket, request: dict, timeout: float = 8) -> dict | None:
    # A takeover can leave the agent lock held for a moment; resend with a fresh id after the hint.
    base_id = int(request["id"])
    for attempt in range(GATEWAY_BUSY_ATTEMPTS):
        current = {**request, "id": base_id + attempt}
        client.send_json(current)
        try:
            return _wait_gateway_done(client, current["id"], timeout, request.get("type"))
        except GatewayBusy as exc:
            if attempt == GATEWAY_BUSY_ATTEMPTS - 1:
                raise
            time.sleep(min(max(exc.retry_after, 0.0), GATEWAY_BUSY_MAX_WAIT_SECS))
    raise AssertionError("unreachable")


def _send_message_in_background(
    session_id: str,
    working_dir: str,
    content: str,
    urgent: bool = False,
    images: list[tuple[str, str]] | None = None,
) -> dict:
    dispatched = threading.Event()
    # Set by the caller when it gives up; the worker checks it under send_lock so a late
    # worker can never send after the caller has reported failure.
    cancelled = threading.Event()
    send_lock = threading.Lock()
    result: dict[str, Any] = {}

    def run() -> None:
        client = None
        request_id = 2
        try:
            client = _connect_and_subscribe(working_dir, session_id, timeout=10)
            history = _gateway_history(client, timeout=10)
            processing = _history_is_processing(history)
            kind = "soft_interrupt" if processing else "message"
            request = {"type": kind, "id": request_id, "content": content}
            if kind == "soft_interrupt":
                request["urgent"] = urgent
            if images:
                request["images"] = images
            with send_lock:
                if cancelled.is_set():
                    return
                client.send_json(request)
                result["ok"] = True
                result["action"] = kind
                dispatched.set()
            _wait_gateway_done(client, request_id, timeout=15 * 60, request_type=kind)
        except Exception as exc:
            if dispatched.is_set():
                logger.warning("gateway turn for %s ended with error: %s", session_id, exc)
                result["turn_error"] = str(exc)
            else:
                result["error"] = str(exc)
        finally:
            if not dispatched.is_set():
                dispatched.set()
            if client is not None:
                client.close()

    threading.Thread(target=run, name=f"session-message-{session_id}", daemon=True).start()
    if not dispatched.wait(DISPATCH_TIMEOUT_SECS):
        with send_lock:
            if not dispatched.is_set():
                cancelled.set()
                return {"ok": False, "detail": "Gateway did not dispatch the message in time"}
        # The worker sent while we were timing out; report that send as the outcome.
    if result.get("error"):
        return {"ok": False, "detail": result["error"]}
    return {"ok": True, "delivery": "gateway_background", "detail": result.get("action", "message")}


def _send_handoff(session_id: str, content: str, data: dict) -> dict:
    summary = _session_summary(session_id, data)
    label = content.strip() or summary["title"] or summary["short_name"]
    try:
        result = handoff.start_handoff(session_id, label)
    except Exception as exc:
        return {"ok": False, "detail": str(exc) or type(exc).__name__}
    return {
        "ok": True,
        "delivery": "handoff",
        "detail": str(result.get("thread_url") or "Handoff started"),
        "handoff": {
            "thread_url": str(result.get("thread_url") or ""),
            "thread_name": str(result.get("thread_name") or label),
            "channel_name": str(result.get("channel_name") or ""),
            "guild_name": str(result.get("guild_name") or ""),
        },
    }


def _get_session_dispatch_lock(session_id: str) -> threading.Lock:
    with _dispatch_locks_guard:
        return _session_dispatch_locks.setdefault(session_id, threading.Lock())


def _action_payload_hash(action: dict) -> str:
    payload = {key: value for key, value in action.items() if key != "client_op_id"}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def perform_session_action(session_id: str, action: dict) -> dict:
    with _get_session_dispatch_lock(session_id):
        client_op_id = action.get("client_op_id")
        key = (session_id, client_op_id) if client_op_id is not None else None
        payload_hash = _action_payload_hash(action) if key is not None else None
        if key is not None:
            with _dispatch_locks_guard:
                entry = _op_ledger.get(key)
                if entry is not None:
                    _op_ledger.move_to_end(key)
            if entry is not None:
                if entry["payload_hash"] != payload_hash:
                    return {
                        "ok": False,
                        "conflict": True,
                        "detail": "client_op_id already used with a different payload",
                    }
                return {
                    **entry["response"],
                    "deduplicated": True,
                    "client_op_id": client_op_id,
                }

        result = _perform_session_action_locked(session_id, action)
        if result.get("ok") is True and key is not None:
            response = {**result, "deduplicated": False, "client_op_id": client_op_id}
            with _dispatch_locks_guard:
                _op_ledger[key] = {"payload_hash": payload_hash, "response": response}
                _op_ledger.move_to_end(key)
                while len(_op_ledger) > MAX_OP_LEDGER:
                    _op_ledger.popitem(last=False)
            return response
        return result


def _perform_session_action_locked(session_id: str, action: dict) -> dict:
    if not re.fullmatch(r"session_[A-Za-z0-9_-]+", session_id):
        return {"ok": False, "detail": "Invalid session id"}
    data = _load_session_file(session_id)
    if not data:
        return {"ok": False, "detail": "Session not found"}
    kind = str(action.get("action") or "message")
    content = str(action.get("content") or "")
    working_dir = str(data.get("working_dir") or "/home/ubuntu")
    images = [
        (image["mime_type"], image["data_base64"])
        for image in action.get("images", [])
    ]
    attachment_records = []
    attachment_ids = action.get("attachment_ids", [])
    if attachment_ids:
        if kind not in {"message", "soft_interrupt"}:
            return {"ok": False, "detail": "Attachments are only supported for message actions"}
        # Lazy import avoids the attachments -> sessions module import cycle.
        try:
            from . import attachments
        except ImportError:  # pragma: no cover - supports `cd api` local imports
            import attachments
        content, images, attachment_records = attachments.resolve_message(
            session_id, content, attachment_ids, images
        )

    if kind == "handoff":
        return _send_handoff(session_id, content, data)
    if kind == "message":
        result = _send_message_in_background(
            session_id,
            working_dir,
            content,
            bool(action.get("urgent")),
            images,
        )
        if result.get("ok") is True and attachment_records:
            attachments.mark_sent(session_id, attachment_records)
        return result

    types = {
        "soft_interrupt": "soft_interrupt",
        "cancel": "cancel",
        "set_model": "set_model",
        "set_reasoning_effort": "set_reasoning_effort",
        "compact": "compact",
        "clear": "clear",
        "rename": "rename_session",
    }
    if kind not in types:
        return {"ok": False, "detail": f"Unsupported action: {kind}"}
    if kind == "cancel":
        # Stopping a turn must also stop the goal loop from sending the next step.
        try:
            from . import goals
        except ImportError:  # pragma: no cover - supports `cd api` local imports
            import goals
        goals.pause_for_cancel(session_id)
    client = None
    try:
        client = _connect_and_subscribe(working_dir, session_id)
        request = {"type": types[kind], "id": 2}
        if kind == "soft_interrupt":
            request.update(content=content, urgent=bool(action.get("urgent")))
            if images:
                request["images"] = images
        elif kind == "set_model":
            request["model"] = action.get("model") or ""
        elif kind == "set_reasoning_effort":
            request["effort"] = action.get("effort") or ""
        elif kind == "rename":
            request["title"] = content
        _gateway_action_request(client, request)
    except Exception as exc:
        return {"ok": False, "detail": str(exc)}
    finally:
        if client is not None:
            client.close()
    if attachment_records:
        attachments.mark_sent(session_id, attachment_records)
    return {"ok": True, "delivery": "gateway"}
