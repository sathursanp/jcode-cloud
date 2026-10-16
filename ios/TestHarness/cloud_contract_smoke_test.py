#!/usr/bin/env python3
"""Check the live Jcode Cloud API and authenticated gateway using only stdlib."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 8
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class ContractFailure(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise ContractFailure(message)


def api_request(base, path, method="GET", body=None, token=None):
    """Returns (status, parsed JSON or None). Does not raise on HTTP errors."""
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif method == "POST":
        data = b""
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(base.rstrip("/") + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ContractFailure(f"request failed for {path}: {exc}") from None
    try:
        parsed = json.loads(raw.decode("utf-8")) if raw else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        parsed = None
    return status, parsed


def api_json(base, path, method="GET", body=None, token=None):
    status, parsed = api_request(base, path, method=method, body=body, token=token)
    require(status == 200, f"HTTP {status} for {path}")
    require(parsed is not None, f"invalid JSON for {path}")
    return parsed


def recv_exact(stream, count):
    data = bytearray()
    while len(data) < count:
        chunk = stream.read(count - len(data))
        if not chunk:
            raise ContractFailure("gateway closed the WebSocket")
        data.extend(chunk)
    return bytes(data)


def send_ws_frame(sock, opcode, payload):
    mask = os.urandom(4)
    length = len(payload)
    if length < 126:
        header = bytes((0x80 | opcode, 0x80 | length))
    elif length < 65536:
        header = bytes((0x80 | opcode, 0x80 | 126)) + struct.pack(">H", length)
    else:
        header = bytes((0x80 | opcode, 0x80 | 127)) + struct.pack(">Q", length)
    masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    sock.sendall(header + mask + masked)


def receive_ws_frame(stream, sock):
    """Returns (opcode, payload), answering pings along the way."""
    while True:
        first, second = recv_exact(stream, 2)
        opcode = first & 0x0F
        length = second & 0x7F
        if length == 126:
            length = struct.unpack(">H", recv_exact(stream, 2))[0]
        elif length == 127:
            length = struct.unpack(">Q", recv_exact(stream, 8))[0]
        mask = recv_exact(stream, 4) if second & 0x80 else b""
        payload = recv_exact(stream, length) if length else b""
        if mask:
            payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        if opcode == 0x9:
            send_ws_frame(sock, 0xA, payload)
            continue
        return opcode, payload


def receive_ws_json(sock, stream):
    while True:
        opcode, payload = receive_ws_frame(stream, sock)
        if opcode == 0x8:
            raise ContractFailure("gateway closed the WebSocket before acknowledging subscribe")
        if opcode not in (0x1, 0x0):
            continue
        try:
            return json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ContractFailure(f"gateway sent invalid JSON: {exc}") from None


def await_done(sock, stream, request_id):
    for _ in range(80):
        event = receive_ws_json(sock, stream)
        if event.get("type") == "error" and event.get("id") == request_id:
            raise ContractFailure("gateway rejected the subscribe/disconnect request")
        if event.get("type") == "done" and event.get("id") == request_id:
            return
    raise ContractFailure("gateway did not acknowledge the request")


def swift_delimiter_error(source):
    pairs = {"}": "{", ")": "(", "]": "["}
    stack = []
    index = 0
    state = "code"
    block_depth = 0
    string_delimiter = ""
    while index < len(source):
        if state == "line_comment":
            if source[index] == "\n":
                state = "code"
            index += 1
            continue
        if state == "block_comment":
            if source.startswith("/*", index):
                block_depth += 1
                index += 2
            elif source.startswith("*/", index):
                block_depth -= 1
                index += 2
                if block_depth == 0:
                    state = "code"
            else:
                index += 1
            continue
        if state == "string":
            if source[index] == "\\":
                index += 2
            elif source.startswith(string_delimiter, index):
                index += len(string_delimiter)
                state = "code"
            else:
                index += 1
            continue

        if source.startswith("//", index):
            state = "line_comment"
            index += 2
        elif source.startswith("/*", index):
            state = "block_comment"
            block_depth = 1
            index += 2
        elif source.startswith('"""', index):
            state = "string"
            string_delimiter = '"""'
            index += 3
        elif source[index] == '"':
            state = "string"
            string_delimiter = '"'
            index += 1
        elif source[index] in "({[":
            stack.append((source[index], index))
            index += 1
        elif source[index] in pairs:
            if not stack or stack[-1][0] != pairs[source[index]]:
                return f"unmatched {source[index]} at offset {index}"
            stack.pop()
            index += 1
        else:
            index += 1
    if state in ("block_comment", "string"):
        return f"unterminated {state.replace('_', ' ')}"
    if stack:
        delimiter, offset = stack[-1]
        return f"unclosed {delimiter} at offset {offset}"
    return None


