import cliptonGraph from "../../mocks/clipton.json";
import jcodeGraph from "../../mocks/jcode.json";
import sessionsMock from "../../mocks/sessions.json";
import telemetryGraph from "../../mocks/telemetry.json";
import tokensMock from "../../mocks/tokens.json";
import usageMock from "../../mocks/usage.json";
import { redirectToLogin } from "@/lib/auth-redirect";
import gatewayFocusMock from "../../mocks/gateway-focus.json";
import healthMock from "../../mocks/health.json";
import sessionDetailMock from "../../mocks/session-detail.json";
import modelsMock from "../../mocks/models.json";

export type GraphName = "jcode" | "jcode-cloud" | "telemetry" | "clipton" | "clearbooks";
export type Timestamp = string | null;

export interface ProviderWindow {
  label: string;
  percent_used: number;
  percent_left: number;
  resets_at: Timestamp;
  /** Optional quota group, e.g. "Gemini Models". Windows sharing a group render together. */
  group?: string | null;
  /** Optional window kind: "weekly" | "5h". */
  window?: string | null;
}

export interface ProviderUsage {
  id: string;
  name: string;
  kind: string;
  source: string;
  windows: ProviderWindow[];
  extra_info?: [string, unknown][];
  last_used: Timestamp;
  missing?: boolean;
  error?: string | null;
}

export interface UsageResponse {
  providers: ProviderUsage[];
  fetched_at: string;
  error?: string | null;
}

export interface HealthResponse {
  status: string;
  version: string;
  uptime_secs: number;
}

export interface TokenTotals {
  input: number;
  output: number;
  cache_read: number;
  cache_creation: number;
}

export interface TokenProvider {
  label: string;
  input: number;
  output: number;
  cache_read?: number;
  uncached_input?: number;
  total?: number;
  turns?: number;
}

export interface TokenSeriesPoint {
  day: string;
  input: number;
  output: number;
  cache_read?: number;
  turns?: number;
  uncached_input?: number;
  by_provider?: TokenProvider[];
}

export interface TokensResponse {
  totals: TokenTotals;
  series: TokenSeriesPoint[];
  fetched_at: string;
  /** Snapshot id. An unchanged revision means the payload is identical, so callers can keep the previous object and skip re-rendering. */
  revision?: string;
  /** True while a background recompute is in flight; `totals`/`series` are then the previous snapshot. */
  reconciling?: boolean;
}

export interface SessionSummary {
  id: string;
  parent_id?: string | null;
  short_name?: string;
  title: string;
  working_dir: string;
  provider?: string;
  provider_label?: string;
  model?: string;
  reasoning_effort?: string;
  status: string;
  alive: boolean;
  last_active_at: number | Timestamp;
  created_at: Timestamp;
  is_internal: boolean;
  pid?: number | null;
  saved?: boolean;
}

export interface TranscriptImage {
  url: string;
  media_type: string;
}

export type GoalStatus = "active" | "paused" | "met" | "stopped" | "failed";

export interface SessionGoal {
  session_id: string;
  objective: string;
  status: GoalStatus;
  turns: number;
  max_turns: number;
  last_verdict?: "CONTINUE" | "STOP" | null;
  last_reason?: string;
  judging?: boolean;
  updated_at?: number | null;
}

export interface TranscriptToolCall {
  id: string;
  name: string;
  intent?: string;
  input?: string;
  output?: string;
  error?: string | null;
  status: "streaming" | "running" | "succeeded" | "failed";
  spawned_session_id?: string | null;
  images?: TranscriptImage[];
}

export interface TranscriptMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  display_role?: string | null;
  is_machine?: boolean | null;
  timestamp?: number | string | null;
  input_tokens?: number;
  reasoning?: string;
  tool_calls?: TranscriptToolCall[];
  images?: TranscriptImage[];
  isStreaming?: boolean;
  isQueued?: boolean;
}

export interface SessionAttachment {
  id: string;
  name: string;
  size: number;
  mime_type: string;
  state: "pending" | "sent";
}

export interface SessionTodoItem {
  id: string;
  content: string;
  status: string;
  priority?: string;
  confidence?: string;
  group?: string | null;
}

