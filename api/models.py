from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class APIModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class HealthResponse(APIModel):
    status: str
    version: str
    uptime_secs: float


class UsageWindow(APIModel):
    label: str
    percent_used: float
    percent_left: float
    resets_at: str | None = None
    reset_in: str | None = None
    legacy: dict[str, Any] = Field(default_factory=dict)


class UsageProvider(APIModel):
    id: str
    name: str
    kind: str
    source: str
    windows: list[UsageWindow] = Field(default_factory=list)
    last_used: str | None = None
    provider_name: str | None = None
    extra_info: list[list[Any]] = Field(default_factory=list)
    missing: bool = False
    error: str | None = None
    legacy: dict[str, Any] = Field(default_factory=dict)


class UsageResponse(APIModel):
    providers: list[UsageProvider] = Field(default_factory=list)
    fetched_at: int
    error: str | None = None


class TokenCounts(APIModel):
    input: int = 0
    output: int = 0
    cache_read: int = 0
    cache_creation: int = 0
    uncached_input: int = 0
    total: int = 0
    turns: int = 0


class TokenSeriesPoint(TokenCounts):
    day: str
    date: str | None = None


class TokenProvider(TokenCounts):
    label: str


class TokenSources(APIModel):
    server: bool = True
    mac: bool = False
    mac_generated_at: int | None = None


class TokenSpend(APIModel):
    today_usd: float = 0.0
    month_usd: float = 0.0
    lifetime_usd: float = 0.0


class TokensResponse(APIModel):
    totals: TokenCounts
    series: list[TokenSeriesPoint] = Field(default_factory=list)
    fetched_at: int
    periods: dict[str, TokenCounts] = Field(default_factory=dict)
    by_provider: list[TokenProvider] = Field(default_factory=list)
    sources: TokenSources | None = None
    spend: TokenSpend | None = None


class Session(APIModel):
    id: str
    title: str = ""
    working_dir: str = ""
    status: str = "Unknown"
    alive: bool = False
    last_active_at: int | None = None
    created_at: int | None = None
    is_internal: bool = False
    short_name: str = ""
    provider: str = ""
    model: str = ""
    parent_id: str | None = None
    reasoning_effort: str = ""
    pid: int | None = None
    saved: bool = False


class TranscriptToolCall(APIModel):
    id: str
    name: str
    intent: str = ""
    input: str = ""
    output: str = ""
    error: str | None = None
    status: str = "succeeded"
    spawned_session_id: str | None = None


class TranscriptMessage(APIModel):
    id: str
    role: str
    content: str = ""
    timestamp: int | None = None
    reasoning: str = ""
    tool_calls: list[TranscriptToolCall] = Field(default_factory=list)


class SessionTodoItem(APIModel):
    id: str = ""
    content: str
    status: str = "pending"
    priority: str = "medium"
    confidence: str = ""
    group: str | None = None


class SwarmWorkerSummary(APIModel):
    id: str
    short_name: str = ""
    label: str = ""
    title: str = ""
    status: str = "Unknown"
    alive: bool = False
    model: str = ""
    provider: str = ""
    working_dir: str = ""
    last_active_at: int | None = None
    created_at: int | None = None
    todos_completed: int = 0
    todos_total: int = 0
    todos: list[SessionTodoItem] = Field(default_factory=list)
    output_tail: str = ""


class SessionTokenTotals(APIModel):
    input: int = 0
    output: int = 0


class SessionDetailResponse(APIModel):
    session: Session
    messages: list[TranscriptMessage] = Field(default_factory=list)
    todos: list[SessionTodoItem] = Field(default_factory=list)
    swarm_workers: list[SwarmWorkerSummary] = Field(default_factory=list)
    token_totals: SessionTokenTotals = Field(default_factory=SessionTokenTotals)
    fetched_at: int


class ModelOption(APIModel):
    id: str
    model: str
    provider: str
    provider_label: str = ""
    label: str
    available: bool = True


class ModelsResponse(APIModel):
    selected_model: str = "openai-oauth:gpt-6-luna"
    default_effort: str = "max"
    efforts: list[str] = Field(
        default_factory=lambda: ["none", "minimal", "low", "medium", "high", "xhigh", "max"]
    )
    models: list[ModelOption] = Field(default_factory=list)
    fetched_at: int


class CreateSessionRequest(APIModel):
    working_dir: str = "/home/ubuntu"
    title: str | None = None


class CreateSessionResponse(APIModel):
    session_id: str
    working_dir: str


class SessionActionRequest(APIModel):
    action: str = "message"
    content: str = ""
    model: str | None = None
    effort: str | None = None
    urgent: bool = False


class SessionActionResponse(APIModel):
    ok: bool
    session_id: str
    action: str
    delivery: str = ""
    detail: str | None = None


class SessionCounts(APIModel):
    total: int = 0
    alive: int = 0


class SessionsResponse(APIModel):
    sessions: list[Session] = Field(default_factory=list)
    counts: SessionCounts
    fetched_at: int | None = None


class GatewayTokenResponse(APIModel):
    token: str
    session_id: str | None = None
    gateway_ws: str
