from __future__ import annotations

import dataclasses
import json
import os

from datetime import datetime, timezone

from api import antigravity_usage, usage

NOW = 1_791_000_000.0  # fixed clock for reset_in math

QUOTA_FIXTURE = {
    "groups": [
        {
            "displayName": "Gemini Models",
            "buckets": [
                {
                    "bucketId": "gemini-weekly",
                    "window": "weekly",
                    "resetTime": "2026-10-12T07:03:57Z",
                    "remainingFraction": 0.9268,
                },
                {
                    "bucketId": "gemini-5h",
                    "window": "5h",
                    "resetTime": "2026-10-12T03:27:36Z",
                    "remainingFraction": 0.9797,
                },
            ],
        },
        {
            "displayName": "Claude and GPT models",
            "buckets": [
                {
                    "bucketId": "3p-weekly",
                    "window": "weekly",
                    "resetTime": "2026-10-11T12:00:00Z",
                },
                {
                    "bucketId": "3p-5h",
                    "window": "5h",
                    "resetTime": "2026-10-11T00:45:00Z",
                    "remainingFraction": 0.5,
                },
            ],
        },
    ]
}

LOAD_FIXTURE = {
    "currentTier": {"name": "Free"},
    "paidTier": {"name": "Google AI Pro"},
}


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self.payload = payload

    def json(self):
        return self.payload


class FakeClient:
    def __init__(self, quota=None, load=None, quota_status=200, load_status=200):
        self.quota = quota if quota is not None else FakeResponse(quota_status, QUOTA_FIXTURE)
        self.load = load if load is not None else FakeResponse(load_status, LOAD_FIXTURE)
        self.calls = []
        self.closed = False

    def post(self, url, *, headers, json=None):
        self.calls.append((url, headers, json))
        if url == antigravity_usage.QUOTA_URL:
            return self.quota
        return self.load

    def close(self):
        self.closed = True


def _write_login(auth_dir, *, expired="2026-10-11T23:54:36Z", email="kerusanp@gmail.com"):
    auth_dir.mkdir(parents=True, exist_ok=True)
    path = auth_dir / "antigravity-kerusanp@gmail.com.json"
    path.write_text(
        json.dumps(
            {
                "access_token": "test-only-access-token",
                "email": email,
                "expired": expired,
                "refresh_token": "test-only-refresh-token",
                "type": "antigravity",
            }
        ),
        encoding="utf-8",
    )
    return path


def test_fixture_maps_gemini_windows_and_excludes_third_party_group(tmp_path):
    _write_login(tmp_path)
    client = FakeClient()

    result = antigravity_usage.antigravity_provider(
        client, auth_dir=str(tmp_path), now=lambda: NOW
    )

    assert result["id"] == "antigravity"
    assert result["name"] == "Antigravity"
    assert result["kind"] == "subscription"
    assert result["source"] == "live"
    assert result["missing"] is False
    assert result["error"] is None
    assert result["legacy"] == {}
    assert result["last_used"] is None
    assert result["provider_name"] == "Antigravity (k***p@gmail.com)"
    assert result["extra_info"] == [["Plan", "Google AI Pro"]]

    windows = result["windows"]
    # the Claude/GPT (3p-) group is dropped; only the Gemini windows remain
    assert [w["label"] for w in windows] == [
        "Gemini weekly",
        "Gemini 5-hour",
    ]
    assert [w["group"] for w in windows] == ["Gemini Models", "Gemini Models"]
    assert [w["window"] for w in windows] == ["weekly", "5h"]
    assert all("3p-" not in w["legacy"]["bucketId"] for w in windows)
    assert windows[0]["percent_left"] == 92.7
    assert windows[0]["percent_used"] == 7.3
    assert windows[1]["percent_left"] == 98.0
    assert windows[1]["percent_used"] == 2.0
    assert windows[0]["resets_at"] == "2026-10-12T07:03:57Z"

    # reset_in is compact relative to the injected clock
    from datetime import datetime

    def expect(ts):
        remaining = int(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() - NOW)
        days, rem = divmod(remaining, 86400)
        hours, rem = divmod(rem, 3600)
        minutes = rem // 60
        if days:
            return f"{days}d {hours}h"
        if hours:
            return f"{hours}h {minutes}m"
        return f"{minutes}m"

    assert windows[0]["reset_in"] == expect("2026-10-12T07:03:57Z")
    assert windows[1]["reset_in"] == expect("2026-10-12T03:27:36Z")

    # sub-hour resets render as minutes only
    short = {"resetTime": "2026-10-01T00:45:00Z", "window": "5h", "remainingFraction": 1}
    soon = antigravity_usage._windows(
        {"groups": [{"displayName": "X Models", "buckets": [short]}]},
        lambda: datetime(2026, 10, 1, 0, 45, tzinfo=timezone.utc).timestamp() - 60 * 27,
    )
    assert soon[0]["reset_in"] == "27m"

    # request shape: bearer header, JSON body, quota then plan
    quota_url, quota_headers, quota_body = client.calls[0]
    assert quota_url == antigravity_usage.QUOTA_URL
    assert quota_headers["Authorization"] == "Bearer test-only-access-token"
    assert quota_headers["User-Agent"] == "antigravity/1.0"
    assert quota_headers["Content-Type"] == "application/json"
    assert quota_body == {}
    plan_url, _, plan_body = client.calls[1]
    assert plan_url == antigravity_usage.LOAD_URL
    assert plan_body == {"metadata": {"ideType": "ANTIGRAVITY"}}


