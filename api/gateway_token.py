from __future__ import annotations

import os
from typing import Any

try:
    from .config import settings
    from .sessions import _focused_attachable_session, _latest_attachable_session
except ImportError:  # pragma: no cover - supports `cd api` local imports
    from config import settings
    from sessions import _focused_attachable_session, _latest_attachable_session


TOKEN_FILE = settings.token_file
FOCUSED_SESSION_FILE = settings.focused_session_file
GATEWAY_WS = settings.gateway_ws


def read_gateway_token(
    token_file: str | None = None,
    focused_session_file: str | None = None,
    sessions_dir: str | None = None,
    gateway_ws: str | None = None,
) -> dict:
    token_file = token_file or TOKEN_FILE
    focused_session_file = focused_session_file or FOCUSED_SESSION_FILE
    try:
        with open(token_file, "r", encoding="utf-8") as fh:
            token = fh.read().strip()
    except OSError as exc:
        return {"error": f"token unavailable: {exc}"}
    session_id = _focused_attachable_session(focused_session_file, sessions_dir)
    if session_id is None:
        session_id = _latest_attachable_session(sessions_dir)
    return {
        "token": token,
        "session_id": session_id,
        "gateway_ws": gateway_ws or GATEWAY_WS or "ws://127.0.0.1:7643/ws",
    }
