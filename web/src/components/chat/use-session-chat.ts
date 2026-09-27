"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  isCursorStale,
  mocksEnabled,
  DEFAULT_MESSAGE_WINDOW,
  type MessagesWindowPage,
  type ModelOption,
  type ModelsResponse,
  type SessionActionRequest,
  type SessionActionResponse,
  type SessionDetailResponse,
  type SessionMessagesResponse,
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
  /** True until the inspector metadata read settles; worker and todo counts are partial before that. */
  metadataLoading: boolean;
  /** True when that read failed, so the inspector can say so instead of claiming there is nothing. */
  metadataError: boolean;
  /** True while the loaded window has a page before it. */
  hasOlder: boolean;
  loadingOlder: boolean;
  /** Increments on every prepend, so the view can re-anchor the scroll position. */
  olderToken: number;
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
  metadataLoading: false,
  metadataError: false,
  hasOlder: false,
  loadingOlder: false,
  olderToken: 0,
};

// Bounded in-memory cache: last 5 sessions, newest 200 messages each. Nothing is persisted.
const DETAIL_CACHE_SESSIONS = 5;
const DETAIL_CACHE_MESSAGES = 200;
/** Delta pages pulled in one sync before falling back to a fresh window. */
const DELTA_MAX_PAGES = 3;
const TRANSCRIPT_STREAM_EVENTS = new Set([
  "text_delta", "text_replace", "reasoning_delta", "reasoning_done", "tool_start", "tool_input", "tool_exec", "tool_done",
  "message_end", "done", "interrupted", "history", "tokens", "model_changed", "reasoning_effort_changed",
]);

interface CachedChat {
  detail: SessionDetailResponse;
  page: MessagesWindowPage;
}

const detailCache = new Map<string, CachedChat>();

function readCachedChat(sessionId: string): CachedChat | null {
  const cached = detailCache.get(sessionId) ?? null;
  if (cached) {
    detailCache.delete(sessionId);
    detailCache.set(sessionId, cached);
  }
  return cached;
}

