# 0003. Integrations hang off jcode's turn_end hook

Status: Accepted (recorded from the existing design)

## Context

Goals, push notifications and Discord replies all need to know when a turn finishes and what it produced. jcode can run a command after each turn (`[hooks] turn_end`) with the session, status, duration and reply in environment variables. It runs it detached, as an observer that can't affect the turn.

## Decision

One wrapper, `scripts/jcode-turn-end-all.sh`, is the `turn_end` hook. It runs a small script per integration, and each one posts to a loopback endpoint: `/api/v2/internal/turn-end` (goals, push) and `:8090/handoff/post` (Discord). Each script fails open and never blocks the turn. The scripts live in this repo and run from the deployed checkout.

## Consequences

- jcode Cloud gets turn events without patching jcode or keeping a socket open per session.
- A missing or broken hook fails silently: goals don't advance and Discord shows "No reply received". `~/.jcode/handoff-hook.log` shows whether the hook ran.
- jcode passes only the first 4000 characters of the reply, so the API reads the full reply from the session file when it needs more.
- The hook carries no credential. `/api/v2/internal/turn-end` skips login only for direct loopback requests without `X-Forwarded-For`, so any local process can post to it. The `:8090` listener has no check at all.
- The wrapper exists because the host config sets `turn_end` to a single command. Current jcode also accepts a list (`HookCommands`), so `turn_end = ["…handoff.sh", "…goal-turn-end.sh"]` could replace the wrapper on hosts whose jcode version supports it.