def test_plan_falls_back_to_current_tier_and_failure_is_non_fatal(tmp_path):
    _write_login(tmp_path)
    client = FakeClient(load=FakeResponse(500, {}))
    result = antigravity_usage.antigravity_provider(
        client, auth_dir=str(tmp_path), now=lambda: NOW
    )
    assert result["error"] is None
    assert result["extra_info"] == []
    assert len(result["windows"]) == 2

    client = FakeClient(load=FakeResponse(200, {"currentTier": {"name": "Free"}}))
    result = antigravity_usage.antigravity_provider(
        client, auth_dir=str(tmp_path), now=lambda: NOW
    )
    assert result["extra_info"] == [["Plan", "Free"]]


def test_third_party_buckets_dropped_even_when_group_is_renamed():
    payload = {
        "groups": [
            {
                "displayName": "Renamed group",
                "buckets": [
                    {"bucketId": "3p-5h", "window": "5h", "remainingFraction": 0.1},
                ],
            },
            {
                "displayName": "Gemini Models",
                "buckets": [
                    {"bucketId": "gemini-5h", "window": "5h", "remainingFraction": 0.5},
                    {"bucketId": "3p-weekly", "window": "weekly", "remainingFraction": 0.2},
                ],
            },
            {
                "displayName": "Claude Opus",
                "buckets": [
                    {"bucketId": "opus-5h", "window": "5h", "remainingFraction": 0.3},
                ],
            },
        ]
    }
    windows = antigravity_usage._windows(payload, lambda: NOW)
    assert [w["label"] for w in windows] == ["Gemini 5-hour"]


def test_expired_token_reports_error_without_http_call(tmp_path):
    _write_login(tmp_path, expired="2020-01-01T00:00:00Z")
    client = FakeClient()

    result = antigravity_usage.antigravity_provider(
        client, auth_dir=str(tmp_path), now=lambda: NOW
    )

    assert result["error"] == "proxy token expired; refreshes on next proxy use"
    assert result["windows"] == []
    assert client.calls == []


def test_401_reports_expired_error(tmp_path):
    _write_login(tmp_path)
    client = FakeClient(quota=FakeResponse(401, {"error": "unauthorized"}))

    result = antigravity_usage.antigravity_provider(
        client, auth_dir=str(tmp_path), now=lambda: NOW
    )

    assert result["error"] == "proxy token expired; refreshes on next proxy use"
    assert result["windows"] == []
    assert len(client.calls) == 1  # no plan call after a failed quota call


def test_other_http_failure_is_short_error_not_raised(tmp_path):
    _write_login(tmp_path)
    client = FakeClient(quota=FakeResponse(503, {}))
    result = antigravity_usage.antigravity_provider(
        client, auth_dir=str(tmp_path), now=lambda: NOW
    )
    assert result["error"] == "quota request failed (HTTP 503)"
    assert result["windows"] == []


def test_missing_auth_dir_reports_error_without_http_call(tmp_path):
    client = FakeClient()
    result = antigravity_usage.antigravity_provider(
        client, auth_dir=str(tmp_path / "missing"), now=lambda: NOW
    )
    assert result["error"].startswith("proxy login unavailable")
    assert result["windows"] == []
    assert result["provider_name"] == "Antigravity"
    assert client.calls == []


def test_auth_file_is_never_written(tmp_path):
    path = _write_login(tmp_path)
    before = path.read_bytes()
    stat_before = os.stat(path)

    antigravity_usage.antigravity_provider(
        FakeClient(), auth_dir=str(tmp_path), now=lambda: NOW
    )
    antigravity_usage.antigravity_provider(
        FakeClient(quota=FakeResponse(401, {})), auth_dir=str(tmp_path), now=lambda: NOW
    )

    stat_after = os.stat(path)
    assert path.read_bytes() == before
    assert stat_after.st_mtime_ns == stat_before.st_mtime_ns
    assert stat_after.st_size == stat_before.st_size


def test_default_auth_dir_comes_from_settings(tmp_path, monkeypatch):
    _write_login(tmp_path)
    monkeypatch.setattr(
        antigravity_usage,
        "settings",
        dataclasses.replace(antigravity_usage.settings, antigravity_auth_dir=str(tmp_path)),
    )
    result = antigravity_usage.antigravity_provider(FakeClient(), now=lambda: NOW)
    assert len(result["windows"]) == 2


def test_get_usage_includes_antigravity_and_reuses_cache(monkeypatch):
    legacy = {
        "providers": [
            {
                "provider_name": "Antigravity Cliproxy (k***p@gmail.com)",
                "limits": [],
                "extra_info": [["Last used", "3h ago"]],
            }
        ],
        "fetched_at": 1,
    }
    calls = []

    def fake_jcode_usage():
        return legacy

    def fake_antigravity(http_client=None, *, auth_dir=None, last_used=None, now=None):
        calls.append(last_used)
        return {
            "id": "antigravity",
            "name": "Antigravity",
            "kind": "subscription",
            "source": "live",
            "windows": [],
            "last_used": last_used,
            "provider_name": "Antigravity (k***p@gmail.com)",
            "extra_info": [],
            "missing": False,
            "error": None,
            "legacy": {},
        }

    monkeypatch.setattr(usage, "_run_jcode_usage", fake_jcode_usage)
    monkeypatch.setattr(usage.antigravity_usage, "antigravity_provider", fake_antigravity)
    usage.clear_cache()
    try:
        first = usage.get_usage()
        second = usage.get_usage()
        assert first is second
        assert calls == ["3h ago"]
        ids = [p["id"] for p in first["providers"]]
        assert ids[-1] == "antigravity"
        assert first["providers"][-1]["last_used"] == "3h ago"

        usage.get_usage(force=True)
        assert len(calls) == 2
    finally:
        usage.clear_cache()
