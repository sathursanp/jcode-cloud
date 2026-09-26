"""Usage-baseline import with provenance and high-water floor semantics.

Mirrors the live rollup contract in ``api/tokens.py``:

- ``cache_read`` is a subset of ``input``, never additive to it;
- server rows are a high-water floor per (day, provider): a new smaller
  snapshot never lowers a previously recorded baseline, matching
  ``_max_tokens`` in the live rollup;
- Mac usage is imported as a separate ``source = 'mac'`` row set (kept
  separate, per ``sources.server``/``sources.mac`` in the fixture);
- provenance (source file, sha256, generated_at) is stored so double-count
  and drop audits are possible later.

Fixture-only: nothing in the live API imports this yet.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from typing import Any

try:
    from .config import settings
except ImportError:  # pragma: no cover - supports `cd api` local imports
    from config import settings


def _counter(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def _minmax(values: list[tuple[int, int, int, int]]) -> tuple[int, int, int, int]:
    """Component-wise high water; clamps are defensive against bad fixtures."""
    return (
        max((value[0] for value in values), default=0),
        max((value[1] for value in values), default=0),
        max((value[2] for value in values), default=0),
        max((value[3] for value in values), default=0),
    )


def _rollup_row(value: Any) -> tuple[int, int, int, int] | None:
    """(input, cache_read, output, turns) or None when not a usable row."""
    if not isinstance(value, dict):
        return None
    input_tokens = _counter(value.get("input", value.get("input_tokens")))
    cache_read = min(
        input_tokens, _counter(value.get("cache_read", value.get("cache_read_input_tokens")))
    )
    return (
        input_tokens,
        cache_read,
        _counter(value.get("output", value.get("output_tokens"))),
        _counter(value.get("turns")),
    )


def _row_values(
    raw_days: Any, source_level: str | None = None
) -> dict[str, dict[str, tuple[int, int, int, int]]]:
    """Normalize {day: {provider: {...}}}, the flat legacy shape, or the
    server rollup's {day: {source: {provider: {...}}}} when source_level is set."""
    days: dict[str, dict[str, tuple[int, int, int, int]]] = {}
    if not isinstance(raw_days, dict):
        return days
    for day, provider_values in raw_days.items():
        if not isinstance(day, str) or not isinstance(provider_values, dict):
            continue
        if source_level and isinstance(provider_values.get(source_level), dict):
            provider_values = provider_values[source_level]
        elif any(
            key in provider_values for key in ("input", "cache_read", "output", "turns")
        ):
            # Flat legacy shape: one provider-less total per day.
            provider_values = {"": provider_values}
        clean = {}
        for provider, value in provider_values.items():
            row = _rollup_row(value)
            if row is not None:
                clean[str(provider)] = row
        if clean:
            days[day] = clean
    return days


def import_baseline(
    conn: sqlite3.Connection,
    source: str,
    usage_path: str,
    *,
    now: float | None = None,
) -> dict:
    """Import a usage rollup JSON file as the high-water baseline for a source.

    ``source`` is 'server' (usage-rollup.json shape) or 'mac'
    (usage-mac.json shape). Re-importing the same file is a no-op; a changed
    file merges per-component high-water maximums per (day, provider) so
    history is never lowered.
    """
    if source not in ("server", "mac"):
        return {"source": source, "changed": False, "skipped": "invalid source"}
    try:
        with open(usage_path, "rb") as handle:
            raw_bytes = handle.read()
    except OSError:
        return {"source": source, "changed": False, "skipped": "file unreadable"}
    sha = hashlib.sha256(raw_bytes).hexdigest()
    if source == "mac":
        stored_sha = conn.execute(
            "SELECT source_sha256 FROM usage_baseline WHERE source = 'mac' LIMIT 1"
        ).fetchone()
        if stored_sha and stored_sha[0] == sha:
            return {"source": source, "changed": False, "skipped": "identical file"}
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        with conn:
            conn.execute(
                "INSERT INTO quarantine (session_id, source_file, reason, raw, quarantined_at)"
                " VALUES (NULL, ?, ?, ?, ?)",
                (usage_path, f"usage baseline parse failed: {exc}", raw_bytes, now or 0.0),
            )
        return {"source": source, "changed": False, "skipped": f"bad file: {exc}"}

    now = time.time() if now is None else now
    # The server rollup nests providers under a per-day source level; the Mac
    # file stores providers directly under each day.
    days = _row_values(data.get("days"), source_level="server" if source == "server" else None)
    generated_at = _counter(data.get("generated_at")) or None
    existing = {
        (day, provider): (input_tokens, cache_read, output, turns)
        for day, provider, input_tokens, cache_read, output, turns in conn.execute(
            "SELECT day, provider, input, cache_read, output, turns"
            " FROM usage_baseline WHERE source = ?",
            (source,),
        )
    }
    merged: dict[tuple[str, str], tuple[int, int, int, int]] = dict(existing)
    for day, providers in days.items():
        for provider, value in providers.items():
            merged[(day, provider)] = _minmax([merged.get((day, provider), (0, 0, 0, 0)), value])

    with conn:
        for (day, provider), value in sorted(merged.items()):
            conn.execute(
                "INSERT INTO usage_baseline (source, day, provider, input, cache_read,"
                " output, turns, source_file, source_sha256, source_generated_at, imported_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (source, day, provider) DO UPDATE SET"
                " input = excluded.input, cache_read = excluded.cache_read,"
                " output = excluded.output, turns = excluded.turns, source_file = excluded.source_file,"
                " source_sha256 = excluded.source_sha256,"
                " source_generated_at = excluded.source_generated_at,"
                " imported_at = excluded.imported_at",
                (
                    source,
                    day,
                    provider,
                    *value,
                    usage_path,
                    sha,
                    generated_at,
                    now,
                ),
            )
    return {
        "source": source,
        "changed": True,
        "rows": len(merged),
        "new_rows": len(merged) - len(existing),
        "source_file": usage_path,
        "source_sha256": sha,
        "source_generated_at": generated_at,
    }


def import_mac_baseline(
    conn: sqlite3.Connection, *, now: float | None = None
) -> dict:
    """Import the Mac usage file from the configured path (fixture-overridable)."""
    return import_baseline(conn, "mac", settings.mac_usage_path, now=now)
