from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from api import handoff, sessions


def write_session(directory: Path, session_id: str, **values):
    payload = {
        "status": "Active",
        "working_dir": "/tmp/project",
        "provider_key": "openai",
        "model": "test-model",
        "messages": [],
        **values,
    }
    (directory / f"{session_id}.json").write_text(json.dumps(payload), encoding="utf-8")


def write_snapshot(directory: Path, session_id: str, **values):
    """Session file in the layout jcode writes.

    Summary fields sit either side of the transcript: `id`, `parent_id`, `title`,
    `created_at` and `updated_at` before `messages`, the rest after it. The list
    endpoint reads those two regions instead of parsing the transcript, so
    fixtures that mean to exercise the fast path have to use this layout.
    """
    payload = {
        "id": session_id,
        "parent_id": None,
        "title": None,
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:01Z",
        "messages": [],
        "provider_key": "openai",
        "model": "test-model",
        "reasoning_effort": "high",
        "is_canary": False,
        "working_dir": "/tmp/project",
        "short_name": session_id.split("_", 2)[1] if "_" in session_id else session_id,
        "status": "Active",
        "last_pid": None,
        "last_active_at": "2026-01-01T00:00:01Z",
        "is_debug": False,
        "saved": False,
        "env_snapshots": [],
        **values,
    }
    (directory / f"{session_id}.json").write_text(json.dumps(payload), encoding="utf-8")


def write_session_table(db_path: Path, rows: list[tuple]):
    """`recent_sessions` rows as jcode's session metadata database holds them."""
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute(
            "CREATE TABLE recent_sessions (session_id TEXT, working_dir TEXT, "
            "generated_title TEXT, custom_title TEXT, updated_at_ms INTEGER, "
            "last_active_at_ms INTEGER, saved INTEGER)"
        )
        conn.executemany("INSERT INTO recent_sessions VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
        conn.commit()
    finally:
        conn.close()


def test_last_active_uses_newest_file_timestamp_then_sqlite_fallback():
    data = {
        "last_active_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-03T00:00:00Z",
        "messages": [{"timestamp": "2026-01-04T00:00:00Z"}],
    }
    assert sessions.derive_last_active(data, ("id", "", "", "", 0, 123, 0)) == 1767484800
    assert sessions.derive_last_active({}, ("id", "", "", "", 0, 456, 0)) == 456
    assert sessions._created_at("session_alpha_1700000000000_ab", {}) == 1700000000
    assert sessions.get_session_detail("../outside") is None


def test_load_session_file_merges_journal_metadata_and_deduplicates_messages(tmp_path):
    session_id = "session_journal_1700000000000_ab"
    write_session(
        tmp_path,
        session_id,
        title="Compacted title",
        updated_at="old",
        parent_id=None,
        messages=[{"id": "existing", "role": "user", "content": "base"}],
    )
    journal = tmp_path / f"{session_id}.journal.jsonl"
    journal.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "meta": {
                            "parent_id": "session_parent",
                            "title": "Journal title",
                            "custom_title": "Journal custom title",
                            "updated_at": "fresh",
                        },
                        "append_messages": [
                            {"id": "existing", "role": "user", "content": "duplicate"},
                            {"id": "new", "role": "assistant", "content": "journal"},
                        ],
                    }
                ),
                json.dumps(
                    {
                        "meta": {"title": None, "updated_at": "newest"},
                        "append_messages": [{"id": "newest", "role": "assistant", "content": "latest"}],
                    }
                ),
            ]
        ),
        encoding="utf-8",
    )

    data = sessions._load_session_file(session_id, str(tmp_path))

    assert data["parent_id"] == "session_parent"
    assert data["title"] == "Journal title"
    assert data["custom_title"] == "Journal custom title"
    assert data["updated_at"] == "newest"
    assert [message["id"] for message in data["messages"]] == ["existing", "new", "newest"]


def test_focused_session_staleness_guard_requires_live_nonterminal_file(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    focused = tmp_path / "focused"
    active_id = "session_alpha_1700000000000_ab"
    closed_id = "session_closed_1700000000000_ab"
    write_session(session_dir, active_id)
    write_session(session_dir, closed_id, status="Closed")

    focused.write_text(active_id, encoding="utf-8")
    assert sessions._focused_attachable_session(str(focused), str(session_dir)) == active_id
    focused.write_text(closed_id, encoding="utf-8")
    assert sessions._focused_attachable_session(str(focused), str(session_dir)) is None
    focused.write_text("../../etc/passwd", encoding="utf-8")
    assert sessions._focused_attachable_session(str(focused), str(session_dir)) is None


def test_liveness_is_active_pid_or_proc_scan(tmp_path):
    active_dir = tmp_path / "active"
    active_dir.mkdir()
    proc = tmp_path / "proc"
    proc.mkdir()
    proc_entry = proc / "4321"
    proc_entry.mkdir()
    (proc_entry / "cmdline").write_bytes(b"jcode\0--resume=alpha\0")
    (active_dir / "session_beta_1700000000000_ab").write_text(str(os.getpid()))

    values = [
        {"id": "session_alpha_1700000000000_ab", "short_name": "alpha", "status": "Active"},
        {"id": "session_beta_1700000000000_ab", "short_name": "beta", "status": "Active"},
        {"id": "session_done_1700000000000_ab", "short_name": "done", "status": "Closed"},
    ]
    sessions._scan_session_processes(values, proc_root=str(proc), active_pids_dir=str(active_dir))

    assert values[0]["alive"] is True
    assert values[0]["pid"] == 4321
    assert values[1]["alive"] is True
    assert values[1]["pid"] == os.getpid()
    assert values[2]["alive"] is False


def test_internal_filter_and_cap_keep_true_counts(tmp_path):
    session_dir = tmp_path / "sessions"
    internal_dir = tmp_path / "internal"
    active_dir = tmp_path / "active"
    session_dir.mkdir()
    internal_dir.mkdir()
    active_dir.mkdir()
    for index in range(12):
        session_id = f"session_public{index}_17000000{index:04d}_ab"
        write_session(session_dir, session_id, updated_at=f"2026-01-{index + 1:02d}T00:00:00Z")
    internal_id = "session_internal_1700000000000_ab"
    debug_id = "session_debug_1700000000000_ab"
    parent_id = "session_parent_1700000000000_ab"
    write_session(session_dir, internal_id)
    write_session(session_dir, debug_id, is_debug=True)
    write_session(session_dir, parent_id, parent_id="root")
    for session_id in (internal_id, debug_id, parent_id):
        (active_dir / session_id).write_text(str(os.getpid()), encoding="utf-8")
    (internal_dir / internal_id).write_text(str(os.getpid()), encoding="utf-8")

    result = sessions.get_sessions(
        limit=50,
        sessions_dir=str(session_dir),
        db_path=str(tmp_path / "missing.sqlite3"),
        active_pids_dir=str(active_dir),
        internal_pids_dir=str(internal_dir),
        proc_root=str(tmp_path / "missing-proc"),
    )
    assert result["counts"]["total"] == 12
    assert len(result["sessions"]) == 12
    assert all(not item["is_internal"] for item in result["sessions"])

    with_internal = sessions.get_sessions(
        limit=50,
        include_internal=True,
        sessions_dir=str(session_dir),
        db_path=str(tmp_path / "missing.sqlite3"),
        active_pids_dir=str(active_dir),
        internal_pids_dir=str(internal_dir),
        proc_root=str(tmp_path / "missing-proc"),
    )
    assert with_internal["counts"]["total"] == 15
    assert len(with_internal["sessions"]) == 15
    assert sum(item["is_internal"] for item in with_internal["sessions"]) == 3

    capped = sessions.get_sessions(
        limit=10,
        sessions_dir=str(session_dir),
        db_path=str(tmp_path / "missing.sqlite3"),
        active_pids_dir=str(active_dir),
        internal_pids_dir=str(internal_dir),
        proc_root=str(tmp_path / "missing-proc"),
    )
    assert capped["counts"]["total"] == 12
    assert len(capped["sessions"]) == 10


def test_session_list_includes_parent_and_reasoning_effort(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_parent_1700000000000_ab"
    write_session(
        session_dir,
        session_id,
        parent_id="session_root_1700000000000_ab",
        reasoning_effort="high",
    )

    result = sessions.get_sessions(
        include_internal=True,
        sessions_dir=str(session_dir),
        db_path=str(tmp_path / "missing.sqlite3"),
        proc_root=str(tmp_path / "missing-proc"),
    )

    session = next(item for item in result["sessions"] if item["id"] == session_id)
    assert session["parent_id"] == "session_root_1700000000000_ab"
    assert session["reasoning_effort"] == "high"


def test_session_detail_normalizes_transcript_todos_and_swarm_workers(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    todos_dir = tmp_path / "todos"
    session_dir.mkdir()
    todos_dir.mkdir()
    parent_id = "session_parent_1700000000000_ab"
    child_id = "session_worker_1700000000001_cd"
    write_session(
        session_dir,
        parent_id,
        messages=[
            {
                "id": "internal",
                "role": "system",
                "content": [{"type": "text", "text": "<system-reminder>ignore</system-reminder>"}],
            },
            {
                "id": "user1",
                "role": "user",
                "timestamp": 1700000000,
                "content": [{"type": "text", "text": "<system-reminder>context</system-reminder>\nPlease inspect"}],
                "token_usage": {"input_tokens": 10, "output_tokens": 2},
            },
            {
                "id": "assistant1",
                "role": "assistant",
                "reasoning_trace": [{"type": "reasoning_trace", "text": "Plan"}],
                "content": [
                    {
                        "type": "tool_use",
                        "id": "tool1",
                        "name": "swarm",
                        "input": {"label": "API worker", "intent": "Inspect APIs"},
                    },
                    {"type": "text", "text": "Delegated."},
                ],
                "token_usage": {"input_tokens": 3, "output_tokens": 7},
            },
            {
                "id": "tool-result",
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "tool1",
                        "content": "Spawned new agent: session_worker_1700000000001_cd",
                    }
                ],
            },
            {
                "id": "image-metadata",
                "role": "user",
                "content": "[Attached image associated with the preceding tool result: image.png]",
            },
        ],
    )
    write_session(
        session_dir,
        child_id,
        parent_id=parent_id,
        title="Worker detail",
        messages=[{"id": "child1", "role": "assistant", "content": [{"type": "text", "text": "Finished worker analysis."}]}],
    )
    (todos_dir / f"{parent_id}.json").write_text(
        json.dumps([{"id": "t1", "content": "Review API", "status": "completed", "priority": "high"}]),
        encoding="utf-8",
    )
    (todos_dir / f"{child_id}.json").write_text(
        json.dumps([{"id": "w1", "content": "Inspect routes", "status": "completed"}]),
        encoding="utf-8",
    )
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "TODOS_DIR", str(todos_dir))
    monkeypatch.setattr(sessions, "ACTIVE_PIDS_DIR", str(tmp_path / "active"))

    detail = sessions.get_session_detail(parent_id, proc_root=str(tmp_path / "missing-proc"))

    assert detail["token_totals"] == {"input": 13, "output": 9}
    assert [message["id"] for message in detail["messages"]] == ["user1", "assistant1"]
    assert detail["messages"][0]["content"] == "Please inspect"
    assert detail["messages"][1]["reasoning"] == "Plan"
    tool = detail["messages"][1]["tool_calls"][0]
    assert tool["intent"] == "Inspect APIs"
    assert tool["output"] == "Spawned new agent: session_worker_1700000000001_cd"
    assert tool["spawned_session_id"] == child_id
    assert detail["todos"][0]["status"] == "completed"
    assert len(detail["swarm_workers"]) == 1
    worker = detail["swarm_workers"][0]
    assert worker["id"] == child_id
    assert worker["label"] == "API worker"
    assert worker["todos_completed"] == worker["todos_total"] == 1
    assert worker["output_tail"] == "Finished worker analysis."


