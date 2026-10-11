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


def api_json(base, path, method="GET"):
    request = urllib.request.Request(
        base.rstrip("/") + path,
        data=b"" if method == "POST" else None,
        headers={"Accept": "application/json"},
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            status = response.status
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise ContractFailure(f"HTTP {exc.code} for {path}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ContractFailure(f"request failed for {path}: {exc}") from None
    require(status == 200, f"HTTP {status} for {path}")
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ContractFailure(f"invalid JSON for {path}: {exc}") from None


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


def receive_ws_json(sock, stream):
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


def check_gateway(token):
    sock = socket.create_connection(("127.0.0.1", 7643), timeout=TIMEOUT)
    sock.settimeout(TIMEOUT)
    stream = sock.makefile("rb")
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    request = (
        "GET /ws HTTP/1.1\r\n"
        "Host: 127.0.0.1:7643\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        f"Authorization: Bearer {token}\r\n\r\n"
    )
    try:
        sock.sendall(request.encode("ascii"))
        status = stream.readline().decode("ascii", "replace").strip()
        headers = {}
        while True:
            line = stream.readline()
            if line in (b"\r\n", b"\n", b""):
                break
            name, separator, value = line.decode("ascii", "replace").partition(":")
            if separator:
                headers[name.lower()] = value.strip()
        expected_accept = base64.b64encode(
            hashlib.sha1((key + WS_GUID).encode("ascii")).digest()
        ).decode("ascii")
        require(status.startswith("HTTP/1.1 101 "), f"WebSocket handshake failed: {status}")
        require(headers.get("sec-websocket-accept") == expected_accept, "invalid WebSocket accept header")

        subscribe = {
            "type": "subscribe",
            "id": 1,
            "working_dir": "/home/ubuntu",
            "crash_on_disconnect": False,
        }
        send_ws_frame(sock, 0x1, json.dumps(subscribe, separators=(",", ":")).encode("utf-8"))
        await_done(sock, stream, 1)
        send_ws_frame(sock, 0x1, b'{"type":"prepare_disconnect","id":2}')
        await_done(sock, stream, 2)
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


def run_check(name, action, failures):
    try:
        action()
        print(f"PASS  {name}")
    except Exception as exc:
        failures.append(name)
        print(f"FAIL  {name}: {exc}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", help="API base URL (default: 127.0.0.1:8080, then :8081)")
    args = parser.parse_args()
    failures = []
    try:
        base, _ = pick_api_base(args.api)
    except ContractFailure as exc:
        print(f"FAIL  API discovery: {exc}")
        return 1

    gateway_payload = {}

    def check_gateway_token():
        payload = api_json(base, "/api/v2/gateway-token", method="POST")
        require(isinstance(payload.get("token"), str) and bool(payload["token"]), "missing gateway bearer token")
        require(isinstance(payload.get("gateway_ws"), str) and bool(payload["gateway_ws"]), "missing gateway WebSocket URL")
        gateway_payload.update(payload)

    run_check("POST /api/v2/gateway-token", check_gateway_token, failures)

    def check_usage():
        value = api_json(base, "/api/v2/usage")
        require(isinstance(value.get("providers"), list), "usage providers is not a list")

    run_check("GET /api/v2/usage", check_usage, failures)

    def check_tokens():
        value = api_json(base, "/api/v2/tokens")
        totals = value.get("totals")
        require(isinstance(totals, dict), "token totals is missing")
        for key in ("input", "output", "cache_read"):
            require(key in totals, f"token totals is missing {key}")
        series = value.get("series")
        require(isinstance(series, list), "token series is missing or not a list")
        if series:
            for key in ("input", "output", "cache_read"):
                require(key in series[0], f"token series point is missing {key}")

    run_check("GET /api/v2/tokens (input/output/cache_read/series)", check_tokens, failures)

    def check_sessions():
        value = api_json(base, "/api/v2/sessions")
        require(isinstance(value.get("sessions"), list), "sessions is missing or not a list")

    run_check("GET /api/v2/sessions", check_sessions, failures)

    def check_models():
        value = api_json(base, "/api/v2/models")
        require(isinstance(value.get("models"), list), "models is missing or not a list")

    run_check("GET /api/v2/models", check_models, failures)

    def check_brain_pages():
        value = api_json(base, "/api/v2/brain/pages")
        require(isinstance(value, list), "brain pages response is not a list")

    run_check("GET /api/v2/brain/pages", check_brain_pages, failures)

    def check_brain_search():
        value = api_json(base, "/api/v2/brain/search?q=" + urllib.parse.quote("jcode"))
        require(isinstance(value, list), "brain search response is not a list")

    run_check("GET /api/v2/brain/search?q=jcode", check_brain_search, failures)

    def check_graph():
        value = api_json(base, "/api/v2/graphs/jcode-cloud")
        require(isinstance(value, dict), "jcode-cloud graph is not a JSON object")
        require("nodes" in value and "links" in value, "graph is missing nodes or links")

    run_check("GET /api/v2/graphs/jcode-cloud", check_graph, failures)
    run_check("Swift source balance, required app types, and ui_lint.py --min 95", check_swift_sources, failures)

    if gateway_payload.get("token"):
        run_check(
            "Gateway WebSocket handshake + subscribe + graceful disconnect",
            lambda: check_gateway(gateway_payload["token"]),
            failures,
        )
    else:
        failures.append("Gateway WebSocket handshake + subscribe")
        print("FAIL  Gateway WebSocket handshake + subscribe: skipped because token request failed")

    print(f"\npassed: {11 - len(failures)}  failed: {len(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
