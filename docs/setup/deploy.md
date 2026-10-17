# Deploy

The deploy scripts build and restart from the checkout on the host. They don't pull, so update the checkout first:

```bash
cd /home/ubuntu/jcode-ui-v2
git pull --ff-only
scripts/deploy.sh            # or deploy-api.sh / deploy-ui.sh alone
```

The services themselves are described in [install](install.md#6-run-the-two-services).

Three deploy scripts build on the host. All take an exclusive deploy lock (so two deploys never overlap) and the same flags: `--check-only` runs only the checks, `--no-restart` stops before the restart, and `--allow-dirty` skips the clean-tree check.

| Script | Deploys | Steps |
|---|---|---|
| `scripts/deploy-api.sh` | Backend | Refuses uncommitted changes in `api/`; installs `api/requirements.txt` into `api/.venv` (creating it if missing); runs the API tests; restarts `jcode-api-beta` and polls `:8081/api/v2/health`; warns if another process holds the Discord handoff port (`JCODE_HANDOFF_PORT`, default 8090). |
| `scripts/deploy-ui.sh` | Web UI | Refuses uncommitted changes in `web/`; runs `tsc` and lint; checks for at least 1.5 GB of free memory, then runs `npm run build` (memory-capped when a systemd user scope is available); restarts `jcode-cloud` and polls `:8080/api/v2/health`. |
| `scripts/deploy.sh` | Both | Runs `deploy-api.sh`, then `deploy-ui.sh`, under one lock. If the backend step fails, the UI is not deployed. |

The repo path defaults to `/home/ubuntu/jcode-ui-v2`; set `JCODE_UI_ROOT` to use another checkout. The unit names are set at the top of each script, so edit them for your host.

## What a deploy does not cover

- **The turn_end hook** runs straight from `scripts/` in the checkout, so `git pull` updates it. There is nothing to restart. When a change touches both the hook and `/handoff/post` or `/internal/turn-end`, deploy the API first. See [hooks](hooks.md#changing-the-hooks).
- **jcode itself** is installed and updated separately.
- **The iOS app** is installed from a Mac with `scripts/install-ios-mac.sh`.

## After a deploy

```bash
curl -fsS http://127.0.0.1:8081/api/v2/health   # API: "commit" is the deployed git commit
curl -fsS http://127.0.0.1:8080/api/v2/health   # through the Next.js proxy
```

An API restart no longer kills turns. The API subscribes to each turn with `continue_on_disconnect`, so a turn keeps running through an API restart or a disconnected browser or phone. Only a restart of the jcode daemon kills a running turn, and jcode then marks the session Crashed (see [security](../security.md#remaining-gaps)). Restart the jcode daemon between turns when you can.

## Going public (HTTPS) and locking down the gateway

By default the stack is for a private network such as a tailnet. To reach it from the internet, put Caddy in front and make the API the only door in. Everything else stays on loopback:

```
browser / iOS ──https──▶ Caddy :443 ─┬─ /api/v2/*  (incl. WS) ─▶ API   127.0.0.1:8081
                                      └─ everything else        ─▶ Next  127.0.0.1:8080
API ──ws + bearer──▶ jcode gateway 127.0.0.1:7643
Discord handoff (:8090), turn_end hook ─▶ loopback only, never via Caddy
```

Clients reach the gateway only through the API's `/api/v2/gateway/ws` proxy, so once the gateway is on loopback nothing outside the host can talk to jcode directly.

The repo has no unit files for the API or the web app. The examples in [install](install.md#6-run-the-two-services) are the reference, and the steps below name the settings to change in them.

### 1. Bind the jcode gateway to loopback

The gateway binds `0.0.0.0:7643` by default. Its pairing endpoint has no attempt limit (see [security](../security.md#open-findings)), so keep the port off the network. Set one of these. Both are read by jcode, not by this repo:

- In the environment of the jcode daemon's service: `JCODE_GATEWAY_BIND_ADDR=127.0.0.1`
- Or in `~/.jcode/config.toml`:

  ```toml
  [gateway]
  bind_addr = "127.0.0.1"
  ```

Restart the jcode daemon to apply it. That kills any turn still running, so do it between turns. Then check the listener (step 7 repeats this from outside):

```bash
ss -ltn | grep 7643      # expect 127.0.0.1:7643, not 0.0.0.0:7643
```

### 2. Bind the API and the web app to loopback

Check that both units bind to loopback. The examples in [install step 6](install.md#6-run-the-two-services) do: the API uses `--host 127.0.0.1`, and the web app uses `-H 127.0.0.1`. If your web unit lacks `-H 127.0.0.1`, Next listens on every interface. Add the flag and restart the unit.

The Discord handoff listener on `:8090` is already loopback-only, and Caddy must not route it.

### 3. Install Caddy

Install Caddy, then copy the example and replace the host name:

```bash
sudo cp <repo>/scripts/Caddyfile.example /etc/caddy/Caddyfile
sudo sed -i 's/cloud.example.com/your.host.name/' /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

The example is [`scripts/Caddyfile.example`](../../scripts/Caddyfile.example). It sends `/api/v2/*` (including WebSockets) to the API and everything else to the web app. It also returns 404 for `/api/v2/internal/*`. Ports 80 and 443 must reach the host, because Caddy uses them to get the certificate.

### 4. Set the API's environment for the public host

Add these to the API's service environment. Use the public host name and no path:

```ini
Environment=JCODE_ALLOWED_HOSTS=cloud.example.com
Environment=JCODE_PUBLIC_ORIGINS=https://cloud.example.com
```

- `JCODE_ALLOWED_HOSTS` is the Host name that Caddy forwards. Without it, every request gets `403 Forbidden host`.
- `JCODE_PUBLIC_ORIGINS` lets the browser's writes and WebSocket connections from that origin through. The full `https://` origin is the strict form. A bare host name also works and matches any scheme.

The auth database path comes from `JCODE_AUTH_DB`. Its default is `/home/ubuntu/.jcode/cloud-auth.sqlite3`, which is `~/.jcode/cloud-auth.sqlite3` for the `ubuntu` user. Set it if the API runs as another user. See [configuration](configuration.md) for the full list.

### 5. Build the web app with `API_ORIGIN`

The `/api/v2/*` rewrite in Next is fixed at `next build` time, so `API_ORIGIN` must be set when the app is built, not only when it runs:

```bash
cd <repo>/web
API_ORIGIN=http://127.0.0.1:8081 npm run build
```

Export it in the shell that runs the build, including when `deploy-ui.sh` runs it. Changing `API_ORIGIN` later needs a rebuild.

### 6. Create the first user and set caps

Run these as the user that runs the API, because the auth database (`JCODE_AUTH_DB`) lives in that user's home directory by default. Run them from the repository root:

```bash
api/.venv/bin/python -m api.admin create-user <name>        # prompts for the password
api/.venv/bin/python -m api.admin set-caps --daily N --monthly N
api/.venv/bin/python -m api.admin set-caps --daily none --monthly none   # unlimited
api/.venv/bin/python -m api.admin usage                     # usage and caps
api/.venv/bin/python -m api.admin list-devices
api/.venv/bin/python -m api.admin revoke ID
```

Caps are optional. `N` is a whole number of tokens per UTC day or month, and `none` means unlimited. Caps are checked before each new turn, so a turn that is already running can go over (see [security](../security.md#remaining-gaps)).

### 7. Verify from outside the host

Run these from a machine that is not the server. Replace `cloud.example.com` with your host name.

- [ ] **Login is required.** The API refuses unauthenticated calls:

  ```bash
  curl -sS -o /dev/null -w '%{http_code}\n' https://cloud.example.com/api/v2/auth/me
  # expect 401
  ```

- [ ] **Login works over HTTPS and the cookie is Secure.** Read the password from the terminal so it stays out of the shell history:

  ```bash
  jar=$(mktemp)
  read -rsp 'password: ' pw; echo
  curl -sS -c "$jar" -H 'Content-Type: application/json' \
    -d "{\"username\":\"<name>\",\"password\":\"$pw\",\"client\":\"web\"}" \
    https://cloud.example.com/api/v2/auth/login
  awk -F'\t' '/jcode_session/ {print "secure=" $4}' "$jar"   # expect secure=TRUE
  curl -sS -b "$jar" -o /dev/null -w '%{http_code}\n' https://cloud.example.com/api/v2/auth/me
  # expect 200
  ```

- [ ] **The gateway is unreachable directly.** The gateway port must refuse connections from outside:

  ```bash
  nc -vz -w 5 cloud.example.com 7643     # expect a refused connection or a timeout
  nc -vz -w 5 cloud.example.com 8080     # Next must not be reachable directly
  nc -vz -w 5 cloud.example.com 8081     # neither must the API
  ```

- [ ] **Internal routes are not public.** The turn_end path returns 404 through Caddy:

  ```bash
  curl -sS -o /dev/null -w '%{http_code}\n' -X POST https://cloud.example.com/api/v2/internal/turn-end
  # expect 404
  ```

- [ ] **The app streams.** Open `https://cloud.example.com`, sign in, and open a session in Chat. In the browser's network panel, `/api/v2/gateway/ws` should show status 101 and stream text.

- [ ] **The host listeners are loopback-only.** On the server:

  ```bash
  ss -ltn | grep -E ':(7643|8080|8081|8090) '   # every line should show 127.0.0.1
  ```

Five failed logins for the same client address and username within 15 minutes return 429 until the window passes. The limiter is in memory, so a restart of the API clears it.
