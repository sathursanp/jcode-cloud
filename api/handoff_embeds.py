"""Discord message payloads for the jcode handoff bot.

Each builder returns a JSON-ready dict for the Discord REST API v10: one embed
plus optional message components.  Nothing here touches the network or the
filesystem, and the module is stdlib only.
"""

from __future__ import annotations

import re

BLURPLE = 0x5865F2
GREEN = 0x57F287
YELLOW = 0xFEE75C
RED = 0xED4245
GREY = 0x4E5058

TITLE_LIMIT = 256
DESCRIPTION_LIMIT = 4096
FIELD_NAME_LIMIT = 256
FIELD_VALUE_LIMIT = 1024
FOOTER_LIMIT = 2048
EMBED_TOTAL_LIMIT = 6000
MAX_FIELDS = 25
PAGE_LIMIT = 3800

EFFORTS = ["none", "minimal", "low", "medium", "high", "xhigh", "max"]

CB_MESSAGE = 4
CB_DEFERRED = 5
CB_DEFERRED_UPDATE = 6
CB_UPDATE = 7
CB_AUTOCOMPLETE = 8
EPHEMERAL = 64

_CONTENT_LIMIT = 2000
_CUSTOM_ID_LIMIT = 100
_ZERO_WIDTH = "​"
_FENCE_CLOSE = "\n```"
_BAR_WIDTH = 16
_LIVE_TODO_LINES = 10
_TODO_TEXT_LIMIT = 300
_SWARM_LINES = 20
_SWARM_OPTIONS = 25
_USAGE_PROVIDERS = 20
_OUTPUT_TAIL = 1500
_BUSY_STATUSES = frozenset({"busy", "running", "working", "thinking", "streaming", "in_progress"})
_UNITS = ((10**9, "B"), (10**6, "M"), (10**3, "k"))
_HOME_PREFIX = re.compile(r"^/home/[^/]+")

_PRIMARY = 1
_SECONDARY = 2
_ACTION_ROW = 1
_BUTTON = 2
_STRING_SELECT = 3
_DANGER = 4
_LINK = 5

COMMAND_HELP = [
    ("status", "Session card: model, subagents, todos"),
    ("model", "Switch model"),
    ("effort", "Set reasoning effort"),
    ("usage", "Provider limits and today's tokens"),
    ("swarm", "Subagents and what each is doing"),
    ("goal", "Work until a judge says it's done"),
    ("plan", "Plan before changing anything"),
    ("rename", "Rename the session and this thread"),
    ("stop", "Cancel the running turn"),
    ("release", "End the handoff for this thread"),
    ("handoff", "Open a handoff thread for a session (channel only)"),
    ("help", "List these commands"),
]
_DESCRIPTIONS = dict(COMMAND_HELP)


def _command(name: str, options: list[dict] | None = None) -> dict:
    command = {
        "name": name,
        "description": _DESCRIPTIONS[name],
        "type": 1,
        "default_member_permissions": "32",
        "dm_permission": False,
    }
    if options:
        command["options"] = options
    return command


def _str_option(name: str, description: str, *, required: bool = False, **extra) -> dict:
    return {"type": 3, "name": name, "description": description, "required": required, **extra}


COMMANDS = [
    _command("status"),
    _command("model", [_str_option("model", "Model to switch to", autocomplete=True)]),
    _command(
        "effort",
        [_str_option("level", "Reasoning effort", choices=[{"name": e, "value": e} for e in EFFORTS])],
    ),
    _command("usage"),
    _command("swarm"),
    _command(
        "goal",
        [
            {
                "type": 1,
                "name": "set",
                "description": "Set the goal objective",
                "options": [
                    _str_option("objective", "What the session should achieve", required=True, max_length=4000)
                ],
            },
            {"type": 1, "name": "status", "description": "Show the goal"},
            {"type": 1, "name": "pause", "description": "Pause the goal"},
            {"type": 1, "name": "resume", "description": "Resume the goal"},
            {"type": 1, "name": "clear", "description": "Clear the goal"},
        ],
    ),
    _command("plan", [_str_option("task", "What to plan")]),
    _command("rename", [_str_option("title", "New title", required=True, max_length=100)]),
    _command("stop"),
    _command("release"),
    _command("handoff", [_str_option("session", "Session to hand off", required=True, autocomplete=True)]),
    _command("help"),
]


