// Architecture map data, rendered by map.html. Edit this file, not map.html.
// api/tests/test_docs.py checks `routes` against the FastAPI app.
window.JCODE_MAP = {
 "source": {
  "jcode_cloud": "main @ 0e02917 + c50ec00",
  "jcode": "1jehuang/jcode @ ac2a0b0"
 },
 "lanes": [
  {
   "title": "Clients",
   "sub": "pages, apps, hooks"
  },
  {
   "title": "Client SDK",
   "sub": "fetch & socket wrappers"
  },
  {
   "title": "Edge & guards",
   "sub": "proxy, middleware"
  },
  {
   "title": "API routes",
   "sub": "FastAPI /api/v2"
  },
  {
   "title": "Services",
   "sub": "modules, threads, workers"
  },
  {
   "title": "Data & external",
   "sub": "files, jcode, 3rd-party"
  }
 ],
 "nodes": [
  {
   "id": "web_boot",
   "lane": 0,
   "y": 0,
   "t": "BootScreen",
   "s": "shell/BootScreen.tsx",
   "files": [
    "web/src/components/shell/BootScreen.tsx"
   ],
   "resp": "Shows the logo until GET /health answers; after 8 s adds a 'Waiting for the jcode API…' line.",
   "owns": []
  },
  {
   "id": "web_dash",
   "lane": 0,
   "y": 70,
   "t": "Dashboard  /",
   "s": "app/page.tsx",
   "files": [
    "web/src/app/page.tsx",
    "components/dashboard/Dashboard.tsx",
    "components/dashboard/use-dashboard-data.ts",
    "components/dashboard/use-dashboard-gateway.ts",
    "components/dashboard/usage-groups.ts"
   ],
   "resp": "Quota rings, Token flow chart, recent sessions with search, New session. Keeps a gateway socket for live status and re-checks GET /gateway/focus every 30 s to follow the focused session.",
   "owns": [
    "route /"
   ]
  },
  {
   "id": "web_chat",
   "lane": 0,
   "y": 150,
   "t": "Chat  /chat",
   "s": "components/chat/*",
   "files": [
    "web/src/app/chat/page.tsx",
    "components/chat/ChatWorkspace.tsx",
    "components/chat/use-session-chat.ts",
    "components/chat/use-chat-attachments.ts",
    "components/chat/GoalPill.tsx",
    "components/chat/ChatTranscript.tsx",
    "components/chat/slash-commands.ts"
   ],
   "resp": "Live chat. Reads the windowed transcript over REST and streams over the gateway socket. Sends actions (message, interrupt, model, effort, compact, clear, rename, handoff) through POST /messages. Handles attachments and the /goal controls. Transcript <img> tags load /sessions/{id}/images/*.",
   "owns": [
    "route /chat",
    "state: React hooks (no global store)"
   ]
  },
  {
   "id": "web_brain",
   "lane": 0,
   "y": 240,
   "t": "Brain  /brain",
   "s": "app/brain/page.tsx",
   "files": [
    "web/src/app/brain/page.tsx",
    "components/brain/Editor.tsx",
    "components/brain/Reader.tsx",
    "components/brain/Management.tsx",
    "components/brain/management-client.ts"
   ],
   "resp": "Markdown editor with tree, search, backlinks and trash. Saves send expected_revision, so a stale save gets 409.",
   "owns": [
    "route /brain"
   ]
  },
  {
   "id": "web_graphs",
   "lane": 0,
   "y": 320,
   "t": "Graphs  /graphs",
   "s": "components/graphs/*",
   "files": [
    "web/src/app/graphs/page.tsx",
    "components/graphs/GraphViewer.tsx",
    "components/graphs/GraphCanvas.tsx",
    "components/graphs/use-graph-data.ts",
    "components/graphs/rebuild-client.ts"
   ],
   "resp": "Graphify viewer for five allowlisted projects. Starts rebuilds and polls the job.",
   "owns": [
    "route /graphs"
   ]
  },
  {
   "id": "ios_app",
   "lane": 0,
   "y": 460,
   "t": "iOS app",
   "s": "JCodeMobile (SwiftUI)",
   "files": [
    "ios/Sources/JCodeMobile/AppModel*.swift",
    "ios/Sources/JCodeMobile/Views/*",
    "ios/Sources/JCodeMobile/AppDelegate.swift (APNs)"
   ],
   "resp": "Dashboard, chat, brain, graphs, goals and push settings. Signs in with a username and password (POST /auth/login). Registers its APNs device token only after sign-in, with the bearer token.",
   "owns": [
    "credential in Keychain (CredentialStore.swift)"
   ]
  },
  {
   "id": "jcode_hook",
   "lane": 0,
   "y": 660,
   "t": "turn_end hook",
   "s": "scripts/jcode-turn-end-all.sh",
   "files": [
    "scripts/jcode-turn-end-all.sh",
    "scripts/jcode-turn-end-handoff.sh",
    "scripts/goal-turn-end.sh"
   ],
   "resp": "Set as [hooks] turn_end in ~/.jcode/config.toml. jcode spawns it detached after every turn (judge sessions too) with JCODE_HOOK_EVENT, JCODE_HOOK_SESSION_ID, JCODE_HOOK_STATUS=ok|error, JCODE_HOOK_DURATION_MS, JCODE_HOOK_ERROR and the first 4000 characters of the reply. The wrapper runs jcode-turn-end-handoff.sh (a background POST of the reply to :8090) and then goal-turn-end.sh (POST /internal/turn-end). Both fail open and never delay the turn.",
   "owns": [
    "jcode: crates/jcode-base/src/hooks.rs",
    "jcode: crates/jcode-app-core/src/agent/turn_execution.rs",
    "log: ~/.jcode/handoff-hook.log"
   ]
  },
  {
   "id": "timer",
   "lane": 0,
   "y": 800,
   "t": "Nightly graph refresh",
   "s": "systemd timer",
   "files": [
    "scripts/systemd/jcode-graph-refresh.timer",
    "scripts/systemd/jcode-graph-refresh.service"
   ],
   "resp": "Runs scripts/graph_refresh.py on a schedule for an AST-only (no AI) rebuild.",
   "owns": []
  },
  {
   "id": "web_apits",
   "lane": 1,
   "y": 70,
   "t": "lib/api.ts",
   "s": "fetchJson → /api/v2/*",
   "files": [
    "web/src/lib/api.ts"
   ],
   "resp": "Typed client for every REST call the pages make. Uses relative /api/v2 URLs (same origin as Next). Turns 409 cursor_stale into CursorStaleError. With MOCKS=1 it serves web/mocks/*.json instead.",
   "owns": [
    "api.health/usage/tokens/sessions/sessionMessages/sessionMeta/models",
    "api.createSession/sessionAction/uploadAttachment/deleteAttachment",
    "api.goal/setGoal/pauseGoal/resumeGoal/clearGoal",
    "api.gatewayFocus/graph",
    "brainPages/brainPage/brainPutPage/brainSearch/brainBacklinks",
    "api.session, brainGraph (unused)"
   ]
  },
  {
   "id": "web_gw",
   "lane": 1,
   "y": 150,
   "t": "lib/gateway.ts",
   "s": "connectGateway()",
   "files": [
    "web/src/lib/gateway.ts",
    "web/src/lib/gateway-subscribe.ts",
    "web/src/lib/gateway-url.ts"
   ],
   "resp": "Opens the gateway through the API's authenticated proxy at ws(s)://<page host>/api/v2/gateway/ws. The browser's session cookie rides on the upgrade, so no gateway token reaches the page. Sends {type:'subscribe', target_session_id, allow_session_takeover}. A 4401 close sends the browser to /login.",
   "owns": []
  },
  {
   "id": "web_direct",
   "lane": 1,
   "y": 280,
   "t": "Direct fetch clients",
   "s": "management · rebuild",
   "files": [
    "web/src/components/brain/management-client.ts",
    "web/src/components/graphs/rebuild-client.ts"
   ],
   "resp": "Two small clients that skip fetchJson: Brain tree/folder/trash mutations, and graph read/job/rebuild.",
   "owns": [
    "GET /brain/tree, POST|DELETE /brain/folders/*, POST /brain/pages/*, DELETE /brain/pages/*",
    "GET /brain/trash, POST /brain/trash/{id}/restore, DELETE /brain/trash/{id}",
    "GET /graphs/{name}, GET /graphs/{name}/job, POST /graphs/{name}/rebuild"
   ]
  },
  {
   "id": "ios_cloud",
   "lane": 1,
   "y": 420,
   "t": "CloudAPIClient",
   "s": "JCodeKit/CloudAPI.swift",
   "files": [
    "ios/Sources/JCodeKit/CloudAPI.swift",
    "ios/Sources/JCodeKit/CloudModels.swift"
   ],
   "resp": "REST client against http://host:8080/api/v2 (Next.js, same proxy as the web).",
   "owns": [
    "health, auth login/logout/me, gateway/focus, usage, tokens, sessions, messages, meta, models",
    "createSession, performSessionAction, attachments upload",
    "goal get/put/pause/resume/delete",
    "push status/devices (Bearer token)",
    "brain pages/page/save/search/backlinks, graphs/{name}"
   ]
  },
  {
   "id": "ios_ws",
   "lane": 1,
   "y": 500,
   "t": "Transport / Connection",
   "s": "JCodeKit gateway socket",
   "files": [
    "ios/Sources/JCodeKit/Transport.swift",
    "ios/Sources/JCodeKit/Connection.swift",
    "ios/Sources/JCodeKit/Wire.swift",
    "ios/Sources/JCodeKit/SessionReducer.swift"
   ],
   "resp": "WebSocket to /api/v2/gateway/ws with the device's Bearer token, through the API proxy. Keepalive and reconnect. A 401 means the sign-in expired, so the app signs the device out.",
   "owns": []
  },
  {
   "id": "next_proxy",
   "lane": 2,
   "y": 150,
   "t": "Next.js server :8080",
   "s": "rewrite /api/v2/:path*",
   "files": [
    "web/next.config.ts"
   ],
   "resp": "Serves the UI. Rewrites /api/v2/* to API_ORIGIN (default http://127.0.0.1:8081), which is fixed at build time. Adds no auth.",
   "owns": [
    "/api/v2/* → FastAPI"
   ]
  },
  {
   "id": "mw_guard",
   "lane": 2,
   "y": 290,
   "t": "tailnet_request_guard",
   "s": "FastAPI http middleware",
   "files": [
    "api/main.py (create_app)"
   ],
   "resp": "Rejects requests whose Host or X-Forwarded-Host is not loopback, jcode-cloud, *.ts.net or 100.64.0.0/10. On POST/PUT/DELETE/PATCH it also checks Origin, but only if the header is present. Every /api/v2 route then needs a bearer token or the login cookie, except /auth/login, /health and loopback /internal/turn-end. Cookie-authenticated writes must also send an allowed Origin or Referer (CSRF).",
   "owns": [
    "403 Forbidden host / Forbidden origin",
    "401 Not authenticated"
   ]
  },
  {
   "id": "handoff_listener",
   "lane": 2,
   "y": 560,
   "t": "Handoff listener :8090",
   "s": "ThreadingHTTPServer, loopback",
   "files": [
    "api/handoff.py (_ListenerHandler, start_compat_listener)"
   ],
   "resp": "Plain HTTP API bound to 127.0.0.1:JCODE_HANDOFF_PORT, outside FastAPI and its middleware. POST /handoff/post is the only path that delivers a turn's reply to Discord. It takes {session_id, text, status, duration_ms, error}; the older single-text form with jcode's status line is still parsed. When the text hits jcode's 4000-character cap, the full reply is read from the session file.",
   "owns": [
    "GET /health, GET /handoff/status",
    "POST /handoff/start, /handoff/post, /handoff/stop"
   ]
  },
  {
   "id": "loopback",
   "lane": 2,
   "y": 660,
   "t": "_require_loopback",
   "s": "client=127.0.0.1 & no XFF",
   "files": [
    "api/main.py (_require_loopback)",
    "api/goals.py (turn_end)"
   ],
   "resp": "Accepts only direct loopback callers. Requests proxied through Next carry X-Forwarded-For and are rejected.",
   "owns": [
    "/handoff/status",
    "/internal/turn-end"
   ]
  },
  {
   "id": "r_core",
   "lane": 3,
   "y": 0,
   "t": "Core routes",
   "s": "api/main.py",
   "files": [
    "api/main.py",
    "api/auth.py",
    "api/accounting.py",
    "api/gateway_proxy.py",
    "api/admin.py",
    "api/models.py (pydantic shapes)"
   ],
   "resp": "Health, login and devices, models, usage, tokens, and the gateway focus and socket proxy.",
   "owns": [
    "GET /health → {status, version, uptime_secs, commit}",
    "POST /auth/login → device token, sets the session cookie; POST /auth/logout",
    "GET /auth/me (usage against caps), GET /auth/devices, DELETE /auth/devices/{device_id}",
    "GET /models",
    "GET /usage [?refresh=1]",
    "GET /tokens [?refresh=1]",
    "GET /gateway/focus → {session_id} (no-store)",
    "WS /gateway/ws → proxy to jcode's gateway (cookie or Bearer; adds continue_on_disconnect; caps messages; counts tokens)",
    "GET /handoff/status (loopback)"
   ]
  },
  {
   "id": "r_sessions",
   "lane": 3,
   "y": 110,
   "t": "Session routes",
   "s": "api/main.py",
   "files": [
    "api/main.py",
    "api/models.py"
   ],
   "resp": "Validates session ids against ^session_[A-Za-z0-9_-]+$ and maps service results to 400/404/409/502.",
   "owns": [
    "GET /sessions?limit&include_internal&query",
    "POST /sessions {working_dir,title}",
    "GET /sessions/{id}  (unused)",
    "GET /sessions/{id}/meta",
    "GET /sessions/{id}/messages?limit&before&after  (409 cursor_stale)",
    "POST /sessions/{id}/messages {action, content, images, attachment_ids, client_op_id}",
    "GET /sessions/{id}/images/{msg}/{block}"
   ]
  },
  {
   "id": "r_attach",
   "lane": 3,
   "y": 190,
   "t": "Attachment routes",
   "s": "api/attachments.py",
   "files": [
    "api/attachments.py"
   ],
   "resp": "Streaming multipart upload with a 25 MiB per-file cap. The router lifespan runs an hourly cleanup of pending uploads older than 24 h.",
   "owns": [
    "POST /sessions/{id}/attachments",
    "GET /sessions/{id}/attachments",
    "GET …/{aid}/download, …/{aid}/inline",
    "DELETE …/{aid}?confirmed=true"
   ]
  },
  {
   "id": "r_goals",
   "lane": 3,
   "y": 270,
   "t": "Goal routes",
   "s": "api/goals.py",
   "files": [
    "api/goals.py"
   ],
   "resp": "CRUD for one goal per session. PUT with kickoff sends the first message.",
   "owns": [
    "GET|PUT|DELETE /sessions/{id}/goal",
    "POST /sessions/{id}/goal/pause",
    "POST /sessions/{id}/goal/resume"
   ]
  },
  {
   "id": "r_brain",
   "lane": 3,
   "y": 350,
   "t": "Brain routes",
   "s": "api/brain.py",
   "files": [
    "api/brain.py"
   ],
   "resp": "Page and folder CRUD with revision checks, trash, search, backlinks and link graph.",
   "owns": [
    "GET /brain/tree, GET /brain/pages",
    "GET|PUT|POST|DELETE /brain/pages/{path}",
    "POST|DELETE /brain/folders/{path}",
    "GET /brain/trash, POST /brain/trash/{id}/restore, DELETE /brain/trash/{id}",
    "GET /brain/search?q, GET /brain/backlinks/{path}",
    "GET /brain/graph (unused)"
   ]
  },
  {
   "id": "r_graphs",
   "lane": 3,
   "y": 430,
   "t": "Graph routes",
   "s": "api/graphs.py",
   "files": [
    "api/graphs.py"
   ],
   "resp": "Serves published Graphify JSON as a FileResponse and manages one rebuild job per project.",
   "owns": [
    "GET /graphs (unused)",
    "GET /graphs/{name} [?refresh=1]",
    "POST /graphs/{name}/rebuild → 202 {job}",
    "GET /graphs/{name}/job"
   ]
  },
  {
   "id": "r_push",
   "lane": 3,
   "y": 510,
   "t": "Push routes",
   "s": "api/push.py",
   "files": [
    "api/push.py"
   ],
   "resp": "Device registration for APNs. Requires the same sign-in as every other /api/v2 route.",
   "owns": [
    "GET /push/status",
    "POST /push/devices {token, environment, events}",
    "DELETE /push/devices/{token}"
   ]
  },
  {
   "id": "r_turnend",
   "lane": 3,
   "y": 660,
   "t": "POST /internal/turn-end",
   "s": "api/goals.py",
   "files": [
    "api/goals.py (turn_end)"
   ],
   "resp": "Takes {session_id, status} from the hook. Sends a push and starts the goal judge.",
   "owns": [
    "POST /internal/turn-end"
   ]
  },
  {
   "id": "s_usage",
   "lane": 4,
   "y": -30,
   "t": "usage + antigravity",
   "s": "TTL cache (20 s)",
   "files": [
    "api/usage.py",
    "api/antigravity_usage.py"
   ],
   "resp": "Provider quota windows. Shells out to jcode usage, merges the Mac snapshot, adds Antigravity quota from Google. Refreshes in the background.",
   "owns": [
    "in-memory usage cache"
   ]
  },
  {
   "id": "s_tokens",
   "lane": 4,
   "y": 40,
   "t": "tokens",
   "s": "daily token rollup",
   "files": [
    "api/tokens.py",
    "api/usage_tokens.py"
   ],
   "resp": "Per-day, per-provider input and output tokens. Scans session messages, merges with the rollup file so history survives pruning, recomputes in the background.",
   "owns": [
    "7-day series, totals, revision"
   ]
  },
  {
   "id": "s_sessions",
   "lane": 4,
   "y": 140,
   "t": "sessions",
   "s": "reader + gateway client",
   "files": [
    "api/sessions.py (2.4k lines)"
   ],
   "resp": "Reads session JSON, SQLite metadata, PIDs and todos. Normalizes transcripts and paginates with cursors. Has its own raw WebSocket client to the gateway. Serializes per-session dispatch with a lock and dedupes by client_op_id in an LRU ledger. Sends messages on a background thread that waits up to 15 min for done. Its subscribe sends continue_on_disconnect, so an API restart does not abort the turn.",
   "owns": [
    "_send_message_in_background",
    "perform_session_action",
    "create_session (subscribe + rename_session)",
    "get_models"
   ]
  },
  {
   "id": "s_attach",
   "lane": 4,
   "y": 240,
   "t": "attachments store",
   "s": "per-session dir",
   "files": [
    "api/attachments.py"
   ],
   "resp": "Writes uploaded files with O_NOFOLLOW directory fds. resolve_message turns attachment ids into message text and image payloads. mark_sent changes state from pending to sent.",
   "owns": []
  },
  {
   "id": "s_goals",
   "lane": 4,
   "y": 320,
   "t": "goal engine",
   "s": "judge thread",
   "files": [
    "api/goals.py"
   ],
   "resp": "On each ok turn end, starts a separate judge session (model JCODE_GOAL_JUDGE_MODEL), reads its verdict, then sends a continue message or marks the goal met, failed or paused. Stops at max_turns.",
   "owns": [
    "goal-judge-{id} threads"
   ]
  },
  {
   "id": "s_push",
   "lane": 4,
   "y": 410,
   "t": "push sender",
   "s": "watcher thread + APNs",
   "files": [
    "api/push.py"
   ],
   "resp": "Queues alerts on a 2-worker pool. A watcher thread lists sessions every 15 s and reports running → crashed or stopped.",
   "owns": [
    "events: turn, goal, session_stopped …"
   ]
  },
  {
   "id": "s_brain",
   "lane": 4,
   "y": 500,
   "t": "brain store",
   "s": "fs + git",
   "files": [
    "api/brain.py"
   ],
   "resp": "Markdown files under JCODE_BRAIN_DIR. Every mutation runs git add + git commit --only. Trash is a directory with metadata.json.",
   "owns": []
  },
  {
   "id": "s_graphs",
   "lane": 4,
   "y": 580,
   "t": "graph jobs",
   "s": "1 worker slot, flock",
   "files": [
    "api/graphs.py"
   ],
   "resp": "Job file per project, guarded by fcntl. One serial worker thread runs the refresh subprocess with a clean env.",
   "owns": []
  },
  {
   "id": "s_refresh",
   "lane": 4,
   "y": 660,
   "t": "graph_refresh.py",
   "s": "subprocess, 30 min cap",
   "files": [
    "scripts/graph_refresh.py"
   ],
   "resp": "Runs Graphify for one project and publishes {name}.json. Called by the API worker and by the systemd timer.",
   "owns": []
  },
  {
   "id": "s_handoff",
   "lane": 4,
   "y": 770,
   "t": "Discord bridge",
   "s": "api/handoff.py",
   "files": [
    "api/handoff.py",
    "api/handoff_embeds.py"
   ],
   "resp": "Started from the FastAPI lifespan. Runs a Discord gateway thread on its own WebSocket and a live loop that edits the 'Working…' card. Thread messages and slash commands (/status /model /effort /usage /swarm) become session actions.",
   "owns": [
    "Bridge.start_handoff / queue_post / stop_handoff"
   ]
  },
  {
   "id": "s_storage",
   "lane": 4,
   "y": 870,
   "t": "storage.py",
   "s": "SQLite store, not wired",
   "dead": true,
   "files": [
    "api/storage.py",
    "api/storage_baseline.py"
   ],
   "resp": "Snapshot+journal importer that mirrors jcode's Rust persistence. Nothing in the live API imports it; only tests do.",
   "owns": [
    "JCODE_SESSION_STORE_DB (tests)"
   ]
  },
  {
   "id": "s_auth",
   "lane": 4,
   "y": 960,
   "t": "auth.py",
   "s": "users · credentials · login limits",
   "files": [
    "api/auth.py"
   ],
   "resp": "Users with scrypt password hashes. Login creates a credential per client: a random token whose sha256 is stored, with kind web (cookie) or device (Bearer). Authenticates the Bearer header, then the session cookie, then ?access_token= (gateway socket only). Also checks Host and Origin against the allowlist. Failed logins are rate limited in memory, per client IP and username.",
   "owns": [
    "users and credentials tables",
    "authenticate_request, login, logout, revoke",
    "login_rate_limited, client_ip (last X-Forwarded-For hop from loopback)"
   ]
  },
  {
   "id": "s_accounting",
   "lane": 4,
   "y": 1050,
   "t": "accounting.py",
   "s": "usage ledger · daily and monthly caps",
   "files": [
    "api/accounting.py"
   ],
   "resp": "Adds the input and output tokens of each gateway tokens event to a UTC-day row. Caps live in settings, and NULL means unlimited. cap_exceeded() returns daily or monthly. Checked before a REST message, on each WebSocket message and soft_interrupt frame, and before a goal's next turn.",
   "owns": [
    "record_tokens, cap_exceeded, usage_summary",
    "get_caps, set_caps (python -m api.admin set-caps)"
   ]
  },
  {
   "id": "ext_google",
   "lane": 5,
   "y": -30,
   "t": "Google cloudcode-pa",
   "s": "Antigravity quota API",
   "external": true,
   "files": [
    "api/antigravity_usage.py"
   ],
   "resp": "https://cloudcode-pa.googleapis.com/v1internal, using the login from the cliproxy auth dir.",
   "owns": [
    "JCODE_ANTIGRAVITY_AUTH_DIR"
   ]
  },
  {
   "id": "jcode_cli",
   "lane": 5,
   "y": 30,
   "t": "jcode CLI",
   "s": "subprocess",
   "external": true,
   "files": [
    "JCODE_BIN"
   ],
   "resp": "`jcode usage --json` (90 s timeout) and `jcode model list --json` (4 s). Operators also use it for `jcode pair` (issues a pairing code) and `jcode pair --revoke <name>`.",
   "owns": []
  },
  {
   "id": "fs_rollup",
   "lane": 5,
   "y": 90,
   "t": "usage files",
   "s": "~/.jcode/usage-*.json",
   "external": true,
   "files": [],
   "resp": "usage-rollup.json (written by tokens), usage-mac.json (snapshot from another machine), provider_activity.json.",
   "owns": [
    "JCODE_ROLLUP_PATH",
    "JCODE_MAC_USAGE_PATH",
    "JCODE_PROVIDER_ACTIVITY_PATH"
   ]
  },
  {
   "id": "config",
   "lane": 5,
   "y": 150,
   "t": "config.toml",
   "s": "~/.jcode/config.toml",
   "external": true,
   "files": [],
   "resp": "Providers and models, default model, picker providers. Also the [safety] Discord token and channel fallbacks, and APNs settings.",
   "owns": [
    "JCODE_CONFIG_PATH"
   ]
  },
  {
   "id": "jcode_gw",
   "lane": 5,
   "y": 230,
   "t": "jcode server + gateway :7643",
   "s": "ws /ws · POST /pair · /health",
   "external": true,
   "files": [
    "jcode: crates/jcode-base/src/gateway.rs",
    "jcode: crates/jcode-base/src/gateway/auth.rs, registry.rs",
    "jcode: crates/jcode-app-core/src/server/client_lifecycle.rs",
    "jcode: crates/jcode-protocol/src/wire.rs"
   ],
   "resp": "Binds 0.0.0.0:7643 by default. The WebSocket handshake takes a 64-hex token from the Authorization: Bearer header (jcode also accepts a deprecated query-string form, which this repo no longer uses; the two must match if both are sent). It hashes the token with SHA-256 and looks it up in ~/.jcode/devices.json, reloaded on every connect, and answers 401 before the upgrade if unknown. Every frame is bridged to the same newline-JSON protocol the TUI uses, so a device token has full control of every session. When a socket closes mid-turn without continue_on_disconnect and no other client is attached, the turn is aborted and the session marked Crashed. crash_on_disconnect is a legacy no-op. The agent fires the turn_end hook after each turn.",
   "owns": [
    "GET /health, POST /pair (CORS *)",
    "subscribe {target_session_id, allow_session_takeover, client_has_local_history, continue_on_disconnect}",
    "message, soft_interrupt, cancel, set_model, set_reasoning_effort, compact, clear, rename_session, get_history"
   ]
  },
  {
   "id": "fs_devices",
   "lane": 5,
   "y": 950,
   "t": "devices.json",
   "s": "~/.jcode/devices.json",
   "external": true,
   "files": [
    "jcode: crates/jcode-base/src/gateway/registry.rs"
   ],
   "resp": "Paired devices with sha256 token hashes, plus pending 6-digit pairing codes (valid 5 minutes, single use, no attempt limit). `jcode pair` writes codes; POST /pair consumes one and adds a device; `jcode pair --revoke <name>` removes one.",
   "owns": [
    "devices[]: id, name, token_hash, apns_token, last_seen",
    "pending_codes[]"
   ]
  },
  {
   "id": "fs_sessions",
   "lane": 5,
   "y": 310,
   "t": "session files",
   "s": "~/.jcode/sessions …",
   "external": true,
   "files": [],
   "resp": "sessions/*.json (written by jcode), session-metadata-v1.sqlite3 (read-only URI), active_pids, internal_pids, todos/, last_focused_client_session.",
   "owns": [
    "JCODE_SESSIONS_DIR",
    "JCODE_SESSIONS_DB",
    "JCODE_TODOS_DIR",
    "JCODE_FOCUSED_SESSION"
   ]
  },
  {
   "id": "fs_authdb",
   "lane": 5,
   "y": 1040,
   "t": "cloud-auth.sqlite3",
   "s": "JCODE_AUTH_DB · default /home/ubuntu/.jcode/",
   "files": [
    "api/auth.py (SCHEMA)",
    "api/accounting.py (USAGE_SCHEMA)"
   ],
   "resp": "SQLite file owned by the API, outside jcode's files. Holds users, credentials (sha256 token hashes, revoked_at), settings (daily_cap, monthly_cap) and usage_days (UTC day, input, output). Created on first use.",
   "owns": [
    "JCODE_AUTH_DB"
   ]
  },
  {
   "id": "fs_tokenfile",
   "lane": 5,
   "y": 380,
   "t": "ui-token",
   "s": "~/.jcode/ui-token",
   "external": true,
   "files": [],
   "resp": "The plaintext device token the API uses for its own gateway sockets. Neither repo writes this file, so it was provisioned by hand. Only the API reads it. Browsers and iOS never receive it: they sign in and get their own credentials, stored as hashes in the auth database.",
   "owns": [
    "JCODE_UI_TOKEN_FILE"
   ]
  },
  {
   "id": "fs_attach",
   "lane": 5,
   "y": 440,
   "t": "attachments dir",
   "s": "~/.jcode/attachments",
   "external": true,
   "files": [],
   "resp": "Per-session folders of attachment_<hex>.json records plus data files.",
   "owns": [
    "JCODE_ATTACHMENTS_DIR"
   ]
  },
  {
   "id": "fs_goals",
   "lane": 5,
   "y": 500,
   "t": "goals dir",
   "s": "~/.jcode/goals",
   "external": true,
   "files": [],
   "resp": "One JSON file per session with the goal state, written atomically.",
   "owns": [
    "JCODE_GOALS_DIR"
   ]
  },
  {
   "id": "ext_apns",
   "lane": 5,
   "y": 560,
   "t": "Apple APNs",
   "s": "api.push.apple.com",
   "external": true,
   "files": [],
   "resp": "HTTP/2 with ES256 JWT, production or sandbox host per device.",
   "owns": [
    "JCODE_APNS_KEY_PATH / KEY_ID / TEAM_ID / TOPIC"
   ]
  },
  {
   "id": "fs_push",
   "lane": 5,
   "y": 620,
   "t": "push devices",
   "s": "~/.jcode/push-devices.json",
   "external": true,
   "files": [],
   "resp": "Registered device tokens and their chosen events.",
   "owns": [
    "JCODE_PUSH_DEVICES_PATH"
   ]
  },
  {
   "id": "fs_brain",
   "lane": 5,
   "y": 680,
   "t": "Brain git repo",
   "s": "JCODE_BRAIN_DIR",
   "external": true,
   "files": [],
   "resp": "Markdown workspace, versioned by git commits from the API.",
   "owns": [
    "default /home/ubuntu/brain"
   ]
  },
  {
   "id": "fs_graphs",
   "lane": 5,
   "y": 740,
   "t": "graphs dir",
   "s": "~/.jcode/graphs + jobs",
   "external": true,
   "files": [],
   "resp": "{project}.json published graphs and graph-refresh/jobs/{name}.json job state (hardcoded path).",
   "owns": [
    "JCODE_GRAPHS_DIR"
   ]
  },
  {
   "id": "ext_discord",
   "lane": 5,
   "y": 810,
   "t": "Discord",
   "s": "REST v10 + gateway",
   "external": true,
   "files": [],
   "resp": "Handoff channel threads, embeds and buttons. Users type in a thread to talk to the session.",
   "owns": [
    "JCODE_HANDOFF_DISCORD_TOKEN, JCODE_HANDOFF_CHANNEL_ID"
   ]
  },
  {
   "id": "fs_handoff",
   "lane": 5,
   "y": 880,
   "t": "handoff.json",
   "s": "~/.jcode/handoff.json",
   "external": true,
   "files": [],
   "resp": "Thread ↔ session records, written with mode 0600.",
   "owns": [
    "JCODE_HANDOFF_STATE"
   ]
  }
 ],
 "edges": [
  {
   "id": "e1",
   "from": "web_boot",
   "to": "web_apits",
   "kind": "sync",
   "label": "GET /health (poll)"
  },
  {
   "id": "e2",
   "from": "web_dash",
   "to": "web_apits",
   "kind": "sync",
   "label": "usage · tokens · sessions · health"
  },
  {
   "id": "e3",
   "from": "web_dash",
   "to": "web_gw",
   "kind": "sync",
   "label": "live status socket"
  },
  {
   "id": "e4",
   "from": "web_chat",
   "to": "web_apits",
   "kind": "sync",
   "label": "messages · meta · models · actions · goal · files"
  },
  {
   "id": "e5",
   "from": "web_chat",
   "to": "web_gw",
   "kind": "sync",
   "label": "connect(target, takeover)"
  },
  {
   "id": "e6",
   "from": "web_brain",
   "to": "web_apits",
   "kind": "sync",
   "label": "pages · search · backlinks · PUT"
  },
  {
   "id": "e7",
   "from": "web_brain",
   "to": "web_direct",
   "kind": "sync",
   "label": "tree · folders · trash"
  },
  {
   "id": "e8",
   "from": "web_graphs",
   "to": "web_direct",
   "kind": "sync",
   "label": "graph · job · rebuild"
  },
  {
   "id": "e9",
   "from": "web_gw",
   "to": "web_apits",
   "kind": "auth",
   "label": "GET /gateway/focus",
   "bend": 0
  },
  {
   "id": "e10",
   "from": "web_apits",
   "to": "next_proxy",
   "kind": "sync",
   "label": "fetch /api/v2/* same-origin"
  },
  {
   "id": "e11",
   "from": "web_direct",
   "to": "next_proxy",
   "kind": "sync",
   "label": "fetch /api/v2/brain|graphs"
  },
  {
   "id": "e12",
   "from": "web_gw",
   "to": "r_core",
   "kind": "auth",
   "label": "WS /api/v2/gateway/ws (cookie) → proxy",
   "bend": -40
  },
  {
   "id": "e13",
   "from": "ios_app",
   "to": "ios_cloud",
   "kind": "sync",
   "label": "REST calls"
  },
  {
   "id": "e14",
   "from": "ios_app",
   "to": "ios_ws",
   "kind": "sync",
   "label": "live session"
  },
  {
   "id": "e15",
   "from": "ios_cloud",
   "to": "next_proxy",
   "kind": "sync",
   "label": "http://host:8080/api/v2/*"
  },
  {
   "id": "e16",
   "from": "ios_cloud",
   "to": "next_proxy",
   "kind": "auth",
   "label": "POST /auth/login · GET /gateway/focus (Bearer)",
   "bend": 34
  },
  {
   "id": "e17",
   "from": "ios_ws",
   "to": "r_core",
   "kind": "auth",
   "label": "WS /api/v2/gateway/ws · Bearer",
   "bend": 20
  },
  {
   "id": "e19",
   "from": "next_proxy",
   "to": "mw_guard",
   "kind": "sync",
   "label": "rewrite → API_ORIGIN :8081"
  },
  {
   "id": "e20",
   "from": "mw_guard",
   "to": "r_core",
   "kind": "sync",
   "label": "/health /usage /tokens /models /auth/* /gateway/*"
  },
  {
   "id": "e21",
   "from": "mw_guard",
   "to": "r_sessions",
   "kind": "sync",
   "label": "/sessions/*"
  },
  {
   "id": "e22",
   "from": "mw_guard",
   "to": "r_attach",
   "kind": "sync",
   "label": "…/attachments/*"
  },
  {
   "id": "e23",
   "from": "mw_guard",
   "to": "r_goals",
   "kind": "sync",
   "label": "…/goal/*"
  },
  {
   "id": "e24",
   "from": "mw_guard",
   "to": "r_brain",
   "kind": "sync",
   "label": "/brain/*"
  },
  {
   "id": "e25",
   "from": "mw_guard",
   "to": "r_graphs",
   "kind": "sync",
   "label": "/graphs/*"
  },
  {
   "id": "e26",
   "from": "mw_guard",
   "to": "r_push",
   "kind": "sync",
   "label": "/push/*"
  },
  {
   "id": "e27",
   "from": "jcode_gw",
   "to": "jcode_hook",
   "kind": "async",
   "label": "spawns turn_end hook (detached)"
  },
  {
   "id": "e28",
   "from": "jcode_hook",
   "to": "loopback",
   "kind": "async",
   "label": "curl POST 127.0.0.1:8081 …/internal/turn-end"
  },
  {
   "id": "e29",
   "from": "loopback",
   "to": "r_turnend",
   "kind": "sync",
   "label": "loopback, no XFF"
  },
  {
   "id": "e30",
   "from": "loopback",
   "to": "r_core",
   "kind": "sync",
   "label": "GET /handoff/status",
   "bend": -20
  },
  {
   "id": "e31",
   "from": "jcode_hook",
   "to": "handoff_listener",
   "kind": "async",
   "label": "POST :8090/handoff/post {text, status, duration_ms, error}"
  },
  {
   "id": "e32",
   "from": "handoff_listener",
   "to": "s_handoff",
   "kind": "sync",
   "label": "queue_post → reply card · start · stop",
   "bend": 30
  },
  {
   "id": "e33",
   "from": "timer",
   "to": "s_refresh",
   "kind": "async",
   "label": "nightly AST-only refresh",
   "bend": 40
  },
  {
   "id": "e34",
   "from": "r_core",
   "to": "s_usage",
   "kind": "sync",
   "label": "get_usage(refresh)"
  },
  {
   "id": "e35",
   "from": "r_core",
   "to": "s_tokens",
   "kind": "sync",
   "label": "get_tokens(refresh)"
  },
  {
   "id": "e36",
   "from": "r_core",
   "to": "s_sessions",
   "kind": "sync",
   "label": "focused session → session_id"
  },
  {
   "id": "e37",
   "from": "r_core",
   "to": "s_sessions",
   "kind": "sync",
   "label": "get_models · focused session"
  },
  {
   "id": "e38",
   "from": "r_core",
   "to": "s_handoff",
   "kind": "sync",
   "label": "bridge.status()",
   "bend": 60
  },
  {
   "id": "e39",
   "from": "r_sessions",
   "to": "s_sessions",
   "kind": "sync",
   "label": "list · meta · messages · images · create · action"
  },
  {
   "id": "e40",
   "from": "r_attach",
   "to": "s_attach",
   "kind": "sync",
   "label": "upload · list · download · delete"
  },
  {
   "id": "e41",
   "from": "r_goals",
   "to": "s_goals",
   "kind": "sync",
   "label": "put · pause · resume · clear"
  },
  {
   "id": "e42",
   "from": "r_turnend",
   "to": "s_goals",
   "kind": "async",
   "label": "on_turn_end → judge thread"
  },
  {
   "id": "e43",
   "from": "r_turnend",
   "to": "s_push",
   "kind": "async",
   "label": "notify_turn_end"
  },
  {
   "id": "e44",
   "from": "r_brain",
   "to": "s_brain",
   "kind": "sync",
   "label": "read · save (expected_revision)"
  },
  {
   "id": "e45",
   "from": "r_graphs",
   "to": "s_graphs",
   "kind": "sync",
   "label": "read · rebuild · job"
  },
  {
   "id": "e46",
   "from": "r_push",
   "to": "s_push",
   "kind": "sync",
   "label": "register / remove device"
  },
  {
   "id": "e47",
   "from": "s_sessions",
   "to": "jcode_gw",
   "kind": "auth",
   "label": "WS subscribe · message · get_history (Bearer)"
  },
  {
   "id": "e48",
   "from": "s_sessions",
   "to": "fs_tokenfile",
   "kind": "auth",
   "label": "reads ui-token"
  },
  {
   "id": "e49",
   "from": "s_sessions",
   "to": "fs_sessions",
   "kind": "sync",
   "label": "reads JSON · sqlite · pids · todos"
  },
  {
   "id": "e50",
   "from": "s_sessions",
   "to": "jcode_cli",
   "kind": "sync",
   "label": "jcode model list --json"
  },
  {
   "id": "e51",
   "from": "s_sessions",
   "to": "config",
   "kind": "sync",
   "label": "reads providers/models"
  },
  {
   "id": "e52",
   "from": "s_sessions",
   "to": "s_attach",
   "kind": "sync",
   "label": "resolve_message · mark_sent"
  },
  {
   "id": "e53",
   "from": "s_sessions",
   "to": "s_goals",
   "kind": "sync",
   "label": "cancel → pause_for_cancel",
   "bend": 14
  },
  {
   "id": "e54",
   "from": "s_sessions",
   "to": "s_handoff",
   "kind": "sync",
   "label": "action=handoff → start_handoff"
  },
  {
   "id": "e55",
   "from": "s_attach",
   "to": "fs_attach",
   "kind": "sync",
   "label": "writes files + records"
  },
  {
   "id": "e56",
   "from": "s_goals",
   "to": "s_sessions",
   "kind": "sync",
   "label": "judge session · continue msg",
   "bend": -14
  },
  {
   "id": "e57",
   "from": "s_goals",
   "to": "fs_goals",
   "kind": "sync",
   "label": "goal state JSON"
  },
  {
   "id": "e58",
   "from": "s_goals",
   "to": "s_push",
   "kind": "async",
   "label": "notify_goal_change"
  },
  {
   "id": "e59",
   "from": "s_push",
   "to": "s_sessions",
   "kind": "async",
   "label": "polls get_sessions every 15 s"
  },
  {
   "id": "e60",
   "from": "s_push",
   "to": "ext_apns",
   "kind": "async",
   "label": "HTTP/2 + ES256 JWT"
  },
  {
   "id": "e61",
   "from": "s_push",
   "to": "fs_push",
   "kind": "sync",
   "label": "device tokens"
  },
  {
   "id": "e62",
   "from": "s_brain",
   "to": "fs_brain",
   "kind": "sync",
   "label": "write .md · git add/commit"
  },
  {
   "id": "e63",
   "from": "s_graphs",
   "to": "s_refresh",
   "kind": "async",
   "label": "subprocess, clean env"
  },
  {
   "id": "e64",
   "from": "s_graphs",
   "to": "fs_graphs",
   "kind": "sync",
   "label": "reads graph · job files"
  },
  {
   "id": "e65",
   "from": "s_refresh",
   "to": "fs_graphs",
   "kind": "async",
   "label": "publishes {name}.json"
  },
  {
   "id": "e66",
   "from": "s_usage",
   "to": "jcode_cli",
   "kind": "sync",
   "label": "jcode usage --json"
  },
  {
   "id": "e67",
   "from": "s_usage",
   "to": "ext_google",
   "kind": "sync",
   "label": "quota fetch (httpx)"
  },
  {
   "id": "e68",
   "from": "s_usage",
   "to": "fs_rollup",
   "kind": "sync",
   "label": "reads usage-mac.json"
  },
  {
   "id": "e69",
   "from": "s_tokens",
   "to": "fs_sessions",
   "kind": "sync",
   "label": "scans token_usage per message"
  },
  {
   "id": "e70",
   "from": "s_tokens",
   "to": "fs_rollup",
   "kind": "sync",
   "label": "reads / writes rollup"
  },
  {
   "id": "e71",
   "from": "s_handoff",
   "to": "ext_discord",
   "kind": "sync",
   "label": "REST v10 + gateway WS"
  },
  {
   "id": "e72",
   "from": "ext_discord",
   "to": "s_handoff",
   "kind": "async",
   "label": "thread msgs · slash cmds · buttons",
   "bend": 40
  },
  {
   "id": "e73",
   "from": "s_handoff",
   "to": "s_sessions",
   "kind": "sync",
   "label": "perform_session_action (discord-*)"
  },
  {
   "id": "e74",
   "from": "s_handoff",
   "to": "fs_handoff",
   "kind": "sync",
   "label": "thread records (0600)"
  },
  {
   "id": "e75",
   "from": "web_chat",
   "to": "web_gw",
   "kind": "async",
   "label": "stream: text · tools · done",
   "bend": 26
  },
  {
   "id": "e76",
   "from": "jcode_gw",
   "to": "web_gw",
   "kind": "async",
   "label": "events over the socket",
   "bend": 40
  },
  {
   "id": "e77",
   "from": "jcode_gw",
   "to": "fs_devices",
   "kind": "auth",
   "label": "sha256(token) lookup on every handshake → 401"
  },
  {
   "id": "e78",
   "from": "jcode_cli",
   "to": "fs_devices",
   "kind": "auth",
   "label": "jcode pair: 6-digit code, 5 min",
   "bend": -30
  },
  {
   "id": "e79",
   "from": "jcode_gw",
   "to": "fs_devices",
   "kind": "auth",
   "label": "POST /pair: consume code, add device",
   "bend": 40
  },
  {
   "id": "e80",
   "from": "fs_tokenfile",
   "to": "fs_devices",
   "kind": "auth",
   "label": "one paired device's token (set up by hand)",
   "inferred": true,
   "bend": -20
  },
  {
   "id": "e81",
   "from": "r_core",
   "to": "jcode_gw",
   "kind": "auth",
   "label": "proxy: Bearer ui-token · subscribe + continue_on_disconnect"
  },
  {
   "id": "e82",
   "from": "mw_guard",
   "to": "s_auth",
   "kind": "auth",
   "label": "Bearer or cookie → user"
  },
  {
   "id": "e83",
   "from": "r_core",
   "to": "s_auth",
   "kind": "sync",
   "label": "POST /auth/login · logout · devices"
  },
  {
   "id": "e84",
   "from": "r_core",
   "to": "s_accounting",
   "kind": "sync",
   "label": "/auth/me caps · proxy cap check · tokens"
  },
  {
   "id": "e85",
   "from": "s_auth",
   "to": "fs_authdb",
   "kind": "sync",
   "label": "users · credentials · login limits"
  },
  {
   "id": "e86",
   "from": "s_accounting",
   "to": "fs_authdb",
   "kind": "sync",
   "label": "usage_days · caps"
  },
  {
   "id": "e87",
   "from": "r_sessions",
   "to": "s_accounting",
   "kind": "sync",
   "label": "message cap check (429)"
  },
  {
   "id": "e88",
   "from": "s_sessions",
   "to": "s_accounting",
   "kind": "sync",
   "label": "tokens events → record"
  },
  {
   "id": "e89",
   "from": "s_goals",
   "to": "s_accounting",
   "kind": "sync",
   "label": "cap check before next turn"
  }
 ],
 "flows": [
  {
   "id": "auth",
   "name": "Sign in & live connect",
   "edges": [
    "e5",
    "e9",
    "e10",
    "e19",
    "e20",
    "e36",
    "e80",
    "e12",
    "e77",
    "e47",
    "e48",
    "e81",
    "e82",
    "e84"
   ],
   "steps": [
    "Chat calls connectGateway() with the session it wants (e5).",
    "The login page posts the username and password to POST /api/v2/auth/login through Next (e10 → e19 → e20). The API checks the password, creates a device credential and sets an HttpOnly session cookie. Each browser and phone gets its own credential.",
    "Every later /api/v2 request passes tailnet_request_guard, which checks Host and Origin and then the bearer token or cookie (e19 → e20).",
    "The browser opens /api/v2/gateway/ws on its page host (e12). The API authenticates the upgrade and relays frames to jcode, so the browser never sees a gateway token.",
    "The API reads the hand-provisioned ui-token (e48) and sends it as a Bearer header on the gateway sockets it opens: the browser proxy (e81) and the sender threads (e47). jcode hashes it and looks it up in devices.json before the upgrade, answering 401 if unknown (e77). Then the browser sends subscribe with target_session_id.",
    "The proxy adds continue_on_disconnect to every subscribe, answers capped message frames itself, and counts tokens events (e84)."
   ]
  },
  {
   "id": "ios",
   "name": "iOS sign-in",
   "edges": [
    "e13",
    "e16",
    "e19",
    "e20",
    "e14",
    "e17",
    "e77",
    "e81"
   ],
   "steps": [
    "The sign-in screen posts the username and password to POST /api/v2/auth/login (e16 → e19 → e20). The device token it returns goes into the Keychain.",
    "CloudAPIClient sends that token as Authorization: Bearer on every Cloud call (e13 → e16).",
    "Push registration runs only after sign-in, with the same token (POST /push/devices).",
    "Transport opens /api/v2/gateway/ws with the Bearer token (e14 → e17). The API proxy checks it, then the gateway checks the ui-token in devices.json (e77).",
    "A 401 means the sign-in expired. The app signs the device out and shows the sign-in screen again."
   ]
  },
  {
   "id": "send",
   "name": "Send a chat message",
   "edges": [
    "e4",
    "e10",
    "e19",
    "e21",
    "e39",
    "e52",
    "e55",
    "e47",
    "e76",
    "e75",
    "e27",
    "e28",
    "e29",
    "e43",
    "e60",
    "e87",
    "e88"
   ],
   "steps": [
    "The Chat composer calls api.sessionAction(id, {action:'message', content, attachment_ids, client_op_id}) (e4 → e10).",
    "Next → guard → POST /sessions/{id}/messages (e19 → e21 → e39). A message over a token cap gets 429 here, before dispatch (e87).",
    "perform_session_action takes the per-session lock and checks the client_op_id ledger. Attachments resolve into text and images (e52, e55).",
    "A background thread subscribes to the gateway, reads get_history, and sends 'message', or 'soft_interrupt' if a turn is running (e47). The HTTP call returns once the message is dispatched (≤20 s). That socket stays open waiting for done. Its subscribe sends continue_on_disconnect, so if it drops (for example during an API restart) the turn keeps running. Only a jcode daemon restart aborts it; see docs/security.md, remaining gaps. Its tokens events reach the usage ledger (e88).",
    "The streamed reply reaches the browser over the Chat page's own gateway socket, not the API (e76 → e75).",
    "When the turn ends, the jcode agent spawns the hook, which POSTs /internal/turn-end over loopback (e27 → e28 → e29) and triggers a push to iOS devices (e43 → e60)."
   ]
  },
  {
   "id": "goal",
   "name": "Goal loop",
   "edges": [
    "e4",
    "e10",
    "e19",
    "e23",
    "e41",
    "e57",
    "e56",
    "e47",
    "e27",
    "e28",
    "e29",
    "e42",
    "e58",
    "e60"
   ],
   "steps": [
    "/goal in Chat → PUT /sessions/{id}/goal {objective} (e4 → e10 → e19 → e23 → e41).",
    "The goal is saved to ~/.jcode/goals (e57), and the kickoff message goes through the same background sender (e56 → e47).",
    "After each turn the jcode hook POSTs /internal/turn-end (e27 → e28 → e29).",
    "on_turn_end starts a judge thread. It opens a new session on the judge model, asks for a verdict, then sends a continue message or ends the goal (e42 → e56 → e47).",
    "Moving to met, failed or stopped fires a push (e58 → e60)."
   ]
  },
  {
   "id": "brain",
   "name": "Save a Brain page",
   "edges": [
    "e6",
    "e10",
    "e19",
    "e24",
    "e44",
    "e62"
   ],
   "steps": [
    "The editor calls brainPutPage(path, content, expected_revision) (e6 → e10).",
    "Next → guard → PUT /brain/pages/{path} (e19 → e24 → e44).",
    "brain.py compares the revision. A mismatch returns 409; otherwise it writes the file and runs git add + git commit --only (e62)."
   ]
  },
  {
   "id": "discord",
   "name": "Discord handoff",
   "edges": [
    "e4",
    "e10",
    "e19",
    "e21",
    "e39",
    "e54",
    "e71",
    "e72",
    "e73",
    "e47",
    "e31",
    "e32"
   ],
   "steps": [
    "Chat sends action:'handoff' (e4 → … → e39).",
    "sessions.py calls handoff.start_handoff, which creates a Discord thread and posts the opened card (e54 → e71).",
    "Messages typed in the thread arrive over the bot's gateway (e72) and become perform_session_action calls with client_op_id discord-* (e73 → e47).",
    "While the turn runs, the bridge's live loop edits the Working… card every few seconds with elapsed time and todos. It never reads the reply.",
    "When the turn ends, scripts/jcode-turn-end-handoff.sh POSTs the reply with its status, duration and error to :8090/handoff/post (e31). queue_post picks the 'Turn complete' or 'Turn failed' card, reads the full reply from the session file if the hook's copy was cut at 4000 characters, and posts it with Prev/Next pages (e32 → e71)."
   ]
  },
  {
   "id": "graph",
   "name": "Graph rebuild",
   "edges": [
    "e8",
    "e11",
    "e19",
    "e25",
    "e45",
    "e63",
    "e65",
    "e64",
    "e33"
   ],
   "steps": [
    "Graphs calls POST /graphs/{name}/rebuild, then polls /job (e8 → e11 → e19 → e25 → e45).",
    "graphs.py writes a queued job under a file lock and runs graph_refresh.py on its single worker thread (e63).",
    "The script publishes {name}.json, and the viewer re-reads it (e65, e64).",
    "The systemd timer runs the same script every night (e33)."
   ]
  }
 ],
 "routes": [
  {
   "method": "GET",
   "path": "/api/v2/auth/devices",
   "node": "r_core",
   "callers": [
    "web"
   ]
  },
  {
   "method": "DELETE",
   "path": "/api/v2/auth/devices/{device_id}",
   "node": "r_core",
   "callers": [
    "web"
   ]
  },
  {
   "method": "POST",
   "path": "/api/v2/auth/login",
   "node": "r_core",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "POST",
   "path": "/api/v2/auth/logout",
   "node": "r_core",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/auth/me",
   "node": "r_core",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/brain/backlinks/{path:path}",
   "node": "r_brain",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "DELETE",
   "path": "/api/v2/brain/folders/{path:path}",
   "node": "r_brain",
   "callers": [
    "web"
   ]
  },
  {
   "method": "POST",
   "path": "/api/v2/brain/folders/{path:path}",
   "node": "r_brain",
   "callers": [
    "web"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/brain/graph",
   "node": "r_brain",
   "callers": []
  },
  {
   "method": "GET",
   "path": "/api/v2/brain/pages",
   "node": "r_brain",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "DELETE",
   "path": "/api/v2/brain/pages/{path:path}",
   "node": "r_brain",
   "callers": [
    "web"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/brain/pages/{path:path}",
   "node": "r_brain",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "POST",
   "path": "/api/v2/brain/pages/{path:path}",
   "node": "r_brain",
   "callers": [
    "web"
   ]
  },
  {
   "method": "PUT",
   "path": "/api/v2/brain/pages/{path:path}",
   "node": "r_brain",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/brain/search",
   "node": "r_brain",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/brain/trash",
   "node": "r_brain",
   "callers": [
    "web"
   ]
  },
  {
   "method": "DELETE",
   "path": "/api/v2/brain/trash/{item_id}",
   "node": "r_brain",
   "callers": [
    "web"
   ]
  },
  {
   "method": "POST",
   "path": "/api/v2/brain/trash/{item_id}/restore",
   "node": "r_brain",
   "callers": [
    "web"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/brain/tree",
   "node": "r_brain",
   "callers": [
    "web"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/gateway/focus",
   "node": "r_core",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/graphs",
   "node": "r_graphs",
   "callers": []
  },
  {
   "method": "GET",
   "path": "/api/v2/graphs/{name}",
   "node": "r_graphs",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/graphs/{name}/job",
   "node": "r_graphs",
   "callers": [
    "web"
   ]
  },
  {
   "method": "POST",
   "path": "/api/v2/graphs/{name}/rebuild",
   "node": "r_graphs",
   "callers": [
    "web"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/handoff/status",
   "node": "r_core",
   "callers": [
    "operator"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/health",
   "node": "r_core",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "POST",
   "path": "/api/v2/internal/turn-end",
   "node": "r_turnend",
   "callers": [
    "turn_end hook"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/models",
   "node": "r_core",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "POST",
   "path": "/api/v2/push/devices",
   "node": "r_push",
   "callers": [
    "ios"
   ]
  },
  {
   "method": "DELETE",
   "path": "/api/v2/push/devices/{token}",
   "node": "r_push",
   "callers": [
    "ios"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/push/status",
   "node": "r_push",
   "callers": [
    "ios"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/sessions",
   "node": "r_sessions",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "POST",
   "path": "/api/v2/sessions",
   "node": "r_sessions",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/sessions/{session_id}",
   "node": "r_sessions",
   "callers": []
  },
  {
   "method": "GET",
   "path": "/api/v2/sessions/{session_id}/attachments",
   "node": "r_attach",
   "callers": [
    "web"
   ]
  },
  {
   "method": "POST",
   "path": "/api/v2/sessions/{session_id}/attachments",
   "node": "r_attach",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "DELETE",
   "path": "/api/v2/sessions/{session_id}/attachments/{attachment_id}",
   "node": "r_attach",
   "callers": [
    "web"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/sessions/{session_id}/attachments/{attachment_id}/download",
   "node": "r_attach",
   "callers": [
    "web"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/sessions/{session_id}/attachments/{attachment_id}/inline",
   "node": "r_attach",
   "callers": [
    "web"
   ]
  },
  {
   "method": "DELETE",
   "path": "/api/v2/sessions/{session_id}/goal",
   "node": "r_goals",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/sessions/{session_id}/goal",
   "node": "r_goals",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "PUT",
   "path": "/api/v2/sessions/{session_id}/goal",
   "node": "r_goals",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "POST",
   "path": "/api/v2/sessions/{session_id}/goal/pause",
   "node": "r_goals",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "POST",
   "path": "/api/v2/sessions/{session_id}/goal/resume",
   "node": "r_goals",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/sessions/{session_id}/images/{message_index}/{block_index}",
   "node": "r_sessions",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/sessions/{session_id}/messages",
   "node": "r_sessions",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "POST",
   "path": "/api/v2/sessions/{session_id}/messages",
   "node": "r_sessions",
   "callers": [
    "web",
    "ios",
    "discord bridge (in-process)"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/sessions/{session_id}/meta",
   "node": "r_sessions",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/tokens",
   "node": "r_core",
   "callers": [
    "web",
    "ios"
   ]
  },
  {
   "method": "GET",
   "path": "/api/v2/usage",
   "node": "r_core",
   "callers": [
    "web",
    "ios"
   ]
  }
 ]
};