export interface SwarmWorkerSummary {
  id: string;
  short_name: string;
  label: string;
  title: string;
  status: string;
  alive: boolean;
  model: string;
  provider: string;
  working_dir: string;
  last_active_at: number | Timestamp;
  created_at: number | Timestamp;
  todos_completed: number;
  todos_total: number;
  todos?: SessionTodoItem[];
  output_tail?: string;
  parent_id?: string | null;
}

export interface SessionDetailResponse {
  session: SessionSummary;
  messages: TranscriptMessage[];
  todos: SessionTodoItem[];
  swarm_workers: SwarmWorkerSummary[];
  token_totals: { input: number; output: number };
  fetched_at: number;
  /** Only the windowed messages endpoint reports a revision today. */
  revision?: string;
}

/** Session metadata without the transcript: the inspector seed for a freshly opened session. */
export interface SessionMetaResponse {
  session: SessionSummary;
  todos: SessionTodoItem[];
  swarm_workers: SwarmWorkerSummary[];
  token_totals: { input: number; output: number };
  revision: string;
  fetched_at: number;
}

export interface MessagesWindowPage {
  /** Cursor for the page ending just before this window; null once the window reaches the transcript start. */
  next_older: string | null;
  /** Cursor anchored on the newest message in this window; echoes the request cursor when nothing is newer. */
  next_newer: string | null;
}

/** One window of a transcript from GET /sessions/{id}/messages. */
export interface SessionMessagesResponse {
  session: SessionSummary;
  /** Chronological window. A tool call and its result share one message, so windows never split them. */
  messages: TranscriptMessage[];
  page: MessagesWindowPage;
  revision: string;
  token_totals: { input: number; output: number };
  fetched_at: number;
}

export interface SessionMessagesQuery {
  limit?: number;
  /** Page ending just before this cursor. */
  before?: string | null;
  /** Messages strictly newer than this cursor. */
  after?: string | null;
  signal?: AbortSignal;
}

export interface ModelOption {
  id: string;
  model: string;
  provider: string;
  provider_label?: string;
  label: string;
  available: boolean;
  context_window?: number;
}

export interface ModelsResponse {
  selected_model: string;
  default_effort: string;
  efforts: string[];
  models: ModelOption[];
  fetched_at: number;
}

export interface SessionActionRequest {
  action: "message" | "soft_interrupt" | "cancel" | "set_model" | "set_reasoning_effort" | "compact" | "clear" | "rename" | "handoff";
  client_op_id?: string;
  content?: string;
  model?: string;
  effort?: string;
  urgent?: boolean;
  images?: Array<{ mime_type: string; data_base64: string }>;
  attachment_ids?: string[];
}

export interface SessionActionResponse {
  ok: boolean;
  session_id: string;
  action: string;
  delivery: string;
  detail?: string | null;
  deduplicated?: boolean;
  client_op_id?: string | null;
}

export interface SessionsResponse {
  sessions: SessionSummary[];
  counts: { total: number; alive: number };
  fetched_at?: number;
  /** Revision of the returned list; an unchanged revision means the loaded sessions are identical. */
  revision?: string;
}

export interface TokenUsageCounts {
  input: number;
  output: number;
  total: number;
}

/** `GET /auth/me`. A cap of `null` means unlimited. */
export interface AuthMeResponse {
  username: string;
  usage: { day: TokenUsageCounts; month: TokenUsageCounts };
  caps: { daily_tokens: number | null; monthly_tokens: number | null };
}

/** `GET /gateway/focus`: the session the gateway attaches to when a subscribe names none. */
export interface GatewayFocusResponse {
  session_id: string | null;
}

export interface AuthLoginResponse {
  username: string;
}

export interface AuthDevice {
  id: string | number;
  name: string;
  kind: string;
  created_at: string;
  last_used_at: string | null;
}

export interface GraphNode {
  id: string | number;
  label?: string;
  file?: string;
  degree?: number;
  source_file?: string;
  community?: string | number;
  community_name?: string;
  [key: string]: unknown;
}

export function nodeCommunity(node: GraphNode): string {
  if (typeof node.community_name === "string" && node.community_name.trim()) {
    return node.community_name.trim();
  }
  if (node.community !== undefined && node.community !== null && String(node.community).trim() !== "") {
    return String(node.community).trim();
  }
  return "(none)";
}

export interface GraphLink {
  source: string | number;
  target: string | number;
  [key: string]: unknown;
}