# Formatting helpers


def fmt_count(n: int) -> str:
    """Compact count: 950, 9.4k, 182k, 1.2M."""
    n = max(0, int(n))
    if n < 1000:
        return str(n)
    size, unit = next(u for u in _UNITS if n >= u[0])
    value = n / size
    text = f"{value:.1f}" if value < 10 else f"{value:.0f}"
    if text.endswith(".0"):
        text = text[:-2]
    if float(text) >= 1000 and size < _UNITS[0][0]:
        return fmt_count(size * 1000)
    return text + unit


def fmt_duration(seconds: float) -> str:
    """Short duration: 41s, 2m 41s, 1h 2m."""
    total = max(0, int(seconds))
    if total < 60:
        return f"{total}s"
    minutes, secs = divmod(total, 60)
    if minutes < 60:
        return f"{minutes}m {secs}s" if secs else f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m" if minutes else f"{hours}h"


def todo_counts(todos) -> tuple[int, int]:
    """Return (completed, total) for a todo list."""
    todos = todos or []
    done = sum(1 for todo in todos if todo.get("status") == "completed")
    return done, len(todos)


def subagent_summary(workers) -> str:
    """Return e.g. "1 running · 3 done", or "none"."""
    workers = workers or []
    if not workers:
        return "none"
    running = sum(1 for worker in workers if worker.get("alive") is True)
    parts = []
    if running:
        parts.append(f"{running} running")
    if len(workers) - running:
        parts.append(f"{len(workers) - running} done")
    return " · ".join(parts)


def goal_line(goal) -> str | None:
    """Goal status line for active or paused goals, else None."""
    if not goal or goal.get("status") not in ("active", "paused"):
        return None
    turns = goal.get("turns") or 0
    limit = goal.get("max_turns")
    text = f"Goal · pass {turns}" + (f" / {limit}" if limit else "")
    if goal.get("status") == "paused":
        text += " · paused"
    elif goal.get("judging"):
        text += " · judging"
    return text


def session_fields(meta, goal=None, *, turn_seconds=None, include_place=False) -> list[dict]:
    """Embed fields describing a session.

    ``goal`` is accepted so callers can pass it through; goal state is shown in
    footers rather than as a field.
    """
    data = meta or {}
    session = data.get("session") or {}
    totals = data.get("token_totals") or {}
    todos = data.get("todos") or []
    fields = [
        _field("Model", session.get("model")),
        _field("Effort", session.get("reasoning_effort") or "default"),
        _field("Subagents", subagent_summary(data.get("swarm_workers"))),
        _field(
            "Tokens",
            f"{fmt_count(totals.get('input') or 0)} in · {fmt_count(totals.get('output') or 0)} out",
        ),
    ]
    if turn_seconds is not None:
        fields.append(_field("Turn time", fmt_duration(turn_seconds)))
    done, total = todo_counts(todos)
    if total:
        fields.append(_field("Todos", f"{done} / {total}"))
    if include_place:
        fields.append(_field("Working dir", _display_dir(session.get("working_dir"))))
        fields.append(_field("Session", f"`{_or(session.get('id'), 'unknown')}`"))
    return fields


# Pagination


def _fence_state(state: str | None, line: str) -> str | None:
    """Return the info line of the fence left open after ``line``, or None."""
    if not line.lstrip().startswith("```"):
        return state
    return None if state is not None else line.strip()


def _fence_end(lines: list[str]) -> str | None:
    state = None
    for line in lines:
        state = _fence_state(state, line)
    return state