function writeCachedChat(sessionId: string, chat: CachedChat) {
  const messages = chat.detail.messages.length > DETAIL_CACHE_MESSAGES ? chat.detail.messages.slice(-DETAIL_CACHE_MESSAGES) : chat.detail.messages;
  detailCache.delete(sessionId);
  detailCache.set(sessionId, { detail: { ...chat.detail, messages }, page: chat.page });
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

function isLocalMessage(id: string): boolean {
  return id.startsWith("local-user-") || id.startsWith("live-assistant-");
}

/** Overlay a freshly fetched newest window on the transcript, keeping older pages already loaded. */
function mergeWindowMessages(previous: TranscriptMessage[], incoming: TranscriptMessage[]): TranscriptMessage[] {
  if (!incoming.length) return previous;
  const index = previous.findIndex((message) => message.id === incoming[0].id);
  if (index <= 0) return incoming;
  return [...previous.slice(0, index), ...incoming];
}

/** Prepend an older page. Overlapping ids are dropped, so pages join with neither gaps nor repeats. */
function prependOlderMessages(previous: TranscriptMessage[], older: TranscriptMessage[]): TranscriptMessage[] {
  if (!older.length) return previous;
  const known = new Set(previous.map((message) => message.id));
  return [...older.filter((message) => !known.has(message.id)), ...previous];
}

/** Append messages the server reported as strictly newer than the tracked cursor. */
function appendNewerMessages(previous: TranscriptMessage[], newer: TranscriptMessage[]): TranscriptMessage[] {
  if (!newer.length) return previous;
  const known = new Set(previous.map((message) => message.id));
  return [...previous, ...newer.filter((message) => !known.has(message.id))];
}

/**
 * Drop local placeholders the transcript has caught up with, keep the ones still pending.
 * `dropUnmatchedOptimistic` is set for window loads, where the transcript is authoritative, but not
 * for deltas: a user turn that has not been flushed yet would otherwise blink out of the view.
 */
function reconcileLocalMessages(messages: TranscriptMessage[], isProcessing: boolean, dropUnmatchedOptimistic: boolean): TranscriptMessage[] {
  const persistedUsers = new Map<string, number>();
  const persistedAssistant: string[] = [];
  let lastPersistedAssistantIndex = -1;
  messages.forEach((message, index) => {
    if (isLocalMessage(message.id)) return;
    if (message.role === "user") {
      const key = stripTranscriptionPrefix(message.content).trim();
      persistedUsers.set(key, (persistedUsers.get(key) ?? 0) + 1);
    } else if (message.role === "assistant") {
      const text = message.content.trim();
      if (text) {
        persistedAssistant.push(text);
        lastPersistedAssistantIndex = index;
      }
    }
  });

  const result: TranscriptMessage[] = [];
  messages.forEach((message, index) => {
    if (!isLocalMessage(message.id)) {
      result.push(message.role === "user" ? { ...message, content: stripTranscriptionPrefix(message.content) } : message);
      return;
    }
    if (message.id.startsWith("local-user-")) {
      if (dropUnmatchedOptimistic && !isProcessing) return;
      const key = stripTranscriptionPrefix(message.content).trim();
      const pending = persistedUsers.get(key) ?? 0;
      if (pending) {
        persistedUsers.set(key, pending - 1);
        return;
      }
      result.push({ ...message, content: stripTranscriptionPrefix(message.content) });
      return;
    }
    if (message.isStreaming) {
      result.push(message);
      return;
    }
    // A placeholder that sits before any persisted assistant turn is that turn, already stored.
    const text = message.content.trim();
    const superseded = index < lastPersistedAssistantIndex || (text ? persistedAssistant.some((persisted) => persisted.startsWith(text) || text.startsWith(persisted)) : lastPersistedAssistantIndex >= 0);
    if (!superseded) result.push(message);
  });
  return result;
}

/** Inspector seed from the metadata read, so whichever request lands second does not drop it. */
interface MetadataSeed {
  todos: SessionTodoItem[];
  swarm_workers: SwarmWorkerSummary[];
}

function detailFromWindow(window: SessionMessagesResponse, previous: SessionDetailResponse | null, messages: TranscriptMessage[], seed: MetadataSeed | null): SessionDetailResponse {
  return {
    session: window.session,
    messages,
    // The seed is fresher than a cached detail; `previous` covers a re-opened session until it lands.
    todos: seed?.todos ?? previous?.todos ?? [],
    swarm_workers: seed?.swarm_workers ?? previous?.swarm_workers ?? [],
    token_totals: window.token_totals,
    fetched_at: window.fetched_at,
    revision: window.revision,
  };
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

function activeToolCall(messages: TranscriptMessage[]): TranscriptToolCall | undefined {
  return [...messages].reverse().flatMap((message) => message.role === "assistant" ? message.tool_calls ?? [] : [])
    .find((call) => call.status === "running" || call.status === "streaming");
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
  const sessionHintRef = useRef(sessionHint);
  const wsSessionIdRef = useRef<string | null>(null);
  const handleEventRef = useRef<(message: GatewayEvent) => void>(() => undefined);
  const fetchSeqRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const olderCursorRef = useRef<string | null>(null);
  const newerCursorRef = useRef<string | null>(null);
  const olderInFlightRef = useRef(false);
  const syncInFlightRef = useRef(false);
  const metadataRef = useRef<MetadataSeed | null>(null);
  stateRef.current = state;
  sessionIdRef.current = sessionId;
  sessionHintRef.current = sessionHint;
  const parentSessionId = asText((state.detail?.session.id === sessionId ? state.detail.session.parent_id : undefined) ?? sessionHint?.parent_id) || null;
  const sessionIdentityReady = Boolean(sessionHint) || state.detail?.session.id === sessionId;
  const wsSessionId = !sessionId ? null : !sessionIdentityReady ? wsSessionIdRef.current : parentSessionId || sessionId;
  wsSessionIdRef.current = wsSessionId;

  // Only the newest window is read: the transcript is paged instead of pulled whole.
  const loadWindow = useCallback(async () => {
    if (!sessionId) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const seq = ++fetchSeqRef.current;
    try {
      const window = await api.sessionMessages(sessionId, { limit: DEFAULT_MESSAGE_WINDOW, signal: controller.signal });
      if (!mountedRef.current || sessionIdRef.current !== sessionId || seq !== fetchSeqRef.current) return;
      let messages = window.messages;
      let nextOlder = window.page.next_older;
      const isUserPrompt = (item: TranscriptMessage) => item.role === "user" && !item.is_machine;
      for (let pageIndex = 0; messages.length > 0 && (!isUserPrompt(messages[0]) || messages.filter(isUserPrompt).length < 3) && pageIndex < 4 && nextOlder !== null; pageIndex += 1) {
        const page = await api.sessionMessages(sessionId, { limit: DEFAULT_MESSAGE_WINDOW, before: nextOlder, signal: controller.signal });
        if (!mountedRef.current || sessionIdRef.current !== sessionId || seq !== fetchSeqRef.current) return;
        messages = prependOlderMessages(messages, page.messages);
        nextOlder = page.page.next_older;
        if (nextOlder === null) break;
      }
      olderCursorRef.current = nextOlder;
      newerCursorRef.current = window.page.next_newer ?? newerCursorRef.current;
      setState((current) => {
        const merged = mergeWindowMessages(current.detail?.messages ?? [], messages);
        const reconciledMessages = reconcileLocalMessages(merged, current.isProcessing, true);
        const tool = activeToolCall(reconciledMessages);
        const workerProcessing = /^(running|streaming|thinking|queued|spawned)$/i.test(window.session.status) || messages.some((item) => item.isStreaming) || Boolean(tool);
        return {
          ...current,
          detail: detailFromWindow(window, current.detail, reconciledMessages, metadataRef.current),
          error: "",
          phase: tool ? `running ${tool.name}` : parentSessionId ? workerProcessing ? window.session.status : "idle" : current.phase,
          isProcessing: parentSessionId ? workerProcessing : current.isProcessing || window.messages.some((item) => item.isStreaming) || /processing|running|thinking|streaming/i.test(window.session.status) || Boolean(tool),
          hasOlder: nextOlder !== null,
        };
      });
    } catch (reason) {
      if (controller.signal.aborted) return;
      if (!mountedRef.current || sessionIdRef.current !== sessionId) return;
      setState((current) => ({ ...current, error: reason instanceof Error ? reason.message : "Unable to load session" }));
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
    }
  }, [sessionId, parentSessionId]);

  /** Prepend the page before the oldest loaded message. `olderToken` moves once it lands. */
  const loadOlder = useCallback(async () => {
    const cursor = olderCursorRef.current;
    if (!sessionId || !cursor || olderInFlightRef.current) return;
    olderInFlightRef.current = true;
    setState((current) => ({ ...current, loadingOlder: true }));
    try {
      const page = await api.sessionMessages(sessionId, { limit: DEFAULT_MESSAGE_WINDOW, before: cursor });
      if (!mountedRef.current || sessionIdRef.current !== sessionId) return;
      olderCursorRef.current = page.page.next_older;
      setState((current) => ({
        ...current,
        loadingOlder: false,
        hasOlder: page.page.next_older !== null,
        olderToken: page.messages.length ? current.olderToken + 1 : current.olderToken,
        detail: current.detail ? { ...current.detail, messages: prependOlderMessages(current.detail.messages, page.messages), token_totals: page.token_totals } : current.detail,
      }));
    } catch (reason) {
      if (!mountedRef.current || sessionIdRef.current !== sessionId) return;
      if (isCursorStale(reason)) {
        // Compaction or /clear rewrote the anchors: drop back to the newest window.
        olderCursorRef.current = null;
        setState((current) => ({ ...current, loadingOlder: false, hasOlder: false }));
        await loadWindow();
        return;
      }
      setState((current) => ({ ...current, loadingOlder: false, error: reason instanceof Error ? reason.message : "Unable to load older messages" }));
    } finally {
      olderInFlightRef.current = false;
    }
  }, [sessionId, loadWindow]);

  /** Ask for messages after the newest cursor instead of re-reading the window. */
  const syncNewer = useCallback(async () => {
    if (!sessionId || syncInFlightRef.current) return;
    const cursor = newerCursorRef.current;
    if (!cursor) {
      await loadWindow();
      return;
    }
    syncInFlightRef.current = true;
    let next = cursor;
    let collected: TranscriptMessage[] = [];
    let snapshot: SessionMessagesResponse | null = null;
    let budgetSpent = false;
    try {
      for (let page = 0; page < DELTA_MAX_PAGES; page += 1) {
        const response = await api.sessionMessages(sessionId, { limit: DEFAULT_MESSAGE_WINDOW, after: next });
        if (!mountedRef.current || sessionIdRef.current !== sessionId) return;
        snapshot = response;
        collected = [...collected, ...response.messages];
        const advanced = response.page.next_newer;
        if (!advanced || advanced === next) break; // The cursor is already the newest message.
        next = advanced;
        if (response.messages.length < DEFAULT_MESSAGE_WINDOW) break; // Caught up with the head.
        budgetSpent = page === DELTA_MAX_PAGES - 1;
      }
    } catch (reason) {
      if (!isCursorStale(reason)) return; // Keep the view as is; the connection banner reports failures.
      olderCursorRef.current = null;
      newerCursorRef.current = null;
      await loadWindow();
      return;
    } finally {
      syncInFlightRef.current = false;
    }
    newerCursorRef.current = next;
    if (budgetSpent) {
      await loadWindow();
      return;
    }
    if (!collected.length || !snapshot) {
      // Either more than one sync can drain, or nothing changed. A fresh window settles both.
      if (parentSessionId && snapshot) {
        setState((current) => {
          const tool = activeToolCall(current.detail?.messages ?? []);
          const workerProcessing = /^(running|streaming|thinking|queued|spawned)$/i.test(snapshot!.session.status) || Boolean(tool) || Boolean(current.detail?.messages.some((item) => item.isStreaming));
          return {
            ...current,
            phase: tool ? `running ${tool.name}` : workerProcessing ? snapshot!.session.status : "idle",
            isProcessing: workerProcessing,
            detail: current.detail ? { ...current.detail, session: snapshot!.session, token_totals: snapshot!.token_totals, revision: snapshot!.revision } : current.detail,
          };
        });
      }
      return;
    }
    const head = snapshot;
    setState((current) => {
      const messages = current.detail ? reconcileLocalMessages(appendNewerMessages(current.detail.messages, collected), current.isProcessing, false) : collected;
      const tool = activeToolCall(messages);
      const workerProcessing = /^(running|streaming|thinking|queued|spawned)$/i.test(head.session.status) || Boolean(tool) || messages.some((item) => item.isStreaming);
      return {
        ...current,
        detail: current.detail ? { ...current.detail, messages, session: head.session, token_totals: head.token_totals, revision: head.revision } : current.detail,
        phase: tool ? `running ${tool.name}` : parentSessionId ? workerProcessing ? head.session.status : "idle" : current.phase,
        error: "",
        isProcessing: parentSessionId ? workerProcessing : current.isProcessing || collected.some((item) => item.isStreaming) || /processing|running|thinking|streaming/i.test(head.session.status) || Boolean(tool),
      };
    });
  }, [sessionId, loadWindow, parentSessionId]);

  // Todos and swarm seeds come from the metadata endpoint, which carries no transcript. Fetched once
  // per session open, alongside the window, never per gateway event, and never as a fallback to the
  // full detail read: a failure here must surface rather than silently pull the whole transcript.
  const syncMetadata = useCallback(async () => {
    if (!sessionId) return;
    if (!metadataRef.current) setState((current) => ({ ...current, metadataLoading: true, metadataError: false }));
    try {
      const meta = await api.sessionMeta(sessionId);
      if (!mountedRef.current || sessionIdRef.current !== sessionId) return;
      const seed: MetadataSeed = { todos: meta.todos, swarm_workers: meta.swarm_workers };
      metadataRef.current = seed;
      setState((current) => ({
        ...current,
        metadataLoading: false,
        detail: current.detail ? { ...current.detail, ...seed } : current.detail,
      }));
    } catch {
      // The transcript and gateway events still work, but the inspector says the seed is missing.
      if (mountedRef.current && sessionIdRef.current === sessionId) setState((current) => ({ ...current, metadataLoading: false, metadataError: true }));
    }
  }, [sessionId]);

  useEffect(() => {
    if (!sessionId || !parentSessionId) return;
    const interval = window.setInterval(() => {
      void syncNewer();
      void syncMetadata();
    }, 1500);
    return () => window.clearInterval(interval);
  }, [parentSessionId, sessionId, syncMetadata, syncNewer]);

  useEffect(() => {
    mountedRef.current = true;
    setState({ ...INITIAL_STATE, connection: mocksEnabled ? "mock" : socketRef.current?.readyState === WebSocket.OPEN ? "connected" : "connecting", ...(sessionId ? { metadataLoading: true } : {}) });
    olderCursorRef.current = null;
    newerCursorRef.current = null;
    metadataRef.current = null;
    if (sessionId) {
      const cached = readCachedChat(sessionId);
      if (cached) {
        olderCursorRef.current = cached.page.next_older;
        newerCursorRef.current = cached.page.next_newer;
        setState((current) => {
          const tool = activeToolCall(cached.detail.messages);
          return {
            ...current,
            detail: cached.detail,
            phase: tool ? `running ${tool.name}` : current.phase,
            isProcessing: current.isProcessing || Boolean(tool),
            hasOlder: cached.page.next_older !== null,
          };
        });
      }
      void loadWindow();
      void syncMetadata();
    }
    void api.models().then((models: ModelsResponse) => {
      if (mountedRef.current) setState((current) => ({ ...current, availableModels: models.models, selectedModel: models.selected_model, defaultEffort: models.default_effort }));
    }).catch(() => undefined);
    return () => {
      mountedRef.current = false;
      abortRef.current?.abort();
      abortRef.current = null;
    };
  }, [sessionId, loadWindow, syncMetadata]);

  // Keep the bounded cache in step with what is on screen without copying state in every updater.
  useEffect(() => {
    if (!sessionId || !state.detail) return;
    writeCachedChat(sessionId, { detail: state.detail, page: { next_older: olderCursorRef.current, next_newer: newerCursorRef.current } });
  }, [sessionId, state.detail]);

  const handleEvent = useCallback((message: GatewayEvent) => {
    const type = asText(message.type);
    if (sessionIdRef.current !== wsSessionIdRef.current && TRANSCRIPT_STREAM_EVENTS.has(type)) return;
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
      setState((current) => {
        const runningTool = activeToolCall(current.detail?.messages ?? []);
        const isProcessing = busy || Boolean(runningTool);
        return {
          ...current,
          isProcessing,
          phase: runningTool ? `running ${runningTool.name}` : isProcessing ? (activeTool ? `running ${activeTool}` : "streaming") : "idle",
          ...(providerModel ? { selectedModel: providerModel } : {}),
          detail: current.detail ? {
            ...current.detail,
            session: {
              ...current.detail.session,
              ...(providerModel ? { model: providerModel } : {}),
              ...(effort ? { reasoning_effort: effort } : {}),
            },
          } : current.detail,
        };
      });
      void syncNewer();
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
        const activeCallMessageIndex = [...messages].reverse().findIndex((item) => item.role === "assistant" && item.tool_calls?.some((call) => call.id === id || call.name === name && (call.status === "running" || call.status === "streaming")));
        const streamingAssistantIndex = [...messages].reverse().findIndex((item) => item.role === "assistant" && item.isStreaming);
        const assistantIndex = activeCallMessageIndex >= 0 ? messages.length - 1 - activeCallMessageIndex : streamingAssistantIndex >= 0 ? messages.length - 1 - streamingAssistantIndex : -1;
        const assistant = assistantIndex >= 0 ? messages[assistantIndex] : undefined;
        const calls = assistant?.tool_calls ?? [];
        const existing = calls.find((call) => call.id === id || call.name === name && call.status !== "succeeded" && call.status !== "failed");
        const nextCall = existing ? { ...existing, ...patchCall, id: existing.id } : patchCall;
        const nextCalls = existing ? calls.map((call) => call.id === existing.id ? nextCall : call) : [...calls, nextCall];
        const nextMessages = assistantIndex >= 0
          ? messages.map((item, index) => index === assistantIndex ? { ...item, tool_calls: nextCalls, ...(type === "tool_done" ? {} : { isStreaming: true }) } : item)
          : appendOrUpdateAssistant(messages, { tool_calls: nextCalls, ...(type === "tool_done" ? { isStreaming: false } : {}) });
        const runningTool = activeToolCall(nextMessages);
        return {
          ...current,
          phase: runningTool ? `running ${runningTool.name}` : type === "tool_done" ? "sending context" : "thinking",
          isProcessing: true,
          detail: { ...current.detail, messages: nextMessages },
        };
      });
      return;
    }
    if (type === "message_end") {
      setState((current) => {
        const runningTool = activeToolCall(current.detail?.messages ?? []);
        return {
          ...current,
          phase: runningTool ? `running ${runningTool.name}` : "sending context",
          isProcessing: true,
          detail: current.detail ? {
            ...current.detail,
            messages: current.detail.messages.map((item) => item.isStreaming && !runningTool ? { ...item, isStreaming: false } : item),
          } : null,
        };
      });
      void syncNewer();
      return;
    }
    if (type === "done" || type === "interrupted") {
      if (type === "done" && Number(message.id) === 1) return;
      setState((current) => ({
        ...current,
        phase: "idle",
        isProcessing: false,
        detail: current.detail ? {
          ...current.detail,
          messages: current.detail.messages.map((item) => item.isStreaming ? { ...item, isStreaming: false } : item),
        } : null,
      }));
      void syncNewer();
      return;
    }
    if (type === "error") {
      const error = eventText(message, "message", "detail") || "Gateway reported an error";
      setState((current) => ({ ...current, error, phase: "idle", isProcessing: false }));
      return;
    }
    if (type === "status_detail" || type === "connection_phase") {
      const detail = eventText(message, "detail", "phase", "status");
      const normalizedPhase: Record<string, string> = {
        "sending request": "sending context",
        authenticating: "refreshing auth",
        connecting: "connecting",
        "waiting for response": "waiting for response",
        streaming: "streaming",
      };
      setState((current) => {
        const tool = activeToolCall(current.detail?.messages ?? []);
        const normalized = normalizedPhase[detail.toLowerCase()] ?? detail;
        return {
          ...current,
          phase: tool ? `running ${tool.name}` : type === "connection_phase" ? normalized || "sending context" : detail || current.phase,
          isProcessing: type === "connection_phase" ? true : Boolean(tool) || /thinking|stream|running|sending|connect|auth|wait|retry|compact/i.test(detail) || current.isProcessing,
        };
      });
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
      const viewedSessionId = sessionIdRef.current;
      const subscribedSessionId = wsSessionIdRef.current;
      if (viewedSessionId !== subscribedSessionId) {
        const worker = members.map((item) => workerFromEvent(item, subscribedSessionId ?? "")).find((item) => item?.id === viewedSessionId);
        if (worker) {
          setState((current) => ({
            ...current,
            liveWorkers: mergeWorkers(current.liveWorkers, [worker]),
            isProcessing: /^(running|streaming|thinking|queued|spawned)$/i.test(worker.status),
            phase: worker.output_tail || worker.status,
          }));
          void syncNewer();
          void syncMetadata();
        }
        return;
      }
      if (!subscribedSessionId) return;
      const workers = members.filter((item) => {
        if (!item || typeof item !== "object") return false;
        const member = item as Record<string, unknown>;
        const parent = asText(member.report_back_to_session_id ?? member.parent_id ?? member.parent_session_id);
        const memberId = asText(member.id ?? member.session_id ?? member.sessionId);
        return memberId !== subscribedSessionId && (parent === subscribedSessionId || stateRef.current.detail?.swarm_workers.some((worker) => worker.id === memberId));
      }).map((item) => workerFromEvent(item, subscribedSessionId)).filter((item): item is SwarmWorkerSummary => item !== null);
      setState((current) => ({ ...current, liveWorkers: mergeWorkers(current.liveWorkers, workers) }));
      return;
    }
    if (type === "swarm_plan") {
      setState((current) => ({ ...current, swarmPlan: message.plan ?? message.items ?? message.nodes ?? message }));
      return;
    }
    if (type === "compaction") {
      const notice = eventText(message, "detail", "message", "text") || "Context compacted";
      setState((current) => ({ ...current, notice }));
    }
  }, [syncMetadata, syncNewer]);
  handleEventRef.current = handleEvent;

  useEffect(() => {
    if (!wsSessionId || mocksEnabled) {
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
          const workingDir = stateRef.current.detail?.session.working_dir || sessionHintRef.current?.working_dir || "/home/ubuntu";
          socket.send(JSON.stringify({ type: "subscribe", id: 1, working_dir: workingDir, target_session_id: wsSessionId, allow_session_takeover: false, crash_on_disconnect: false }));
          socket.send(JSON.stringify({ type: "get_history", id: 2 }));
          socket.send(JSON.stringify({ type: "comm_list", id: 3, session_id: wsSessionId }));
        };
        socket.onmessage = (event) => {
          try { handleEventRef.current(JSON.parse(event.data) as GatewayEvent); } catch { /* Ignore malformed gateway frames. */ }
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
  }, [wsSessionId]);

  const runAction = useCallback(async (request: SessionActionRequest): Promise<SessionActionResponse | null> => {
    if (!sessionId) return null;
    const queued = request.action === "soft_interrupt";
    const userMessage: TranscriptMessage | null = request.action === "message" || queued
      ? { id: makeId("local-user"), role: "user", content: request.content ?? "", timestamp: Date.now(), ...(queued ? { isQueued: true } : {}) }
      : null;
    const previous = stateRef.current;
    if (userMessage) {
      setState((current) => ({
        ...current,
        error: "",
        phase: queued ? current.phase : "sending context",
        isProcessing: true,
        detail: current.detail ? { ...current.detail, messages: [...current.detail.messages, userMessage] } : current.detail,
      }));
    } else if (request.action === "compact") {
      setState((current) => ({ ...current, error: "", isProcessing: true, phase: "sending context" }));
    }
    try {
      const response = await api.sessionAction(sessionId, request);
      if (request.action === "compact") {
        setState((current) => current.phase === "sending context" ? { ...current, isProcessing: previous.isProcessing, phase: previous.phase } : current);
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
      setState((current) => ({
        ...current,
        error,
        ...(userMessage ? { isProcessing: previous.isProcessing, phase: previous.phase } : request.action === "compact" ? { isProcessing: previous.isProcessing, phase: previous.phase } : {}),
        detail: userMessage && current.detail ? { ...current.detail, messages: current.detail.messages.filter((item) => item.id !== userMessage.id) } : current.detail,
      }));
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
    refresh: loadWindow,
    loadOlder,
    runAction,
    sendMessage,
    setModel,
    setReasoningEffort,
    cancelQueued,
  };
}
