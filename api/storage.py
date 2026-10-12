"""Fixture-only SQLite storage foundation for session snapshot+journal imports.

Faithfully mirrors the Rust persistence semantics in
``repos/jcode/crates/jcode-base/src/session/{journal,persistence}.rs``:

- journal entries are ``{"meta": ..., "append_messages": [...], ...}`` JSONL
  lines; every entry fully replaces session meta (including ``None`` values)
  and appends to the four ordered vectors (``apply_journal_meta`` /
  ``apply_journal_entry``);
- strict one-entry-per-line parsing, with glued-line salvage that scans for
  ``{"meta":`` and stream-parses consecutive complete entries
  (``salvage_glued_journal_entries``); unparseable lines are skipped, never
  silently dropped from evidence (quarantined here instead of a ``.corrupt``
  sidecar copy);
- checkpoint-replace: re-importing changed source files replaces the stored
  runtime wholesale; identical sources are a deterministic no-op.

Nothing in the live API imports this module yet: no routes, no cutover, no
live-default writes. Tests drive it through an isolated database via the
``JCODE_SESSION_STORE_DB`` environment override.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
from typing import Any

try:
    from .config import settings
except ImportError:  # pragma: no cover - supports `cd api` local imports
    from config import settings

try:
    from .usage_tokens import prompt_tokens_from_usage
except ImportError:  # pragma: no cover - supports `cd api` local imports
    from usage_tokens import prompt_tokens_from_usage


DEFAULT_DB_ENV = "JCODE_SESSION_STORE_DB"
SESSION_ID_RE = re.compile(r"session_[A-Za-z0-9_-]+")
ENTRY_START = '{"meta":'

# Field order mirrors SessionJournalMeta in journal.rs; apply_journal_meta
# replaces every field unconditionally, so a journal meta carrying nulls
# clears values set by the snapshot or an earlier entry.
META_FIELDS = (
    "parent_id",
    "title",
    "custom_title",
    "updated_at",
    "compaction",
    "provider_session_id",
    "provider_key",
    "model",
    "reasoning_effort",
    "subagent_model",
    "improve_mode",
    "autoreview_enabled",
    "autojudge_enabled",
    "is_canary",
    "testing_build",
    "working_dir",
    "short_name",
    "status",
    "last_pid",
    "last_active_at",
    "is_debug",
    "saved",
    "save_label",
)

VECTOR_KINDS = (
    ("append_messages", "message"),
    ("append_env_snapshots", "env_snapshot"),
    ("append_memory_injections", "memory_injection"),
    ("append_replay_events", "replay_event"),
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
  session_id TEXT PRIMARY KEY,
  source_dir TEXT NOT NULL,
  snapshot_sha256 TEXT,
  journal_sha256 TEXT,
  meta_json TEXT NOT NULL,
  imported_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS runtime (
  session_id TEXT PRIMARY KEY REFERENCES sessions(session_id) ON DELETE CASCADE,
  messages_len INTEGER NOT NULL,
  env_snapshots_len INTEGER NOT NULL,
  memory_injections_len INTEGER NOT NULL,
  replay_events_len INTEGER NOT NULL,
  updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS import_records (
  session_id TEXT NOT NULL,
  source_dir TEXT NOT NULL,
  snapshot_sha256 TEXT,
  journal_sha256 TEXT,
  snapshot_size INTEGER NOT NULL DEFAULT 0,
  journal_size INTEGER NOT NULL DEFAULT 0,
  journal_entries INTEGER NOT NULL DEFAULT 0,
  imported_at REAL NOT NULL,
  PRIMARY KEY (session_id, source_dir)
);
CREATE TABLE IF NOT EXISTS session_events (
  session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('message','env_snapshot','memory_injection','replay_event')),
  revision INTEGER NOT NULL,
  ordinal INTEGER NOT NULL,
  payload_json TEXT NOT NULL,
  raw_line BLOB,
  PRIMARY KEY (session_id, kind, ordinal)
);
CREATE TABLE IF NOT EXISTS session_artifacts (
  session_id TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('snapshot','journal')),
  sha256 TEXT NOT NULL,
  bytes BLOB NOT NULL,
  line_count INTEGER NOT NULL DEFAULT 0,
  captured_at REAL NOT NULL,
  PRIMARY KEY (session_id, kind)
);
CREATE TABLE IF NOT EXISTS derived_messages (
  session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
  ordinal INTEGER NOT NULL,
  revision INTEGER NOT NULL,
  message_id TEXT,
  role TEXT,
  timestamp TEXT,
  input_tokens INTEGER,
  output_tokens INTEGER,
  cache_read INTEGER,
  payload_json TEXT NOT NULL,
  PRIMARY KEY (session_id, ordinal)
);
CREATE TABLE IF NOT EXISTS usage_baseline (
  source TEXT NOT NULL CHECK (source IN ('server','mac')),
  day TEXT NOT NULL,
  provider TEXT NOT NULL,
  input INTEGER NOT NULL DEFAULT 0,
  cache_read INTEGER NOT NULL DEFAULT 0,
  output INTEGER NOT NULL DEFAULT 0,
  turns INTEGER NOT NULL DEFAULT 0,
  source_file TEXT,
  source_sha256 TEXT,
  source_generated_at INTEGER,
  imported_at REAL NOT NULL,
  PRIMARY KEY (source, day, provider)
);
CREATE TABLE IF NOT EXISTS quarantine (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT,
  source_file TEXT NOT NULL,
  line_no INTEGER,
  reason TEXT NOT NULL,
  raw BLOB,
  quarantined_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_session ON session_events(session_id, kind, ordinal);
CREATE INDEX IF NOT EXISTS idx_derived_ordinal ON derived_messages(session_id, ordinal);
CREATE INDEX IF NOT EXISTS idx_baseline_lookup ON usage_baseline(source, day);
"""


