from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta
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
