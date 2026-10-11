from __future__ import annotations

from api import usage


def test_provider_fallback_preserves_last_used_and_removes_local_spend():
    merged = usage.merge_provider_reports(
        {
            "providers": [
                {
                    "provider_name": "ChatGPT (plus)",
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
    )

    chatgpt = next(item for item in merged["providers"] if "ChatGPT" in item["provider_name"])
    deepseek = next(item for item in merged["providers"] if "DeepSeek" in item["provider_name"])
    assert "source" not in chatgpt
    assert chatgpt["extra_info"] == [["Last used", "2h ago"]]
    assert deepseek["source"] == "mac"


def test_zai_is_not_part_of_the_usage_payload():
    merged = usage.merge_provider_reports({"providers": []})
    assert "zai" not in [provider_id for provider_id, _l, _k, _f in usage.EXPECTED]
    assert all(provider["provider_name"] != "Z.AI" for provider in merged["providers"])
    assert not hasattr(usage, "fetch_zai_quota")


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
