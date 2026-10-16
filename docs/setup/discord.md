# Discord handoff

A handoff moves a session into a Discord thread. You can keep talking to the session from the thread, and the bot posts each reply there. How it works end to end: [flows](../architecture/flows.md#discord-handoff).

Replies need the `turn_end` hook. Set it up first: [hooks](hooks.md).

The Discord handoff runs inside `jcode-api-beta`. Each handoff creates one thread in the configured channel, named after the label. Messages typed in that thread go to the session through the same path as the web UI. Messages starting with `!` and empty messages are not delivered.

Cards are Discord embeds. The opened card shows the session's model, effort, subagents, tokens and todos. While a turn runs, a "Working…" card is edited in place every `JCODE_HANDOFF_LIVE_INTERVAL` seconds with elapsed time and todos. When the turn ends, that card becomes the reply, with Prev/Next buttons for long replies. A reply that fails to deliver gets a Retry button. The bot's status shows "Working on <session>" (online) while a turn runs and "Waiting for you" (idle) otherwise, updated at most every 15 s.

Slash commands, registered for the server on connect:

- `/status`: Session card: model, subagents, todos
- `/model`: Switch model
- `/effort`: Set reasoning effort
- `/usage`: Provider limits and today's tokens
- `/swarm`: Subagents and what each is doing
- `/goal`: Work until a judge says it's done
- `/plan`: Plan before changing anything
- `/rename`: Rename the session and this thread
- `/stop`: Cancel the running turn
- `/release`: End the handoff for this thread
- `/handoff`: Open a handoff thread for a session (channel only)
- `/help`: List these commands

The commands are visible to members with Manage Server. Invite the bot with the `bot` and `applications.commands` scopes, or the commands do not appear. Commands and buttons arrive over the gateway, so leave the app's Interactions Endpoint URL empty in the Discord developer portal. Discord limits thread renames to 2 per 10 minutes, so `/rename` may leave the thread name unchanged while the session title still changes.

- The Discord gateway runs on one daemon thread. Discord's resume URL is stored with `?v=10&encoding=json`.
- Replies reach Discord only through the `turn_end` hook (`scripts/jcode-turn-end-all.sh`, which runs `scripts/jcode-turn-end-handoff.sh`). After each turn it posts `{session_id, text, status, duration_ms, error}` to `127.0.0.1:${JCODE_HANDOFF_PORT}/handoff/post`. jcode passes hooks only the first 4000 characters of the reply, so the API reads the full reply from the session file when the text was cut off. Without the hook, each turn's card ends as "No reply received".
- The listener on that port also serves `/handoff/start`, `/handoff/stop` and `/health`. It is loopback-only. If the port is taken, the API logs an error and starts without it. `/handoff/post` still accepts the older form, a single `text` with jcode's status line in it.
- `GET /api/v2/handoff/status` is loopback-only. It returns `gateway_connected` and the active records.
- Missing config returns 503 and names the setting. Discord 401/403/404 return 502, and timeouts return 504.