def write_meta_fixture(session_dir: Path, todos_dir: Path) -> dict:
    """Parent session with a linked worker, a spawn-only worker and a legacy child."""
    parent_id = "session_parent_1700000000000_ab"
    linked_id = "session_worker_1700000000001_cd"
    spawned_id = "session_spawned_1700000000002_ef"
    legacy_id = "session_legacy_1700000000003_gh"
    unrelated_id = "session_unrelated_1700000000004_ij"
    write_snapshot(
        session_dir,
        parent_id,
        title="Coordinator",
        messages=[
            {
                "id": "assistant1",
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "tool1",
                        "name": "swarm",
                        "input": {"label": "API worker", "intent": "Inspect APIs"},
                    },
                    {
                        "type": "tool_use",
                        "id": "tool2",
                        "name": "swarm",
                        "input": {"label": "Spawn labelless", "intent": "No parent link"},
                    },
                    {"type": "text", "text": "Delegated."},
                ],
                "token_usage": {"input_tokens": 11, "output_tokens": 3},
            },
            {
                "id": "result1",
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "tool1",
                        "content": f"Spawned new agent: {linked_id}",
                    }
                ],
            },
            {
                "id": "result2",
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "tool2",
                        "content": f"Spawned new agent: {spawned_id}",
                    }
                ],
            },
        ],
    )
    write_snapshot(
        session_dir,
        linked_id,
        parent_id=parent_id,
        title="Worker detail",
        messages=[
            {
                "id": "child1",
                "role": "assistant",
                "content": [{"type": "text", "text": "Finished worker analysis."}],
                "token_usage": {"input_tokens": 2, "output_tokens": 5},
            }
        ],
    )
    write_snapshot(session_dir, spawned_id, title="Spawned only")
    # Not written in the canonical snapshot shape, so it can only be found by
    # loading the file (the probe reports "unknown" for it).
    write_session(session_dir, legacy_id, parent_id=parent_id, title="Legacy child", status="Completed")
    write_snapshot(
        session_dir,
        unrelated_id,
        messages=[{"id": "other1", "role": "assistant", "content": "Unrelated transcript"}],
    )
    (todos_dir / f"{parent_id}.json").write_text(
        json.dumps([{"id": "t1", "content": "Review API", "status": "completed", "priority": "high"}]),
        encoding="utf-8",
    )
    (todos_dir / f"{linked_id}.json").write_text(
        json.dumps([{"id": "w1", "content": "Inspect routes", "status": "completed"}]),
        encoding="utf-8",
    )
    return {
        "parent_id": parent_id,
        "linked_id": linked_id,
        "spawned_id": spawned_id,
        "legacy_id": legacy_id,
        "unrelated_id": unrelated_id,
    }


def meta_for(session_dir: Path, todos_dir: Path, session_id: str):
    return sessions.get_session_meta(
        session_id,
        sessions_dir=str(session_dir),
        todos_dir=str(todos_dir),
        proc_root=str(session_dir.parent / "missing-proc"),
    )


def summary_fields() -> tuple[str, ...]:
    return sessions.SESSION_HEAD_KEYS + sessions.SESSION_TAIL_FIELDS + sessions.SESSION_JOURNAL_FIELDS


def assert_probe_matches_full_load(probed: dict | None, loaded: dict):
    assert probed is not None
    for field in summary_fields():
        assert probed.get(field) == loaded.get(field), field


