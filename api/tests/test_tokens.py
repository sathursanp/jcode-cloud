from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from api import tokens


FIXTURES = Path(__file__).parent / "fixtures"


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
