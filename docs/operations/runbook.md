# Runbook

Symptoms, likely causes and what to check. Service names are the defaults: `jcode-api-beta` (API) and `jcode-cloud` (web).

```bash
journalctl -u jcode-api-beta -n 100 --no-pager      # API, Discord bridge, push
curl -fsS http://127.0.0.1:8081/api/v2/health
curl -fsS http://127.0.0.1:7643/health              # jcode gateway
tail -n 20 ~/.jcode/handoff-hook.log                # turn_end hook runs
```

## First check: are you signed in?

Every `/api/v2` route needs a login: the `jcode_session` cookie or an `Authorization: Bearer` token. The exceptions are `POST /auth/login`, `GET /health`, and the loopback-only turn-end hook. Without a login the API answers **401** `{"detail":"Not authenticated"}`.

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8081/api/v2/auth/me   # 401 without a login
```

In the browser, `GET /api/v2/auth/me` should return 200. If the page is sent to `/login`, sign in again.

## The web app shows the loading screen forever

The API isn't answering `GET /api/v2/health` through Next.js.

- Check the API itself: `curl http://127.0.0.1:8081/api/v2/health`.
- If that works but `:8080/api/v2/health` doesn't, Next.js is proxying to the wrong place. `API_ORIGIN` is baked in at build time, so rebuild after you change it.

## Requests fail with 403 "Forbidden host" or "Forbidden origin"

`tailnet_request_guard` in `api/main.py` only accepts Host names that are loopback, `jcode-cloud`, `*.ts.net`, or `100.64.0.0/10` (`is_allowed_hostname` in `api/auth.py`). The `Origin` of POST/PUT/DELETE requests is checked the same way. Reach the app through its tailnet name or IP, or set the public names for a public host and restart the API:

- `JCODE_ALLOWED_HOSTS`: the Host name, for example `cloud.example.com`.
- `JCODE_PUBLIC_ORIGINS`: the browser origin, for example `https://cloud.example.com`.