def default_db_path() -> str:
    """Isolated override first; the default never touches existing live files."""
    override = os.environ.get(DEFAULT_DB_ENV)
    if override:
        return override
    return os.path.join(
        os.path.dirname(os.path.abspath(settings.sessions_db)), "session-store-v1.sqlite3"
    )


def connect(db_path: str | None = None) -> sqlite3.Connection:
    path = db_path or default_db_path()
    fresh = not os.path.exists(path)
    conn = sqlite3.connect(path, timeout=5)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA foreign_keys=ON")
    if fresh:
        try:  # best-effort tightening; sqlite sidecar files follow the main db
            os.chmod(path, 0o600)
        except OSError:
            pass
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    with conn:
        conn.executescript(_SCHEMA)
    stored_version = conn.execute("PRAGMA user_version").fetchone()[0]
    if stored_version < USAGE_RULE_VERSION:
        _reindex_usage(conn)
        with conn:
            conn.execute(f"PRAGMA user_version = {int(USAGE_RULE_VERSION)}")


def _reindex_usage(conn: sqlite3.Connection) -> None:
    """Recompute stored per-message usage columns from the retained payload_json."""
    rows = conn.execute("SELECT session_id, ordinal, payload_json FROM derived_messages").fetchall()
    updates = []
    for session_id, ordinal, payload in rows:
        try:
            item = json.loads(payload)
        except (TypeError, json.JSONDecodeError):
            continue
        input_tokens, output_tokens, cache_read = _usage_counts(
            item.get("token_usage") if isinstance(item, dict) else None
        )
        updates.append((input_tokens, output_tokens, cache_read, session_id, ordinal))
    if not updates:
        return
    with conn:
        conn.executemany(
            "UPDATE derived_messages SET input_tokens = ?, output_tokens = ?, cache_read = ?"
            " WHERE session_id = ? AND ordinal = ?",
            updates,
        )


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _counter(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


# Bump when the stored input_tokens semantics change; init_db recomputes
# derived_messages from payload_json for databases below this version.
USAGE_RULE_VERSION = 2


def _usage_counts(usage: Any) -> tuple[int | None, int | None, int | None]:
    """Per-message usage. Input is the effective prompt (cache included), so
    cache_read is a subset of it and never additive. Claude's raw input_tokens
    excludes cache, which prompt_tokens_from_usage accounts for."""
    if not isinstance(usage, dict):
        return None, None, None
    input_tokens = prompt_tokens_from_usage(usage) or 0
    return (
        input_tokens,
        _counter(usage.get("output_tokens")),
        min(input_tokens, _counter(usage.get("cache_read_input_tokens"))),
    )


def _parse_entry(obj: Any) -> dict | None:
    """Strict entry shape: object with a meta object and list-typed appends.

    ponytail: payload items are retained raw rather than deeply typed against
    StoredMessage; deep typing belongs to the read-contract/cutover stage.
    """
    if not isinstance(obj, dict) or not isinstance(obj.get("meta"), dict):
        return None
    entry = {"meta": obj["meta"]}
    for key, _kind in VECTOR_KINDS:
        value = obj.get(key, [])
        if not isinstance(value, list):
            return None
        entry[key] = value
    return entry


def _salvage_glued_entries(line: str) -> list[dict]:
    """Recover complete entries from a torn/glued line (Rust salvage logic).

    Serialized entries always begin with ``{"meta":``, so scan for candidate
    starts and stream-parse consecutive complete entries from the first
    position that yields any.
    """
    decoder = json.JSONDecoder()
    search_from = 0
    while True:
        start = line.find(ENTRY_START, search_from)
        if start == -1:
            return []
        parsed: list[dict] = []
        index = start
        while index < len(line):
            while index < len(line) and line[index].isspace():
                index += 1
            if index >= len(line):
                break
            try:
                obj, end = decoder.raw_decode(line, index)
            except json.JSONDecodeError:
                break
            entry = _parse_entry(obj)
            if entry is None:
                break
            parsed.append(entry)
            index = end
        if parsed:
            return parsed
        search_from = start + len(ENTRY_START)


def _snapshot_vectors(snapshot: dict) -> dict[str, list]:
    """Snapshot field names -> normalized lists (journal keys are append_*)."""
    vectors = {}
    for field in ("messages", "env_snapshots", "memory_injections", "replay_events"):
        value = snapshot.get(field, [])
        vectors[field] = value if isinstance(value, list) else []
    return vectors


def _replay(
    snapshot: dict, journal_bytes: bytes, source_file: str, session_id: str, now: float
) -> dict:
    """In-memory replay with exactly the Rust load semantics.

    Returns meta, per-kind events (with deterministic revision/ordinal), the
    derived message rows, quarantine rows, and replay stats. ``revision`` is
    the 1-based journal line number (0 marks snapshot origin); ``ordinal`` is
    the running per-kind index assigned in append order.
    """
    meta = {field: snapshot.get(field) for field in META_FIELDS}
    events: list[tuple[str, int, int, str, bytes | None]] = []
    derived: list[tuple[int, int, dict]] = []
    quarantine: list[tuple[int, str, bytes]] = []
    ordinals = dict.fromkeys(("message", "env_snapshot", "memory_injection", "replay_event"), 0)
    stats = {"journal_entries": 0, "skipped_lines": 0, "salvaged_entries": 0}

    def apply(entry: dict, revision: int, raw_line: bytes | None) -> None:
        nonlocal meta
        meta = {field: entry["meta"].get(field) for field in META_FIELDS}
        for key, kind in VECTOR_KINDS:
            for item in entry[key]:
                ordinal = ordinals[kind]
                events.append(
                    (kind, revision, ordinal, json.dumps(item, sort_keys=True), raw_line)
                )
                if kind == "message" and isinstance(item, dict):
                    input_tokens, output_tokens, cache_read = _usage_counts(
                        item.get("token_usage")
                    )
                    derived.append(
                        (
                            ordinal,
                            revision,
                            item.get("id"),
                            item.get("role"),
                            item.get("timestamp"),
                            input_tokens,
                            output_tokens,
                            cache_read,
                            json.dumps(item, sort_keys=True),
                        )
                    )
                ordinals[kind] += 1
        stats["journal_entries"] += 1

    # Snapshot-origin items are revision 0; journal appends follow in order.
    snapshot_origin = {
        "messages": "message",
        "env_snapshots": "env_snapshot",
        "memory_injections": "memory_injection",
        "replay_events": "replay_event",
    }
    for field, kind in snapshot_origin.items():
        for item in snapshot.get(field, []) if isinstance(snapshot.get(field, []), list) else []:
            events.append((kind, 0, ordinals[kind], json.dumps(item, sort_keys=True), None))
            if kind == "message" and isinstance(item, dict):
                input_tokens, output_tokens, cache_read = _usage_counts(item.get("token_usage"))
                derived.append(
                    (
                        ordinals[kind],
                        0,
                        item.get("id"),
                        item.get("role"),
                        item.get("timestamp"),
                        input_tokens,
                        output_tokens,
                        cache_read,
                        json.dumps(item, sort_keys=True),
                    )
                )
            ordinals[kind] += 1

    for line_no, raw_line in enumerate(journal_bytes.splitlines(), start=1):
        try:
            text = raw_line.decode("utf-8")
        except UnicodeDecodeError:
            quarantine.append((line_no, "invalid utf-8", raw_line))
            stats["skipped_lines"] += 1
            continue
        trimmed = text.strip()
        if not trimmed:
            continue
        entry = None
        try:
            entry = _parse_entry(json.loads(trimmed))
        except json.JSONDecodeError:
            entry = None
        if entry is not None:
            apply(entry, line_no, raw_line)
            continue
        salvaged = _salvage_glued_entries(trimmed)
        for salvage_entry in salvaged:
            apply(salvage_entry, line_no, raw_line)
        stats["skipped_lines"] += 1
        stats["salvaged_entries"] += len(salvaged)
        quarantine.append(
            (
                line_no,
                f"journal parse failed; salvaged {len(salvaged)} glued entries",
                raw_line,
            )
        )

    return {
        "meta": meta,
        "events": events,
        "derived": derived,
        "quarantine": quarantine,
        "stats": stats,
        "snapshot_vectors": _snapshot_vectors(snapshot),
        "now": now,
        "source_file": source_file,
    }


def _persist(
    conn: sqlite3.Connection,
    session_id: str,
    source_dir: str,
    snapshot_bytes: bytes,
    journal_bytes: bytes,
    replayed: dict,
) -> None:
    # Checkpoint-replace: identical sources never reach here; changed sources
    # replace the stored runtime wholesale (artifacts/quarantine have no FK).
    with conn:
        conn.execute("DELETE FROM session_artifacts WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM quarantine WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
        conn.execute(
            "INSERT INTO sessions (session_id, source_dir, snapshot_sha256, journal_sha256,"
            " meta_json, imported_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                session_id,
                source_dir,
                _sha256(snapshot_bytes),
                _sha256(journal_bytes),
                json.dumps(replayed["meta"], sort_keys=True),
                replayed["now"],
            ),
        )
        vectors = replayed["snapshot_vectors"]
        # revision > 0 rows are journal appends; revision 0 is the snapshot base
        journal_appends = {
            kind: sum(1 for event in replayed["events"] if event[0] == kind and event[1] > 0)
            for kind in ("message", "env_snapshot", "memory_injection", "replay_event")
        }
        conn.execute(
            "INSERT INTO runtime (session_id, messages_len, env_snapshots_len,"
            " memory_injections_len, replay_events_len, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                session_id,
                len(vectors["messages"]) + journal_appends["message"],
                len(vectors["env_snapshots"]) + journal_appends["env_snapshot"],
                len(vectors["memory_injections"]) + journal_appends["memory_injection"],
                len(vectors["replay_events"]) + journal_appends["replay_event"],
                replayed["now"],
            ),
        )
        conn.executemany(
            "INSERT INTO session_events (session_id, kind, revision, ordinal, payload_json,"
            " raw_line) VALUES (?, ?, ?, ?, ?, ?)",
            [(session_id, *event) for event in replayed["events"]],
        )
        conn.executemany(
            "INSERT INTO derived_messages (session_id, ordinal, revision, message_id, role,"
            " timestamp, input_tokens, output_tokens, cache_read, payload_json)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(session_id, *row) for row in replayed["derived"]],
        )
        for kind, blob in (("snapshot", snapshot_bytes), ("journal", journal_bytes)):
            conn.execute(
                "INSERT INTO session_artifacts (session_id, kind, sha256, bytes, line_count,"
                " captured_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    kind,
                    _sha256(blob),
                    blob,
                    len(blob.splitlines()),
                    replayed["now"],
                ),
            )
        conn.executemany(
            "INSERT INTO quarantine (session_id, source_file, line_no, reason, raw,"
            " quarantined_at) VALUES (?, ?, ?, ?, ?, ?)",
            [
                (session_id, replayed["source_file"], line_no, reason, raw, replayed["now"])
                for line_no, reason, raw in replayed["quarantine"]
            ],
        )


