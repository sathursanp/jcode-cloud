from __future__ import annotations

from api import usage


class FakeResponse:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


class FakeClient:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def get(self, url, *, headers):
        self.calls.append((url, headers))
        return FakeResponse(self.payload)


def test_zai_quota_maps_windows_and_remaining_percentage():
    client = FakeClient(
        {
            "code": 200,
            "success": True,
            "data": {
                "level": "lite",
                "limits": [
                    {"unit": 3, "number": 5, "percentage": 12.5, "nextResetTime": 2000000000000},
                    {"unit": 6, "number": 1, "percentage": 101, "nextResetTime": 2000000000000},
                    {"unit": 3, "number": 99, "percentage": 1},
                ],
            },
        }
    )
    result = usage.fetch_zai_quota(client, api_key="test-only-key", now=lambda: 1_900_000_000)

    assert client.calls == [
        (usage.ZAI_QUOTA_URL, {"Authorization": "test-only-key"})
    ]
    assert [window["name"] for window in result["limits"]] == [
        "5-hour window",
        "Weekly window",
    ]
    assert result["limits"][0]["usage_percent"] == 12.5
    assert result["limits"][1]["usage_percent"] == 100.0
    assert usage.usage_from_legacy({"providers": [result]})["providers"][1]["windows"][0]["percent_left"] == 87.5
    assert result["extra_info"] == [["Plan", "lite"]]


def test_zai_fetch_without_key_falls_back_without_network(monkeypatch):
    monkeypatch.delenv("ZHIPU_API_KEY", raising=False)
    client = FakeClient({})
    assert usage.fetch_zai_quota(client, api_key=None) is None
    assert client.calls == []


def test_zai_key_resolution_absent_when_env_and_file_missing(monkeypatch, tmp_path):
    monkeypatch.delenv("ZHIPU_API_KEY", raising=False)
    monkeypatch.setattr(usage, "ZHIPU_ENV_PATH", str(tmp_path / "missing.env"))
    assert usage.resolve_zai_api_key() is None
    # And with UNSET semantics the fetch is skipped entirely when unresolved:
    client = FakeClient({})
    assert usage.fetch_zai_quota(client) is None
    assert client.calls == []


def test_provider_fallback_preserves_last_used_and_removes_local_spend():
    merged = usage.merge_provider_reports(
        {
            "providers": [
                {
                    "provider_name": "Z.AI (coding plan)",
                    "limits": [],
                    "extra_info": [["Last used", "2h ago"], ["Local spend", "ignore"]],
                }
            ]
        },
        [
            {
                "provider_name": "DeepSeek (API key)",
                "limits": [],
                "extra_info": [["Balance", "3 USD"]],
            }
        ],
        zai_report=None,
    )

    zai = next(item for item in merged["providers"] if "Z.AI" in item["provider_name"])
    deepseek = next(item for item in merged["providers"] if "DeepSeek" in item["provider_name"])
    assert "source" not in zai
    assert zai["extra_info"] == [["Last used", "2h ago"]]
    assert deepseek["source"] == "mac"


def test_percent_left_is_clamped_like_the_old_dashboard():
    assert usage.percent_left(-10) == 100.0
    assert usage.percent_left(None) == 100.0
    assert usage.percent_left(30) == 70.0
    assert usage.percent_left(120) == 0.0


def test_claude_subscription_matches_anthropic_alias_but_not_api_key_fallback():
    merged = usage.merge_provider_reports(
        {
            "providers": [
                {
                    "provider_name": "Anthropic API key",
                    "limits": [{"name": "API window", "usage_percent": 1}],
                    "extra_info": [],
                },
                {
                    "provider_name": "Anthropic (Claude)",
                    "limits": [{"name": "5-hour window", "usage_percent": 35}],
                    "extra_info": [["Last used", "1h ago"]],
                },
            ]
        }
    )
    claude = next(
        item
        for item in merged["providers"]
        if "claude" in item["provider_name"].lower()
    )

    assert claude["provider_name"] == "Anthropic (Claude)"
    assert claude["limits"][0]["name"] == "5-hour window"
    normalized = usage.usage_from_legacy(merged)
    claude_usage = next(item for item in normalized["providers"] if item["id"] == "claude")
    assert claude_usage["missing"] is False
    assert claude_usage["kind"] == "subscription"
    assert claude_usage["windows"][0]["label"] == "5-hour window"
    assert claude_usage["last_used"] == "1h ago"


def test_claude_subscription_uses_mac_fallback_and_surfaces_missing_error():
    fallback = usage.merge_provider_reports(
        {"error": "usage command failed"},
        [
            {
                "provider_name": "Claude (subscription)",
                "limits": [{"name": "Weekly window", "usage_percent": 20}],
                "extra_info": [],
            }
        ],
    )
    claude = next(
        item
        for item in fallback["providers"]
        if "claude" in item["provider_name"].lower()
    )
    assert claude["provider_name"] == "Claude (subscription)"
    assert claude["missing"] is False
    assert claude["source"] == "mac"

    missing = usage.merge_provider_reports({"error": "usage command failed"}, [])
    claude = next(item for item in missing["providers"] if item["provider_name"] == "Claude")
    assert claude["missing"] is True
    assert claude["error"] == "usage command failed"


def test_claude_subscription_error_is_not_replaced_by_anthropic_api_key_data():
    merged = usage.merge_provider_reports(
        {
            "providers": [
                {
                    "provider_name": "Claude (subscription)",
                    "limits": [],
                    "extra_info": [],
                    "error": "OAuth session expired",
                }
            ]
        },
        [
            {
                "provider_name": "Anthropic API key",
                "limits": [{"name": "API window", "usage_percent": 1}],
                "extra_info": [],
            }
        ],
    )
    claude = next(
        item
        for item in merged["providers"]
        if "claude" in item["provider_name"].lower()
    )

    assert claude["provider_name"] == "Claude (subscription)"
    assert claude["error"] == "OAuth session expired"
    assert claude.get("source") != "mac"


def test_claude_subscription_account_identifier_may_contain_api():
    report = usage.merge_provider_reports(
        {
            "providers": [
                {
                    "provider_name": "Anthropic (Claude) (api.user@example.test)",
                    "limits": [],
                    "extra_info": [],
                }
            ]
        }
    )
    claude = next(
        item
        for item in report["providers"]
        if item["provider_name"].startswith("Anthropic (Claude)")
    )

    normalized = usage.usage_from_legacy(report)
    claude = next(item for item in normalized["providers"] if item["id"] == "claude")

    assert claude["missing"] is False
    assert claude["provider_name"] == "Anthropic (Claude) (api.user@example.test)"