export interface GraphResponse {
  nodes: GraphNode[];
  links: GraphLink[];
  total_nodes?: number;
  total_links?: number;
  trimmed?: boolean;
  built_at_commit?: string;
}

export interface BrainPageSummary {
  path: string;
  mtime: number;
  size: number;
  tags: string[];
  title: string;
}

export interface BrainPage {
  path: string;
  content: string;
  revision: string;
  mtime: number;
  tags: string[];
  title: string;
}

export type BrainPutPageResponse = BrainPage;

export interface BrainSearchResult {
  path: string;
  snippet: string;
}

export interface BrainBacklink {
  path: string;
  snippet: string;
}

export interface BrainGraphResponse {
  nodes: { id: string; label: string }[];
  links: { source: string; target: string }[];
}

const MOCKS_ENABLED = process.env.NEXT_PUBLIC_MOCKS === "1";

const MOCK_MODELS: ModelOption[] = [
  { id: "openai-oauth:gpt-6-luna", model: "gpt-6-luna", provider: "openai-oauth", provider_label: "OpenAI", label: "GPT-6 Luna", available: true },
  { id: "zai:glm-5.3-flash", model: "glm-5.3-flash", provider: "zai", provider_label: "Z.AI", label: "GLM 5.3", available: true },
  { id: "deepseek:deepseek-flash", model: "deepseek-flash", provider: "deepseek", provider_label: "DeepSeek", label: "DeepSeek Flash", available: true },
];

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/** 409 `cursor_stale`: the cursor anchor was rewritten (compaction or /clear). Callers must reset to the newest window. */
export class CursorStaleError extends ApiError {
  readonly reset: boolean;

  constructor(detail: string, reset: boolean) {
    super(409, detail || "cursor_stale");
    this.name = "CursorStaleError";
    this.reset = reset;
  }
}

export function isCursorStale(reason: unknown): reason is CursorStaleError {
  return reason instanceof CursorStaleError;
}

async function apiError(response: Response): Promise<ApiError> {
  let detail = "";
  let reset = false;
  try {
    const body = (await response.json()) as { detail?: unknown; reset?: unknown };
    if (typeof body.detail === "string") detail = body.detail;
    reset = body.reset === true;
  } catch {
    // Keep the status fallback when the server does not return JSON.
  }
  if (response.status === 409 && (reset || detail === "cursor_stale")) {
    return new CursorStaleError(detail, reset);
  }
  return new ApiError(response.status, detail || `API request failed (${response.status})`);
}

interface RequestOptions {
  /** The login call itself answers 401 for bad credentials and must not bounce the page. */
  allowUnauthenticated?: boolean;
}

/** Throws the API error for a failed response. A 401 on any `/api/v2` call sends the browser to login first. */
async function failedResponse(response: Response, options: RequestOptions = {}): Promise<ApiError> {
  if (response.status === 401 && !options.allowUnauthenticated) redirectToLogin();
  return apiError(response);
}

async function fetchJson<T>(path: string, init?: RequestInit, options: RequestOptions = {}): Promise<T> {
  const response = await fetch(`/api/v2${path}`, {
    credentials: "same-origin",
    ...init,
    headers: { Accept: "application/json", ...(init?.headers ?? {}) },
  });

  if (!response.ok) {
    throw await failedResponse(response, options);
  }

  return response.json() as Promise<T>;
}

const MOCK_AUTH_ME: AuthMeResponse = {
  username: "admin",
  usage: {
    day: { input: 120_000, output: 30_000, total: 150_000 },
    month: { input: 2_400_000, output: 610_000, total: 3_010_000 },
  },
  caps: { daily_tokens: 2_000_000, monthly_tokens: null },
};

const MOCK_AUTH_DEVICES: AuthDevice[] = [
  { id: 1, name: "Mock browser", kind: "web", created_at: "2026-10-01T09:00:00Z", last_used_at: "2026-10-16T08:30:00Z" },
];

