# Install

This takes a host that already runs jcode to a working jcode Cloud. The steps assume the user `ubuntu` and jcode in `~/.jcode`. On any other host, set the paths in [configuration](configuration.md).

## 1. Requirements

- Node.js 22 and npm
- Python 3.12 with `venv`
- jcode installed, with its server and gateway running as the **same user** as the API
- A private network such as a tailnet, or Caddy in front for public HTTPS. Every user signs in with a username and password, and each device gets its own credential. See [security](../security.md#login-and-the-public-entry), and [going public](deploy.md#going-public-https-and-locking-down-the-gateway) for the public setup.
- Optional: Graphify (graphs), a Mac with Xcode (iOS app), a Discord bot (handoff), an APNs key (push)

## 2. Get the code and dependencies

```bash
git clone <your-fork-url> jcode-cloud
cd jcode-cloud

python3.12 -m venv api/.venv
api/.venv/bin/pip install -r api/requirements.txt

cd web && npm ci
```

Use the venv only; don't install the Python dependencies with system `pip`.

## 3. Check the jcode gateway

The API streams from jcode's gateway on loopback, port 7643. Browsers and phones never connect to the gateway directly. In the jcode TUI, `/remote status` shows whether it is on, and `/remote on` enables it. Then:

```bash
curl -fsS http://127.0.0.1:7643/health   # {"status":"ok","gateway":true,...}
```

## 4. Give the API a gateway token

The API needs one paired gateway device. It uses that device's token for its own gateway sockets, and browsers and phones reach the gateway only through the API's `/api/v2/gateway/ws` proxy, so the token never leaves the server. jcode keeps only a hash of each token in `~/.jcode/devices.json`, so the plaintext has to be captured when the device is paired:

```bash
jcode pair                      # prints a 6-digit code, valid for 5 minutes
code=123456                     # the code it printed
curl -fsS -X POST http://127.0.0.1:7643/pair \
  -H 'Content-Type: application/json' \
  -d "{\"code\":\"$code\",\"device_id\":\"jcode-cloud\",\"device_name\":\"jcode Cloud\"}" \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])' > ~/.jcode/ui-token
chmod 600 ~/.jcode/ui-token
jcode pair --list               # "jcode Cloud" should be listed
```

The token is 64 hex characters. Revoking this device (`jcode pair --revoke "jcode Cloud"`) cuts the API off from the gateway. Browsers and phones have their own sign-in credentials, so they are not affected. Pair again to replace it.

Then create the first sign-in user from the repository root. The password is read from the terminal or stdin:

```bash
api/.venv/bin/python -m api.admin create-user USER
```

### Admin commands

Run these from the repository root, with the API's venv:

| Command | What it does |
|---|---|
| `api/.venv/bin/python -m api.admin create-user USER` | Create a login. Prompts for the password (at least 8 characters). |
| `... set-password USER` | Change a user's password. |
| `... set-caps --daily N --monthly N` | Set the token caps. Each is a whole number, or `none` for unlimited. A flag you leave out keeps its current value. |
| `... list-devices` | List credentials: id, user, kind, name, created and last used. |
| `... revoke ID` | Revoke one credential. That device is signed out; others are not affected. |
| `... usage` | Print today's and this month's token totals, and the caps, as JSON. |

`create-user` and `set-password` accept `--password-stdin` to read the password from stdin. `python -m api.admin --help` lists everything.

### Usage caps

Caps limit total tokens (input plus output) per UTC day and per UTC month. `none` is the default, which means unlimited. Each new turn is checked against both caps before it starts, so a turn that is already running can go past its cap. A rejected message gets a 429 over REST, or an error frame over the WebSocket, with the text `Usage cap reached (daily)` or `(monthly)`. Goals pause with the same reason. Usage and caps show on the web Account page (`/account`) and in the iOS app under Settings › Account. `api.admin usage` prints the same numbers.

## 5. Configure and build the web app

`API_ORIGIN` is baked in at build time. Set it first if the API isn't on `http://127.0.0.1:8081`:

```bash
cd web && npm run build
```

## 6. Run the two services

Run the API and web as two systemd services. Example units:

```ini
# api service (jcode-api-beta.service)
WorkingDirectory=<repo>/api
Environment=JCODE_RUNTIME_DIR=<home>/.jcode/run
ExecStart=<repo>/api/.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8081

# web service (jcode-cloud.service)
WorkingDirectory=<repo>/web
Environment=PORT=8080
Environment=NODE_OPTIONS=--max-old-space-size=1024
ExecStart=/usr/bin/env npx next start -p 8080 -H 127.0.0.1
```

Both services bind to loopback, so only the host itself (or Caddy, for public HTTPS) can reach them. The API's `--host 127.0.0.1` and the web app's `-H 127.0.0.1` are both required. Without `-H`, Next listens on all interfaces. The jcode gateway must also bind to loopback; see [deploy](deploy.md#1-bind-the-jcode-gateway-to-loopback).

The deploy scripts expect these unit names. They're set at the top of each script, so edit them for your host. See [deploy](deploy.md).

## 7. Install the turn_end hook

Goals, push notifications and Discord replies all depend on it:

```toml
# ~/.jcode/config.toml
[hooks]
turn_end = "<repo>/scripts/jcode-turn-end-all.sh"
```

Details and checks: [hooks](hooks.md).

## 8. Check it works

```bash
curl -fsS http://127.0.0.1:8081/api/v2/health   # API
curl -fsS http://127.0.0.1:8080/api/v2/health   # through the Next.js proxy
```

Open `http://127.0.0.1:8080` on the host, or your public address through Caddy, and sign in as the user you created in step 4. The dashboard should show usage rings and recent sessions. Opening a session in Chat should stream. If it doesn't, see the [runbook](../operations/runbook.md).

## Optional pieces

- **Discord handoff:** [discord.md](discord.md)
- **Push notifications:** [push.md](push.md)
- **Nightly graph refresh:** copy `scripts/systemd/jcode-graph-refresh.{service,timer}` to `/etc/systemd/system/`, adjust the paths, then run `systemctl enable --now jcode-graph-refresh.timer`. It runs daily at 03:00 Toronto time.
- **iOS app:** [`ios/README.md`](../../ios/README.md). To connect, enter the server address and your username and password on the sign-in screen.
