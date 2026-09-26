from __future__ import annotations

import os
import re
import time

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse

try:
    from . import brain, gateway_token, graphs, sessions, tokens, usage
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
    import brain
    import gateway_token
    import graphs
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


def create_app() -> FastAPI:
    app = FastAPI(title="jcode API", version=API_VERSION)
    app.state.started_at = time.monotonic()
    router = APIRouter(prefix="/api/v2")

    @router.get("/health", response_model=HealthResponse)
    def health(request: Request):
        return {
            "status": "ok",
            "version": API_VERSION,
            "uptime_secs": max(0.0, time.monotonic() - request.app.state.started_at),
        }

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
        if payload.get("error"):
            return JSONResponse(status_code=500, content=payload)
        return payload

    @router.get("/graphs/{name}")
    def get_graph(name: str):
        path = graphs.graph_path(name)
        if path is None:
            return JSONResponse(status_code=404, content={"detail": f"Unknown graph: {name}"})
        return FileResponse(
            path,
            media_type="application/json",
            headers={"Cache-Control": graphs.CACHE_CONTROL},
        )

    router.include_router(brain.router)

    app.include_router(router)
    return app


app = create_app()
