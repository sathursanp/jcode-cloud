from __future__ import annotations

import base64
import binascii
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_TOTAL_IMAGE_BYTES = 12 * 1024 * 1024
MAX_IMAGE_COUNT = 8
MAX_IMAGE_BASE64_CHARS = ((MAX_IMAGE_BYTES + 2) // 3) * 4
MAX_TOTAL_IMAGE_BASE64_CHARS = MAX_TOTAL_IMAGE_BYTES * 4 // 3 + MAX_IMAGE_COUNT * 4
MAX_ATTACHMENT_COUNT = 10
ATTACHMENT_ID_PATTERN = r"^attachment_[a-f0-9]{32}$"


def image_mime_type(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


class APIModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class HealthResponse(APIModel):
    status: Literal["live"]
    version: str
    uptime_secs: float
    commit: str | None = None


class UsageWindow(APIModel):
    label: str
    percent_used: float
    percent_left: float
    resets_at: str | None = None
    reset_in: str | None = None
    group: str | None = None
    window: str | None = None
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


class TokenProvider(TokenCounts):
    label: str


class TokenSeriesPoint(TokenCounts):
    day: str
    date: str | None = None
    by_provider: list[TokenProvider] = Field(default_factory=list)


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
    # Opaque id of the cached snapshot; changes only when the data changes.
    revision: str = ""
    # True while a background recompute is still catching up.
    reconciling: bool = False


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
    provider_label: str = ""
    model: str = ""
    parent_id: str | None = None
    reasoning_effort: str = ""
    pid: int | None = None
    saved: bool = False


class TranscriptImage(APIModel):
    url: str
    media_type: str


class TranscriptToolCall(APIModel):
    id: str
    name: str
    intent: str = ""
    input: str = ""
    output: str = ""
    error: str | None = None
    status: str = "succeeded"
    spawned_session_id: str | None = None
    images: list[TranscriptImage] = Field(default_factory=list)


class TranscriptMessage(APIModel):
    id: str
    role: str
    content: str = ""
    timestamp: int | None = None
    reasoning: str = ""
    tool_calls: list[TranscriptToolCall] = Field(default_factory=list)
    images: list[TranscriptImage] = Field(default_factory=list)
    input_tokens: int | None = Field(default=None, ge=0)
    display_role: str | None = None
    is_machine: bool | None = None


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


class SessionMetaResponse(APIModel):
    # `SessionDetailResponse` without the transcript: same fields and meaning.
    session: Session
    todos: list[SessionTodoItem] = Field(default_factory=list)
    swarm_workers: list[SwarmWorkerSummary] = Field(default_factory=list)
    token_totals: SessionTokenTotals = Field(default_factory=SessionTokenTotals)
    # Opaque id of this metadata; changes only when the metadata changes.
    revision: str = ""
    fetched_at: int


class MessagePage(APIModel):
    # Cursors are opaque; pass them back as `before` / `after`.
    next_older: str | None = None
    next_newer: str | None = None


class SessionMessagesResponse(APIModel):
    session: Session
    messages: list[TranscriptMessage] = Field(default_factory=list)
    page: MessagePage = Field(default_factory=MessagePage)
    # Opaque id of this window; changes only when the window content changes.
    revision: str = ""
    token_totals: SessionTokenTotals = Field(default_factory=SessionTokenTotals)
    fetched_at: int


class ModelOption(APIModel):
    id: str
    model: str
    provider: str
    provider_label: str = ""
    label: str
    available: bool = True
    context_window: int | None = Field(default=None, ge=1)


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


class SessionImageAttachment(APIModel):
    model_config = ConfigDict(extra="forbid")

    mime_type: Literal["image/jpeg", "image/png", "image/webp"]
    data_base64: str = Field(min_length=4, max_length=MAX_IMAGE_BASE64_CHARS)

    @field_validator("data_base64")
    @classmethod
    def validate_image_data(cls, value: str) -> str:
        try:
            decoded = base64.b64decode(value, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("image data must be strict base64") from exc
        if base64.b64encode(decoded).decode("ascii") != value:
            raise ValueError("image data must use canonical base64 encoding")
        if len(decoded) > MAX_IMAGE_BYTES:
            raise ValueError("image exceeds the 4 MiB limit")
        return value

    @model_validator(mode="after")
    def validate_mime_signature(self) -> SessionImageAttachment:
        decoded = base64.b64decode(self.data_base64)
        if image_mime_type(decoded) != self.mime_type:
            raise ValueError("image data does not match its supported MIME type")
        return self


class SessionActionRequest(APIModel):
    action: str = "message"
    content: str = ""
    model: str | None = None
    effort: str | None = None
    urgent: bool = False
    client_op_id: str | None = Field(
        default=None, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"
    )
    images: list[SessionImageAttachment] = Field(default_factory=list, max_length=MAX_IMAGE_COUNT)
    attachment_ids: list[Annotated[str, Field(pattern=ATTACHMENT_ID_PATTERN)]] = Field(
        default_factory=list, max_length=MAX_ATTACHMENT_COUNT
    )

    @model_validator(mode="before")
    @classmethod
    def bound_encoded_image_payload(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        images = value.get("images", [])
        if isinstance(images, list):
            if len(images) > MAX_IMAGE_COUNT:
                raise ValueError(f"at most {MAX_IMAGE_COUNT} image frames may be sent")
            encoded_chars = sum(
                len(image.get("data_base64", ""))
                for image in images
                if isinstance(image, dict) and isinstance(image.get("data_base64"), str)
            )
            if encoded_chars > MAX_TOTAL_IMAGE_BASE64_CHARS:
                raise ValueError("combined image data exceeds the 12 MiB limit")
        return value

    @model_validator(mode="after")
    def validate_action_images(self) -> SessionActionRequest:
        if self.images and self.action not in {"message", "soft_interrupt"}:
            raise ValueError("images are only supported for message actions")
        if self.attachment_ids and self.action not in {"message", "soft_interrupt"}:
            raise ValueError("attachment_ids are only supported for message actions")
        if len(set(self.attachment_ids)) != len(self.attachment_ids):
            raise ValueError("attachment_ids must be unique")
        if len(self.attachment_ids) + len(self.images) > MAX_ATTACHMENT_COUNT:
            raise ValueError("at most 10 total attachments may be sent")
        if self.action in {"message", "soft_interrupt"} and not self.content.strip() and not self.images and not self.attachment_ids:
            raise ValueError("message content or at least one attachment is required")
        total_bytes = sum(len(base64.b64decode(image.data_base64)) for image in self.images)
        if total_bytes > MAX_TOTAL_IMAGE_BYTES:
            raise ValueError("combined image data exceeds the 12 MiB limit")
        return self


class HandoffThread(APIModel):
    thread_url: str = ""
    thread_name: str = ""
    channel_name: str = ""
    guild_name: str = ""


class SessionActionResponse(APIModel):
    ok: bool
    session_id: str
    action: str
    delivery: str = ""
    detail: str | None = None
    deduplicated: bool = False
    client_op_id: str | None = None
    handoff: HandoffThread | None = None


class SessionCounts(APIModel):
    total: int = 0
    alive: int = 0


class SessionsResponse(APIModel):
    sessions: list[Session] = Field(default_factory=list)
    counts: SessionCounts
    # Opaque id of the listed summaries; changes only when a listed field changes.
    revision: str = ""
    fetched_at: int | None = None


class LoginRequest(APIModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)
    client: Literal["web", "device"]
    device_name: str | None = Field(default=None, max_length=200)


class LoginWebResponse(APIModel):
    username: str


class LoginDeviceResponse(APIModel):
    token: str


class UsageWindow(APIModel):
    input: int
    output: int
    total: int


class UsageWindows(APIModel):
    day: UsageWindow
    month: UsageWindow


class UsageCaps(APIModel):
    daily_tokens: int | None = None
    monthly_tokens: int | None = None


class MeResponse(APIModel):
    username: str
    usage: UsageWindows
    caps: UsageCaps


class DeviceInfo(APIModel):
    id: int
    name: str
    kind: Literal["web", "device"]
    created_at: str
    last_used_at: str | None = None


class GatewayFocusResponse(APIModel):
    session_id: str | None = None


class OkResponse(APIModel):
    ok: bool = True


class GoalSetRequest(APIModel):
    objective: str = Field(min_length=1, max_length=4000)
    max_turns: int = Field(default=20, ge=1, le=200)
    kickoff: bool = True


class GoalState(APIModel):
    session_id: str
    objective: str
    status: Literal["active", "paused", "met", "stopped", "failed"]
    turns: int = 0
    max_turns: int = 20
    last_verdict: str | None = None
    last_reason: str = ""
    judge_failures: int = 0
    judge_session_ids: list[str] = Field(default_factory=list)
    judging: bool = False
    created_at: int | None = None
    updated_at: int | None = None
