from __future__ import annotations

import json
import math
import os
import re
import subprocess
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

try:
    from . import antigravity_usage
    from .config import DEFAULT_RUNTIME_DIR, settings
except ImportError:  # pragma: no cover - supports `cd api` local imports
    import antigravity_usage
    from config import DEFAULT_RUNTIME_DIR, settings


ZAI_QUOTA_URL = "https://api.z.ai/api/monitor/usage/quota/limit"
JCODE_BIN = settings.jcode_bin
USER_HOME = settings.user_home
MAC_USAGE_PATH = settings.mac_usage_path
ZHIPU_ENV_PATH = settings.zai_env
USAGE_TTL_SECS = settings.usage_ttl_secs
RUNTIME_DIR = os.environ.get("JCODE_RUNTIME_DIR", DEFAULT_RUNTIME_DIR)

# Sentinel for fetch_zai_quota: resolve the key from env/env-file.
UNSET = object()

EXPECTED = (
    ("chatgpt", "ChatGPT", "subscription", ("chatgpt",)),
    ("zai", "Z.AI", "coding_plan", ("z.a", "zai", "zhipu")),
    ("deepseek", "DeepSeek", "api", ("deepseek",)),
    ("claude", "Claude", "subscription", ("claude", "anthropic")),
)

_usage_lock = threading.Lock()
_usage_cache: dict[str, Any] = {"at": 0.0, "payload": None}


def _match(reported: Any, fragments: tuple[str, ...]) -> dict | None:
    for provider in reported if isinstance(reported, list) else []:
        if not isinstance(provider, dict):
            continue
        name = str(provider.get("provider_name") or "").lower()
        if any(fragment in name for fragment in fragments):
            return provider
    return None


def _match_claude(providers: list) -> dict | None:
    candidates = []
    for provider in providers if isinstance(providers, list) else []:
        if not isinstance(provider, dict):
            continue
        name = str(provider.get("provider_name") or "")
        billing_name = re.sub(r"\([^)]*@[^)]*\)", "", name).lower()
        auth_method = " ".join(
            (str(provider.get("method") or ""), str(provider.get("auth_method") or ""))
        ).lower()
        if not any(alias in billing_name for alias in ("claude", "anthropic")):
            continue
        if re.search(r"\bapi\b", billing_name) or re.search(r"\bapi\b", auth_method):
            continue
        candidates.append(provider)
    return next(
        (provider for provider in candidates if "claude" in str(provider.get("provider_name") or "").lower()),
        candidates[0] if candidates else None,
    )


def _match_expected(provider_id: str, providers: list, fragments: tuple[str, ...]) -> dict | None:
    return _match_claude(providers) if provider_id == "claude" else _match(providers, fragments)


def _without_local_spend(provider: dict) -> dict:
    result = dict(provider)
    extra_info = result.get("extra_info")
    if isinstance(extra_info, list):
        result["extra_info"] = [
            entry
            for entry in extra_info
            if not (
                isinstance(entry, (list, tuple))
                and entry
                and "local spend" in str(entry[0]).lower()
            )
        ]
    return result


