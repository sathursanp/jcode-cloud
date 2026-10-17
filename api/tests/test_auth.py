from __future__ import annotations

import asyncio
import dataclasses
import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from api import accounting, admin, auth, config as api_config, sessions
from api.main import create_app


PASSWORD = "correct-horse-battery"


@pytest.fixture
def admin_user():
    auth.create_user("admin", PASSWORD)
    return "admin"


def _device_token(username: str = "admin", name: str = "phone") -> str:
    token = auth.login(username, PASSWORD, "device", name)
    assert token is not None
    return token


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.real_auth
def test_web_login_sets_http_only_cookie_and_me_matches_contract(admin_user):
    client = TestClient(create_app())
    response = client.post(
        "/api/v2/auth/login",
        json={"username": "admin", "password": PASSWORD, "client": "web"},
    )
    assert response.status_code == 200
    assert response.json() == {"username": "admin"}
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("jcode_session=")
    assert "HttpOnly" in cookie
    assert "samesite=lax" in cookie.lower()
    assert "Path=/" in cookie
    assert "Max-Age=2592000" in cookie
    assert "Secure" not in cookie

    me = client.get("/api/v2/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert set(body) == {"username", "usage", "caps"}
    assert body["username"] == "admin"
    assert set(body["usage"]) == {"day", "month"}
    assert set(body["usage"]["day"]) == {"input", "output", "total"}
    assert body["caps"] == {"daily_tokens": None, "monthly_tokens": None}


@pytest.mark.real_auth
def test_web_login_is_secure_behind_https_proxy(admin_user):
    client = TestClient(create_app())
    response = client.post(
        "/api/v2/auth/login",
        json={"username": "admin", "password": PASSWORD, "client": "web"},
        headers={"X-Forwarded-Proto": "https", "Origin": "https://device.tailabc.ts.net"},
    )
    assert response.status_code == 200
    assert "Secure" in response.headers["set-cookie"]


@pytest.mark.real_auth
def test_device_login_returns_token_that_authenticates_as_bearer(admin_user):
    client = TestClient(create_app())
    response = client.post(
        "/api/v2/auth/login",
        json={"username": "admin", "password": PASSWORD, "client": "device", "device_name": "phone"},
    )
    assert response.status_code == 200
    token = response.json()["token"]
    assert "set-cookie" not in response.headers
    assert token

    me = client.get("/api/v2/auth/me", headers=_bearer(token))
    assert me.status_code == 200
    devices = client.get("/api/v2/auth/devices", headers=_bearer(token)).json()
    assert [(item["name"], item["kind"]) for item in devices] == [("phone", "device")]
    assert set(devices[0]) == {"id", "name", "kind", "created_at", "last_used_at"}


@pytest.mark.real_auth
def test_wrong_password_is_401_and_sixth_attempt_is_429(admin_user):
    client = TestClient(create_app())
    wrong = {"username": "admin", "password": "wrong-password-1", "client": "device"}
    for _ in range(5):
        assert client.post("/api/v2/auth/login", json=wrong).status_code == 401
    assert client.post("/api/v2/auth/login", json=wrong).status_code == 429
    right = {"username": "admin", "password": PASSWORD, "client": "device"}
    assert client.post("/api/v2/auth/login", json=right).status_code == 429


@pytest.mark.real_auth
def test_unknown_user_is_401(admin_user):
    response = TestClient(create_app()).post(
        "/api/v2/auth/login",
        json={"username": "nobody", "password": PASSWORD, "client": "web"},
    )
    assert response.status_code == 401


@pytest.mark.real_auth
def test_requests_without_credentials_are_401_and_health_is_open(admin_user):
    client = TestClient(create_app())
    assert client.get("/api/v2/health").status_code == 200
    unauthenticated = client.get("/api/v2/sessions?limit=1")
    assert unauthenticated.status_code == 401
    assert unauthenticated.json() == {"detail": "Not authenticated"}
    assert client.get("/api/v2/auth/me").status_code == 401


@pytest.mark.real_auth
def test_bearer_header_is_not_overridden_by_cookie(admin_user):
    client = TestClient(create_app())
    token = _device_token()
    response = client.get(
        "/api/v2/auth/me",
        headers={**_bearer("not-a-real-token"), "Cookie": f"jcode_session={token}"},
    )
    assert response.status_code == 401


@pytest.mark.real_auth
def test_revoked_device_token_is_401(admin_user):
    client = TestClient(create_app())
    token = _device_token()
    device_id = client.get("/api/v2/auth/devices", headers=_bearer(token)).json()[0]["id"]
    assert client.delete(f"/api/v2/auth/devices/{device_id}", headers=_bearer(token)).status_code == 200
    assert client.get("/api/v2/auth/me", headers=_bearer(token)).status_code == 401


@pytest.mark.real_auth
def test_logout_revokes_the_session_credential(admin_user):
    client = TestClient(create_app())
    login = client.post(
        "/api/v2/auth/login",
        json={"username": "admin", "password": PASSWORD, "client": "web"},
    )
    assert login.status_code == 200
    raw_token = client.cookies["jcode_session"]

    logout = client.post("/api/v2/auth/logout", headers={"Origin": "http://127.0.0.1:8080"})
    assert logout.status_code == 200
    assert "jcode_session" in logout.headers["set-cookie"]
    assert client.get("/api/v2/auth/me").status_code == 401
    assert client.get("/api/v2/auth/me", headers=_bearer(raw_token)).status_code == 401


@pytest.mark.real_auth
def test_devices_are_listed_and_revoked_only_for_their_owner(admin_user):
    auth.create_user("other", PASSWORD)
    client = TestClient(create_app())
    mine = _device_token()
    other = _device_token("other", "their-phone")

    listed = client.get("/api/v2/auth/devices", headers=_bearer(mine)).json()
    assert [item["name"] for item in listed] == ["phone"]
    other_listing = client.get("/api/v2/auth/devices", headers=_bearer(other)).json()
    other_id = other_listing[0]["id"]

    assert client.delete(f"/api/v2/auth/devices/{other_id}", headers=_bearer(mine)).status_code == 404
    assert client.get("/api/v2/auth/me", headers=_bearer(other)).status_code == 200

    assert client.delete(f"/api/v2/auth/devices/{other_id}", headers=_bearer(other)).status_code == 200
    assert client.get("/api/v2/auth/me", headers=_bearer(other)).status_code == 401


@pytest.mark.real_auth
def test_gateway_token_route_is_gone(admin_user):
    client = TestClient(create_app())
    token = _device_token()
    response = client.post("/api/v2/gateway-token", headers=_bearer(token))
    assert response.status_code in {404, 405}
    assert client.post("/api/v2/gateway-token").status_code == 401


@pytest.mark.real_auth
def test_turn_end_is_exempt_only_for_plain_loopback(admin_user):
    app = create_app()

    async def post(client_host: str, headers: dict[str, str]) -> int:
        transport = httpx.ASGITransport(app=app, client=(client_host, 50000))
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8081") as client:
            response = await client.post("/api/v2/internal/turn-end", json={}, headers=headers)
            return response.status_code

    # Loopback without a forwarding header passes auth and reaches the handler (400 for no session id).
    assert asyncio.run(post("127.0.0.1", {})) == 400
    assert asyncio.run(post("::1", {})) == 400
    # A proxied request carries X-Forwarded-For and must authenticate.
    assert asyncio.run(post("127.0.0.1", {"X-Forwarded-For": "100.69.1.2"})) == 401
    # Non-loopback peers must authenticate as well.
    assert asyncio.run(post("100.69.1.2", {})) == 401


@pytest.mark.real_auth
def test_message_over_cap_returns_429_and_other_actions_pass(admin_user, monkeypatch):
    calls = []

    def perform(session_id, action):
        calls.append(action["action"])
        return {"ok": True, "delivery": "gateway"}

    monkeypatch.setattr(sessions, "perform_session_action", perform)
    accounting.set_caps(daily=1, monthly=None)
    accounting.record_tokens(1, 0)
    client = TestClient(create_app())
    token = _device_token()

    blocked = client.post(
        "/api/v2/sessions/session_cap_1/messages",
        json={"action": "message", "content": "hi"},
        headers=_bearer(token),
    )
    assert blocked.status_code == 429
    assert blocked.json() == {"detail": "Usage cap reached (daily)"}
    assert calls == []

    allowed = client.post(
        "/api/v2/sessions/session_cap_1/messages",
        json={"action": "cancel"},
        headers=_bearer(token),
    )
    assert allowed.status_code == 200
    assert calls == ["cancel"]


@pytest.mark.real_auth
def test_cookie_authenticated_write_requires_allowed_origin(admin_user, monkeypatch):
    monkeypatch.setattr(
        sessions,
        "perform_session_action",
        lambda session_id, action: {"ok": True, "delivery": "gateway"},
    )
    client = TestClient(create_app())
    client.post(
        "/api/v2/auth/login",
        json={"username": "admin", "password": PASSWORD, "client": "web"},
    )
    path = "/api/v2/sessions/session_origin_1/messages"
    body = {"action": "cancel"}

    no_origin = client.post(path, json=body)
    assert no_origin.status_code == 403
    assert no_origin.json() == {"detail": "Forbidden origin"}

    evil = client.post(path, json=body, headers={"Origin": "https://evil.example.com"})
    assert evil.status_code == 403

    allowed = client.post(path, json=body, headers={"Origin": "http://127.0.0.1:8080"})
    assert allowed.status_code == 200

    referer_only = client.post(
        path, json=body, headers={"Referer": "http://jcode-cloud:8080/sessions"}
    )
    assert referer_only.status_code == 200


@pytest.mark.real_auth
def test_bearer_write_does_not_need_origin(admin_user, monkeypatch):
    monkeypatch.setattr(
        sessions,
        "perform_session_action",
        lambda session_id, action: {"ok": True, "delivery": "gateway"},
    )
    token = _device_token()
    response = TestClient(create_app()).post(
        "/api/v2/sessions/session_origin_2/messages",
        json={"action": "cancel"},
        headers=_bearer(token),
    )
    assert response.status_code == 200


@pytest.mark.real_auth
def test_configured_public_origin_is_allowed(admin_user, monkeypatch):
    settings = dataclasses.replace(
        api_config.settings,
        public_origins=("https://cloud.example.com",),
        allowed_hosts=("cloud.example.com",),
    )
    monkeypatch.setattr(api_config, "settings", settings)
    client = TestClient(create_app())
    allowed = client.post(
        "/api/v2/auth/login",
        json={"username": "admin", "password": PASSWORD, "client": "device"},
        headers={"Origin": "https://cloud.example.com", "Host": "cloud.example.com"},
    )
    assert allowed.status_code == 200
    denied = client.post(
        "/api/v2/auth/login",
        json={"username": "admin", "password": PASSWORD, "client": "device"},
        headers={"Origin": "https://other.example.com"},
    )
    assert denied.status_code == 403


def test_password_hash_round_trip_and_format():
    stored = auth.hash_password(PASSWORD)
    assert stored.startswith("scrypt$16384$8$1$")
    assert auth.verify_password(PASSWORD, stored)
    assert not auth.verify_password("wrong", stored)
    assert not auth.verify_password(PASSWORD, "not-a-hash")


def test_tokens_are_stored_only_as_sha256(admin_user):
    token = _device_token()
    with open(api_config.settings.auth_db, "rb") as fh:
        raw = fh.read()
    assert token.encode() not in raw
    assert auth.sha256_hex(token).encode() in raw


def test_admin_cli_manages_users_caps_and_devices(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("cli-password-1\n"))
    assert admin.main(["create-user", "owner", "--password-stdin"]) == 0
    assert auth.login("owner", "cli-password-1", "device", "cli") is not None

    assert admin.main(["set-caps", "--daily", "100", "--monthly", "none"]) == 0
    assert accounting.get_caps() == {"daily_tokens": 100, "monthly_tokens": None}
    assert admin.main(["set-caps", "--monthly", "500"]) == 0
    assert accounting.get_caps() == {"daily_tokens": 100, "monthly_tokens": 500}

    assert admin.main(["list-devices"]) == 0
    assert "owner" in capsys.readouterr().out
    assert admin.main(["revoke", "1"]) == 0
    assert admin.main(["revoke", "1"]) == 1
    capsys.readouterr()
    assert admin.main(["usage"]) == 0
    usage = json.loads(capsys.readouterr().out)
    assert usage["caps"] == {"daily_tokens": 100, "monthly_tokens": 500}
    assert set(usage["usage"]) == {"day", "month"}


@pytest.mark.real_auth
def test_gateway_focus_requires_auth_and_returns_session_id(admin_user, monkeypatch):
    monkeypatch.setattr(sessions, "_focused_attachable_session", lambda focused, sessions_dir=None: None)
    monkeypatch.setattr(sessions, "_latest_attachable_session", lambda sessions_dir=None: "session_latest_1")
    client = TestClient(create_app())
    assert client.get("/api/v2/gateway/focus").status_code == 401

    token = _device_token()
    response = client.get("/api/v2/gateway/focus", headers=_bearer(token))
    assert response.status_code == 200
    assert response.json() == {"session_id": "session_latest_1"}
    assert response.headers["cache-control"] == "no-store"

    monkeypatch.setattr(sessions, "_focused_attachable_session", lambda focused, sessions_dir=None: "session_focus_1")
    assert client.get("/api/v2/gateway/focus", headers=_bearer(token)).json() == {"session_id": "session_focus_1"}


def _login_via_forwarded(forwarded_for: str, password: str) -> int:
    app = create_app()

    async def post() -> int:
        transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 50000))
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8081") as client:
            response = await client.post(
                "/api/v2/auth/login",
                json={"username": "admin", "password": password, "client": "device"},
                headers={"X-Forwarded-For": forwarded_for},
            )
            return response.status_code

    return asyncio.run(post())


