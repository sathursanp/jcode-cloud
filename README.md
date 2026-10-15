# jcode Cloud

A self-hosted control plane for [jcode](https://github.com/1jehuang/jcode). It runs next to a jcode server and gives you a web app and an iOS app for:

- **Dashboard:** provider quota rings, token usage per provider (Token flow), and recent sessions.
- **Chat:** live jcode sessions over the gateway WebSocket, with images, file attachments and goals (`/goal`).
- **Brain:** a git-backed Markdown workspace with an editor, search, backlinks and trash.
- **Graphs:** Graphify code graphs, with on-demand and nightly rebuilds.

## Architecture

```text
browser / iOS app ──► Next.js (web/)     :8080
                        └─ /api/v2/*  ──► FastAPI (api/)  127.0.0.1:8081
browser / iOS app ──────────────────────► jcode gateway   ws://<host>:7643/ws
```

- **Next.js** serves the UI and rewrites `/api/v2/*` to FastAPI. The destination is `API_ORIGIN`, and it is fixed **at build time**.
- **FastAPI** listens on loopback only. It reads jcode's files (sessions, usage, runtime) and the Brain and graph directories, and it never stores provider credentials.
- **The jcode gateway** is reached directly by clients for live streaming. `POST /api/v2/gateway-token` hands clients the gateway token and target session.

Run it on a private network such as a tailnet, or behind your own auth. Nothing here adds a login of its own.

## Repository layout

| Path | Contents |
|---|---|
| `api/` | FastAPI service: sessions, usage, tokens, Brain, graphs, goals, attachments. Tests are in `api/tests/`. |
| `web/` | Next.js app (`src/app`: dashboard, `chat`, `brain`, `graphs`). Tests are in `web/tests/`. |
| `ios/` | SwiftUI app (`JCodeMobile`) and the `JCodeKit` package. See [`ios/README.md`](ios/README.md). |
| `scripts/` | Deploy, screenshot and graph refresh scripts, the jcode `turn_end` hook scripts, and the systemd timer units. |
| `graphify-out/` | Generated Graphify output for this repo. |

## Features

### Dashboard
- **Usage rings** per provider, from `jcode usage --json`. They cover Claude, ChatGPT, Antigravity (Gemini), Z.AI and DeepSeek. Antigravity quota is read from the cliproxy auth directory.
- **Token flow:** daily input/output tokens, with a 7-day chart per provider. Sessions are labelled by their model first, then their provider key. For example, a `gemini-*` model counts as Antigravity even when it runs through another provider key. Totals are kept in a rollup file, so history survives session pruning.
- **Recent sessions** with search, and a button to start a new session.

### Chat
- Live sessions over the gateway: streaming text, tool calls, interrupts, and model and effort selection.
- Transcript images (tool screenshots, sent photos) are served by the API. File attachments can be uploaded and downloaded per session.
- **Goals:** set a goal on a session, then pause, resume or clear it. After each turn a judge model decides whether the goal is met. This needs the `turn_end` hook (`scripts/jcode-turn-end-all.sh`).

### Brain
- Markdown pages under `JCODE_BRAIN_DIR`, organised in a folder tree. You can create, edit, move pages to trash and restore them.
- Full-text search, backlinks and a link graph.
- Saves check the page revision, so a stale save returns **409** instead of overwriting.

### Graphs
- Serves Graphify JSON from `JCODE_GRAPHS_DIR`. Rebuilds run as background jobs whose status you can poll.
- A nightly AST-only refresh (no AI) is available as a systemd timer.

### Across the app
- **Tab titles and icon:** every web page is titled `<Page> - jcode Cloud`, with the jcode Cloud mark as the favicon. The mark also heads the web icon bar (it links to the dashboard), sits before "JCODE / OPERATIONS" on the iOS dashboard, and is the iOS app icon in Light, Dark and Tinted versions. The favicon switches to a light version when the computer or browser is in light mode (Chrome, Edge and Firefox; Safari keeps the dark one).
- **Loading screen:** while the API is starting, the web UI and the iOS app show the mark on a plain background until `GET /api/v2/health` answers. After 8 s it adds "Waiting for the jcode API…".
- **Light mode:** web and iOS follow the system's light or dark setting by default. On the web, the button at the bottom of the left icon bar cycles System, Light and Dark, and the browser remembers it. On iOS it is Settings › Appearance.
- **Push notifications (iOS):** the API can send pushes when a turn finishes or fails, a goal is met, fails or stops, or a session stops or crashes. Each iPhone picks its events in Settings › Notifications. See [Push notifications](#push-notifications).

## API reference

All routes are under `/api/v2`.

| Area | Routes |
|---|---|
| Health and models | `GET /health`, `GET /models` |
| Usage | `GET /usage`, `GET /tokens` (add `?refresh=1` to recompute) |
| Gateway | `POST /gateway-token` |
| Sessions | `GET /sessions`, `POST /sessions`, `GET /sessions/{id}`, `GET /sessions/{id}/meta`, `GET /sessions/{id}/messages` (`limit`, `before`, `after`), `POST /sessions/{id}/messages`, `GET /sessions/{id}/images/{message}/{block}` |
| Attachments | `POST /sessions/{id}/attachments`, `GET /sessions/{id}/attachments`, `GET …/attachments/{aid}/download`, `GET …/attachments/{aid}/inline` |
| Goals | `GET/PUT/DELETE /sessions/{id}/goal`, `POST /sessions/{id}/goal/pause`, `POST /sessions/{id}/goal/resume`, `POST /internal/turn-end` |
| Brain | `GET /brain/tree`, `GET /brain/pages`, `GET/PUT/POST/DELETE /brain/pages/{path}`, `POST/DELETE /brain/folders/{path}`, `GET /brain/trash`, `POST /brain/trash/{id}/restore`, `DELETE /brain/trash/{id}`, `GET /brain/search`, `GET /brain/backlinks/{path}`, `GET /brain/graph` |
| Graphs | `GET /graphs`, `GET /graphs/{name}`, `POST /graphs/{name}/rebuild`, `GET /graphs/{name}/job` |

## Requirements

- Node.js 22 and npm
- Python 3.12 with `venv`
- jcode installed, with its server and gateway running as the **same user** as the API
- Optional: Graphify (graphs), a Mac with Xcode (iOS app)

## Install

```bash
git clone <your-fork-url> jcode-cloud
cd jcode-cloud

python3.12 -m venv api/.venv
api/.venv/bin/pip install -r api/requirements.txt

cd web && npm ci
```

Use the venv only; don't install the Python dependencies with system `pip`.

## Configuration

The API reads its settings from environment variables (`api/config.py`). The defaults assume the user `ubuntu` with jcode in `~/.jcode`. On any other host, set the paths for your user.

| Variable | Default | Purpose |
|---|---|---|
| `JCODE_BIN` | `/home/ubuntu/.local/bin/jcode` | jcode executable, used for usage data |
| `JCODE_USER_HOME` | empty | Optional home override for jcode |
| `JCODE_RUNTIME_DIR` | `~/.jcode/run` | Runtime/socket directory shared with jcode |
| `JCODE_CONFIG_PATH` | `~/.jcode/config.toml` | jcode config (models list) |
| `JCODE_UI_TOKEN_FILE` | `~/.jcode/ui-token` | Gateway token file |
| `JCODE_GATEWAY_WS` | empty | Gateway URL; when empty, it is derived as port `7643` on the request host |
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

### Discord handoff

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

### Push notifications

The API sends iOS pushes through Apple Push Notification service (APNs). It needs an APNs auth key from the Apple Developer account that signs the app:

1. In Certificates, Identifiers & Profiles, enable **Push Notifications** for the app ID (`com.jcode.cloud` by default).
2. Under Keys, create a key with **Apple Push Notifications service (APNs)** and download the `.p8` file. Note its Key ID and your Team ID.
3. Copy the `.p8` to the server (for example `~/.jcode/AuthKey_<KEYID>.p8`, mode 600) and set:

| Variable | `[push]` key in `config.toml` | Meaning |
|---|---|---|
| `JCODE_APNS_KEY_PATH` | `apns_key_path` | Path to the `.p8` key |
| `JCODE_APNS_KEY_ID` | `apns_key_id` | The key's ID |
| `JCODE_APNS_TEAM_ID` | `apns_team_id` | Your Apple Team ID |
| `JCODE_APNS_TOPIC` | `apns_topic` | App bundle ID, default `com.jcode.cloud` |
| `JCODE_PUSH_DEVICES_PATH` | | Registered devices, default `~/.jcode/push-devices.json` |

Without a key, push is off and the iOS Settings screen says so. Turn events need the `turn_end` hook (`scripts/jcode-turn-end-all.sh`). "Turn finished" is not sent while a goal is running; the goal's own result is. Stopped and crashed sessions are found by a watcher that checks every 15 s. Routes: `GET /push/status`, `POST /push/devices`, `DELETE /push/devices/{token}`.

Web:

- `API_ORIGIN`: where Next.js proxies `/api/v2`. Default `http://127.0.0.1:8081`. Set it **before** `npm run build`.
- `MOCKS=1`: use mock data for UI-only work.

Keep keys and token files out of the repo, logs and commits.

## Development

```bash
# API
cd api && .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8081 --reload

# Web (second shell)
cd web && npm run dev -- -p 8080
```

Open `http://localhost:8080`. For UI-only work without jcode, run `MOCKS=1 npm run dev -- -p 8080`.

## Deploy

Run the API and web as two systemd services. Example units:

```ini
# api service
WorkingDirectory=<repo>/api
Environment=JCODE_RUNTIME_DIR=<home>/.jcode/run
ExecStart=<repo>/api/.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8081

# web service
WorkingDirectory=<repo>/web
Environment=PORT=8080
Environment=NODE_OPTIONS=--max-old-space-size=1024
ExecStart=/usr/bin/env npx next start -p 8080
```

Three deploy scripts build on the host. All take an exclusive deploy lock (so two deploys never overlap) and the same flags: `--check-only` runs only the checks, `--no-restart` stops before the restart, and `--allow-dirty` skips the clean-tree check.

| Script | Deploys | Steps |
|---|---|---|
| `scripts/deploy-api.sh` | Backend | Refuses uncommitted changes in `api/`; installs `api/requirements.txt` into `api/.venv` (creating it if missing); runs the API tests; restarts `jcode-api-beta` and polls `:8081/api/v2/health`; warns if another process holds the Discord handoff port (`JCODE_HANDOFF_PORT`, default 8090). |
| `scripts/deploy-ui.sh` | Web UI | Refuses uncommitted changes in `web/`; runs `tsc` and lint; checks for at least 1.5 GB of free memory, then runs `npm run build` (memory-capped when a systemd user scope is available); restarts `jcode-cloud` and polls `:8080/api/v2/health`. |
| `scripts/deploy.sh` | Both | Runs `deploy-api.sh`, then `deploy-ui.sh`, under one lock. If the backend step fails, the UI is not deployed. |

The repo path defaults to `/home/ubuntu/jcode-ui-v2`; set `JCODE_UI_ROOT` to use another checkout. The unit names are set at the top of each script, so edit them for your host.

Health checks:

```bash
curl -fsS http://127.0.0.1:8081/api/v2/health   # API
curl -fsS http://127.0.0.1:8080/api/v2/health   # through the Next.js proxy
```

### Optional pieces
- **Nightly graph refresh:** copy `scripts/systemd/jcode-graph-refresh.{service,timer}` to `/etc/systemd/system/`, adjust the paths, then run `systemctl enable --now jcode-graph-refresh.timer`. It runs daily at 03:00 Toronto time.
- **Turn-end hook (goals, push and Discord replies):** point jcode's `turn_end` hook at the wrapper in this checkout:

  ```toml
  # ~/.jcode/config.toml
  [hooks]
  turn_end = "/path/to/jcode-cloud/scripts/jcode-turn-end-all.sh"
  ```

  The wrapper runs `jcode-turn-end-handoff.sh` (sends the reply to the Discord thread; logs to `~/.jcode/handoff-hook.log`), then `goal-turn-end.sh` (posts to `/api/v2/internal/turn-end` for goal judging and push). Each one does nothing for sessions without a handoff or a goal, and neither can fail or delay the turn. A symlink to the wrapper, for example in `/usr/local/bin`, also works.

## iOS app

`ios/` has the SwiftUI app and the `JCodeKit` package (gateway protocol, transcript reducer, usage models). On a Mac with Xcode:

```bash
./scripts/install-ios-mac.sh              # install on a connected iPhone
./scripts/install-ios-mac.sh --simulator  # build and launch on the booted simulator
```

To connect, either pair with `jcode pair` (code or QR) or open `jcode-cloud://connect?host=<your-host>`. See [`ios/README.md`](ios/README.md) for signing, tests and the production checklist.

## Testing

```bash
cd api && .venv/bin/python -m pytest -q        # API
cd web && npm run lint && node --test tests/*.test.mjs  # web
cd ios && swift test                           # JCodeKit (macOS)
```

For UI screenshots, `node scripts/shot.mjs <url> <out.png> [--wait …] [--click …]` runs headless Chromium in a throwaway context.

## Troubleshooting

- **Build killed or out of memory:** `next build` needs about 1.5 GB. Free some memory or add swap. `deploy-ui.sh` (and so `deploy.sh`) checks this before it builds. For API-only changes, `deploy-api.sh` skips the build entirely.
- **The UI calls the wrong API:** `API_ORIGIN` is baked in at build time, so rebuild after you change it.
- **Chat won't connect:** check that the gateway is running on `:7643`, that `JCODE_UI_TOKEN_FILE` exists, and that the API runs as the same user as jcode.
- **Usage or tokens look stale:** call `/api/v2/usage?refresh=1` or `/api/v2/tokens?refresh=1`. Token totals come from the rollup file, so back it up before you experiment.
- **409 when saving in Brain:** the page changed since you opened it. Reload it and reapply your edit.
