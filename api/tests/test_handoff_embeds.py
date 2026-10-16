from __future__ import annotations

import pytest

from api import handoff_embeds as he

SID = "session_handoff_1700000000000_ab"


def _big_text() -> str:
    parts = []
    for i in range(10):
        parts.append(f"Paragraph {i} explains the plan in some prose that wraps across the page budget. " * 6)
        code = "\n".join(f"value_{i}_{j} = compute({j})" for j in range(80))
        parts.append("```python\n" + code + "\n```")
    return "\n\n".join(parts)


def _content_lines(text: str) -> list[str]:
    return [line for line in text.split("\n") if line.strip() and not line.lstrip().startswith("```")]


def _all_custom_ids(payload: dict) -> list[str]:
    ids = []

    def walk(component):
        if "custom_id" in component:
            ids.append(component["custom_id"])
        for child in component.get("components", []):
            walk(child)

    for row in payload.get("components", []):
        walk(row)
    return ids


def _workers(n: int, **extra) -> list[dict]:
    return [
        {
            "id": f"worker_{i}_" + "x" * 80,
            "short_name": f"w{i}",
            "label": f"Worker {i}",
            "title": "t",
            "status": "running",
            "alive": i % 3 != 0,
            "model": "gpt-x",
            "todos_completed": 1,
            "todos_total": 3,
            "output_tail": "",
            **extra,
        }
        for i in range(n)
    ]


@pytest.mark.parametrize(
    ("n", "expected"),
    [(950, "950"), (9400, "9.4k"), (182000, "182k"), (1_200_000, "1.2M"), (1000, "1k"), (999_999, "1M")],
)
def test_fmt_count(n, expected):
    assert he.fmt_count(n) == expected


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(41, "41s"), (161, "2m 41s"), (3720, "1h 2m"), (120, "2m"), (3600, "1h")],
)
def test_fmt_duration(seconds, expected):
    assert he.fmt_duration(seconds) == expected


def test_paginate_short_and_empty():
    assert he.paginate("hello") == ["hello"]
    assert he.paginate("") == []
    assert he.paginate("  \n\n ") == []


def test_paginate_fenced_text_respects_limit_and_fences():
    text = _big_text()
    assert len(text) > 20_000
    pages = he.paginate(text)
    assert len(pages) > 5
    for page in pages:
        assert page.strip()
        assert len(page) <= he.PAGE_LIMIT
        fence_lines = [line for line in page.split("\n") if line.lstrip().startswith("```")]
        assert len(fence_lines) % 2 == 0


def test_paginate_preserves_content_in_order():
    text = _big_text()
    pages = he.paginate(text)
    assert [line for page in pages for line in _content_lines(page)] == _content_lines(text)


def test_paginate_reopens_fence_with_info_string():
    text = "```swift\n" + "\n".join(f"let v{i} = {i}" for i in range(100)) + "\n```"
    pages = he.paginate(text, limit=200)
    assert len(pages) > 1
    assert all(len(page) <= 200 for page in pages)
    assert pages[0].startswith("```swift\n") and pages[0].endswith("\n```")
    assert pages[1].startswith("```swift\n")


def test_paginate_hard_splits_long_line():
    pages = he.paginate("x" * 10_000, limit=1000)
    assert all(len(page) <= 1000 for page in pages)
    assert "".join(pages) == "x" * 10_000


def test_session_fields_without_meta():
    fields = he.session_fields(None)
    assert [f["name"] for f in fields] == ["Model", "Effort", "Subagents", "Tokens"]
    assert all(f["value"] for f in fields)
    assert fields[0]["value"] == "unknown"
    assert fields[1]["value"] == "default"
    assert fields[2]["value"] == "none"


def test_session_fields_with_place_and_todos():
    meta = {
        "session": {"id": SID, "model": "m1", "reasoning_effort": "high", "working_dir": "/home/user/jcode-cloud"},
        "todos": [{"content": "a", "status": "completed"}, {"content": "b", "status": "cancelled"}],
        "swarm_workers": _workers(4),
        "token_totals": {"input": 182000, "output": 9400},
    }
    fields = {f["name"]: f["value"] for f in he.session_fields(meta, turn_seconds=161, include_place=True)}
    assert fields["Model"] == "m1"
    assert fields["Effort"] == "high"
    assert fields["Subagents"] == "2 running · 2 done"
    assert fields["Tokens"] == "182k in · 9.4k out"
    assert fields["Turn time"] == "2m 41s"
    assert fields["Todos"] == "1 / 2"
    assert fields["Working dir"] == "~/jcode-cloud"
    assert fields["Session"] == f"`{SID}`"


