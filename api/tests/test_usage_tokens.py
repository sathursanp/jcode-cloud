from __future__ import annotations

import pytest

from api.usage_tokens import prompt_tokens_from_usage

CLAUDE_EXAMPLE = {
    "prompt_tokens": 283174,
    "input_tokens": 5166,
    "output_tokens": 638,
    "cache_read_input_tokens": 277230,
    "cache_creation_input_tokens": 778,
}


def test_claude_example_uses_reported_prompt_tokens():
    assert prompt_tokens_from_usage(CLAUDE_EXAMPLE) == 283174


def test_claude_shape_without_prompt_tokens_is_rebuilt_from_components():
    usage = {"input_tokens": 5166, "cache_read_input_tokens": 277230, "cache_creation_input_tokens": 778}

    assert prompt_tokens_from_usage(usage) == 283174


def test_short_component_names_are_accepted():
    usage = {"input_tokens": 5166, "cache_read": 277230, "cache_creation": 778}

    assert prompt_tokens_from_usage(usage) == 283174


@pytest.mark.parametrize(
    "usage",
    [
        {"prompt_tokens": 190781, "input_tokens": 190781, "cache_read_input_tokens": 188312},
        {"prompt_tokens": 283372, "input_tokens": 283372, "cache_read_input_tokens": 280320},
        {"input_tokens": 190781, "cache_read_input_tokens": 188312},
    ],
)
def test_inclusive_provider_shapes_are_not_double_counted(usage):
    expected = usage.get("prompt_tokens", usage["input_tokens"])

    assert prompt_tokens_from_usage(usage) == expected


def test_read_not_above_input_with_no_creation_returns_input():
    usage = {"input_tokens": 500, "cache_read_input_tokens": 500, "cache_creation_input_tokens": 0}

    assert prompt_tokens_from_usage(usage) == 500


def test_plain_input_without_cache_fields_returns_input():
    assert prompt_tokens_from_usage({"input_tokens": 1234, "output_tokens": 21}) == 1234


@pytest.mark.parametrize(
    "usage",
    [
        None,
        "not a dict",
        {},
        {"output_tokens": 7},
        {"input_tokens": "lots"},
        {"input_tokens": -5},
        {"input_tokens": True, "prompt_tokens": True},
        {"prompt_tokens": -1},
        {"prompt_tokens": 1.5},
    ],
)
def test_missing_or_garbage_usage_returns_none(usage):
    assert prompt_tokens_from_usage(usage) is None


def test_bool_prompt_tokens_falls_back_to_components():
    usage = {"prompt_tokens": True, "input_tokens": 10}

    assert prompt_tokens_from_usage(usage) == 10
