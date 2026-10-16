# Security

jcode Cloud signs users in. Every `/api/v2` route except login and health needs a user's session cookie or a per-device token (see [login and the public entry](#login-and-the-public-entry)). It can run on a private network such as a tailnet, or behind Caddy on the public internet as described in [deploy](setup/deploy.md#going-public-https-and-locking-down-the-gateway). This page explains the model, where the boundaries are, the gaps that remain, and the open findings from the architecture review. [Decision 0001](architecture/decisions/0001-trust-the-network.md) records the earlier network-only model.

## Trust boundaries

| Boundary | What protects it | Code |
|---|---|---|
| Network → web (`:8080`) | Nothing in jcode Cloud on its own. On a private network, reachability is the control. On the public internet, bind it to `127.0.0.1` so only Caddy reaches it. See [deploy](setup/deploy.md#going-public-https-and-locking-down-the-gateway). | `web/next.config.ts` |
| Web → API (`/api/v2`) | `tailnet_request_guard`: Host and X-Forwarded-Host must be loopback, `jcode-cloud`, `*.ts.net` or `100.64.0.0/10`. On POST/PUT/DELETE/PATCH, `Origin` must match the same rule **if it is present**. Every route except `/auth/login`, `/health` and loopback `/internal/turn-end` needs a per-device bearer token or the login cookie. Cookie-authenticated writes also need an allowed Origin or Referer. | `api/main.py`, `api/auth.py` |
| API listens on | `127.0.0.1:8081` only | systemd unit |
| Loopback-only routes | `/internal/turn-end` and `/handoff/status` require client `127.0.0.1` and no `X-Forwarded-For` | `api/main.py`, `api/goals.py` |
| Discord listener (`:8090`) | Bound to `127.0.0.1`. No auth, no Host check. | `api/handoff.py` |
| Clients → gateway (`/api/v2/gateway/ws`) | The API authenticates the browser or phone, then relays to jcode with its own device token. Clients never hold a gateway token. | `api/gateway_proxy.py` |
| API → jcode gateway (`:7643`) | 64-hex token from `Authorization: Bearer`, checked against SHA-256 hashes in `~/.jcode/devices.json` before the WebSocket upgrade. A valid token controls every session. | *jcode* `gateway.rs`, `gateway/auth.rs` |
| Pairing (`POST :7643/pair`) | 6-digit code from `jcode pair`, single use, valid 5 minutes | *jcode* `gateway/registry.rs` |
| Secrets on disk | `~/.jcode/ui-token` (plaintext device token), APNs `.p8` key, Discord bot token, `handoff.json` (mode 600) | — |

Keep keys and token files out of the repo, logs and commits.

## Login and the public entry

- **Sign-in.** Users sign in with a username and password at `POST /api/v2/auth/login`. Passwords are hashed with `hashlib.scrypt` and a random salt. Accounts are created with `python -m api.admin create-user`.
- **Browser cookie.** `jcode_session` is HttpOnly and SameSite=Lax, and it lasts 30 days. Over HTTPS it is also Secure. The API treats `X-Forwarded-Proto: https` from Caddy as HTTPS.
- **Per-device credentials.** Each browser, phone or other client gets its own credential, which can be revoked on its own. The database keeps only SHA-256 hashes of the tokens.
- **Login rate limit.** Five failed logins per IP and username within 15 minutes return 429. Behind Caddy, the address is the last `X-Forwarded-For` hop, which Caddy sets. Earlier hops are ignored.
- **Turn-end hook.** `/api/v2/internal/turn-end` is the one path that needs no login. The API accepts it only from loopback with no `X-Forwarded-For`, so a proxied call is refused. The Caddy example also returns 404 for `/api/v2/internal/*`.
- **Gateway.** Clients reach the jcode gateway only through the API's `/api/v2/gateway/ws` proxy, and they never receive the gateway token. The gateway itself must bind to `127.0.0.1` (`JCODE_GATEWAY_BIND_ADDR`), because it binds `0.0.0.0` by default.

## Remaining gaps

These are known and not yet fixed:

- **Some usage is not counted.** Tokens are counted while the API relays a turn. Tokens a turn spends after every API connection to it has closed are not counted, and neither are turns started outside the API, such as in the TUI on the server.
- **Caps can overshoot.** Caps are checked before each new turn, so a turn that is already running can go past its cap.
- **A 401 sign-out keeps push registration.** When the iOS app signs out after a 401, it does not unregister its push device on the server. A manual sign-out does. The server keeps that registration until it is removed.
- **The rate limiter is in memory.** Failure counts reset when the API restarts, so a restart clears any lockout.
- **Turns die when the jcode daemon restarts.** `continue_on_disconnect` keeps a turn alive when the API's socket drops, but not when the daemon itself restarts. Restart between turns.

## Open findings

From the architecture review of `main @ 0e02917` against jcode `ac2a0b0`. Severity is for a single-user tailnet deployment. The audit text below is unchanged. Status notes were added on `development` and say what has been fixed since.

| | Finding | Where | Suggested fix |
|---|---|---|---|
| High | **API-started turns crash when the API's socket closes.** `_send_message_in_background` holds its gateway socket until `done` (up to 15 min) and never sends `continue_on_disconnect`. jcode aborts a turn and marks the session Crashed when its only client disconnects. API restarts, deploys and long turns kill goal-loop and Discord turns. | `api/sessions.py` | Send `continue_on_disconnect: true` on the background sender's subscribe. **Status: fixed on `development`.** The background sender's subscribe (`_connect_and_subscribe` in `api/sessions.py`) and the gateway proxy (`api/gateway_proxy.py`, which rewrites every client subscribe) both send `continue_on_disconnect: true`. A dropped socket no longer aborts a turn. The one gap left is a jcode daemon restart, which still kills turns (see [remaining gaps](#remaining-gaps)). |
| Medium | **One shared device for the API's gateway access.** The API uses the device behind `ui-token` for every gateway socket it opens. Revoking it breaks the API. Browsers and phones no longer share it. | `api/gateway_proxy.py`, `api/sessions.py` | Give the API its own device record and rotate it separately |
| Medium | **Unauthenticated loopback listener.** Any local process can post into Discord threads or start and stop handoffs through `:8090`. | `api/handoff.py` | Shared secret file, or a Unix socket |
| Medium | **A message can be sent twice.** After 20 s without a dispatch the API returns a failure, but the sender thread keeps going and may still deliver. Failures aren't recorded against `client_op_id`, so a retry sends it again. | `api/sessions.py` | Record in-flight `client_op_id`s, not only successes. **Status: the late-send race is fixed on `development`; the ledger part is not.** `_send_message_in_background` in `api/sessions.py` now has a send lock and a cancel flag. After the 20 s dispatch timeout, the worker checks the flag under the lock, so it cannot send once the caller has reported failure. A failure therefore means nothing was sent, and a retry is safe. Failed `client_op_id`s are still not recorded, and the dedupe ledger stores successes only. |
| Medium (jcode) | **Pairing codes can be guessed.** `/pair` has no attempt limit, binds `0.0.0.0` and answers with `Access-Control-Allow-Origin: *`. While a code is pending, anyone who can reach `:7643` can try all 10⁶ codes. | *jcode* `gateway.rs` | Rate-limit `/pair` upstream |
| Low | **Status-shaped reply lines are removed.** `_scrub_status` drops any line like `✅ word · … · 3s` from Discord messages, including real reply text. | `api/handoff.py` | Narrow it now that status arrives as fields |
| Low | **Hardcoded paths.** `JOBS_DIR` and the rebuild environment in `api/graphs.py` use `/home/ubuntu` with no override. | `api/graphs.py` | Read from `settings` |

### Fixed on `development`

These findings from the same review are fixed on this branch. Each one is listed here, not in the table above, because the review text was written before the fix.

| Finding | Fix | Where |
|---|---|---|
| **No API auth.** Routes were open to anyone who could reach the API. | Every `/api/v2` route needs a session cookie or device token, except login, health and the loopback turn-end call. | `api/main.py` (`tailnet_request_guard`), `api/auth.py` |
| **`/gateway-token` exposure.** The API handed the gateway token to clients. | The route and `api/gateway_token.py` are removed. Clients reach the gateway only through `/api/v2/gateway/ws`, and they never get a token. | `api/gateway_proxy.py`, `api/main.py` |
| **Unauthenticated `/push/devices`.** Anyone could register or remove push devices. | The push routes sit behind the same login check as the rest of the API. | `api/push.py`, `api/main.py` |
| **Web ignoring `gateway_ws`.** The web app did not use the server's gateway address. | The web app dials only the API's proxy URL, `/api/v2/gateway/ws`, and never the gateway itself. | `web/src/lib/gateway-url.ts`, `web/src/lib/gateway.ts` |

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
