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
    pid: int | None = None
    saved: bool = False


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