const authApi = {
  login: (username: string, password: string) =>
    MOCKS_ENABLED
      ? Promise.resolve<AuthLoginResponse>({ username })
      : fetchJson<AuthLoginResponse>("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password, client: "web" }),
      }, { allowUnauthenticated: true }),
  logout: () =>
    MOCKS_ENABLED
      ? Promise.resolve({ ok: true })
      : fetchJson<{ ok: boolean }>("/auth/logout", { method: "POST" }, { allowUnauthenticated: true }),
  me: () => (MOCKS_ENABLED ? Promise.resolve(MOCK_AUTH_ME) : fetchJson<AuthMeResponse>("/auth/me")),
  devices: () => (MOCKS_ENABLED ? Promise.resolve(MOCK_AUTH_DEVICES) : fetchJson<AuthDevice[]>("/auth/devices")),
  revokeDevice: (id: string | number) =>
    MOCKS_ENABLED
      ? Promise.resolve({ ok: true })
      : fetchJson<{ ok: boolean }>(`/auth/devices/${encodeURIComponent(String(id))}`, { method: "DELETE" }),
};

function encodeBrainPath(path: string): string {
  return path.split("/").map(encodeURIComponent).join("/");
}

export const brainPages = () => fetchJson<BrainPageSummary[]>("/brain/pages");

export const brainPage = (path: string) => fetchJson<BrainPage>(`/brain/pages/${encodeBrainPath(path)}`);