def check_swift_sources():
    ios_root = Path(__file__).resolve().parent.parent
    source_roots = [ios_root / "Sources" / name for name in ("JCodeKit", "JCodeMobile")]
    swift_files = [path for root in source_roots for path in sorted(root.rglob("*.swift"))]
    require(bool(swift_files), "no Swift source files found")
    contents = []
    for path in swift_files:
        source = path.read_text(encoding="utf-8")
        error = swift_delimiter_error(source)
        require(error is None, f"{path.relative_to(ios_root)}: {error}")
        contents.append(source)

    combined = "\n".join(contents)
    required_types = (
        "CloudAPIClient",
        "DashboardView",
        "ChatView",
        "BrainView",
        "GraphsView",
        "SwarmInspectorSheet",
        "ModelEffortPickerSheet",
        "PlanCardView",
    )
    for name in required_types:
        require(
            re.search(r"\b(?:struct|class|enum|actor|protocol|typealias)\s+" + name + r"\b", combined) is not None,
            f"required Swift type is missing: {name}",
        )

    lint = subprocess.run(
        [sys.executable, str(ios_root / "TestHarness" / "ui_lint.py"), "--min", "95"],
        capture_output=True,
        text=True,
        check=False,
    )
    require(lint.returncode == 0, "ui_lint.py --min 95 failed: " + (lint.stdout + lint.stderr).strip())


def open_api_websocket(base, token):
    """Opens the API gateway WebSocket. Returns (sock, stream, status_line, headers)."""
    parts = urllib.parse.urlsplit(base)
    secure = parts.scheme == "https"
    host = parts.hostname or "127.0.0.1"
    port = parts.port or (443 if secure else 80)
    sock = socket.create_connection((host, port), timeout=TIMEOUT)
    if secure:
        import ssl
        sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
    sock.settimeout(TIMEOUT)
    stream = sock.makefile("rb")
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    host_header = host if port in (80, 443) else f"{host}:{port}"
    lines = [
        "GET /api/v2/gateway/ws HTTP/1.1",
        f"Host: {host_header}",
        "Upgrade: websocket",
        "Connection: Upgrade",
        f"Sec-WebSocket-Key: {key}",
        "Sec-WebSocket-Version: 13",
    ]
    if token:
        lines.append(f"Authorization: Bearer {token}")
    sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("ascii"))
    status = stream.readline().decode("ascii", "replace").strip()
    headers = {}
    while True:
        line = stream.readline()
        if line in (b"\r\n", b"\n", b""):
            break
        name, separator, value = line.decode("ascii", "replace").partition(":")
        if separator:
            headers[name.lower()] = value.strip()
    return sock, stream, status, headers, key


def check_gateway(base, token):
    sock, stream, status, headers, key = open_api_websocket(base, token)
    try:
        expected_accept = base64.b64encode(
            hashlib.sha1((key + WS_GUID).encode("ascii")).digest()
        ).decode("ascii")
        require(status.startswith("HTTP/1.1 101 "), f"WebSocket handshake failed: {status}")
        require(headers.get("sec-websocket-accept") == expected_accept, "invalid WebSocket accept header")

        subscribe = {
            "type": "subscribe",
            "id": 1,
            "working_dir": "/home/ubuntu",
        }
        send_ws_frame(sock, 0x1, json.dumps(subscribe, separators=(",", ":")).encode("utf-8"))
        await_done(sock, stream, 1)
        send_ws_frame(sock, 0x1, b'{"type":"prepare_disconnect","id":2}')
        await_done(sock, stream, 2)
    finally:
        stream.close()
        sock.close()


