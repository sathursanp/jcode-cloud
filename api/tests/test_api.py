from __future__ import annotations

import base64
import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from api import gateway_token, graphs, sessions, tokens, usage
from api.main import create_app
from api.models import SessionActionRequest


FIXTURES = Path(__file__).parent / "fixtures"


def test_health_is_typed_json():
    client = TestClient(create_app())
    health = client.get("/api/v2/health")
    assert health.status_code == 200
    assert set((body := health.json())) >= {"status", "version", "uptime_secs", "commit"}
    assert body["status"] == "live"



def test_usage_and_tokens_have_structural_parity_with_captured_fixtures(monkeypatch):
    old_usage = json.loads((FIXTURES / "usage.json").read_text(encoding="utf-8"))
    old_tokens = json.loads((FIXTURES / "tokens.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(usage, "get_usage", lambda force=False: usage.usage_from_legacy(old_usage))
    monkeypatch.setattr(tokens, "get_tokens", lambda refresh=False: tokens.legacy_to_v2(old_tokens))
    client = TestClient(create_app())

    usage_body = client.get("/api/v2/usage").json()
    assert {item["id"] for item in usage_body["providers"]} == {"chatgpt", "deepseek", "claude"}
    old_by_name = {item["provider_name"]: item for item in old_usage["providers"]}
    for provider in usage_body["providers"]:
        if provider["id"] == "claude":
            assert provider["missing"] is True
            assert provider["windows"] == []
            continue
        old = next(value for name, value in old_by_name.items() if provider["name"].lower().replace(".", "") in name.lower().replace(".", ""))
        assert provider["provider_name"] == old["provider_name"]
        assert provider["extra_info"] == old["extra_info"]
        assert len(provider["windows"]) == len(old["limits"])

    tokens_body = client.get("/api/v2/tokens").json()
    assert set(tokens_body) >= {"totals", "series", "fetched_at"}
    assert tokens_body["totals"]["input"] == old_tokens["totals"]["lifetime"]["input"]
    assert tokens_body["series"][0]["day"] == old_tokens["days"][0]["date"]


def test_gateway_graph_and_sessions_routes(monkeypatch, tmp_path):
    token_file = tmp_path / "token"
    focused_file = tmp_path / "focused"
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    token_file.write_text("secret-token\n", encoding="utf-8")
    focused_id = "session_focus_1700000000000_ab"
    (session_dir / f"{focused_id}.json").write_text('{"status":"Active"}', encoding="utf-8")
    focused_file.write_text(focused_id, encoding="utf-8")
    monkeypatch.setattr(gateway_token, "TOKEN_FILE", str(token_file))
    monkeypatch.setattr(gateway_token, "FOCUSED_SESSION_FILE", str(focused_file))
    monkeypatch.setattr(gateway_token, "GATEWAY_WS", "ws://gateway.test:7643/ws")
    monkeypatch.setattr(gateway_token, "_focused_attachable_session", lambda focused, sessions_dir=None: sessions._focused_attachable_session(focused, str(session_dir)))

    graph_dir = tmp_path / "graphs"
    graph_dir.mkdir()
    (graph_dir / "jcode.json").write_text('{"nodes":[],"links":[]}', encoding="utf-8")
    (graph_dir / "telemetry.json").write_text('{"nodes":[1],"links":[]}', encoding="utf-8")
    (graph_dir / "telemetry.json.sha256").write_text("checksum  telemetry.json\n", encoding="utf-8")
    monkeypatch.setattr(graphs, "GRAPHS_DIR", str(graph_dir))
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "SESSIONS_DB", str(tmp_path / "missing.sqlite3"))
    monkeypatch.setattr(sessions, "ACTIVE_PIDS_DIR", str(tmp_path / "active"))
    monkeypatch.setattr(sessions, "INTERNAL_PIDS_DIR", str(tmp_path / "internal"))

    client = TestClient(create_app())
    gateway = client.post("/api/v2/gateway-token")
    assert gateway.status_code == 200
    assert gateway.json() == {
        "token": "secret-token",
        "session_id": focused_id,
        "gateway_ws": "ws://gateway.test:7643/ws",
    }
    graph = client.get("/api/v2/graphs/jcode")
    assert graph.status_code == 200
    assert graph.json() == {"nodes": [], "links": []}
    assert graph.headers["cache-control"] == graphs.CACHE_CONTROL
    assert graph.headers["content-length"] == str((graph_dir / "jcode.json").stat().st_size)
    discovered = client.get("/api/v2/graphs/telemetry")
    assert discovered.status_code == 200
    assert discovered.json() == {"nodes": [1], "links": []}
    assert graphs.graph_names() == {"jcode", "telemetry"}
    assert client.get("/api/v2/graphs/unknown").status_code == 404
    assert client.get("/api/v2/sessions?limit=1").status_code == 200


@pytest.mark.parametrize("focused_status", ["missing", "Closed"])
def test_gateway_token_falls_back_to_latest_session(monkeypatch, tmp_path, focused_status):
    token_file = tmp_path / "token"
    focused_file = tmp_path / "focused"
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    token_file.write_text("secret-token\n", encoding="utf-8")
    focused_id = "session_closed_1700000001000_cd"
    latest_id = "session_latest_1700000002000_ab"

    def write_snapshot(session_id, status, updated_at):
        snapshot = {
            "id": session_id,
            "parent_id": None,
            "title": session_id,
            "created_at": "2026-09-26T00:00:00Z",
            "updated_at": updated_at,
            "messages": [],
            "provider_key": "openai",
            "model": "test-model",
            "reasoning_effort": "",
            "working_dir": "/tmp/project",
            "short_name": session_id,
            "status": status,
            "last_active_at": updated_at,
            "is_debug": False,
            "saved": False,
        }
        (session_dir / f"{session_id}.json").write_text(json.dumps(snapshot), encoding="utf-8")

    if focused_status != "missing":
        write_snapshot(focused_id, focused_status, "2026-09-26T00:00:00Z")
        focused_file.write_text(focused_id, encoding="utf-8")
    write_snapshot(latest_id, "Active", "2026-09-27T00:00:00Z")

    monkeypatch.setattr(sessions, "SESSIONS_DB", str(tmp_path / "missing.sqlite3"))
    monkeypatch.setattr(sessions, "ACTIVE_PIDS_DIR", str(tmp_path / "active"))
    monkeypatch.setattr(sessions, "INTERNAL_PIDS_DIR", str(tmp_path / "internal"))
    monkeypatch.setattr(sessions, "_scan_session_processes", lambda _items, **_kwargs: None)

    result = gateway_token.read_gateway_token(
        token_file=str(token_file),
        focused_session_file=str(focused_file),
        sessions_dir=str(session_dir),
    )

    assert result["session_id"] == latest_id


def test_session_detail_validates_ids_and_reports_missing_files(monkeypatch, tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    client = TestClient(create_app())

    invalid = client.get("/api/v2/sessions/not-a-session")
    missing = client.get("/api/v2/sessions/session_missing")

    assert invalid.status_code == 400
    assert invalid.json() == {"detail": "Invalid session id"}
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Session not found"}


def test_session_detail_route_returns_typed_transcript_fields(monkeypatch, tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_detail_1700000000000_ab"
    (session_dir / f"{session_id}.json").write_text(
        json.dumps(
            {
                "title": "Detail",
                "working_dir": "/tmp/project",
                "status": "Active",
                "provider_key": "openai-oauth",
                "model": "gpt-6-luna",
                "parent_id": "session_parent",
                "reasoning_effort": "high",
                "messages": [
                    {
                        "id": "u1",
                        "role": "assistant",
                        "content": [{"type": "text", "text": "hello"}],
                        "token_usage": {"input_tokens": 123, "output_tokens": 7},
                    },
                    {
                        "id": "u2",
                        "role": "user",
                        "content": "🐝 **Swarm await finished**\n\nAll members done...",
                        "display_role": "background_task",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "ACTIVE_PIDS_DIR", str(tmp_path / "active"))

    response = TestClient(create_app()).get(f"/api/v2/sessions/{session_id}")
    body = response.json()

    assert response.status_code == 200
    assert body["session"]["id"] == session_id
    assert body["session"]["parent_id"] == "session_parent"
    assert body["session"]["reasoning_effort"] == "high"
    assert body["messages"][0]["content"] == "hello"
    assert body["messages"][0]["input_tokens"] == 123
    assert body["messages"][1]["display_role"] == "background_task"
    assert body["messages"][1]["is_machine"] is True
    assert body["token_totals"] == {"input": 123, "output": 7}


def test_models_route_merges_configured_models_and_available_cli_routes(monkeypatch, tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        '''default_model = "openai-oauth:gpt-6-luna"
model_picker_providers = ["zai", "openai-oauth"]
[agents]
swarm_effort = "high"
[providers.zai]
[[providers.zai.models]]
id = "glm-5.3"
[providers.openai-oauth]
[[providers.openai-oauth.models]]
id = "gpt-6-luna"
context_window = 1000000
''',
        encoding="utf-8",
    )
    monkeypatch.setattr(sessions, "CONFIG_PATH", str(config_path))
    monkeypatch.setattr(sessions, "_models_cache", {"expires": 0, "payload": None})

    class Result:
        returncode = 0
        stdout = json.dumps(
            {
                "routes": [
                    {"provider": "OpenAI", "model": "gpt-6-luna", "available": True},
                    {"provider": "Z.AI", "model": "glm-5.3", "available": True},
                    {"provider": "Anthropic", "model": "claude-opus-5", "available": True},
                ]
            }
        )
        stderr = ""

    monkeypatch.setattr(sessions.subprocess, "run", lambda *args, **kwargs: Result())

    response = TestClient(create_app()).get("/api/v2/models")
    body = response.json()

    assert response.status_code == 200
    assert body["selected_model"] == "openai-oauth:gpt-6-luna"
    assert body["default_effort"] == "high"
    assert [item["id"] for item in body["models"][:1]] == ["openai-oauth:gpt-6-luna"]
    assert {item["id"] for item in body["models"]} >= {
        "openai-oauth:gpt-6-luna",
        "zai:glm-5.3",
    }
    assert all(item["provider"].lower() != "anthropic" for item in body["models"])
    options = {item["id"]: item for item in body["models"]}
    assert options["openai-oauth:gpt-6-luna"]["context_window"] == 1000000
    assert options["zai:glm-5.3"].get("context_window") is None


def test_session_action_request_accepts_bounded_jpeg_attachments():
    request = SessionActionRequest.model_validate(
        {
            "action": "message",
            "content": "Describe this",
            "images": [{"mime_type": "image/jpeg", "data_base64": "/9j/"}],
        }
    )

    assert request.images[0].mime_type == "image/jpeg"
    assert request.model_dump()["images"] == [
        {"mime_type": "image/jpeg", "data_base64": "/9j/"}
    ]


@pytest.mark.parametrize(
    "image",
    [
        {"mime_type": "image/jpeg", "data_base64": "not-base64"},
        {"mime_type": "image/jpeg", "data_base64": "iVBORw0KGgo="},
        {"mime_type": "text/plain", "data_base64": "aGVsbG8="},
    ],
)
def test_session_action_request_rejects_invalid_image_payloads(image):
    with pytest.raises(ValueError):
        SessionActionRequest.model_validate(
            {"action": "message", "content": "Inspect", "images": [image]}
        )


def test_session_action_request_rejects_per_image_and_aggregate_limits():
    oversized = b"\xff\xd8\xff" + b"x" * (4 * 1024 * 1024)
    with pytest.raises(ValueError):
        SessionActionRequest.model_validate(
            {
                "action": "message",
                "images": [
                    {"mime_type": "image/jpeg", "data_base64": base64.b64encode(oversized).decode()}
                ],
            }
        )

    one = (12 * 1024 * 1024) // 4 + 1
    payload = base64.b64encode(b"\xff\xd8\xff" + b"x" * (one - 3)).decode()
    with pytest.raises(ValueError):
        SessionActionRequest.model_validate(
            {
                "action": "message",
                "images": [{"mime_type": "image/jpeg", "data_base64": payload}] * 4,
            }
        )


def test_session_action_request_rejects_more_than_eight_images():
    image = {"mime_type": "image/jpeg", "data_base64": "/9j/"}
    with pytest.raises(ValueError):
        SessionActionRequest.model_validate(
            {"action": "message", "images": [image] * 9}
        )


def test_session_action_route_returns_422_for_invalid_media(monkeypatch):
    monkeypatch.setattr(
        sessions,
        "perform_session_action",
        lambda *args, **kwargs: pytest.fail("invalid payload reached session dispatch"),
    )

    response = TestClient(create_app()).post(
        "/api/v2/sessions/session_media/messages",
        json={
            "action": "message",
            "content": "Look",
            "images": [{"mime_type": "image/jpeg", "data_base64": "broken"}],
        },
    )

    assert response.status_code == 422


def test_models_route_uses_provider_config_and_human_labels(monkeypatch, tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        '''default_model = "anthropic:claude-opus-4-6"
model_picker_providers = ["anthropic"]
[provider]
default_model = "openai-oauth:gpt-6-luna"
model_picker_providers = ["zai", "openai-oauth", "antigravity-cliproxy"]
[providers.zai]
name = "Z.AI"
[[providers.zai.models]]
id = "glm-5.3"
[providers.openai-oauth]
name = "OpenAI"
[[providers.openai-oauth.models]]
id = "gpt-6-luna"
[providers.antigravity-cliproxy]
name = "Antigravity Cliproxy"
''',
        encoding="utf-8",
    )
    monkeypatch.setattr(sessions, "CONFIG_PATH", str(config_path))
    monkeypatch.setattr(sessions, "_models_cache", {"expires": 0, "payload": None})

    class Result:
        returncode = 0
        stdout = json.dumps(
            {
                "routes": [
                    {"provider": "OpenAI", "model": "gpt-6-luna", "available": False},
                    {"provider": "OpenAI", "model": "gpt-5.5", "available": False},
                    {"provider": "Z.AI", "model": "glm-5.3", "available": True},
                    {"provider": "Anthropic", "model": "claude-opus-4-6", "available": True},
                    {"provider": "Antigravity Cliproxy", "model": "chat_123_test", "available": True},
                    {"provider": "Antigravity Cliproxy", "model": "tab_internal", "available": True},
                    {"provider": "Antigravity Cliproxy", "model": "gemini-3.8-flash-high", "available": True},
                ]
            }
        )
        stderr = ""

    monkeypatch.setattr(sessions.subprocess, "run", lambda *args, **kwargs: Result())

    response = TestClient(create_app()).get("/api/v2/models")
    body = response.json()
    options = {item["id"]: item for item in body["models"]}

    assert response.status_code == 200
    assert body["selected_model"] == "openai-oauth:gpt-6-luna"
    assert options["openai-oauth:gpt-6-luna"]["available"] is False
    assert options["openai-oauth:gpt-6-luna"]["provider_label"] == "OpenAI"
    assert options["openai-oauth:gpt-6-luna"]["label"] == "GPT-6 Luna"
    assert options["zai:glm-5.3"]["provider_label"] == "Z.AI"
    assert options["zai:glm-5.3"]["label"] == "GLM 5.3"
    assert (
        options["antigravity-cliproxy:gemini-3.8-flash-high"]["label"]
        == "Gemini 3.8 Flash (High)"
    )
    assert "openai-oauth:gpt-5.5" not in options
    assert not any(item["model"].startswith(("chat_", "tab_")) for item in body["models"])
    assert all(item["provider"].lower() != "anthropic" for item in body["models"])


def test_unavailable_unselected_preferred_model_is_filtered(monkeypatch, tmp_path):
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        '''[provider]
default_model = "zai:glm-5.3"
model_picker_providers = ["openai-oauth", "zai"]
[providers.openai-oauth]
[[providers.openai-oauth.models]]
id = "gpt-6-luna"
[providers.zai]
[[providers.zai.models]]
id = "glm-5.3"
''',
        encoding="utf-8",
    )
    monkeypatch.setattr(sessions, "CONFIG_PATH", str(config_path))
    monkeypatch.setattr(sessions, "_models_cache", {"expires": 0, "payload": None})

    class Result:
        returncode = 0
        stdout = json.dumps(
            {
                "routes": [
                    {"provider": "OpenAI", "model": "gpt-6-luna", "available": False},
                    {"provider": "Z.AI", "model": "glm-5.3", "available": True},
                ]
            }
        )

    monkeypatch.setattr(sessions.subprocess, "run", lambda *args, **kwargs: Result())

    response = TestClient(create_app()).get("/api/v2/models")
    options = {item["id"] for item in response.json()["models"]}

    assert response.status_code == 200
    assert "zai:glm-5.3" in options
    assert "openai-oauth:gpt-6-luna" not in options


def test_create_session_and_action_routes_return_service_results(monkeypatch):
    dispatched = []
    monkeypatch.setattr(
        sessions,
        "create_session",
        lambda working_dir, title=None: {"session_id": "session_new", "working_dir": working_dir},
    )

    def perform_action(session_id, action):
        dispatched.append(action)
        return {
            "ok": True,
            "session_id": session_id,
            "action": action["action"],
            "delivery": "gateway_background",
        }

    monkeypatch.setattr(sessions, "perform_session_action", perform_action)
    client = TestClient(create_app())

    created = client.post("/api/v2/sessions", json={"working_dir": "/tmp/project", "title": "New"})
    action = client.post(
        "/api/v2/sessions/session_new/messages",
        json={
            "action": "message",
            "content": "Hello",
            "images": [{"mime_type": "image/jpeg", "data_base64": "/9j/"}],
        },
    )

    assert created.status_code == 200
    assert created.json() == {"session_id": "session_new", "working_dir": "/tmp/project"}
    assert action.status_code == 200
    assert action.json() == {
        "ok": True,
        "session_id": "session_new",
        "action": "message",
        "delivery": "gateway_background",
        "detail": None,
        "deduplicated": False,
        "client_op_id": None,
        "handoff": None,
    }
    assert dispatched[0]["images"] == [
        {"mime_type": "image/jpeg", "data_base64": "/9j/"}
    ]


def test_session_action_client_op_id_deduplicates_and_conflicts(tmp_path, monkeypatch):
    from types import SimpleNamespace

    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_idempotent_1700000000000_ab"
    (session_dir / f"{session_id}.json").write_text(
        json.dumps({"id": session_id, "working_dir": "/tmp/project", "messages": []}),
        encoding="utf-8",
    )
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))

    class FakeGateway:
        def __init__(self):
            self.sock = SimpleNamespace(settimeout=lambda value: None)
            self.sent = []
            self.events = iter(
                [
                    {"type": "session", "session_id": session_id},
                    {"type": "done", "id": 1},
                    {"type": "history", "id": 1, "activity": {"is_processing": False}},
                    {"type": "done", "id": 2},
                ]
            )

        def send_json(self, value):
            self.sent.append(value)

        def recv_json(self):
            return next(self.events)

        def close(self):
            pass

    gateways = []

    def connect(*args, **kwargs):
        gateway = FakeGateway()
        gateways.append(gateway)
        return gateway

    monkeypatch.setattr(sessions, "_gateway_connect", connect)
    client = TestClient(create_app())
    path = f"/api/v2/sessions/{session_id}/messages"
    first = client.post(path, json={"action": "message", "content": "hello", "client_op_id": "op-1"})
    duplicate = client.post(path, json={"action": "message", "content": "hello", "client_op_id": "op-1"})
    conflict = client.post(path, json={"action": "message", "content": "different", "client_op_id": "op-1"})

    assert first.status_code == duplicate.status_code == 200
    assert first.json()["client_op_id"] == duplicate.json()["client_op_id"] == "op-1"
    assert first.json()["deduplicated"] is False
    assert duplicate.json()["deduplicated"] is True
    assert len(gateways) == 1
    assert [request["type"] for request in gateways[0].sent].count("message") == 1
    assert conflict.status_code == 409
    assert conflict.json() == {"detail": "client_op_id already used with a different payload"}


def test_session_action_request_validates_client_op_id():
    assert SessionActionRequest(action="set_model", model="model", client_op_id="client:op-1")
    with pytest.raises(ValueError):
        SessionActionRequest(action="set_model", model="model", client_op_id="not valid")


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1:8080",
        "localhost",
        "[::1]:8080",
        "jcode-cloud:8080",
        "100.69.126.47:8080",
        "device.tailabc.ts.net:8080",
        "testserver",
    ],
)
def test_host_guard_allows_loopback_and_tailnet_hosts(host):
    response = TestClient(create_app()).get("/api/v2/health", headers={"Host": host})
    assert response.status_code == 200


@pytest.mark.parametrize(
    "origin",
    [
        "http://127.0.0.1:8080",
        "http://jcode-cloud:8080",
        "http://100.69.126.47:8080",
        "https://device.tailabc.ts.net",
    ],
)
def test_origin_guard_allows_loopback_and_tailnet_origins(origin, monkeypatch):
    monkeypatch.setattr(
        gateway_token,
        "read_gateway_token",
        lambda gateway_ws: {"token": "test-token", "gateway_ws": gateway_ws},
    )
    response = TestClient(create_app()).post("/api/v2/gateway-token", headers={"Origin": origin})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"


def test_origin_guard_allows_missing_origin_and_gateway_token_is_not_stored(monkeypatch):
    monkeypatch.setattr(
        gateway_token,
        "read_gateway_token",
        lambda gateway_ws: {"token": "test-token", "gateway_ws": gateway_ws},
    )
    response = TestClient(create_app()).post("/api/v2/gateway-token")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"


def test_request_guard_rejects_external_origin_and_host(monkeypatch):
    monkeypatch.setattr(
        gateway_token,
        "read_gateway_token",
        lambda **kwargs: pytest.fail("disallowed origin reached gateway token handler"),
    )
    client = TestClient(create_app())

    origin = client.post("/api/v2/gateway-token", headers={"Origin": "https://evil.example.com"})
    host = client.get("/api/v2/health", headers={"Host": "evil.example.com"})

    assert origin.status_code == 403
    assert origin.json() == {"detail": "Forbidden origin"}
    assert host.status_code == 403
    assert host.json() == {"detail": "Forbidden host"}


def test_host_guard_rejects_disallowed_x_forwarded_host_behind_proxy():
    response = TestClient(create_app()).get(
        "/api/v2/health",
        headers={"Host": "127.0.0.1:8081", "X-Forwarded-Host": "evil.example"},
    )
    assert response.status_code == 403
    assert response.json() == {"detail": "Forbidden host"}


@pytest.mark.parametrize(
    "forwarded_host",
    [
        "jcode-cloud:8080",
        "100.69.126.47:8080",
        "something.ts.net",
    ],
)
def test_host_guard_allows_allowed_x_forwarded_host_behind_proxy(forwarded_host):
    response = TestClient(create_app()).get(
        "/api/v2/health",
        headers={"Host": "127.0.0.1:8081", "X-Forwarded-Host": forwarded_host},
    )
    assert response.status_code == 200


def test_host_guard_rejects_when_any_x_forwarded_host_entry_is_disallowed():
    response = TestClient(create_app()).get(
        "/api/v2/health",
        headers={"Host": "127.0.0.1:8081", "X-Forwarded-Host": "jcode-cloud:8080, evil.example"},
    )
    assert response.status_code == 403
    assert response.json() == {"detail": "Forbidden host"}


def test_gateway_token_error_keeps_500_and_no_store(monkeypatch):
    monkeypatch.setattr(gateway_token, "read_gateway_token", lambda **kwargs: {"error": "missing"})
    response = TestClient(create_app()).post("/api/v2/gateway-token")
    assert response.status_code == 500
    assert response.headers["cache-control"] == "no-store"


def test_sessions_route_passes_query_limit_and_revision(monkeypatch, tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    deploy_id = "session_deploy_1700000000000_ab"
    (session_dir / f"{deploy_id}.json").write_text(
        json.dumps({"title": "Deploy pipeline", "status": "Active", "messages": []}),
        encoding="utf-8",
    )
    for index in range(12):
        (session_dir / f"session_bulk{index:02d}_1700000{index:04d}_ab.json").write_text(
            json.dumps({"title": f"Bulk {index}", "status": "Active", "messages": []}),
            encoding="utf-8",
        )
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "SESSIONS_DB", str(tmp_path / "missing.sqlite3"))
    monkeypatch.setattr(sessions, "ACTIVE_PIDS_DIR", str(tmp_path / "active"))
    monkeypatch.setattr(sessions, "INTERNAL_PIDS_DIR", str(tmp_path / "internal"))
    client = TestClient(create_app())

    assert len(client.get("/api/v2/sessions").json()["sessions"]) == 10
    assert len(client.get("/api/v2/sessions", params={"limit": 30}).json()["sessions"]) == 13

    filtered = client.get("/api/v2/sessions", params={"query": "deploy"})
    repeat = client.get("/api/v2/sessions", params={"query": "deploy"})
    body = filtered.json()

    assert filtered.status_code == 200
    assert [item["id"] for item in body["sessions"]] == [deploy_id]
    assert body["counts"]["total"] == 1
    assert body["revision"] and body["revision"] == repeat.json()["revision"]


def test_session_meta_route_returns_metadata_without_a_transcript(monkeypatch, tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_meta_1700000000000_ab"
    child_id = "session_metaward_1700000000001_cd"
    (session_dir / f"{session_id}.json").write_text(
        json.dumps(
            {
                "id": session_id,
                "parent_id": None,
                "title": "Meta",
                "working_dir": "/tmp/project",
                "status": "Active",
                "provider_key": "openai-oauth",
                "model": "gpt-6-luna",
                "messages": [
                    {
                        "id": "u1",
                        "role": "assistant",
                        "content": [{"type": "text", "text": "hello"}],
                        "token_usage": {"input_tokens": 123, "output_tokens": 7},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (session_dir / f"{child_id}.json").write_text(
        json.dumps({"id": child_id, "parent_id": session_id, "title": "Child", "messages": []}),
        encoding="utf-8",
    )
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "TODOS_DIR", str(tmp_path / "todos"))
    monkeypatch.setattr(sessions, "ACTIVE_PIDS_DIR", str(tmp_path / "active"))
    client = TestClient(create_app())
    path = f"/api/v2/sessions/{session_id}/meta"

    response = client.get(path)
    body = response.json()

    assert response.status_code == 200
    assert set(body) == {"session", "todos", "swarm_workers", "token_totals", "revision", "fetched_at"}
    assert "messages" not in body
    assert body["session"]["id"] == session_id
    assert body["session"]["title"] == "Meta"
    assert body["token_totals"] == {"input": 123, "output": 7}
    assert [worker["id"] for worker in body["swarm_workers"]] == [child_id]
    assert body["revision"] == client.get(path).json()["revision"]
    assert client.get(f"/api/v2/sessions/{session_id}").status_code == 200
    assert client.get("/api/v2/sessions/session_missing/meta").status_code == 404
    assert client.get("/api/v2/sessions/session_missing/meta").json() == {"detail": "Session not found"}
    assert client.get("/api/v2/sessions/not-a-session/meta").status_code == 400
    assert client.get("/api/v2/sessions/not-a-session/meta").json() == {"detail": "Invalid session id"}


def test_session_messages_route_windows_pages_and_reports_stale_cursor(monkeypatch, tmp_path):
    session_dir = tmp_path / "sessions"
    session_dir.mkdir()
    session_id = "session_window_1700000000000_ab"
    messages = [
        {"id": f"m{index:02d}", "role": "user" if index % 2 == 0 else "assistant", "content": f"message {index}"}
        for index in range(30)
    ]
    (session_dir / f"{session_id}.json").write_text(
        json.dumps({"title": "Window", "status": "Active", "messages": messages}),
        encoding="utf-8",
    )
    monkeypatch.setattr(sessions, "SESSIONS_DIR", str(session_dir))
    monkeypatch.setattr(sessions, "ACTIVE_PIDS_DIR", str(tmp_path / "active"))
    client = TestClient(create_app())
    path = f"/api/v2/sessions/{session_id}/messages"

    newest = client.get(path, params={"limit": 4})
    body = newest.json()

    assert newest.status_code == 200
    assert set(body) >= {"session", "messages", "page", "revision", "token_totals", "fetched_at"}
    assert body["session"]["id"] == session_id
    assert [message["id"] for message in body["messages"]] == ["m26", "m27", "m28", "m29"]
    assert body["token_totals"] == {"input": 0, "output": 0}

    older = client.get(path, params={"limit": 4, "before": body["page"]["next_older"]})
    assert older.status_code == 200
    assert [message["id"] for message in older.json()["messages"]] == ["m22", "m23", "m24", "m25"]

    delta = client.get(path, params={"after": body["page"]["next_newer"]})
    assert delta.status_code == 200
    assert delta.json()["messages"] == []

    assert client.get(path).json()["revision"]
    assert client.get(path).json()["page"]["next_older"]
    assert client.get(f"/api/v2/sessions/{session_id}").status_code == 200
    assert client.get(path, params={"before": "!!!not-a-cursor"}).status_code == 400

    (session_dir / f"{session_id}.json").write_text(
        json.dumps({"status": "Active", "messages": [{"id": "rewritten", "role": "user", "content": "fresh"}]}),
        encoding="utf-8",
    )
    stale = client.get(path, params={"limit": 4, "before": body["page"]["next_older"]})

    assert stale.status_code == 409
    assert stale.json() == {"detail": "cursor_stale", "reset": True}
    assert client.get("/api/v2/sessions/session_missing/messages").status_code == 404
    assert client.get("/api/v2/sessions/not-a-session/messages").status_code == 400


def test_create_app_serves_graph_catalog_and_job_routes(monkeypatch, tmp_path):
    monkeypatch.setattr(graphs, "GRAPHS_DIR", str(tmp_path / "graphs"))
    monkeypatch.setattr(graphs, "JOBS_DIR", tmp_path / "jobs")
    (tmp_path / "graphs").mkdir()
    (tmp_path / "graphs" / "jcode-cloud.json").write_text("{}", encoding="utf-8")
    client = TestClient(create_app())

    catalog = client.get("/api/v2/graphs")
    assert catalog.status_code == 200
    assert catalog.headers["cache-control"] == "no-store"
    projects = {item["name"]: item["available"] for item in catalog.json()["projects"]}
    assert projects["jcode-cloud"] is True
    assert projects["jcode"] is False

    job = client.get("/api/v2/graphs/jcode-cloud/job")
    assert job.status_code == 200
    assert job.json() == {"job": None}

    assert client.get("/api/v2/graphs/jcode-cloud").status_code == 200
    assert client.get("/api/v2/graphs/not-a-project/job").status_code == 404