def test_goal_line():
    assert he.goal_line(None) is None
    assert he.goal_line({"status": "met", "turns": 8, "max_turns": 8}) is None
    active = {"status": "active", "turns": 2, "max_turns": 8, "judging": True}
    assert he.goal_line(active) == "Goal · pass 2 / 8 · judging"
    paused = {"status": "paused", "turns": 2, "max_turns": 8, "judging": False}
    assert he.goal_line(paused) == "Goal · pass 2 / 8 · paused"


def test_reply_pager_flags_and_footer():
    pages = [f"text {i}" for i in range(5)]
    first = he.reply_payload(SID, pages, 0, [])
    last = he.reply_payload(SID, pages, 4, [])
    assert [b["disabled"] for b in first["components"][0]["components"]] == [True, True, False]
    assert [b["disabled"] for b in last["components"][0]["components"]] == [False, True, True]
    middle = he.reply_payload(SID, pages, 2, [])
    assert middle["embeds"][0]["footer"]["text"] == f"Page 3 / 5 · {SID}"
    assert middle["embeds"][0]["description"] == "text 2"
    clamped = he.reply_payload(SID, pages, 99, [])
    assert clamped["embeds"][0]["description"] == "text 4"


def test_reply_pages_fit_embed_limit():
    pages = he.paginate(_big_text())
    fields = he.session_fields({"session": {"working_dir": "/home/user/x" * 40}}, include_place=True)
    for index in range(len(pages)):
        embed = he.reply_payload(SID, pages, index, fields)["embeds"][0]
        assert he.embed_size(embed) <= 6000


def test_reply_single_page_has_no_pager():
    payload = he.reply_payload(SID, ["only"], 0, [])
    assert len(payload["components"]) == 1
    assert all(not cid.startswith("jc:page") for cid in _all_custom_ids(payload))


def test_live_payload_todo_markers_and_title():
    meta = {
        "todos": [
            {"content": "A", "status": "completed"},
            {"content": "B", "status": "in_progress"},
            {"content": "C", "status": "pending"},
        ],
    }
    payload = he.live_payload(SID, meta, None, 161)
    embed = payload["embeds"][0]
    assert embed["title"] == "B"
    assert embed["author"]["name"] == "Working… · 2m 41s"
    assert embed["description"].split("\n") == ["✓ A", "◐ **B**", "○ C"]
    assert embed["footer"]["text"] == SID


def test_live_payload_caps_todo_lines():
    todos = [{"content": f"t{i}", "status": "pending"} for i in range(12)]
    embed = he.live_payload(SID, {"todos": todos}, None, 1)["embeds"][0]
    lines = embed["description"].split("\n")
    assert len(lines) == 11
    assert lines[-1] == "… and 2 more"
    assert embed["title"] == "Working"


def test_swarm_payload_caps_select_options():
    payload = he.swarm_payload(SID, _workers(30))
    embed = payload["embeds"][0]
    assert embed["title"] == "Swarm · 30 subagents"
    assert embed["description"].endswith("… and 10 more")
    select = payload["components"][0]["components"][0]
    assert select["type"] == 3
    assert select["custom_id"] == f"jc:inspect:{SID}"
    assert len(select["options"]) == 25
    assert all(len(o["value"]) <= 100 and len(o["description"]) <= 100 for o in select["options"])


def test_swarm_payload_singular_and_empty():
    assert he.swarm_payload(SID, _workers(1))["embeds"][0]["title"] == "Swarm · 1 subagent"
    empty = he.swarm_payload(SID, [])
    assert empty["embeds"][0]["description"] == "No subagents in this session."
    assert "components" not in empty


def test_usage_payload_bars_have_fixed_width():
    usage = {
        "providers": [
            {
                "name": "anthropic",
                "windows": [
                    {"label": "5h", "percent_used": 50.0, "reset_in": "2h"},
                    {"label": "weekly", "percent_used": 140, "reset_in": None},
                    {"label": "monthly", "percent_used": -5, "reset_in": None},
                ],
            }
        ],
        "error": None,
    }
    tokens = {"periods": {"today": {"input": 1_200_000, "output": 84_000}}}
    embed = he.usage_payload(usage, tokens)["embeds"][0]
    provider_field = embed["fields"][0]
    assert provider_field["name"] == "anthropic"
    bar_lines = [line for line in provider_field["value"].split("\n") if "█" in line or "░" in line]
    assert len(bar_lines) == 3
    for line in bar_lines:
        assert sum(ch in "█░" for ch in line) == 16
    assert "resets in 2h" in bar_lines[0]
    assert embed["fields"][-1] == {"name": "Today", "value": "1.2M in · 84k out", "inline": True}


