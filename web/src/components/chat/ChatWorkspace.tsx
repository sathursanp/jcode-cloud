"use client";

import { FormEvent, useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api, type ModelOption, type SessionActionRequest, type SessionSummary, type SwarmWorkerSummary } from "@/lib/api";
import { randomId } from "@/lib/random-id";
import { GradientTile } from "@/components/shell/GradientTile";
import { Panel } from "@/components/shell/Panel";
import { PillButton } from "@/components/shell/PillButton";
import { QuietButton } from "@/components/shell/QuietButton";
import { PanelHeader } from "@/components/shell/panel-header";
import { Reveal } from "@/components/shell/Reveal";
import { useIsClient } from "@/lib/use-is-client";
import { ChatTranscript } from "./ChatTranscript";
import { GoalPill, useSessionGoal } from "./GoalPill";
import { SwarmInspector } from "./SwarmInspector";
import { useSessionChat } from "./use-session-chat";
import { useChatAttachments } from "./use-chat-attachments";
import { readyAttachmentIds } from "./attachments";
import { matchSlashCommands } from "./slash-commands";
type PanelChoice = "sessions" | "chat" | "inspector";

const SESSION_LIMIT = 10;
const SEARCH_LIMIT = 50;
const SEARCH_DEBOUNCE_MS = 300;
const EFFORTS = ["none", "minimal", "low", "medium", "high", "xhigh", "max"];
const STANDBY_TITLE = "Session is closed. Sending a message reconnects it.";

function shortId(id: string) { return id.length > 14 ? `${id.slice(0, 6)}…${id.slice(-6)}` : id; }
function sessionTitle(session: SessionSummary) { return session.title || session.short_name || shortId(session.id); }
function compact(value: number) { return new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 }).format(value); }
function relativeTime(value: SessionSummary["last_active_at"]) {
  if (value === null || value === undefined) return "";
  const timestamp = typeof value === "number" ? (value < 1e12 ? value * 1000 : value) : Date.parse(value);
  if (!Number.isFinite(timestamp)) return "";
  const seconds = Math.round((timestamp - Date.now()) / 1000);
  const unit: Intl.RelativeTimeFormatUnit = Math.abs(seconds) < 60 ? "second" : Math.abs(seconds) < 3600 ? "minute" : Math.abs(seconds) < 86400 ? "hour" : "day";
  const amount = unit === "second" ? seconds : unit === "minute" ? Math.round(seconds / 60) : unit === "hour" ? Math.round(seconds / 3600) : Math.round(seconds / 86400);
  return new Intl.RelativeTimeFormat(undefined, { numeric: "auto" }).format(amount, unit);
}
function timestampMilliseconds(value: SessionSummary["last_active_at"]) {
  if (value === null || value === undefined) return 0;
  const time = typeof value === "number" ? (value < 1e12 ? value * 1000 : value) : Date.parse(value);
  return Number.isFinite(time) ? time : 0;
}
function formatElapsed(milliseconds: number) {
  const seconds = Math.floor(milliseconds / 1000);
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const remainder = seconds % 60;
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}` : `${minutes}:${String(remainder).padStart(2, "0")}`;
}
function planPrompt(goal: string) {
  const goalLine = goal.trim()
    ? `Goal: ${goal.trim()}\n\n`
    : "Goal: produce a plan for the task or request currently in focus in this session. If the goal is ambiguous, infer the most useful interpretation from the recent conversation and repo state, and state your assumption.\n\n";
  return "You are entering planning mode.\n\n" + goalLine + "Your job is to produce a clear, concrete, actionable plan. Do NOT implement anything yet: do not edit files, write patches, or change git state. You may freely read, search, run read-only commands, and analyze the codebase so the plan is grounded in how things actually work.\n\nWhen the plan is ready, present it directly in your reply inside a fenced code block whose language is `plan` (```plan ... ```). Structure the plan inside the block with these sections: a top-level `# <short plan title>` heading, then Goal, Scope / affected areas, Approach (concrete ordered steps), Validation (how each part will be verified), and Open questions / decisions.\n\nKeep it tight and high-signal. Avoid speculative rewrites and busywork. After presenting the plan card, stop and wait for the user. Do not start implementing.\n\nOnly once the user approves, use the `todo` tool to turn the plan into an executable todo list and then begin the work.";
}
function continuePrompt(note: string) {
  return `You are continuing this session.\n\nContinue where you left off. Check any incomplete todos, interrupted work, or remaining steps in this session and proceed to completion.${note.trim() ? `\n\nAdditional instructions: ${note.trim()}` : ""}`;
}
function modelIdFor(value: string | undefined, models: ModelOption[]) {
  if (!value) return "";
  return models.find((model) => model.id === value || model.model === value || model.id.endsWith(`:${value}`))?.id ?? value;
}

