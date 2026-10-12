from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from api import tokens
from api.main import create_app


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _empty_token_cache():
    tokens.clear_cache()
    yield
    tokens.clear_cache()


def _state(input_tokens: int = 100) -> dict:
    return {
        "day": (datetime.now(tokens.USAGE_TZ).date() - timedelta(days=1)).isoformat(),
        "input": input_tokens,
        "scans": 0,
        "slow": False,
    }


def _patch_token_sources(monkeypatch, state: dict) -> None:
    """Patch the snapshot inputs so `scans` counts real recomputes."""

    def live_server_tokens():
        state["scans"] += 1
        if state["slow"]:
            time.sleep(0.4)
        return {}

    def read_rollup():
        return {
            "version": 1,
            "days": {
                state["day"]: {
                    "server": {
                        "openai-compatible:zai": {
                            "input": state["input"],
                            "cache_read": 40,
                            "output": 7,
                            "turns": 3,
                        }
                    }
                }
            },
        }

    monkeypatch.setattr(tokens, "_live_server_tokens", live_server_tokens)
    monkeypatch.setattr(tokens, "_read_rollup", read_rollup)
    monkeypatch.setattr(tokens, "_read_mac_tokens", lambda: (False, None, {}, {}))
    monkeypatch.setattr(tokens, "_write_rollup", lambda _rollup: None)
    monkeypatch.setattr(
        tokens,
        "_read_spend",
        lambda: {"today_usd": 0.0, "month_usd": 0.0, "lifetime_usd": 0.0},
    )


