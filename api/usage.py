from __future__ import annotations

import json
import logging
import math
import os
import re
import subprocess
import threading
import time
from typing import Any, Callable

try:
    from . import antigravity_usage
    from .config import DEFAULT_RUNTIME_DIR, settings
except ImportError:  # pragma: no cover - supports `cd api` local imports
    import antigravity_usage
    from config import DEFAULT_RUNTIME_DIR, settings


JCODE_BIN = settings.jcode_bin
USER_HOME = settings.user_home
MAC_USAGE_PATH = settings.mac_usage_path
USAGE_CACHE_SECS = settings.usage_cache_secs
RUNTIME_DIR = os.environ.get("JCODE_RUNTIME_DIR", DEFAULT_RUNTIME_DIR)

EXPECTED = (
    ("chatgpt", "ChatGPT", "subscription", ("chatgpt",)),
    ("deepseek", "DeepSeek", "api", ("deepseek",)),
    ("claude", "Claude", "subscription", ("claude", "anthropic")),
)

logger = logging.getLogger(__name__)

_usage_lock = threading.Lock()
_usage_compute_lock = threading.Lock()
_usage_cache: dict[str, Any] = {"at": 0.0, "payload": None}
_usage_refreshing = False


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
) -> dict:
    """Preserve the old provider selection and source fallback behavior."""
    reported_data = reported_data if isinstance(reported_data, dict) else {}
    reported = reported_data.get("providers", [])
    mac_reported = mac_reported if isinstance(mac_reported, list) else []
    providers = []
    for provider_id, label, _kind, fragments in EXPECTED:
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


def _run_jcode_usage() -> dict:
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
    return merge_provider_reports(data, _read_mac_providers())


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


def _build_usage() -> dict:
    legacy = _run_jcode_usage()
    payload = usage_from_legacy(legacy)
    payload["providers"].append(
        antigravity_usage.antigravity_provider(last_used=_antigravity_last_used(legacy))
    )
    return payload


def _store_usage_snapshot() -> dict:
    payload = _build_usage()
    with _usage_lock:
        _usage_cache["payload"] = payload
        _usage_cache["at"] = time.time()
    return payload


def _refresh_usage_in_background() -> None:
    global _usage_refreshing
    try:
        _store_usage_snapshot()
    except Exception:
        # Keep serving the previous payload; the next stale read retries.
        logger.exception("Background usage refresh failed")
    finally:
        with _usage_lock:
            _usage_refreshing = False


def _start_usage_refresh() -> None:
    """Single-flight: at most one background rebuild is ever in flight."""
    global _usage_refreshing
    with _usage_lock:
        if _usage_refreshing:
            return
        _usage_refreshing = True
    try:
        threading.Thread(
            target=_refresh_usage_in_background, name="usage-refresh", daemon=True
        ).start()
    except RuntimeError:
        with _usage_lock:
            _usage_refreshing = False
        raise


def get_usage(force: bool = False) -> dict:
    """Serve the cached payload; stale payloads refresh in the background.

    Only a cold cache or an explicit `force` (`refresh=1`) builds synchronously.
    """
    with _usage_lock:
        payload = _usage_cache["payload"]
        aged = time.time() - _usage_cache["at"] > USAGE_CACHE_SECS
    if force or payload is None:
        with _usage_compute_lock:
            # Re-check under the compute lock: a concurrent cold caller may have built it.
            with _usage_lock:
                payload = _usage_cache["payload"]
            if force or payload is None:
                return _store_usage_snapshot()
        return payload
    if aged:
        _start_usage_refresh()
    return payload


def clear_cache() -> None:
    global _usage_refreshing
    with _usage_lock:
        _usage_cache.update(at=0.0, payload=None)
        _usage_refreshing = False
