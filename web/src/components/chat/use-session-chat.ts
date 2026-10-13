"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  DEFAULT_MESSAGE_WINDOW,
  isCursorStale,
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
import { connectGateway, type GatewayConnection, type GatewayEvent } from "@/lib/gateway";
import { buildSubscribePayload } from "@/lib/gateway-subscribe";
import { effectivePromptTokensFromEvent } from "@/lib/effective-prompt-tokens";
import { randomId } from "@/lib/random-id";
import { serverMatchesLocalUser } from "./message-match";
import { isMachineUserMessage } from "./ChatTranscript";
import {
  awaitedSubscribeId,
  type ChatConnectionState,
  connectionAfterSkippedAttach,
  decideAfterOffline,
  mayAttachOnLoad,
  RESUBSCRIBE_ID,
} from "./attach-policy";
import { BUSY_PROBE_ID, processingAfterRefresh, shouldProbeBusy } from "./processing-state";

/** First load keeps pulling older pages (iOS parity) until this many human-typed user messages are present. */
const BACKFILL_HUMAN_TURNS = 3;
const BACKFILL_MAX_PAGES = 2;
/** A user action waits at most this long for the takeover to be acknowledged before it sends anyway. */
const ATTACH_WAIT_MS = 8000;
/** Actions that must hold the gateway attachment before they are sent. */
const ATTACH_ACTIONS = new Set<string>(["message", "soft_interrupt", "set_model", "set_reasoning_effort"]);

export function countHumanUserMessages(messages: TranscriptMessage[]): number {
  return messages.filter((message) => message.role === "user" && !isMachineUserMessage(message)).length;
}

type ChatState = {
  detail: SessionDetailResponse | null;
  models: ModelOption[];
  selectedModel: string;
  defaultEffort: string;
  connection: ChatConnectionState;
  phase: string;
  isProcessing: boolean;
  error: string;
  notice: string;
  metadataLoading: boolean;
  metadataError: boolean;
  hasOlder: boolean;
  loadingOlder: boolean;
  swarmPlan: unknown;
  liveWorkers: SwarmWorkerSummary[];
};

const INITIAL_STATE: ChatState = {
  detail: null,
  models: [],
  selectedModel: "",
  defaultEffort: "max",
  connection: "connecting",
  phase: "idle",
  isProcessing: false,
  error: "",
  notice: "",
  metadataLoading: false,
  metadataError: false,
  hasOlder: false,
  loadingOlder: false,
  swarmPlan: null,
  liveWorkers: [],
};

function eventText(event: GatewayEvent, ...keys: string[]): string {
  for (const key of keys) {
    const value = event[key];
    if (typeof value === "string" && value) return value;
  }
  return "";
}

function asText(value: unknown): string {
  if (typeof value === "string") return value;
  if (value === null || value === undefined) return "";
  try { return JSON.stringify(value); } catch { return String(value); }
}

function mergeMessages(previous: TranscriptMessage[], incoming: TranscriptMessage[]): TranscriptMessage[] {
  const local = previous.filter((message) => message.id.startsWith("local-"));
  const server = incoming.map((message) => ({ ...message }));
  const unmatchedLocal = local.filter((message) => !server.some((item) => item.role === message.role && (
    message.role === "user" ? serverMatchesLocalUser(item.content, message.content)
      : item.content === message.content || item.content.startsWith(message.content) || message.content.startsWith(item.content)
  )));
  const byId = new Map<string, TranscriptMessage>();
  [...previous.filter((message) => !message.id.startsWith("local-")), ...server, ...unmatchedLocal].forEach((message) => byId.set(message.id, message));
  return [...byId.values()].sort((a, b) => {
    const time = (value: TranscriptMessage["timestamp"]) => typeof value === "number" ? (value < 1e12 ? value * 1000 : value) : value ? Date.parse(value) : 0;
    return time(a.timestamp) - time(b.timestamp);
  });
}

