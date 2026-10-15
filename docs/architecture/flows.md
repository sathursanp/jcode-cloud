# Flows

Each flow below follows the code path from the user action to where its data ends up. The same flows can be highlighted on the [interactive map](map.html). File references are to this repo unless marked *jcode*.

- [Auth and live connect (web)](#auth-and-live-connect-web)
- [iOS pairing](#ios-pairing)
- [Send a chat message](#send-a-chat-message)
- [Goal loop](#goal-loop)
- [Discord handoff](#discord-handoff)
- [Save a Brain page](#save-a-brain-page)
- [Graph rebuild](#graph-rebuild)

## Auth and live connect (web)

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser (lib/gateway.ts)
  participant N as Next.js :8080
  participant A as FastAPI :8081
  participant F as ~/.jcode
  participant G as jcode gateway :7643
  B->>N: POST /api/v2/gateway-token
  N->>A: rewrite (adds X-Forwarded-*)
  A->>A: tailnet_request_guard: Host / Origin allowlist
  A->>F: read ui-token, focused session
  A-->>B: {token, session_id, gateway_ws} (no-store)
  B->>G: WS ws://<page host>:7643/ws?token=…
  G->>F: sha256(token) in devices.json?
  alt unknown token
    G-->>B: 401 before upgrade
  else known device
    G-->>B: 101 Switching Protocols
    B->>G: {"type":"subscribe", target_session_id, allow_session_takeover}
    G-->>B: history, then streamed events
  end
```

- The token is the plaintext token of one paired gateway device. Every browser and the API itself share it. Nothing in this repo or in jcode writes `~/.jcode/ui-token`, so it is set up by hand ([install](../setup/install.md#4-give-the-api-a-gateway-token)).
- The browser ignores `gateway_ws` in the response and always dials port 7643 on the page's host.
- Files: `web/src/lib/gateway.ts`, `web/src/lib/gateway-subscribe.ts`, `api/main.py` (`get_gateway_token`), `api/gateway_token.py`; *jcode* `crates/jcode-base/src/gateway.rs`, `gateway/auth.rs`.

## iOS pairing

```mermaid
sequenceDiagram
  autonumber
  actor O as Operator
  participant P as iPhone (JCodeKit)
  participant G as jcode gateway :7643
  participant D as ~/.jcode/devices.json
  participant A as jcode Cloud API (via :8080)
  alt Pair with a code (own device)
    O->>D: jcode pair → 6-digit code, valid 5 min
    P->>G: POST /pair {code, device_id, device_name}
    G->>D: consume code, store sha256 of new token
    G-->>P: {token}
  else Connect by host (shared device)
    P->>A: POST /api/v2/gateway-token
    A-->>P: shared ui-token
  end
  P->>P: save token in Keychain
  P->>G: WS /ws, Authorization: Bearer token
  G->>D: validate token hash
```

A phone paired with a code is its own device and can be revoked on its own with `jcode pair --revoke <name>`. A phone connected by host shares the web's device.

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

- The sender's socket doesn't set `continue_on_disconnect`. If it closes before the turn ends (an API restart, or a turn longer than 15 minutes) and no other client is attached, jcode aborts the turn and marks the session Crashed. See [security](../security.md#open-findings).
- Files: `web/src/components/chat/use-session-chat.ts`, `api/main.py` (`session_action`), `api/sessions.py` (`perform_session_action`, `_send_message_in_background`), `api/attachments.py`.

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
