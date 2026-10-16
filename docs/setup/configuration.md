# Configuration

The API reads its settings from environment variables (`api/config.py`). The defaults assume the user `ubuntu` with jcode in `~/.jcode`. On any other host, set the paths for your user.

| Variable | Default | Purpose |
|---|---|---|
| `JCODE_BIN` | `/home/ubuntu/.local/bin/jcode` | jcode executable, used for usage data |
| `JCODE_USER_HOME` | empty | Optional home override for jcode |
| `JCODE_RUNTIME_DIR` | `~/.jcode/run` | Runtime/socket directory shared with jcode |
| `JCODE_CONFIG_PATH` | `~/.jcode/config.toml` | jcode config (models list) |
| `JCODE_UI_TOKEN_FILE` | `~/.jcode/ui-token` | Gateway token file. The API uses it for its own gateway sockets; clients never receive it. |
| `JCODE_AUTH_DB` | `~/.jcode/cloud-auth.sqlite3` | Users, per-device credentials, caps and login rate limits (hashed tokens only). Example: `/var/lib/jcode-cloud/auth.sqlite3`. Back it up with `~/.jcode`. |
| `JCODE_ALLOWED_HOSTS` | empty | Extra Host names accepted by the request guard, comma-separated. Names only, no scheme. Example: `cloud.example.com`. Built-in: loopback, `jcode-cloud`, `*.ts.net` and `100.64.0.0/10`. |
| `JCODE_PUBLIC_ORIGINS` | empty | Extra browser origins allowed for cross-origin writes and WebSockets, comma-separated. Use a full origin, such as `https://cloud.example.com`, or a bare host name to match any scheme. |
| `JCODE_PUSH_DEVICES_PATH` | `~/.jcode/push-devices.json` | Registered APNs device tokens |
| `JCODE_PUSH_WATCHER` | `1` | Set to `0` to stop the background watcher that sends "session stopped" and crash pushes. It checks every 15 s and does nothing without an APNs key. Turn and goal pushes don't use it. |
| `JCODE_GATEWAY_WS` | empty | Gateway URL. When empty, `ws://127.0.0.1:7643/ws`. Keep it on loopback: `api/sessions.py` ignores any other host. |
| `JCODE_SESSIONS_DIR` | `~/.jcode/sessions` | Session JSON files |
| `JCODE_SESSIONS_DB` | `~/.jcode/session-metadata-v1.sqlite3` | Session metadata fallback |
| `JCODE_ACTIVE_PIDS` / `JCODE_INTERNAL_PIDS` | `~/.jcode/active_pids`, `~/.jcode/internal_pids` | Session PID markers |
| `JCODE_FOCUSED_SESSION` | `~/.jcode/last_focused_client_session` | Last focused session |
| `JCODE_TODOS_DIR` | `~/.jcode/todos` | Session todo lists |
| `JCODE_ATTACHMENTS_DIR` | `~/.jcode/attachments` | Uploaded attachments |
| `JCODE_ROLLUP_PATH` | `~/.jcode/usage-rollup.json` | Token usage rollup |
| `JCODE_MAC_USAGE_PATH` | `~/.jcode/usage-mac.json` | Optional usage snapshot from another machine |
| `JCODE_PROVIDER_ACTIVITY_PATH` | `~/.jcode/provider_activity.json` | Provider last-used data |
| `JCODE_ANTIGRAVITY_AUTH_DIR` | `~/.local/share/cliproxyapi-antigravity/auth` | Antigravity quota credentials |
| `JCODE_ZAI_ENV` | `~/.config/jcode/zai.env` | File containing `ZHIPU_API_KEY` (or set `ZHIPU_API_KEY` directly) |
| `JCODE_GRAPHS_DIR` | `~/.jcode/graphs` | Graphify JSON |
| `JCODE_GRAPH_NODES` | `1200` | Node limit when serving a graph |
| `JCODE_BRAIN_DIR` | `/home/ubuntu/brain` | Brain Markdown workspace |
| `JCODE_GOALS_DIR` | `~/.jcode/goals` | Goal state |
| `JCODE_GOAL_JUDGE_MODEL` / `JCODE_GOAL_JUDGE_EFFORT` | `claude:claude-opus-5-5`, `high` | Model that judges goals |
| `JCODE_HANDOFF_ENABLED` | `1` | Set to `0` to skip the Discord handoff gateway and listener |
| `JCODE_HANDOFF_PORT` | `8090` | Loopback port of the turn-end compatibility listener |
| `JCODE_HANDOFF_DISCORD_TOKEN` / `JCODE_HANDOFF_CHANNEL_ID` | unset | Discord bot token and handoff channel. Falls back to `DISCORD_BOT_TOKEN` / `DISCORD_CHANNEL_ID`, then `[safety]` `discord_bot_token` / `discord_channel_id` in `~/.jcode/config.toml` |
| `JCODE_HANDOFF_STATE` | `~/.jcode/handoff.json` | Handoff thread records |
| `JCODE_HANDOFF_ALLOWED_USERS` | unset (everyone) | Comma-separated Discord user IDs allowed to use the handoff bot |
| `JCODE_HANDOFF_WEB_URL` | unset | Web app base URL. When set, the opened card gets an "Open in web" link |
| `JCODE_HANDOFF_LIVE_INTERVAL` | `5` | Seconds between edits of the "Working…" card (minimum 1) |
| `USAGE_TTL_SECS` | `20` | Usage cache lifetime |
| `JCODE_USAGE_TZ` | `America/Toronto` | Timezone that defines a usage "day" |
| `JCODE_API_VERSION` | `2.0` | Version reported by `/health` |

