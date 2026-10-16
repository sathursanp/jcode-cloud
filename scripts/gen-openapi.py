#!/usr/bin/env python3
"""Write docs/api/openapi.json and docs/api/reference.md from the FastAPI app.

Run from the repo root after changing a route, a response model or the route
table in docs/architecture/map.js:

    api/.venv/bin/python scripts/gen-openapi.py

api/tests/test_docs.py fails when either committed file is out of date.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "api" / "openapi.json"
REFERENCE = ROOT / "docs" / "api" / "reference.md"
MAP = ROOT / "docs" / "architecture" / "map.js"

# Operations that need no signed-in caller. Turn-end is exempt only from loopback
# without X-Forwarded-For, so it still answers 401 to anyone else.
PUBLIC_OPERATIONS = {
    ("post", "/api/v2/auth/login"),
    ("get", "/api/v2/health"),
    ("post", "/api/v2/internal/turn-end"),
}
HTTP_METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
SECURITY_SCHEMES = {
    "bearerAuth": {
        "type": "http",
        "scheme": "bearer",
        "description": "Per-device token from POST /api/v2/auth/login with client \"device\". "
        "Send it as Authorization: Bearer <token>. Revoking the device stops it.",
    },
    "sessionCookie": {
        "type": "apiKey",
        "in": "cookie",
        "name": "jcode_session",
        "description": "Web session cookie set by POST /api/v2/auth/login with client \"web\". "
        "Writes made with this cookie also need an allowed Origin or Referer.",
    },
}


def _app():
    # Keep the Discord bridge and push watcher from starting while the app is imported.
    os.environ.setdefault("JCODE_HANDOFF_ENABLED", "0")
    os.environ.setdefault("JCODE_PUSH_WATCHER", "0")
    # The version comes from the environment at runtime; pin it so the file is stable.
    os.environ["JCODE_API_VERSION"] = "2.0"
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from api.main import create_app

    return create_app()


def load_map() -> dict:
    text = MAP.read_text(encoding="utf-8")
    start = text.index("window.JCODE_MAP = ") + len("window.JCODE_MAP = ")
    return json.loads(text[start:].rstrip().rstrip(";"))


def _with_security(schema: dict) -> dict:
    """Add auth to the generated schema: the schemes, a global rule, and per-operation exemptions."""
    schema.setdefault("components", {})["securitySchemes"] = SECURITY_SCHEMES
    # Two entries are alternatives: a caller needs either scheme.
    schema["security"] = [{"bearerAuth": []}, {"sessionCookie": []}]
    for path, item in schema["paths"].items():
        for method, operation in item.items():
            if method not in HTTP_METHODS:
                continue
            key = (method, path)
            responses = operation.setdefault("responses", {})
            if key in PUBLIC_OPERATIONS:
                operation["security"] = []
            if key == ("post", "/api/v2/auth/login"):
                responses.setdefault("401", {"description": "Invalid username or password"})
                responses.setdefault("429", {"description": "Too many failed logins; try again later"})
            elif key != ("get", "/api/v2/health"):
                responses.setdefault("401", {"description": "Not authenticated"})
    return schema


def render() -> str:
    return json.dumps(_with_security(_app().openapi()), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


GATEWAY_WS_SECTION = """
## WS /api/v2/gateway/ws

Not in [openapi.json](openapi.json), because OpenAPI cannot describe a WebSocket. Handler: `api/gateway_proxy.py`
`gateway_websocket`. The web app and the iOS app open this socket and speak jcode's gateway protocol through it.
The client never receives the gateway token.

- **Auth.** The Host and Origin checks run first. Then the caller is authenticated with the `Authorization: Bearer`
  header, the `jcode_session` cookie, or an `?access_token=` query parameter, in that order. A present but invalid
  Bearer header is final and does not fall through to the cookie. If nothing works, the socket closes with `4401`.
- **Close codes.** `4401`: not authenticated. `4403`: Host or Origin not allowed (a request with no Origin header
  is allowed). `1011`: the API cannot read its gateway token file, or cannot reach the gateway. When the gateway
  side ends, the client is closed with the gateway's close code, or `1000` if it sent none.
- **Upstream.** The API connects to `JCODE_GATEWAY_WS` (default `ws://127.0.0.1:7643/ws`) with
  `Authorization: Bearer` set to the token in `JCODE_UI_TOKEN_FILE` (default `~/.jcode/ui-token`). Only a
  loopback `ws://` URL is used. Any other value falls back to the default.
- **Subscribe.** Every `subscribe` frame gets `continue_on_disconnect: true`, and `crash_on_disconnect` is removed.
  A turn keeps running when the client drops. Only a jcode daemon restart still stops it; see
  [remaining gaps](../security.md#remaining-gaps).
- **Usage cap.** While a daily or monthly cap is reached, a `message` or `soft_interrupt` frame is not forwarded.
  The API answers that client with `{"type": "error", "id": <the frame's id>, "message": "Usage cap reached (daily)"}`,
  or `(monthly)`. Other frames are forwarded.
- **Token count.** Each upstream `tokens` event adds its `input` and `output` counts to today's UTC total in the
  auth database (`JCODE_AUTH_DB`).
"""


def render_reference() -> str:
    from fastapi.routing import APIRoute

    data = load_map()
    nodes = {node["id"]: node for node in data["nodes"]}
    handlers = {}
    for route in _app().routes:
        if isinstance(route, APIRoute):
            for method in route.methods - {"HEAD"}:
                module = route.endpoint.__module__.rsplit(".", 1)[-1]
                handlers[(method, route.path)] = f"{module}.py `{route.endpoint.__name__}`"
    lines = [
        "# API reference",
        "",
        "<!-- Generated by scripts/gen-openapi.py from the FastAPI app and docs/architecture/map.js. Do not edit. -->",
        "",
        "Every route is under `/api/v2`. Clients reach it through the Next.js proxy on `:8080`; the API itself",
        "listens on `127.0.0.1:8081`.",
        "",
        "Every route needs a signed-in caller: the `jcode_session` cookie, or an `Authorization: Bearer` device",
        "token. Exceptions: `POST /auth/login`, `GET /health`, and `POST /internal/turn-end` from loopback without",
        "`X-Forwarded-For`. A missing or revoked credential gets `401`. See [security](../security.md#login-and-the-public-entry).",
        "Request and response schemas are in [openapi.json](openapi.json).",
        "",
        "**Callers** is who calls the route in this repo: `web` (web/src), `ios` (ios/Sources),",
        "`turn_end hook` (scripts/), `operator` (manual curl). *none* marks a route nothing calls.",
    ]
    order = []
    for route in data["routes"]:
        if route["node"] not in order:
            order.append(route["node"])
    for node_id in order:
        node = nodes[node_id]
        lines += ["", f"## {node['t']}", "", f"Defined in `{node['s']}`.", "",
                  "| Method | Path | Handler | Callers |", "|---|---|---|---|"]
        for route in data["routes"]:
            if route["node"] != node_id:
                continue
            path = route["path"].removeprefix("/api/v2")
            callers = ", ".join(route["callers"]) or "*none*"
            handler = handlers.get((route["method"], route["path"]), "?")
            lines.append(f"| {route['method']} | `{path}` | {handler} | {callers} |")
    lines += ["", GATEWAY_WS_SECTION.strip("\n")]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(), encoding="utf-8")
    REFERENCE.write_text(render_reference(), encoding="utf-8")
    for path in (OUT, REFERENCE):
        print(f"wrote {path.relative_to(ROOT)}")
