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