def test_summary_probe_reads_both_regions_and_journal_overrides(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_probe_1700000000000_ab"
    write_snapshot(
        session_dir,
        session_id,
        title="Head title",
        parent_id="session_root_1700000000000_ab",
        status="Running",
        short_name="probe",
        working_dir="/srv/probe",
        provider_key="openai-oauth",
        model="gpt-6-luna",
        is_debug=True,
        saved=True,
    )

    assert_probe_matches_full_load(
        sessions._probe_summary(session_id, str(session_dir)),
        sessions._load_session_file(session_id, str(session_dir)),
    )
    probed = sessions._probe_summary(session_id, str(session_dir))
    assert probed["status"] == "Running"
    assert probed["short_name"] == "probe"
    assert probed["working_dir"] == "/srv/probe"
    assert probed["provider_key"] == "openai-oauth"
    assert probed["model"] == "gpt-6-luna"
    assert probed["is_debug"] is True
    assert probed["saved"] is True
    assert probed["parent_id"] == "session_root_1700000000000_ab"
    assert probed["title"] == "Head title"

    journal = session_dir / f"{session_id}.journal.jsonl"
    journal.write_text(
        "\n".join(
            [
                json.dumps({"meta": {"title": "Journal title", "parent_id": None, "updated_at": "2026-01-02T00:00:00Z"}}),
                json.dumps({"meta": {"title": None, "custom_title": "Renamed", "updated_at": "2026-01-03T00:00:00Z"}}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    assert_probe_matches_full_load(
        sessions._probe_summary(session_id, str(session_dir)),
        sessions._load_session_file(session_id, str(session_dir)),
    )
    probed = sessions._probe_summary(session_id, str(session_dir))
    assert probed["title"] == "Journal title"
    assert probed["custom_title"] == "Renamed"
    assert probed["updated_at"] == "2026-01-03T00:00:00Z"


def test_summary_probe_falls_back_when_a_snapshot_is_not_canonical(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    canonical = "session_canonical_1700000000000_ab"
    write_snapshot(session_dir, canonical)
    assert sessions._probe_summary(canonical, str(session_dir)) is not None

    # Written in another key order (no summary fields before the transcript).
    other_order = "session_ordered_1700000000001_cd"
    write_session(session_dir, other_order)
    assert sessions._probe_summary(other_order, str(session_dir)) is None

    # No `updated_at`: only a full load can say what last_active_at is.
    without_updated = "session_stamped_1700000000002_ef"
    payload = json.loads((session_dir / f"{canonical}.json").read_text(encoding="utf-8"))
    payload["id"] = without_updated
    del payload["updated_at"]
    (session_dir / f"{without_updated}.json").write_text(json.dumps(payload), encoding="utf-8")
    assert sessions._probe_summary(without_updated, str(session_dir)) is None

    # Truncated transcript: the tail no longer holds the metadata block.
    truncated = "session_cut_1700000000003_gh"
    raw = (session_dir / f"{canonical}.json").read_bytes()
    (session_dir / f"{truncated}.json").write_bytes(raw[: len(raw) // 2])
    assert sessions._probe_summary(truncated, str(session_dir)) is None

    # Missing a summary field the fast path has to report.
    without_saved = "session_unsaved_1700000000004_ij"
    payload = json.loads((session_dir / f"{canonical}.json").read_text(encoding="utf-8"))
    payload["id"] = without_saved
    del payload["saved"]
    (session_dir / f"{without_saved}.json").write_text(json.dumps(payload), encoding="utf-8")
    assert sessions._probe_summary(without_saved, str(session_dir)) is None

    assert sessions._probe_summary("session_missing_1700000000005_kl", str(session_dir)) is None


def test_session_list_matches_a_full_load_for_every_reader(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    first = "session_alpha_1700000000000_ab"
    second = "session_beta_1700000001000_cd"
    internal = "session_gamma_1700000002000_ef"
    legacy = "session_legacy_1700000003000_gh"
    write_snapshot(
        session_dir,
        first,
        title="Alpha",
        short_name="alpha",
        status="Active",
        provider_key="openai-oauth",
        model="gpt-6-luna",
        saved=True,
    )
    write_snapshot(session_dir, second, title="Beta notes", working_dir="/srv/beta")
    write_snapshot(session_dir, internal, parent_id=first, title="Worker")
    write_session(session_dir, legacy, title="Legacy", status="Running", saved=True)

    def listed(**kwargs):
        return sessions.get_sessions(
            sessions_dir=str(session_dir),
            db_path=str(tmp_path / "missing.sqlite3"),
            active_pids_dir=str(tmp_path / "active"),
            internal_pids_dir=str(tmp_path / "internal"),
            proc_root=str(tmp_path / "missing-proc"),
            **kwargs,
        )

    variants = [
        {},
        {"include_internal": True},
        {"limit": 1},
        {"limit": 50},
        {"query": "beta"},
        {"query": "legacy"},
        {"query": "gamma", "include_internal": True},
        {"query": "session"},
    ]
    probed = {index: listed(**kwargs) for index, kwargs in enumerate(variants)}
    monkeypatch.setattr(sessions, "_probe_summary", lambda session_id, sessions_dir: None)
    full = {index: listed(**kwargs) for index, kwargs in enumerate(variants)}

    for index, kwargs in enumerate(variants):
        assert probed[index] == full[index], kwargs
    monkeypatch.undo()

    listed_sessions = {session["id"]: session for session in listed(include_internal=True, limit=50)["sessions"]}
    assert listed_sessions[first]["status"] == "Active"
    assert listed_sessions[first]["provider"] == "openai-oauth"
    assert listed_sessions[first]["model"] == "gpt-6-luna"
    assert listed_sessions[first]["short_name"] == "alpha"
    assert listed_sessions[first]["saved"] is True
    assert listed_sessions[internal]["is_internal"] is True
    assert listed_sessions[legacy]["status"] == "Running"  # non-canonical snapshot: full load
    assert listed_sessions[legacy]["saved"] is True


def test_session_list_parses_snapshots_but_never_transcripts(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    canonical = "session_fast_1700000000000_ab"
    journaled = "session_journal_1700000001000_cd"
    legacy = "session_slow_1700000002000_ef"
    transcript = [{"id": f"m{index}", "role": "user", "content": "x" * 200} for index in range(50)]
    write_snapshot(session_dir, canonical, title="Fast", messages=transcript)
    write_snapshot(session_dir, journaled, title="Journaled", messages=transcript)
    (session_dir / f"{journaled}.journal.jsonl").write_text(
        json.dumps({"meta": {"title": "Journaled", "updated_at": "2026-01-02T00:00:00Z"}}) + "\n",
        encoding="utf-8",
    )
    write_session(session_dir, legacy, title="Slow", messages=transcript)

    loaded: list[str] = []
    original = sessions._load_session_file

    def recording_load(session_id, sessions_dir=None):
        loaded.append(session_id)
        return original(session_id, sessions_dir)

    monkeypatch.setattr(sessions, "_load_session_file", recording_load)
    db_path = tmp_path / "sessions.sqlite3"
    write_session_table(
        db_path,
        [
            (canonical, "/tmp/project", "", "", 1767225601000, 1767225601000, 0),
            (journaled, "/tmp/project", "", "", 1767225601000, 1767225601000, 0),
            (legacy, "/tmp/project", "", "", 1767225601000, 1767225601000, 0),
        ],
    )

    for database in (str(db_path), str(tmp_path / "missing.sqlite3")):
        loaded.clear()
        result = sessions.get_sessions(
            sessions_dir=str(session_dir),
            db_path=database,
            active_pids_dir=str(tmp_path / "active"),
            internal_pids_dir=str(tmp_path / "internal"),
            proc_root=str(tmp_path / "missing-proc"),
            limit=50,
        )
        assert len(result["sessions"]) == 3
        # Only the snapshot that is not in the canonical layout is parsed in full
        # (twice on the database-less reader: once for its row, once for its summary).
        assert set(loaded) == {legacy}, (database, loaded)
        assert len(loaded) <= 2, (database, loaded)


def test_session_list_prefers_database_rows_and_stays_fast(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    first = "session_dbtitle_1700000000000_ab"
    second = "session_generated_1700000001000_cd"
    legacy = "session_legacyrow_1700000002000_ef"
    write_snapshot(session_dir, first, title="File title", working_dir="", saved=False)
    write_snapshot(session_dir, second, title="", working_dir="")
    write_session(session_dir, legacy, title="Legacy")
    db_path = tmp_path / "sessions.sqlite3"
    write_session_table(
        db_path,
        [
            (first, "/srv/db", "Generated", "Database title", 1767225601000, 1767225700000, 1),
            (second, "/srv/db", "Generated title", "", 1767225601000, 1767225600000, 0),
            (legacy, "/srv/legacy", "", "", 1767225500000, 1767225500000, 1),
        ],
    )

    def listed(**kwargs):
        return sessions.get_sessions(
            sessions_dir=str(session_dir),
            db_path=str(db_path),
            active_pids_dir=str(tmp_path / "active"),
            internal_pids_dir=str(tmp_path / "internal"),
            proc_root=str(tmp_path / "missing-proc"),
            limit=50,
            **kwargs,
        )

    result = listed()
    by_id = {session["id"]: session for session in result["sessions"]}

    assert set(by_id) == {first, second, legacy}
    assert by_id[first]["title"] == "Database title"      # the row's custom_title wins
    assert by_id[first]["working_dir"] == "/srv/db"       # empty in the snapshot
    assert by_id[first]["saved"] is False                 # the snapshot still says so
    assert by_id[second]["title"] == "Generated title"    # falling back to the row
    assert by_id[legacy]["saved"] is True                 # no `saved` in the file: row

    monkeypatch.setattr(sessions, "_probe_summary", lambda session_id, sessions_dir: None)
    assert listed() == result


def test_session_list_includes_disk_only_sessions_when_database_has_rows(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    database_id = "session_database_1700000000000_ab"
    disk_only_id = "session_diskonly_1700000001000_cd"
    write_snapshot(session_dir, database_id, title="Database session")
    write_snapshot(session_dir, disk_only_id, title="Disk-only session")
    db_path = tmp_path / "sessions.sqlite3"
    write_session_table(
        db_path,
        [(database_id, "/tmp/project", "", "", None, None, False)],
    )

    result = sessions.get_sessions(
        sessions_dir=str(session_dir),
        db_path=str(db_path),
        active_pids_dir=str(tmp_path / "active"),
        internal_pids_dir=str(tmp_path / "internal"),
        proc_root=str(tmp_path / "missing-proc"),
        limit=10,
    )

    listed = {item["id"]: item for item in result["sessions"]}
    assert set(listed) == {database_id, disk_only_id}
    assert listed[disk_only_id]["title"] == "Disk-only session"


def test_session_meta_matches_detail_fields_without_the_transcript(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    todos_dir = tmp_path / "todos"
    session_dir.mkdir()
    todos_dir.mkdir()
    ids = write_meta_fixture(session_dir, todos_dir)
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "TODOS_DIR", str(todos_dir))
    active_dir = tmp_path / "active"
    active_dir.mkdir()
    (active_dir / ids["linked_id"]).write_text(str(os.getpid()), encoding="utf-8")
    monkeypatch.setattr(sessions, "ACTIVE_PIDS_DIR", str(active_dir))

    detail = sessions.get_session_detail(ids["parent_id"], proc_root=str(tmp_path / "missing-proc"))
    meta = meta_for(session_dir, todos_dir, ids["parent_id"])

    assert "messages" not in meta
    assert set(meta) == {"session", "todos", "swarm_workers", "token_totals", "revision", "fetched_at"}
    assert meta["session"] == detail["session"]
    assert meta["todos"] == detail["todos"]
    assert meta["swarm_workers"] == detail["swarm_workers"]
    assert meta["token_totals"] == detail["token_totals"] == {"input": 11, "output": 3}
    assert isinstance(meta["fetched_at"], int) and meta["fetched_at"] > 0
    assert isinstance(meta["revision"], str) and meta["revision"]

    assert {worker["id"] for worker in meta["swarm_workers"]} == {
        ids["linked_id"],
        ids["spawned_id"],
        ids["legacy_id"],
    }
    workers = {worker["id"]: worker for worker in meta["swarm_workers"]}
    assert workers[ids["linked_id"]]["status"] == "Active"
    assert workers[ids["linked_id"]]["alive"] is True
    assert workers[ids["spawned_id"]]["status"] == "stopped"
    assert workers[ids["spawned_id"]]["alive"] is False
    assert workers[ids["legacy_id"]]["status"] == "Completed"
    assert workers[ids["legacy_id"]]["alive"] is False
    assert workers[ids["linked_id"]]["label"] == "API worker"
    assert workers[ids["linked_id"]]["todos_completed"] == workers[ids["linked_id"]]["todos_total"] == 1
    assert workers[ids["linked_id"]]["output_tail"] == "Finished worker analysis."
    assert workers[ids["spawned_id"]]["label"] == "Spawn labelless"
    assert workers[ids["legacy_id"]]["label"] == "Legacy child"
    assert meta["todos"][0]["content"] == "Review API"
    assert ids["unrelated_id"] not in {worker["id"] for worker in meta["swarm_workers"]}


def test_session_meta_reads_only_the_session_and_its_workers(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    todos_dir = tmp_path / "todos"
    session_dir.mkdir()
    todos_dir.mkdir()
    ids = write_meta_fixture(session_dir, todos_dir)
    loaded: list[str] = []
    original = sessions._load_session_file

    def recording_load(session_id, sessions_dir=None):
        loaded.append(session_id)
        return original(session_id, sessions_dir)

    monkeypatch.setattr(sessions, "_load_session_file", recording_load)
    monkeypatch.setattr(sessions, "ACTIVE_PIDS_DIR", str(tmp_path / "active"))

    meta = meta_for(session_dir, todos_dir, ids["parent_id"])

    assert len(meta["swarm_workers"]) == 3
    # The unrelated session only gets its head probed, never its transcript.
    assert set(loaded) == {ids["parent_id"], ids["linked_id"], ids["spawned_id"], ids["legacy_id"]}
    assert ids["unrelated_id"] not in loaded


def test_session_meta_is_none_for_missing_or_invalid_sessions(tmp_path):
    session_dir = tmp_path / "sessions"
    todos_dir = tmp_path / "todos"
    session_dir.mkdir()
    todos_dir.mkdir()

    assert meta_for(session_dir, todos_dir, "session_missing_1700000000000_ab") is None
    assert meta_for(session_dir, todos_dir, "../outside") is None
    assert meta_for(session_dir, todos_dir, "not-a-session") is None


def test_session_meta_revision_is_stable_and_tracks_metadata_changes(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    todos_dir = tmp_path / "todos"
    session_dir.mkdir()
    todos_dir.mkdir()
    ids = write_meta_fixture(session_dir, todos_dir)
    monkeypatch.setattr(sessions, "ACTIVE_PIDS_DIR", str(tmp_path / "active"))

    baseline = meta_for(session_dir, todos_dir, ids["parent_id"])
    repeat = meta_for(session_dir, todos_dir, ids["parent_id"])

    assert baseline["revision"] == repeat["revision"]

    (todos_dir / f"{ids['parent_id']}.json").write_text(
        json.dumps([{"id": "t1", "content": "Review API", "status": "pending"}]),
        encoding="utf-8",
    )
    after_todos = meta_for(session_dir, todos_dir, ids["parent_id"])
    assert after_todos["revision"] != baseline["revision"]

    write_snapshot(
        session_dir,
        "session_late_1700000000005_kl",
        parent_id=ids["parent_id"],
        title="Late worker",
    )
    after_worker = meta_for(session_dir, todos_dir, ids["parent_id"])
    assert len(after_worker["swarm_workers"]) == len(baseline["swarm_workers"]) + 1
    assert after_worker["revision"] not in {baseline["revision"], after_todos["revision"]}

    write_snapshot(session_dir, ids["parent_id"], parent_id=None, title="Renamed")
    assert meta_for(session_dir, todos_dir, ids["parent_id"])["revision"] != after_worker["revision"]


def test_session_meta_revision_tracks_reconciled_status_and_ignores_volatile_process_state(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    todos_dir = tmp_path / "todos"
    session_dir.mkdir()
    todos_dir.mkdir()
    ids = write_meta_fixture(session_dir, todos_dir)

    def first_scan(items, **kwargs):
        for item in items:
            item["pid"] = 4001
            item["alive"] = True

    def second_scan(items, **kwargs):
        for item in items:
            item["pid"] = 9002
            item["alive"] = False

    def third_scan(items, **kwargs):
        for item in items:
            item["pid"] = 9003
            item["alive"] = False

    monkeypatch.setattr(sessions, "_scan_session_processes", first_scan)
    alive = meta_for(session_dir, todos_dir, ids["parent_id"])
    monkeypatch.setattr(sessions, "_scan_session_processes", second_scan)
    resting = meta_for(session_dir, todos_dir, ids["parent_id"])
    monkeypatch.setattr(sessions, "_scan_session_processes", third_scan)
    new_pid = meta_for(session_dir, todos_dir, ids["parent_id"])

    assert alive["session"]["pid"] == 4001 and alive["session"]["alive"] is True
    assert resting["session"]["pid"] == 9002 and resting["session"]["alive"] is False
    assert all(worker["pid"] == 9002 for worker in resting["swarm_workers"])
    assert {worker["status"] for worker in resting["swarm_workers"]} == {"stopped", "Completed"}
    assert alive["revision"] != resting["revision"]
    assert resting["revision"] == new_pid["revision"]


def test_transcription_prefix_is_removed_from_user_text_blocks():
    messages, _, _ = sessions._normalize_transcript(
        [
            {"id": "u1", "role": "user", "content": [{"type": "text", "text": "[transcription]  hello there"}]},
            {"id": "u2", "role": "user", "content": "[transcription] hello again"},
        ]
    )

    assert [message["content"] for message in messages] == ["hello there", "hello again"]


@pytest.mark.parametrize(
    "content",
    [
        "You have 2 incomplete todos. Continue working, or update the todo tool.",
        "[auto] Quality checks passed...",
        "[auto] Re-read the request...",
        "**Background task** Started worker",
        "DM from worker: Please check this result",
        "⚠ File activity: changed api/sessions.py",
    ],
)
def test_synthetic_user_messages_are_marked_machine(content):
    messages, _, _ = sessions._normalize_transcript([{"role": "user", "content": content}])

    assert messages[0]["is_machine"] is True


@pytest.mark.parametrize(
    "prefix",
    [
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
    ],
)
def test_machine_user_prefixes_are_detected(prefix):
    assert sessions._is_machine_user_message(f"{prefix} synthetic context") is True


@pytest.mark.parametrize("display_role", [None, "background_task"])
def test_swarm_await_message_is_marked_machine(display_role):
    raw = {"role": "user", "content": "🐝 **Swarm await finished**\n\nAll members done..."}
    if display_role is not None:
        raw["display_role"] = display_role

    messages, _, _ = sessions._normalize_transcript([raw])

    assert messages[0]["is_machine"] is True
    if display_role is None:
        assert "display_role" not in messages[0]
    else:
        assert messages[0]["display_role"] == "background_task"


@pytest.mark.parametrize(
    ("raw_display_role", "expected_display_role"),
    [(" SYSTEM ", "system"), ("Background_Task", "background_task"), ("assistant", None)],
)
def test_display_role_is_normalized_and_only_machine_roles_are_preserved(raw_display_role, expected_display_role):
    messages, _, _ = sessions._normalize_transcript(
        [{"role": "user", "content": "hello", "display_role": raw_display_role}]
    )

    if expected_display_role is None:
        assert "display_role" not in messages[0]
        assert "is_machine" not in messages[0]
    else:
        assert messages[0]["display_role"] == expected_display_role
        assert messages[0]["is_machine"] is True


def test_quoted_machine_prompt_with_followup_is_not_marked_machine():
    content = (
        "You have 2 incomplete todos. Continue working, or update the todo tool.\n"
        "🐝 **Swarm await finished**...\n\n"
        "this is part of agent working/machine not me"
    )
    messages, _, _ = sessions._normalize_transcript([{"role": "user", "content": content}])

    assert "is_machine" not in messages[0]
    assert "display_role" not in messages[0]


def test_normal_user_message_does_not_gain_machine_fields():
    messages, _, _ = sessions._normalize_transcript([{"role": "user", "content": "hello"}])

    assert "is_machine" not in messages[0]
    assert "display_role" not in messages[0]


def test_batch_spawn_and_failed_tool_results_are_normalized():
    child_id = "session_batch_worker"
    long_command = "x" * 100
    messages, totals, spawned = sessions._normalize_transcript(
        [
            {
                "id": "tools",
                "role": "assistant",
                "content": [
                    {"type": "tool_use", "id": "failed", "name": "bash", "input": {"command": long_command}},
                    {
                        "type": "tool_use",
                        "id": "batch1",
                        "name": "batch",
                        "input": {"tool_calls": [{"tool": "swarm", "input": {"label": "Batch worker"}}]},
                    },
                ],
            },
            {
                "id": "results",
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "failed", "content": "command failed", "is_error": True},
                    {"type": "tool_result", "tool_use_id": "batch1", "content": f"Spawned new agent: {child_id}"},
                ],
            },
        ]
    )

    calls = messages[0]["tool_calls"]
    assert calls[0]["intent"] == long_command[:80]
    assert calls[0]["status"] == "failed"
    assert calls[0]["error"] == "command failed"
    assert calls[1]["spawned_session_id"] == child_id
    assert spawned == {child_id: "Batch worker"}
    assert totals == {"input": 0, "output": 0}


@pytest.mark.parametrize(
    ("model", "label"),
    [
        ("gpt-6-luna", "GPT-6 Luna"),
        ("gpt-5.6-luna", "GPT-5.6 Luna"),
        ("gpt-5.6-pro[web]", "GPT-5.6 Pro (Web)"),
        ("gpt-5.6-sol", "GPT-5.6 Sol"),
        ("gpt-5.6-terra", "GPT-5.6 Terra"),
        ("gpt-6-astra", "GPT-6 Astra"),
        ("gpt-6-sol", "GPT-6 Sol"),
        ("gpt-5.5", "GPT-5.5"),
        ("gpt-reserve", "GPT Reserve"),
        ("codex-auto-review", "Codex Auto Review"),
        ("claude-opus-4-6-thinking", "Claude Opus 4.6 (Thinking)"),
        ("claude-sonnet-4-6", "Claude Sonnet 4.6"),
        ("gemini-3.8-flash-high", "Gemini 3.8 Flash (High)"),
        ("gemini-3.1-pro-low", "Gemini 3.1 Pro (Low)"),
        ("gpt-oss-120b-medium", "GPT-OSS 120B (Medium)"),
        ("deepseek-flash", "DeepSeek Flash"),
        ("deepseek-v4-pro", "DeepSeek V4 Pro"),
        ("glm-5.3", "GLM 5.3"),
        ("glm-5.3-flash", "GLM 5.3 Flash"),
        ("glm-5.3-flashx", "GLM 5.3 FlashX"),
    ],
)
def test_model_label_is_human_readable(model, label):
    assert sessions._model_label(model) == label


def test_batch_spawn_maps_multiple_worker_ids_to_nested_labels_in_order():
    child_ids = ["session_batch_first", "session_batch_second"]
    messages, _, spawned = sessions._normalize_transcript(
        [
            {
                "id": "batch-tools",
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "batch-multi",
                        "name": "batch",
                        "input": {
                            "tool_calls": [
                                {"tool": "swarm", "input": {"label": "First worker"}},
                                {"tool": "bash", "input": {"command": "echo hi"}},
                                {"name": "swarm", "arguments": {"intent": "Second worker"}},
                            ]
                        },
                    }
                ],
            },
            {
                "id": "batch-results",
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "batch-multi",
                        "content": "Spawned new agent: session_batch_first\nSpawned new agent: session_batch_second",
                    }
                ],
            },
        ]
    )

    assert messages[0]["tool_calls"][0]["spawned_session_id"] == child_ids[0]
    assert spawned == {
        child_ids[0]: "First worker",
        child_ids[1]: "Second worker",
    }


def test_batch_spawn_reads_labels_from_flat_swarm_spawn_entries():
    child_ids = ["session_flat_first", "session_flat_second"]
    messages, _, spawned = sessions._normalize_transcript(
        [
            {
                "id": "flat-batch-tools",
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "flat-batch",
                        "name": "batch",
                        "input": {
                            "tool_calls": [
                                {"tool": "swarm", "action": "spawn", "label": "Flat API worker"},
                                {"tool": "swarm", "action": "join", "label": "Not a spawn"},
                                {"tool": "swarm", "action": "spawn", "intent": "Inspect tests"},
                            ]
                        },
                    }
                ],
            },
            {
                "id": "flat-batch-results",
                "role": "user",
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "flat-batch",
                        "content": "Spawned new agent: session_flat_first\nSpawned new agent: session_flat_second",
                    }
                ],
            },
        ]
    )

    assert messages[0]["tool_calls"][0]["spawned_session_id"] == child_ids[0]
    assert spawned == {
        child_ids[0]: "Flat API worker",
        child_ids[1]: "Inspect tests",
    }


def test_session_titles_prefer_custom_title_in_files_and_database_fallback(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_title_1700000000000_ab"
    write_session(session_dir, session_id, title="Generated", custom_title="Custom")

    data = sessions._load_session_file(session_id, str(session_dir))
    assert sessions._session_summary(session_id, data)["title"] == "Custom"
    result = sessions.get_sessions(
        sessions_dir=str(session_dir),
        db_path=str(tmp_path / "missing.sqlite3"),
        active_pids_dir=str(tmp_path / "active"),
        internal_pids_dir=str(tmp_path / "internal"),
        proc_root=str(tmp_path / "missing-proc"),
    )
    assert result["sessions"][0]["title"] == "Custom"


def test_create_session_subscribes_without_takeover_and_renames(tmp_path, monkeypatch):
    from types import SimpleNamespace

    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))

    class FakeGateway:
        def __init__(self):
            self.sock = SimpleNamespace(settimeout=lambda value: None)
            self.sent = []
            self.events = iter(
                [
                    {"type": "session", "session_id": "session_new"},
                    {"type": "done", "id": 1},
                    {"type": "done", "id": 2},
                ]
            )
            self.closed = False

        def send_json(self, value):
            self.sent.append(value)

        def recv_json(self):
            return next(self.events)

        def close(self):
            self.closed = True

    gateway = FakeGateway()
    monkeypatch.setattr(sessions, "_gateway_connect", lambda timeout=8: gateway)

    result = sessions.create_session("/tmp/project", "Session title")

    assert result == {"session_id": "session_new", "working_dir": "/tmp/project"}
    assert gateway.sent[0] == {
        "type": "subscribe",
        "id": 1,
        "working_dir": "/tmp/project",
        "allow_session_takeover": False,
        "continue_on_disconnect": True,
    }
    assert gateway.sent[1] == {"type": "rename_session", "id": 2, "title": "Session title"}
    assert gateway.closed


def test_create_session_rejects_gateway_session_id_before_persisting(tmp_path, monkeypatch):
    class FakeGateway:
        def close(self):
            pass

    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "_gateway_connect", lambda: FakeGateway())
    monkeypatch.setattr(sessions, "_gateway_subscribe", lambda *args, **kwargs: "../../outside")

    with pytest.raises(sessions.GatewayError, match="invalid session id"):
        sessions.create_session("/tmp/project")

    assert list(session_dir.iterdir()) == []


def test_create_session_uses_default_title_and_is_immediately_loadable(tmp_path, monkeypatch):
    from types import SimpleNamespace

    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))

    class FakeGateway:
        def __init__(self):
            self.sock = SimpleNamespace(settimeout=lambda value: None)
            self.sent = []
            self.events = iter(
                [
                    {"type": "session", "session_id": "session_new"},
                    {"type": "done", "id": 1},
                    {"type": "done", "id": 2},
                ]
            )

        def send_json(self, value):
            self.sent.append(value)

        def recv_json(self):
            return next(self.events)

        def close(self):
            pass

    gateway = FakeGateway()
    monkeypatch.setattr(sessions, "_gateway_connect", lambda timeout=8: gateway)

    result = sessions.create_session("/tmp/project")

    assert result == {"session_id": "session_new", "working_dir": "/tmp/project"}
    assert gateway.sent[-1] == {"type": "rename_session", "id": 2, "title": "New session"}
    assert sessions.get_session_detail("session_new")["session"]["title"] == "New session"
    assert json.loads((session_dir / "session_new.json").read_text(encoding="utf-8")) == {
        "id": "session_new",
        "title": "New session",
        "custom_title": "New session",
        "working_dir": "/tmp/project",
        "status": "Active",
        "messages": [],
    }


def test_create_session_waits_briefly_for_daemon_snapshot(tmp_path, monkeypatch):
    from types import SimpleNamespace

    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    session_path = session_dir / "session_new.json"

    class FakeGateway:
        def __init__(self):
            self.sock = SimpleNamespace(settimeout=lambda value: None)
            self.events = iter(
                [
                    {"type": "session", "session_id": "session_new"},
                    {"type": "done", "id": 1},
                    {"type": "done", "id": 2},
                ]
            )

        def send_json(self, value):
            pass

        def recv_json(self):
            return next(self.events)

        def close(self):
            pass

    def write_daemon_snapshot(_):
        session_path.write_text(
            json.dumps({"id": "session_new", "title": "daemon title", "messages": []}),
            encoding="utf-8",
        )

    monkeypatch.setattr(sessions, "_gateway_connect", lambda timeout=8: FakeGateway())
    monkeypatch.setattr(sessions.time, "sleep", write_daemon_snapshot)

    assert sessions.create_session("/tmp/project", "requested title")["session_id"] == "session_new"
    assert json.loads(session_path.read_text(encoding="utf-8"))["title"] == "daemon title"


def test_normalized_session_cache_hits_and_invalidates_for_snapshot_and_journal(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_cache_1700000000000_ab"
    write_snapshot(
        session_dir,
        session_id,
        messages=[{"id": "base", "role": "user", "content": "base message"}],
    )
    monkeypatch.setattr(sessions, "ACTIVE_PIDS_DIR", str(tmp_path / "active"))
    normalize_calls = 0
    normalize = sessions._normalize_transcript

    def recording_normalize(messages, session_id=""):
        nonlocal normalize_calls
        normalize_calls += 1
        return normalize(messages, session_id)

    monkeypatch.setattr(sessions, "_normalize_transcript", recording_normalize)

    sessions.get_session_meta(
        session_id, sessions_dir=str(session_dir), proc_root=str(tmp_path / "missing-proc")
    )
    initial = sessions.get_session_messages(
        session_id, sessions_dir=str(session_dir), proc_root=str(tmp_path / "missing-proc")
    )
    assert normalize_calls == 1
    assert [message["id"] for message in initial["messages"]] == ["base"]

    journal = session_dir / f"{session_id}.journal.jsonl"
    journal.write_text(
        json.dumps({"append_messages": [{"id": "journal", "role": "assistant", "content": "new"}]})
        + "\n",
        encoding="utf-8",
    )
    after_journal = sessions.get_session_meta(
        session_id, sessions_dir=str(session_dir), proc_root=str(tmp_path / "missing-proc")
    )
    page = sessions.get_session_messages(
        session_id, sessions_dir=str(session_dir), proc_root=str(tmp_path / "missing-proc")
    )
    assert normalize_calls == 2
    assert after_journal["token_totals"] == {"input": 0, "output": 0}
    assert [message["id"] for message in page["messages"]] == ["base", "journal"]

    write_snapshot(
        session_dir,
        session_id,
        messages=[
            {"id": "base", "role": "user", "content": "base message"},
            {"id": "snapshot", "role": "assistant", "content": "snapshot update"},
        ],
    )
    detail = sessions.get_session_detail(
        session_id, sessions_dir=str(session_dir), proc_root=str(tmp_path / "missing-proc")
    )
    assert normalize_calls == 3
    assert {message["id"] for message in detail["messages"]} == {"base", "snapshot", "journal"}


def test_load_session_file_retries_when_snapshot_generation_changes_mid_read(tmp_path, monkeypatch):
    session_id = "session_race_1700000000000_ab"
    write_session(tmp_path, session_id, messages=[{"id": "message", "role": "user", "content": "ok"}])
    signatures = iter([(1, 1, 1, 1), (2, 2, 2, 2), (2, 2, 2, 2), (2, 2, 2, 2)])
    monkeypatch.setattr(sessions, "_session_stat_key", lambda *_: next(signatures))
    original_load = json.load
    snapshot_reads = 0

    def count_snapshot_reads(handle):
        nonlocal snapshot_reads
        snapshot_reads += 1
        return original_load(handle)

    monkeypatch.setattr(sessions.json, "load", count_snapshot_reads)

    result = sessions._load_session_file(session_id, str(tmp_path))

    assert snapshot_reads == 2
    assert result["messages"][0]["id"] == "message"


def test_message_falls_back_to_persistent_gateway_delivery(tmp_path, monkeypatch):
    from types import SimpleNamespace

    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_message_1700000000000_ab"
    write_session(session_dir, session_id, working_dir="/tmp/project")
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "_scan_session_processes", lambda values, **kwargs: values[0].update(alive=False))

    class FakeGateway:
        def __init__(self):
            self.sock = SimpleNamespace(settimeout=lambda value: None)
            self.sent = []
            self.events = iter(
                [
                    {"type": "session", "session_id": session_id},
                    {"type": "done", "id": 1},
                    {"type": "history", "id": 1, "activity": {"is_processing": False}},
                    {"type": "done", "id": 2},
                ]
            )

        def send_json(self, value):
            self.sent.append(value)

        def recv_json(self):
            return next(self.events)

        def close(self):
            pass

    gateway = FakeGateway()
    monkeypatch.setattr(sessions, "_gateway_connect", lambda timeout=8: gateway)
    monkeypatch.setattr(sessions.subprocess, "run", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("TUI path must not run")))

    result = sessions.perform_session_action(session_id, {"action": "message", "content": "hello"})

    assert result["ok"] is True
    assert result["delivery"] == "gateway_background"
    assert gateway.sent[1] == {"type": "get_history", "id": 1}
    assert gateway.sent[-1] == {"type": "message", "id": 2, "content": "hello"}
    assert gateway.sent[0]["target_session_id"] == session_id
    assert gateway.sent[0]["allow_session_takeover"] is False
    assert gateway.sent[0]["continue_on_disconnect"] is True


