from __future__ import annotations

import os
import re
import subprocess
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

try:
    from . import (
        accounting,
        attachments,
        auth,
        brain,
        config,
        gateway_proxy,
        goals,
        graphs,
        handoff,
        push,
        sessions,
        tokens,
        usage,
    )
    from .models import (
        CreateSessionRequest,
        CreateSessionResponse,
        DeviceInfo,
        GatewayFocusResponse,
        HealthResponse,
        LoginDeviceResponse,
        LoginRequest,
        LoginWebResponse,
        MeResponse,
        ModelsResponse,
        OkResponse,
        SessionActionRequest,
        SessionActionResponse,
        SessionDetailResponse,
        SessionMessagesResponse,
        SessionMetaResponse,
        SessionsResponse,
        TokensResponse,
        UsageResponse,
    )
except ImportError:  # pragma: no cover - supports `cd api` local imports
    import accounting
    import attachments
    import auth
    import brain
    import config
    import gateway_proxy
    import goals
    import graphs
    import handoff
    import push
    import sessions
    import tokens
    import usage
    from models import (
        CreateSessionRequest,
        CreateSessionResponse,
        DeviceInfo,
        GatewayFocusResponse,
        HealthResponse,
        LoginDeviceResponse,
        LoginRequest,
        LoginWebResponse,
        MeResponse,
        ModelsResponse,
        OkResponse,
        SessionActionRequest,
        SessionActionResponse,
        SessionDetailResponse,
        SessionMessagesResponse,
        SessionMetaResponse,
        SessionsResponse,
        TokensResponse,
        UsageResponse,
    )


API_VERSION = os.environ.get("JCODE_API_VERSION", "2.0")
API_PREFIX = "/api/v2"
PUBLIC_PATHS = {f"{API_PREFIX}/auth/login", f"{API_PREFIX}/health"}
TURN_END_PATH = f"{API_PREFIX}/internal/turn-end"
UNSAFE_METHODS = {"POST", "PUT", "DELETE", "PATCH"}
LOOPBACK_HOSTS = {"127.0.0.1", "::1"}


def _live_commit() -> str | None:
    repo_root = Path(__file__).resolve().parent.parent
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return result.stdout.strip()


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    handoff.start_services()
    if os.environ.get("JCODE_PUSH_WATCHER", "1") != "0":
        push.start_watcher()
    try:
        yield
    finally:
        push.stop_watcher()
        handoff.stop_services()


def _require_loopback(request: Request) -> None:
    # Loopback-only: proxied tailnet requests carry X-Forwarded-For.
    client_host = request.client.host if request.client else ""
    if client_host not in {"127.0.0.1", "::1", "testclient"} or request.headers.get("x-forwarded-for"):
        raise HTTPException(403, "Forbidden")


def _is_local_turn_end(request: Request) -> bool:
    # The jcode turn_end hook calls from loopback; proxied requests carry X-Forwarded-For.
    client_host = request.client.host if request.client else ""
    return client_host in LOOPBACK_HOSTS and not request.headers.get("x-forwarded-for")


def _uses_session_cookie(request: Request) -> bool:
    return not request.headers.get("authorization") and auth.COOKIE_NAME in request.cookies


