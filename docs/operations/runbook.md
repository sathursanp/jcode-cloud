# Runbook

Symptoms, likely causes and what to check. Service names are the defaults: `jcode-api-beta` (API) and `jcode-cloud` (web).

```bash
journalctl -u jcode-api-beta -n 100 --no-pager      # API, Discord bridge, push
curl -fsS http://127.0.0.1:8081/api/v2/health
curl -fsS http://127.0.0.1:7643/health              # jcode gateway
tail -n 20 ~/.jcode/handoff-hook.log                # turn_end hook runs
```

## The web app shows the loading screen forever

The API isn't answering `GET /api/v2/health` through Next.js.

- Check the API itself: `curl http://127.0.0.1:8081/api/v2/health`.
- If that works but `:8080/api/v2/health` doesn't, Next.js is proxying to the wrong place. `API_ORIGIN` is baked in at build time, so rebuild after you change it.

## Requests fail with 403 "Forbidden host" or "Forbidden origin"

`tailnet_request_guard` in `api/main.py` only accepts Host names that are loopback, `jcode-cloud`, `*.ts.net`, or `100.64.0.0/10`. The same rule applies to the `Origin` of POST/PUT/DELETE requests. Reach the app through its tailnet name or IP, or add your name to `_is_allowed_hostname`.

## Chat won't connect or shows offline

- Is the gateway up? `curl http://127.0.0.1:7643/health`.
- Does `~/.jcode/ui-token` exist, and is it still a paired device? `jcode pair --list` should show it. A revoked or unknown token gets **401** at the WebSocket handshake. Re-create it as in [install step 4](../setup/install.md#4-give-the-api-a-gateway-token).
- Does the API run as the same user as jcode? It reads jcode's files directly.
- The browser dials port 7643 on the page's host, whatever `JCODE_GATEWAY_WS` says. That port must be reachable from the browser.

## Discord says "No reply received"

The live card waited until `LIVE_MAX_SECONDS` and no reply arrived on `/handoff/post`.

1. `tail ~/.jcode/handoff-hook.log`. No line for the turn means jcode didn't run the hook: check `[hooks] turn_end` in `~/.jcode/config.toml` and that `scripts/jcode-turn-end-*.sh` are executable.
2. A line but no reply: is the listener up? `curl http://127.0.0.1:8090/health` should return `gateway_connected`. If another process holds the port, the API logs "handoff compat listener could not bind" and runs without it (`deploy-api.sh` warns about this too).
3. `curl http://127.0.0.1:8081/api/v2/handoff/status` (on the host) lists active handoffs. A session missing from it gets 404 on `/handoff/post`.

## A session shows Crashed after a deploy or a long turn

The API sends messages on a gateway socket it holds until the turn ends, for up to 15 minutes. That socket doesn't ask jcode to continue on disconnect. If it closes first (API restart, deploy, a turn over 15 minutes) and no browser or phone is attached, jcode aborts the turn and marks the session Crashed. Goal-loop and Discord turns hit this most. Re-send the last message. The fix is tracked in [security](../security.md#open-findings).

## A goal never advances

- The hook must run: see "No reply received", step 1.
- `GET /api/v2/sessions/{id}/goal` shows `status` and `last_reason`. A turn that ended with `error`, a cancelled turn, or a continue message that couldn't be sent sets `paused`. Reaching `max_turns` sets `stopped`. Resume either from Chat; resuming past the cap adds 5 turns.
- The judge runs on `JCODE_GOAL_JUDGE_MODEL`. Three judge runs in a row with no verdict, or a judge crash, set the goal to `failed`. Check that the model is available, then set the goal again.

## No push notifications

- `GET /api/v2/push/status` must say `configured: true`. If it doesn't, see [push](../setup/push.md).
- Turn pushes need the hook. "Turn finished" is not sent while a goal is running; the goal's result is.

## Usage or tokens look stale

Call `/api/v2/usage?refresh=1` or `/api/v2/tokens?refresh=1`. Token totals come from the rollup file (`JCODE_ROLLUP_PATH`), so back it up before you experiment.

## 409 when saving in Brain

The page changed since you opened it. Reload it and reapply your edit.

## Graph rebuild fails

The job's `error` says "Rebuild failed (exit N)". The last published graph is kept. Run the script by hand to see its output: `/usr/bin/python3 scripts/graph_refresh.py --project <name>`. Job files are in `/home/ubuntu/.jcode/graph-refresh/jobs` (a fixed path).

## Build killed or out of memory

`next build` needs about 1.5 GB. Free some memory or add swap. `deploy-ui.sh` (and so `deploy.sh`) checks this before it builds. For API-only changes, `deploy-api.sh` skips the build entirely.
