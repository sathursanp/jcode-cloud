"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  mocksEnabled,
  type ModelOption,
  type ModelsResponse,
  type SessionActionRequest,
  type SessionActionResponse,
  type SessionDetailResponse,
  type SessionSummary,
  type SessionTodoItem,
  type SwarmWorkerSummary,
  type TranscriptMessage,
  type TranscriptToolCall,
} from "@/lib/api";

export type ChatConnection = "connecting" | "connected" | "offline" | "mock";
export type TurnPhase = "idle" | "thinking" | "streaming" | "offline" | string;

interface GatewayEvent {
  type?: unknown;
  [key: string]: unknown;
}

interface ChatState {
  detail: SessionDetailResponse | null;
  error: string;
  connection: ChatConnection;
  phase: TurnPhase;
  isProcessing: boolean;
  liveWorkers: SwarmWorkerSummary[];
  swarmPlan: unknown;
  availableModels: ModelOption[];
  selectedModel: string;
  defaultEffort: string;
  notice: string;
}

const INITIAL_STATE: ChatState = {
  detail: null,
  error: "",
  connection: mocksEnabled ? "mock" : "connecting",
  phase: "idle",
  isProcessing: false,
  liveWorkers: [],
  swarmPlan: null,
  availableModels: [],
  selectedModel: "",
  defaultEffort: "max",
  notice: "",
};

// Bounded in-memory cache: last 5 sessions, newest 200 messages each. Nothing is persisted.
const DETAIL_CACHE_SESSIONS = 5;
const DETAIL_CACHE_MESSAGES = 200;
const detailCache = new Map<string, SessionDetailResponse>();

function readCachedDetail(sessionId: string): SessionDetailResponse | null {
  const cached = detailCache.get(sessionId) ?? null;
  if (cached) {
    detailCache.delete(sessionId);
    detailCache.set(sessionId, cached);
  }
  return cached;
}

function writeCachedDetail(sessionId: string, detail: SessionDetailResponse) {
  detailCache.delete(sessionId);
  detailCache.set(sessionId, { ...detail, messages: detail.messages.slice(-DETAIL_CACHE_MESSAGES) });
  while (detailCache.size > DETAIL_CACHE_SESSIONS) {
    detailCache.delete(detailCache.keys().next().value as string);
  }
}

function asText(value: unknown): string {
  if (typeof value === "string") return value;
  if (value === null || value === undefined) return "";
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function eventText(message: GatewayEvent, ...keys: string[]): string {
  for (const key of keys) {
    const value = message[key];
    if (typeof value === "string" && value) return value;
  }
  return "";
}

function makeId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
}

function stripTranscriptionPrefix(content: string): string {
  return content.replace(/^\[transcription\]\s*/i, "");
}

function mergeOptimisticUserMessages(fetched: TranscriptMessage[], current: TranscriptMessage[], isProcessing: boolean): TranscriptMessage[] {
  const messages = fetched.map((message) => message.role === "user" ? { ...message, content: stripTranscriptionPrefix(message.content) } : message);
  if (!isProcessing) return messages;

  const persistedCounts = new Map<string, number>();
  messages.filter((message) => message.role === "user").forEach((message) => {
    const key = message.content.trim();
    persistedCounts.set(key, (persistedCounts.get(key) ?? 0) + 1);
  });
  const optimistic: TranscriptMessage[] = [];
  current.filter((message) => message.id.startsWith("local-user-") && message.role === "user").forEach((message) => {
    const content = stripTranscriptionPrefix(message.content);
    const key = content.trim();
    const count = persistedCounts.get(key) ?? 0;
    if (count) persistedCounts.set(key, count - 1);
    else optimistic.push({ ...message, content });
  });
  return [...messages, ...optimistic];
}