function appendAssistant(messages: TranscriptMessage[], patch: Partial<TranscriptMessage>, replace = false): TranscriptMessage[] {
  const index = [...messages].reverse().findIndex((message) => message.role === "assistant" && message.isStreaming);
  const actual = index < 0 ? -1 : messages.length - 1 - index;
  if (actual < 0) return [...messages, {
    id: `local-assistant-${Date.now()}`,
    role: "assistant",
    content: replace ? String(patch.content ?? "") : "",
    timestamp: Date.now(),
    isStreaming: true,
    ...patch,
  }];
  return messages.map((message, itemIndex) => itemIndex === actual ? {
    ...message,
    ...patch,
    ...(patch.content !== undefined && !replace ? { content: message.content + patch.content } : {}),
    ...(patch.reasoning !== undefined && !replace ? { reasoning: `${message.reasoning ?? ""}${patch.reasoning}` } : {}),
  } : message);
}

function mergeWorkers(...groups: SwarmWorkerSummary[][]): SwarmWorkerSummary[] {
  const workers = new Map<string, SwarmWorkerSummary>();
  groups.flat().forEach((worker) => workers.set(worker.id, { ...workers.get(worker.id), ...worker }));
  return [...workers.values()].sort((a, b) => Number(b.alive) - Number(a.alive) || Number(b.last_active_at ?? 0) - Number(a.last_active_at ?? 0));
}

function workerFromEvent(value: unknown, parentId: string): SwarmWorkerSummary | null {
  if (!value || typeof value !== "object") return null;
  const member = value as Record<string, unknown>;
  const id = asText(member.id ?? member.session_id ?? member.sessionId);
  if (!id) return null;
  const progress = Array.isArray(member.todo_progress) ? member.todo_progress : [];
  const todos = Array.isArray(member.todos) ? member.todos as SessionTodoItem[] : undefined;
  const completed = Number(member.todos_completed ?? progress[0] ?? 0) || 0;
  const total = Number(member.todos_total ?? progress[1] ?? todos?.length ?? 0) || 0;
  return {
    id,
    short_name: asText(member.short_name ?? member.name) || id.slice(-8),
    label: asText(member.label ?? member.title ?? member.name) || "Worker",
    title: asText(member.title ?? member.label ?? member.name) || "Worker",
    status: asText(member.status ?? member.state) || "unknown",
    alive: Boolean(member.alive ?? member.is_alive ?? /running|streaming|thinking|queued|spawned/i.test(asText(member.status))),
    model: asText(member.model),
    provider: asText(member.provider),
    working_dir: asText(member.working_dir),
    last_active_at: (member.last_active_at as number | string | null) ?? null,
    created_at: (member.created_at as number | string | null) ?? null,
    todos_completed: completed,
    todos_total: total,
    ...(todos ? { todos } : {}),
    output_tail: asText(member.output_tail),
    parent_id: asText(member.parent_id ?? member.report_back_to_session_id) || parentId,
  };
}

function detailFromWindow(window: SessionMessagesResponse, previous: SessionDetailResponse | null, messages: TranscriptMessage[], metadata: { todos: SessionTodoItem[]; swarm_workers: SwarmWorkerSummary[] } | null): SessionDetailResponse {
  return {
    session: window.session,
    messages,
    todos: metadata?.todos ?? previous?.todos ?? [],
    swarm_workers: metadata?.swarm_workers ?? previous?.swarm_workers ?? [],
    token_totals: window.token_totals,
    fetched_at: window.fetched_at,
    ...(window.revision ? { revision: window.revision } : {}),
  };
}

