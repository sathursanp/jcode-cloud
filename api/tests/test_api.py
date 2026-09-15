from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from api import gateway_token, graphs, sessions, tokens, usage
from api.main import create_app


FIXTURES = Path(__file__).parent / "fixtures"


def test_health_is_typed_json():
    client = TestClient(create_app())
    health = client.get("/api/v2/health")
    assert health.status_code == 200
    assert set((body := health.json())) >= {"status", "version", "uptime_secs"}
    assert body["status"] == "ok"



def test_usage_and_tokens_have_structural_parity_with_captured_fixtures(monkeypatch):
    old_usage = json.loads((FIXTURES / "usage.json").read_text(encoding="utf-8"))
    old_tokens = json.loads((FIXTURES / "tokens.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(usage, "get_usage", lambda force=False: usage.usage_from_legacy(old_usage))
    monkeypatch.setattr(tokens, "get_tokens", lambda: tokens.legacy_to_v2(old_tokens))
    client = TestClient(create_app())

    usage_body = client.get("/api/v2/usage").json()
    assert {item["id"] for item in usage_body["providers"]} == {"chatgpt", "zai", "deepseek"}
    old_by_name = {item["provider_name"]: item for item in old_usage["providers"]}
    for provider in usage_body["providers"]:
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
