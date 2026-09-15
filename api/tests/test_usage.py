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
