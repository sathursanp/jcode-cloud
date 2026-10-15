from __future__ import annotations

import ipaddress
import os
import re
import subprocess
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

try:
    from . import attachments, brain, gateway_token, goals, graphs, handoff, push, sessions, tokens, usage
    from .models import (
        CreateSessionRequest,
        CreateSessionResponse,
        GatewayTokenResponse,
        HealthResponse,
        ModelsResponse,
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
    import attachments
    import brain
    import gateway_token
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
        GatewayTokenResponse,
        HealthResponse,
        ModelsResponse,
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


def _is_allowed_hostname(hostname: str | None) -> bool:
    if not hostname:
        return False
    name = hostname.strip().strip("[]").rstrip(".").lower()
    if name in {"127.0.0.1", "localhost", "::1", "jcode-cloud", "testserver"}:
        return True
    if name.endswith(".ts.net") and name[:-7]:
        return True
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return False
    return address.version == 4 and (
        address in ipaddress.ip_network("100.64.0.0/10")
        or address in ipaddress.ip_network("127.0.0.0/8")
    )


def _host_header_hostname(host: str) -> str:
    value = host.strip()
    if value.startswith("["):
        closing = value.find("]")
        if closing >= 0:
            return value[1:closing]
    if value.count(":") == 1:
        return value.rsplit(":", 1)[0]
    return value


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


def create_app() -> FastAPI:
    app = FastAPI(title="jcode API", version=API_VERSION, lifespan=_lifespan)
    app.state.started_at = time.monotonic()
    app.state.commit = _live_commit()

    @app.middleware("http")
    async def tailnet_request_guard(request: Request, call_next):
        host = request.headers.get("host")
        if host is not None and not _is_allowed_hostname(_host_header_hostname(host)):
            return JSONResponse(status_code=403, content={"detail": "Forbidden host"})
        forwarded_host = request.headers.get("x-forwarded-host")
        if forwarded_host is not None and not all(
            _is_allowed_hostname(_host_header_hostname(entry)) for entry in forwarded_host.split(",")
        ):
            return JSONResponse(status_code=403, content={"detail": "Forbidden host"})
        if request.method in {"POST", "PUT", "DELETE", "PATCH"}:
            origin = request.headers.get("origin")
            if origin is not None:
                try:
                    origin_host = urlsplit(origin).hostname
                except ValueError:
                    origin_host = None
                if not _is_allowed_hostname(origin_host):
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
        result = sessions.perform_session_action(session_id, body.model_dump())
        if result.get("conflict") is True:
            raise HTTPException(
                status_code=409,
                detail=result.get("detail") or "client_op_id conflict",
            )
        if result.get("detail") == "Session not found":
            raise HTTPException(status_code=404, detail="Session not found")
        return {**result, "session_id": session_id, "action": body.action}

    @router.post("/gateway-token", response_model=GatewayTokenResponse)
    def get_gateway_token(request: Request):
        configured = gateway_token.GATEWAY_WS
        if configured:
            gateway_ws = configured
        else:
            host = request.url.hostname or "127.0.0.1"
            scheme = "wss" if request.url.scheme == "https" else "ws"
            gateway_ws = f"{scheme}://{host}:7643/ws"
        payload = gateway_token.read_gateway_token(gateway_ws=gateway_ws)
        return JSONResponse(
            status_code=500 if payload.get("error") else 200,
            content=payload,
            headers={"Cache-Control": "no-store"},
        )

    router.include_router(attachments.router)
    router.include_router(brain.router)
    router.include_router(graphs.router)
    router.include_router(goals.router)
    router.include_router(push.router)

    app.include_router(router)
    return app


app = create_app()
