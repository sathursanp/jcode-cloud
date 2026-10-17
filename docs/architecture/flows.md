# Flows

Each flow below follows the code path from the user action to where its data ends up. The same flows can be highlighted on the [interactive map](map.html). File references are to this repo unless marked *jcode*.

- [Sign in and live connect (web)](#sign-in-and-live-connect-web)
- [iOS sign-in](#ios-sign-in)
- [Send a chat message](#send-a-chat-message)
- [Goal loop](#goal-loop)
- [Discord handoff](#discord-handoff)
- [Save a Brain page](#save-a-brain-page)
- [Graph rebuild](#graph-rebuild)

## Sign in and live connect (web)

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser (lib/gateway.ts)
  participant N as Next.js :8080
  participant A as FastAPI :8081
  participant F as ~/.jcode
  participant G as jcode gateway :7643
  B->>N: POST /api/v2/auth/login {username, password}
  N->>A: rewrite (adds X-Forwarded-*)
  A->>A: tailnet_request_guard: Host / Origin allowlist
  A->>A: scrypt check; new device credential (sha256 stored)
  A-->>B: device token in the jcode_session cookie (HttpOnly)
  B->>N: WS /api/v2/gateway/ws (cookie sent with the upgrade)
  N->>A: proxied upgrade
  A->>A: authenticate the cookie
  alt not signed in
    A-->>B: close, browser goes to /login
  else signed in
    A->>F: read ui-token (server side only)
    A->>G: WS /ws, Authorization: Bearer ui-token
    G->>F: sha256(ui-token) in devices.json?
    G-->>A: 101 Switching Protocols
    B->>A: {"type":"subscribe", target_session_id, allow_session_takeover}
    A->>G: subscribe (+ continue_on_disconnect)
    G-->>B: history, then streamed events
  end
```

- Login stores only a SHA-256 hash of each device token, and passwords use scrypt (`api/auth.py`). Login attempts are rate limited per client IP and username.
- The browser never sees the gateway token. `GET /api/v2/gateway/focus` names the session to attach to when a subscribe names none.
- Files: `web/src/lib/gateway.ts`, `web/src/lib/gateway-url.ts`, `web/src/lib/gateway-subscribe.ts`, `api/auth.py`, `api/main.py` (login, `tailnet_request_guard`, `gateway_focus`), `api/gateway_proxy.py`; *jcode* `crates/jcode-base/src/gateway.rs`, `gateway/auth.rs`.
- The browser dials `/api/v2/gateway/ws` on its own page host, or on `NEXT_PUBLIC_API_WS_ORIGIN` when that is set (`web/src/lib/gateway-url.ts`).
- Next forwards the upgrade to the `API_ORIGIN` baked in at `next build` time (default `http://127.0.0.1:8081`), because rewrites are fixed at build. Rebuild after changing it, or point `NEXT_PUBLIC_API_WS_ORIGIN` at the API.

## iOS sign-in

```mermaid
sequenceDiagram
  autonumber
  actor U as User
  participant P as iPhone (JCodeKit)
  participant A as jcode Cloud API (via :8080)
  participant G as jcode gateway :7643
  participant D as ~/.jcode/devices.json
  U->>P: username and password
  P->>A: POST /api/v2/auth/login {client: "device", device_name}
  A-->>P: {token}, this device's own credential
  P->>P: save token in Keychain
  P->>A: Cloud calls, Authorization: Bearer token
  P->>A: POST /api/v2/push/devices (after sign-in only)
  P->>A: WS /api/v2/gateway/ws, Authorization: Bearer token
  A->>G: WS /ws with ui-token
  G->>D: validate token hash
```

- Sign-out calls `POST /auth/logout` after removing the APNs registration, while the token still works.
- A 401 from the API means the sign-in expired. The app signs the device out and shows the sign-in screen.
- An operator can list and revoke devices with `api/.venv/bin/python -m api.admin list-devices` and `revoke ID`.

## Send a chat message

```mermaid
sequenceDiagram
  autonumber
  participant C as Chat page
  participant A as FastAPI (sessions.py)
  participant T as sender thread
  participant G as jcode gateway
  participant H as turn_end hook
  C->>A: POST /sessions/{id}/messages {action:"message", content, attachment_ids, client_op_id}
  A->>A: per-session lock, client_op_id ledger, resolve attachments
  A->>T: start thread
  T->>G: subscribe(target_session_id) + get_history
  T->>G: message (or soft_interrupt if a turn is running)
  A-->>C: 200 {delivery:"gateway_background"} once dispatched (≤20 s)
  G-->>C: streamed text and tool events on the page's own socket
  T->>G: wait for done (up to 15 min), then close
  G->>H: spawn after the turn (detached)
  H->>A: POST /internal/turn-end → push, goal judge
```

- The sender's subscribe sends `continue_on_disconnect: true`, so an API restart or a dropped socket does not abort the turn. Only a jcode daemon restart does. See [remaining gaps](../security.md#remaining-gaps).
- A `message` action returns `429 Usage cap reached (daily|monthly)` before anything is sent, while a daily or monthly token cap is reached.
- Files: `web/src/components/chat/use-session-chat.ts`, `api/main.py` (`session_action`), `api/sessions.py` (`perform_session_action`, `_send_message_in_background`), `api/attachments.py`, `api/accounting.py` (caps).

## Goal loop

```mermaid
sequenceDiagram
  autonumber
  participant C as Chat (/goal)
  participant A as FastAPI (goals.py)
  participant S as sessions.py
  participant G as jcode gateway
  participant H as turn_end hook
  participant P as push.py → APNs
  C->>A: PUT /sessions/{id}/goal {objective}
  A->>A: save ~/.jcode/goals/{id}.json (active)
  A->>S: kickoff message
  S->>G: message
  loop every turn while active
    G->>H: turn ended
    H->>A: POST /internal/turn-end {session_id, status}
    A->>S: judge session: set model, send judge prompt
    S->>G: new session → verdict
    alt CONTINUE
      A->>S: continue message
    else met / failed / turn cap
      A->>P: notify goal change
    end
  end
```

Cancelling the turn (`action:"cancel"`) pauses the goal. A turn that ends with status `error` also pauses it. Files: `api/goals.py`, `scripts/goal-turn-end.sh`.

## Discord handoff

```mermaid
sequenceDiagram
  autonumber
  participant C as Chat
  participant A as FastAPI
  participant B as Discord bridge (handoff.py)
  participant D as Discord
  participant G as jcode gateway
  participant H as jcode-turn-end-handoff.sh
  C->>A: POST /sessions/{id}/messages {action:"handoff"}
  A->>B: start_handoff → create thread, post opened card
  B->>D: REST v10
  D-->>B: message in thread (gateway WS)
  B->>A: perform_session_action(client_op_id "discord-…")
  A->>G: message
  B->>D: "Working…" card, edited every few seconds
  G->>H: turn ended (reply text, first 4000 chars)
  H->>B: POST 127.0.0.1:8090/handoff/post {text, status, duration_ms, error}
  B->>B: full reply from the session file if the text was cut
  B->>D: "Turn complete" / "Turn failed" card with Prev/Next pages
```

Without the hook, the live card ends as "No reply received". Setup is in [Discord handoff](../setup/discord.md) and [hooks](../setup/hooks.md).

## Save a Brain page

```mermaid
sequenceDiagram
  participant E as Brain editor
  participant A as FastAPI (brain.py)
  participant R as Brain git repo
  E->>A: PUT /brain/pages/{path} {content, expected_revision}
  alt revision changed
    A-->>E: 409
  else
    A->>R: write file, git add + git commit --only
    A-->>E: {revision}
  end
```

## Graph rebuild

```mermaid
sequenceDiagram
  participant V as Graphs page
  participant A as FastAPI (graphs.py)
  participant W as worker thread
  participant S as scripts/graph_refresh.py
  participant F as JCODE_GRAPHS_DIR
  V->>A: POST /graphs/{name}/rebuild
  A-->>V: 202 {job: queued}
  A->>W: start (one at a time)
  W->>S: subprocess --project name (30 min cap)
  S->>F: publish {name}.json
  loop until finished
    V->>A: GET /graphs/{name}/job
  end
  V->>A: GET /graphs/{name}
```

The systemd timer `scripts/systemd/jcode-graph-refresh.timer` runs the same script every night as an AST-only refresh.