def import_session(
    conn: sqlite3.Connection,
    sessions_dir: str,
    session_id: str,
    *,
    now: float | None = None,
) -> dict:
    """Import one session's snapshot+journal pair. Deterministic and idempotent.

    Re-importing identical source bytes is a no-op; changed sources replace
    the stored runtime (checkpoint-replace). Raw source bytes are retained as
    evidence in ``session_artifacts`` and corrupt journal lines in
    ``quarantine``.
    """
    if not SESSION_ID_RE.fullmatch(session_id or ""):
        return {"session_id": session_id, "changed": False, "skipped": "invalid session id"}
    sessions_dir = os.path.abspath(sessions_dir)
    snapshot_path = os.path.join(sessions_dir, f"{session_id}.json")
    journal_path = os.path.join(sessions_dir, f"{session_id}.journal.jsonl")
    try:
        with open(snapshot_path, "rb") as handle:
            snapshot_bytes = handle.read()
    except OSError:
        return {"session_id": session_id, "changed": False, "skipped": "no snapshot"}
    try:
        with open(journal_path, "rb") as handle:
            journal_bytes = handle.read()
    except OSError:
        journal_bytes = b""
    snapshot_sha = _sha256(snapshot_bytes)
    journal_sha = _sha256(journal_bytes)

    row = conn.execute(
        "SELECT snapshot_sha256, journal_sha256, snapshot_size, journal_size,"
        " journal_entries FROM import_records WHERE session_id = ? AND source_dir = ?",
        (session_id, sessions_dir),
    ).fetchone()
    if row and row[0] == snapshot_sha and row[1] == journal_sha:
        return {
            "session_id": session_id,
            "changed": False,
            "snapshot_sha256": snapshot_sha,
            "journal_sha256": journal_sha,
            "snapshot_size": row[2],
            "journal_size": row[3],
            "journal_entries": row[4],
        }

    now = time.time() if now is None else now
    try:
        snapshot = json.loads(snapshot_bytes.decode("utf-8"))
        if not isinstance(snapshot, dict):
            raise ValueError("snapshot is not an object")
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        with conn:
            conn.execute(
                "INSERT INTO quarantine (session_id, source_file, line_no, reason, raw,"
                " quarantined_at) VALUES (?, ?, NULL, ?, ?, ?)",
                (session_id, snapshot_path, f"snapshot parse failed: {exc}", snapshot_bytes, now),
            )
        return {"session_id": session_id, "changed": False, "skipped": f"bad snapshot: {exc}"}

    replayed = _replay(snapshot, journal_bytes, journal_path, session_id, now)
    _persist(conn, session_id, sessions_dir, snapshot_bytes, journal_bytes, replayed)
    stats = replayed["stats"]
    with conn:
        conn.execute(
            "INSERT INTO import_records (session_id, source_dir, snapshot_sha256,"
            " journal_sha256, snapshot_size, journal_size, journal_entries, imported_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (session_id, source_dir) DO UPDATE SET snapshot_sha256 = excluded.snapshot_sha256,"
            " journal_sha256 = excluded.journal_sha256, snapshot_size = excluded.snapshot_size,"
            " journal_size = excluded.journal_size, journal_entries = excluded.journal_entries,"
            " imported_at = excluded.imported_at",
            (
                session_id,
                sessions_dir,
                snapshot_sha,
                journal_sha,
                len(snapshot_bytes),
                len(journal_bytes),
                stats["journal_entries"],
                now,
            ),
        )
    return {
        "session_id": session_id,
        "changed": True,
        "snapshot_sha256": snapshot_sha,
        "journal_sha256": journal_sha,
        "snapshot_bytes": len(snapshot_bytes),
        "journal_bytes": len(journal_bytes),
        "journal_entries": stats["journal_entries"],
        "salvaged_entries": stats["salvaged_entries"],
        "skipped_lines": stats["skipped_lines"],
        "quarantined": len(replayed["quarantine"]),
    }


