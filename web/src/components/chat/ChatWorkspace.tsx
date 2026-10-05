"use client";

import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { api, type ModelOption, type SessionActionRequest, type SessionSummary, type SwarmWorkerSummary } from "@/lib/api";
import { GradientTile } from "@/components/shell/GradientTile";
import { Panel } from "@/components/shell/Panel";
import { PillButton } from "@/components/shell/PillButton";
import { QuietButton } from "@/components/shell/QuietButton";
import { PanelHeader } from "@/components/shell/panel-header";
import { Reveal } from "@/components/shell/Reveal";
import { ChatTranscript } from "./ChatTranscript";
import { SwarmInspector } from "./SwarmInspector";
import { useSessionChat } from "./use-session-chat";

type Attachment = { id: string; name: string; previewUrl: string; images: NonNullable<SessionActionRequest["images"]> };
type PanelChoice = "sessions" | "chat" | "inspector";

const SESSION_LIMIT = 10;
const SEARCH_LIMIT = 50;
const SEARCH_DEBOUNCE_MS = 300;
const MAX_INLINE_TEXT_BYTES = 200_000;
const MAX_ATTACHMENTS = 4;
const MAX_FILE_BYTES = 12 * 1024 * 1024;
const MAX_ATTACHMENT_PAYLOAD_BYTES = 5 * 1024 * 1024;
const MAX_IMAGE_BYTES = 4 * 1024 * 1024;
const MAX_TOTAL_IMAGE_BYTES = 12 * 1024 * 1024;
const MAX_IMAGES_PER_SEND = 8;
const IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"];
const INLINE_TEXT_EXTENSIONS = /\.(txt|md|json|toml|ya?ml|csv|log|sh|py|tsx?|jsx?|rs|go|rb|c|cpp|h|css|html|sql|env|conf)$/i;
const EFFORTS = ["none", "minimal", "low", "medium", "high", "xhigh", "max"];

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
function decodedBase64Size(value: string) {
  const padding = value.endsWith("==") ? 2 : value.endsWith("=") ? 1 : 0;
  return Math.floor(value.length * 3 / 4) - padding;
}
function payloadSize(images: NonNullable<SessionActionRequest["images"]>) {
  return new TextEncoder().encode(JSON.stringify(images)).byteLength;
}
function imageFromUrl(url: string) {
  return new Promise<HTMLImageElement>((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("This image could not be decoded by the browser"));
    image.src = url;
  });
}
function canvasBlob(canvas: HTMLCanvasElement, type: string, quality: number) {
  return new Promise<Blob>((resolve, reject) => canvas.toBlob((blob) => blob ? resolve(blob) : reject(new Error("Unable to compress image")), type, quality));
}
function blobToDataUrl(blob: Blob) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => typeof reader.result === "string" ? resolve(reader.result) : reject(new Error("Unable to read image"));
    reader.onerror = () => reject(new Error("Unable to read image"));
    reader.readAsDataURL(blob);
  });
}
async function prepareImage(file: File, previewUrl: string) {
  if (!IMAGE_TYPES.includes(file.type)) throw new Error("Use a JPEG, PNG, WebP, GIF, or AVIF image.");
  const image = await imageFromUrl(previewUrl);
  const scale = Math.min(1, 1600 / Math.max(image.naturalWidth, image.naturalHeight));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
  canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
  const context = canvas.getContext("2d");
  if (!context) throw new Error("Image processing is unavailable in this browser.");
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  const type = file.type === "image/png" ? "image/png" : file.type === "image/webp" ? "image/webp" : "image/jpeg";
  const blob = await canvasBlob(canvas, type, 0.82);
  const dataUrl = await blobToDataUrl(blob);
  return { mime_type: blob.type, data_base64: dataUrl.slice(dataUrl.indexOf(",") + 1) };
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
  const [locationReady, setLocationReady] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [workerHint, setWorkerHint] = useState<SessionSummary | null>(null);
  const [search, setSearch] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [draft, setDraft] = useState("");
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [attachmentError, setAttachmentError] = useState("");
  const [attachmentStatus, setAttachmentStatus] = useState("");
  const [processingAttachments, setProcessingAttachments] = useState(false);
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
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const transcriptRef = useRef<HTMLDivElement>(null);
  const menuRef = useRef<HTMLDetailsElement>(null);
  const attachmentRef = useRef<Attachment[]>([]);
  const processingRef = useRef(false);
  const previewUrlsRef = useRef(new Set<string>());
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

  useEffect(() => {
    const initial = new URLSearchParams(window.location.search).get("session");
    setSessionId(initial);
    const onPopState = () => {
      const id = new URLSearchParams(window.location.search).get("session");
      setWorkerHint(null);
      setSessionId(id);
    };
    window.addEventListener("popstate", onPopState);
    setLocationReady(true);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    if (!locationReady) return;
    let active = true;
    const sequence = ++sessionsRequestRef.current;
    setSessionsLoading(true);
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
      last_active_at: Date.now(),
      created_at: null,
      is_internal: false,
    };
  }, [sessions, sessionId, workerHint]);
  const chat = useSessionChat(sessionId, selectedSummary);
  const session = chat.session ?? selectedSummary;
  const title = session ? sessionTitle(session) : "Chat";
  const name = session ? session.short_name || shortId(session.id) : "No session";

  useEffect(() => {
    if (chat.session?.title && sessionId) setSessions((current) => current.map((item) => item.id === sessionId ? { ...item, title: chat.session!.title } : item));
  }, [chat.session?.title, sessionId]);

  useEffect(() => {
    const wasProcessing = priorProcessingRef.current;
    if (chat.isProcessing && !wasProcessing) {
      const start = Date.now();
      setStartedAt(start);
      setElapsed(0);
      setCompletedSeconds(undefined);
    } else if (!chat.isProcessing && wasProcessing && startedAt !== null) {
      const total = Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
      setCompletedSeconds(total);
      setStartedAt(null);
      setElapsed(total * 1000);
    }
    priorProcessingRef.current = chat.isProcessing;
  }, [chat.isProcessing, startedAt]);

  useEffect(() => {
    if (!chat.isProcessing || startedAt === null) return;
    const update = () => setElapsed(Date.now() - startedAt);
    update();
    const timer = window.setInterval(update, 1000);
    return () => window.clearInterval(timer);
  }, [chat.isProcessing, startedAt]);

  useEffect(() => {
    setEffortOverride(null);
  }, [sessionId, chat.defaultEffort]);

  useEffect(() => {
    const node = transcriptRef.current;
    if (node && pinnedRef.current) node.scrollTop = node.scrollHeight;
  }, [chat.messages.length, chat.isProcessing, chat.messages.at(-1)?.content, notice]);

  useEffect(() => () => {
    for (const url of previewUrlsRef.current) URL.revokeObjectURL(url);
  }, []);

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
    setSessionId(id);
    setMobilePanel("chat");
    router.replace(`/chat?session=${encodeURIComponent(id)}`, { scroll: false });
  }, [router]);

  const createSession = useCallback(async () => {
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
        last_active_at: Date.now(),
        created_at: new Date().toISOString(),
        is_internal: false,
      };
      setSessions((current) => [placeholder, ...current.filter((item) => item.id !== placeholder.id)]);
      selectSession(created.session_id);
      setDraft("");
      void refreshSessions("");
    } catch (reason) {
      setSessionsError(reason instanceof Error ? reason.message : "Unable to create session");
    } finally { setCreating(false); }
  }, [creating, refreshSessions, selectSession, session?.working_dir]);

  const changeAttachments = (next: Attachment[]) => {
    attachmentRef.current = next;
    setAttachments(next);
  };
  const releasePreview = (url: string) => {
    URL.revokeObjectURL(url);
    previewUrlsRef.current.delete(url);
  };
  const clearAttachments = () => {
    attachmentRef.current.forEach((item) => releasePreview(item.previewUrl));
    changeAttachments([]);
  };

  const addFiles = useCallback(async (files: File[]) => {
    if (processingRef.current || files.length === 0) return;
    processingRef.current = true;
    setProcessingAttachments(true);
    setAttachmentError("");
    setAttachmentStatus("");
    const next = [...attachmentRef.current];
    const errors: string[] = [];
    try {
      for (const file of files) {
        const isImage = file.type.startsWith("image/");
        if (!isImage) {
          if (!(file.type.startsWith("text/") || INLINE_TEXT_EXTENSIONS.test(file.name)) || file.size > MAX_INLINE_TEXT_BYTES) {
            errors.push(`${file.name} is not supported. Images are supported, and text files must be under 200 KB.`);
            continue;
          }
          try {
            const content = await file.text();
            const extension = file.name.match(/\.([^.]+)$/)?.[1]?.toLowerCase() ?? "";
            const fence = /^ {0,3}`{3,}[ \t]*$/m.test(content) ? "~~~~" : "```";
            setDraft((value) => `${value}${value && !value.endsWith("\n") ? "\n" : ""}${fence}${extension}\n${content}${content.endsWith("\n") ? "" : "\n"}${fence}\n`);
            setAttachmentStatus(`Inlined ${file.name} · ${Math.max(1, Math.round(file.size / 1024))} KB`);
          } catch (reason) { errors.push(`${file.name}: ${reason instanceof Error ? reason.message : "could not be read"}`); }
          continue;
        }
        if (next.length >= MAX_ATTACHMENTS) { errors.push(`Choose at most ${MAX_ATTACHMENTS} image attachments.`); break; }
        if (!file.size || file.size > MAX_FILE_BYTES) { errors.push(`${file.name} must be smaller than 12 MB.`); continue; }
        const previewUrl = URL.createObjectURL(file);
        previewUrlsRef.current.add(previewUrl);
        try {
          const image = await prepareImage(file, previewUrl);
          if (decodedBase64Size(image.data_base64) > MAX_IMAGE_BYTES) throw new Error("Image must be 4 MB or smaller after compression.");
          const candidate = [...next.flatMap((item) => item.images), image];
          if (candidate.length > MAX_IMAGES_PER_SEND) throw new Error(`A message can contain at most ${MAX_IMAGES_PER_SEND} images.`);
          if (candidate.reduce((total, item) => total + decodedBase64Size(item.data_base64), 0) > MAX_TOTAL_IMAGE_BYTES) throw new Error("Images must total no more than 12 MB after compression.");
          if (payloadSize(candidate) > MAX_ATTACHMENT_PAYLOAD_BYTES) throw new Error("Images exceed the 5 MB attachment payload limit.");
          next.push({ id: `${Date.now()}-${Math.random()}`, name: file.name, previewUrl, images: [image] });
        } catch (reason) {
          releasePreview(previewUrl);
          errors.push(`${file.name}: ${reason instanceof Error ? reason.message : "could not be processed"}`);
        }
      }
      changeAttachments(next);
      setAttachmentError(errors.join(" "));
    } finally {
      processingRef.current = false;
      setProcessingAttachments(false);
    }
  }, []);

  const removeAttachment = (id: string) => {
    const target = attachmentRef.current.find((item) => item.id === id);
    if (target) releasePreview(target.previewUrl);
    changeAttachments(attachmentRef.current.filter((item) => item.id !== id));
    setAttachmentError("");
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
    const images = attachments.flatMap((item) => item.images);
    if ((!value && !images.length) || !sessionId || processingAttachments || actionBusy) return;
    setComposerError("");
    if (value.startsWith("/") && !images.length) {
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
        clearAttachments();
        return;
      }
      if (["/compact", "/clear", "/handoff"].includes(command)) {
        const action = command.slice(1) as "compact" | "clear" | "handoff";
        if (action !== "clear" || window.confirm("Clear this session transcript? This cannot be undone.")) await performAction({ action });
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
    if (images.some((image) => decodedBase64Size(image.data_base64) > MAX_IMAGE_BYTES) || images.reduce((total, image) => total + decodedBase64Size(image.data_base64), 0) > MAX_TOTAL_IMAGE_BYTES) {
      setAttachmentError("Each image must be at most 4 MB and all images must total no more than 12 MB.");
      return;
    }
    if (images.length && new TextEncoder().encode(JSON.stringify({ action: chat.isProcessing ? "soft_interrupt" : "message", content: value, images })).byteLength > MAX_ATTACHMENT_PAYLOAD_BYTES) {
      setAttachmentError("Message and images exceed the 5 MB request limit.");
      return;
    }
    try {
      await chat.sendMessage(value, images);
      setDraft("");
      clearAttachments();
      setAttachmentStatus("");
      setAttachmentError("");
      pinnedRef.current = true;
      if (textareaRef.current) textareaRef.current.style.height = "auto";
    } catch { /* Error is shown in the chat header. */ }
  };

  const onComposerKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void submit(); }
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
  const statusLabel = chat.isProcessing ? chat.phase.startsWith("running ") ? chat.phase : chat.phase : "idle";
  const visibleSessions = sessions;

  return <div className={`chat-page${inspectorOpen ? "" : " chat-page--inspector-hidden"}`}>
    <Reveal className="chat-page-intro">
      <PanelHeader title="Chat" eyebrow="Workspace / live sessions" description="Conversations, context, and coordination in one place" actions={<span className={`chat-connection chat-connection--${chat.connection}`}><i />{chat.connection}</span>} />
    </Reveal>

    <nav className="chat-mobile-switcher" aria-label="Chat workspace panels">
      <button type="button" aria-pressed={mobilePanel === "sessions"} onClick={() => setMobilePanel("sessions")}>Sessions <span>{sessions.length}</span></button>
      <button type="button" aria-pressed={mobilePanel === "chat"} onClick={() => setMobilePanel("chat")}>Chat</button>
      <button type="button" aria-pressed={mobilePanel === "inspector"} onClick={() => { setInspectorOpen(true); setMobilePanel("inspector"); }}>Swarm <span>{liveCount}</span></button>
    </nav>

    <div className="chat-workspace">
      <Reveal className="chat-sidebar-reveal" delay={80}>
        <Panel className={`chat-sidebar${sidebarCollapsed ? " chat-sidebar--collapsed" : ""}${mobilePanel === "sessions" ? " chat-mobile-visible" : ""}`} aria-label="Sessions">
          <header className="chat-sidebar-head">
            <div><p className="chat-eyebrow">session index</p><h2>Sessions <span>{sessions.length}</span></h2></div>
            <div className="chat-sidebar-head-actions">
              <button className="chat-new-button" type="button" onClick={() => void createSession()} disabled={creating} aria-label="Create a new session" title="Create session">{creating ? "…" : "+ New"}</button>
              <button className="chat-collapse-button" type="button" onClick={() => setSidebarCollapsed((value) => !value)} aria-label={sidebarCollapsed ? "Expand sessions" : "Collapse sessions"} aria-expanded={!sidebarCollapsed}>{sidebarCollapsed ? "›" : "‹"}</button>
            </div>
          </header>
          <label className="chat-search"><span aria-hidden="true">⌕</span><input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search every session" aria-label="Search sessions" /></label>
          {sessionsError ? <p className="chat-inline-error" role="alert">{sessionsError}</p> : null}
          <div className="chat-session-list">
            {visibleSessions.map((item) => <button type="button" key={item.id} className={`chat-session-row${sessionId === item.id ? " is-selected" : ""}`} onClick={() => selectSession(item.id)} title={sessionTitle(item)}>
              <i className={`session-live-dot${item.alive ? " is-live" : ""}`} aria-label={item.alive ? "Live session" : "Inactive session"} />
              <span className="chat-session-copy"><strong>{sessionTitle(item)}</strong><span className="chat-session-meta"><span>{item.model || item.provider || "Model not set"}</span><time>{relativeTime(item.last_active_at)}</time></span><span className="chat-session-dir" title={item.working_dir}>{item.working_dir}</span></span>
            </button>)}
            {!sessionsLoading && visibleSessions.length === 0 ? <p className="chat-sidebar-empty">{searchQuery ? "No sessions match that search." : "No sessions yet. Create one to begin."}</p> : null}
            {sessionsLoading && visibleSessions.length === 0 ? <p className="chat-sidebar-empty" role="status">Loading sessions…</p> : null}
          </div>
          <footer className="chat-sidebar-foot"><span>{sessions.filter((item) => item.alive).length} live</span><span>·</span><span>{sessions.length} shown</span></footer>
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
              <div className="chat-header-meta"><span className={`turn-phase${chat.isProcessing ? " is-busy" : ""}`}><i />{chat.isProcessing ? `Working · ${statusLabel}` : "Idle"}{chat.isProcessing ? <time>{formatElapsed(elapsed)}</time> : null}</span><span className={`chat-connection chat-connection--${chat.connection}`}>{chat.connection}</span><span className="chat-path" title={session.working_dir}>{session.working_dir}</span></div>
            </div>
            <div className="chat-header-controls"><span className="chat-token-total" title="Cumulative session token totals">{compact(chat.tokenTotals.input)} in <i>/</i> {compact(chat.tokenTotals.output)} out</span><button type="button" className="inspector-toggle" onClick={() => setInspectorOpen((value) => !value)} aria-expanded={inspectorOpen} aria-label={inspectorOpen ? "Hide swarm inspector" : "Show swarm inspector"}>Swarm <span>{liveCount}</span></button></div>
          </header>

          {chat.error ? <div className="chat-error-banner" role="alert"><span>{chat.error}</span><button type="button" onClick={() => void chat.refresh()}>Retry</button></div> : null}
          {notice || chat.notice ? <div className="chat-notice" role="status"><span>{notice || chat.notice}</span>{/^https?:\/\//i.test(notice || chat.notice) ? <a href={notice || chat.notice} target="_blank" rel="noreferrer">Open thread ↗</a> : null}<button type="button" aria-label="Dismiss notice" onClick={() => { setNotice(""); chat.dismissNotice(); }}>×</button></div> : null}

          <div className="chat-stream" ref={transcriptRef} onScroll={(event) => { const node = event.currentTarget; pinnedRef.current = node.scrollHeight - node.scrollTop - node.clientHeight <= 80; }} aria-live="polite">
            <ChatTranscript messages={chat.messages} isProcessing={chat.isProcessing} elapsed={formatElapsed(elapsed)} completedSeconds={completedSeconds} hasOlder={chat.hasOlder} loadingOlder={chat.loadingOlder} onLoadOlder={() => void chat.loadOlder()} onOpenWorker={(id) => {
              const worker = chat.workers.find((item) => item.id === id);
              if (worker) chooseWorker(worker);
              else selectSession(id, { id, parent_id: session.id, short_name: shortId(id), title: "Worker", working_dir: session.working_dir, status: "Active", alive: true, last_active_at: Date.now(), created_at: null, is_internal: true });
            }} />
          </div>

          <form className={`chat-composer-wrap${dragActive ? " is-dragging" : ""}`} onSubmit={(event) => void submit(event)} onDragOver={(event) => { if (event.dataTransfer.types.includes("Files")) { event.preventDefault(); setDragActive(true); } }} onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragActive(false); }} onDrop={(event) => { event.preventDefault(); setDragActive(false); void addFiles(Array.from(event.dataTransfer.files)); }}>
            {dragActive ? <div className="chat-drop-overlay" aria-hidden="true">Drop images or text files</div> : null}
            {attachments.length ? <div className="composer-attachments" aria-label="Image attachments">{attachments.map((item) => <div className="composer-attachment" key={item.id}><img src={item.previewUrl} alt="" /><span title={item.name}>{item.name}</span><button type="button" aria-label={`Remove ${item.name}`} disabled={processingAttachments} onClick={() => removeAttachment(item.id)}>×</button></div>)}</div> : null}
            <textarea ref={textareaRef} rows={1} value={draft} onChange={(event) => { setDraft(event.target.value); setComposerError(""); event.currentTarget.style.height = "auto"; event.currentTarget.style.height = `${Math.min(event.currentTarget.scrollHeight, 190)}px`; }} onKeyDown={onComposerKeyDown} onPaste={(event) => {
              const files = Array.from(event.clipboardData.items).flatMap((item) => { const file = item.kind === "file" ? item.getAsFile() : null; return file ? [file] : []; });
              if (files.length) { event.preventDefault(); void addFiles(files); }
            }} placeholder="Message this session…  ·  /plan, /compact, /handoff" aria-label="Message this session" />
            {attachmentError ? <p className="composer-message composer-message--error" role="alert">{attachmentError}</p> : null}
            {composerError ? <p className="composer-message composer-message--error" role="alert">{composerError}</p> : null}
            {processingAttachments ? <p className="composer-message" role="status">Preparing image…</p> : attachmentStatus ? <p className="composer-message" role="status">{attachmentStatus}</p> : null}
            <div className="chat-composer-toolbar">
              <div className="chat-composer-controls">
                <input ref={fileInputRef} className="composer-file-input" type="file" accept="image/jpeg,image/png,image/webp,image/gif,image/avif,text/*,.txt,.md,.json,.toml,.yaml,.yml,.csv,.log,.sh,.py,.ts,.tsx,.js,.jsx,.rs,.go,.rb,.c,.cpp,.h,.css,.html,.sql,.env,.conf" multiple aria-label="Attach image or text files" onChange={(event) => { const files = Array.from(event.currentTarget.files ?? []); event.currentTarget.value = ""; void addFiles(files); }} />
                <QuietButton type="button" className="chat-attach-button" onClick={() => fileInputRef.current?.click()} disabled={processingAttachments} aria-label="Attach images or text files">＋ Attach</QuietButton>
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
                <PillButton type="submit" className="chat-send-button" disabled={!draft.trim() && !attachments.length || processingAttachments || !sessionId} aria-label={chat.isProcessing ? "Interrupt and send message" : "Send message"}>{chat.isProcessing ? "Interrupt + send" : "Send"}<span aria-hidden="true">↗</span></PillButton>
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
