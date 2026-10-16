from __future__ import annotations

import os
from dataclasses import dataclass


DEFAULT_RUNTIME_DIR = "/home/ubuntu/.jcode/run"


@dataclass(frozen=True)
class Settings:
    jcode_bin: str = "/home/ubuntu/.local/bin/jcode"
    user_home: str = ""
    runtime_dir: str = DEFAULT_RUNTIME_DIR
    token_file: str = "/home/ubuntu/.jcode/ui-token"
    config_path: str = "/home/ubuntu/.jcode/config.toml"
    zai_env: str = "/home/ubuntu/.config/jcode/zai.env"
    sessions_dir: str = "/home/ubuntu/.jcode/sessions"
    todos_dir: str = "/home/ubuntu/.jcode/todos"
    active_pids_dir: str = "/home/ubuntu/.jcode/active_pids"
    internal_pids_dir: str = "/home/ubuntu/.jcode/internal_pids"
    focused_session_file: str = "/home/ubuntu/.jcode/last_focused_client_session"
    sessions_db: str = "/home/ubuntu/.jcode/session-metadata-v1.sqlite3"
    rollup_path: str = "/home/ubuntu/.jcode/usage-rollup.json"
    mac_usage_path: str = "/home/ubuntu/.jcode/usage-mac.json"
    antigravity_auth_dir: str = "/home/ubuntu/.local/share/cliproxyapi-antigravity/auth"
    provider_activity_path: str = "/home/ubuntu/.jcode/provider_activity.json"
    graphs_dir: str = "/home/ubuntu/.jcode/graphs"
    brain_dir: str = "/home/ubuntu/brain"
    usage_ttl_secs: int = 20
    usage_cache_secs: int = 30
    usage_tz: str = "America/Toronto"
    graph_nodes: int = 1200
    gateway_ws: str = ""
    handoff_enabled: bool = True
    handoff_port: int = 8090
    handoff_state: str = "/home/ubuntu/.jcode/handoff.json"
    handoff_discord_api: str = "https://discord.com/api/v10"
    handoff_gateway_url: str = "wss://gateway.discord.gg/?v=10&encoding=json"
    handoff_stream_url: str = "https://www.twitch.tv/5txtic"
    handoff_stream_name: str = "working"
    handoff_start_timeout: float = 7.0
    handoff_network_timeout: float = 20.0
    handoff_no_gateway: bool = False
    goals_dir: str = "/home/ubuntu/.jcode/goals"
    goal_judge_model: str = "claude:claude-opus-5-5"
    goal_judge_effort: str = "high"
    auth_db: str = "/home/ubuntu/.jcode/cloud-auth.sqlite3"
    allowed_hosts: tuple[str, ...] = ()
    public_origins: tuple[str, ...] = ()


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _list_env(name: str) -> tuple[str, ...]:
    raw = os.environ.get(name, "")
    return tuple(item.strip().lower() for item in raw.split(",") if item.strip())


def load_settings() -> Settings:
    return Settings(
        jcode_bin=os.environ.get("JCODE_BIN", Settings.jcode_bin),
        user_home=os.environ.get("JCODE_USER_HOME", Settings.user_home),
        runtime_dir=os.environ.get("JCODE_RUNTIME_DIR", DEFAULT_RUNTIME_DIR),
        token_file=os.environ.get("JCODE_UI_TOKEN_FILE", Settings.token_file),
        config_path=os.environ.get("JCODE_CONFIG_PATH", Settings.config_path),
        zai_env=os.environ.get("JCODE_ZAI_ENV", Settings.zai_env),
        sessions_dir=os.environ.get("JCODE_SESSIONS_DIR", Settings.sessions_dir),
        todos_dir=os.environ.get("JCODE_TODOS_DIR", Settings.todos_dir),
        active_pids_dir=os.environ.get("JCODE_ACTIVE_PIDS", Settings.active_pids_dir),
        internal_pids_dir=os.environ.get("JCODE_INTERNAL_PIDS", Settings.internal_pids_dir),
        focused_session_file=os.environ.get(
            "JCODE_FOCUSED_SESSION", Settings.focused_session_file
        ),
        sessions_db=os.environ.get("JCODE_SESSIONS_DB", Settings.sessions_db),
        rollup_path=os.environ.get("JCODE_ROLLUP_PATH", Settings.rollup_path),
        mac_usage_path=os.environ.get("JCODE_MAC_USAGE_PATH", Settings.mac_usage_path),
        antigravity_auth_dir=os.environ.get(
            "JCODE_ANTIGRAVITY_AUTH_DIR", Settings.antigravity_auth_dir
        ),
        provider_activity_path=os.environ.get(
            "JCODE_PROVIDER_ACTIVITY_PATH", Settings.provider_activity_path
        ),
        graphs_dir=os.environ.get("JCODE_GRAPHS_DIR", Settings.graphs_dir),
        brain_dir=os.environ.get("JCODE_BRAIN_DIR", Settings.brain_dir),
        usage_ttl_secs=_int_env("USAGE_TTL_SECS", Settings.usage_ttl_secs),
        usage_cache_secs=_int_env("USAGE_CACHE_SECS", Settings.usage_cache_secs),
        usage_tz=os.environ.get("JCODE_USAGE_TZ", Settings.usage_tz),
        graph_nodes=_int_env("JCODE_GRAPH_NODES", Settings.graph_nodes),
        gateway_ws=os.environ.get("JCODE_GATEWAY_WS", Settings.gateway_ws),
        handoff_enabled=os.environ.get("JCODE_HANDOFF_ENABLED", "1") != "0",
        handoff_port=_int_env("JCODE_HANDOFF_PORT", Settings.handoff_port),
        handoff_state=os.path.expanduser(
            os.environ.get("JCODE_HANDOFF_STATE", Settings.handoff_state)
        ),
        handoff_discord_api=os.environ.get("JCODE_HANDOFF_DISCORD_API", Settings.handoff_discord_api),
        handoff_gateway_url=os.environ.get("JCODE_HANDOFF_GATEWAY_URL", Settings.handoff_gateway_url),
        handoff_stream_url=os.environ.get("JCODE_HANDOFF_STREAM_URL", Settings.handoff_stream_url),
        handoff_stream_name=os.environ.get("JCODE_HANDOFF_STREAM_NAME", Settings.handoff_stream_name),
        handoff_start_timeout=_float_env("JCODE_HANDOFF_START_TIMEOUT", Settings.handoff_start_timeout),
        handoff_network_timeout=_float_env(
            "JCODE_HANDOFF_NETWORK_TIMEOUT", Settings.handoff_network_timeout
        ),
        handoff_no_gateway=os.environ.get("JCODE_HANDOFF_NO_GATEWAY", "").lower()
        in {"1", "true", "yes", "on"},
        goals_dir=os.environ.get("JCODE_GOALS_DIR", Settings.goals_dir),
        goal_judge_model=os.environ.get("JCODE_GOAL_JUDGE_MODEL", Settings.goal_judge_model),
        goal_judge_effort=os.environ.get("JCODE_GOAL_JUDGE_EFFORT", Settings.goal_judge_effort),
        auth_db=os.path.expanduser(os.environ.get("JCODE_AUTH_DB", Settings.auth_db)),
        allowed_hosts=_list_env("JCODE_ALLOWED_HOSTS"),
        public_origins=_list_env("JCODE_PUBLIC_ORIGINS"),
    )


settings = load_settings()