In this table `~` stands for `/home/ubuntu`, which is what the code defaults to; it doesn't expand to the current user.

Discord handoff and push have their own pages: [Discord handoff](discord.md), [push notifications](push.md).

## Going public

When Caddy fronts the API on a public host name, the API's environment needs these. The full steps are in [deploy](deploy.md#going-public-https-and-locking-down-the-gateway).

```ini
Environment=JCODE_ALLOWED_HOSTS=cloud.example.com
Environment=JCODE_PUBLIC_ORIGINS=https://cloud.example.com
Environment=JCODE_AUTH_DB=/home/ubuntu/.jcode/cloud-auth.sqlite3
```

Without `JCODE_ALLOWED_HOSTS` the API answers `403 Forbidden host`. Without `JCODE_PUBLIC_ORIGINS`, browser writes and WebSockets from the public origin are refused. Keep `JCODE_GATEWAY_WS` on loopback and bind the gateway itself to `127.0.0.1` (see the jcode table above).

## Web

- `API_ORIGIN`: where Next.js proxies `/api/v2`. Default `http://127.0.0.1:8081`. Set it **before** `npm run build`.
- `NEXT_PUBLIC_API_WS_ORIGIN`: the origin the browser opens the gateway WebSocket on, for example `ws://100.x.y.z:8081`. Empty means the page's own host at `/api/v2/gateway/ws`. Use it only when Next cannot proxy WebSocket upgrades. It is built into the bundle, so set it **before** `npm run build`.
- `MOCKS=1`: use mock data for UI-only work. `web/next.config.ts` turns it into `NEXT_PUBLIC_MOCKS=1`. With mocks on, sign-in, `/auth/me`, usage and the other data calls return fixtures and never reach the API, so login is skipped.

Keep keys and token files out of the repo, logs and commits.

## jcode settings this project depends on

| Where | Setting | Why |
|---|---|---|
| `~/.jcode/config.toml` | `[hooks] turn_end` | Goals, push and Discord replies. See [hooks](hooks.md). |
| `~/.jcode/config.toml` | `[safety] discord_bot_token`, `discord_channel_id` | Fallback Discord settings for the handoff. |
| `~/.jcode/config.toml` | `[providers]`, `default_model`, `model_picker_providers` | The model picker in Chat (`GET /models`). |
| jcode gateway | running on port 7643 | Live streaming and pairing. In the jcode TUI, `/remote status` shows it and `/remote on` enables it. |
| jcode daemon environment, or `~/.jcode/config.toml` `[gateway] bind_addr` | `JCODE_GATEWAY_BIND_ADDR=127.0.0.1` or `bind_addr = "127.0.0.1"` | Binds the gateway to loopback. Set it when Caddy fronts the API, so the API is the only route in. The default `0.0.0.0` exposes the gateway to the network. Restart the daemon to apply it. |
| `~/.jcode/ui-token` | token of one paired device | The API's own gateway access. Clients never receive it. See [install](install.md#4-give-the-api-a-gateway-token). |
