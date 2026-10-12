from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

try:
    from .config import settings
except ImportError:  # pragma: no cover - supports `cd api` local imports
    from config import settings

try:
    from .usage_tokens import prompt_tokens_from_usage
except ImportError:  # pragma: no cover - supports `cd api` local imports
    from usage_tokens import prompt_tokens_from_usage

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - Python 3.12 includes zoneinfo
    ZoneInfo = None


SESSIONS_DIR = settings.sessions_dir
ROLLUP_PATH = settings.rollup_path
MAC_USAGE_PATH = settings.mac_usage_path
PROVIDER_ACTIVITY_PATH = settings.provider_activity_path
USAGE_TZ_NAME = settings.usage_tz
try:
    USAGE_TZ = ZoneInfo(USAGE_TZ_NAME) if ZoneInfo else timezone.utc
except Exception:  # missing tzdata or an invalid configured zone
    USAGE_TZ = timezone.utc

# The read path serves the last computed snapshot. A stale read starts one
# background recompute (stale-while-revalidate) instead of rescanning every
# session file on the request thread. Recomputes still rewrite the rollup.
TOKENS_TTL_SECS = settings.usage_ttl_secs
_tokens_lock = threading.Lock()
_tokens_compute_lock = threading.Lock()
_tokens_cache: dict[str, Any] = {"at": 0.0, "payload": None, "revision": ""}
_tokens_refreshing = False


