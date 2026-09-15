# jcode UI v2

An integrated Next.js control plane for [jcode](https://github.com/1jehuang/jcode): Dashboard, Brain, and Graphs.

## Architecture

```text
browser -> Next.js :8080
           /api/v2/* -> FastAPI 127.0.0.1:8081
browser -----------------> jcode gateway ws://<ui-host>:7643/ws
```

Next.js serves the UI and proxies `/api/v2/*` to FastAPI. FastAPI is local-only. The gateway WebSocket is reached directly by the browser on port `7643`.

## Prerequisites

- Node.js 22 on arm64
- Python 3.12 with `venv`
- A working jcode installation and its gateway on the same host
- `git`, `npm`, and access to the jcode runtime files under `~/.jcode`

## Install

```bash
cd /home/ubuntu/jcode-ui-v2

python3.12 -m venv api/.venv
. api/.venv/bin/activate
python -m pip install -r api/requirements.txt

cd web
npm ci
```

The Python dependencies are pinned in `api/requirements.txt`. Do not install them with system `pip`.

## Configuration

The API reads these variables from `api/config.py`. Defaults assume the `ubuntu` account; override paths when running as another user.

| Variable | Default | Purpose |
|---|---|---|
| `JCODE_BIN` | `/home/ubuntu/.local/bin/jcode` | jcode executable used for usage data |
| `JCODE_USER_HOME` | empty | Optional jcode home override |
| `JCODE_RUNTIME_DIR` | `/home/ubuntu/.jcode/run` | Shared jcode runtime/socket directory |
| `JCODE_UI_TOKEN_FILE` | `/home/ubuntu/.jcode/ui-token` | Gateway token file |
| `JCODE_ZAI_ENV` | `/home/ubuntu/.config/jcode/zai.env` | Optional protected file containing `ZHIPU_API_KEY` |
| `JCODE_SESSIONS_DIR` | `/home/ubuntu/.jcode/sessions` | Session JSON files |
| `JCODE_ACTIVE_PIDS` | `/home/ubuntu/.jcode/active_pids` | Active-session PID markers |
| `JCODE_INTERNAL_PIDS` | `/home/ubuntu/.jcode/internal_pids` | Internal-session PID markers |
| `JCODE_FOCUSED_SESSION` | `/home/ubuntu/.jcode/last_focused_client_session` | Last focused client session marker |
| `JCODE_SESSIONS_DB` | `/home/ubuntu/.jcode/session-metadata-v1.sqlite3` | Session metadata fallback |
| `JCODE_ROLLUP_PATH` | `/home/ubuntu/.jcode/usage-rollup.json` | Usage rollup data |
| `JCODE_MAC_USAGE_PATH` | `/home/ubuntu/.jcode/usage-mac.json` | Optional usage snapshot fallback |
| `JCODE_PROVIDER_ACTIVITY_PATH` | `/home/ubuntu/.jcode/provider_activity.json` | Provider activity data |
| `JCODE_GRAPHS_DIR` | `/home/ubuntu/.jcode/graphs` | Graphify JSON files |
| `JCODE_BRAIN_DIR` | `/home/ubuntu/brain` | Brain Markdown workspace |
| `USAGE_TTL_SECS` | `20` | Usage cache lifetime |
| `JCODE_USAGE_TZ` | `America/Toronto` | Usage display timezone |
| `JCODE_GRAPH_NODES` | `1200` | Graph node limit |
| `JCODE_GATEWAY_WS` | empty | Optional gateway WebSocket URL; otherwise the API derives port `7643` |

Other runtime variables:

- `ZHIPU_API_KEY`: optional Z.AI key. If absent, the API reads `JCODE_ZAI_ENV`.
- `JCODE_API_VERSION`: API version reported by `/api/v2/health`; defaults to `2.0`.
- `API_ORIGIN`: Next.js API destination; defaults to `http://127.0.0.1:8081`.
- `MOCKS=1`: enables the frontend mock data path for UI-only development.

Keep keys and token files outside the repository. Do not put their contents in environment examples, logs, or commits.

## Development

Run the API and UI in separate shells:

```bash
# Shell 1
cd /home/ubuntu/jcode-ui-v2/api
. .venv/bin/activate
uvicorn main:app --host 127.0.0.1 --port 8081 --reload
```

```bash
# Shell 2
cd /home/ubuntu/jcode-ui-v2/web
npm run dev -- -p 8080
```

Open `http://localhost:8080`. The proxy uses FastAPI at `127.0.0.1:8081` by default. For UI-only work, use `MOCKS=1 npm run dev -- -p 8080`.

## Production

Build and run the two processes separately:

```bash
cd /home/ubuntu/jcode-ui-v2/api
.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8081
```

```bash
cd /home/ubuntu/jcode-ui-v2/web
npm ci
npm run build
npm run start -- -p 8080
```

Set `API_ORIGIN` before building if FastAPI is not at its default address. Do not use `--reload` in production.

The deployed host uses these systemd services:

- `jcode-api`: runs the venv's `uvicorn main:app` on `127.0.0.1:8081`.
- `jcode-ui-v2`: runs `next start -p 8080` from `web/`.

```bash
sudo systemctl enable --now jcode-api jcode-ui-v2
sudo systemctl restart jcode-api jcode-ui-v2
systemctl status jcode-api jcode-ui-v2
```

Check both the API and the Next.js proxy without printing credentials:

```bash
curl -fsS http://127.0.0.1:8081/api/v2/health
curl -fsS http://127.0.0.1:8080/api/v2/health
```

## jcode integration

- **Usage:** `GET /api/v2/usage` runs `jcode usage --json` and passes `JCODE_RUNTIME_DIR` so the UI, API, and jcode TUI use the same runtime. Z.AI quota is read from `ZHIPU_API_KEY` or the protected `JCODE_ZAI_ENV` file.
- **Gateway:** `POST /api/v2/gateway-token` reads `~/.jcode/ui-token`. It also reads `~/.jcode/last_focused_client_session` and only returns an attachable, non-terminal session. The browser then connects directly to the jcode gateway at port `7643`.
- **Runtime:** `~/.jcode/run` is the shared runtime directory used by the jcode gateway, API, and interactive TUI.
- **Graphs:** named graph JSON is read from `~/.jcode/graphs` and served under `/graphs` through `/api/v2/graphs/{name}`.
- **Brain:** Markdown pages are read from `~/brain` and served at `/brain`.

For live usage and gateway panels, the jcode gateway and its runtime files must be available to the same user running the API. The UI does not copy provider credentials or session contents into the repository.
