from __future__ import annotations

import glob
import json
import math
import os
import time
from datetime import datetime, timezone
from typing import Any, Callable

import httpx

try:
    from .config import settings
except ImportError:  # pragma: no cover - supports `cd api` local imports
    from config import settings


QUOTA_URL = "https://cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary"
LOAD_URL = "https://cloudcode-pa.googleapis.com/v1internal:loadCodeAssist"
TIMEOUT_SECS = 15.0
USER_AGENT = "antigravity/1.0"
EXPIRED_ERROR = "proxy token expired; refreshes on next proxy use"
WINDOW_SHORT = {"weekly": "weekly", "5h": "5-hour"}


def _short_error(message: str) -> str:
    return " ".join(str(message).split())[:200]


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _mask_email(email: str) -> str:
    local, sep, domain = email.partition("@")
    if not sep or not local:
        return email
    if len(local) <= 2:
        masked = local[0] + "***"
    else:
        masked = local[0] + "***" + local[-1]
    return f"{masked}@{domain}"


def _reset_in(reset_at: datetime, now: Callable[[], float]) -> str:
    """Compact relative time: '6d 23h', '8h 4m', or '45m'."""
    remaining = max(0, int(reset_at.timestamp() - now()))
    days, remaining = divmod(remaining, 86400)
    hours, remaining = divmod(remaining, 3600)
    minutes = remaining // 60
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def _load_login(auth_dir: str) -> dict:
    """Read the proxy login file. Read-only: the file is never written."""
    paths = sorted(glob.glob(os.path.join(auth_dir, "antigravity-*.json")))
    if not paths:
        raise FileNotFoundError("proxy login file not found")
    with open(paths[0], "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("proxy login file is not an object")
    return data


def _group_label(display_name: str) -> str:
    name = display_name.strip()
    for suffix in (" Models", " models"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return name or display_name


THIRD_PARTY_BUCKET_PREFIX = "3p-"
THIRD_PARTY_GROUP_MARKERS = ("claude", "gpt")


def _is_third_party_group(display: str) -> bool:
    lowered = display.lower()
    return any(marker in lowered for marker in THIRD_PARTY_GROUP_MARKERS)


def _is_third_party_bucket(bucket: dict) -> bool:
    return str(bucket.get("bucketId") or "").startswith(THIRD_PARTY_BUCKET_PREFIX)


def _windows(payload: dict, now: Callable[[], float]) -> list[dict]:
    """Gemini-only windows. Third-party (Claude/GPT) buckets are dropped by id
    prefix, and by group name as a fallback in case the ids are renamed."""
    windows = []
    groups = payload.get("groups") if isinstance(payload.get("groups"), list) else []
    for group in groups:
        if not isinstance(group, dict):
            continue
        display = str(group.get("displayName") or "")
        if _is_third_party_group(display):
            continue
        short = _group_label(display)
        buckets = group.get("buckets") if isinstance(group.get("buckets"), list) else []
        for bucket in buckets:
            if not isinstance(bucket, dict):
                continue
            if _is_third_party_bucket(bucket):
                continue
            window = str(bucket.get("window") or bucket.get("bucketId") or "window")
            raw_fraction = bucket.get("remainingFraction")
            if raw_fraction is None:
                fraction = 1.0
            else:
                fraction = float(raw_fraction)
                if not math.isfinite(fraction):
                    raise ValueError("non-finite remainingFraction")
                fraction = max(0.0, min(1.0, fraction))
            left = round(fraction * 100, 1)
            used = round(100 - left, 1)
            reset_time = bucket.get("resetTime")
            reset_at = _parse_time(reset_time)
            short_window = WINDOW_SHORT.get(window, window)
            windows.append(
                {
                    "label": f"{short} {short_window}",
                    "group": display,
                    "window": window,
                    "percent_used": used,
                    "percent_left": left,
                    "resets_at": reset_time if isinstance(reset_time, str) else None,
                    "reset_in": _reset_in(reset_at, now) if reset_at else None,
                    "legacy": bucket,
                }
            )
    return windows


def _plan(payload: dict) -> str | None:
    for key in ("paidTier", "currentTier"):
        tier = payload.get(key)
        if isinstance(tier, dict) and tier.get("name"):
            return str(tier["name"])
    return None


def _provider(
    *,
    provider_name: str | None,
    windows: list[dict],
    extra_info: list[list[Any]],
    last_used: str | None,
    error: str | None,
) -> dict:
    return {
        "id": "antigravity",
        "name": "Antigravity",
        "kind": "subscription",
        "source": "live",
        "windows": windows,
        "last_used": last_used,
        "provider_name": provider_name,
        "extra_info": extra_info,
        "missing": False,
        "error": error,
        "legacy": {},
    }


def antigravity_provider(
    http_client: Any = None,
    *,
    auth_dir: str | None = None,
    last_used: str | None = None,
    now: Callable[[], float] | None = None,
) -> dict:
    """Return the Antigravity usage provider. Never raises.

    Reads the proxy's current access token (never refreshes it) and calls the
    Cloud Code quota summary. A caller-supplied client is never closed.
    """
    now = now or time.time
    email = None
    provider_name = "Antigravity"
    try:
        login = _load_login(auth_dir or settings.antigravity_auth_dir)
        email = str(login.get("email") or "") or None
        if email:
            provider_name = f"Antigravity ({_mask_email(email)})"
        token = str(login.get("access_token") or "")
        if not token:
            raise ValueError("proxy login file has no access token")
    except Exception as exc:
        return _provider(
            provider_name=provider_name,
            windows=[],
            extra_info=[],
            last_used=last_used,
            error=_short_error(f"proxy login unavailable: {exc}"),
        )

    expires_at = _parse_time(login.get("expired"))
    if expires_at is not None and expires_at.timestamp() <= now():
        return _provider(
            provider_name=provider_name,
            windows=[],
            extra_info=[],
            last_used=last_used,
            error=EXPIRED_ERROR,
        )

    owned_client = http_client is None
    client = http_client or httpx.Client(timeout=TIMEOUT_SECS)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }
    try:
        response = client.post(QUOTA_URL, headers=headers, json={})
        status = getattr(response, "status_code", 200)
        if status == 401:
            return _provider(
                provider_name=provider_name,
                windows=[],
                extra_info=[],
                last_used=last_used,
                error=EXPIRED_ERROR,
            )
        if status != 200:
            return _provider(
                provider_name=provider_name,
                windows=[],
                extra_info=[],
                last_used=last_used,
                error=_short_error(f"quota request failed (HTTP {status})"),
            )
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("unexpected quota response")
        windows = _windows(payload, now)

        extra_info: list[list[Any]] = []
        try:
            plan_response = client.post(
                LOAD_URL,
                headers=headers,
                json={"metadata": {"ideType": "ANTIGRAVITY"}},
            )
            if getattr(plan_response, "status_code", 200) == 200:
                plan = _plan(plan_response.json() or {})
                if plan:
                    extra_info.append(["Plan", plan])
        except Exception:
            pass  # plan lookup is non-fatal

        return _provider(
            provider_name=provider_name,
            windows=windows,
            extra_info=extra_info,
            last_used=last_used,
            error=None,
        )
    except Exception as exc:
        return _provider(
            provider_name=provider_name,
            windows=[],
            extra_info=[],
            last_used=last_used,
            error=_short_error(f"quota request failed: {type(exc).__name__}"),
        )
    finally:
        if owned_client:
            try:
                client.close()
            except Exception:
                pass