def paginate(text: str, limit: int = PAGE_LIMIT) -> list[str]:
    """Split text into pages of at most ``limit`` characters.

    Pages break at the last paragraph break that fits, then at a line break,
    then mid-line.  A page that ends inside a ``` fence is closed, and the next
    page reopens the fence with the same info string.
    """
    if not text or not text.strip():
        return []
    budget = limit - len(_FENCE_CLOSE)
    pending = text.split("\n")
    pages: list[str] = []
    lines: list[str] = []
    base = 0  # 1 when lines[0] is a reopened fence line
    used = 0  # len("\n".join(lines))
    state: str | None = None  # fence open at the end of lines

    while pending:
        line = pending[0]
        if len(lines) == base and not line.strip():
            pending.pop(0)
            continue
        sep = 1 if lines else 0
        if used + sep + len(line) <= budget:
            lines.append(line)
            used += sep + len(line)
            state = _fence_state(state, line)
            pending.pop(0)
        elif len(lines) > base:
            cut = next((i for i in range(len(lines) - 1, base, -1) if not lines[i].strip()), None)
            body = lines if cut is None else lines[:cut]
            carry = [] if cut is None else lines[cut + 1 :]
            while carry and not carry[0].strip():
                carry.pop(0)
            header = _fence_end(body)
            pages.append("\n".join(body).rstrip("\n") + (_FENCE_CLOSE if header else ""))
            lines = ([header] if header else []) + carry
            base = 1 if header else 0
            used = len("\n".join(lines))
            state = _fence_end(lines)
        else:
            if lines and budget - used - 1 < 1:
                lines, base, used, state = [], 0, 0, None
            sep = 1 if lines else 0
            avail = budget - used - sep
            piece, pending[0] = line[:avail], line[avail:]
            lines.append(piece)
            used += sep + len(piece)
            state = _fence_state(state, piece)

    if len(lines) > base:
        pages.append("\n".join(lines).rstrip("\n") + (_FENCE_CLOSE if state else ""))
    return [page for page in pages if page.strip()]


def plain_fallback(text: str) -> list[str]:
    """Chunks for a plain-text message when the embed post fails."""
    return paginate(text, limit=_CONTENT_LIMIT)


# Embed plumbing


def embed_size(embed: dict) -> int:
    """Characters counted against Discord's 6000-character embed total."""
    total = len(embed.get("title") or "") + len(embed.get("description") or "")
    total += len((embed.get("author") or {}).get("name") or "")
    total += len((embed.get("footer") or {}).get("text") or "")
    for field in embed.get("fields") or []:
        total += len(field.get("name") or "") + len(field.get("value") or "")
    return total


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    if limit <= 0:
        return ""
    return text[: limit - 1] + "…"


def _or(value, fallback: str) -> str:
    text = "" if value is None else str(value).strip()
    return text or fallback


def _field(name: str, value) -> dict:
    return {"name": name, "value": _or(value, "unknown"), "inline": True}


def _display_dir(path) -> str:
    if not path:
        return "unknown"
    return _HOME_PREFIX.sub("~", str(path), count=1)


def _fit(embed: dict) -> dict:
    """Trim the description, then field values, until the embed is within the total limit."""
    over = embed_size(embed) - EMBED_TOTAL_LIMIT
    if over > 0 and embed.get("description"):
        embed["description"] = _clip(embed["description"], len(embed["description"]) - over)
        if not embed["description"]:
            del embed["description"]
    for field in reversed(embed.get("fields", [])):
        over = embed_size(embed) - EMBED_TOTAL_LIMIT
        if over <= 0:
            break
        field["value"] = _clip(field["value"], len(field["value"]) - over) or _ZERO_WIDTH
    return embed


def _embed(color: int, *, title=None, description=None, author=None, fields=(), footer=None) -> dict:
    embed: dict = {"color": color}
    if author:
        embed["author"] = {"name": _clip(author, TITLE_LIMIT)}
    if title:
        embed["title"] = _clip(title, TITLE_LIMIT)
    if description:
        embed["description"] = _clip(description, DESCRIPTION_LIMIT)
    if fields:
        embed["fields"] = [
            {
                "name": _clip(str(f["name"]), FIELD_NAME_LIMIT) or _ZERO_WIDTH,
                "value": _clip(str(f["value"]), FIELD_VALUE_LIMIT) or _ZERO_WIDTH,
                "inline": bool(f.get("inline", True)),
            }
            for f in list(fields)[:MAX_FIELDS]
        ]
    if footer:
        embed["footer"] = {"text": _clip(footer, FOOTER_LIMIT)}
    return _fit(embed)


def _message(embed: dict, components: list[dict] | None = None) -> dict:
    payload: dict = {"embeds": [embed], "allowed_mentions": {"parse": []}}
    if components:
        payload["components"] = components
    return payload