export const brainPutPage = (path: string, content: string, expectedRevision?: string) =>
  fetchJson<BrainPutPageResponse>(`/brain/pages/${encodeBrainPath(path)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content, ...(expectedRevision !== undefined ? { expected_revision: expectedRevision } : {}) }),
  });

export const brainSearch = (query: string) =>
  fetchJson<BrainSearchResult[]>(`/brain/search?${new URLSearchParams({ q: query }).toString()}`);

export const brainBacklinks = (path: string) =>
  fetchJson<BrainBacklink[]>(`/brain/backlinks/${encodeBrainPath(path)}`);

export const brainGraph = () => fetchJson<BrainGraphResponse>("/brain/graph");

const mockGraphs: Partial<Record<GraphName, GraphResponse>> = {
  jcode: jcodeGraph as GraphResponse,
  telemetry: telemetryGraph as GraphResponse,
  clipton: cliptonGraph as GraphResponse,
};
const mockCreatedSessions = new Map<string, SessionSummary>();

/** Default transcript window. Matches the API page maximum (100), as iOS does. */
export const DEFAULT_MESSAGE_WINDOW = 100;

/** Mocks serve a single window with no cursors, so nothing pretends to paginate offline. */
function mockMessagesWindow(sessionId: string, limit: number): SessionMessagesResponse {
  const mock = sessionDetailMock as SessionDetailResponse;
  const known = sessionId === mock.session.id;
  return {
    session: known ? mock.session : { ...mock.session, id: sessionId, short_name: sessionId, title: "New session" },
    messages: known ? mock.messages.slice(-limit) : [],
    page: { next_older: null, next_newer: null },
    revision: "mock",
    token_totals: known ? mock.token_totals : { input: 0, output: 0 },
    fetched_at: Math.floor(Date.now() / 1000),
  };
}

export const api = {
  health: () => (MOCKS_ENABLED ? Promise.resolve(healthMock as HealthResponse) : fetchJson<HealthResponse>("/health")),
  usage: () => (MOCKS_ENABLED ? Promise.resolve(usageMock as UsageResponse) : fetchJson<UsageResponse>("/usage")),
  /** `refresh` asks the API to rebuild its cached snapshot in the background; the call itself still returns the current one. */
  tokens: (refresh = false) => (MOCKS_ENABLED ? Promise.resolve(tokensMock as TokensResponse) : fetchJson<TokensResponse>(refresh ? "/tokens?refresh=1" : "/tokens")),
  /** `query` filters server-side across session id, title, short name and working dir. */
  sessions: (limit = 10, includeInternal = false, query = "") => {
    if (MOCKS_ENABLED) {
      const response = sessionsMock as SessionsResponse;
      const workers = (sessionDetailMock as SessionDetailResponse).swarm_workers.map((worker) => ({
        ...((sessionDetailMock as SessionDetailResponse).session),
        id: worker.id,
        parent_id: worker.parent_id ?? (sessionDetailMock as SessionDetailResponse).session.id,
        short_name: worker.short_name,
        title: worker.title,
        status: worker.status,
        alive: worker.alive,
        model: worker.model,
        working_dir: worker.working_dir,
      }));
      const allSessions = [...mockCreatedSessions.values(), ...response.sessions, ...workers].filter((session) => includeInternal || !session.is_internal);
      const needle = query.trim().toLowerCase();
      const matches = needle ? allSessions.filter((session) => [session.id, session.title, session.short_name, session.working_dir].some((value) => value?.toLowerCase().includes(needle))) : allSessions;
      return Promise.resolve({
        sessions: matches.slice(0, limit),
        counts: {
          total: needle ? matches.length : response.counts.total + workers.length + mockCreatedSessions.size,
          alive: needle ? matches.filter((session) => session.alive).length : response.counts.alive + workers.filter((worker) => worker.alive).length + [...mockCreatedSessions.values()].filter((session) => session.alive).length,
        },
      });
    }

    const search = new URLSearchParams({ limit: String(limit), include_internal: String(includeInternal) });
    if (query.trim()) search.set("query", query.trim());
    return fetchJson<SessionsResponse>(`/sessions?${search.toString()}`);
  },
  /** Windowed transcript. Throws CursorStaleError (resettable) when a cursor anchor is gone. */
  sessionMessages: (sessionId: string, options: SessionMessagesQuery = {}) => {
    if (MOCKS_ENABLED) return Promise.resolve(mockMessagesWindow(sessionId, options.limit ?? DEFAULT_MESSAGE_WINDOW));
    const search = new URLSearchParams({ limit: String(options.limit ?? DEFAULT_MESSAGE_WINDOW) });
    if (options.before) search.set("before", options.before);
    if (options.after) search.set("after", options.after);
    return fetchJson<SessionMessagesResponse>(`/sessions/${encodeURIComponent(sessionId)}/messages?${search.toString()}`, { signal: options.signal });
  },
  /** Inspector seed: same shapes as the detail endpoint, without the transcript. */
  sessionMeta: (sessionId: string, signal?: AbortSignal) => {
    if (MOCKS_ENABLED) {
      const mock = sessionDetailMock as SessionDetailResponse;
      const known = sessionId === mock.session.id;
      return Promise.resolve({
        session: known ? mock.session : { ...mock.session, id: sessionId, short_name: sessionId, title: "New session" },
        todos: known ? mock.todos : [],
        swarm_workers: known ? mock.swarm_workers : [],
        token_totals: known ? mock.token_totals : { input: 0, output: 0 },
        revision: "mock",
        fetched_at: Math.floor(Date.now() / 1000),
      } as SessionMetaResponse);
    }
    return fetchJson<SessionMetaResponse>(`/sessions/${encodeURIComponent(sessionId)}/meta`, { signal });
  },
  session: (sessionId: string, signal?: AbortSignal) => {
    if (MOCKS_ENABLED) {
      const mock = sessionDetailMock as SessionDetailResponse;
      const worker = mock.swarm_workers.find((item) => item.id === sessionId);
      const summary = (sessionsMock as SessionsResponse).sessions.find((item) => item.id === sessionId) ?? mockCreatedSessions.get(sessionId) ?? (worker ? {
        ...mock.session,
        id: worker.id,
        parent_id: worker.parent_id ?? mock.session.id,
        short_name: worker.short_name,
        title: worker.title,
        status: worker.status,
        alive: worker.alive,
        model: worker.model,
        working_dir: worker.working_dir,
      } : undefined);
      return Promise.resolve({
        ...mock,
        session: summary ?? { ...mock.session, id: sessionId, short_name: sessionId, title: "New session", status: "New", alive: true },
        messages: worker ? [{ id: `worker-${worker.id}`, role: "assistant" as const, content: worker.output_tail ?? "Worker session transcript is ready.", timestamp: worker.last_active_at }] : sessionId === mock.session.id ? mock.messages : [],
        todos: worker ? worker.todos ?? [] : sessionId === mock.session.id ? mock.todos : [],
        swarm_workers: worker || sessionId !== mock.session.id ? [] : mock.swarm_workers,
        token_totals: sessionId === mock.session.id ? mock.token_totals : { input: 0, output: 0 },
      });
    }
    return fetchJson<SessionDetailResponse>(`/sessions/${encodeURIComponent(sessionId)}`, { signal });
  },
  models: () =>
    MOCKS_ENABLED ? Promise.resolve({ ...(modelsMock as ModelsResponse), models: MOCK_MODELS }) : fetchJson<ModelsResponse>("/models"),
  createSession: (body: { working_dir?: string; title?: string } = {}) => {
    if (MOCKS_ENABLED) {
      const session_id = `session_chat_${Date.now()}`;
      const working_dir = body.working_dir ?? "/home/ubuntu/jcode";
      mockCreatedSessions.set(session_id, {
        id: session_id,
        short_name: "chat",
        title: body.title || "New session",
        working_dir,
        provider: "openai-oauth",
        model: "gpt-6-luna",
        reasoning_effort: "max",
        status: "New",
        alive: true,
        last_active_at: Date.now(),
        created_at: new Date().toISOString(),
        is_internal: false,
      });
      return Promise.resolve({ session_id, working_dir });
    }
    return fetchJson<{ session_id: string; working_dir: string }>("/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  },
  sessionAction: (sessionId: string, body: SessionActionRequest): Promise<SessionActionResponse> => {
    if (MOCKS_ENABLED) {
      return Promise.resolve({ ok: true, session_id: sessionId, action: body.action, delivery: "mock", deduplicated: false, client_op_id: body.client_op_id ?? null });
    }
    return fetchJson<SessionActionResponse>(`/sessions/${encodeURIComponent(sessionId)}/messages`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  },
  uploadAttachment: (sessionId: string, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return fetchJson<SessionAttachment>(`/sessions/${encodeURIComponent(sessionId)}/attachments`, { method: "POST", body });
  },
  sessionAttachments: (sessionId: string, signal?: AbortSignal) =>
    fetchJson<{ attachments: SessionAttachment[] }>(`/sessions/${encodeURIComponent(sessionId)}/attachments`, { signal, cache: "no-store" }),
  attachmentInlineUrl: (sessionId: string, id: string) =>
    `/api/v2/sessions/${encodeURIComponent(sessionId)}/attachments/${encodeURIComponent(id)}/inline`,
  goal: (sessionId: string) =>
    MOCKS_ENABLED ? Promise.resolve(null) : fetchJson<SessionGoal | null>(`/sessions/${encodeURIComponent(sessionId)}/goal`, { cache: "no-store" }),
  setGoal: (sessionId: string, objective: string, maxTurns?: number) =>
    fetchJson<SessionGoal>(`/sessions/${encodeURIComponent(sessionId)}/goal`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ objective, ...(maxTurns ? { max_turns: maxTurns } : {}) }),
    }),
  pauseGoal: (sessionId: string) =>
    fetchJson<SessionGoal>(`/sessions/${encodeURIComponent(sessionId)}/goal/pause`, { method: "POST" }),
  resumeGoal: (sessionId: string) =>
    fetchJson<SessionGoal>(`/sessions/${encodeURIComponent(sessionId)}/goal/resume`, { method: "POST" }),
  clearGoal: (sessionId: string) =>
    fetchJson<{ ok: boolean; deleted: boolean }>(`/sessions/${encodeURIComponent(sessionId)}/goal`, { method: "DELETE" }),
  attachmentDownloadUrl: (sessionId: string, id: string) =>
    `/api/v2/sessions/${encodeURIComponent(sessionId)}/attachments/${encodeURIComponent(id)}/download`,
  deleteAttachment: async (sessionId: string, id: string) => {
    const response = await fetch(`/api/v2/sessions/${encodeURIComponent(sessionId)}/attachments/${encodeURIComponent(id)}?confirmed=true`, { method: "DELETE", credentials: "same-origin" });
    if (!response.ok) throw await failedResponse(response);
  },
  gatewayFocus: () =>
    MOCKS_ENABLED
      ? Promise.resolve(gatewayFocusMock as GatewayFocusResponse)
      : fetchJson<GatewayFocusResponse>("/gateway/focus"),
  auth: authApi,
  graph: (name: GraphName) =>
    MOCKS_ENABLED
      ? Promise.resolve(mockGraphs[name] ?? { nodes: [], links: [] })
      : fetchJson<GraphResponse>(`/graphs/${name}`),
  brainPages,
  brainPage,
  brainPutPage,
  brainSearch,
  brainBacklinks,
  brainGraph,
};

export const mocksEnabled = MOCKS_ENABLED;