def _counter(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


PROVIDER_MODEL_SEP = "|"


def _provider_bucket(provider_key: Any, model: Any = "") -> str:
    """Combined bucket key. Model-less buckets (Mac, legacy rows) keep the bare key."""
    key = str(provider_key or "")
    model = str(model or "").strip()
    return f"{key}{PROVIDER_MODEL_SEP}{model}" if model else key


def _provider_label(provider_key: Any, model: Any = None) -> str:
    """Label a bucket from its provider key and, when known, its session model.

    ``provider_key`` may be a combined ``"key|model"`` bucket; an explicit
    ``model`` overrides the embedded one. The session model names what was
    actually served, so it wins over the provider key (a key of ``openai`` with
    a ``glm-*`` model is Z.AI, and ``claude`` with a ``gemini-*`` model is
    Antigravity). Key-only buckets fall back to the key rules.
    """
    key, sep, embedded = str(provider_key or "").partition(PROVIDER_MODEL_SEP)
    if model is None:
        model = embedded if sep else ""
    key = key.strip().lower()
    model = str(model or "").strip().lower()

    if model:
        if model.startswith("gemini"):
            return "Antigravity"
        if model.startswith("claude"):
            return "Claude"
        if model.startswith("glm"):
            return "Z.AI"
        if "deepseek" in model:
            return "DeepSeek"
        if model.startswith("gpt"):
            return "ChatGPT"

    if "antigravity" in key:
        return "Antigravity"
    if key.startswith("claude"):
        return "Claude"
    if "zai" in key or "zhipu" in key:
        return "Z.AI"
    if "deepseek" in key:
        return "DeepSeek"
    if "compatible" in key:
        return "other/openai-compatible"
    if (
        key == "openai"
        or key.startswith("openai:")
        or key.startswith("openai-oauth")
        or "chatgpt" in key
    ):
        return "ChatGPT"
    return "other/openai-compatible"


def _normalize_tokens(raw: Any) -> dict:
    """Clamp one provider bucket. ``input`` is the effective prompt (cache included),
    so ``cache_read`` is a subset of it; for Claude, raw ``input_tokens`` alone is wrong.
    """
    raw = raw if isinstance(raw, dict) else {}
    input_tokens = _counter(raw.get("input", raw.get("input_tokens", 0)))
    output_tokens = _counter(raw.get("output", raw.get("output_tokens", 0)))
    cache_read = min(
        input_tokens,
        _counter(raw.get("cache_read", raw.get("cache_read_input_tokens", 0))),
    )
    turns = _counter(raw.get("turns", 0))
    return {
        "input": input_tokens,
        "uncached_input": max(0, input_tokens - cache_read),
        "cache_read": cache_read,
        "output": output_tokens,
        "total": input_tokens + output_tokens,
        "turns": turns,
    }


def _rollup_tokens(value: Any) -> dict:
    value = _normalize_tokens(value)
    return {
        "input": value["input"],
        "cache_read": value["cache_read"],
        "output": value["output"],
        "turns": value["turns"],
    }


def _add_raw_tokens(
    target: dict,
    input_tokens: Any,
    output_tokens: Any,
    cache_read: Any,
    turns: Any = 1,
) -> None:
    target["input"] += _counter(input_tokens)
    target["output"] += _counter(output_tokens)
    target["cache_read"] += _counter(cache_read)
    target["turns"] += _counter(turns)


def _merge_tokens(*values: Any) -> dict:
    merged = {"input": 0, "output": 0, "cache_read": 0, "turns": 0}
    for value in values:
        value = value if isinstance(value, dict) else {}
        _add_raw_tokens(
            merged,
            value.get("input", value.get("input_tokens", 0)),
            value.get("output", value.get("output_tokens", 0)),
            value.get("cache_read", value.get("cache_read_input_tokens", 0)),
            value.get("turns", 0),
        )
    return _normalize_tokens(merged)


def _bucket_base(bucket: str) -> str:
    return bucket.partition(PROVIDER_MODEL_SEP)[0]


def _dedupe_provider_rows(providers: dict) -> dict:
    """Drop ``X:deepseek`` rows that duplicate ``X:zai`` (a known double-write).

    Equality is checked per provider key, summed across that key's model
    buckets, so split rows still match their sibling exactly as bare rows did.
    """
    suffix = ":deepseek"
    by_base: dict[str, list] = {}
    for bucket, value in providers.items():
        by_base.setdefault(_bucket_base(bucket), []).append(value)
    totals = {base: _merge_tokens(*values) for base, values in by_base.items()}
    drop = {
        base
        for base in totals
        if base.lower().endswith(suffix)
        and f"{base[:-len(suffix)]}:zai" in totals
        and totals[f"{base[:-len(suffix)]}:zai"] == totals[base]
    }
    return {
        bucket: value
        for bucket, value in providers.items()
        if _bucket_base(bucket) not in drop
    }


def _reconcile_server_buckets(server: dict) -> dict:
    """Expand one day's server rows into model-aware buckets without double counting.

    Rollup rows written before model bucketing exist as bare keys (``key``)
    covering all of that key's sessions. Model-split rows (``key|model``) now
    cover the same sessions, so the bare row only contributes the part that the
    split rows do not already account for (for example, sessions since pruned).
    The result is ``max(bare, split_sum)`` per key, never their sum.
    """
    groups: dict[str, dict] = {}
    for bucket, value in server.items():
        if not isinstance(bucket, str):
            continue
        group = groups.setdefault(_bucket_base(bucket), {"bare": None, "splits": {}})
        if PROVIDER_MODEL_SEP in bucket:
            group["splits"][bucket] = _rollup_tokens(value)
        else:
            group["bare"] = _rollup_tokens(value)

    result: dict[str, dict] = {}
    for base, group in groups.items():
        result.update(group["splits"])
        if group["bare"] is None:
            continue
        split_sum = _merge_tokens(*group["splits"].values())
        residual = {
            field: max(0, group["bare"][field] - split_sum[field])
            for field in ("input", "output", "cache_read", "turns")
        }
        if any(residual.values()):
            result[base] = _rollup_tokens(residual)
    return _dedupe_provider_rows(result)


def _max_tokens(existing: Any, live: Any) -> dict:
    existing = _normalize_tokens(existing)
    live = _normalize_tokens(live)
    return _rollup_tokens(
        {
            "input": max(existing["input"], live["input"]),
            "output": max(existing["output"], live["output"]),
            "cache_read": max(existing["cache_read"], live["cache_read"]),
            "turns": max(existing["turns"], live["turns"]),
        }
    )


def _valid_day(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def _timestamp_day(timestamp: Any) -> str | None:
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(USAGE_TZ).date().isoformat()
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


def _live_server_tokens() -> dict:
    live = {}
    try:
        names = os.listdir(SESSIONS_DIR)
    except OSError:
        return live
    for name in names:
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(SESSIONS_DIR, name), "r", encoding="utf-8") as fh:
                session = json.load(fh)
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue
        messages = session.get("messages") if isinstance(session, dict) else None
        if not isinstance(messages, list):
            continue
        provider_key = str(session.get("provider_key") or "") if isinstance(session, dict) else ""
        # Messages carry no model; the session-level model is the only source.
        model = str(session.get("model") or "") if isinstance(session, dict) else ""
        bucket = _provider_bucket(provider_key, model)
        for message in messages:
            if not isinstance(message, dict):
                continue
            usage = message.get("token_usage")
            timestamp = message.get("timestamp")
            if not isinstance(usage, dict) or not isinstance(timestamp, str):
                continue
            day = _timestamp_day(timestamp)
            if not day:
                continue
            target = live.setdefault(day, {}).setdefault(
                bucket, {"input": 0, "output": 0, "cache_read": 0, "turns": 0}
            )
            _add_raw_tokens(
                target,
                prompt_tokens_from_usage(usage) or 0,
                usage.get("output_tokens", 0),
                usage.get("cache_read_input_tokens", 0),
            )
    return {
        day: {provider: _rollup_tokens(value) for provider, value in providers.items()}
        for day, providers in live.items()
    }


def _read_rollup() -> dict:
    try:
        with open(ROLLUP_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {"version": 1, "days": {}}
    if not isinstance(data, dict) or not isinstance(data.get("days"), dict):
        return {"version": 1, "days": {}}
    days = {}
    for day, sources in data["days"].items():
        if not _valid_day(day) or not isinstance(sources, dict):
            continue
        clean = {}
        for source in ("server", "mac"):
            provider_values = sources.get(source)
            if not isinstance(provider_values, dict):
                continue
            if any(key in provider_values for key in ("input", "cache_read", "output", "turns")):
                provider_values = {"": provider_values}
            clean[source] = {
                str(provider): _rollup_tokens(value)
                for provider, value in provider_values.items()
                if isinstance(value, dict)
            }
        if clean:
            days[day] = clean
    return {"version": 1, "days": days}


def _normalize_spend(value: Any) -> dict:
    result = {"today_usd": 0.0, "month_usd": 0.0, "lifetime_usd": 0.0}
    if not isinstance(value, dict):
        return result
    for key in result:
        try:
            amount = float(value.get(key, 0.0))
            if math.isfinite(amount):
                result[key] = amount
        except (TypeError, ValueError, OverflowError):
            pass
    return result


def _read_mac_tokens():
    try:
        with open(MAC_USAGE_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return False, None, {}, {}
    if not isinstance(data, dict) or not isinstance(data.get("days"), dict):
        return False, None, {}, {}
    days = {}
    for day, provider_values in data["days"].items():
        if not _valid_day(day) or not isinstance(provider_values, dict):
            continue
        if any(key in provider_values for key in ("input", "cache_read", "output", "turns")):
            provider_values = {"": provider_values}
        days[day] = {
            str(provider): _rollup_tokens(value)
            for provider, value in provider_values.items()
            if isinstance(value, dict)
        }
    generated_at = (
        _counter(data.get("generated_at")) if data.get("generated_at") is not None else None
    )
    return True, generated_at, days, _normalize_spend(data.get("spend"))


def _read_spend() -> dict:
    values = {"today_usd": [], "month_usd": [], "lifetime_usd": []}
    today = datetime.now(timezone.utc).date().isoformat()
    current_month = today[:7]
    try:
        with open(PROVIDER_ACTIVITY_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        data = {}
    entries = data.get("entries", {}) if isinstance(data, dict) else {}
    if isinstance(entries, dict):
        for entry in entries.values():
            spend = entry.get("spend", {}) if isinstance(entry, dict) else {}
            if not isinstance(spend, dict):
                continue
            if isinstance(spend.get("day_date"), str) and spend["day_date"] == today:
                try:
                    amount = float(spend.get("day_usd", 0.0))
                    if math.isfinite(amount):
                        values["today_usd"].append(amount)
                except (TypeError, ValueError, OverflowError):
                    pass
            if isinstance(spend.get("month"), str) and spend["month"] == current_month:
                try:
                    amount = float(spend.get("month_usd", 0.0))
                    if math.isfinite(amount):
                        values["month_usd"].append(amount)
                except (TypeError, ValueError, OverflowError):
                    pass
            try:
                amount = float(spend.get("all_time_usd", 0.0))
                if math.isfinite(amount):
                    values["lifetime_usd"].append(amount)
            except (TypeError, ValueError, OverflowError):
                pass
    return {key: math.fsum(amounts) for key, amounts in values.items()}


def _write_rollup(rollup: dict) -> None:
    parent = os.path.dirname(os.path.abspath(ROLLUP_PATH)) or "."
    temp_path = None
    try:
        os.makedirs(parent, exist_ok=True)
        fd, temp_path = tempfile.mkstemp(prefix=".usage-rollup-", dir=parent)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(rollup, fh, separators=(",", ":"), sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temp_path, ROLLUP_PATH)
    except (OSError, TypeError, ValueError):
        if temp_path:
            try:
                os.unlink(temp_path)
            except OSError:
                pass


def _counts(value: Any) -> dict:
    normalized = _normalize_tokens(value)
    return {
        "input": normalized["input"],
        "output": normalized["output"],
        "cache_read": normalized["cache_read"],
        # The old dashboard called this remainder uncached_input. Keep both
        # names so the v2 contract can expose cache_creation without data loss.
        "cache_creation": normalized["uncached_input"],
        "uncached_input": normalized["uncached_input"],
        "total": normalized["total"],
        "turns": normalized["turns"],
    }


def legacy_to_v2(legacy: dict) -> dict:
    old_totals = legacy.get("totals", {}) if isinstance(legacy, dict) else {}
    periods = {name: _counts(value) for name, value in old_totals.items() if isinstance(value, dict)}
    lifetime = periods.get("lifetime") or _counts({})
    series = []
    for point in legacy.get("days", []) if isinstance(legacy, dict) else []:
        if not isinstance(point, dict):
            continue
        day = point.get("date") or point.get("day")
        if not isinstance(day, str):
            continue
        day_providers = [
            {"label": str(provider.get("label") or ""), **_counts(provider)}
            for provider in point.get("by_provider", [])
            if isinstance(provider, dict)
        ]
        series.append(
            {"day": day, "date": day, **_counts(point), "by_provider": day_providers}
        )
    by_provider = []
    for provider in legacy.get("by_provider", []) if isinstance(legacy, dict) else []:
        if not isinstance(provider, dict):
            continue
        by_provider.append({"label": str(provider.get("label") or ""), **_counts(provider)})
    return {
        "totals": lifetime,
        "series": series,
        "fetched_at": _counter(legacy.get("generated_at")) or int(time.time()),
        "periods": periods,
        "by_provider": by_provider,
        "sources": legacy.get("sources"),
        "spend": legacy.get("spend"),
    }


def _build_snapshot() -> dict:
    """Rescan the session files and rewrite the rollup.

    Callers serialize this behind ``_tokens_compute_lock``; nothing here is
    cached, so the rollup write behavior is unchanged.
    """
    live = _live_server_tokens()
    rollup = _read_rollup()
    rollup_days = rollup["days"]
    for day, providers in live.items():
        sources = rollup_days.setdefault(day, {})
        server = sources.setdefault("server", {})
        for provider, value in providers.items():
            server[provider] = _max_tokens(server.get(provider), value)

    mac_present, mac_generated_at, mac_days, mac_spend = _read_mac_tokens()
    for sources in rollup_days.values():
        sources.pop("mac", None)
    if mac_present:
        for day, value in mac_days.items():
            rollup_days.setdefault(day, {})["mac"] = value
    _write_rollup(rollup)

    effective = {}
    for day, sources in rollup_days.items():
        if not isinstance(sources, dict):
            continue
        # Server buckets may be model-split (key|model). Mac rows are model-less
        # bare keys, so they merge by exact bucket name, as before.
        buckets = _reconcile_server_buckets(
            sources.get("server") if isinstance(sources.get("server"), dict) else {}
        )
        mac = sources.get("mac") if isinstance(sources.get("mac"), dict) else {}
        for bucket, value in mac.items():
            buckets[bucket] = _merge_tokens(buckets.get(bucket), value)
        effective[day] = {
            bucket: _merge_tokens(value) for bucket, value in buckets.items()
        }
    today = datetime.now(USAGE_TZ).date()

    def between(start, end):
        result = {"input": 0, "output": 0, "cache_read": 0, "turns": 0}
        for day, providers in effective.items():
            try:
                current = datetime.strptime(day, "%Y-%m-%d").date()
            except ValueError:
                continue
            if start <= current <= end:
                for value in providers.values():
                    _add_raw_tokens(
                        result,
                        value["input"],
                        value["output"],
                        value["cache_read"],
                        value["turns"],
                    )
        return _normalize_tokens(result)

    series = []
    for offset in range(29, -1, -1):
        day = (today - timedelta(days=offset)).isoformat()
        values = effective.get(day, {})
        daily_provider_totals = {}
        for provider, value in values.items():
            label = _provider_label(provider)
            target = daily_provider_totals.setdefault(
                label, {"input": 0, "output": 0, "cache_read": 0, "turns": 0}
            )
            _add_raw_tokens(
                target,
                value["input"],
                value["output"],
                value["cache_read"],
                value["turns"],
            )
        day_by_provider = [
            {"label": label, **_normalize_tokens(value)}
            for label, value in daily_provider_totals.items()
        ]
        day_by_provider.sort(
            key=lambda value: (
                value["label"] == "other/openai-compatible",
                -value["total"],
                value["label"],
            )
        )
        series.append(
            {
                "date": day,
                **_merge_tokens(*values.values()),
                "by_provider": day_by_provider,
            }
        )
    totals = {
        "today": between(today, today),
        "week": between(today - timedelta(days=6), today),
        "month": between(today.replace(day=1), today),
        "lifetime": between(datetime.min.date(), datetime.max.date()),
    }
    provider_totals = {}
    for providers in effective.values():
        for provider, value in providers.items():
            label = _provider_label(provider)
            target = provider_totals.setdefault(
                label, {"input": 0, "output": 0, "cache_read": 0, "turns": 0}
            )
            _add_raw_tokens(
                target,
                value["input"],
                value["output"],
                value["cache_read"],
                value["turns"],
            )
    by_provider = [
        {"label": label, **_normalize_tokens(value)}
        for label, value in provider_totals.items()
    ]
    by_provider.sort(
        key=lambda value: (
            value["label"] == "other/openai-compatible",
            -value["total"],
            value["label"],
        )
    )
    server_spend = _read_spend()
    spend = {
        key: server_spend[key] + mac_spend.get(key, 0.0)
        for key in server_spend
    }
    legacy = {
        "generated_at": int(time.time()),
        "sources": {
            "server": True,
            "mac": mac_present,
            "mac_generated_at": mac_generated_at,
        },
        "totals": totals,
        "by_provider": by_provider,
        "days": series,
        "spend": spend,
    }
    return legacy_to_v2(legacy)


def _revision_of(payload: dict) -> str:
    """Opaque snapshot id.

    The volatile fetch time is excluded, so recomputing unchanged data keeps
    the same revision and the UI can skip re-rendering.
    """
    stable = {key: value for key, value in payload.items() if key != "fetched_at"}
    encoded = json.dumps(stable, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def _store_snapshot() -> dict:
    payload = _build_snapshot()
    with _tokens_lock:
        _tokens_cache["payload"] = payload
        _tokens_cache["revision"] = _revision_of(payload)
        _tokens_cache["at"] = time.time()
    return payload


def _ensure_snapshot() -> dict:
    """Cold cache: compute once while concurrent callers wait for the result."""
    with _tokens_compute_lock:
        if _tokens_cache["payload"] is None:
            _store_snapshot()
        return _tokens_cache["payload"]


def _recompute_in_background() -> None:
    global _tokens_refreshing
    try:
        with _tokens_compute_lock:
            _store_snapshot()
    finally:
        with _tokens_lock:
            _tokens_refreshing = False


def _start_refresh() -> None:
    """Single-flight: at most one background recompute is ever in flight."""
    global _tokens_refreshing
    with _tokens_lock:
        if _tokens_refreshing:
            return
        _tokens_refreshing = True
    try:
        threading.Thread(
            target=_recompute_in_background, name="tokens-refresh", daemon=True
        ).start()
    except RuntimeError:
        with _tokens_lock:
            _tokens_refreshing = False
        raise


def get_tokens(refresh: bool = False) -> dict:
    """Serve the cached snapshot, refreshing in the background when stale."""
    if _tokens_cache["payload"] is None:
        _ensure_snapshot()
    with _tokens_lock:
        payload = _tokens_cache["payload"]
        revision = _tokens_cache["revision"]
        aged = time.time() - _tokens_cache["at"] > TOKENS_TTL_SECS
        reconciling = _tokens_refreshing
    if not reconciling and (refresh or aged):
        _start_refresh()
        reconciling = True
    payload = payload if isinstance(payload, dict) else {}
    return {**payload, "revision": revision, "reconciling": reconciling}


def clear_cache() -> None:
    global _tokens_refreshing
    with _tokens_lock:
        _tokens_cache.update(at=0.0, payload=None, revision="")
        _tokens_refreshing = False