@pytest.mark.real_auth
def test_login_rate_limit_keys_on_last_forwarded_address(admin_user):
    wrong = "wrong-password-1"
    # Five failures from one client address lock that address out.
    for _ in range(5):
        assert _login_via_forwarded("203.0.113.1", wrong) == 401
    assert _login_via_forwarded("203.0.113.1", wrong) == 429
    # A different client behind the same proxy has its own budget.
    assert _login_via_forwarded("203.0.113.2", wrong) == 401
    # A forged leftmost entry does not change the key: the last entry is what Caddy saw.
    assert _login_via_forwarded("198.51.100.9, 203.0.113.1", wrong) == 429
    assert _login_via_forwarded("198.51.100.9, 203.0.113.2", wrong) == 401


def test_client_ip_prefers_last_forwarded_entry_only_from_loopback():
    from types import SimpleNamespace

    def req(host, forwarded=None):
        headers = {"x-forwarded-for": forwarded} if forwarded else {}
        return SimpleNamespace(client=SimpleNamespace(host=host), headers=headers)

    assert auth.client_ip(req("127.0.0.1", "10.0.0.1, 203.0.113.7 ")) == "203.0.113.7"
    assert auth.client_ip(req("127.0.0.1")) == "127.0.0.1"
    assert auth.client_ip(req("100.69.1.2", "203.0.113.7")) == "100.69.1.2"
    assert auth.client_ip(SimpleNamespace(client=None, headers={})) == "unknown"
