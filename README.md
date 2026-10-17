# jcode Cloud

A self-hosted control plane for [jcode](https://github.com/1jehuang/jcode). It runs next to a jcode server and gives you a web app and an iOS app for:

- **Dashboard:** provider quota rings, token usage per provider (Token flow), and recent sessions.
- **Chat:** live jcode sessions over the gateway WebSocket, with images, file attachments and goals (`/goal`).
- **Brain:** a git-backed Markdown workspace with an editor, search, backlinks and trash.
- **Graphs:** Graphify code graphs, with on-demand and nightly rebuilds.

It is built for one owner with many devices: a username and password login, a separate revocable credential for each browser and phone, and optional token caps.

## Architecture

```text
browser ──► Next.js (web/)  :8080 ──/api/v2/*──┐
iOS app ───────────────────────────────────────┴──► FastAPI (api/)  127.0.0.1:8081
                                                      └─ /api/v2/gateway/ws ──► jcode gateway 127.0.0.1:7643
```

- **Next.js** serves the UI and rewrites `/api/v2/*` to FastAPI. The destination is `API_ORIGIN`, and it is fixed **at build time**.
- **FastAPI** listens on loopback only. It reads jcode's files (sessions, usage, runtime) and the Brain and graph directories, and it never stores provider credentials.
- **The jcode gateway** is reached for live streaming through the API's `/api/v2/gateway/ws` proxy. Clients sign in with `POST /api/v2/auth/login` and never receive the gateway token; `GET /api/v2/gateway/focus` names the session to attach to. Every `/api/v2` route needs a login (the `jcode_session` cookie or a bearer token), except login, health and the loopback-only turn-end hook. The iOS app talks only to the API.
- **The Discord handoff listener** runs inside the API on `127.0.0.1:8090` (`JCODE_HANDOFF_PORT`). The `turn_end` hook posts replies to it, and it accepts loopback connections only. See [Discord handoff](docs/setup/discord.md).

Run it on a private network such as a tailnet, or put Caddy in front for public HTTPS. The [going-public steps](docs/setup/deploy.md#going-public-https-and-locking-down-the-gateway) cover that, including binding the gateway to loopback so the API is the only way in. Each browser and phone signs in with a username and password and gets its own device credential, which can be revoked on its own.

The full picture, with every component, route and flow, is in [docs/architecture](docs/architecture/overview.md), along with an [interactive map](docs/architecture/map.html) you can open from a clone.

## Repository layout

| Path | Contents |
|---|---|
| `api/` | FastAPI service: sessions, usage, tokens, Brain, graphs, goals, attachments, auth and login, usage caps, the gateway WebSocket proxy, the admin CLI, push, the Discord handoff. Tests are in `api/tests/`. |
| `web/` | Next.js app (`src/app`: dashboard, `chat`, `brain`, `graphs`). Tests are in `web/tests/`. |
| `ios/` | SwiftUI app (`JCodeMobile`) and the `JCodeKit` package. See [`ios/README.md`](ios/README.md). |
| `scripts/` | Deploy, screenshot and graph refresh scripts, the jcode `turn_end` hook scripts, and the systemd timer units. |
| `docs/` | Architecture, setup, API reference, runbook and security. Start at [`docs/README.md`](docs/README.md). |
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
- **Dropped connections:** a turn keeps running if your browser, phone or API connection drops. Only a jcode daemon restart ends it. A send that times out waiting for dispatch is never delivered late, so re-sending it is safe.

### Discord handoff
- Run `/handoff` in a Discord channel to open a thread for a session. Messages typed in the thread go to the session, and each reply is posted there. Messages starting with `!` are not delivered. Setup and commands: [Discord handoff](docs/setup/discord.md).

### Brain
- Markdown pages under `JCODE_BRAIN_DIR`, organised in a folder tree. You can create, edit, move pages to trash and restore them.
- Full-text search, backlinks and a link graph.
- Saves check the page revision, so a stale save returns **409** instead of overwriting.

### Graphs
- Serves Graphify JSON from `JCODE_GRAPHS_DIR`. Rebuilds run as background jobs whose status you can poll.
- A nightly AST-only refresh (no AI) is available as a systemd timer.

### Across the app
- **Sign-in, devices and usage caps:** every user signs in with a username and password. Each browser and phone gets its own credential, which can be revoked on its own. Optional daily and monthly token caps stop new messages and pause goals once reached. The account page (`/account`) shows usage against the caps, lists devices with a revoke button, and has log out. See [install: usage caps](docs/setup/install.md#usage-caps).
- **Tab titles and icon:** every web page is titled `<Page> - jcode Cloud`, with the jcode Cloud mark as the favicon. The mark also heads the web icon bar (it links to the dashboard), sits before "JCODE / OPERATIONS" on the iOS dashboard, and is the iOS app icon in Light, Dark and Tinted versions. The favicon switches to a light version when the computer or browser is in light mode (Chrome, Edge and Firefox; Safari keeps the dark one).
- **Loading screen:** while the API is starting, the web UI and the iOS app show the mark on a plain background until `GET /api/v2/health` answers. After 8 s it adds "Waiting for the jcode API…".
- **Light mode:** web and iOS follow the system's light or dark setting by default. On the web, the button at the bottom of the left icon bar cycles System, Light and Dark, and the browser remembers it. On iOS it is Settings › Appearance.
- **Push notifications (iOS):** the API can send pushes when a turn finishes or fails, a goal is met, fails or stops, or a session stops or crashes. Each iPhone picks its events in Settings › Notifications. See [push notifications](docs/setup/push.md).

## Quick start

You need Node.js 22, Python 3.12 and a running jcode server and gateway under the same user.

```bash
python3.12 -m venv api/.venv && api/.venv/bin/pip install -r api/requirements.txt
cd web && npm ci && cd ..

# The auth database defaults to /home/ubuntu/.jcode/cloud-auth.sqlite3.
# On a machine without /home/ubuntu, set JCODE_AUTH_DB. The admin command and the API must use the same value.
export JCODE_AUTH_DB=$PWD/.dev-auth.sqlite3
api/.venv/bin/python -m api.admin create-user <name>

# development
export JCODE_AUTH_DB=$PWD/.dev-auth.sqlite3
(cd api && .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8081 --reload) &
(cd web && npm run dev -- -p 8080)
```

The admin command prompts for a password of at least 8 characters. Then open `http://localhost:8080`. For UI-only work without jcode, run the web app with `MOCKS=1`, which skips sign-in and the API.

A real install also needs a gateway token for the API, the `turn_end` hook and two systemd services. Follow [docs/setup/install.md](docs/setup/install.md).

### Admin commands

Run these from the repository root with the API's venv, for example `api/.venv/bin/python -m api.admin usage`.

| Command | What it does |
|---|---|
| `create-user USER` | Create a login. Prompts for the password. |
| `set-password USER` | Change a user's password. |
| `set-caps --daily N\|none --monthly N\|none` | Set the token caps. A flag you leave out keeps its value. |
| `list-devices` | List active credentials (web and device). |
| `revoke ID` | Revoke one credential. Only that device is signed out. |
| `usage` | Print today's and this month's token totals and the caps. |

Details and the usage cap rules are in [install: admin commands](docs/setup/install.md#admin-commands) and [install: usage caps](docs/setup/install.md#usage-caps).

## Documentation

| Topic | Page |
|---|---|
| How it fits together | [Architecture overview](docs/architecture/overview.md), [flows](docs/architecture/flows.md), [interactive map](docs/architecture/map.html), [decisions](docs/architecture/decisions/README.md) |
| Install and configure | [Install](docs/setup/install.md), [configuration](docs/setup/configuration.md), [turn_end hook](docs/setup/hooks.md), [Discord handoff](docs/setup/discord.md), [push](docs/setup/push.md) |
| Ship and run | [Deploy](docs/setup/deploy.md), [runbook](docs/operations/runbook.md), [sign-in and usage errors](docs/operations/runbook.md#sign-in-and-usage-errors) |
| API | [Reference](docs/api/reference.md) (generated), [openapi.json](docs/api/openapi.json) |
| Security | [Trust model and open findings](docs/security.md) |
| Contributing | [Development, tests and keeping docs current](docs/development.md) |
| iOS | [`ios/README.md`](ios/README.md) |