def _cid(*parts) -> str:
    custom_id = ":".join(("jc", *(str(p) for p in parts)))
    if len(custom_id) > _CUSTOM_ID_LIMIT:
        raise ValueError(f"custom_id too long: {custom_id[:40]}...")
    return custom_id


def _button(label: str, custom_id: str, style: int = _SECONDARY, *, disabled: bool = False) -> dict:
    return {"type": _BUTTON, "style": style, "label": label, "custom_id": custom_id, "disabled": disabled}


def _row(*components: dict) -> dict:
    return {"type": _ACTION_ROW, "components": list(components)}


def _select(custom_id: str, placeholder: str, options: list[dict]) -> dict:
    return {
        "type": _STRING_SELECT,
        "custom_id": custom_id,
        "placeholder": placeholder,
        "min_values": 1,
        "max_values": 1,
        "options": options,
    }


def _footer(session_id: str, prefix: str | None) -> str:
    return f"{prefix} · {session_id}" if prefix else session_id


def _todos(meta) -> list[dict]:
    return (meta or {}).get("todos") or []


def _workers(meta) -> list[dict]:
    return (meta or {}).get("swarm_workers") or []


def _todo_lines(todos: list[dict]) -> str:
    lines = []
    for todo in todos[:_LIVE_TODO_LINES]:
        text = _clip(_or(todo.get("content"), "(untitled)"), _TODO_TEXT_LIMIT)
        status = todo.get("status")
        if status == "completed":
            lines.append(f"✓ {text}")
        elif status == "in_progress":
            lines.append(f"◐ **{text}**")
        else:
            lines.append(f"○ {text}")
    if len(todos) > _LIVE_TODO_LINES:
        lines.append(f"… and {len(todos) - _LIVE_TODO_LINES} more")
    return "\n".join(lines)


def _worker_name(worker: dict) -> str:
    return _or(
        worker.get("label") or worker.get("short_name") or worker.get("title") or worker.get("id"),
        "subagent",
    )


def _worker_status(worker: dict) -> str:
    return _or(worker.get("status"), "running" if worker.get("alive") else "idle")


def _worker_line(worker: dict) -> str:
    marker = "🟢" if worker.get("alive") else "✅"
    line = f"{marker} `{_worker_name(worker)}` · {_or(worker.get('model'), 'unknown')} · {_worker_status(worker)}"
    total = int(worker.get("todos_total") or 0)
    if total:
        line += f" · {int(worker.get('todos_completed') or 0)}/{total}"
    return line


def _usage_block(windows: list[dict]) -> str:
    rows = []
    for window in windows:
        label = _or(window.get("label"), "usage")[:9].ljust(9)
        pct = min(100.0, max(0.0, float(window.get("percent_used") or 0)))
        filled = round(pct / 100 * _BAR_WIDTH)
        bar = "█" * filled + "░" * (_BAR_WIDTH - filled)
        line = f"{label} {bar} {round(pct):>4}%"
        if window.get("reset_in"):
            line += f"  resets in {window['reset_in']}"
        rows.append(line)
    body = _clip("\n".join(rows) or "no limits reported", FIELD_VALUE_LIMIT - 12)
    return f"```text\n{body}\n```"


# Payloads


def opened_payload(record: dict, meta, web_url: str | None = None) -> dict:
    """Card posted when a handoff thread is opened."""
    sid = record["session_id"]
    buttons = [
        _button("Status", _cid("status", sid)),
        _button("Usage", _cid("usage", sid)),
        _button("Swarm", _cid("swarm", sid)),
    ]
    if web_url:
        buttons.append({"type": _BUTTON, "style": _LINK, "label": "Open in web", "url": web_url})
    embed = _embed(
        BLURPLE,
        author="Session handed off",
        title=_or(record.get("thread_name") or record.get("label"), "Session"),
        description="Reply in this thread to talk to the session. Start a message with `!` to keep it in Discord.",
        fields=session_fields(meta, include_place=True),
        footer="jcode",
    )
    return _message(embed, [_row(*buttons)])