def check_gateway_rejects_anonymous(base):
    """Without a bearer token the upgrade is refused with 401 (or closed with 4401)."""
    sock, stream, status, _headers, _key = open_api_websocket(base, None)
    try:
        if status.startswith("HTTP/1.1 401 "):
            return
        require(status.startswith("HTTP/1.1 101 "), f"unexpected handshake status: {status}")
        opcode, payload = receive_ws_frame(stream, sock)
        require(opcode == 0x8 and len(payload) >= 2, "anonymous WebSocket was not closed")
        code = struct.unpack(">H", payload[:2])[0]
        require(code == 4401, f"anonymous WebSocket closed with {code}, expected 4401")
    finally:
        stream.close()
        sock.close()


def pick_api_base(explicit):
    configured = explicit or os.environ.get("JCODE_API_URL")
    candidates = [configured] if configured else ["http://127.0.0.1:8080", "http://127.0.0.1:8081"]
    failures = []
    for base in candidates:
        try:
            health = api_json(base, "/api/v2/health")
            require(health.get("status") == "live", "health status is not live")
            print(f"PASS  GET {base.rstrip('/')}/api/v2/health")
            return base.rstrip("/"), health
        except Exception as exc:
            failures.append(f"{base}: {exc}")
    raise ContractFailure("no healthy API found: " + "; ".join(failures))


