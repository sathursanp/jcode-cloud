import cliptonGraph from "../../mocks/clipton.json";
import jcodeGraph from "../../mocks/jcode.json";
import sessionsMock from "../../mocks/sessions.json";
import telemetryGraph from "../../mocks/telemetry.json";
import tokensMock from "../../mocks/tokens.json";
import usageMock from "../../mocks/usage.json";
import gatewayTokenMock from "../../mocks/gateway-token.json";
import healthMock from "../../mocks/health.json";
import sessionDetailMock from "../../mocks/session-detail.json";
import modelsMock from "../../mocks/models.json";

export type GraphName = "jcode" | "telemetry" | "clipton";
export type Timestamp = string | null;

export interface ProviderWindow {
  label: string;
  percent_used: number;
  percent_left: number;
  resets_at: Timestamp;
}

export interface ProviderUsage {
  id: string;
  name: string;
  kind: string;
  source: string;
  windows: ProviderWindow[];
  extra_info?: [string, unknown][];
  last_used: Timestamp;
}

export interface UsageResponse {
  providers: ProviderUsage[];
  fetched_at: string;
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

export interface TokenSeriesPoint {
  day: string;
  input: number;
  output: number;
}

export interface TokensResponse {
  totals: TokenTotals;
  series: TokenSeriesPoint[];
  fetched_at: string;
  /** Present once the backend lands reconcile semantics; absent in slice 1. */
  revision?: string;
  reconciling?: boolean;
}

export interface SessionSummary {
  id: string;
  parent_id?: string | null;
  short_name?: string;
  title: string;
  working_dir: string;
  provider?: string;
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

export interface TranscriptToolCall {
  id: string;
  name: string;
  intent?: string;
  input?: string;
  output?: string;
  error?: string | null;
  status: "streaming" | "running" | "succeeded" | "failed";
  spawned_session_id?: string | null;
}

export interface TranscriptMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  timestamp?: number | string | null;
  input_tokens?: number;
  reasoning?: string;
  tool_calls?: TranscriptToolCall[];
  isStreaming?: boolean;
  isQueued?: boolean;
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
  /** Present once the backend lands revision-aware responses; absent in slice 1. */
  revision?: string;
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
  content?: string;
  model?: string;
  effort?: string;
  urgent?: boolean;
  images?: Array<{ mime_type: string; data_base64: string }>;
}

export interface SessionActionResponse {
  ok: boolean;
  session_id: string;
  action: string;
  delivery: string;
  detail?: string | null;
}

export interface SessionsResponse {
  sessions: SessionSummary[];
  counts: { total: number; alive: number };
  fetched_at?: number;
  /** Present once the backend lands revision-aware responses; absent in slice 1. */
  revision?: string;
}

export interface GatewayTokenResponse {
  token: string;
  session_id: string | null;
  gateway_ws: string;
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

async function apiError(response: Response): Promise<ApiError> {
  let detail = "";
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") detail = body.detail;
  } catch {
    // Keep the status fallback when the server does not return JSON.
  }
  return new ApiError(response.status, detail || `API request failed (${response.status})`);
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/v2${path}`, {
    ...init,
    headers: { Accept: "application/json", ...(init?.headers ?? {}) },
  });

  if (!response.ok) {
    throw await apiError(response);
  }

  return response.json() as Promise<T>;
}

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

const mockGraphs: Record<GraphName, GraphResponse> = {
  jcode: jcodeGraph as GraphResponse,
  telemetry: telemetryGraph as GraphResponse,
  clipton: cliptonGraph as GraphResponse,
};
const mockCreatedSessions = new Map<string, SessionSummary>();

export const api = {
  health: () => (MOCKS_ENABLED ? Promise.resolve(healthMock as HealthResponse) : fetchJson<HealthResponse>("/health")),
  usage: () => (MOCKS_ENABLED ? Promise.resolve(usageMock as UsageResponse) : fetchJson<UsageResponse>("/usage")),
  tokens: () => (MOCKS_ENABLED ? Promise.resolve(tokensMock as TokensResponse) : fetchJson<TokensResponse>("/tokens")),
  sessions: (limit = 10, includeInternal = false) => {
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
      return Promise.resolve({
        sessions: allSessions.slice(0, limit),
        counts: {
          total: response.counts.total + workers.length + mockCreatedSessions.size,
          alive: response.counts.alive + workers.filter((worker) => worker.alive).length + [...mockCreatedSessions.values()].filter((session) => session.alive).length,
        },
      });
    }

    const query = new URLSearchParams({ limit: String(limit), include_internal: String(includeInternal) });
    return fetchJson<SessionsResponse>(`/sessions?${query.toString()}`);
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
      return Promise.resolve({ ok: true, session_id: sessionId, action: body.action, delivery: "mock" });
    }
    return fetchJson<SessionActionResponse>(`/sessions/${encodeURIComponent(sessionId)}/messages`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  },
  gatewayToken: () =>
    MOCKS_ENABLED
      ? Promise.resolve(gatewayTokenMock as GatewayTokenResponse)
      : fetchJson<GatewayTokenResponse>("/gateway-token", { method: "POST" }),
  graph: (name: GraphName) =>
    MOCKS_ENABLED ? Promise.resolve(mockGraphs[name]) : fetchJson<GraphResponse>(`/graphs/${name}`),
  brainPages,
  brainPage,
  brainPutPage,
  brainSearch,
  brainBacklinks,
  brainGraph,
};

export const mocksEnabled = MOCKS_ENABLED;
