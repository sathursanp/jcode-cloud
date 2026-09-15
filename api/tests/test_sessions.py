from __future__ import annotations

import json
import os
from pathlib import Path

from api import sessions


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


def test_last_active_uses_newest_file_timestamp_then_sqlite_fallback():
    data = {
        "last_active_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-03T00:00:00Z",
        "messages": [{"timestamp": "2026-01-04T00:00:00Z"}],
    }
    assert sessions.derive_last_active(data, ("id", "", "", "", 0, 123, 0)) == 1767484800
    assert sessions.derive_last_active({}, ("id", "", "", "", 0, 456, 0)) == 456
    assert sessions._created_at("session_alpha_1700000000000_ab", {}) == 1700000000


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
    assert len(result["sessions"]) == 10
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
    assert sum(item["is_internal"] for item in with_internal["sessions"]) == 3
