# Architecture overview

jcode Cloud is a control plane that runs next to a [jcode](https://github.com/1jehuang/jcode) server. It has three parts: a Next.js web app, a FastAPI service, and an iOS app. Everything else it relies on belongs to jcode: session files, the gateway, the CLI, and hooks.

For every node, connection and route, open the interactive map: [`map.html`](map.html). Open it from a clone in a browser; it works from `file://`. Step-by-step flows are in [flows.md](flows.md).

## Two paths into jcode

```mermaid
flowchart LR
  subgraph Clients
    WEB["Web app<br/>web/src (Next.js pages)"]
    IOS["iOS app<br/>ios/ (JCodeMobile + JCodeKit)"]
    HOOK["turn_end hook<br/>scripts/jcode-turn-end-all.sh"]
  end
  subgraph Host["Server host"]
    NEXT["Next.js :8080<br/>rewrites /api/v2/*"]
    API["FastAPI 127.0.0.1:8081<br/>api/main.py"]
    L8090["Handoff listener<br/>127.0.0.1:8090"]
    subgraph jcode["jcode (separate repo)"]
      GW["jcode server + gateway :7643<br/>ws /ws · POST /pair"]
      FILES[("~/.jcode<br/>sessions, ui-token,<br/>devices.json, config.toml")]
      CLI["jcode CLI"]
    end
  end
  EXT["Discord · Apple APNs · Google quota API"]

  WEB -- "REST /api/v2/*" --> NEXT
  IOS -- "REST :8080/api/v2/*" --> NEXT
  NEXT -- "rewrite to API_ORIGIN" --> API
  WEB == "WS :7643/ws?token=" ==> GW
  IOS == "WS /ws, Bearer token" ==> GW
  API == "WS subscribe / message (Bearer ui-token)" ==> GW
  API -- "reads" --> FILES
  API -- "usage --json, model list --json" --> CLI
  GW -- "spawns after each turn" --> HOOK
  HOOK -- "POST /internal/turn-end" --> API
  HOOK -- "POST /handoff/post" --> L8090
  L8090 --> API
  API -- "bot, pushes, quota" --> EXT
```

Thick lines carry a gateway credential. Two things about the picture matter most.

1. **REST goes through the API, live streaming does not.** All REST calls go through Next.js to FastAPI. FastAPI reads jcode's files and opens its own short-lived gateway sockets to send messages. Streaming text, tool calls and interrupts reach the browser and the phone over a WebSocket that the API proxies at `/api/v2/gateway/ws` to the jcode gateway. The browser and the phone authenticate to the API, and the API holds the gateway token.
2. **Every browser and phone signs in, but the API still trusts its network.** Each client logs in with a username and password and gets its own device credential. `tailnet_request_guard` still checks Host and Origin first. The jcode gateway checks tokens against `~/.jcode/devices.json`, and the API uses its own device token for that. See [security](../security.md) and [decision 0001](decisions/0001-trust-the-network.md).

## Layers

| Layer | What lives there | Where |
|---|---|---|
| Clients | Dashboard, Chat, Brain, Graphs pages; iOS app; jcode `turn_end` hook; systemd graph timer | `web/src/app`, `web/src/components`, `ios/Sources`, `scripts/` |
| Client SDK | `lib/api.ts` (REST), `lib/gateway.ts` (socket), Brain/Graph fetch clients, `CloudAPIClient`, `Transport` | `web/src/lib`, `web/src/components/*/…-client.ts`, `ios/Sources/JCodeKit` |
| Edge and guards | Next.js rewrite, `tailnet_request_guard`, loopback-only checks, `:8090` listener | `web/next.config.ts`, `api/main.py`, `api/handoff.py` |
| API routes | 45 routes under `/api/v2` | [API reference](../api/reference.md) |
| Services | sessions (reader + gateway client), usage, tokens, goals, push, brain, graphs, attachments, Discord bridge | `api/*.py` |
| Data and external | jcode files and gateway, Brain git repo, graphs dir, Discord, APNs, Google | `~/.jcode/*`, `JCODE_BRAIN_DIR`, `JCODE_GRAPHS_DIR` |

## Background work inside the API process

The API is one uvicorn process. These run inside it as threads:

- **Discord bridge** (`api/handoff.py`): a Discord gateway thread, a live-card loop, and the `:8090` listener. All start in the FastAPI lifespan. Turn them off with `JCODE_HANDOFF_ENABLED=0`.
- **Push watcher** (`api/push.py`): lists sessions every 15 s and reports running → crashed/stopped. Turn it off with `JCODE_PUSH_WATCHER=0`.
- **Message sender** (`sessions._send_message_in_background`): one thread per sent message. It holds a gateway socket until the turn's `done`, for up to 15 minutes.
- **Goal judge** (`goals.run_judge_cycle`): one thread per judged turn. It runs a separate judge session.
- **Usage and token refresh**: background recomputes behind short caches.
- **Graph rebuild worker**: one serial worker that runs `scripts/graph_refresh.py` as a subprocess.
- **Attachment cleanup**: hourly, removes pending uploads older than 24 h.

No queue, database or cache server is involved. State lives in files under `~/.jcode`, the Brain git repo and the graphs directory.

## Keeping this current

- The interactive map's data is in [`map.js`](map.js). `api/tests/test_docs.py` fails when a FastAPI route is added or removed without updating its `routes` table.
- [`../api/reference.md`](../api/reference.md) and [`../api/openapi.json`](../api/openapi.json) are generated by `scripts/gen-openapi.py`, and the same test fails when they are stale.
- Connections between modules, such as a service calling a new store, aren't checked automatically. Update `map.js` and this page in the PR that adds them.