def test_session_message_dispatch_is_serialized_per_session(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from types import SimpleNamespace

    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_serial_1700000000000_ab"
    write_session(session_dir, session_id)
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    first_send_started = Event()
    allow_first_send = Event()
    second_connected = Event()
    gateways = []

    class FakeGateway:
        def __init__(self, index):
            self.index = index
            self.sock = SimpleNamespace(settimeout=lambda value: None)
            self.sent = []
            self.events = iter(
                [
                    {"type": "session", "session_id": session_id},
                    {"type": "done", "id": 1},
                    {"type": "history", "id": 1, "activity": {"is_processing": False}},
                    {"type": "done", "id": 2},
                ]
            )

        def send_json(self, value):
            self.sent.append(value)
            if value.get("type") == "message" and self.index == 0:
                first_send_started.set()
                if not allow_first_send.wait(3):
                    raise TimeoutError("test did not release first gateway send")

        def recv_json(self):
            return next(self.events)

        def close(self):
            pass

    def connect(*args, **kwargs):
        gateway = FakeGateway(len(gateways))
        gateways.append(gateway)
        if gateway.index == 1:
            second_connected.set()
        return gateway

    monkeypatch.setattr(sessions, "_gateway_connect", connect)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(
            sessions.perform_session_action, session_id, {"action": "message", "content": "one"}
        )
        assert first_send_started.wait(2)
        second = pool.submit(
            sessions.perform_session_action, session_id, {"action": "message", "content": "two"}
        )
        assert not second_connected.wait(0.1)
        allow_first_send.set()
        assert first.result(timeout=5)["ok"] is True
        assert second.result(timeout=5)["ok"] is True

    assert len(gateways) == 2
    assert [gateway.sent[-1]["content"] for gateway in gateways] == ["one", "two"]


def test_live_session_message_uses_gateway_background_not_transcript(tmp_path, monkeypatch):
    from types import SimpleNamespace

    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    active_dir = tmp_path / "active"
    active_dir.mkdir()
    session_id = "session_live_1700000000000_ab"
    write_session(session_dir, session_id)
    (active_dir / session_id).write_text(str(os.getpid()), encoding="utf-8")
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "ACTIVE_PIDS_DIR", str(active_dir))

    class FakeGateway:
        def __init__(self):
            self.sock = SimpleNamespace(settimeout=lambda value: None)
            self.sent = []
            self.events = iter(
                [
                    {"type": "session", "session_id": session_id},
                    {"type": "done", "id": 1},
                    {"type": "history", "id": 1, "activity": {"is_processing": False}},
                    {"type": "done", "id": 2},
                ]
            )

        def send_json(self, value):
            self.sent.append(value)

        def recv_json(self):
            return next(self.events)

        def close(self):
            pass

    gateway = FakeGateway()
    monkeypatch.setattr(sessions, "_gateway_connect", lambda timeout=8: gateway)
    monkeypatch.setattr(
        sessions.subprocess,
        "run",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("TUI transcript path must not run")),
    )

    result = sessions.perform_session_action(
        session_id,
        {
            "action": "message",
            "content": "send this",
            "images": [{"mime_type": "image/jpeg", "data_base64": "/9j/"}],
        },
    )

    assert result == {"ok": True, "delivery": "gateway_background", "detail": "message"}
    assert gateway.sent[1] == {"type": "get_history", "id": 1}
    assert gateway.sent[-1] == {
        "type": "message",
        "id": 2,
        "content": "send this",
        "images": [("image/jpeg", "/9j/")],
    }
    assert gateway.sent[0]["target_session_id"] == session_id