def _secure_cookie(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


def create_app() -> FastAPI:
    app = FastAPI(title="jcode API", version=API_VERSION, lifespan=_lifespan)
    app.state.started_at = time.monotonic()
    app.state.commit = _live_commit()

    @app.middleware("http")
    async def tailnet_request_guard(request: Request, call_next):
        if not auth.request_host_allowed(request.headers):
            return JSONResponse(status_code=403, content={"detail": "Forbidden host"})
        origin = request.headers.get("origin")
        if request.method in UNSAFE_METHODS and origin is not None:
            if not auth.allowed_origin(origin):
                return JSONResponse(status_code=403, content={"detail": "Forbidden origin"})
        path = request.url.path
        if not path.startswith(f"{API_PREFIX}/"):
            return await call_next(request)
        if path in PUBLIC_PATHS:
            return await call_next(request)
        if path == TURN_END_PATH and _is_local_turn_end(request):
            return await call_next(request)

        principal = auth.authenticate_request(request.headers, request.cookies)
        if principal is None:
            return JSONResponse(status_code=401, content={"detail": "Not authenticated"})
        request.state.principal = principal

        # Cookie-authenticated writes must come from a browser page on an allowed origin (CSRF).
        if request.method in UNSAFE_METHODS and _uses_session_cookie(request) and origin is None:
            referer = request.headers.get("referer")
            if not referer or not auth.allowed_origin(referer):
                return JSONResponse(status_code=403, content={"detail": "Forbidden origin"})
        return await call_next(request)

    router = APIRouter(prefix="/api/v2")

    @router.get("/health", response_model=HealthResponse)
    def health(request: Request):
        return {
            "status": "live",
            "version": API_VERSION,
            "uptime_secs": max(0.0, time.monotonic() - request.app.state.started_at),
            "commit": request.app.state.commit,
        }

    @router.get("/handoff/status")
    def get_handoff_status(request: Request):
        _require_loopback(request)
        return handoff.get_bridge().status()

    @router.get("/usage", response_model=UsageResponse)
    def get_usage(request: Request):
        return usage.get_usage(request.query_params.get("refresh") == "1")

    @router.get("/tokens", response_model=TokensResponse)
    def get_tokens(request: Request):
        return tokens.get_tokens(request.query_params.get("refresh") == "1")

    @router.get("/sessions", response_model=SessionsResponse)
    def get_sessions(
        limit: int = Query(10, ge=1),
        include_internal: bool = False,
        query: str | None = None,
    ):
        return sessions.get_sessions(limit=limit, include_internal=include_internal, query=query)

    @router.get("/sessions/{session_id}", response_model=SessionDetailResponse)
    def get_session_detail(session_id: str):
        if not re.fullmatch(r"session_[A-Za-z0-9_-]+", session_id):
            raise HTTPException(status_code=400, detail="Invalid session id")
        session_path = os.path.join(sessions.SESSIONS_DIR, f"{session_id}.json")
        if not os.path.isfile(session_path):
            raise HTTPException(status_code=404, detail="Session not found")
        result = sessions.get_session_detail(session_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Session not found")
        return result

    @router.get("/sessions/{session_id}/messages", response_model=SessionMessagesResponse)
    def get_session_messages(
        session_id: str,
        limit: int = Query(25, ge=1),
        before: str | None = None,
        after: str | None = None,
    ):
        if not re.fullmatch(r"session_[A-Za-z0-9_-]+", session_id):
            raise HTTPException(status_code=400, detail="Invalid session id")
        try:
            result = sessions.get_session_messages(
                session_id, limit=limit, before=before, after=after
            )
        except sessions.StaleCursorError:
            return JSONResponse(status_code=409, content={"detail": "cursor_stale", "reset": True})
        except sessions.InvalidCursorError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if result is None:
            raise HTTPException(status_code=404, detail="Session not found")
        return result

    @router.get("/sessions/{session_id}/images/{message_index}/{block_index}")
    def get_session_image(session_id: str, message_index: int, block_index: int):
        if not re.fullmatch(r"session_[A-Za-z0-9_-]+", session_id):
            raise HTTPException(status_code=400, detail="Invalid session id")
        image = sessions.get_transcript_image(session_id, message_index, block_index)
        if image is None:
            raise HTTPException(status_code=404, detail="Image not found")
        data, media_type = image
        return Response(
            content=data,
            media_type=media_type,
            headers={
                "Content-Disposition": "inline",
                "Cache-Control": "private, max-age=86400",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.get("/sessions/{session_id}/meta", response_model=SessionMetaResponse)
    def get_session_meta(session_id: str):
        if not re.fullmatch(r"session_[A-Za-z0-9_-]+", session_id):
            raise HTTPException(status_code=400, detail="Invalid session id")
        result = sessions.get_session_meta(session_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Session not found")
        return result

    @router.get("/models", response_model=ModelsResponse)
    def get_models():
        return sessions.get_models()

    @router.post("/sessions", response_model=CreateSessionResponse)
    def create_session(body: CreateSessionRequest):
        try:
            return sessions.create_session(body.working_dir, body.title)
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @router.post("/sessions/{session_id}/messages", response_model=SessionActionResponse)
    def session_action(session_id: str, body: SessionActionRequest):
        if not re.fullmatch(r"session_[A-Za-z0-9_-]+", session_id):
            raise HTTPException(status_code=400, detail="Invalid session id")
        if body.action == "message":
            exceeded = accounting.cap_exceeded()
            if exceeded:
                raise HTTPException(status_code=429, detail=f"Usage cap reached ({exceeded})")
        result = sessions.perform_session_action(session_id, body.model_dump())
        if result.get("conflict") is True:
            raise HTTPException(
                status_code=409,
                detail=result.get("detail") or "client_op_id conflict",
            )
        if result.get("detail") == "Session not found":
            raise HTTPException(status_code=404, detail="Session not found")
        return {**result, "session_id": session_id, "action": body.action}

    @router.post("/auth/login")
    def login(body: LoginRequest, request: Request):
        client_ip = auth.client_ip(request)
        if auth.login_rate_limited(client_ip, body.username):
            raise HTTPException(status_code=429, detail="Too many failed logins; try again later")
        if body.client == "web":
            name = body.device_name or "Web browser"
        else:
            name = body.device_name or "Device"
        token = auth.login(body.username, body.password, body.client, name)
        if token is None:
            auth.record_login_failure(client_ip, body.username)
            raise HTTPException(status_code=401, detail="Invalid username or password")
        auth.clear_login_failures(client_ip, body.username)
        if body.client == "device":
            return LoginDeviceResponse(token=token)
        response = JSONResponse(content=LoginWebResponse(username=body.username.strip()).model_dump())
        response.set_cookie(
            key=auth.COOKIE_NAME,
            value=token,
            max_age=auth.COOKIE_MAX_AGE_SECS,
            path="/",
            httponly=True,
            samesite="lax",
            secure=_secure_cookie(request),
        )
        return response

    @router.post("/auth/logout", response_model=OkResponse)
    def logout(request: Request):
        auth.revoke(request.state.principal.credential_id)
        response = JSONResponse(content={"ok": True})
        response.delete_cookie(
            key=auth.COOKIE_NAME,
            path="/",
            httponly=True,
            samesite="lax",
            secure=_secure_cookie(request),
        )
        return response

    @router.get("/auth/me", response_model=MeResponse)
    def auth_me(request: Request):
        return {
            "username": request.state.principal.username,
            "usage": accounting.usage_summary(),
            "caps": accounting.get_caps(),
        }

    @router.get("/auth/devices", response_model=list[DeviceInfo])
    def list_devices(request: Request):
        return [
            {
                "id": item["id"],
                "name": item["name"],
                "kind": item["kind"],
                "created_at": item["created_at"],
                "last_used_at": item["last_used_at"],
            }
            for item in auth.list_credentials(user_id=request.state.principal.user_id)
        ]

    @router.delete("/auth/devices/{device_id}", response_model=OkResponse)
    def revoke_device(device_id: int, request: Request):
        if not auth.revoke(device_id, user_id=request.state.principal.user_id):
            raise HTTPException(status_code=404, detail="Device not found")
        return {"ok": True}

    @router.get("/gateway/focus", response_model=GatewayFocusResponse)
    def gateway_focus():
        # Session the web and iOS clients should attach to first; replaces the old /gateway-token session field.
        session_id = sessions._focused_attachable_session(config.settings.focused_session_file, None)
        if session_id is None:
            session_id = sessions._latest_attachable_session(None)
        return JSONResponse(content={"session_id": session_id}, headers={"Cache-Control": "no-store"})

    router.include_router(attachments.router)
    router.include_router(brain.router)
    router.include_router(graphs.router)
    router.include_router(goals.router)
    router.include_router(gateway_proxy.router)
    router.include_router(push.router)

    app.include_router(router)
    return app


app = create_app()