def live_payload(session_id: str, meta, goal, elapsed_seconds: float) -> dict:
    """The "Working…" card shown while a turn runs."""
    todos = _todos(meta)
    active = next((t.get("content") for t in todos if t.get("status") == "in_progress"), None)
    workers = _workers(meta)
    swarm_label = f"Swarm ({len(workers)})" if workers else "Swarm"
    embed = _embed(
        BLURPLE,
        author=f"Working… · {fmt_duration(elapsed_seconds)}",
        title=_or(active, "Working"),
        description=_todo_lines(todos),
        fields=session_fields(meta, goal),
        footer=_footer(session_id, goal_line(goal)),
    )
    components = [_row(_button("Stop", _cid("stop", session_id), _DANGER), _button(swarm_label, _cid("swarm", session_id)))]
    return _message(embed, components)


def reply_payload(
    session_id: str,
    pages: list[str],
    index: int,
    fields: list[dict],
    *,
    goal_text: str | None = None,
    error: bool = False,
) -> dict:
    """The finished reply, one page at a time, with a pager when there is more than one page."""
    pages = list(pages) or ["(no output)"]
    count = len(pages)
    index = min(max(index, 0), count - 1)
    position = f"Page {index + 1} / {count} · " if count > 1 else ""
    embed = _embed(
        RED if error else GREEN,
        author="Turn failed" if error else "Turn complete",
        description=pages[index],
        fields=fields,
        footer=_footer(f"{position}{session_id}", goal_text),
    )
    components = []
    if count > 1:
        components.append(
            _row(
                _button("◀ Prev", _cid("page", index - 1), _PRIMARY, disabled=index == 0),
                _button(f"{index + 1} / {count}", _cid("pageno"), disabled=True),
                _button("Next ▶", _cid("page", index + 1), _PRIMARY, disabled=index == count - 1),
            )
        )
    components.append(
        _row(
            _button("Status", _cid("status", session_id)),
            _button("Swarm", _cid("swarm", session_id)),
            _button("Usage", _cid("usage", session_id)),
        )
    )
    return _message(embed, components)


def status_payload(session_id: str, meta, goal) -> dict:
    """Session status card; blue while the session looks busy, green otherwise."""
    session = (meta or {}).get("session") or {}
    todos = _todos(meta)
    busy = any(t.get("status") == "in_progress" for t in todos) or (
        str(session.get("status") or "").lower() in _BUSY_STATUSES
    )
    embed = _embed(
        BLURPLE if busy else GREEN,
        author="Status",
        title=_or(session.get("title") or session.get("short_name"), session_id),
        description=_todo_lines(todos) or "No todos.",
        fields=session_fields(meta, goal),
        footer=_footer(session_id, goal_line(goal)),
    )
    components = [_row(_button("Swarm", _cid("swarm", session_id)), _button("Usage", _cid("usage", session_id)))]
    return _message(embed, components)


def usage_payload(usage, tokens) -> dict:
    """Provider limit bars and today's token totals."""
    usage = usage or {}
    providers = (usage.get("providers") or [])[:_USAGE_PROVIDERS]
    fields = [
        {"name": _or(p.get("name"), "provider"), "value": _usage_block(p.get("windows") or []), "inline": False}
        for p in providers
    ]
    today = ((tokens or {}).get("periods") or {}).get("today")
    if today:
        fields.append(
            {
                "name": "Today",
                "value": f"{fmt_count(today.get('input') or 0)} in · {fmt_count(today.get('output') or 0)} out",
                "inline": True,
            }
        )
    description = None
    if not providers:
        if usage.get("error"):
            description = f"Usage is unavailable: {usage['error']}"
        else:
            description = "No providers reported usage."
    return _message(_embed(BLURPLE, title="Usage", description=description, fields=fields))


def swarm_payload(session_id: str, workers) -> dict:
    """List of subagents with an inspect menu."""
    workers = list(workers or [])
    count = len(workers)
    title = f"Swarm · {count} subagent{'' if count == 1 else 's'}"
    if not workers:
        return _message(_embed(BLURPLE, title=title, description="No subagents in this session."))
    lines = [_worker_line(w) for w in workers[:_SWARM_LINES]]
    if count > _SWARM_LINES:
        lines.append(f"… and {count - _SWARM_LINES} more")
    options = [
        {
            "label": _worker_name(w)[:100],
            "value": str(w.get("id"))[:100],
            "description": f"{_or(w.get('model'), 'unknown')} · {_worker_status(w)}"[:100],
        }
        for w in workers[:_SWARM_OPTIONS]
    ]
    embed = _embed(BLURPLE, title=title, description="\n".join(lines))
    select = _select(_cid("inspect", session_id), "Inspect a subagent…", options)
    return _message(embed, [_row(select)])