def run_check(name, action, failures, results):
    results.append(name)
    try:
        action()
        print(f"PASS  {name}")
    except Exception as exc:
        failures.append(name)
        print(f"FAIL  {name}: {exc}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", help="API base URL (default: 127.0.0.1:8080, then :8081)")
    parser.add_argument(
        "--username",
        default=os.environ.get("JCODE_API_USERNAME"),
        help="login username (default: $JCODE_API_USERNAME)",
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("JCODE_API_PASSWORD"),
        help="login password (default: $JCODE_API_PASSWORD)",
    )
    args = parser.parse_args()
    failures = []
    results = []
    try:
        base, _ = pick_api_base(args.api)
    except ContractFailure as exc:
        print(f"FAIL  API discovery: {exc}")
        return 1

    auth = {}

    def authed(path):
        return api_json(base, path, token=auth.get("token"))

    def check_login():
        require(args.username and args.password, "set --username/--password or JCODE_API_USERNAME/JCODE_API_PASSWORD")
        status, _ = api_request(base, "/api/v2/auth/login", method="POST", body={
            "username": args.username, "password": args.password + "-wrong", "client": "device", "device_name": "contract-test",
        })
        require(status == 401, f"wrong password returned {status}, expected 401")
        status, payload = api_request(base, "/api/v2/auth/login", method="POST", body={
            "username": args.username, "password": args.password, "client": "device", "device_name": "contract-test",
        })
        require(status == 200, f"login returned {status}, expected 200")
        require(isinstance(payload, dict) and isinstance(payload.get("token"), str) and payload["token"], "login returned no token")
        auth["token"] = payload["token"]

    run_check("POST /api/v2/auth/login (wrong password 401, then device token)", check_login, failures, results)

    def check_me():
        value = authed("/api/v2/auth/me")
        require(isinstance(value.get("username"), str), "me has no username")
        usage = value.get("usage") or {}
        for period in ("day", "month"):
            require(isinstance(usage.get(period), dict), f"usage.{period} is missing")
            for key in ("input", "output", "total"):
                require(isinstance(usage[period].get(key), int), f"usage.{period}.{key} is not an integer")
        caps = value.get("caps")
        require(isinstance(caps, dict) and "daily_tokens" in caps and "monthly_tokens" in caps, "caps are missing")

    run_check("GET /api/v2/auth/me (bearer)", check_me, failures, results)

    def check_requires_auth():
        status, _ = api_request(base, "/api/v2/usage")
        require(status == 401, f"usage without a token returned {status}, expected 401")
        status, _ = api_request(base, "/api/v2/usage", token="not-a-real-token")
        require(status == 401, f"usage with a bogus token returned {status}, expected 401")

    run_check("Every /api/v2 route refuses requests without a valid bearer", check_requires_auth, failures, results)

    def check_gateway_token_removed():
        status, _ = api_request(base, "/api/v2/gateway-token", method="POST", token=auth.get("token"))
        require(status == 404, f"/api/v2/gateway-token returned {status}, expected 404")

    run_check("POST /api/v2/gateway-token is removed (404)", check_gateway_token_removed, failures, results)

    def check_focus():
        value = authed("/api/v2/gateway/focus")
        require("session_id" in value, "focus response has no session_id")
        require(value["session_id"] is None or isinstance(value["session_id"], str), "focus session_id is not a string or null")

    run_check("GET /api/v2/gateway/focus (bearer)", check_focus, failures, results)

    def check_usage():
        value = authed("/api/v2/usage")
        require(isinstance(value.get("providers"), list), "usage providers is not a list")

    run_check("GET /api/v2/usage", check_usage, failures, results)

    def check_tokens():
        value = authed("/api/v2/tokens")
        totals = value.get("totals")
        require(isinstance(totals, dict), "token totals is missing")
        for key in ("input", "output", "cache_read"):
            require(key in totals, f"token totals is missing {key}")
        series = value.get("series")
        require(isinstance(series, list), "token series is missing or not a list")
        if series:
            for key in ("input", "output", "cache_read"):
                require(key in series[0], f"token series point is missing {key}")

    run_check("GET /api/v2/tokens (input/output/cache_read/series)", check_tokens, failures, results)

    def check_sessions():
        value = authed("/api/v2/sessions")
        require(isinstance(value.get("sessions"), list), "sessions is missing or not a list")

    run_check("GET /api/v2/sessions", check_sessions, failures, results)

    def check_models():
        value = authed("/api/v2/models")
        require(isinstance(value.get("models"), list), "models is missing or not a list")

    run_check("GET /api/v2/models", check_models, failures, results)

    def check_brain_pages():
        value = authed("/api/v2/brain/pages")
        require(isinstance(value, list), "brain pages response is not a list")

    run_check("GET /api/v2/brain/pages", check_brain_pages, failures, results)

    def check_brain_search():
        value = authed("/api/v2/brain/search?q=" + urllib.parse.quote("jcode"))
        require(isinstance(value, list), "brain search response is not a list")

    run_check("GET /api/v2/brain/search?q=jcode", check_brain_search, failures, results)

    def check_graph():
        value = authed("/api/v2/graphs/jcode-cloud")
        require(isinstance(value, dict), "jcode-cloud graph is not a JSON object")
        require("nodes" in value and "links" in value, "graph is missing nodes or links")

    run_check("GET /api/v2/graphs/jcode-cloud", check_graph, failures, results)
    run_check("Swift source balance, required app types, and ui_lint.py --min 95", check_swift_sources, failures, results)

    def check_gateway_ws():
        require(auth.get("token"), "skipped: login did not return a token")
        check_gateway(base, auth["token"])

    run_check("API gateway WebSocket (bearer) handshake + subscribe + graceful disconnect", check_gateway_ws, failures, results)

    def check_gateway_ws_anonymous():
        check_gateway_rejects_anonymous(base)

    run_check("API gateway WebSocket refuses an anonymous upgrade (401 or close 4401)", check_gateway_ws_anonymous, failures, results)

    def check_logout():
        require(auth.get("token"), "skipped: login did not return a token")
        status, _ = api_request(base, "/api/v2/auth/logout", method="POST", token=auth["token"])
        require(status == 200, f"logout returned {status}, expected 200")
        status, _ = api_request(base, "/api/v2/auth/me", token=auth["token"])
        require(status == 401, f"revoked token returned {status} on /auth/me, expected 401")

    run_check("POST /api/v2/auth/logout revokes the token", check_logout, failures, results)

    print(f"\npassed: {len(results) - len(failures)}  failed: {len(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
