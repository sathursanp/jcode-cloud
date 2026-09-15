from __future__ import annotations

import json
from pathlib import Path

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