function workerFromEvent(value: unknown, parentId: string): SwarmWorkerSummary | null {
  if (!value || typeof value !== "object") return null;
  const member = value as Record<string, unknown>;
  const id = asText(member.id ?? member.session_id ?? member.sessionId);
  if (!id) return null;
  const todos = Array.isArray(member.todos) ? member.todos as SessionTodoItem[] : undefined;
  const runtime = member.runtime && typeof member.runtime === "object" ? member.runtime as Record<string, unknown> : null;
  const todoProgress = Array.isArray(member.todo_progress) && member.todo_progress.length >= 2 ? member.todo_progress : [];
  return {
    id,
    short_name: asText(member.short_name ?? member.friendly_name) || id,
    label: asText(member.label ?? member.task_label ?? member.role) || "swarm worker",
    title: asText(member.title) || asText(member.label ?? member.task_label) || id,
    status: asText(member.status) || "running",
    alive: typeof member.alive === "boolean" ? member.alive : !/completed|failed|stopped/i.test(asText(member.status)),
    model: asText(member.model ?? member.provider_model ?? runtime?.model),
    provider: asText(member.provider ?? member.provider_name ?? runtime?.provider),
    working_dir: asText(member.working_dir),
    last_active_at: (member.last_active_at ?? Date.now()) as number | string,
    created_at: (member.created_at ?? Date.now()) as number | string,
    todos_completed: Number(member.todos_completed ?? todoProgress[0] ?? todos?.filter((todo) => todo.status === "completed").length ?? 0),
    todos_total: Number(member.todos_total ?? todoProgress[1] ?? todos?.length ?? 0),
    todos,
    output_tail: asText(member.output_tail ?? member.detail ?? member.last_output),
    parent_id: asText(member.report_back_to_session_id ?? member.parent_id ?? member.parent_session_id) || parentId,
  };
}

function spawnedSessionId(message: GatewayEvent, output: string): string | null {
  const direct = eventText(message, "spawned_session_id", "child_session_id", "session_id");
  if (direct && direct !== asText(message.session_id)) return direct;
  try {
    const parsed = JSON.parse(output) as Record<string, unknown>;
    const value = parsed.spawned_session_id ?? parsed.session_id ?? parsed.child_session_id;
    if (typeof value === "string") return value;
  } catch {
    // Tool output is usually plain text, so fall through to the id pattern.
  }
  return output.match(/session_[a-z0-9-]+_\d+/i)?.[0] ?? null;
}

function appendOrUpdateAssistant(messages: TranscriptMessage[], patch: Partial<TranscriptMessage>): TranscriptMessage[] {
  const index = [...messages].reverse().findIndex((item) => item.role === "assistant" && item.isStreaming);
  const actualIndex = index < 0 ? -1 : messages.length - 1 - index;
  if (actualIndex < 0) {
    return [...messages, { id: makeId("live-assistant"), role: "assistant", content: "", isStreaming: true, ...patch }];
  }
  return messages.map((item, i) => i === actualIndex ? { ...item, ...patch } : item);
}

function mergeWorkers(...groups: SwarmWorkerSummary[][]): SwarmWorkerSummary[] {
  const workers = new Map<string, SwarmWorkerSummary>();
  for (const group of groups) {
    for (const worker of group) workers.set(worker.id, { ...workers.get(worker.id), ...worker });
  }
  return [...workers.values()];
}

