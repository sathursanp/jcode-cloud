"""Global token usage ledger and daily/monthly caps.

Usage is stored per UTC day in the auth database. Caps live in the auth
``settings`` table as ``daily_cap`` and ``monthly_cap``; a NULL value means unlimited.
"""

from __future__ import annotations

from datetime import datetime, timezone

try:
    from . import auth
except ImportError:  # pragma: no cover - supports `cd api` local imports
    import auth


USAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS usage_days (
    day TEXT PRIMARY KEY,
    input INTEGER NOT NULL DEFAULT 0,
    output INTEGER NOT NULL DEFAULT 0
);
"""
DAILY_CAP_KEY = "daily_cap"
MONTHLY_CAP_KEY = "monthly_cap"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _connect():
    return auth.connect()


def _ensure_usage_table(conn) -> None:
    conn.executescript(USAGE_SCHEMA)


def _totals(conn, *, day: str | None = None, month: str | None = None) -> tuple[int, int]:
    if day is not None:
        row = conn.execute(
            "SELECT COALESCE(SUM(input), 0) AS input, COALESCE(SUM(output), 0) AS output "
            "FROM usage_days WHERE day = ?",
            (day,),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT COALESCE(SUM(input), 0) AS input, COALESCE(SUM(output), 0) AS output "
            "FROM usage_days WHERE substr(day, 1, 7) = ?",
            (month,),
        ).fetchone()
    return int(row["input"]), int(row["output"])


def _window(input_tokens: int, output_tokens: int) -> dict:
    return {
        "input": input_tokens,
        "output": output_tokens,
        "total": input_tokens + output_tokens,
    }


def record_tokens(input: int, output: int) -> None:
    """Add one API call's token usage to today's (UTC) total."""
    input_tokens = max(0, int(input or 0))
    output_tokens = max(0, int(output or 0))
    if input_tokens == 0 and output_tokens == 0:
        return
    day = _now().strftime("%Y-%m-%d")
    with _connect() as conn:
        _ensure_usage_table(conn)
        conn.execute(
            """
            INSERT INTO usage_days (day, input, output) VALUES (?, ?, ?)
            ON CONFLICT(day) DO UPDATE SET
                input = input + excluded.input,
                output = output + excluded.output
            """,
            (day, input_tokens, output_tokens),
        )


def _cap_value(conn, key: str) -> int | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    if row is None or row["value"] is None:
        return None
    return int(row["value"])


def get_caps() -> dict:
    with _connect() as conn:
        return {
            "daily_tokens": _cap_value(conn, DAILY_CAP_KEY),
            "monthly_tokens": _cap_value(conn, MONTHLY_CAP_KEY),
        }


def set_caps(daily: int | None, monthly: int | None) -> None:
    """Set both caps. None means unlimited."""
    values = {
        DAILY_CAP_KEY: None if daily is None else int(daily),
        MONTHLY_CAP_KEY: None if monthly is None else int(monthly),
    }
    with _connect() as conn:
        for key, value in values.items():
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, None if value is None else str(value)),
            )


def cap_exceeded() -> str | None:
    """Return "daily" or "monthly" when that cap is reached, otherwise None."""
    now = _now()
    day = now.strftime("%Y-%m-%d")
    month = now.strftime("%Y-%m")
    with _connect() as conn:
        _ensure_usage_table(conn)
        daily_cap = _cap_value(conn, DAILY_CAP_KEY)
        monthly_cap = _cap_value(conn, MONTHLY_CAP_KEY)
        if daily_cap is not None:
            input_tokens, output_tokens = _totals(conn, day=day)
            if input_tokens + output_tokens >= daily_cap:
                return "daily"
        if monthly_cap is not None:
            input_tokens, output_tokens = _totals(conn, month=month)
            if input_tokens + output_tokens >= monthly_cap:
                return "monthly"
    return None


def usage_summary() -> dict:
    now = _now()
    day = now.strftime("%Y-%m-%d")
    month = now.strftime("%Y-%m")
    with _connect() as conn:
        _ensure_usage_table(conn)
        day_input, day_output = _totals(conn, day=day)
        month_input, month_output = _totals(conn, month=month)
    return {
        "day": _window(day_input, day_output),
        "month": _window(month_input, month_output),
    }
