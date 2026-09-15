from __future__ import annotations

import os
import time

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse

try:
    from . import brain, gateway_token, graphs, sessions, tokens, usage
    from .models import (
        GatewayTokenResponse,
        HealthResponse,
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
        GatewayTokenResponse,
        HealthResponse,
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
    def get_tokens():
        return tokens.get_tokens()

    @router.get("/sessions", response_model=SessionsResponse)
    def get_sessions(
        limit: int = Query(10, ge=1),
        include_internal: bool = False,
    ):
        return sessions.get_sessions(limit=limit, include_internal=include_internal)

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