export function useSessionChat(sessionId: string | null, sessionHint?: SessionSummary | null) {
  const [state, setState] = useState<ChatState>(INITIAL_STATE);
  const socketRef = useRef<WebSocket | null>(null);
  const mountedRef = useRef(false);
  const reconnectTimerRef = useRef<number | null>(null);
  const reconnectDelayRef = useRef(1000);
  const stateRef = useRef(state);
  const sessionIdRef = useRef(sessionId);
  const fetchSeqRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  stateRef.current = state;
  sessionIdRef.current = sessionId;

  const refresh = useCallback(async () => {
    if (!sessionId) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const seq = ++fetchSeqRef.current;
    try {
      const detail = await api.session(sessionId, controller.signal);
      if (!mountedRef.current || sessionIdRef.current !== sessionId || seq !== fetchSeqRef.current) return;
      writeCachedDetail(sessionId, detail);
      setState((current) => {
        const messages = mergeOptimisticUserMessages(detail.messages, current.detail?.messages ?? [], current.isProcessing);
        return {
          ...current,
          detail: { ...detail, messages },
          error: "",
          isProcessing: current.isProcessing || detail.messages.some((item) => item.isStreaming) || /processing|running|thinking|streaming/i.test(detail.session.status),
          liveWorkers: mergeWorkers(detail.swarm_workers ?? [], current.liveWorkers),
        };
      });
    } catch (reason) {
      if (controller.signal.aborted) return;
      if (!mountedRef.current || sessionIdRef.current !== sessionId) return;
      setState((current) => ({ ...current, error: reason instanceof Error ? reason.message : "Unable to load session" }));
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
    }
  }, [sessionId]);

  useEffect(() => {
    mountedRef.current = true;
    setState({ ...INITIAL_STATE, connection: mocksEnabled ? "mock" : "connecting" });
    if (sessionId) {
      const cached = readCachedDetail(sessionId);
      if (cached) setState((current) => ({ ...current, detail: cached }));
      void refresh();
    }
    void api.models().then((models: ModelsResponse) => {
      if (mountedRef.current) setState((current) => ({ ...current, availableModels: models.models, selectedModel: models.selected_model, defaultEffort: models.default_effort }));
    }).catch(() => undefined);
    return () => {
      mountedRef.current = false;
      abortRef.current?.abort();
      abortRef.current = null;
    };
  }, [sessionId, refresh]);

  const handleEvent = useCallback((message: GatewayEvent) => {
    const type = asText(message.type);
    if (type === "ack" || type === "session") {
      setState((current) => ({ ...current, connection: "connected" }));
      return;
    }
    if (type === "history") {
      const activity = message.activity && typeof message.activity === "object" ? message.activity as Record<string, unknown> : null;
      const busy = Boolean(activity?.is_processing);
      const activeTool = asText(activity?.current_tool_name);
      const providerModel = asText(message.provider_model);
      const effort = asText(message.reasoning_effort);
      setState((current) => ({
        ...current,
        isProcessing: busy,
        phase: busy ? (activeTool ? "running " + activeTool : "streaming") : "idle",
        ...(providerModel ? { selectedModel: providerModel } : {}),
        detail: current.detail ? {
          ...current.detail,
          session: {
            ...current.detail.session,
            ...(providerModel ? { model: providerModel } : {}),
            ...(effort ? { reasoning_effort: effort } : {}),
          },
        } : current.detail,
      }));
      void refresh();
      return;
    }
    if (type === "text_delta" || type === "text_replace" || type === "reasoning_delta" || type === "reasoning_done") {
      const text = eventText(message, "delta", "text", "content", "reasoning");
      const delta = type === "text_delta" || type === "text_replace" ? stripTranscriptionPrefix(text) : text;
      setState((current) => {
        if (!current.detail) return current;
        const messages = current.detail.messages;
        const target = [...messages].reverse().find((item) => item.role === "assistant" && item.isStreaming);
        const patch: Partial<TranscriptMessage> = {};
        if (type === "reasoning_delta" || type === "reasoning_done") {
          patch.reasoning = type === "reasoning_delta" ? `${target?.reasoning ?? ""}${delta}` : delta || target?.reasoning;
        } else {
          patch.content = type === "text_replace" ? delta : `${target?.content ?? ""}${delta}`;
        }
        patch.isStreaming = type !== "reasoning_done";
        return { ...current, phase: type === "reasoning_delta" ? "thinking" : "streaming", isProcessing: true, detail: { ...current.detail, messages: appendOrUpdateAssistant(messages, patch) } };
      });
      return;
    }
    if (type === "tool_start" || type === "tool_input" || type === "tool_exec" || type === "tool_done") {
      const name = eventText(message, "name", "tool") || "tool";
      const id = eventText(message, "tool_call_id", "call_id", "id") || `${name}-${Date.now()}`;
      const input = asText(message.input ?? message.arguments ?? message.args);
      const output = asText(message.output ?? message.result ?? message.detail);
      const error = asText(message.error);
      const workerId = spawnedSessionId(message, output);
      const patchCall: TranscriptToolCall = {
        id,
        name,
        intent: eventText(message, "intent", "summary", "detail"),
        input,
        output: type === "tool_exec" || type === "tool_done" ? output : undefined,
        error: error || null,
        status: type === "tool_done" ? (error ? "failed" : "succeeded") : type === "tool_start" ? "running" : "streaming",
        spawned_session_id: name === "swarm" || workerId ? workerId : null,
      };
      setState((current) => {
        if (!current.detail) return current;
        const messages = current.detail.messages;
        const assistant = [...messages].reverse().find((item) => item.role === "assistant" && item.isStreaming);
        const calls = assistant?.tool_calls ?? [];
        const existing = calls.find((call) => call.id === id || call.name === name && call.status !== "succeeded" && call.status !== "failed");
        const nextCall = existing ? { ...existing, ...patchCall, id: existing.id } : patchCall;
        const nextCalls = existing ? calls.map((call) => call.id === existing.id ? nextCall : call) : [...calls, nextCall];
        const nextMessages = appendOrUpdateAssistant(messages, { tool_calls: nextCalls });
        return { ...current, phase: type === "tool_done" ? "thinking" : `running ${name}`, isProcessing: true, detail: { ...current.detail, messages: nextMessages } };
      });
      return;
    }
    if (type === "message_end" || type === "done" || type === "interrupted") {
      setState((current) => ({
        ...current,
        phase: "idle",
        isProcessing: false,
        detail: current.detail ? {
          ...current.detail,
          messages: current.detail.messages.map((item) => item.isStreaming ? { ...item, isStreaming: false } : item),
        } : null,
      }));
      void refresh();
      return;
    }
    if (type === "error") {
      const error = eventText(message, "message", "detail") || "Gateway reported an error";
      setState((current) => ({ ...current, error, phase: "idle", isProcessing: false }));
      return;
    }
    if (type === "status_detail" || type === "connection_phase") {
      const detail = eventText(message, "detail", "phase", "status");
      setState((current) => ({ ...current, phase: detail || current.phase, isProcessing: /thinking|stream|running/i.test(detail) || current.isProcessing }));
      return;
    }
    if (type === "tokens") {
      const input = Number(message.input ?? message.input_tokens ?? 0);
      const output = Number(message.output ?? message.output_tokens ?? 0);
      setState((current) => current.detail ? { ...current, detail: { ...current.detail, token_totals: { input: current.detail.token_totals.input + input, output: current.detail.token_totals.output + output } } } : current);
      return;
    }
    if (type === "model_changed" || type === "reasoning_effort_changed") {
      const value = eventText(message, "model", "selected_model", "effort", "reasoning_effort");
      setState((current) => current.detail ? {
        ...current,
        ...(type === "model_changed" ? { selectedModel: value } : {}),
        detail: { ...current.detail, session: { ...current.detail.session, ...(type === "model_changed" ? { model: value } : { reasoning_effort: value }) } },
      } : current);
      return;
    }
    if (type === "swarm_status" || type === "comm_members") {
      const members = Array.isArray(message.members) ? message.members : Array.isArray(message.workers) ? message.workers : [];
      const workers = members.filter((item) => {
        if (!item || typeof item !== "object") return false;
        const member = item as Record<string, unknown>;
        const parent = asText(member.report_back_to_session_id ?? member.parent_id ?? member.parent_session_id);
        const memberId = asText(member.id ?? member.session_id ?? member.sessionId);
        return memberId !== sessionId && (parent === sessionId || stateRef.current.detail?.swarm_workers.some((worker) => worker.id === memberId));
      }).map((item) => workerFromEvent(item, sessionId ?? "")).filter((item): item is SwarmWorkerSummary => item !== null);
      setState((current) => ({ ...current, liveWorkers: mergeWorkers(current.liveWorkers, workers) }));
      return;
    }
    if (type === "swarm_plan") {
      setState((current) => ({ ...current, swarmPlan: message.plan ?? message.items ?? message.nodes ?? message }));
      return;
    }
    if (type === "notification" || type === "compaction" || type === "soft_interrupt_injected") {
      const notice = eventText(message, "detail", "message", "url", "thread_url", "text") || type.replaceAll("_", " ");
      setState((current) => ({ ...current, notice }));
    }
  }, [refresh, sessionId]);

  useEffect(() => {
    if (!sessionId || mocksEnabled) {
      if (mocksEnabled) setState((current) => ({ ...current, connection: "mock", phase: "idle" }));
      return;
    }
    let stopped = false;
    const close = () => {
      if (reconnectTimerRef.current !== null) window.clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
      if (socketRef.current) {
        socketRef.current.onclose = null;
        socketRef.current.close();
        socketRef.current = null;
      }
    };
    const connect = async () => {
      close();
      setState((current) => ({ ...current, connection: "connecting" }));
      try {
        const credentials = await api.gatewayToken();
        if (stopped) return;
        const socketUrl = new URL(`ws://${window.location.hostname}:7643/ws`);
        socketUrl.searchParams.set("token", credentials.token);
        const socket = new WebSocket(socketUrl.toString());
        socketRef.current = socket;
        socket.onopen = () => {
          reconnectDelayRef.current = 1000;
          setState((current) => ({ ...current, connection: "connected" }));
          const workingDir = stateRef.current.detail?.session.working_dir || sessionHint?.working_dir || "/home/ubuntu";
          socket.send(JSON.stringify({ type: "subscribe", id: 1, working_dir: workingDir, target_session_id: sessionId, allow_session_takeover: false, crash_on_disconnect: false }));
          socket.send(JSON.stringify({ type: "get_history", id: 2 }));
          socket.send(JSON.stringify({ type: "comm_list", id: 3, session_id: sessionId }));
        };
        socket.onmessage = (event) => {
          try { handleEvent(JSON.parse(event.data) as GatewayEvent); } catch { /* Ignore malformed gateway frames. */ }
        };
        socket.onerror = () => setState((current) => ({ ...current, connection: "offline" }));
        socket.onclose = () => {
          if (stopped) return;
          socketRef.current = null;
          setState((current) => ({ ...current, connection: "offline", phase: current.isProcessing ? current.phase : "offline" }));
          reconnectTimerRef.current = window.setTimeout(() => void connect(), reconnectDelayRef.current);
          reconnectDelayRef.current = Math.min(reconnectDelayRef.current * 2, 15000);
        };
      } catch {
        if (stopped) return;
        setState((current) => ({ ...current, connection: "offline", phase: current.isProcessing ? current.phase : "offline" }));
        reconnectTimerRef.current = window.setTimeout(() => void connect(), reconnectDelayRef.current);
        reconnectDelayRef.current = Math.min(reconnectDelayRef.current * 2, 15000);
      }
    };
    void connect();
    return () => {
      stopped = true;
      close();
    };
  }, [handleEvent, sessionId, sessionHint?.working_dir]);

  const runAction = useCallback(async (request: SessionActionRequest): Promise<SessionActionResponse | null> => {
    if (!sessionId) return null;
    try {
      const response = await api.sessionAction(sessionId, request);
      if (request.action === "message" || request.action === "soft_interrupt") {
        const queued = request.action === "soft_interrupt";
        const userMessage: TranscriptMessage = { id: makeId("local-user"), role: "user", content: request.content ?? "", timestamp: Date.now(), ...(queued ? { isQueued: true } : {}) };
        setState((current) => ({
          ...current,
          error: "",
          phase: queued ? current.phase : "thinking",
          isProcessing: true,
          detail: current.detail ? { ...current.detail, messages: [...current.detail.messages, userMessage] } : current.detail,
        }));
      } else if (request.action === "set_model" || request.action === "set_reasoning_effort" || request.action === "rename") {
        setState((current) => current.detail ? {
          ...current,
          ...(request.action === "set_model" && request.model ? { selectedModel: request.model } : {}),
          detail: { ...current.detail, session: { ...current.detail.session,
            ...(request.action === "set_model" && request.model ? { model: request.model } : {}),
            ...(request.action === "set_reasoning_effort" && request.effort ? { reasoning_effort: request.effort } : {}),
            ...(request.action === "rename" && request.content ? { title: request.content } : {}),
          } },
        } : current);
      } else if (request.action === "clear") {
        setState((current) => current.detail ? { ...current, detail: { ...current.detail, messages: [] } } : current);
      } else if (request.action === "cancel") {
        setState((current) => ({ ...current, isProcessing: false, phase: "idle", detail: current.detail ? { ...current.detail, messages: current.detail.messages.filter((item) => !item.isQueued) } : current.detail }));
      }
      if (request.action === "handoff" && response.detail) setState((current) => ({ ...current, notice: response.detail ?? "" }));
      return response;
    } catch (reason) {
      const error = reason instanceof Error ? reason.message : "Unable to send session action";
      setState((current) => ({ ...current, error }));
      throw reason;
    }
  }, [sessionId]);

  const sendMessage = useCallback((content: string, images?: SessionActionRequest["images"]) => runAction({ action: stateRef.current.isProcessing ? "soft_interrupt" : "message", content, ...(images?.length ? { images } : {}) }), [runAction]);
  const setModel = useCallback((model: string) => runAction({ action: "set_model", model }), [runAction]);
  const setReasoningEffort = useCallback((effort: string) => runAction({ action: "set_reasoning_effort", effort }), [runAction]);
  const cancelQueued = useCallback((messageId: string) => {
    void runAction({ action: "cancel", content: messageId });
  }, [runAction]);

  return {
    ...state,
    detail: state.detail ?? null,
    session: state.detail?.session ?? sessionHint ?? null,
    messages: state.detail?.messages ?? [],
    todos: state.detail?.todos ?? [],
    swarmWorkers: mergeWorkers(state.detail?.swarm_workers ?? [], state.liveWorkers),
    tokenTotals: state.detail?.token_totals ?? { input: 0, output: 0 },
    refresh,
    runAction,
    sendMessage,
    setModel,
    setReasoningEffort,
    cancelQueued,
  };
}