def test_usage_payload_unavailable():
    embed = he.usage_payload({"providers": [], "error": "timeout"}, None)["embeds"][0]
    assert embed["description"] == "Usage is unavailable: timeout"


def test_worker_payload_trims_output():
    worker = {"label": "Scout", "alive": False, "model": "m", "output_tail": "x" * 3000, "todos_total": 0}
    embed = he.worker_payload(worker)["embeds"][0]
    assert embed["title"] == "Scout"
    assert embed["color"] == he.GREEN
    assert len(embed["description"]) <= 1500 + 12
    assert embed["fields"][2]["value"] == "none"


def test_model_picker_single_default_and_effort():
    models = {
        "models": [
            {"id": "a", "model": "a", "label": "Model A", "provider_label": "P1", "available": True},
            {"id": "b", "model": "b", "label": "", "provider_label": "P2", "available": True},
            {"id": "c", "model": "c", "label": "C", "provider_label": "P2", "available": False},
        ],
        "efforts": he.EFFORTS,
    }
    payload = he.model_picker_payload(SID, models, "b", "high")
    model_select, effort_select = (row["components"][0] for row in payload["components"])
    assert [o["value"] for o in model_select["options"]] == ["a", "b"]
    assert [o["default"] for o in model_select["options"]] == [False, True]
    assert model_select["options"][1]["label"] == "b"
    assert [o["default"] for o in effort_select["options"]] == [e == "high" for e in he.EFFORTS]


def test_error_payload_retry_button():
    payload = he.error_payload("boom", retry_custom_id=f"jc:retry:{SID}")
    assert payload["embeds"][0]["color"] == he.RED
    assert payload["components"][0]["components"][0]["custom_id"] == f"jc:retry:{SID}"
    assert "components" not in he.error_payload("boom")


def test_command_registration():
    names = [c["name"] for c in he.COMMANDS]
    assert len(names) == len(set(names))
    assert set(names) == {name for name, _ in he.COMMAND_HELP}
    for command in he.COMMANDS:
        assert len(command["description"]) <= 100
        assert command["type"] == 1
        assert command["default_member_permissions"] == "32"
        assert command["dm_permission"] is False


def test_all_payload_custom_ids_fit_limit():
    meta = {"session": {"id": SID}, "todos": [{"content": "a", "status": "in_progress"}],
            "swarm_workers": _workers(3)}
    record = {"session_id": SID, "thread_name": "thread"}
    models = {"models": [{"id": "m" * 90, "label": "x", "available": True} for _ in range(30)]}
    payloads = [
        he.opened_payload(record, meta, web_url="https://example.com"),
        he.live_payload(SID, meta, None, 5),
        he.status_payload(SID, meta, None),
        he.reply_payload(SID, ["a", "b"], 1, []),
        he.swarm_payload(SID, _workers(30)),
        he.model_picker_payload(SID, models, "m" * 90, "low"),
        he.error_payload("x", retry_custom_id=f"jc:retry:{SID}"),
    ]
    for payload in payloads:
        for cid in _all_custom_ids(payload):
            assert len(cid) <= 100


@pytest.mark.parametrize(
    ("custom_id", "expected"),
    [
        ("jc:page:2", ("page", ["2"])),
        (f"jc:stop:{SID}", ("stop", [SID])),
        ("jc:pageno", ("pageno", [])),
        ("other:thing", ("", [])),
        ("", ("", [])),
    ],
)
def test_parse_custom_id(custom_id, expected):
    assert he.parse_custom_id(custom_id) == expected


def test_option_and_subcommand_helpers():
    goal = {"options": [{"type": 1, "name": "set", "options": [{"type": 3, "name": "objective", "value": "ship"}]}]}
    assert he.subcommand(goal) == "set"
    assert he.option_value(goal, "objective") == "ship"
    model = {"options": [{"type": 3, "name": "model", "value": "m1"}]}
    assert he.subcommand(model) is None
    assert he.option_value(model, "model") == "m1"
    assert he.option_value(model, "missing") is None