def worker_payload(worker: dict) -> dict:
    """Detail card for one subagent."""
    worker = worker or {}
    alive = bool(worker.get("alive"))
    total = int(worker.get("todos_total") or 0)
    done = int(worker.get("todos_completed") or 0)
    tail = str(worker.get("output_tail") or "")[-_OUTPUT_TAIL:]
    body = "No output yet."
    if tail.strip():
        body = "```text\n" + tail.replace("```", "'''") + "\n```"
    fields = [
        _field("Model", worker.get("model")),
        _field("Status", _worker_status(worker)),
        _field("Todos", f"{done} / {total}" if total else "none"),
    ]
    return _message(
        _embed(
            BLURPLE if alive else GREEN,
            title=_worker_name(worker),
            description=body,
            fields=fields,
        )
    )


def model_picker_payload(session_id: str, models, current_model: str, current_effort: str) -> dict:
    """Model and reasoning-effort selects."""
    entries = models.get("models", []) if isinstance(models, dict) else (models or [])
    available = [m for m in entries if m.get("available") and m.get("id")][:_SWARM_OPTIONS]
    description = f"Current: **{current_model}** · effort **{current_effort}**"
    components = []
    if available:
        options = []
        matched = False
        for m in available:
            is_current = not matched and bool(current_model) and current_model in (m.get("id"), m.get("model"))
            matched = matched or is_current
            options.append(
                {
                    "label": _or(m.get("label") or m.get("model"), str(m["id"]))[:100],
                    "value": str(m["id"])[:100],
                    "description": _or(m.get("provider_label"), "provider")[:100],
                    "default": is_current,
                }
            )
        components.append(_row(_select(_cid("model", session_id), "Select a model", options)))
    else:
        description += "\nNo models are available."
    effort_options = [{"label": e, "value": e, "default": e == current_effort} for e in EFFORTS]
    components.append(_row(_select(_cid("effort", session_id), "Select effort", effort_options)))
    return _message(_embed(BLURPLE, title="Model", description=description), components)


def notice_payload(title: str, body: str = "", color: int = GREEN) -> dict:
    """A single plain embed."""
    return _message(_embed(color, title=title, description=body))


def error_payload(reason: str, retry_custom_id: str | None = None) -> dict:
    """Delivery failure card, with an optional Retry button."""
    components = None
    if retry_custom_id:
        if len(retry_custom_id) > _CUSTOM_ID_LIMIT:
            raise ValueError("retry custom_id too long")
        components = [_row(_button("Retry", retry_custom_id))]
    return _message(
        _embed(RED, title="Couldn't deliver your message", description=reason),
        components,
    )


def help_payload() -> dict:
    """List of slash commands."""
    lines = [f"`/{name}` — {description}" for name, description in COMMAND_HELP]
    lines.append("Plain messages go to the session. Start a message with `!` to keep it in Discord.")
    return _message(_embed(BLURPLE, title="jcode commands", description="\n".join(lines)))


# Interaction parsing


def option_value(interaction_data, name: str):
    """Value of a top-level option, or of an option in the first subcommand."""
    options = (interaction_data or {}).get("options") or []
    for option in options:
        if option.get("name") == name and "value" in option:
            return option["value"]
    if options and options[0].get("type") == 1:
        for option in options[0].get("options") or []:
            if option.get("name") == name:
                return option.get("value")
    return None


def subcommand(interaction_data) -> str | None:
    """Name of the first subcommand, or None."""
    options = (interaction_data or {}).get("options") or []
    if options and options[0].get("type") == 1:
        return options[0].get("name")
    return None


def parse_custom_id(custom_id: str) -> tuple[str, list[str]]:
    """Split "jc:<action>:<arg>..." into (action, args)."""
    if not custom_id or not custom_id.startswith("jc:"):
        return "", []
    parts = custom_id.split(":")[1:]
    return parts[0], parts[1:]
