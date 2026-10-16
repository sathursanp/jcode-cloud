# Security

jcode Cloud has no login. It is meant to run on a private network such as a tailnet, where every device that can reach it is trusted. This page explains what that trust covers, where the boundaries are, and the open findings from the architecture review. Why it works this way is in [decision 0001](architecture/decisions/0001-trust-the-network.md).

## Trust boundaries

| Boundary | What protects it | Code |
|---|---|---|
| Network → web (`:8080`) | Nothing in jcode Cloud. Reachability is the control. | `web/next.config.ts` |
| Web → API (`/api/v2`) | `tailnet_request_guard`: Host and X-Forwarded-Host must be loopback, `jcode-cloud`, `*.ts.net` or `100.64.0.0/10`. On POST/PUT/DELETE/PATCH, `Origin` must match the same rule **if it is present**. Every route except `/auth/login`, `/health` and loopback `/internal/turn-end` needs a per-device bearer token or the login cookie. Cookie-authenticated writes also need an allowed Origin or Referer. | `api/main.py`, `api/auth.py` |
| API listens on | `127.0.0.1:8081` only | systemd unit |
| Loopback-only routes | `/internal/turn-end` and `/handoff/status` require client `127.0.0.1` and no `X-Forwarded-For` | `api/main.py`, `api/goals.py` |
| Discord listener (`:8090`) | Bound to `127.0.0.1`. No auth, no Host check. | `api/handoff.py` |
| Clients → gateway (`/api/v2/gateway/ws`) | The API authenticates the browser or phone, then relays to jcode with its own device token. Clients never hold a gateway token. | `api/gateway_proxy.py` |
| API → jcode gateway (`:7643`) | 64-hex token from `Authorization: Bearer`, checked against SHA-256 hashes in `~/.jcode/devices.json` before the WebSocket upgrade. A valid token controls every session. | *jcode* `gateway.rs`, `gateway/auth.rs` |
| Pairing (`POST :7643/pair`) | 6-digit code from `jcode pair`, single use, valid 5 minutes | *jcode* `gateway/registry.rs` |
| Secrets on disk | `~/.jcode/ui-token` (plaintext device token), APNs `.p8` key, Discord bot token, `handoff.json` (mode 600) | — |

Keep keys and token files out of the repo, logs and commits.

## Open findings

From the architecture review of `main @ 0e02917` against jcode `ac2a0b0`. Severity is for a single-user tailnet deployment.

| | Finding | Where | Suggested fix |
|---|---|---|---|
| High | **API-started turns crash when the API's socket closes.** `_send_message_in_background` holds its gateway socket until `done` (up to 15 min) and never sends `continue_on_disconnect`. jcode aborts a turn and marks the session Crashed when its only client disconnects. API restarts, deploys and long turns kill goal-loop and Discord turns. | `api/sessions.py` | Send `continue_on_disconnect: true` on the background sender's subscribe |
| Medium | **One shared device for the API's gateway access.** The API uses the device behind `ui-token` for every gateway socket it opens. Revoking it breaks the API. Browsers and phones no longer share it. | `api/gateway_proxy.py`, `api/sessions.py` | Give the API its own device record and rotate it separately |
| Medium | **Unauthenticated loopback listener.** Any local process can post into Discord threads or start and stop handoffs through `:8090`. | `api/handoff.py` | Shared secret file, or a Unix socket |
| Medium | **A message can be sent twice.** After 20 s without a dispatch the API returns a failure, but the sender thread keeps going and may still deliver. Failures aren't recorded against `client_op_id`, so a retry sends it again. | `api/sessions.py` | Record in-flight `client_op_id`s, not only successes |
| Medium (jcode) | **Pairing codes can be guessed.** `/pair` has no attempt limit, binds `0.0.0.0` and answers with `Access-Control-Allow-Origin: *`. While a code is pending, anyone who can reach `:7643` can try all 10⁶ codes. | *jcode* `gateway.rs` | Rate-limit `/pair` upstream |
| Low | **Status-shaped reply lines are removed.** `_scrub_status` drops any line like `✅ word · … · 3s` from Discord messages, including real reply text. | `api/handoff.py` | Narrow it now that status arrives as fields |
| Low | **Hardcoded paths.** `JOBS_DIR` and the rebuild environment in `api/graphs.py` use `/home/ubuntu` with no override. | `api/graphs.py` | Read from `settings` |

## Unused code and routes

| Item | Status |
|---|---|
| `GET /sessions/{id}` | No caller. Clients use `/meta` and `/messages`. |
| `GET /brain/graph` | No caller. `brainGraph()` in `web/src/lib/api.ts` is never used. |
| `GET /graphs` | No caller. Clients hardcode the project names. |
| `GET /handoff/status` | Operator/debug only (loopback). |
| `api/storage.py`, `api/storage_baseline.py` | Not imported by the live API; tests only. |
| `JCODE_ZAI_ENV` | Read into config, never used. |
| `crash_on_disconnect` in subscribes | Ignored by jcode. |

The [API reference](api/reference.md) marks routes with no caller as *none*, generated from the map, so this list stays checkable.