Both are comma-separated. See [deploy step 4](../setup/deploy.md#4-set-the-apis-environment-for-the-public-host).

## Chat won't connect or shows offline

- Are you signed in? See [First check](#first-check-are-you-signed-in). A browser whose login has ended is sent to `/login`.
- Is the gateway up? `curl http://127.0.0.1:7643/health`.
- The API's own gateway token is `~/.jcode/ui-token`. Check that it still exists and is still paired: `jcode pair --list` should show `jcode Cloud`. If the file is missing, unreadable, or revoked, the API closes the browser's WebSocket with **1011** and logs "gateway token file unreadable" or "gateway upstream unavailable". Re-create it as in [install step 4](../setup/install.md#4-give-the-api-a-gateway-token).
- The browser connects to `ws(s)://<page host>/api/v2/gateway/ws`, or to `NEXT_PUBLIC_API_WS_ORIGIN` when that was set at build time. Port 7643 never needs to be reachable from clients. Only the API talks to the gateway, on loopback.
- Does the API run as the same user as jcode? It reads jcode's files directly.

## Discord says "No reply received"

The live card waited until `LIVE_MAX_SECONDS` and no reply arrived on `/handoff/post`.

1. `tail ~/.jcode/handoff-hook.log`. No line for the turn means jcode didn't run the hook: check `[hooks] turn_end` in `~/.jcode/config.toml` and that `scripts/jcode-turn-end-*.sh` are executable.
2. A line but no reply: is the listener up? `curl http://127.0.0.1:8090/health` should return `gateway_connected`. If another process holds the port, the API logs "handoff compat listener could not bind" and runs without it (`deploy-api.sh` warns about this too).
3. `curl http://127.0.0.1:8081/api/v2/handoff/status` (on the host) lists active handoffs. A session missing from it gets 404 on `/handoff/post`.

## A session shows Crashed after a deploy or a long turn

The API subscribes to each turn with `continue_on_disconnect`, so an API restart, a deploy, or a browser or phone disconnect no longer ends a turn. Only a restart of the jcode daemon does. If the daemon restarts during a turn, jcode marks the session Crashed. Restart the daemon between turns, and re-send the last message if a turn was lost. The other known gaps are in [security](../security.md#remaining-gaps).

## A goal never advances

- The hook must run: see "No reply received", step 1.
- `GET /api/v2/sessions/{id}/goal` shows `status` and `last_reason`. A turn that ended with `error`, a cancelled turn, or a continue message that couldn't be sent sets `paused`. Reaching `max_turns` sets `stopped`. Resume either from Chat; resuming past the cap adds 5 turns.
- The judge runs on `JCODE_GOAL_JUDGE_MODEL`. Three judge runs in a row with no verdict, or a judge crash, set the goal to `failed`. Check that the model is available, then set the goal again.

## No push notifications

- `GET /api/v2/push/status` must say `configured: true`. It needs a login, so a 401 means you are not signed in. If it says `configured: false`, see [push](../setup/push.md).
- Turn pushes need the hook. "Turn finished" is not sent while a goal is running; the goal's result is.

## Usage or tokens look stale

Call `/api/v2/usage?refresh=1` or `/api/v2/tokens?refresh=1`. Both need a login, like every `/api/v2` route. From curl, send the `jcode_session` cookie from a `client: "web"` login (`curl -c`), or a bearer token from a device login:

```bash
TOKEN=$(curl -fsS -H 'Content-Type: application/json' \
  -d '{"username":"USER","password":"PASSWORD","client":"device"}' \
  http://127.0.0.1:8081/api/v2/auth/login | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
curl -fsS -H "Authorization: Bearer $TOKEN" 'http://127.0.0.1:8081/api/v2/usage?refresh=1'
```

Each login creates a credential. Revoke the one you made when you finish (`api/.venv/bin/python -m api.admin list-devices`, then `revoke ID`). Token totals come from the rollup file (`JCODE_ROLLUP_PATH`), so back it up before you experiment.

## Sign-in and usage errors

### 401 "Not authenticated"

The request had no valid `jcode_session` cookie or bearer token. Expected after a sign-out, after the device was revoked, or once the 30-day cookie has expired. The web app sends the browser to `/login`, and the iOS app returns to sign-in with a notice. If it happens to a device that should still be signed in, check `api/.venv/bin/python -m api.admin list-devices` for it.

### 429 "Too many failed logins; try again later"

Five failed logins for the same client address and username within 15 minutes trigger this. Wait 15 minutes. The counter is in memory, so restarting the API also clears it. Behind Caddy, the address is the last `X-Forwarded-For` hop.

### 429 "Usage cap reached (daily)" or "(monthly)"

The total tokens (input plus output) for the current UTC day or month have reached the cap set with `set-caps`.

- **Web:** a sent message shows the error in the chat error banner, and the message is not sent.
- **iOS:** the session's error banner shows the same text, and the message is not sent.
- **Goals:** the goal is set to `paused` with `last_reason` "Usage cap reached (...)". Resuming it while the cap is still reached pauses it again.
- **Check the numbers:** `api/.venv/bin/python -m api.admin usage` prints today's and this month's totals with the caps. The web `/account` page shows the same figures.
- **Raise or remove a cap:** `api/.venv/bin/python -m api.admin set-caps --daily N --monthly N`, or `none` for unlimited. A flag you leave out keeps its current value. Then resume the goal from Chat.

The cap counter restarts at the next UTC day or month, so waiting also clears it. See [install: usage caps](../setup/install.md#usage-caps).

## 409 when saving in Brain

The page changed since you opened it. Reload it and reapply your edit.

## Graph rebuild fails

The job's `error` says "Rebuild failed (exit N)". The last published graph is kept. Run the script by hand to see its output: `/usr/bin/python3 scripts/graph_refresh.py --project <name>`. Job files are in `/home/ubuntu/.jcode/graph-refresh/jobs` (a fixed path).

## Build killed or out of memory

`next build` needs about 1.5 GB. Free some memory or add swap. `deploy-ui.sh` (and so `deploy.sh`) checks this before it builds. For API-only changes, `deploy-api.sh` skips the build entirely.