def import_sessions(
    conn: sqlite3.Connection, sessions_dir: str, *, now: float | None = None
) -> list[dict]:
    """Import every session snapshot in a directory (journal files optional)."""
    results = []
    try:
        names = sorted(os.listdir(sessions_dir))
    except OSError:
        return results
    for name in names:
        if not name.endswith(".json") or name.endswith(".journal.jsonl"):
            continue
        results.append(
            import_session(conn, sessions_dir, name[:-5], now=now)
        )
    return results


def get_runtime(conn: sqlite3.Connection, session_id: str) -> dict | None:
    """Current replayed runtime state: meta plus final vector lengths."""
    row = conn.execute(
        "SELECT meta_json, messages_len, env_snapshots_len, memory_injections_len,"
        " replay_events_len FROM runtime JOIN sessions USING (session_id)"
        " WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "meta": json.loads(row[0]),
        "messages_len": row[1],
        "env_snapshots_len": row[2],
        "memory_injections_len": row[3],
        "replay_events_len": row[4],
    }


def check_parity(
    conn: sqlite3.Connection, sessions_dir: str, session_id: str
) -> dict:
    """Compare stored state against a fresh replay of the source files."""
    mismatch: list[str] = []
    snapshot_path = os.path.join(sessions_dir, f"{session_id}.json")
    journal_path = os.path.join(sessions_dir, f"{session_id}.journal.jsonl")
    try:
        with open(snapshot_path, "rb") as handle:
            snapshot_bytes = handle.read()
        snapshot = json.loads(snapshot_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"ok": False, "mismatches": [f"source unreadable: {exc}"]}
    try:
        with open(journal_path, "rb") as handle:
            journal_bytes = handle.read()
    except OSError:
        journal_bytes = b""

    replayed = _replay(snapshot, journal_bytes, journal_path, session_id, 0.0)
    stored = get_runtime(conn, session_id)
    if stored is None:
        return {"ok": False, "mismatches": ["session not stored"]}
    if stored["meta"] != replayed["meta"]:
        mismatch.append("meta differs")
    vectors = replayed["snapshot_vectors"]
    expected_lens = {
        "messages_len": len(vectors["messages"]),
        "env_snapshots_len": len(vectors["env_snapshots"]),
        "memory_injections_len": len(vectors["memory_injections"]),
        "replay_events_len": len(vectors["replay_events"]),
    }
    for kind in ("message", "env_snapshot", "memory_injection", "replay_event"):
        expected_lens[
            {
                "message": "messages_len",
                "env_snapshot": "env_snapshots_len",
                "memory_injection": "memory_injections_len",
                "replay_event": "replay_events_len",
            }[kind]
        ] += sum(1 for event in replayed["events"] if event[0] == kind and event[1] > 0)
    for field, expected in expected_lens.items():
        if stored[field] != expected:
            mismatch.append(f"{field}: stored {stored[field]} != replayed {expected}")

    derived_rows = conn.execute(
        "SELECT ordinal, revision, message_id, role, timestamp, input_tokens,"
        " output_tokens, cache_read, payload_json FROM derived_messages"
        " WHERE session_id = ? ORDER BY ordinal",
        (session_id,),
    ).fetchall()
    expected_rows = [tuple(row) for row in replayed["derived"]]
    if derived_rows != expected_rows:
        mismatch.append(
            f"derived messages differ: stored {len(derived_rows)} != replayed {len(expected_rows)}"
        )
    return {"ok": not mismatch, "mismatches": mismatch}
