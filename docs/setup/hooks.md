# The turn_end hook

jcode runs a `turn_end` hook after every agent turn. jcode Cloud uses it for three things:

| Feature | Script | Sends |
|---|---|---|
| Discord replies | `scripts/jcode-turn-end-handoff.sh` | `POST 127.0.0.1:8090/handoff/post` with `{session_id, text, status, duration_ms, error}` |
| Goal judging | `scripts/goal-turn-end.sh` | `POST 127.0.0.1:8081/api/v2/internal/turn-end` with `{session_id, status}` |
| "Turn finished/failed" push | `scripts/goal-turn-end.sh` | the same request; the API sends the push |

`scripts/jcode-turn-end-all.sh` runs both scripts. Point jcode at it:

```toml
# ~/.jcode/config.toml
[hooks]
turn_end = "/home/ubuntu/jcode-ui-v2/scripts/jcode-turn-end-all.sh"
```

Use the checkout you deploy from, so the hook updates with each deploy. A symlink to the wrapper (for example `/usr/local/bin/jcode-turn-end-all.sh`) also works; the wrapper finds its sibling scripts through the link.

## How jcode runs it

From *jcode* `crates/jcode-base/src/hooks.rs` and `crates/jcode-app-core/src/agent/turn_execution.rs`:

- It is an **observer**: spawned detached, fire-and-forget. A failing hook is logged and never affects the turn.
- It runs after every turn of every session, including goal-judge sessions. The turn push goes out for any session; goal judging and Discord replies ignore sessions without a goal or a handoff.
- The environment it gets:

| Variable | Value |
|---|---|
| `JCODE_HOOK_EVENT` | `turn_end` |
| `JCODE_HOOK_SESSION_ID` | the session |
| `JCODE_HOOK_STATUS` | `ok` or `error` |
| `JCODE_HOOK_DURATION_MS`, `JCODE_HOOK_MODEL` | turn duration, model |
| `JCODE_HOOK_LAST_ASSISTANT_TEXT` | the reply, **first 4000 characters only** |
| `JCODE_HOOK_ERROR` | error text when the status is `error` |
| `JCODE_HOOK_*_TOKENS` | input, output, cache read and write tokens |
| `JCODE_HOOKS_DISABLED` | `1`, so jcode calls from the hook don't fire hooks again |

Because of the 4000-character cap, the API reads the full reply from the session file when the hook's text was cut off. jcode saves the final message before it fires the hook.

## Check that it runs

```bash
tail -n 5 ~/.jcode/handoff-hook.log
```

Every turn adds a line like `2026-10-15T16:07:26+00:00 EVENT=turn_end SID=session_… STATUS=ok DISABLED=1`. No lines after a turn means jcode isn't running the hook: check the path in `config.toml` and that the scripts are executable. Lines but no Discord reply means the post failed: see the [runbook](../operations/runbook.md#discord-says-no-reply-received).

## Changing the hooks

- Keep each script fail-open (`|| true`, `exit 0`), so a broken hook can't affect jcode.
- The Discord post runs as a background child with a 1.5 s socket timeout and a 2 s alarm, so it never delays the goal hook.
- `/handoff/post` still accepts the older single-`text` form with jcode's status line in it, so hosts can switch scripts before or after the API is deployed. Deploy the API first: older APIs ignore the `status` field, so every turn would show as "Turn complete".