export function useSessionChat(sessionId: string | null, sessionHint: SessionSummary | null) {
  const [state, setState] = useState<ChatState>(INITIAL_STATE);
  const stateRef = useRef(state);
  const sessionIdRef = useRef(sessionId);
  const eventRef = useRef<(event: GatewayEvent) => void>(() => undefined);
  const refreshRef = useRef<() => void>(() => undefined);
  const metaRef = useRef<{ todos: SessionTodoItem[]; swarm_workers: SwarmWorkerSummary[] } | null>(null);
  const olderCursorRef = useRef<string | null>(null);
  const backfilledRef = useRef(false);
  const loadSequenceRef = useRef(0);
  const optimisticPendingRef = useRef(0);
  const socketRef = useRef<WebSocket | null>(null);
  const lastEventAtRef = useRef(0);
  // takeoverPendingRef: the next gateway open is user-initiated and supersedes a stale owner.
  // explicitAttachRef: the user asked to attach, which bypasses the closed-session guard on load.
  // attachedRef: the awaited subscribe was acknowledged for the current attempt.
  const takeoverPendingRef = useRef(true);
  const explicitAttachRef = useRef(false);
  const attachedRef = useRef(false);
  const attachWaitersRef = useRef<Array<() => void>>([]);
  const [attachNonce, setAttachNonce] = useState(0);
  stateRef.current = state;
  sessionIdRef.current = sessionId;

  const settleAttach = useCallback(() => {
    const waiters = attachWaitersRef.current;
    attachWaitersRef.current = [];
    waiters.forEach((resolve) => resolve());
  }, []);

  /** Asks the connection effect to attach with takeover (Reconnect, send, model or effort change). */
  const requestAttach = useCallback(() => {
    takeoverPendingRef.current = true;
    explicitAttachRef.current = true;
    setAttachNonce((value) => value + 1);
  }, []);

  const ensureAttached = useCallback((): Promise<void> => {
    if (attachedRef.current) return Promise.resolve();
    requestAttach();
    return new Promise<void>((resolve) => {
      const timer = window.setTimeout(resolve, ATTACH_WAIT_MS);
      attachWaitersRef.current.push(() => { window.clearTimeout(timer); resolve(); });
    });
  }, [requestAttach]);

  const loadTranscript = useCallback(async (retried: boolean): Promise<void> => {
    if (!sessionId) return;
    const sequence = ++loadSequenceRef.current;
    const stale = () => sequence !== loadSequenceRef.current || sessionIdRef.current !== sessionId;
    try {
      const firstLoad = !backfilledRef.current;
      const newest = await api.sessionMessages(sessionId, { limit: DEFAULT_MESSAGE_WINDOW });
      if (stale()) return;
      let incoming = newest.messages;
      let cursor = newest.page.next_older;
      if (firstLoad) {
        for (let pages = 0; cursor && pages < BACKFILL_MAX_PAGES && countHumanUserMessages(incoming) < BACKFILL_HUMAN_TURNS; pages += 1) {
          let older: SessionMessagesResponse | null = null;
          try { older = await api.sessionMessages(sessionId, { limit: DEFAULT_MESSAGE_WINDOW, before: cursor }); } catch { older = null; }
          if (stale()) return;
          if (!older) break;
          incoming = [...older.messages, ...incoming];
          cursor = older.page.next_older;
        }
        olderCursorRef.current = cursor;
        backfilledRef.current = true;
      }
      setState((current) => {
        const messages = mergeMessages(current.detail?.messages ?? [], incoming);
        const detail = detailFromWindow(newest, current.detail, messages, metaRef.current);
        const activeTool = messages.some((message) => message.tool_calls?.some((call) => call.status === "running" || call.status === "streaming"));
        const serverBusy = /processing|running|thinking|streaming/i.test(newest.session.status) || messages.some((message) => message.isStreaming) || activeTool;
        return { ...current, detail, error: "", hasOlder: olderCursorRef.current !== null, isProcessing: processingAfterRefresh({ current: current.isProcessing, serverBusy, optimisticPending: optimisticPendingRef.current > 0, connection: current.connection, ownsSession: !newest.session.parent_id }) };
      });
    } catch (reason) {
      if (isCursorStale(reason) && !retried) {
        backfilledRef.current = false;
        olderCursorRef.current = null;
        return loadTranscript(true);
      }
      if (sessionIdRef.current === sessionId) setState((current) => ({ ...current, error: reason instanceof Error ? reason.message : "Unable to load transcript" }));
    }
  }, [sessionId]);
  const refresh = useCallback(() => loadTranscript(false), [loadTranscript]);
  refreshRef.current = () => { void refresh(); };

  const refreshMetadata = useCallback(async () => {
    if (!sessionId) return;
    setState((current) => ({ ...current, metadataLoading: !metaRef.current, metadataError: false }));
    try {
      const meta = await api.sessionMeta(sessionId);
      if (sessionIdRef.current !== sessionId) return;
      const seed = { todos: meta.todos, swarm_workers: meta.swarm_workers };
      metaRef.current = seed;
      setState((current) => ({
        ...current,
        metadataLoading: false,
        metadataError: false,
        detail: current.detail ? { ...current.detail, ...seed } : current.detail,
      }));
    } catch {
      if (sessionIdRef.current === sessionId) setState((current) => ({ ...current, metadataLoading: false, metadataError: true }));
    }
  }, [sessionId]);

  useEffect(() => {
    let active = true;
    setState({ ...INITIAL_STATE, connection: "connecting", metadataLoading: Boolean(sessionId) });
    olderCursorRef.current = null;
    backfilledRef.current = false;
    metaRef.current = null;
    // Selecting a session is user-initiated, so its first gateway open takes over.
    takeoverPendingRef.current = true;
    explicitAttachRef.current = false;
    attachedRef.current = false;
    settleAttach();
    if (sessionId) {
      void refresh();
      void refreshMetadata();
    }
    void api.models().then((models: ModelsResponse) => {
      if (active) setState((current) => ({ ...current, models: models.models, selectedModel: models.selected_model, defaultEffort: models.default_effort }));
    }).catch(() => undefined);
    return () => { active = false; loadSequenceRef.current += 1; };
  }, [sessionId, refresh, refreshMetadata, settleAttach]);

  const session = state.detail?.session ?? sessionHint;
  const subscribedSessionId = session?.parent_id || sessionId;
  const workingDir = session?.working_dir || "/home/ubuntu";
  const hasTranscript = Boolean(sessionId && state.detail?.session.id === sessionId);

  const handleEvent = useCallback((event: GatewayEvent) => {
    const type = asText(event.type);
    if (type === "ack" || type === "session") {
      setState((current) => ({ ...current, connection: "connected" }));
      return;
    }
    if (type === "history") {
      const activity = event.activity && typeof event.activity === "object" ? event.activity as Record<string, unknown> : {};
      const busy = Boolean(activity.is_processing);
      setState((current) => ({ ...current, isProcessing: busy, phase: busy ? asText(activity.current_tool_name) ? `running ${asText(activity.current_tool_name)}` : "streaming" : "idle" }));
      refreshRef.current();
      return;
    }
    if (["text_delta", "text_replace", "reasoning_delta", "reasoning_done"].includes(type)) {
      const text = eventText(event, "delta", "text", "content", "reasoning");
      setState((current) => {
        if (!current.detail) return current;
        const assistantIndex = [...current.detail.messages].reverse().findIndex((message) => message.role === "assistant" && message.isStreaming);
        const assistant = assistantIndex >= 0 ? current.detail.messages[current.detail.messages.length - 1 - assistantIndex] : undefined;
        const patch: Partial<TranscriptMessage> = type.startsWith("reasoning")
          ? { reasoning: type === "reasoning_delta" ? text : text || assistant?.reasoning, isStreaming: type !== "reasoning_done" }
          : { content: text, isStreaming: true };
        const messages = appendAssistant(current.detail.messages, patch, type === "text_replace" || type === "reasoning_done");
        return { ...current, phase: type === "reasoning_delta" ? "thinking" : "streaming", isProcessing: true, detail: { ...current.detail, messages } };
      });
      return;
    }
    if (["tool_start", "tool_input", "tool_exec", "tool_done"].includes(type)) {
      const name = eventText(event, "name", "tool") || "tool";
      const id = eventText(event, "tool_call_id", "call_id", "id") || `${name}-${Date.now()}`;
      const error = eventText(event, "error");
      const call: TranscriptToolCall = {
        id,
        name,
        intent: eventText(event, "intent", "summary", "detail"),
        input: asText(event.input ?? event.arguments ?? event.args),
        output: ["tool_exec", "tool_done"].includes(type) ? asText(event.output ?? event.result ?? event.detail) : undefined,
        error: error || null,
        status: type === "tool_done" ? error ? "failed" : "succeeded" : type === "tool_start" ? "running" : "streaming",
        spawned_session_id: eventText(event, "spawned_session_id", "child_session_id") || null,
      };
      setState((current) => {
        if (!current.detail) return current;
        const messages = [...current.detail.messages];
        const target = [...messages].reverse().findIndex((message) => message.role === "assistant" && message.isStreaming);
        const index = target < 0 ? -1 : messages.length - 1 - target;
        if (index < 0) {
          messages.push({ id: `local-assistant-${Date.now()}`, role: "assistant", content: "", timestamp: Date.now(), isStreaming: true, tool_calls: [call] });
        } else {
          const existing = messages[index].tool_calls ?? [];
          const old = existing.find((item) => item.id === id || item.name === name && ["running", "streaming"].includes(item.status));
          const next = old ? existing.map((item) => item.id === old.id ? { ...item, ...call, id: old.id } : item) : [...existing, call];
          messages[index] = { ...messages[index], tool_calls: next };
        }
        return { ...current, isProcessing: true, phase: type === "tool_done" ? "sending context" : `running ${name}`, detail: { ...current.detail, messages } };
      });
      return;
    }
    if (type === "message_end") {
      setState((current) => ({ ...current, phase: "sending context", detail: current.detail ? { ...current.detail, messages: current.detail.messages.map((message) => message.isStreaming ? { ...message, isStreaming: false } : message) } : null }));
      refreshRef.current();
      return;
    }
    if (type === "done" || type === "interrupted") {
      if (type === "done" && Number(event.id) === 1) return;
      // A busy probe acknowledgement reports the session state; it must not end a turn by itself.
      if (type === "done" && Number(event.id) === BUSY_PROBE_ID) return;
      setState((current) => ({ ...current, phase: "idle", isProcessing: false, detail: current.detail ? { ...current.detail, messages: current.detail.messages.map((message) => message.isStreaming ? { ...message, isStreaming: false } : message) } : null }));
      refreshRef.current();
      return;
    }
    if (type === "error") {
      setState((current) => ({ ...current, error: eventText(event, "message", "detail") || "Gateway reported an error", isProcessing: false, phase: "idle" }));
      return;
    }
    if (type === "status_detail" || type === "connection_phase") {
      const phase = eventText(event, "detail", "phase", "status");
      setState((current) => ({ ...current, phase: phase || current.phase, isProcessing: current.isProcessing || type === "connection_phase" || /thinking|stream|running|sending|connect|auth|wait|retry|compact/i.test(phase) }));
      return;
    }
    if (type === "tokens") {
      const input = effectivePromptTokensFromEvent(event);
      const output = Number(event.output ?? event.output_tokens ?? 0);
      setState((current) => {
        if (!current.detail) return current;
        const messages = [...current.detail.messages];
        const index = [...messages].reverse().findIndex((message) => message.role === "assistant");
        if (index >= 0 && input > 0) {
          const actual = messages.length - 1 - index;
          messages[actual] = { ...messages[actual], input_tokens: input };
        }
        return { ...current, detail: { ...current.detail, messages, token_totals: { input: current.detail.token_totals.input + input, output: current.detail.token_totals.output + output } } };
      });
      return;
    }
    if (type === "model_changed" || type === "reasoning_effort_changed") {
      const value = eventText(event, "model", "selected_model", "effort", "reasoning_effort");
      setState((current) => current.detail ? {
        ...current,
        ...(type === "model_changed" ? { selectedModel: value } : {}),
        detail: { ...current.detail, session: { ...current.detail.session, ...(type === "model_changed" ? { model: value } : { reasoning_effort: value }) } },
      } : current);
      return;
    }
    if (type === "swarm_status" || type === "comm_members") {
      const members = Array.isArray(event.members) ? event.members : Array.isArray(event.workers) ? event.workers : [];
      const workers = members.map((member) => workerFromEvent(member, subscribedSessionId ?? "")).filter((worker): worker is SwarmWorkerSummary => Boolean(worker && worker.id !== subscribedSessionId));
      setState((current) => ({ ...current, liveWorkers: mergeWorkers(current.liveWorkers, workers) }));
      return;
    }
    if (type === "swarm_plan") {
      setState((current) => ({ ...current, swarmPlan: event.plan ?? event.items ?? event.nodes ?? event }));
      return;
    }
    if (type === "compaction") setState((current) => ({ ...current, notice: eventText(event, "detail", "message", "text") || "Context compacted" }));
  }, [subscribedSessionId]);
  eventRef.current = handleEvent;

  useEffect(() => {
    if (!subscribedSessionId || !hasTranscript) return;
    const current = stateRef.current;
    if (!mayAttachOnLoad({ status: current.detail?.session.status, isProcessing: current.isProcessing, explicit: explicitAttachRef.current })) {
      setState((state) => ({ ...state, connection: connectionAfterSkippedAttach(state.connection) }));
      return;
    }
    let stopped = false;
    let parked = false;
    let retryTimer: number | null = null;
    let retryDelay = 1000;
    let connection: GatewayConnection | null = null;
    const clearRetry = () => { if (retryTimer !== null) window.clearTimeout(retryTimer); retryTimer = null; };
    const scheduleRetry = () => {
      if (stopped || parked || retryTimer !== null) return;
      // Automatic retries never take over: a device that lost the session must not loop.
      retryTimer = window.setTimeout(() => { retryTimer = null; void open(false); }, retryDelay);
      retryDelay = Math.min(retryDelay * 2, 15000);
    };
    const open = async (takeover: boolean) => {
      clearRetry();
      setState((current) => ({ ...current, connection: "connecting" }));
      let configured = false;
      let awaitedId: number | null = null;
      const ackedIds = new Set<number>();
      const markAttached = () => {
        if (stopped) return;
        attachedRef.current = true;
        takeoverPendingRef.current = false;
        explicitAttachRef.current = false;
        settleAttach();
      };
      const markElsewhere = () => {
        parked = true;
        clearRetry();
        attachedRef.current = false;
        takeoverPendingRef.current = false;
        explicitAttachRef.current = false;
        setState((current) => ({ ...current, connection: "elsewhere" }));
        settleAttach();
      };
      try {
        let opened: GatewayConnection | null = null;
        let resubscribed = false;
        const configureSocket = () => {
          if (configured || !opened?.socket || opened.socket.readyState !== WebSocket.OPEN) return;
          configured = true;
          socketRef.current = opened.socket;
          lastEventAtRef.current = Date.now();
          resubscribed = opened.sessionId !== subscribedSessionId;
          awaitedId = awaitedSubscribeId(resubscribed);
          if (resubscribed) opened.socket.send(JSON.stringify(buildSubscribePayload({ id: RESUBSCRIBE_ID, workingDir, targetSessionId: subscribedSessionId, takeover })));
          opened.socket.send(JSON.stringify({ type: "get_history", id: 2 }));
          opened.socket.send(JSON.stringify({ type: "comm_list", id: 3, session_id: subscribedSessionId }));
        };
        const connectionResult = await connectGateway({
          onEvent: (event) => {
            lastEventAtRef.current = Date.now();
            if (event.type === "done") {
              const id = Number(event.id);
              ackedIds.add(id);
              if (awaitedId !== null && id === awaitedId) markAttached();
            }
            eventRef.current(event);
          },
          onStatus: (status) => {
            if (stopped) return;
            if (status === "offline") {
              socketRef.current = null;
              if (decideAfterOffline({ configured, awaitedId, ackedIds }) === "elsewhere") {
                markElsewhere();
                return;
              }
              attachedRef.current = false;
              setState((current) => ({ ...current, connection: status }));
              scheduleRetry();
              return;
            }
            setState((current) => ({ ...current, connection: status }));
            // Mock mode has no socket to subscribe, so there is nothing to wait for.
            if (status === "mock") markAttached();
            if (status === "connected") {
              retryDelay = 1000;
              configureSocket();
            }
          },
        }, workingDir, { takeover, targetSessionId: subscribedSessionId });
        opened = connectionResult;
        connection = connectionResult;
        if (stopped) connectionResult.close();
        else configureSocket();
      } catch {
        if (!stopped) {
          attachedRef.current = false;
          setState((current) => ({ ...current, connection: "offline" }));
          scheduleRetry();
        }
      }
    };
    void open(takeoverPendingRef.current);
    return () => {
      stopped = true;
      attachedRef.current = false;
      clearRetry();
      socketRef.current = null;
      connection?.close();
    };
  }, [hasTranscript, subscribedSessionId, workingDir, attachNonce, settleAttach]);

  useEffect(() => {
    if (!sessionId) return;
    const timer = window.setInterval(() => {
      const probeDue = shouldProbeBusy({
        isProcessing: stateRef.current.isProcessing,
        connection: stateRef.current.connection,
        ownsSession: !session?.parent_id,
        quietMs: Date.now() - lastEventAtRef.current,
      });
      const socket = socketRef.current;
      if (probeDue && socket?.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ type: "get_history", id: BUSY_PROBE_ID }));
        lastEventAtRef.current = Date.now();
      }
      if (stateRef.current.isProcessing || session?.parent_id) {
        refreshRef.current();
        void refreshMetadata();
      }
    }, 2500);
    return () => window.clearInterval(timer);
  }, [sessionId, session?.parent_id, refreshMetadata]);

  const loadOlder = useCallback(async () => {
    if (!sessionId || !olderCursorRef.current || stateRef.current.loadingOlder) return;
    const cursor = olderCursorRef.current;
    setState((current) => ({ ...current, loadingOlder: true }));
    try {
      const page = await api.sessionMessages(sessionId, { limit: DEFAULT_MESSAGE_WINDOW, before: cursor });
      if (sessionIdRef.current !== sessionId) return;
      olderCursorRef.current = page.page.next_older;
      setState((current) => current.detail ? {
        ...current,
        detail: { ...current.detail, messages: mergeMessages(page.messages, current.detail.messages) },
        hasOlder: page.page.next_older !== null,
        loadingOlder: false,
      } : { ...current, loadingOlder: false });
    } catch (reason) {
      if (isCursorStale(reason)) {
        backfilledRef.current = false;
        olderCursorRef.current = null;
        setState((current) => ({ ...current, loadingOlder: false }));
        void refresh();
        return;
      }
      setState((current) => ({ ...current, loadingOlder: false, error: reason instanceof Error ? reason.message : "Unable to load older messages" }));
    }
  }, [sessionId, refresh]);

  const runAction = useCallback(async (request: SessionActionRequest): Promise<SessionActionResponse | null> => {
    if (!sessionId) return null;
    const previousBusy = stateRef.current.isProcessing;
    const isMessage = request.action === "message" || request.action === "soft_interrupt";
    const optimistic: TranscriptMessage | null = isMessage ? {
      id: `local-user-${Date.now()}`,
      role: "user",
      content: request.content ?? "",
      timestamp: Date.now(),
      ...(request.action === "soft_interrupt" ? { isQueued: true } : {}),
    } : null;
    if (optimistic || request.action === "compact") setState((current) => ({
      ...current,
      error: "",
      phase: request.action === "soft_interrupt" ? current.phase : "sending context",
      isProcessing: request.action === "compact" ? true : isMessage ? true : current.isProcessing,
      detail: optimistic && current.detail ? { ...current.detail, messages: [...current.detail.messages, optimistic] } : current.detail,
    }));
    try {
      const body = isMessage && !request.client_op_id ? { ...request, client_op_id: randomId() } : request;
      optimisticPendingRef.current += 1;
      if (ATTACH_ACTIONS.has(request.action)) await ensureAttached();
      const response = await api.sessionAction(sessionId, body);
      if (!response.ok) throw new Error(response.detail || "Session action failed.");
      setState((current) => {
        if (!current.detail) return current;
        if (request.action === "clear") return { ...current, detail: { ...current.detail, messages: [] }, phase: "idle", isProcessing: false };
        if (request.action === "rename") return { ...current, detail: { ...current.detail, session: { ...current.detail.session, title: request.content ?? current.detail.session.title } } };
        if (request.action === "set_model") return { ...current, selectedModel: request.model ?? current.selectedModel, detail: { ...current.detail, session: { ...current.detail.session, model: request.model ?? current.detail.session.model } } };
        if (request.action === "set_reasoning_effort") return { ...current, detail: { ...current.detail, session: { ...current.detail.session, reasoning_effort: request.effort ?? current.detail.session.reasoning_effort } } };
        if (request.action === "compact") return { ...current, isProcessing: previousBusy, phase: previousBusy ? current.phase : "idle", notice: response.detail || "Context compacted" };
        if (request.action === "cancel") return { ...current, isProcessing: false, phase: "idle", detail: { ...current.detail, messages: current.detail.messages.filter((message) => !message.isQueued) } };
        if (request.action === "handoff" && response.detail) return { ...current, notice: response.detail };
        return current;
      });
      if (request.action === "clear") refreshRef.current();
      return response;
    } catch (reason) {
      setState((current) => ({
        ...current,
        error: reason instanceof Error ? reason.message : "Unable to send session action",
        ...(optimistic ? { isProcessing: previousBusy, phase: previousBusy ? current.phase : "idle", detail: current.detail ? { ...current.detail, messages: current.detail.messages.filter((message) => message.id !== optimistic.id) } : current.detail } : {}),
      }));
      throw reason;
    } finally {
      optimisticPendingRef.current = Math.max(0, optimisticPendingRef.current - 1);
    }
  }, [sessionId, ensureAttached]);

  const sendMessage = useCallback((content: string, images?: SessionActionRequest["images"], attachmentIds?: string[], clientOpId?: string) => {
    const action = stateRef.current.isProcessing ? "soft_interrupt" : "message";
    return runAction({ action, content, ...(images?.length ? { images } : {}), ...(attachmentIds?.length ? { attachment_ids: attachmentIds } : {}), ...(clientOpId ? { client_op_id: clientOpId } : {}) });
  }, [runAction]);
  const setModel = useCallback((model: string) => runAction({ action: "set_model", model }), [runAction]);
  const setReasoningEffort = useCallback((effort: string) => runAction({ action: "set_reasoning_effort", effort }), [runAction]);

  return {
    session: state.detail?.session ?? sessionHint,
    messages: state.detail?.messages ?? [],
    todos: state.detail?.todos ?? [],
    tokenTotals: state.detail?.token_totals ?? { input: 0, output: 0 },
    workers: mergeWorkers(state.detail?.swarm_workers ?? [], state.liveWorkers),
    models: state.models,
    selectedModel: state.detail?.session.model ?? state.selectedModel,
    defaultEffort: state.detail?.session.reasoning_effort ?? state.defaultEffort,
    connection: state.connection,
    reconnect: requestAttach,
    phase: state.phase,
    isProcessing: state.isProcessing,
    error: state.error,
    notice: state.notice,
    metadataLoading: state.metadataLoading,
    metadataError: state.metadataError,
    hasOlder: state.hasOlder,
    loadingOlder: state.loadingOlder,
    swarmPlan: state.swarmPlan,
    refresh,
    loadOlder,
    runAction,
    sendMessage,
    setModel,
    setReasoningEffort,
    dismissNotice: () => setState((current) => ({ ...current, notice: "" })),
  };
}