export function ChatWorkspace() {
  const router = useRouter();
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [sessionsLoading, setSessionsLoading] = useState(true);
  const [sessionsError, setSessionsError] = useState("");
  const locationReady = useIsClient();
  const [urlSynced, setUrlSynced] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [fetchingSessionsKey, setFetchingSessionsKey] = useState<string | null>(null);
  const [workerHint, setWorkerHint] = useState<SessionSummary | null>(null);
  // Placeholder "last active" time for a session not yet in the list; set when a session is chosen.
  const [placeholderAt, setPlaceholderAt] = useState(() => Date.now());
  const [search, setSearch] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const draft = sessionId ? drafts[sessionId] ?? "" : "";
  const setDraft = (value: string) => { if (sessionId) setDrafts((current) => ({ ...current, [sessionId]: value })); };
  const files = useChatAttachments(sessionId);
  const { attachments, isUploading: processingAttachments, addFiles } = files;
  const [attachmentError, setAttachmentError] = useState("");
  const [sendingSessionId, setSendingSessionId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [renameOpen, setRenameOpen] = useState(false);
  const [renameDraft, setRenameDraft] = useState("");
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const [mobilePanel, setMobilePanel] = useState<PanelChoice>("chat");
  const [dragActive, setDragActive] = useState(false);
  const [notice, setNotice] = useState("");
  const [actionBusy, setActionBusy] = useState("");
  const [menuOpen, setMenuOpen] = useState(false);
  const [composerError, setComposerError] = useState("");
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [completedSeconds, setCompletedSeconds] = useState<number | undefined>();
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [selectedModelProvider, setSelectedModelProvider] = useState("");
  const [effortOverride, setEffortOverride] = useState<string | null>(null);
  const [modelsOpen, setModelsOpen] = useState(false);
  const [modelQuery, setModelQuery] = useState("");
  const [showJump, setShowJump] = useState(false);
  const [seenJumpSession, setSeenJumpSession] = useState(sessionId);
  const [slashIndex, setSlashIndex] = useState(0);
  // The draft the slash popover was dismissed for with Escape; it reopens once the draft changes.
  const [slashDismissedFor, setSlashDismissedFor] = useState<string | null>(null);
  const slashListId = useId();
  const slashRowRefs = useRef<Array<HTMLDivElement | null>>([]);
  const jumpingRef = useRef(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const transcriptRef = useRef<HTMLDivElement>(null);
  const menuRef = useRef<HTMLDetailsElement>(null);
  const sendLockRef = useRef(false);
  const sendAttemptRef = useRef<{ signature: string; id: string } | null>(null);
  const pinnedRef = useRef(true);
  const sessionsRequestRef = useRef(0);
  const priorProcessingRef = useRef(false);

  useEffect(() => {
    if (!menuOpen) return;
    const onPointerDown = (event: PointerEvent) => {
      if (menuRef.current?.contains(event.target as Node)) return;
      if (menuRef.current) menuRef.current.open = false;
      setMenuOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [menuOpen]);

  useEffect(() => {
    if (!menuOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      if (menuRef.current) menuRef.current.open = false;
      setMenuOpen(false);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [menuOpen]);

  useEffect(() => {
    if (!renameOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setRenameOpen(false);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [renameOpen]);

  // Read the deep-link session once on the client (adjusting state during render).
  if (locationReady && !urlSynced) {
    setUrlSynced(true);
    setSessionId(new URLSearchParams(window.location.search).get("session"));
  }

  useEffect(() => {
    const onPopState = () => {
      const id = new URLSearchParams(window.location.search).get("session");
      setWorkerHint(null);
      setPlaceholderAt(Date.now());
      setSessionId(id);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  // A new session list request starts loading (adjusting state during render).
  const sessionsRequestKey = `${searchQuery}\u0000${sessionId ?? ""}`;
  if (locationReady && fetchingSessionsKey !== sessionsRequestKey) {
    setFetchingSessionsKey(sessionsRequestKey);
    setSessionsLoading(true);
  }

  useEffect(() => {
    if (!locationReady) return;
    let active = true;
    const sequence = ++sessionsRequestRef.current;
    const query = searchQuery.trim();
    void api.sessions(query ? SEARCH_LIMIT : SESSION_LIMIT, false, query).then((response) => {
      if (!active || sequence !== sessionsRequestRef.current) return;
      setSessions(response.sessions);
      setSessionsError("");
      if (!sessionId && !query) {
        const first = response.sessions.find((item) => item.alive) ?? response.sessions[0];
        if (first) {
          setSessionId(first.id);
          router.replace(`/chat?session=${encodeURIComponent(first.id)}`, { scroll: false });
        }
      }
    }).catch((reason: unknown) => {
      if (active && sequence === sessionsRequestRef.current) setSessionsError(reason instanceof Error ? reason.message : "Unable to load sessions");
    }).finally(() => {
      if (active && sequence === sessionsRequestRef.current) setSessionsLoading(false);
    });
    return () => { active = false; };
  }, [locationReady, router, searchQuery, sessionId]);

  useEffect(() => {
    const timer = window.setTimeout(() => setSearchQuery(search.trim()), SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [search]);

  const selectedSummary = useMemo<SessionSummary | null>(() => {
    if (!sessionId) return null;
    return sessions.find((session) => session.id === sessionId) ?? workerHint ?? {
      id: sessionId,
      short_name: shortId(sessionId),
      title: "Session",
      working_dir: "/home/ubuntu",
      status: "Loading",
      alive: true,
      last_active_at: placeholderAt,
      created_at: null,
      is_internal: false,
    };
  }, [sessions, sessionId, workerHint, placeholderAt]);
  const chat = useSessionChat(sessionId, selectedSummary);
  const sessionGoal = useSessionGoal(sessionId, chat.isProcessing);
  const goalAction = async (run: () => Promise<unknown>, message?: string) => {
    try {
      await run();
      if (message) setNotice(message);
    } catch (reason) {
      setComposerError(reason instanceof Error ? reason.message : "Goal request failed.");
    }
    await sessionGoal.refresh();
  };
  const session = chat.session ?? selectedSummary;
  const isSending = sendingSessionId === sessionId && sendingSessionId !== null;
  const isWorking = chat.isProcessing || processingAttachments || isSending;
  const title = session ? sessionTitle(session) : "Chat";
  const name = session ? session.short_name || shortId(session.id) : "No session";

  // The live title of the open session overrides its entry in the list.
  const liveTitle = chat.session?.title;
  const listedSessions = useMemo(
    () => liveTitle && sessionId ? sessions.map((item) => item.id === sessionId ? { ...item, title: liveTitle } : item) : sessions,
    [liveTitle, sessionId, sessions],
  );

  useEffect(() => {
    const wasProcessing = priorProcessingRef.current;
    if (isWorking && !wasProcessing) {
      const start = Date.now();
      setStartedAt(start);
      setElapsed(0);
      setCompletedSeconds(undefined);
    } else if (!isWorking && wasProcessing && startedAt !== null) {
      const total = Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
      setCompletedSeconds(total);
      setStartedAt(null);
      setElapsed(total * 1000);
    }
    priorProcessingRef.current = isWorking;
  }, [isWorking, startedAt]);

  useEffect(() => {
    if (!isWorking || startedAt === null) return;
    const update = () => setElapsed(Date.now() - startedAt);
    update();
    const timer = window.setInterval(update, 1000);
    return () => window.clearInterval(timer);
  }, [isWorking, startedAt]);

  // Hide the jump-to-latest button when the open session changes (adjusting state during render).
  if (seenJumpSession !== sessionId) {
    setSeenJumpSession(sessionId);
    setShowJump(false);
  }

  // Clear the reasoning override when the session or its default changes (adjusting state during render).
  const effortScope = `${sessionId}\u0000${chat.defaultEffort ?? ""}`;
  const [seenEffortScope, setSeenEffortScope] = useState(effortScope);
  if (seenEffortScope !== effortScope) {
    setSeenEffortScope(effortScope);
    setEffortOverride(null);
  }

  const lastMessageContent = chat.messages.at(-1)?.content;
  useEffect(() => {
    const node = transcriptRef.current;
    if (node && pinnedRef.current) node.scrollTop = node.scrollHeight;
  }, [chat.messages.length, chat.isProcessing, lastMessageContent, notice]);

  const refreshSessions = useCallback(async (query = searchQuery) => {
    const sequence = ++sessionsRequestRef.current;
    try {
      const response = await api.sessions(query ? SEARCH_LIMIT : SESSION_LIMIT, false, query);
      if (sequence === sessionsRequestRef.current) {
        setSessions(response.sessions);
        setSessionsError("");
      }
      return response.sessions;
    } catch (reason) {
      if (sequence === sessionsRequestRef.current) setSessionsError(reason instanceof Error ? reason.message : "Unable to load sessions");
      return [];
    }
  }, [searchQuery]);

  const selectSession = useCallback((id: string, hint?: SessionSummary) => {
    setWorkerHint(hint ?? null);
    setPlaceholderAt(Date.now());
    setSessionId(id);
    setMobilePanel("chat");
    router.replace(`/chat?session=${encodeURIComponent(id)}`, { scroll: false });
  }, [router]);

  const createSession = async () => {
    if (creating) return;
    setCreating(true);
    try {
      const created = await api.createSession({ working_dir: session?.working_dir || "/home/ubuntu" });
      const placeholder: SessionSummary = {
        id: created.session_id,
        title: "New session",
        short_name: shortId(created.session_id),
        working_dir: created.working_dir,
        status: "New",
        alive: true,
        // eslint-disable-next-line react-hooks/purity -- false positive: runs from a click handler, not during render
        last_active_at: Date.now(),
        created_at: new Date().toISOString(),
        is_internal: false,
      };
      setSessions((current) => [placeholder, ...current.filter((item) => item.id !== placeholder.id)]);
      selectSession(created.session_id);
      void refreshSessions("");
    } catch (reason) {
      setSessionsError(reason instanceof Error ? reason.message : "Unable to create session");
    } finally { setCreating(false); }
  };

  const closeMenu = () => { if (menuRef.current) menuRef.current.open = false; setMenuOpen(false); };
  const performAction = async (request: SessionActionRequest) => {
    setActionBusy(request.action);
    try {
      const response = await chat.runAction(request);
      if (response && response.ok === false) {
        setNotice(response.detail || "Action failed.");
        return;
      }
      if (request.action === "handoff") setNotice(response?.detail || chat.notice || "Handoff sent.");
      if (request.action === "rename") setRenameOpen(false);
      if (request.action === "clear") setNotice("Transcript cleared.");
      if (request.action === "clear" || request.action === "rename") void refreshSessions();
    } catch { /* Error is shown in the chat header. */ }
    finally { setActionBusy(""); }
  };

  const submit = async (event?: FormEvent) => {
    event?.preventDefault();
    const value = draft.trim();
    if ((!value && !attachments.length) || !sessionId || processingAttachments || actionBusy || sendLockRef.current) return;
    setComposerError("");
    if (value.startsWith("/") && !attachments.length) {
      const [command, ...args] = value.split(/\s+/);
      const argument = args.join(" ");
      if (command === "/model") {
        if (!argument) { setModelsOpen(true); setDraft(""); return; }
        const model = chat.models.find((item) => [item.id, item.model, item.label].some((part) => part.toLowerCase() === argument.toLowerCase()));
        if (!model) { setComposerError(`No model matches “${argument}”.`); return; }
        await chat.setModel(model.id);
        setDraft("");
        return;
      }
      if (command === "/effort") {
        const effort = argument || EFFORTS[(EFFORTS.indexOf(chat.defaultEffort) + 1) % EFFORTS.length];
        if (!EFFORTS.includes(effort)) setComposerError(`Choose one of: ${EFFORTS.join(", ")}.`);
        else await chat.setReasoningEffort(effort);
        setDraft("");
        return;
      }
      if (command === "/plan" || command === "/continue") {
        await chat.sendMessage(command === "/plan" ? planPrompt(argument) : continuePrompt(argument));
        setDraft("");
        return;
      }
      if (["/compact", "/clear", "/handoff"].includes(command)) {
        const action = command.slice(1) as "compact" | "clear" | "handoff";
        if (action === "handoff") await performAction(argument ? { action, content: argument } : { action });
        else if (action !== "clear" || window.confirm("Clear this session transcript? This cannot be undone.")) await performAction({ action });
        setDraft("");
        return;
      }
      if (command === "/goal") {
        const sub = argument.toLowerCase();
        if (!argument) {
          const goal = sessionGoal.goal;
          setNotice(goal ? `Goal (${goal.status}, pass ${goal.turns}/${goal.max_turns}): ${goal.objective}${goal.last_reason ? ` — judge: ${goal.last_reason}` : ""}` : "No goal set. Use /goal <objective> to start one.");
        } else if (sub === "pause") await goalAction(() => api.pauseGoal(sessionId), "Goal paused.");
        else if (sub === "resume") await goalAction(() => api.resumeGoal(sessionId), "Goal resumed.");
        else if (sub === "clear") await goalAction(() => api.clearGoal(sessionId), "Goal cleared.");
        else await goalAction(async () => { await api.setGoal(sessionId, argument); void chat.refresh(); });
        setDraft("");
        return;
      }
      if (command === "/new") { setDraft(""); await createSession(); return; }
      if (command === "/rename") {
        if (argument) await performAction({ action: "rename", content: argument });
        else { setRenameDraft(session?.title ?? ""); setRenameOpen(true); }
        setDraft("");
        return;
      }
    }
    try {
      const attachmentIds = readyAttachmentIds(attachments);
      const signature = JSON.stringify([sessionId, value, attachmentIds]);
      if (sendAttemptRef.current?.signature !== signature) sendAttemptRef.current = { signature, id: randomId() };
      sendLockRef.current = true;
      setSendingSessionId(sessionId);
      const response = await chat.sendMessage(value, undefined, attachmentIds, sendAttemptRef.current.id);
      if (!response?.ok) throw new Error(response?.detail || "Message was not sent.");
      // Clear only the submitted draft, not edits made while the request was in flight.
      setDrafts((current) => current[sessionId]?.trim() === value ? { ...current, [sessionId]: "" } : current);
      files.markSent(sessionId, attachments);
      sendAttemptRef.current = null;
      setAttachmentError("");
      pinnedRef.current = true;
      if (textareaRef.current) textareaRef.current.style.height = "auto";
    } catch (reason) {
      setAttachmentError(reason instanceof Error ? reason.message : "Message held. Your draft and attachments are preserved.");
    } finally {
      sendLockRef.current = false;
      setSendingSessionId(null);
    }
  };

  const slashMatches = matchSlashCommands(draft);
  const slashOpen = slashMatches.length > 0 && slashDismissedFor !== draft;
  const activeSlashIndex = Math.min(slashIndex, Math.max(slashMatches.length - 1, 0));
  const activeCommand = slashMatches[activeSlashIndex];
  const activeSlashFill = activeCommand ? (activeCommand.args ? `${activeCommand.name} ` : activeCommand.name) : "";
  useEffect(() => {
    if (slashOpen) slashRowRefs.current[activeSlashIndex]?.scrollIntoView({ block: "nearest" });
  }, [activeSlashIndex, slashOpen]);

  // Filling a command leaves the popover closed, so the next Enter sends it.
  const fillSlashCommand = (next: string) => {
    setDraft(next);
    setSlashDismissedFor(next);
    setSlashIndex(0);
    textareaRef.current?.focus();
  };

  const onComposerKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (slashOpen) {
      const count = slashMatches.length;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        setSlashIndex((activeSlashIndex + (event.key === "ArrowDown" ? 1 : count - 1)) % count);
        return;
      }
      if (event.key === "Escape") { event.preventDefault(); setSlashDismissedFor(draft); return; }
      if ((event.key === "Enter" || event.key === "Tab") && !event.shiftKey) { event.preventDefault(); fillSlashCommand(activeSlashFill); return; }
    }
    if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void submit(); }
  };

  const jumpToLatest = () => {
    const node = transcriptRef.current;
    jumpingRef.current = true;
    pinnedRef.current = true;
    setShowJump(false);
    node?.scrollTo({ top: node.scrollHeight, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  };

  const chooseWorker = (worker: SwarmWorkerSummary) => {
    const parentId = worker.parent_id || sessionId || undefined;
    const hint: SessionSummary = {
      id: worker.id,
      parent_id: parentId,
      title: worker.title || worker.label,
      short_name: worker.short_name,
      working_dir: worker.working_dir || session?.working_dir || "/home/ubuntu",
      provider: worker.provider,
      model: worker.model,
      status: worker.status,
      alive: worker.alive,
      last_active_at: worker.last_active_at,
      created_at: typeof worker.created_at === "string" ? worker.created_at : null,
      is_internal: true,
    };
    selectSession(worker.id, hint);
  };

  const modelId = modelIdFor(session?.model || chat.selectedModel, chat.models);
  const selectedModel = chat.models.find((model) => model.id === modelId);
  const availableModels = chat.models.filter((model) => model.available !== false);
  const providers = [...new Set(availableModels.map((model) => model.provider_label || model.provider.split(":")[0]).filter(Boolean))];
  const selectedProvider = selectedModel?.provider_label || selectedModel?.provider.split(":")[0] || selectedModelProvider || providers[0] || "";
  const modelOptions = availableModels.filter((model) => !selectedProvider || (model.provider_label || model.provider.split(":")[0]) === selectedProvider);
  const contextWindow = selectedModel?.context_window;
  const latestTranscript = [...chat.messages].reverse().find((message) => message.role !== "system");
  const latestInputTokens = latestTranscript?.role === "assistant" && typeof latestTranscript.input_tokens === "number" && Number.isFinite(latestTranscript.input_tokens) && latestTranscript.input_tokens >= 0 ? latestTranscript.input_tokens : null;
  const usagePercent = latestInputTokens !== null && contextWindow ? Math.min(100, Math.round(latestInputTokens / contextWindow * 100)) : null;
  const usageText = usagePercent === null || latestInputTokens === null || !contextWindow
    ? "Latest-turn input usage is unavailable. Session totals are not used."
    : `${compact(latestInputTokens)} / ${compact(contextWindow)} tokens · ${usagePercent}% · latest assistant turn`;
  const selectedEffort = effortOverride ?? session?.reasoning_effort ?? chat.defaultEffort;
  const liveCount = chat.workers.filter((worker) => worker.alive).length;
  const statusLabel = processingAttachments ? "uploading files" : isSending ? "sending message" : chat.isProcessing ? chat.phase : "idle";

  return <div className={`chat-page${inspectorOpen ? "" : " chat-page--inspector-hidden"}`}>
    <Reveal className="chat-page-intro">
      <PanelHeader title="Chat" eyebrow="Workspace / live sessions" description="Conversations, context, and coordination in one place" actions={<span className={`chat-connection chat-connection--${chat.connection}`} title={chat.connection === "standby" ? STANDBY_TITLE : undefined}><i />{chat.connection}</span>} />
    </Reveal>

    <nav className="chat-mobile-switcher" aria-label="Chat workspace panels">
      <button type="button" aria-pressed={mobilePanel === "sessions"} onClick={() => setMobilePanel("sessions")}>Sessions <span>{listedSessions.length}</span></button>
      <button type="button" aria-pressed={mobilePanel === "chat"} onClick={() => setMobilePanel("chat")}>Chat</button>
      <button type="button" aria-pressed={mobilePanel === "inspector"} onClick={() => { setInspectorOpen(true); setMobilePanel("inspector"); }}>Swarm <span>{liveCount}</span></button>
    </nav>

    <div className="chat-workspace">
      <Reveal className="chat-sidebar-reveal" delay={80}>
        <Panel className={`chat-sidebar${sidebarCollapsed ? " chat-sidebar--collapsed" : ""}${mobilePanel === "sessions" ? " chat-mobile-visible" : ""}`} aria-label="Sessions">
          <header className="chat-sidebar-head">
            <div><p className="chat-eyebrow">session index</p><h2>Sessions <span>{listedSessions.length}</span></h2></div>
            <div className="chat-sidebar-head-actions">
              <button className="chat-new-button" type="button" onClick={() => void createSession()} disabled={creating} aria-label="Create a new session" title="Create session">{creating ? "…" : "+ New"}</button>
              <button className="chat-collapse-button" type="button" onClick={() => setSidebarCollapsed((value) => !value)} aria-label={sidebarCollapsed ? "Expand sessions" : "Collapse sessions"} aria-expanded={!sidebarCollapsed}>{sidebarCollapsed ? "›" : "‹"}</button>
            </div>
          </header>
          <label className="chat-search"><span aria-hidden="true">⌕</span><input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search every session" aria-label="Search sessions" /></label>
          {sessionsError ? <p className="chat-inline-error" role="alert">{sessionsError}</p> : null}
          <div className="chat-session-list">
            {listedSessions.map((item) => <button type="button" key={item.id} className={`chat-session-row${sessionId === item.id ? " is-selected" : ""}`} onClick={() => selectSession(item.id)} title={sessionTitle(item)}>
              <i className={`session-live-dot${item.alive ? " is-live" : ""}`} aria-label={item.alive ? "Live session" : "Inactive session"} />
              <span className="chat-session-copy"><strong>{sessionTitle(item)}</strong><span className="chat-session-meta"><span>{item.model || item.provider || "Model not set"}</span><time>{relativeTime(item.last_active_at)}</time></span><span className="chat-session-dir" title={item.working_dir}>{item.working_dir}</span></span>
            </button>)}
            {!sessionsLoading && listedSessions.length === 0 ? <p className="chat-sidebar-empty">{searchQuery ? "No sessions match that search." : "No sessions yet. Create one to begin."}</p> : null}
            {sessionsLoading && listedSessions.length === 0 ? <p className="chat-sidebar-empty" role="status">Loading sessions…</p> : null}
          </div>
          <footer className="chat-sidebar-foot"><span>{listedSessions.filter((item) => item.alive).length} live</span><span>·</span><span>{listedSessions.length} shown</span></footer>
        </Panel>
      </Reveal>

      {session && sessionId ? <Reveal className={`chat-center-reveal${mobilePanel === "chat" ? " chat-mobile-visible" : ""}`} delay={160}>
        <Panel className="chat-center" aria-label="Chat conversation">
          {session.parent_id ? <div className="chat-parent-banner"><button type="button" onClick={() => selectSession(session.parent_id!)}>← Back to lead session</button><span>Worker transcript · {name}</span></div> : null}
          <header className="chat-header">
            <div className="chat-heading-block">
              <p className="chat-eyebrow">live thread <span>·</span> {name}</p>
              {renameOpen ? <form className="chat-rename-form" onSubmit={(event) => { event.preventDefault(); void performAction({ action: "rename", content: renameDraft.trim() }); }}>
                <input value={renameDraft} onChange={(event) => setRenameDraft(event.target.value)} onKeyDown={(event) => { if (event.key === "Escape") setRenameOpen(false); }} aria-label="Session title" autoFocus />
                <button type="submit" disabled={!renameDraft.trim() || actionBusy === "rename"}>Save</button><button type="button" onClick={() => setRenameOpen(false)}>Cancel</button>
              </form> : <div className="chat-title-row"><h2 title={title}>{title}</h2><details className="session-menu" ref={menuRef} open={menuOpen} onToggle={(event) => setMenuOpen(event.currentTarget.open)}>
                <summary aria-label="Session actions" aria-haspopup="menu" aria-expanded={menuOpen} title="Session actions" onClick={(event) => event.stopPropagation()}>•••</summary>
                <div className="session-menu-items" role="menu">
                  <button type="button" role="menuitem" disabled={chat.isProcessing || Boolean(actionBusy)} title="Unavailable while the session is working" onClick={() => { closeMenu(); setRenameDraft(session.title || ""); setRenameOpen(true); }}>Rename session</button>
                  <button type="button" role="menuitem" disabled={Boolean(actionBusy)} onClick={() => { closeMenu(); void performAction({ action: "compact" }); }}>Compact context</button>
                  <button type="button" role="menuitem" disabled={Boolean(actionBusy)} onClick={() => { closeMenu(); if (window.confirm("Clear this session transcript? This cannot be undone.")) void performAction({ action: "clear" }); }}>Clear transcript</button>
                  <button type="button" role="menuitem" disabled={Boolean(actionBusy)} onClick={() => { closeMenu(); void performAction({ action: "handoff" }); }}>Hand off to Discord</button>
                </div>
              </details></div>}
              <div className="chat-header-meta"><span className={`turn-phase${isWorking ? " is-busy" : ""}`} role="status"><i />{isWorking ? `Working · ${statusLabel}` : "Idle"}{isWorking ? <time>{formatElapsed(elapsed)}</time> : null}</span><span className={`chat-connection chat-connection--${chat.connection}`} title={chat.connection === "standby" ? STANDBY_TITLE : undefined}>{chat.connection}</span><span className="chat-path" title={session.working_dir}>{session.working_dir}</span></div>
            </div>
            <div className="chat-header-controls"><span className="chat-token-total" title="Cumulative session token totals">{compact(chat.tokenTotals.input)} in <i>/</i> {compact(chat.tokenTotals.output)} out</span><button type="button" className="inspector-toggle" onClick={() => setInspectorOpen((value) => !value)} aria-expanded={inspectorOpen} aria-label={inspectorOpen ? "Hide swarm inspector" : "Show swarm inspector"}>Swarm <span>{liveCount}</span></button></div>
          </header>

          {chat.error ? <div className="chat-error-banner" role="alert"><span>{chat.error}</span><button type="button" onClick={() => void chat.refresh()}>Retry</button></div> : null}
          {notice || chat.notice ? <div className="chat-notice" role="status"><span>{notice || chat.notice}</span>{/^https?:\/\//i.test(notice || chat.notice) ? <a href={notice || chat.notice} target="_blank" rel="noreferrer">Open thread ↗</a> : null}<button type="button" aria-label="Dismiss notice" onClick={() => { setNotice(""); chat.dismissNotice(); }}>×</button></div> : null}

          {chat.connection === "elsewhere" ? <div className="chat-elsewhere-banner" role="status">
            <span className="chat-elsewhere-icon" aria-hidden="true"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><rect x="2.5" y="4.5" width="13" height="9.5" rx="1.5" /><path d="M6 18.5h6" /><rect x="16.5" y="8.5" width="5" height="10" rx="1.2" /></svg></span>
            <span className="chat-elsewhere-copy"><strong>Open on another device</strong><small>Live updates paused here. Sending a message reconnects.</small></span>
            <button type="button" className="chat-elsewhere-reconnect" onClick={() => chat.reconnect()}>Reconnect</button>
          </div> : null}

          {sessionGoal.goal ? <GoalPill goal={sessionGoal.goal} onPause={() => void goalAction(() => api.pauseGoal(sessionGoal.goal!.session_id))} onResume={() => void goalAction(() => api.resumeGoal(sessionGoal.goal!.session_id))} onClear={() => void goalAction(() => api.clearGoal(sessionGoal.goal!.session_id))} /> : null}

          <div className="chat-stream-wrap">
          <div className="chat-stream" ref={transcriptRef} onScroll={(event) => {
            const node = event.currentTarget;
            const pinned = node.scrollHeight - node.scrollTop - node.clientHeight <= 80;
            // A smooth jump passes through unpinned positions; keep the button hidden until it lands.
            if (pinned) jumpingRef.current = false;
            else if (jumpingRef.current) return;
            pinnedRef.current = pinned;
            if (showJump === pinned) setShowJump(!pinned);
          }} onWheel={() => { jumpingRef.current = false; }} onTouchStart={() => { jumpingRef.current = false; }} aria-live="polite">
            <ChatTranscript sessionId={sessionId} sentAttachments={files.sentAttachments} draftAttachments={attachments} preparingAttachments={processingAttachments || isSending} onDeleteAttachment={(id) => void files.deleteSent(id)} messages={chat.messages} isProcessing={chat.isProcessing} elapsed={formatElapsed(elapsed)} completedSeconds={completedSeconds} hasOlder={chat.hasOlder} loadingOlder={chat.loadingOlder} onLoadOlder={() => void chat.loadOlder()} onOpenWorker={(id) => {
              const worker = chat.workers.find((item) => item.id === id);
              if (worker) chooseWorker(worker);
              else selectSession(id, { id, parent_id: session.id, short_name: shortId(id), title: "Worker", working_dir: session.working_dir, status: "Active", alive: true, last_active_at: Date.now(), created_at: null, is_internal: true });
            }} />
          </div>
          {showJump && !slashOpen ? <button type="button" className="chat-jump-latest" onClick={jumpToLatest} aria-label="Scroll to latest message"><svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 5v14" /><path d="m6 13 6 6 6-6" /></svg>Latest</button> : null}
          </div>

          <form className={`chat-composer-wrap${dragActive ? " is-dragging" : ""}`} onSubmit={(event) => void submit(event)} onDragOver={(event) => { if (event.dataTransfer.types.includes("Files")) { event.preventDefault(); setDragActive(true); } }} onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragActive(false); }} onDrop={(event) => { event.preventDefault(); setDragActive(false); if (!isSending) void addFiles(Array.from(event.dataTransfer.files)); }}>
            {dragActive ? <div className="chat-drop-overlay" aria-hidden="true">Drop files to attach</div> : null}
            {attachments.length ? <div className="composer-attachments" aria-label="File attachments">{attachments.map((item) => <div className={`composer-attachment composer-attachment--${item.state}`} key={item.localId}><span className="attachment-file-icon" aria-hidden="true">↥</span><div className="attachment-copy"><span title={item.file.name}>{item.file.name}</span><small role={item.state === "error" ? "alert" : "status"}>{item.state === "uploading" ? "Uploading…" : item.state === "ready" ? "Ready" : `Error: ${item.error}`}</small></div><button type="button" aria-label={`Remove ${item.file.name}`} disabled={processingAttachments || isSending} onClick={() => { files.remove(item.localId); setAttachmentError(""); }}>×</button></div>)}</div> : null}
            {slashOpen ? <div id={slashListId} role="listbox" aria-label="Slash commands" className="slash-popover">
              {slashMatches.map((command, index) => <div key={command.name} id={`${slashListId}-${index}`} role="option" aria-selected={index === activeSlashIndex} ref={(node) => { slashRowRefs.current[index] = node; }} className={`slash-command-row${index === activeSlashIndex ? " is-active" : ""}`} onMouseDown={(event) => event.preventDefault()} onMouseEnter={() => setSlashIndex(index)} onClick={() => fillSlashCommand(command.args ? `${command.name} ` : command.name)}>
                <span className="slash-command-name">{command.name}</span>{command.args ? <span className="slash-command-args">{command.args.trim()}</span> : null}<span className="slash-command-hint">{command.hint}</span>
              </div>)}
            </div> : null}
            <textarea ref={textareaRef} rows={1} value={draft} onChange={(event) => { setDraft(event.target.value); setSlashIndex(0); setComposerError(""); event.currentTarget.style.height = "auto"; event.currentTarget.style.height = `${Math.min(event.currentTarget.scrollHeight, 190)}px`; }} onKeyDown={onComposerKeyDown} aria-controls={slashOpen ? slashListId : undefined} aria-activedescendant={slashOpen ? `${slashListId}-${activeSlashIndex}` : undefined} onPaste={(event) => {
              const files = Array.from(event.clipboardData.items).flatMap((item) => { const file = item.kind === "file" ? item.getAsFile() : null; return file ? [file] : []; });
              if (files.length) { event.preventDefault(); if (!isSending) void addFiles(files); }
            }} placeholder="Message this session…  ·  type / for commands" aria-label="Message this session" />
            {attachmentError || files.error ? <p className="composer-message composer-message--error" role="alert">{attachmentError || files.error}</p> : null}
            {attachments.some((item) => item.state === "error") ? <p className="composer-message" role="alert">Message held until all files are ready. <button type="button" className="attachment-retry" disabled={processingAttachments || isSending} onClick={() => { setAttachmentError(""); void files.retry(); }}>Retry failed uploads</button></p> : null}
            {files.error ? <button type="button" className="attachment-retry" onClick={() => void files.refresh()}>Reload session files</button> : null}
            {composerError ? <p className="composer-message composer-message--error" role="alert">{composerError}</p> : null}
            <p className="composer-message">Any file · 25 MiB/file · 100 MiB/message · 10 files. Images: 4 MiB each, 12 MiB total, 8 maximum. Files are not parsed automatically.</p>
            <div className="chat-composer-toolbar">
              <div className="chat-composer-controls">
                <input ref={fileInputRef} className="composer-file-input" type="file" multiple aria-label="Attach files" disabled={processingAttachments || isSending} onChange={(event) => { const files = Array.from(event.currentTarget.files ?? []); event.currentTarget.value = ""; setAttachmentError(""); void addFiles(files); }} />
                <QuietButton type="button" className="chat-attach-button" onClick={() => fileInputRef.current?.click()} disabled={processingAttachments || isSending} aria-label="Attach files">＋ Attach</QuietButton>
                <button type="button" className="model-trigger" aria-expanded={modelsOpen} onClick={() => setModelsOpen((value) => !value)}>{selectedModel?.label || session.model || "Choose model"}<span>·</span>{selectedEffort}<span aria-hidden="true">⌄</span></button>
                {modelsOpen ? <div className="model-picker" role="group" aria-label="Model and reasoning effort">
                  {providers.length > 1 ? <label>Provider<select value={selectedProvider} onChange={(event) => { setSelectedModelProvider(event.target.value); const first = availableModels.find((model) => (model.provider_label || model.provider.split(":")[0]) === event.target.value && model.available !== false); if (first) void chat.setModel(first.id); }}><option value="">All providers</option>{providers.map((provider) => <option key={provider} value={provider}>{provider}</option>)}</select></label> : null}
                  <label>Model<select value={modelId} onChange={(event) => { const model = chat.models.find((item) => item.id === event.target.value); if (model) { setSelectedModelProvider(model.provider_label || model.provider.split(":")[0]); void chat.setModel(model.id); } }}>
                    {modelOptions.map((model) => <option key={model.id} value={model.id} disabled={!model.available}>{model.label}{model.context_window ? ` · ${compact(model.context_window)} context` : ""}</option>)}
                  </select></label>
                  <label>Reasoning<select value={selectedEffort} onChange={(event) => { setEffortOverride(event.target.value); void chat.setReasoningEffort(event.target.value); }}>{EFFORTS.map((effort) => <option key={effort} value={effort}>{effort}</option>)}</select></label>
                  <button type="button" className="model-picker-close" onClick={() => setModelsOpen(false)}>Done</button>
                </div> : null}
                <span className="composer-directory" title={session.working_dir}>{session.working_dir.split("/").filter(Boolean).slice(-2).join("/") || "/"}</span>
              </div>
              <div className="chat-composer-actions">
                <button type="button" className="usage-gauge" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={usagePercent ?? 0} aria-label={usageText} title={usageText}>
                  <svg viewBox="0 0 36 36" aria-hidden="true"><circle className="usage-track" cx="18" cy="18" r="14" /><circle className="usage-progress" cx="18" cy="18" r="14" strokeDasharray={2 * Math.PI * 14} strokeDashoffset={2 * Math.PI * 14 * (1 - (usagePercent ?? 0) / 100)} transform="rotate(-90 18 18)" /><text x="18" y="18" textAnchor="middle" dominantBaseline="central">{usagePercent === null ? "?" : `${usagePercent}%`}</text></svg>
                </button>
                {chat.isProcessing ? <QuietButton type="button" className="chat-stop-button" onClick={() => void performAction({ action: "cancel" })} disabled={actionBusy === "cancel"}>■ Stop</QuietButton> : null}
                <PillButton type="submit" className="chat-send-button" disabled={!draft.trim() && !attachments.length || processingAttachments || isSending || attachments.some((item) => item.state !== "ready") || !sessionId} aria-label={chat.isProcessing ? "Interrupt and send message" : "Send message"}>{isSending ? "Sending…" : chat.isProcessing ? "Interrupt + send" : "Send"}<span aria-hidden="true">↗</span></PillButton>
              </div>
            </div>
          </form>
        </Panel>
      </Reveal> : <Reveal className={`chat-center-reveal${mobilePanel === "chat" ? " chat-mobile-visible" : ""}`} delay={160}>
        <Panel className="chat-center chat-no-session" aria-label="Chat conversation">
          <GradientTile tone="magenta" className="chat-no-session-tile"><span className="empty-glyph" aria-hidden="true">↗</span><p className="chat-eyebrow">the working artboard</p><h2>Start a new thread.</h2><p>Choose a live session or open a fresh one. Your conversations are ready when you are.</p><PillButton onClick={() => void createSession()} disabled={creating}>{creating ? "Creating…" : "Create a session"}<span aria-hidden="true">↗</span></PillButton></GradientTile>
        </Panel>
      </Reveal>}

      {session && sessionId && inspectorOpen ? <Reveal className={`chat-inspector-reveal${mobilePanel === "inspector" ? " chat-mobile-visible" : ""}`} delay={240}><Panel className="chat-inspector-panel"><div className="inspector-topline"><span className="chat-eyebrow">session inspector</span><button type="button" onClick={() => setInspectorOpen(false)} aria-label="Hide inspector">×</button></div><div className="context-summary"><span className="chat-eyebrow">latest turn context</span><strong>{usagePercent === null ? "—" : `${usagePercent}%`}</strong><span>{usageText}</span>{usagePercent !== null ? <i><b style={{ width: `${usagePercent}%` }} /></i> : null}</div><SwarmInspector workers={chat.workers} todos={chat.todos} plan={chat.swarmPlan} loading={chat.metadataLoading} error={chat.metadataError} onSelectWorker={chooseWorker} /></Panel></Reveal> : null}
    </div>
  </div>;
}
