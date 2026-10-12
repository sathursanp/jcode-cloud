"""Fixture-only tests for the session storage foundation.

Covers: happy-path import, malformed journal line quarantine, duplicate
re-import no-op, revision/ordinal stability, and usage-baseline
non-double-count (cache_read within input, high-water floor, Mac separate).
All runs use an isolated database under pytest's tmp_path; live defaults are
never touched.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from api import storage, storage_baseline


def meta(**values) -> dict:
    """Minimal Rust-shaped SessionJournalMeta (apply_journal_meta replaces all)."""
    base = {
        "parent_id": None,
        "title": None,
        "custom_title": None,
        "updated_at": "2026-01-01T00:00:00Z",
        "compaction": None,
        "provider_session_id": None,
        "provider_key": None,
        "model": None,
        "reasoning_effort": None,
        "subagent_model": None,
        "improve_mode": None,
        "autoreview_enabled": None,
        "autojudge_enabled": None,
        "is_canary": False,
        "testing_build": None,
        "working_dir": None,
        "short_name": None,
        "status": "Active",
        "last_pid": None,
        "last_active_at": None,
        "is_debug": False,
        "saved": False,
        "save_label": None,
    }
    base.update(values)
    return base


def message(message_id: str, role: str = "user", **values) -> dict:
    return {"id": message_id, "role": role, "content": [{"type": "text", "text": f"m {message_id}"}], **values}


def entry(meta_values: dict | None = None, **values) -> dict:
    base = {"meta": meta_values or meta()}
    base.update(values)
    return base


def write_session_files(directory: Path, session_id: str, snapshot: dict, journal: list[dict | str]) -> None:
    (directory / f"{session_id}.json").write_text(json.dumps(snapshot), encoding="utf-8")
    lines = [
        line if isinstance(line, str) else json.dumps(line, separators=(",", ":"))
        for line in journal
    ]
    # Rust journals are append-only: an empty journal is an empty file.
    (directory / f"{session_id}.journal.jsonl").write_text("\n".join(lines), encoding="utf-8")


@pytest.fixture
def store_db(tmp_path: Path, monkeypatch):
    """Isolated database per test via the env override (never live defaults)."""
    db_path = tmp_path / "store.sqlite3"
    monkeypatch.setenv(storage.DEFAULT_DB_ENV, str(db_path))
    conn = storage.connect()  # resolves through the env override
    storage.init_db(conn)
    yield conn
    conn.close()


def test_import_happy_path_matches_rust_replay(store_db, tmp_path: Path):
    """Snapshot base + journal appends + per-entry full meta replacement."""
    session_id = "session_happy_1789000000000_ab"
    snapshot = {
        "id": session_id,
        "title": "snapshot title",
        "custom_title": "old custom",
        "model": "old-model",
        "status": "Active",
        "saved": True,
        "save_label": "keep",
        "messages": [message("snap1"), message("snap2")],
        "env_snapshots": [{"pid": 1}],
        "memory_injections": [],
        "replay_events": [],
    }
    journal = [
        entry(append_messages=[message("j1", token_usage={"input_tokens": 100, "output_tokens": 10, "cache_read_input_tokens": 40})]),
        entry(meta(title=None, custom_title="journal custom", model="new-model", parent_id=None), append_messages=[message("j2")]),
    ]
    write_session_files(tmp_path, session_id, snapshot, journal)

    result = storage.import_session(store_db, str(tmp_path), session_id, now=1000.0)

    assert result["changed"] is True
    assert result["journal_entries"] == 2
    assert result["quarantined"] == 0
    runtime = storage.get_runtime(store_db, session_id)
    assert runtime["messages_len"] == 4  # 2 snapshot + 2 appended
    assert runtime["env_snapshots_len"] == 1
    # Final meta comes from the last entry and nulls really clear fields.
    assert runtime["meta"]["title"] is None
    assert runtime["meta"]["custom_title"] == "journal custom"
    assert runtime["meta"]["model"] == "new-model"
    assert runtime["meta"]["saved"] is False  # last entry's default replaces True
    assert runtime["meta"]["save_label"] is None
    # Derived messages in append order with usage extracted.
    rows = store_db.execute(
        "SELECT message_id, ordinal, revision, input_tokens, output_tokens, cache_read"
        " FROM derived_messages ORDER BY ordinal"
    ).fetchall()
    assert [(row[0], row[1], row[2]) for row in rows] == [
        ("snap1", 0, 0),
        ("snap2", 1, 0),
        ("j1", 2, 1),
        ("j2", 3, 2),
    ]
    assert rows[2][3:] == (100, 10, 40)  # cache_read within input, not additive
    assert rows[0][3:] == (None, None, None)  # snapshot message has no usage
    # Raw-byte evidence retained.
    for kind in ("snapshot", "journal"):
        row = store_db.execute(
            "SELECT bytes, line_count FROM session_artifacts WHERE session_id = ? AND kind = ?",
            (session_id, kind),
        ).fetchone()
        assert row is not None and len(row[0]) > 0
    assert storage.check_parity(store_db, str(tmp_path), session_id) == {"ok": True, "mismatches": []}


def test_malformed_journal_line_is_quarantined_not_applied(store_db, tmp_path: Path):
    """Bad lines are skipped, retained as evidence, good entries still apply."""
    session_id = "session_corrupt_1789000000000_cd"
    snapshot = {"id": session_id, "messages": []}
    good = entry(append_messages=[message("good1")])
    journal = [
        good,
        "{not json at all",
        entry(append_messages=[message("good2")]),
    ]
    write_session_files(tmp_path, session_id, snapshot, journal)

    result = storage.import_session(store_db, str(tmp_path), session_id, now=1000.0)

    assert result["changed"] is True
    assert result["journal_entries"] == 2
    assert result["skipped_lines"] == 1
    assert result["quarantined"] == 1
    quarantine = store_db.execute(
        "SELECT line_no, reason, raw FROM quarantine WHERE session_id = ?",
        (session_id,),
    ).fetchall()
    assert len(quarantine) == 1
    assert quarantine[0][0] == 2  # 1-based line number of the bad line
    assert b"not json" in quarantine[0][2]  # raw bytes retained
    runtime = storage.get_runtime(store_db, session_id)
    assert runtime["messages_len"] == 2  # both good entries applied
    assert storage.check_parity(store_db, str(tmp_path), session_id)["ok"] is True


def test_duplicate_re_import_is_a_deterministic_noop(store_db, tmp_path: Path):
    """Identical source bytes import exactly once; rows never duplicate."""
    session_id = "session_dup_1789000000000_ef"
    write_session_files(
        tmp_path,
        session_id,
        {"id": session_id, "messages": [message("a")]},
        [entry(append_messages=[message("b")]), entry(append_messages=[message("c")])],
    )
    first = storage.import_session(store_db, str(tmp_path), session_id, now=1000.0)
    before = store_db.execute(
        "SELECT session_id, ordinal, payload_json FROM session_events ORDER BY ordinal"
    ).fetchall()
    artifacts = store_db.execute(
        "SELECT kind, bytes FROM session_artifacts WHERE session_id = ?", (session_id,)
    ).fetchall()
    assert first["changed"] is True

    for now in (2000.0, 3000.0):
        again = storage.import_session(store_db, str(tmp_path), session_id, now=now)
        assert again["changed"] is False
        assert again["journal_entries"] == 2

    after = store_db.execute(
        "SELECT session_id, ordinal, payload_json FROM session_events ORDER BY ordinal"
    ).fetchall()
    assert after == before  # byte-identical rows, not just equal counts
    unchanged = store_db.execute(
        "SELECT kind, bytes FROM session_artifacts WHERE session_id = ?", (session_id,)
    ).fetchall()
    assert unchanged == artifacts
    assert store_db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
    assert storage.check_parity(store_db, str(tmp_path), session_id)["ok"] is True


def test_changed_sources_checkpoint_replace(store_db, tmp_path: Path):
    """A checkpointed (journal removed) session replaces stored runtime."""
    session_id = "session_ckpt_1789000000000_gh"
    write_session_files(
        tmp_path, session_id, {"id": session_id, "messages": []},
        [entry(append_messages=[message("old1")])],
    )
    storage.import_session(store_db, str(tmp_path), session_id, now=1000.0)
    # Checkpoint: the journal is gone and the snapshot now carries the message.
    (tmp_path / f"{session_id}.journal.jsonl").unlink()
    write_session_files(tmp_path, session_id, {"id": session_id, "messages": [message("old1")]}, [])
    result = storage.import_session(store_db, str(tmp_path), session_id, now=2000.0)
    assert result["changed"] is True
    runtime = storage.get_runtime(store_db, session_id)
    assert runtime["messages_len"] == 1  # no double count after checkpoint
    rows = store_db.execute(
        "SELECT message_id, ordinal FROM derived_messages ORDER BY ordinal"
    ).fetchall()
    assert rows == [("old1", 0)]  # checkpointed message renumbered to snapshot base
    assert store_db.execute(
        "SELECT line_count FROM session_artifacts WHERE session_id = ? AND kind = 'journal'",
        (session_id,),
    ).fetchone()[0] == 0  # empty journal evidence retained


def test_revision_and_ordinal_stay_stable(store_db, tmp_path: Path):
    """Revision = journal line number, ordinal = per-kind append order."""
    session_id = "session_ord_1789000000000_ij"
    snapshot = {
        "id": session_id,
        "messages": [message("s0")],
        "env_snapshots": [{"pid": 1}],
        "memory_injections": [{"id": "mi0"}],
        "replay_events": [{"event": "todo"}],
    }
    journal = [
        entry(
            append_messages=[message("j1"), message("j2")],
            append_env_snapshots=[{"pid": 2}],
            append_replay_events=[{"event": "plan"}],
        ),
        entry(meta(title="second"), append_memory_injections=[{"id": "mi1"}]),
        entry(append_messages=[message("j3")], append_replay_events=[{"event": "graph"}]),
    ]
    write_session_files(tmp_path, session_id, snapshot, journal)
    storage.import_session(store_db, str(tmp_path), session_id, now=1000.0)

    events = store_db.execute(
        "SELECT kind, revision, ordinal FROM session_events ORDER BY kind, ordinal"
    ).fetchall()
    expected = [
        ("env_snapshot", 0, 0),   # snapshot origin
        ("env_snapshot", 1, 1),   # journal line 1
        ("memory_injection", 0, 0),
        ("memory_injection", 2, 1),
        ("message", 0, 0),
        ("message", 1, 1),
        ("message", 1, 2),
        ("message", 3, 3),
        ("replay_event", 0, 0),
        ("replay_event", 1, 1),
        ("replay_event", 3, 2),
    ]
    assert events == expected
    # Re-import does not shift anything even after time passes.
    storage.import_session(store_db, str(tmp_path), session_id, now=9999.0)
    again = store_db.execute(
        "SELECT kind, revision, ordinal FROM session_events ORDER BY kind, ordinal"
    ).fetchall()
    assert again == expected


CLAUDE_USAGE = {
    "input_tokens": 5166,
    "output_tokens": 638,
    "cache_read_input_tokens": 277230,
    "cache_creation_input_tokens": 778,
}


def test_claude_message_stores_effective_prompt_as_input(store_db, tmp_path: Path):
    session_id = "session_claude_usage_1789000000000_ab"
    snapshot = {"id": session_id, "messages": [message("c1", role="assistant", token_usage=CLAUDE_USAGE)]}
    write_session_files(tmp_path, session_id, snapshot, [])

    storage.import_session(store_db, str(tmp_path), session_id, now=1000.0)

    row = store_db.execute(
        "SELECT input_tokens, output_tokens, cache_read FROM derived_messages WHERE message_id = 'c1'"
    ).fetchone()
    assert row == (283174, 638, 277230)


def test_init_db_reindexes_stale_usage_from_payload(tmp_path: Path, monkeypatch):
    """Rows indexed before the usage rule carry raw Claude input; init_db fixes them."""
    monkeypatch.setenv(storage.DEFAULT_DB_ENV, str(tmp_path / "store.sqlite3"))
    session_id = "session_reindex_1789000000000_ab"
    snapshot = {
        "id": session_id,
        "messages": [
            message("c1", role="assistant", token_usage=CLAUDE_USAGE),
            message("o1", role="assistant", token_usage={"input_tokens": 190781, "output_tokens": 9, "cache_read_input_tokens": 188312}),
        ],
    }
    write_session_files(tmp_path, session_id, snapshot, [])
    conn = storage.connect()
    storage.init_db(conn)
    storage.import_session(conn, str(tmp_path), session_id, now=1000.0)
    conn.execute(
        "UPDATE derived_messages SET input_tokens = 5166 WHERE message_id = 'c1'"
    )
    conn.execute("PRAGMA user_version = 1")
    conn.commit()

    storage.init_db(conn)

    rows = dict(
        (row[0], row[1:])
        for row in conn.execute(
            "SELECT message_id, input_tokens, output_tokens, cache_read FROM derived_messages"
        ).fetchall()
    )
    assert rows["c1"] == (283174, 638, 277230)
    assert rows["o1"] == (190781, 9, 188312)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == storage.USAGE_RULE_VERSION
    assert storage.check_parity(conn, str(tmp_path), session_id)["ok"] is True
    conn.close()


def test_usage_baseline_floor_and_mac_separation(store_db, tmp_path: Path):
    """High-water floor, provenance, cache_read clamped into input, Mac apart."""
    rollup = {
        "version": 1,
        "generated_at": 1789000000,
        "days": {
            "2026-01-01": {
                "server": {
                    "zai": {"input": 1000, "cache_read": 900, "output": 100, "turns": 5},
                    "openai-oauth": {"input": 500, "cache_read": 9999, "output": 50, "turns": 2},
                }
            },
            "2026-01-02": {"server": {"zai": {"input": 200, "cache_read": 0, "output": 20, "turns": 1}}},
        },
    }
    rollup_path = tmp_path / "usage-rollup.json"
    rollup_path.write_text(json.dumps(rollup), encoding="utf-8")

    first = storage_baseline.import_baseline(store_db, "server", str(rollup_path), now=1000.0)
    assert first["changed"] is True
    assert first["source_generated_at"] == 1789000000

    def row(source, day, provider):
        return store_db.execute(
            "SELECT input, cache_read, output, turns, source_file, source_sha256"
            " FROM usage_baseline WHERE source = ? AND day = ? AND provider = ?",
            (source, day, provider),
        ).fetchone()

    zai = row("server", "2026-01-01", "zai")
    assert zai[:4] == (1000, 900, 100, 5)
    assert zai[4] == str(rollup_path)  # provenance stored
    assert len(zai[5]) == 64  # sha256
    # cache_read clamped into input rather than added.
    assert row("server", "2026-01-01", "openai-oauth")[:4] == (500, 500, 50, 2)

    # A smaller later snapshot must not lower the floor.
    smaller = json.loads(json.dumps(rollup))
    smaller["days"]["2026-01-01"]["server"]["zai"] = {
        "input": 100, "cache_read": 10, "output": 1, "turns": 0,
    }
    smaller["days"]["2026-01-02"]["server"]["zai"] = {
        "input": 300, "cache_read": 300, "output": 30, "turns": 9,  # grows
    }
    rollup_path.write_text(json.dumps(smaller), encoding="utf-8")
    second = storage_baseline.import_baseline(store_db, "server", str(rollup_path), now=2000.0)
    assert second["changed"] is True
    assert row("server", "2026-01-01", "zai")[:4] == (1000, 900, 100, 5)  # floor holds
    grew = row("server", "2026-01-02", "zai")
    assert grew[:4] == (300, 300, 30, 9)
    assert grew[5] != zai[5]  # provenance advanced to the new file

    # Identical Mac file: import once, then a no-op; rows live under mac.
    mac = {
        "generated_at": 1789100000,
        "days": {"2026-01-01": {"openai-oauth": {"input": 700, "cache_read": 600, "output": 70, "turns": 3}}},
    }
    mac_path = tmp_path / "usage-mac.json"
    mac_path.write_text(json.dumps(mac), encoding="utf-8")
    mac_first = storage_baseline.import_baseline(store_db, "mac", str(mac_path), now=1000.0)
    assert mac_first["changed"] is True
    mac_again = storage_baseline.import_baseline(store_db, "mac", str(mac_path), now=2000.0)
    assert mac_again["changed"] is False
    assert mac_again["skipped"] == "identical file"
    assert row("mac", "2026-01-01", "openai-oauth")[:4] == (700, 600, 70, 3)
    # Mac and server never merge: two distinct rows for the same day/provider.
    assert store_db.execute(
        "SELECT COUNT(*) FROM usage_baseline WHERE day = '2026-01-01' AND provider = 'openai-oauth'"
    ).fetchone()[0] == 2
    # Server is unaffected by Mac imports (no cross-source double count).
    assert row("server", "2026-01-01", "zai")[:4] == (1000, 900, 100, 5)


def test_import_directory_covers_every_session(store_db, tmp_path: Path):
    """Directory import walks snapshot files and tolerates missing journals."""
    for index in range(3):
        session_id = f"session_bulk{index}_1789000000000_k{index}"
        (tmp_path / f"{session_id}.json").write_text(
            json.dumps({"id": session_id, "messages": [message(f"m{index}")]}), encoding="utf-8"
        )
    (tmp_path / "session_none_1789000000000_kx.json").unlink(missing_ok=True)
    missing = storage.import_session(store_db, str(tmp_path), "session_none_1789000000000_kx")
    assert missing["skipped"] == "no snapshot"

    results = storage.import_sessions(store_db, str(tmp_path), now=1000.0)
    assert [result["changed"] for result in results] == [True, True, True]
    assert store_db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 3


def test_glued_journal_line_is_salvaged(store_db, tmp_path: Path):
    """Torn/glued lines recover complete entries, like the Rust salvage path."""
    session_id = "session_glue_1789000000000_mn"
    good = entry(append_messages=[message("first")])
    second = entry(meta(title="second"), append_messages=[message("second")])
    glued = json.dumps(good, separators=(",", ":")) + json.dumps(second, separators=(",", ":"))
    write_session_files(
        tmp_path, session_id, {"id": session_id, "messages": []},
        ["{torn-prefix-" + glued],
    )
    result = storage.import_session(store_db, str(tmp_path), session_id, now=1000.0)

    assert result["salvaged_entries"] == 2
    assert result["skipped_lines"] == 1
    assert result["quarantined"] == 1
    runtime = storage.get_runtime(store_db, session_id)
    assert runtime["messages_len"] == 2  # both salvaged entries applied
    assert runtime["meta"]["title"] == "second"