def _zai_api_key(env_path: str | None = None) -> str | None:
    key = os.environ.get("ZHIPU_API_KEY")
    if key:
        return key
    try:
        with open(env_path or ZHIPU_ENV_PATH, "r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line.startswith("ZHIPU_API_KEY="):
                    return line.split("=", 1)[1].strip() or None
    except (OSError, UnicodeError):
        pass
    return None


def _clamp_percent(value: Any) -> float | None:
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(value):
        return None
    return max(0.0, min(100.0, value))


def percent_left(percent_used: Any) -> float:
    """Return the remaining percentage used by the old dashboard bars."""
    used = _clamp_percent(percent_used)
    return 100.0 if used is None else 100.0 - used


def _reset_in(reset_at: datetime, now: Callable[[], float]) -> str:
    remaining = max(0, int(reset_at.timestamp() - now()))
    days, remaining = divmod(remaining, 86400)
    hours, remaining = divmod(remaining, 3600)
    minutes = remaining // 60
    return f"{days}d {hours}h" if days else f"{hours}h {minutes}m"


def resolve_zai_api_key() -> str | None:
    """Resolve the Z.AI key from ambient env, then the env file."""
    return _zai_api_key()


def fetch_zai_quota(
    client: Any = None,
    *,
    api_key: str | None | object = UNSET,
    now: Callable[[], float] | None = None,
) -> dict | None:
    """Fetch and normalize the live Z.AI coding-plan quota.

    An explicit ``api_key=None`` means no key: skip the fetch entirely. Pass
    ``api_key=UNSET`` (or omit) to resolve from env/env-file. A caller-supplied
    httpx-compatible client is never closed, which keeps the boundary easy to
    stub without putting credentials in tests.
    """
    if api_key is None or api_key is False:
        key = None
    elif api_key is UNSET:
        key = resolve_zai_api_key()
    else:
        key = api_key or resolve_zai_api_key()
    if not key:
        return None
    owned_client = client is None
    client = client or httpx.Client(timeout=10.0)
    now = now or time.time
    try:
        response = client.get(ZAI_QUOTA_URL, headers={"Authorization": key})
        if getattr(response, "status_code", 200) != 200:
            return None
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("code") != 200:
            return None
        if payload.get("success") is False:
            return None
        data = payload.get("data")
        raw_limits = data.get("limits") if isinstance(data, dict) else None
        if not isinstance(raw_limits, list):
            return None

        names = {(3, 5): "5-hour window", (6, 1): "Weekly window"}
        limits = []
        for raw in raw_limits:
            if not isinstance(raw, dict):
                continue
            try:
                name = names.get((int(raw.get("unit")), int(raw.get("number"))))
            except (TypeError, ValueError, OverflowError):
                continue
            used = _clamp_percent(raw.get("percentage"))
            if not name or used is None:
                continue
            limit = {
                "name": name,
                "usage_percent": used,
            }
            if raw.get("nextResetTime") is not None:
                try:
                    reset_at = datetime.fromtimestamp(
                        float(raw["nextResetTime"]) / 1000, timezone.utc
                    )
                    limit["resets_at"] = reset_at.isoformat().replace("+00:00", "Z")
                    limit["reset_in"] = _reset_in(reset_at, now)
                except (TypeError, ValueError, OverflowError, OSError):
                    pass
            limits.append(limit)
        extra_info = []
        if isinstance(data, dict) and isinstance(data.get("level"), str) and data["level"]:
            extra_info.append(["Plan", data["level"]])
        return {
            "provider_name": "Z.AI (coding plan)",
            "limits": limits,
            "extra_info": extra_info,
            "error": None,
        }
    except Exception:
        return None
    finally:
        if owned_client:
            try:
                client.close()
            except Exception:
                pass


def _zai_live_report(client: Any = None) -> dict | None:
    return fetch_zai_quota(client)


def _read_mac_providers() -> list:
    try:
        with open(MAC_USAGE_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data.get("providers", []) if isinstance(data, dict) else []
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return []


def merge_provider_reports(
    reported_data: dict | None,
    mac_reported: list | None = None,
    zai_report: dict | None = None,
) -> dict:
    """Preserve the old provider selection and source fallback behavior."""
    reported_data = reported_data if isinstance(reported_data, dict) else {}
    reported = reported_data.get("providers", [])
    mac_reported = mac_reported if isinstance(mac_reported, list) else []
    providers = []
    for provider_id, label, _kind, fragments in EXPECTED:
        if label == "Z.AI" and zai_report:
            live = dict(zai_report)
            live["missing"] = False
            live["source"] = "live"
            for old in (
                _match_expected(provider_id, reported, fragments),
                _match_expected(provider_id, mac_reported, fragments),
            ):
                if not old:
                    continue
                last_used = [
                    entry
                    for entry in _without_local_spend(old).get("extra_info", [])
                    if (
                        isinstance(entry, (list, tuple))
                        and entry
                        and str(entry[0]).lower() == "last used"
                    )
                ]
                if last_used:
                    live.setdefault("extra_info", []).extend(last_used)
                    break
            providers.append(live)
            continue

        match = _match_expected(provider_id, reported, fragments)
        if match:
            provider = _without_local_spend(match)
            providers.append(provider)
            continue
        mac_match = _match_expected(provider_id, mac_reported, fragments)
        if mac_match:
            provider = _without_local_spend(mac_match)
            provider["missing"] = False
            provider["source"] = "mac"
            providers.append(provider)
            continue
        providers.append(
            {
                "provider_name": label,
                "limits": [],
                "extra_info": [["Status", "no data reported by jcode usage"]],
                "missing": True,
                "source": "none",
                "error": reported_data.get("error"),
            }
        )
    result = {"providers": providers, "fetched_at": int(time.time())}
    if reported_data.get("error"):
        result["error"] = reported_data["error"]
    return result


def _run_jcode_usage(zai_client: Any = None) -> dict:
    env = dict(os.environ)
    env["JCODE_RUNTIME_DIR"] = RUNTIME_DIR
    if USER_HOME:
        env["HOME"] = USER_HOME
    try:
        proc = subprocess.run(
            [JCODE_BIN, "usage", "--json"],
            capture_output=True,
            text=True,
            timeout=90,
            env=env,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return merge_provider_reports({"error": str(exc)}, _read_mac_providers())
    if proc.returncode != 0:
        return merge_provider_reports(
            {"error": (proc.stderr or "jcode usage failed").strip()[:500]},
            _read_mac_providers(),
        )
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        return merge_provider_reports(
            {"error": f"unparseable usage output: {exc}"}, _read_mac_providers()
        )
    live = _zai_live_report(zai_client)
    return merge_provider_reports(data, _read_mac_providers(), live)


def _last_used(extra_info: Any) -> str | None:
    for entry in extra_info if isinstance(extra_info, list) else []:
        if (
            isinstance(entry, (list, tuple))
            and len(entry) > 1
            and str(entry[0]).lower() == "last used"
        ):
            return str(entry[1])
    return None


def _usage_windows(provider: dict) -> list[dict]:
    windows = []
    for raw in provider.get("limits", []) if isinstance(provider.get("limits"), list) else []:
        if not isinstance(raw, dict):
            continue
        used = _clamp_percent(raw.get("usage_percent", raw.get("percent_used")))
        if used is None:
            continue
        windows.append(
            {
                "label": str(raw.get("name") or "window"),
                "percent_used": used,
                "percent_left": percent_left(used),
                "resets_at": raw.get("resets_at"),
                "reset_in": raw.get("reset_in"),
                "legacy": raw,
            }
        )
    return windows


def usage_from_legacy(legacy: dict) -> dict:
    providers = []
    for provider_id, label, kind, fragments in EXPECTED:
        old = _match_expected(provider_id, legacy.get("providers", []), fragments)
        old = old or {
            "provider_name": label,
            "limits": [],
            "extra_info": [],
            "missing": True,
            "source": "none",
            "error": legacy.get("error"),
        }
        extra_info = old.get("extra_info", [])
        providers.append(
            {
                "id": provider_id,
                "name": label,
                "kind": kind,
                "source": old.get("source") or ("none" if old.get("missing") else "jcode"),
                "windows": _usage_windows(old),
                "last_used": _last_used(extra_info),
                "provider_name": old.get("provider_name"),
                "extra_info": extra_info if isinstance(extra_info, list) else [],
                "missing": bool(old.get("missing", False)),
                "error": old.get("error"),
                "legacy": old,
            }
        )
    return {
        "providers": providers,
        "fetched_at": int(legacy.get("fetched_at") or time.time()),
        "error": legacy.get("error"),
    }


def _antigravity_last_used(legacy: dict) -> str | None:
    for provider in legacy.get("providers", []) if isinstance(legacy.get("providers"), list) else []:
        if not isinstance(provider, dict):
            continue
        if "antigravity cliproxy" in str(provider.get("provider_name") or "").lower():
            return _last_used(provider.get("extra_info"))
    return None


def _build_usage(zai_client: Any = None) -> dict:
    legacy = _run_jcode_usage(zai_client)
    payload = usage_from_legacy(legacy)
    payload["providers"].append(
        antigravity_usage.antigravity_provider(last_used=_antigravity_last_used(legacy))
    )
    return payload


def get_usage(force: bool = False, zai_client: Any = None) -> dict:
    with _usage_lock:
        fresh = _usage_cache["payload"] is not None
        aged = time.time() - _usage_cache["at"] > USAGE_TTL_SECS
        if force or not fresh or aged:
            _usage_cache["payload"] = _build_usage(zai_client)
            _usage_cache["at"] = time.time()
        return _usage_cache["payload"]


def clear_cache() -> None:
    with _usage_lock:
        _usage_cache.update(at=0.0, payload=None)