def test_processing_session_message_uses_soft_interrupt(tmp_path, monkeypatch):
    from types import SimpleNamespace

    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_busy_1700000000000_ab"
    write_session(session_dir, session_id)
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "_scan_session_processes", lambda values, **kwargs: values[0].update(alive=False))

    class FakeGateway:
        def __init__(self):
            self.sock = SimpleNamespace(settimeout=lambda value: None)
            self.sent = []
            self.events = iter(
                [
                    {"type": "session", "session_id": session_id},
                    {"type": "done", "id": 1},
                    {"type": "history", "id": 1, "activity": {"is_processing": True}},
                    {"type": "ack", "id": 2},
                ]
            )

        def send_json(self, value):
            self.sent.append(value)

        def recv_json(self):
            return next(self.events)

        def close(self):
            pass

    gateway = FakeGateway()
    monkeypatch.setattr(sessions, "_gateway_connect", lambda timeout=8: gateway)

    result = sessions.perform_session_action(
        session_id,
        {
            "action": "message",
            "content": "urgent note",
            "urgent": True,
            "images": [{"mime_type": "image/jpeg", "data_base64": "/9j/"}],
        },
    )

    assert result["ok"] is True
    assert gateway.sent[-1] == {
        "type": "soft_interrupt",
        "id": 2,
        "content": "urgent note",
        "urgent": True,
        "images": [("image/jpeg", "/9j/")],
    }


def test_transcript_messages_include_reported_input_token_usage():
    messages, totals, _ = sessions._normalize_transcript(
        [
            {
                "id": "assistant-with-usage",
                "role": "assistant",
                "content": "Answer",
                "token_usage": {"input_tokens": 1234, "output_tokens": 21},
            },
            {"id": "user-without-usage", "role": "user", "content": "Question"},
        ]
    )

    assert messages[0]["input_tokens"] == 1234
    assert "input_tokens" not in messages[1]
    assert totals == {"input": 1234, "output": 21}


def test_transcript_claude_usage_counts_cached_prompt_in_input_tokens():
    messages, totals, _ = sessions._normalize_transcript(
        [
            {
                "id": "claude-assistant",
                "role": "assistant",
                "content": "Answer",
                "token_usage": {
                    "input_tokens": 5166,
                    "output_tokens": 638,
                    "cache_read_input_tokens": 277230,
                    "cache_creation_input_tokens": 778,
                },
            },
            {
                "id": "openai-assistant",
                "role": "assistant",
                "content": "Answer",
                "token_usage": {"input_tokens": 190781, "output_tokens": 9, "cache_read_input_tokens": 188312},
            },
        ]
    )

    assert messages[0]["input_tokens"] == 283174
    assert messages[1]["input_tokens"] == 190781
    assert totals == {"input": 283174 + 190781, "output": 638 + 9}


def test_handoff_action_posts_label_and_returns_thread_url(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_handoff_1700000000000_ab"
    write_session(session_dir, session_id, short_name="handoff-short")
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    calls = []

    def start_handoff(sid, label):
        calls.append((sid, label))
        return {
            "thread_url": "https://discord.com/channels/g/t",
            "thread_name": "Custom label",
            "channel_name": "handoffs",
            "guild_name": "jcode",
            "already": False,
        }

    monkeypatch.setattr(handoff, "start_handoff", start_handoff)

    result = sessions.perform_session_action(session_id, {"action": "handoff", "content": "Custom label"})

    assert result == {
        "ok": True,
        "delivery": "handoff",
        "detail": "https://discord.com/channels/g/t",
        "handoff": {
            "thread_url": "https://discord.com/channels/g/t",
            "thread_name": "Custom label",
            "channel_name": "handoffs",
            "guild_name": "jcode",
        },
    }
    assert calls == [(session_id, "Custom label")]


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ({"short_name": "otter", "title": "Generated title", "custom_title": "Fix reconnect"}, "Fix reconnect"),
        ({"short_name": "otter", "title": "Generated title"}, "Generated title"),
        ({"short_name": "otter"}, "otter"),
        ({}, "handoff"),
    ],
)
def test_handoff_label_defaults_to_session_title(tmp_path, monkeypatch, values, expected):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_handoff_1700000000000_ab"
    write_session(session_dir, session_id, **values)
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    calls = []
    monkeypatch.setattr(handoff, "start_handoff", lambda sid, label: calls.append(label) or {"thread_url": "u"})

    sessions.perform_session_action(session_id, {"action": "handoff", "content": "  "})

    assert calls == [expected]


def test_handoff_action_reports_handoff_error_detail(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_handoff_1700000000000_ab"
    write_session(session_dir, session_id, short_name="handoff-short")
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))

    def start_handoff(sid, label):
        raise handoff.HandoffError(503, "Discord bot token is not configured")

    monkeypatch.setattr(handoff, "start_handoff", start_handoff)

    result = sessions.perform_session_action(session_id, {"action": "handoff"})

    assert result == {"ok": False, "detail": "Discord bot token is not configured"}


@pytest.mark.parametrize(
    ("action", "expected_request", "completion"),
    [
        (
            {"action": "set_model", "model": "new-model"},
            {"type": "set_model", "id": 2, "model": "new-model"},
            {"type": "model_changed", "id": 2, "model": "new-model"},
        ),
        (
            {"action": "set_reasoning_effort", "effort": "xhigh"},
            {"type": "set_reasoning_effort", "id": 2, "effort": "xhigh"},
            {"type": "reasoning_effort_changed", "id": 2, "effort": "xhigh"},
        ),
        (
            {"action": "rename", "content": "new title"},
            {"type": "rename_session", "id": 2, "title": "new title"},
            {"type": "done", "id": 2},
        ),
    ],
)
def test_session_mutations_leave_snapshot_and_journal_daemon_owned(
    tmp_path, monkeypatch, action, expected_request, completion
):
    from types import SimpleNamespace

    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_change_1700000000000_ab"
    write_session(
        session_dir,
        session_id,
        title="old title",
        model="old-model",
        reasoning_effort="low",
    )
    journal_path = session_dir / f"{session_id}.journal.jsonl"
    journal_path.write_text(
        json.dumps({"append_messages": [{"id": "journal", "role": "user", "content": "preserve"}]})
        + "\n",
        encoding="utf-8",
    )
    snapshot_path = session_dir / f"{session_id}.json"
    snapshot_before = snapshot_path.read_bytes()
    journal_before = journal_path.read_bytes()
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))

    class FakeGateway:
        def __init__(self):
            self.sock = SimpleNamespace(settimeout=lambda value: None)
            self.sent = []
            self.events = iter(
                [
                    {"type": "session", "session_id": session_id},
                    {"type": "done", "id": 1},
                    {"type": "history", "id": 1, "activity": {"is_processing": False}},
                    completion,
                ]
            )

        def send_json(self, value):
            self.sent.append(value)

        def recv_json(self):
            return next(self.events)

        def close(self):
            pass

    gateway = FakeGateway()
    monkeypatch.setattr(sessions, "_gateway_connect", lambda timeout=8: gateway)

    result = sessions.perform_session_action(session_id, action)

    assert result["ok"] is True
    assert gateway.sent[-1] == expected_request
    assert snapshot_path.read_bytes() == snapshot_before
    assert journal_path.read_bytes() == journal_before


@pytest.mark.parametrize(
    ("event", "request_type", "raises", "message"),
    [
        ({"type": "model_changed", "id": 2}, "set_model", False, None),
        ({"type": "reasoning_effort_changed", "id": 2}, "set_reasoning_effort", False, None),
        ({"type": "compact_result", "id": 2, "success": True}, "compact", False, None),
        ({"type": "ack", "id": 2}, "soft_interrupt", False, None),
        ({"type": "ack", "id": 2}, "cancel", False, None),
        ({"type": "interrupted"}, "cancel", False, None),
        ({"type": "model_changed", "id": 2, "error": "unknown model"}, "set_model", True, "unknown model"),
        ({"type": "reasoning_effort_changed", "id": 2, "error": "unsupported effort"}, "set_reasoning_effort", True, "unsupported effort"),
        ({"type": "compact_result", "id": 2, "success": False}, "compact", True, "Compaction failed"),
    ],
)
def test_gateway_action_accepts_protocol_specific_completion_events(event, request_type, raises, message):
    from types import SimpleNamespace

    class FakeGateway:
        def __init__(self):
            self.sock = SimpleNamespace(settimeout=lambda value: None)
            self.events = iter([event])

        def send_json(self, value):
            pass

        def recv_json(self):
            return next(self.events)

    gateway = FakeGateway()
    request = {"type": request_type, "id": 2}

    if raises:
        with pytest.raises(sessions.GatewayError, match=message):
            sessions._gateway_action_request(gateway, request, timeout=0.01)
    else:
        assert sessions._gateway_action_request(gateway, request, timeout=0.01) == event


def list_sessions_for_test(tmp_path, session_dir, **kwargs):
    return sessions.get_sessions(
        sessions_dir=str(session_dir),
        db_path=str(tmp_path / "missing.sqlite3"),
        active_pids_dir=str(tmp_path / "active"),
        internal_pids_dir=str(tmp_path / "internal"),
        proc_root=str(tmp_path / "missing-proc"),
        **kwargs,
    )


