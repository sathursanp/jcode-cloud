"""Effective prompt-token count for one provider usage record.

Mirrors jcode's own ``effective_prompt_tokens``:

- Claude (``claude-oauth``) reports ``input_tokens`` as the uncached remainder
  only, so the prompt is ``input + cache_read + cache_creation``.
- Every other provider already folds cached reads into ``input_tokens`` (and
  ``cache_read`` is a subset), so the prompt is ``input_tokens`` unchanged.

Never add ``cache_read`` on top of the value this returns.
"""

from __future__ import annotations

from typing import Any


def _valid_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 0 else None


def _first_int(usage: dict, *keys: str) -> int | None:
    for key in keys:
        value = _valid_int(usage.get(key))
        if value is not None:
            return value
    return None


def prompt_tokens_from_usage(usage: Any) -> int | None:
    """Return the effective prompt size for a usage dict, or None without usable counts."""
    if not isinstance(usage, dict):
        return None
    prompt = _valid_int(usage.get("prompt_tokens"))
    if prompt is not None:
        return prompt
    input_tokens = _valid_int(usage.get("input_tokens"))
    read = _first_int(usage, "cache_read_input_tokens", "cache_read")
    creation = _first_int(usage, "cache_creation_input_tokens", "cache_creation")
    if input_tokens is None and read is None and creation is None:
        return None
    input_tokens = input_tokens or 0
    read = read or 0
    creation = creation or 0
    if creation > 0 or read > input_tokens:
        return input_tokens + read + creation
    return input_tokens