def _wait_for(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_warm_cache_serves_snapshot_without_rescanning(monkeypatch):
    state = _state()
    _patch_token_sources(monkeypatch, state)

    first = tokens.get_tokens()
    second = tokens.get_tokens()

    assert state["scans"] == 1
    assert first["totals"]["input"] == second["totals"]["input"] == 100
    assert first["revision"] == second["revision"]
    assert first["fetched_at"] == second["fetched_at"]
    assert second["reconciling"] is False


def test_refresh_returns_cached_snapshot_immediately_then_reconciles(monkeypatch):
    state = _state()
    _patch_token_sources(monkeypatch, state)
    warm = tokens.get_tokens()
    assert state["scans"] == 1

    state["input"] = 250  # the underlying data moved on
    state["slow"] = True
    started = time.monotonic()
    immediate = tokens.get_tokens(refresh=True)
    elapsed = time.monotonic() - started

    assert elapsed < 0.2, "refresh must not block on the rescan"
    assert immediate["totals"]["input"] == 100
    assert immediate["revision"] == warm["revision"]
    assert immediate["reconciling"] is True

    def reconciled():
        current = tokens.get_tokens()
        return current["reconciling"] is False and current["revision"] != warm["revision"]

    assert _wait_for(reconciled)

    caught_up = tokens.get_tokens()
    assert state["scans"] == 2
    assert caught_up["totals"]["input"] == 250
    assert caught_up["revision"] != warm["revision"]
    assert caught_up["reconciling"] is False


def test_concurrent_calls_trigger_a_single_recompute(monkeypatch):
    state = _state()
    state["slow"] = True
    _patch_token_sources(monkeypatch, state)

    results = []
    barrier = threading.Barrier(6)

    def call():
        barrier.wait()
        results.append(tokens.get_tokens())

    threads = [threading.Thread(target=call) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert len(results) == 6
    assert state["scans"] == 1
    assert len({item["revision"] for item in results}) == 1
    assert all(item["totals"]["input"] == 100 for item in results)


def test_revision_is_stable_while_data_is_unchanged(monkeypatch):
    state = _state()
    _patch_token_sources(monkeypatch, state)

    first = tokens.get_tokens()
    refreshed = tokens.get_tokens(refresh=True)
    assert refreshed["revision"] == first["revision"]

    assert _wait_for(
        lambda: tokens.get_tokens()["reconciling"] is False and state["scans"] == 2
    )
    second = tokens.get_tokens()

    assert state["scans"] == 2, "the explicit refresh did recompute"
    assert second["fetched_at"] >= first["fetched_at"]
    assert second["totals"] == first["totals"]
    assert second["revision"] == first["revision"]


def test_tokens_route_forwards_refresh_flag(monkeypatch):
    legacy = json.loads((FIXTURES / "tokens.json").read_text(encoding="utf-8"))
    seen = []

    def fake_get_tokens(refresh: bool = False):
        seen.append(refresh)
        return tokens.legacy_to_v2(legacy)

    monkeypatch.setattr(tokens, "get_tokens", fake_get_tokens)
    client = TestClient(create_app())

    plain = client.get("/api/v2/tokens")
    refreshed = client.get("/api/v2/tokens?refresh=1")

    assert seen == [False, True]
    assert plain.status_code == refreshed.status_code == 200
    assert set(refreshed.json()) >= {
        "totals",
        "series",
        "fetched_at",
        "periods",
        "by_provider",
        "sources",
        "spend",
        "revision",
        "reconciling",
    }
    assert plain.json()["revision"] == refreshed.json()["revision"]


def test_live_token_fixture_maps_old_totals_and_series_without_loss():
    legacy = json.loads((FIXTURES / "tokens.json").read_text(encoding="utf-8"))
    result = tokens.legacy_to_v2(legacy)

    assert result["totals"]["input"] == legacy["totals"]["lifetime"]["input"]
    assert result["totals"]["output"] == legacy["totals"]["lifetime"]["output"]
    assert result["totals"]["cache_read"] == legacy["totals"]["lifetime"]["cache_read"]
    assert result["totals"]["cache_creation"] == legacy["totals"]["lifetime"]["uncached_input"]
    assert result["periods"]["today"]["turns"] == legacy["totals"]["today"]["turns"]
    assert len(result["series"]) == len(legacy["days"]) == 30
    assert result["series"][0]["day"] == legacy["days"][0]["date"]


def test_legacy_series_preserves_normalized_provider_breakdown():
    result = tokens.legacy_to_v2(
        {
            "days": [
                {
                    "date": "2026-09-26",
                    "input": 8,
                    "output": 2,
                    "cache_read": 3,
                    "turns": 4,
                    "by_provider": [
                        {
                            "label": "ChatGPT",
                            "input": 8,
                            "output": 2,
                            "cache_read": 3,
                            "turns": 4,
                        }
                    ],
                },
                {"date": "2026-09-27", "input": 0, "output": 0},
            ]
        }
    )

    assert result["series"][0]["by_provider"] == [
        {
            "label": "ChatGPT",
            "input": 8,
            "output": 2,
            "cache_read": 3,
            "cache_creation": 5,
            "uncached_input": 5,
            "total": 10,
            "turns": 4,
        }
    ]
    assert result["series"][1]["by_provider"] == []


def test_tokens_endpoint_includes_normalized_daily_provider_breakdown(monkeypatch):
    day = (datetime.now(tokens.USAGE_TZ).date() - timedelta(days=1)).isoformat()
    rollup = {
        "version": 1,
        "days": {
            day: {
                "server": {
                    "openai": {"input": 120, "cache_read": 70, "output": 33, "turns": 4},
                    "openai-oauth": {"input": 80, "cache_read": 50, "output": 17, "turns": 2},
                    "zai": {"input": 40, "cache_read": 15, "output": 20, "turns": 2},
                    "openai-compatible:other": {
                        "input": 10,
                        "cache_read": 50,
                        "output": 1,
                        "turns": 1,
                    },
                }
            }
        },
    }
    monkeypatch.setattr(tokens, "_live_server_tokens", lambda: {})
    monkeypatch.setattr(tokens, "_read_rollup", lambda: rollup)
    monkeypatch.setattr(tokens, "_read_mac_tokens", lambda: (False, None, {}, {}))
    monkeypatch.setattr(tokens, "_write_rollup", lambda _rollup: None)
    monkeypatch.setattr(
        tokens,
        "_read_spend",
        lambda: {"today_usd": 0.0, "month_usd": 0.0, "lifetime_usd": 0.0},
    )

    from fastapi.testclient import TestClient

    response = TestClient(create_app()).get("/api/v2/tokens")
    assert response.status_code == 200
    series = response.json()["series"]
    point = next(item for item in series if item["day"] == day)

    assert all(isinstance(item["by_provider"], list) for item in series)
    assert [provider["label"] for provider in point["by_provider"]] == [
        "ChatGPT",
        "Z.AI",
        "other/openai-compatible",
    ]
    providers = {item["label"]: item for item in point["by_provider"]}
    assert providers["ChatGPT"] == {
        "label": "ChatGPT",
        "input": 200,
        "output": 50,
        "cache_read": 120,
        "cache_creation": 80,
        "uncached_input": 80,
        "total": 250,
        "turns": 6,
    }
    assert providers["Z.AI"] == {
        "label": "Z.AI",
        "input": 40,
        "output": 20,
        "cache_read": 15,
        "cache_creation": 25,
        "uncached_input": 25,
        "total": 60,
        "turns": 2,
    }
    assert providers["other/openai-compatible"] == {
        "label": "other/openai-compatible",
        "input": 10,
        "output": 1,
        "cache_read": 10,
        "cache_creation": 0,
        "uncached_input": 0,
        "total": 11,
        "turns": 1,
    }


def test_live_session_fixture_retains_old_count_meanings():
    legacy = json.loads((FIXTURES / "sessions.json").read_text(encoding="utf-8"))
    assert legacy["counts"]["total"] > len(legacy["sessions"])
    assert sum(item["alive"] for item in legacy["sessions"]) == legacy["counts"]["alive"]


@pytest.fixture
def duplicate_rollup():
    duplicate_day = (datetime.now(tokens.USAGE_TZ).date() - timedelta(days=1)).isoformat()
    genuine_day = (datetime.now(tokens.USAGE_TZ).date() - timedelta(days=2)).isoformat()
    return {
        "version": 1,
        "days": {
            duplicate_day: {
                "server": {
                    "openai-compatible:zai": {
                        "input": 100,
                        "cache_read": 40,
                        "output": 7,
                        "turns": 3,
                    },
                    "openai-compatible:deepseek": {
                        "input": 100,
                        "cache_read": 40,
                        "output": 7,
                        "turns": 3,
                    },
                    "openai-compatible:other": {
                        "input": 100,
                        "cache_read": 40,
                        "output": 7,
                        "turns": 3,
                    },
                }
            },
            genuine_day: {
                "server": {
                    "openai-compatible:zai": {
                        "input": 13,
                        "cache_read": 3,
                        "output": 2,
                        "turns": 1,
                    },
                    "openai-compatible:deepseek": {
                        "input": 13,
                        "cache_read": 3,
                        "output": 2,
                        "turns": 2,
                    },
                }
            },
        },
    }


def test_get_tokens_deduplicates_identical_deepseek_rows(
    monkeypatch, duplicate_rollup
):
    monkeypatch.setattr(tokens, "_live_server_tokens", lambda: {})
    monkeypatch.setattr(tokens, "_read_rollup", lambda: duplicate_rollup)
    monkeypatch.setattr(tokens, "_read_mac_tokens", lambda: (False, None, {}, {}))
    monkeypatch.setattr(tokens, "_write_rollup", lambda _rollup: None)
    monkeypatch.setattr(
        tokens,
        "_read_spend",
        lambda: {"today_usd": 0.0, "month_usd": 0.0, "lifetime_usd": 0.0},
    )

    result = tokens.get_tokens()
    duplicate_day = (datetime.now(tokens.USAGE_TZ).date() - timedelta(days=1)).isoformat()
    genuine_day = (datetime.now(tokens.USAGE_TZ).date() - timedelta(days=2)).isoformat()

    series = {point["date"]: point for point in result["series"]}
    assert series[duplicate_day]["input"] == 200
    assert series[duplicate_day]["cache_read"] == 80
    assert series[duplicate_day]["output"] == 14
    assert series[duplicate_day]["turns"] == 6
    assert series[genuine_day]["input"] == 26

    assert result["totals"]["input"] == 226
    assert result["totals"]["cache_read"] == 86
    assert result["totals"]["output"] == 18
    assert result["totals"]["turns"] == 9

    by_provider = {item["label"]: item for item in result["by_provider"]}
    assert by_provider["Z.AI"]["input"] == 113
    assert by_provider["DeepSeek"]["input"] == 13
    assert by_provider["other/openai-compatible"]["input"] == 100


def test_dashboard_counts_claude_prompt_and_keeps_inclusive_providers(monkeypatch, tmp_path):
    """Claude input is the effective prompt (cache included); OpenAI-shaped input is unchanged."""
    now = datetime.now(timezone.utc).isoformat()
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    (session_dir / "session_usage_1789000000000_ab.json").write_text(
        json.dumps(
            {
                "provider_key": "claude",
                "messages": [
                    {
                        "role": "assistant",
                        "timestamp": now,
                        "token_usage": {
                            "input_tokens": 5166,
                            "output_tokens": 638,
                            "cache_read_input_tokens": 277230,
                            "cache_creation_input_tokens": 778,
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (session_dir / "session_usage_1789000000001_cd.json").write_text(
        json.dumps(
            {
                "provider_key": "openai",
                "messages": [
                    {
                        "role": "assistant",
                        "timestamp": now,
                        "token_usage": {
                            "input_tokens": 190781,
                            "output_tokens": 9,
                            "cache_read_input_tokens": 188312,
                        },
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(tokens, "SESSIONS_DIR", str(session_dir))

    live = tokens._live_server_tokens()
    day = datetime.now(tokens.USAGE_TZ).date().isoformat()

    assert live[day]["claude"]["input"] == 283174
    assert live[day]["claude"]["cache_read"] == 277230
    assert live[day]["claude"]["output"] == 638
    assert live[day]["openai"]["input"] == 190781
    assert live[day]["openai"]["cache_read"] == 188312


@pytest.mark.parametrize(
    ("provider_key", "model", "label"),
    [
        # Model wins over the provider key.
        ("openai", "glm-5.3-flash", "Z.AI"),
        ("openai", "gemini-3.8-flash-tiered", "Antigravity"),
        ("openai", "gpt-6-luna", "ChatGPT"),
        ("claude", "gemini-3.8-flash-high", "Antigravity"),
        ("openai-compatible:zai", "glm-5.3-flash", "Z.AI"),
        ("openai-compatible:deepseek", "deepseek-flash", "DeepSeek"),
        ("openai-oauth", "gpt-6-luna", "ChatGPT"),
        ("claude-oauth", "claude-haiku-5-5", "Claude"),
        # Model-only signals from the provider key when no model is recorded.
        ("claude", "", "Claude"),
        ("claude-oauth", "", "Claude"),
        ("antigravity-cliproxy", "gemini-3.8-flash-high", "Antigravity"),
        ("openai-compatible:antigravity-cliproxy", "", "Antigravity"),
        ("openai-compatible:zai", "", "Z.AI"),
        ("zai", "", "Z.AI"),
        ("deepseek", "", "DeepSeek"),
        ("openai-compatible:deepseek", "", "DeepSeek"),
        ("openai", "", "ChatGPT"),
        ("openai:gpt-5", "", "ChatGPT"),
        ("openai-oauth", "", "ChatGPT"),
        ("chatgpt", "", "ChatGPT"),
        ("openai-compatible:other", "", "other/openai-compatible"),
        ("openai-compatible:other", "some-local-model", "other/openai-compatible"),
        ("", "", "other/openai-compatible"),
    ],
)
def test_provider_label_uses_model_then_key(provider_key, model, label):
    assert tokens._provider_label(provider_key, model) == label


def test_provider_label_reads_combined_bucket_key():
    assert tokens._provider_label("openai|glm-5.3-flash") == "Z.AI"
    assert tokens._provider_label("claude|gemini-3.8-flash-high") == "Antigravity"
    assert tokens._provider_label("claude-oauth|claude-haiku-5-5") == "Claude"
    assert tokens._provider_label("openai") == "ChatGPT"


def test_provider_bucket_keeps_bare_key_when_model_missing():
    assert tokens._provider_bucket("openai", "glm-5.3-flash") == "openai|glm-5.3-flash"
    assert tokens._provider_bucket("openai", "") == "openai"
    assert tokens._provider_bucket("openai", None) == "openai"


def _session_file(directory: Path, name: str, session: dict) -> None:
    (directory / name).write_text(json.dumps(session), encoding="utf-8")


def test_live_tokens_bucket_by_provider_key_and_session_model(tmp_path, monkeypatch):
    now = datetime.now(timezone.utc).isoformat()
    usage = {"input_tokens": 100, "output_tokens": 5, "cache_read_input_tokens": 40}
    messages = [{"role": "assistant", "timestamp": now, "token_usage": usage}]
    _session_file(
        tmp_path,
        "session_a.json",
        {"provider_key": "openai", "model": "glm-5.3-flash", "messages": messages},
    )
    _session_file(
        tmp_path,
        "session_b.json",
        {"provider_key": "claude", "model": "gemini-3.8-flash-high", "messages": messages},
    )
    _session_file(
        tmp_path,
        "session_c.json",
        {"provider_key": "openai", "messages": messages},  # no model: bare key
    )
    monkeypatch.setattr(tokens, "SESSIONS_DIR", str(tmp_path))

    day = datetime.now(tokens.USAGE_TZ).date().isoformat()
    live = tokens._live_server_tokens()[day]

    assert set(live) == {"openai|glm-5.3-flash", "claude|gemini-3.8-flash-high", "openai"}
    assert live["openai|glm-5.3-flash"]["input"] == 100
    assert live["openai"]["cache_read"] == 40


def test_snapshot_attributes_model_buckets_to_their_labels(monkeypatch):
    day = (datetime.now(tokens.USAGE_TZ).date() - timedelta(days=1)).isoformat()
    row = {"input": 50, "cache_read": 10, "output": 5, "turns": 1}
    rollup = {
        "version": 1,
        "days": {
            day: {
                "server": {
                    "openai|glm-5.3-flash": row,
                    "claude|gemini-3.8-flash-high": row,
                    "claude-oauth|claude-haiku-5-5": row,
                }
            }
        },
    }
    monkeypatch.setattr(tokens, "_live_server_tokens", lambda: {})
    monkeypatch.setattr(tokens, "_read_rollup", lambda: rollup)
    monkeypatch.setattr(tokens, "_read_mac_tokens", lambda: (False, None, {}, {}))
    monkeypatch.setattr(tokens, "_write_rollup", lambda _rollup: None)
    monkeypatch.setattr(
        tokens,
        "_read_spend",
        lambda: {"today_usd": 0.0, "month_usd": 0.0, "lifetime_usd": 0.0},
    )

    result = tokens.get_tokens()
    by_provider = {item["label"]: item for item in result["by_provider"]}

    assert set(by_provider) == {"Z.AI", "Antigravity", "Claude"}
    assert by_provider["Z.AI"]["input"] == 50
    assert by_provider["Antigravity"]["input"] == 50
    assert by_provider["Claude"]["input"] == 50
    assert result["periods"]["lifetime"]["input"] == 150
    assert result["periods"]["lifetime"]["total"] == 165


def test_legacy_bare_row_is_not_double_counted_with_model_split_rows():
    """A pre-change bare row covers the same sessions as the new split rows."""
    legacy = {"input": 300, "cache_read": 100, "output": 30, "turns": 6}
    split_a = {"input": 200, "cache_read": 60, "output": 20, "turns": 4}
    split_b = {"input": 100, "cache_read": 40, "output": 10, "turns": 2}

    buckets = tokens._reconcile_server_buckets(
        {"claude": legacy, "claude|sonnet": split_a, "claude|haiku": split_b}
    )

    assert "claude" not in buckets  # fully covered by the split rows
    merged = tokens._merge_tokens(buckets["claude|sonnet"], buckets["claude|haiku"])
    assert merged["input"] == 300
    assert merged["output"] == 30
    assert merged["turns"] == 6


def test_legacy_bare_row_keeps_portion_not_covered_by_split_rows():
    """Sessions pruned since the old row was written still count, under the bare key."""
    legacy = {"input": 500, "cache_read": 0, "output": 50, "turns": 9}
    split = {"input": 200, "cache_read": 0, "output": 20, "turns": 4}

    buckets = tokens._reconcile_server_buckets(
        {"claude": legacy, "claude|sonnet": split}
    )

    total = tokens._merge_tokens(*buckets.values())
    assert total["input"] == 500  # max(bare, split), never bare + split
    assert total["output"] == 50
    assert total["turns"] == 9
    assert buckets["claude"]["input"] == 300
    assert tokens._provider_label("claude") == "Claude"


def test_legacy_rows_and_split_rows_do_not_change_grand_total(monkeypatch):
    day = (datetime.now(tokens.USAGE_TZ).date() - timedelta(days=1)).isoformat()
    legacy_only = {
        "version": 1,
        "days": {
            day: {
                "server": {
                    "openai": {"input": 400, "cache_read": 50, "output": 40, "turns": 8},
                    "claude-oauth": {"input": 200, "cache_read": 0, "output": 10, "turns": 2},
                }
            }
        },
    }
    split_rollup = {
        "version": 1,
        "days": {
            day: {
                "server": {
                    "openai|glm-5.3-flash": {"input": 250, "cache_read": 20, "output": 25, "turns": 5},
                    "openai|gpt-6-luna": {"input": 150, "cache_read": 30, "output": 15, "turns": 3},
                    "claude-oauth|claude-haiku-5-5": {"input": 200, "cache_read": 0, "output": 10, "turns": 2},
                    "openai": {"input": 400, "cache_read": 50, "output": 40, "turns": 8},
                }
            }
        },
    }

    def snapshot(rollup):
        monkeypatch.setattr(tokens, "_live_server_tokens", lambda: {})
        monkeypatch.setattr(tokens, "_read_rollup", lambda: rollup)
        monkeypatch.setattr(tokens, "_read_mac_tokens", lambda: (False, None, {}, {}))
        monkeypatch.setattr(tokens, "_write_rollup", lambda _rollup: None)
        monkeypatch.setattr(
            tokens,
            "_read_spend",
            lambda: {"today_usd": 0.0, "month_usd": 0.0, "lifetime_usd": 0.0},
        )
        return tokens._build_snapshot()

    before = snapshot(legacy_only)
    after = snapshot(split_rollup)

    assert after["totals"]["total"] == before["totals"]["total"]
    assert after["periods"]["lifetime"]["turns"] == before["periods"]["lifetime"]["turns"]
    before_day = next(p for p in before["series"] if p["date"] == day)
    after_day = next(p for p in after["series"] if p["date"] == day)
    assert after_day["total"] == before_day["total"]
    assert {p["label"] for p in after_day["by_provider"]} == {"Z.AI", "ChatGPT", "Claude"}


def test_mac_rows_merge_with_server_bare_rows_and_fall_back_to_key_labels(monkeypatch):
    day = (datetime.now(tokens.USAGE_TZ).date() - timedelta(days=1)).isoformat()
    rollup = {
        "version": 1,
        "days": {
            day: {
                "server": {"openai|glm-5.3-flash": {"input": 10, "cache_read": 0, "output": 1, "turns": 1}}
            }
        },
    }
    mac_days = {
        day: {
            "openai": {"input": 5, "cache_read": 0, "output": 2, "turns": 1},
            "claude": {"input": 7, "cache_read": 0, "output": 3, "turns": 1},
        }
    }
    monkeypatch.setattr(tokens, "_live_server_tokens", lambda: {})
    monkeypatch.setattr(tokens, "_read_rollup", lambda: rollup)
    monkeypatch.setattr(
        tokens, "_read_mac_tokens", lambda: (True, None, mac_days, {"today_usd": 0.0, "month_usd": 0.0, "lifetime_usd": 0.0})
    )
    monkeypatch.setattr(tokens, "_write_rollup", lambda _rollup: None)

    snap = tokens._build_snapshot()
    by_provider = {item["label"]: item for item in snap["by_provider"]}

    assert by_provider["Z.AI"]["input"] == 10
    assert by_provider["ChatGPT"]["input"] == 5
    assert by_provider["Claude"]["input"] == 7
    assert snap["periods"]["lifetime"]["input"] == 22


def test_deepseek_duplicate_rows_are_dropped_per_model_bucket():
    providers = {
        "openai-compatible:zai|glm-5.3-flash": {"input": 100, "cache_read": 40, "output": 7, "turns": 3},
        "openai-compatible:deepseek|deepseek-flash": {"input": 100, "cache_read": 40, "output": 7, "turns": 3},
        "openai-compatible:other|local": {"input": 9, "cache_read": 0, "output": 1, "turns": 1},
    }
    kept = tokens._dedupe_provider_rows(
        {key: tokens._rollup_tokens(value) for key, value in providers.items()}
    )

    assert set(kept) == {"openai-compatible:zai|glm-5.3-flash", "openai-compatible:other|local"}


def test_deepseek_rows_are_kept_when_they_differ_from_zai():
    providers = {
        "openai-compatible:zai|glm-5.3-flash": {"input": 100, "cache_read": 40, "output": 7, "turns": 3},
        "openai-compatible:deepseek|deepseek-flash": {"input": 13, "cache_read": 3, "output": 2, "turns": 1},
    }
    kept = tokens._dedupe_provider_rows(
        {key: tokens._rollup_tokens(value) for key, value in providers.items()}
    )

    assert set(kept) == set(providers)