def test_session_list_revision_is_stable_and_tracks_field_changes(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    first = "session_alpha_1700000000000_ab"
    second = "session_beta_1700000001000_cd"
    write_session(session_dir, first, title="Alpha", updated_at="2026-01-02T00:00:00Z")
    write_session(session_dir, second, title="Beta", updated_at="2026-01-01T00:00:00Z")

    baseline = list_sessions_for_test(tmp_path, session_dir)
    repeat = list_sessions_for_test(tmp_path, session_dir)

    assert isinstance(baseline["revision"], str) and baseline["revision"]
    assert baseline["revision"] == repeat["revision"]

    write_session(session_dir, first, title="Renamed", updated_at="2026-01-02T00:00:00Z")
    assert list_sessions_for_test(tmp_path, session_dir)["revision"] != baseline["revision"]

    write_session(session_dir, "session_gamma_1700000002000_ef", title="Gamma")
    assert len(list_sessions_for_test(tmp_path, session_dir)["sessions"]) == 3


def test_session_list_revision_ignores_volatile_process_state(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    write_session(session_dir, "session_alpha_1700000000000_ab", title="Alpha")

    def first_scan(items, **kwargs):
        for item in items:
            item["pid"] = 4001
            item["alive"] = True

    def second_scan(items, **kwargs):
        for item in items:
            item["pid"] = 9002
            item["alive"] = False

    monkeypatch.setattr(sessions, "_scan_session_processes", first_scan)
    alive = list_sessions_for_test(tmp_path, session_dir)
    monkeypatch.setattr(sessions, "_scan_session_processes", second_scan)
    resting = list_sessions_for_test(tmp_path, session_dir)

    assert alive["sessions"][0]["pid"] == 4001 and alive["sessions"][0]["alive"] is True
    assert resting["sessions"][0]["pid"] == 9002 and resting["sessions"][0]["alive"] is False
    assert alive["revision"] == resting["revision"]


def test_session_list_query_filters_metadata_only(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    alpha = "session_alpha_1700000000000_ab"
    beta = "session_beta_1700000001000_cd"
    gamma = "session_gamma_1700000002000_ef"
    write_session(session_dir, alpha, title="Deploy pipeline", working_dir="/srv/app")
    write_session(session_dir, beta, title="Brain notes", working_dir="/tmp/other")
    write_session(
        session_dir,
        gamma,
        title="Unrelated",
        working_dir="/tmp/third",
        messages=[{"id": "m1", "role": "user", "content": "secret-deploy-marker"}],
    )

    def listed(query=None):
        result = list_sessions_for_test(tmp_path, session_dir, query=query)
        return [item["id"] for item in result["sessions"]], result

    assert listed("deploy")[0] == [alpha]
    assert listed("DEPLOY")[0] == [alpha]
    assert listed("brain")[0] == [beta]
    assert listed("/tmp/third")[0] == [gamma]
    assert listed("1700000001000_cd")[0] == [beta]
    assert listed("secret-deploy-marker")[0] == []
    assert listed("")[0] == listed("   ")[0] == [alpha, beta, gamma]
    assert listed("deploy")[1]["counts"] == {"total": 1, "alive": 0}


def test_session_list_limit_reaches_thirty_and_clamps_at_fifty(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    for index in range(35):
        write_session(session_dir, f"session_bulk{index:02d}_1700000{index:04d}_ab", title=f"Bulk {index}")

    thirty = list_sessions_for_test(tmp_path, session_dir, limit=30)

    assert len(thirty["sessions"]) == 30
    assert thirty["counts"]["total"] == 35
    assert len(list_sessions_for_test(tmp_path, session_dir)["sessions"]) == 10
    assert len(list_sessions_for_test(tmp_path, session_dir, limit=80)["sessions"]) == 35
    assert thirty["revision"] != list_sessions_for_test(tmp_path, session_dir)["revision"]


def write_transcript(session_dir, session_id, count, usage=None):
    messages = [
        {
            "id": f"m{index:02d}",
            "role": "user" if index % 2 == 0 else "assistant",
            "content": f"message {index}",
            **(usage if index == 0 and usage else {}),
        }
        for index in range(count)
    ]
    write_session(session_dir, session_id, messages=messages)
    return messages


def message_window(tmp_path, session_dir, session_id, **kwargs):
    return sessions.get_session_messages(
        session_id,
        sessions_dir=str(session_dir),
        proc_root=str(tmp_path / "missing-proc"),
        **kwargs,
    )


def test_session_messages_defaults_to_newest_window_chronologically(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_window_1700000000000_ab"
    write_transcript(session_dir, session_id, 30, usage={"token_usage": {"input_tokens": 42, "output_tokens": 7}})

    result = message_window(tmp_path, session_dir, session_id, limit=5)

    assert [message["id"] for message in result["messages"]] == ["m25", "m26", "m27", "m28", "m29"]
    assert result["session"]["id"] == session_id
    assert set(result) == {"session", "messages", "page", "revision", "token_totals", "fetched_at"}
    assert set(result["page"]) == {"next_older", "next_newer"}
    assert result["page"]["next_older"] and result["page"]["next_newer"]
    # Totals describe the whole session, like GET /sessions/{id}, not just the window.
    assert result["token_totals"] == {"input": 42, "output": 7}
    assert result["revision"]


def test_session_messages_default_limit_and_window_revision(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_window_1700000000001_ab"
    write_transcript(session_dir, session_id, 40)

    default = message_window(tmp_path, session_dir, session_id)
    repeat = message_window(tmp_path, session_dir, session_id)

    assert len(default["messages"]) == 25
    assert default["messages"][0]["id"] == "m15"
    assert default["revision"] == repeat["revision"]

    write_transcript(session_dir, session_id, 41)
    assert message_window(tmp_path, session_dir, session_id)["revision"] != default["revision"]


def test_session_messages_before_paginates_without_gaps_or_duplicates(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_pages_1700000000000_ab"
    write_transcript(session_dir, session_id, 30)

    page = message_window(tmp_path, session_dir, session_id, limit=7)
    seen = [message["id"] for message in page["messages"]]
    assert page["page"]["next_older"] is not None

    while page["page"]["next_older"]:
        page = message_window(tmp_path, session_dir, session_id, limit=7, before=page["page"]["next_older"])
        assert 0 < len(page["messages"]) <= 7
        seen = [message["id"] for message in page["messages"]] + seen

    assert seen == [f"m{index:02d}" for index in range(30)]
    assert len(set(seen)) == 30
    assert page["page"]["next_older"] is None


def test_session_messages_after_returns_only_strictly_newer(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_delta_1700000000000_ab"
    write_transcript(session_dir, session_id, 30)

    newest = message_window(tmp_path, session_dir, session_id, limit=5)
    delta_cursor = newest["page"]["next_newer"]

    empty = message_window(tmp_path, session_dir, session_id, after=delta_cursor)
    assert empty["messages"] == []
    assert empty["page"]["next_newer"] == delta_cursor

    write_transcript(session_dir, session_id, 33)
    delta = message_window(tmp_path, session_dir, session_id, after=delta_cursor)

    assert [message["id"] for message in delta["messages"]] == ["m30", "m31", "m32"]
    assert delta["page"]["next_newer"] != delta_cursor
    assert delta["revision"] != newest["revision"]

    single = message_window(tmp_path, session_dir, session_id, limit=1, after=delta_cursor)
    assert [message["id"] for message in single["messages"]] == ["m30"]
    follow_up = message_window(tmp_path, session_dir, session_id, after=single["page"]["next_newer"])
    assert [message["id"] for message in follow_up["messages"]] == ["m31", "m32"]


def test_session_messages_stale_and_invalid_cursors(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_stale_1700000000000_ab"
    write_transcript(session_dir, session_id, 10)
    cursor = message_window(tmp_path, session_dir, session_id, limit=3)["page"]["next_older"]
    unknown_anchor = base64.urlsafe_b64encode(
        json.dumps({"sid": session_id, "anchor": "gone", "rev": "r"}).encode("utf-8")
    ).decode("ascii").rstrip("=")

    with pytest.raises(sessions.StaleCursorError):
        message_window(tmp_path, session_dir, session_id, limit=3, before=unknown_anchor)

    # Compaction/clear rewrites the ids, so the anchor is gone.
    write_session(session_dir, session_id, messages=[{"id": "rewritten", "role": "user", "content": "fresh"}])
    with pytest.raises(sessions.StaleCursorError):
        message_window(tmp_path, session_dir, session_id, before=cursor)

    with pytest.raises(sessions.InvalidCursorError):
        message_window(tmp_path, session_dir, session_id, before=f"{cursor}!")
    with pytest.raises(sessions.InvalidCursorError):
        message_window(tmp_path, session_dir, session_id, before=cursor, after=cursor)
    assert sessions.get_session_messages("session_missing", sessions_dir=str(session_dir)) is None
    assert sessions.get_session_messages("../outside", sessions_dir=str(session_dir)) is None

    other_id = "session_other_1700000000001_cd"
    write_transcript(session_dir, other_id, 10)
    foreign = message_window(tmp_path, session_dir, other_id, limit=3)["page"]["next_older"]
    with pytest.raises(sessions.InvalidCursorError):
        message_window(tmp_path, session_dir, session_id, before=foreign)


def test_session_messages_keeps_tool_call_with_its_result_in_one_page(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_tools_1700000000000_ab"
    write_session(
        session_dir,
        session_id,
        messages=[
            {"id": "u1", "role": "user", "content": "run it"},
            {
                "id": "a1",
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "running"},
                    {"type": "tool_use", "id": "t1", "name": "bash", "input": {"command": "echo hi"}},
                ],
            },
            {
                "id": "u2",
                "role": "user",
                "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "hi"}],
            },
            {"id": "u3", "role": "user", "content": "thanks"},
            {"id": "a2", "role": "assistant", "content": "done"},
        ],
    )

    newest = message_window(tmp_path, session_dir, session_id, limit=2)
    older = message_window(tmp_path, session_dir, session_id, limit=2, before=newest["page"]["next_older"])

    assert [message["id"] for message in newest["messages"]] == ["u3", "a2"]
    assert [message["id"] for message in older["messages"]] == ["u1", "a1"]
    call = older["messages"][1]["tool_calls"][0]
    assert call["name"] == "bash"
    assert call["input"] == '{"command":"echo hi"}'
    assert call["output"] == "hi"
    assert call["status"] == "succeeded"


@pytest.mark.parametrize("reverse_routes", [False, True])
def test_model_picker_normalizes_claude_aliases_without_provider_profile(
    monkeypatch, tmp_path, reverse_routes
):
    from types import SimpleNamespace

    config = tmp_path / "config.toml"
    config.write_text(
        '''[provider]
model_picker_providers = ["claude"]
default_model = "openai-oauth:gpt-6-luna"

[agents]
swarm_effort = "max"
''',
        encoding="utf-8",
    )
    models = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5")
    route_order = (
        (("Anthropic", "anthropic-api", False), ("Claude", "claude-oauth", True))
        if reverse_routes
        else (("Claude", "claude-oauth", True), ("Anthropic", "anthropic-api", False))
    )
    routes = [
        {"provider": provider, "model": model, "method": method, "available": available}
        for model in models
        for provider, method, available in route_order
    ]
    monkeypatch.setattr(sessions, "CONFIG_PATH", str(config))
    monkeypatch.setattr(sessions, "settings", SimpleNamespace(jcode_bin="jcode", runtime_dir="/tmp"))
    monkeypatch.setattr(sessions, "_models_cache", {"expires": 0.0, "payload": None})
    monkeypatch.setattr(
        sessions.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0, stdout=json.dumps({"routes": routes}), stderr=""
        ),
    )

    result = sessions.get_models()

    assert sessions._provider_key("Anthropic", {}) == "claude"
    assert sessions._provider_key("claude", {}) == "claude"
    claude = [option for option in result["models"] if option["provider"] == "claude"]
    assert {option["model"] for option in claude} == set(models)
    assert len(claude) == len(models)
    assert all(option["available"] for option in claude)
    assert all(option["provider_label"] == "Claude" for option in claude)
    assert {option["context_window"] for option in claude} == {1_000_000}
    assert result["selected_model"] == "openai-oauth:gpt-6-luna"
    assert result["default_effort"] == "max"


@pytest.mark.parametrize("reverse_routes", [False, True])
def test_selected_claude_model_availability_is_or_across_alias_routes(
    monkeypatch, tmp_path, reverse_routes
):
    from types import SimpleNamespace

    config = tmp_path / "config.toml"
    config.write_text(
        '''[provider]
model_picker_providers = ["claude"]
default_model = "claude:claude-opus-5-5"
''',
        encoding="utf-8",
    )
    routes = [
        {"provider": provider, "model": "claude-opus-5-5", "available": available}
        for provider, available in (
            (("Anthropic", False), ("Claude", True))
            if reverse_routes
            else (("Claude", True), ("Anthropic", False))
        )
    ]
    monkeypatch.setattr(sessions, "CONFIG_PATH", str(config))
    monkeypatch.setattr(sessions, "settings", SimpleNamespace(jcode_bin="jcode", runtime_dir="/tmp"))
    monkeypatch.setattr(sessions, "_models_cache", {"expires": 0.0, "payload": None})
    monkeypatch.setattr(
        sessions.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0, stdout=json.dumps({"routes": routes}), stderr=""
        ),
    )

    result = sessions.get_models()
    selected = next(option for option in result["models"] if option["id"] == result["selected_model"])

    assert selected["provider"] == "claude"
    assert selected["available"] is True


class _FakeClock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def _patch_gateway_connect(monkeypatch, outcomes):
    clock = _FakeClock()
    attempts = []

    def fake_connect(url, timeout, token=None):
        attempts.append(url)
        outcome = outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(sessions, "_gateway_url", lambda: "ws://127.0.0.1:7643/ws")
    monkeypatch.setattr(sessions, "_gateway_token", lambda: "tok")
    monkeypatch.setattr(sessions.GatewayWebSocket, "connect", staticmethod(fake_connect))
    monkeypatch.setattr(sessions.time, "monotonic", clock.monotonic)
    monkeypatch.setattr(sessions.time, "sleep", clock.sleep)
    return clock, attempts


def test_gateway_connect_retries_while_jcode_server_restarts(monkeypatch):
    gateway = object()
    clock, attempts = _patch_gateway_connect(
        monkeypatch,
        [ConnectionRefusedError(), ConnectionRefusedError(), gateway],
    )

    assert sessions._gateway_connect(timeout=3) is gateway
    assert len(attempts) == 3
    assert clock.now == 1000.0 + 1.0


def test_gateway_connect_gives_up_after_deadline(monkeypatch):
    clock, attempts = _patch_gateway_connect(
        monkeypatch,
        [ConnectionRefusedError() for _ in range(100)],
    )

    with pytest.raises(ConnectionRefusedError):
        sessions._gateway_connect()
    assert clock.now == 1000.0 + 10.0
    assert len(attempts) == 21


def test_gateway_connect_does_not_retry_other_errors(monkeypatch):
    clock, attempts = _patch_gateway_connect(monkeypatch, [OSError("x")])

    with pytest.raises(OSError, match="x"):
        sessions._gateway_connect()
    assert len(attempts) == 1
    assert clock.now == 1000.0


@pytest.mark.parametrize(
    ("provider", "model", "expected"),
    [
        ("antigravity-cliproxy", "gemini-3.8-flash-high", 1_048_576),
        ("claude", "claude-sonnet-4-6", 1_000_000),
        ("claude", "claude-opus-4-8", 1_000_000),
        ("claude", "claude-opus-4-7", 1_000_000),
        ("claude", "claude-sonnet-4-6[1m]", 1_000_000),
        ("claude", "claude-opus-5-5", 1_000_000),
        ("claude", "claude-fable-5", 1_000_000),
        ("claude", "claude-sonnet-4-5-20250929", 200_000),
        ("claude", "claude-opus-4-5-20251101", 200_000),
        ("claude", "claude-opus-4-20250514", 200_000),
        ("claude", "claude-haiku-4-5-20251001", 200_000),
        ("antigravity-cliproxy", "claude-opus-4-6-thinking", 200_000),
        ("antigravity-cliproxy", "claude-sonnet-4-6", 200_000),
        ("openai-oauth", "gpt-6-luna", 1_050_000),
        ("openai-oauth", "gpt-5.5", 400_000),
        ("deepseek", "deepseek-chat", None),
    ],
)
def test_default_context_window_by_family(provider, model, expected):
    assert sessions._default_context_window(provider, model) == expected


def test_model_option_omits_context_window_when_no_rule_matches(monkeypatch):
    monkeypatch.setattr(sessions, "MODEL_CONTEXT_WINDOWS", {})
    option = sessions._model_option("deepseek", "deepseek-chat")

    assert "context_window" not in option
    assert "context_window_source" not in option


def test_model_option_default_sets_source_default(monkeypatch):
    monkeypatch.setattr(sessions, "MODEL_CONTEXT_WINDOWS", {})
    option = sessions._model_option("claude", "claude-sonnet-4-5-20250929")

    assert option["context_window"] == 200_000
    assert option["context_window_source"] == "default"


def test_claude_46_plus_context_window_is_1m_and_45_stays_200k(monkeypatch):
    monkeypatch.setattr(sessions, "MODEL_CONTEXT_WINDOWS", {})

    windows = {
        model: sessions._model_option("claude", model)["context_window"]
        for model in ("claude-opus-4-8", "claude-sonnet-4-6", "claude-sonnet-4-5-20250929", "claude-opus-5-5")
    }

    assert windows == {
        "claude-opus-4-8": 1_000_000,
        "claude-sonnet-4-6": 1_000_000,
        "claude-sonnet-4-5-20250929": 200_000,
        "claude-opus-5-5": 1_000_000,
    }


def test_model_option_configured_value_beats_default(monkeypatch):
    monkeypatch.setattr(sessions, "MODEL_CONTEXT_WINDOWS", {"claude:claude-sonnet-4-6": 999_000})
    option = sessions._model_option("claude", "claude-sonnet-4-6", context_window=123_456)

    assert option["context_window"] == 123_456
    assert option["context_window_source"] == "configured"


def test_model_option_invalid_configured_value_is_ignored(monkeypatch):
    monkeypatch.setattr(sessions, "MODEL_CONTEXT_WINDOWS", {})
    option = sessions._model_option("claude", "claude-sonnet-4-5-20250929", context_window=0)

    assert option["context_window"] == 200_000
    assert option["context_window_source"] == "default"


def test_model_context_windows_beats_default(monkeypatch):
    monkeypatch.setattr(
        sessions, "MODEL_CONTEXT_WINDOWS", {"claude:claude-sonnet-4-6": 500_000}
    )
    option = sessions._model_option("claude", "claude-sonnet-4-6")

    assert option["context_window"] == 500_000
    assert option["context_window_source"] == "configured"


class _AttachGateway:
    """Fake gateway for attach tests. Items in `events` that are exceptions are raised by recv_json."""

    def __init__(self, events):
        from types import SimpleNamespace

        self.sock = SimpleNamespace(settimeout=lambda value: None)
        self.sent = []
        self.closed = False
        self.events = iter(events)

    def send_json(self, value):
        self.sent.append(value)

    def recv_json(self):
        event = next(self.events)
        if isinstance(event, BaseException):
            raise event
        return event

    def close(self):
        self.closed = True


def test_message_retries_attach_with_takeover_when_gateway_rejects(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_takeover_1700000000000_ab"
    write_session(session_dir, session_id, working_dir="/tmp/project")
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "_scan_session_processes", lambda values, **kwargs: values[0].update(alive=False))

    rejected = _AttachGateway([sessions.GatewayError("gateway socket closed")])
    accepted = _AttachGateway(
        [
            {"type": "session", "session_id": session_id},
            {"type": "done", "id": 1},
            {"type": "history", "id": 1, "activity": {"is_processing": False}},
            {"type": "done", "id": 2},
        ]
    )
    gateways = [rejected, accepted]
    monkeypatch.setattr(sessions, "_gateway_connect", lambda timeout=8: gateways.pop(0))

    result = sessions.perform_session_action(session_id, {"action": "message", "content": "hello"})

    assert result == {"ok": True, "delivery": "gateway_background", "detail": "message"}
    assert rejected.closed is True
    assert rejected.sent[0]["allow_session_takeover"] is False
    assert accepted.sent[0]["allow_session_takeover"] is True
    assert accepted.sent[0]["client_has_local_history"] is True
    assert accepted.sent[0]["target_session_id"] == session_id
    assert accepted.sent[-1] == {"type": "message", "id": 2, "content": "hello"}
    assert accepted.closed is True


def test_message_reports_friendly_detail_when_takeover_also_rejected(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_busy_takeover_1700000000000_ab"
    write_session(session_dir, session_id)
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "_scan_session_processes", lambda values, **kwargs: values[0].update(alive=False))

    created = [
        _AttachGateway([sessions.GatewayError("gateway socket closed")]),
        _AttachGateway([sessions.GatewayError("gateway socket closed")]),
    ]
    connects = []

    def connect(timeout=8):
        connects.append(timeout)
        return created[len(connects) - 1]

    monkeypatch.setattr(sessions, "_gateway_connect", connect)

    result = sessions.perform_session_action(session_id, {"action": "message", "content": "hello"})

    assert result == {
        "ok": False,
        "detail": "This session is open on another device. Close it there or reconnect here.",
    }
    assert len(connects) == 2
    assert all(gateway.closed for gateway in created)


def test_subscribe_payload_is_unchanged_by_default_and_takeover_adds_flags():
    default = _AttachGateway(
        [{"type": "session", "session_id": "session_x"}, {"type": "done", "id": 1}]
    )
    sessions._gateway_subscribe(default, working_dir="/tmp/project", target_session_id="session_x")

    assert default.sent[0] == {
        "type": "subscribe",
        "id": 1,
        "working_dir": "/tmp/project",
        "allow_session_takeover": False,
        "continue_on_disconnect": True,
        "target_session_id": "session_x",
    }

    takeover = _AttachGateway(
        [{"type": "session", "session_id": "session_x"}, {"type": "done", "id": 1}]
    )
    sessions._gateway_subscribe(
        takeover, working_dir="/tmp/project", target_session_id="session_x", takeover=True
    )

    request = takeover.sent[0]
    assert request["allow_session_takeover"] is True
    assert request["client_has_local_history"] is True
    assert "client_instance_id" not in request


def test_subscribe_raises_attach_rejected_when_socket_closes_before_done():
    gateway = _AttachGateway([sessions.GatewayError("gateway socket closed")])

    with pytest.raises(sessions.GatewayAttachRejected, match="session attach rejected"):
        sessions._gateway_subscribe(gateway, target_session_id="session_x")


_BUSY_MESSAGE = (
    "Cannot handle rename_session while the session is busy. Try again after the current turn finishes."
)


def test_action_retries_busy_error_with_new_request_id(monkeypatch):
    sleeps = []
    monkeypatch.setattr(sessions.time, "sleep", lambda seconds: sleeps.append(seconds))
    gateway = _AttachGateway(
        [
            {"type": "error", "id": 2, "message": _BUSY_MESSAGE, "retry_after_secs": 1},
            {"type": "done", "id": 3},
        ]
    )

    result = sessions._gateway_action_request(gateway, {"type": "rename_session", "id": 2, "title": "x"}, timeout=0.5)

    assert result == {"type": "done", "id": 3}
    assert [request["id"] for request in gateway.sent] == [2, 3]
    assert gateway.sent[1] == {"type": "rename_session", "id": 3, "title": "x"}
    assert sleeps == [1.0]


def test_action_reports_busy_message_after_three_busy_attempts(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_busy_three_1700000000000_ab"
    write_session(session_dir, session_id)
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "_scan_session_processes", lambda values, **kwargs: values[0].update(alive=False))
    monkeypatch.setattr(sessions.time, "sleep", lambda seconds: None)
    busy = {"type": "error", "id": 2, "message": _BUSY_MESSAGE, "retry_after_secs": 1}
    busy_retry = [{"type": "error", "id": i, "message": _BUSY_MESSAGE, "retry_after_secs": 1} for i in (3, 4)]
    gateway = _AttachGateway(
        [
            {"type": "session", "session_id": session_id},
            {"type": "done", "id": 1},
            busy,
            *busy_retry,
        ]
    )
    monkeypatch.setattr(sessions, "_connect_and_subscribe", lambda *args, **kwargs: gateway)

    result = sessions.perform_session_action(session_id, {"action": "rename", "content": "New title"})

    assert result == {"ok": False, "detail": _BUSY_MESSAGE}
    assert [request["id"] for request in gateway.sent if request.get("type") == "rename_session"] == [2, 3, 4]
    assert gateway.closed is True


def test_action_does_not_retry_error_without_retry_after(monkeypatch):
    sleeps = []
    monkeypatch.setattr(sessions.time, "sleep", lambda seconds: sleeps.append(seconds))
    gateway = _AttachGateway([{"type": "error", "id": 2, "message": _BUSY_MESSAGE}])

    with pytest.raises(sessions.GatewayError, match="while the session is busy") as excinfo:
        sessions._gateway_action_request(gateway, {"type": "rename_session", "id": 2, "title": "x"}, timeout=0.5)

    assert not isinstance(excinfo.value, sessions.GatewayBusy)
    assert [request["id"] for request in gateway.sent] == [2]
    assert sleeps == []


PROVIDER_CONFIG = """
[providers.antigravity-cliproxy]

[[providers.antigravity-cliproxy.models]]
id = "claude-sonnet-4-6"

[[providers.antigravity-cliproxy.models]]
id = "gemini-3.8-flash-high"

[providers.openai-oauth]

[[providers.openai-oauth.models]]
id = "gpt-6-luna"

[providers.zai]

[[providers.zai.models]]
id = "glm-5.3"
"""


@pytest.fixture
def provider_config(tmp_path, monkeypatch):
    config = tmp_path / "config.toml"
    config.write_text(PROVIDER_CONFIG, encoding="utf-8")
    monkeypatch.setattr(sessions, "CONFIG_PATH", str(config))
    sessions._provider_profile_cache.clear()
    yield config
    sessions._provider_profile_cache.clear()


@pytest.mark.parametrize(
    ("recorded", "model", "provider", "label"),
    [
        # Gemini routed through antigravity is recorded under the wrong key.
        ("claude", "gemini-3.8-flash-high", "antigravity-cliproxy", "Antigravity"),
        ("openai", "gemini-3.8-flash-high", "antigravity-cliproxy", "Antigravity"),
        # A real Claude session stays Claude even though antigravity lists the model.
        ("claude-oauth", "claude-sonnet-4-6", "claude-oauth", "Claude"),
        ("claude-oauth", "claude-opus-5-5", "claude-oauth", "Claude"),
        # Nothing better is known about this model, so the record is kept.
        ("zai", "unknown-model", "zai", "Z.AI"),
        ("", "", "", ""),
    ],
)
def test_session_provider_is_corrected_only_when_recorded_key_does_not_fit(
    provider_config, recorded, model, provider, label
):
    assert sessions._resolve_session_provider(recorded, model) == (provider, label)


def test_session_provider_keeps_recorded_key_when_config_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "CONFIG_PATH", str(tmp_path / "missing.toml"))
    sessions._provider_profile_cache.clear()

    assert sessions._resolve_session_provider("claude", "gemini-3.8-flash-high") == ("claude", "Claude")


def test_session_provider_profiles_reload_when_config_changes(provider_config):
    assert sessions._resolve_session_provider("claude", "gemini-3.8-flash-high")[0] == "antigravity-cliproxy"

    provider_config.write_text(PROVIDER_CONFIG.replace("gemini-3.8-flash-high", "other-model"), encoding="utf-8")
    stat = provider_config.stat()
    os.utime(provider_config, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))

    assert sessions._resolve_session_provider("claude", "gemini-3.8-flash-high") == ("claude", "Claude")


def test_session_list_reports_the_provider_a_gemini_session_used(tmp_path, provider_config):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_gemini_1700000000000_ab"
    write_snapshot(session_dir, session_id, provider_key="claude", model="gemini-3.8-flash-high")

    result = sessions.get_sessions(
        include_internal=True,
        sessions_dir=str(session_dir),
        db_path=str(tmp_path / "missing.sqlite3"),
        proc_root=str(tmp_path / "missing-proc"),
    )

    session = next(item for item in result["sessions"] if item["id"] == session_id)
    assert session["provider"] == "antigravity-cliproxy"
    assert session["provider_label"] == "Antigravity"
    assert session["model"] == "gemini-3.8-flash-high"


def _list_sessions(tmp_path, session_dir):
    return sessions.get_sessions(
        limit=50,
        sessions_dir=str(session_dir),
        db_path=str(tmp_path / "meta.sqlite3"),
        active_pids_dir=str(tmp_path / "active"),
        internal_pids_dir=str(tmp_path / "internal"),
        proc_root=str(tmp_path / "missing-proc"),
    )


def test_session_summary_cache_reprobes_only_when_snapshot_or_journal_changes(tmp_path, monkeypatch):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_cache_1700000000000_ab"
    write_snapshot(session_dir, session_id, title="First")
    # A metadata row keeps the listing off the directory-probe fallback in _read_rows.
    write_session_table(tmp_path / "meta.sqlite3", [(session_id, "", "", "", None, None, False)])
    probed = []
    original_probe = sessions._probe_summary

    def counting_probe(sid, directory):
        probed.append(sid)
        return original_probe(sid, directory)

    monkeypatch.setattr(sessions, "_probe_summary", counting_probe)
    sessions._SESSION_SUMMARY_CACHE.clear()

    first = _list_sessions(tmp_path, session_dir)
    again = _list_sessions(tmp_path, session_dir)
    assert len(probed) == 1
    assert first["sessions"] == again["sessions"]
    assert again["sessions"][0]["title"] == "First"

    # Rewriting the snapshot changes its size and mtime, so the summary is recomputed.
    write_snapshot(session_dir, session_id, title="Second title that is longer")
    changed = _list_sessions(tmp_path, session_dir)
    assert len(probed) == 2
    assert changed["sessions"][0]["title"] == "Second title that is longer"

    # A journal appearing next to the snapshot also invalidates the cached summary.
    journal = session_dir / f"{session_id}.journal.jsonl"
    journal.write_text(json.dumps({"meta": {"custom_title": "Journal rename"}}) + "\n", encoding="utf-8")
    renamed = _list_sessions(tmp_path, session_dir)
    assert len(probed) == 3
    assert renamed["sessions"][0]["title"] == "Journal rename"

    # Removing the session drops its cache entry on the next listing.
    journal.unlink()
    (session_dir / f"{session_id}.json").unlink()
    with sqlite3.connect(str(tmp_path / "meta.sqlite3")) as conn:
        conn.execute("DELETE FROM recent_sessions")
    _list_sessions(tmp_path, session_dir)
    assert not any(key[1] == session_id for key in sessions._SESSION_SUMMARY_CACHE)


def test_session_summary_cache_returns_copies(tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_copy_1700000000000_ab"
    write_snapshot(session_dir, session_id, title="Copy")
    sessions._SESSION_SUMMARY_CACHE.clear()

    first = sessions._cached_session_data(session_id, str(session_dir))
    first["title"] = "mutated by caller"
    second = sessions._cached_session_data(session_id, str(session_dir))

    assert second["title"] == "Copy"


def test_stale_models_payload_is_served_while_one_background_rebuild_runs(monkeypatch):
    stale = {"selected_model": "old", "default_effort": "", "efforts": [], "models": [], "fetched_at": 1}
    fresh = {"selected_model": "new", "default_effort": "", "efforts": [], "models": [], "fetched_at": 2}
    release = threading.Event()
    builds = []

    def slow_build():
        builds.append(1)
        release.wait(5)
        return fresh

    monkeypatch.setattr(sessions, "_build_models_payload", slow_build)
    monkeypatch.setattr(sessions, "_models_cache", {"expires": 0.0, "payload": stale})
    monkeypatch.setattr(sessions, "_models_refreshing", False)

    # The stale payload comes back at once even though the rebuild is still blocked.
    assert sessions.get_models()["selected_model"] == "old"
    assert _wait_for(lambda: len(builds) == 1)
    assert sessions.get_models()["selected_model"] == "old"
    assert len(builds) == 1  # single flight: no second rebuild while one is in flight

    release.set()
    assert _wait_for(lambda: sessions._models_cache["payload"] is not stale)
    assert sessions.get_models()["selected_model"] == "new"
    assert len(builds) == 1


def _wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


class _FakeAccounting:
    def __init__(self, capped=None):
        self.capped = capped
        self.recorded = []

    def record_tokens(self, input, output):
        self.recorded.append((input, output))

    def cap_exceeded(self):
        return self.capped


def test_subscribe_requests_continue_on_disconnect_only():
    gateway = _AttachGateway(
        [{"type": "session", "session_id": "session_x"}, {"type": "done", "id": 1}]
    )
    sessions._gateway_subscribe(gateway, working_dir="/tmp/project")

    request = gateway.sent[0]
    assert request["continue_on_disconnect"] is True
    assert "crash_on_disconnect" not in request


def test_gateway_handshake_sends_bearer_header_and_keeps_token_out_of_url(tmp_path, monkeypatch):
    from types import SimpleNamespace

    token_file = tmp_path / "ui-token"
    token_file.write_text("secret-token\n", encoding="utf-8")
    monkeypatch.setattr(
        sessions,
        "settings",
        SimpleNamespace(gateway_ws="ws://127.0.0.1:7643/ws", token_file=str(token_file)),
    )
    sent = bytearray()

    class RawSocket:
        def __init__(self):
            self.response = b""
            self.position = 0

        def sendall(self, data):
            sent.extend(data)
            text = data.decode("ascii")
            key = next(
                line.split(":", 1)[1].strip()
                for line in text.split("\r\n")
                if line.lower().startswith("sec-websocket-key:")
            )
            accept = base64.b64encode(
                hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
            ).decode("ascii")
            self.response = f"HTTP/1.1 101 Switching Protocols\r\nSec-WebSocket-Accept: {accept}\r\n\r\n".encode("ascii")

        def recv(self, length):
            chunk = self.response[self.position : self.position + length]
            self.position += len(chunk)
            return chunk

        def shutdown(self, how):
            pass

        def close(self):
            pass

    monkeypatch.setattr(sessions.socket, "create_connection", lambda *args, **kwargs: RawSocket())

    client = sessions._gateway_connect(timeout=1)

    request = sent.decode("ascii")
    request_line = request.split("\r\n", 1)[0]
    assert request_line == "GET /ws HTTP/1.1"
    assert "\r\nAuthorization: Bearer secret-token\r\n" in request
    assert "token" not in request_line
    client.close()


def test_socket_read_error_is_wrapped_as_gateway_error():
    class BrokenSocket:
        def recv(self, length):
            raise ConnectionResetError("reset by peer")

    client = sessions.GatewayWebSocket(BrokenSocket())

    with pytest.raises(sessions.GatewayError, match="^gateway connection lost: reset by peer$") as info:
        client.recv_json()
    assert isinstance(info.value.__cause__, ConnectionResetError)


def test_socket_send_error_is_wrapped_as_gateway_error():
    class BrokenSocket:
        def sendall(self, data):
            raise BrokenPipeError("pipe gone")

    client = sessions.GatewayWebSocket(BrokenSocket())

    with pytest.raises(sessions.GatewayError, match="^gateway connection lost: pipe gone$"):
        client.send_json({"type": "message"})


def test_socket_timeout_and_eof_keep_their_types():
    class TimingOutSocket:
        def recv(self, length):
            raise socket.timeout("timed out")

    with pytest.raises(socket.timeout):
        sessions.GatewayWebSocket(TimingOutSocket()).recv_json()

    class ClosedSocket:
        def recv(self, length):
            return b""

    with pytest.raises(sessions.GatewayError, match="^gateway socket closed$"):
        sessions.GatewayWebSocket(ClosedSocket()).recv_json()


def test_late_dispatch_after_caller_timeout_never_sends(monkeypatch):
    monkeypatch.setattr(sessions, "DISPATCH_TIMEOUT_SECS", 0.1)
    release_history = threading.Event()
    worker_finished = threading.Event()

    class LateGateway:
        def __init__(self):
            self.sent = []

        def send_json(self, value):
            self.sent.append(value)

        def recv_json(self):
            raise AssertionError("late worker must not read after cancellation")

        def close(self):
            worker_finished.set()

    gateway = LateGateway()

    def slow_history(client, timeout=8):
        release_history.wait(3)
        return {"activity": {"is_processing": False}}

    monkeypatch.setattr(sessions, "_connect_and_subscribe", lambda *args, **kwargs: gateway)
    monkeypatch.setattr(sessions, "_gateway_history", slow_history)

    result = sessions._send_message_in_background("session_late_1700000000000_ab", "/tmp/project", "hello")

    assert result == {"ok": False, "detail": "Gateway did not dispatch the message in time"}
    release_history.set()
    assert worker_finished.wait(3)
    assert gateway.sent == []


def test_dispatch_just_before_timeout_reports_success(monkeypatch):
    monkeypatch.setattr(sessions, "DISPATCH_TIMEOUT_SECS", 2)
    release_history = threading.Event()
    gateway = _AttachGateway([{"type": "done", "id": 2}])

    def history(client, timeout=8):
        release_history.wait(3)
        return {"activity": {"is_processing": False}}

    monkeypatch.setattr(sessions, "_connect_and_subscribe", lambda *args, **kwargs: gateway)
    monkeypatch.setattr(sessions, "_gateway_history", history)
    threading.Timer(0.1, release_history.set).start()

    result = sessions._send_message_in_background("session_edge_1700000000000_ab", "/tmp/project", "hello")

    assert result == {"ok": True, "delivery": "gateway_background", "detail": "message"}
    assert gateway.sent == [{"type": "message", "id": 2, "content": "hello"}]


def test_tokens_events_are_recorded_and_accounting_errors_are_ignored(monkeypatch):
    fake = _FakeAccounting()
    monkeypatch.setattr(sessions, "accounting", fake)
    gateway = _AttachGateway(
        [
            {"type": "tokens", "input": 123, "output": 45},
            {"type": "tokens", "input": "7"},
            {"type": "done", "id": 5},
        ]
    )

    assert sessions._wait_gateway_done(gateway, 5, timeout=5)["type"] == "done"
    assert fake.recorded == [(123, 45), (7, 0)]

    class BrokenAccounting:
        def record_tokens(self, input, output):
            raise RuntimeError("disk full")

    monkeypatch.setattr(sessions, "accounting", BrokenAccounting())
    gateway = _AttachGateway(
        [{"type": "tokens", "input": 1, "output": 2}, {"type": "done", "id": 6}]
    )
    assert sessions._wait_gateway_done(gateway, 6, timeout=5)["type"] == "done"

