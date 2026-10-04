"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import NextImage from "next/image";
import { api, type ModelOption, type SessionActionRequest, type SessionSummary, type SwarmWorkerSummary, type TranscriptMessage, type TranscriptToolCall } from "@/lib/api";
import { formatCompact, formatRelativeTime, shortSessionName } from "@/lib/format";
import "./chat.css";
import { ChatMarkdown } from "./ChatMarkdown";
import { SwarmInspector } from "./SwarmInspector";
import { useSessionChat } from "./use-session-chat";

const EFFORTS = ["none", "minimal", "low", "medium", "high", "xhigh", "max"];
/** Sessions requested for the sidebar, and for a server-side search, which matches beyond this page. */
const SESSION_LIST_LIMIT = 10;
const SESSION_SEARCH_LIMIT = 50;
const SEARCH_DEBOUNCE_MS = 300;
const SLASH_COMMANDS = [
  { command: "/model", description: "Choose a model" },
  { command: "/effort", description: "Set reasoning effort" },
  { command: "/plan", description: "Create a plan-only response (no edits)" },
  { command: "/continue", description: "Continue where this session left off" },
  { command: "/compact", description: "Compact this session" },
  { command: "/clear", description: "Clear the transcript" },
  { command: "/handoff", description: "Hand off to Discord" },
  { command: "/new", description: "Create a new session" },
  { command: "/rename", description: "Rename this session" },
];

type ComposerImage = NonNullable<SessionActionRequest["images"]>[number];
type ComposerAttachment = { id: string; name: string; preview: string; images: ComposerImage[]; video: boolean; animated?: boolean; previewUrl?: string };

const MAX_ATTACHMENT_FILES = 4;
const MAX_ATTACHMENT_FILE_BYTES = 12 * 1024 * 1024;
const MAX_ATTACHMENT_PAYLOAD_BYTES = 5 * 1024 * 1024;
const MAX_IMAGE_PAYLOAD_BYTES = 4 * 1024 * 1024;
const MAX_TOTAL_IMAGE_PAYLOAD_BYTES = 12 * 1024 * 1024;
const MAX_IMAGES_PER_SEND = 8;
const MAX_VIDEO_FRAMES = 3;
const MAX_FRAME_DIMENSION = 1280;
const IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp", "image/gif", "image/avif"];
const INLINE_TEXT_EXTENSIONS = /\.(txt|md|json|toml|ya?ml|csv|log|sh|py|tsx?|jsx?|rs|go|rb|c|cpp|h|css|html|sql|env|conf)$/i;
const MAX_INLINE_TEXT_BYTES = 200_000;

function blobToDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => typeof reader.result === "string" ? resolve(reader.result) : reject(new Error("Unable to read attachment"));
    reader.onerror = () => reject(new Error("Unable to read attachment"));
    reader.readAsDataURL(blob);
  });
}

function dataUrlToImage(dataUrl: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("This image could not be decoded by the browser"));
    image.src = dataUrl;
  });
}

function canvasBlob(canvas: HTMLCanvasElement, type: string, quality: number): Promise<Blob> {
  return new Promise((resolve, reject) => canvas.toBlob((blob) => blob ? resolve(blob) : reject(new Error("Unable to compress attachment")), type, quality));
}

function fittedCanvas(width: number, height: number, maxDimension: number): HTMLCanvasElement {
  const scale = Math.min(1, maxDimension / Math.max(width, height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  return canvas;
}

async function prepareImage(file: File, preview: string): Promise<ComposerAttachment> {
  if (!IMAGE_TYPES.includes(file.type)) throw new Error("Use a JPEG, PNG, WebP, GIF, or AVIF image");
  const image = await dataUrlToImage(preview);
  const canvas = fittedCanvas(image.naturalWidth, image.naturalHeight, 1600);
  const context = canvas.getContext("2d");
  if (!context) throw new Error("Image processing is unavailable in this browser");
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  const mimeType = file.type === "image/png" ? "image/png" : file.type === "image/webp" ? "image/webp" : "image/jpeg";
  const blob = await canvasBlob(canvas, mimeType, 0.82);
  const dataUrl = await blobToDataUrl(blob);
  return { id: `${Date.now()}-${Math.random()}`, name: file.name, preview, previewUrl: preview, video: false, animated: file.type === "image/gif", images: [{ mime_type: blob.type, data_base64: dataUrl.slice(dataUrl.indexOf(",") + 1) }] };
}

async function prepareVideo(file: File): Promise<ComposerAttachment> {
  const url = URL.createObjectURL(file);
  const video = document.createElement("video");
  video.preload = "metadata";
  video.muted = true;
  video.playsInline = true;
  try {
    await new Promise<void>((resolve, reject) => {
      video.onloadedmetadata = () => resolve();
      video.onerror = () => reject(new Error("This video format could not be decoded by the browser"));
      video.src = url;
      video.load();
    });
    if (!Number.isFinite(video.duration) || video.duration <= 0 || !video.videoWidth || !video.videoHeight) throw new Error("This video has no readable frames");
    const times = [0.15, 0.5, 0.85].map((ratio) => video.duration * ratio).slice(0, MAX_VIDEO_FRAMES);
    const images: ComposerImage[] = [];
    let preview = "";
    for (const time of times) {
      await new Promise<void>((resolve, reject) => {
        video.onseeked = () => resolve();
        video.onerror = () => reject(new Error("Unable to sample this video"));
        video.currentTime = time;
      });
      const canvas = fittedCanvas(video.videoWidth, video.videoHeight, MAX_FRAME_DIMENSION);
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Video frame processing is unavailable in this browser");
      context.drawImage(video, 0, 0, canvas.width, canvas.height);
      const blob = await canvasBlob(canvas, "image/jpeg", 0.72);
      const dataUrl = await blobToDataUrl(blob);
      if (!preview) preview = dataUrl;
      images.push({ mime_type: blob.type, data_base64: dataUrl.slice(dataUrl.indexOf(",") + 1) });
    }
    return { id: `${Date.now()}-${Math.random()}`, name: file.name, preview, video: true, images };
  } finally {
    video.pause();
    video.removeAttribute("src");
    video.load();
    URL.revokeObjectURL(url);
  }
}

function imagePayloadSize(images: ComposerImage[]): number {
  return new TextEncoder().encode(JSON.stringify(images)).byteLength;
}

function decodedBase64Size(value: string): number {
  const padding = value.endsWith("==") ? 2 : value.endsWith("=") ? 1 : 0;
  return Math.floor(value.length * 3 / 4) - padding;
}

function displayName(session: SessionSummary): string {
  return session.short_name || shortSessionName(session.id) || session.title || "session";
}

function timeLabel(value: TranscriptMessage["timestamp"]): string {
  if (value === null || value === undefined) return "";
  const date = typeof value === "number" ? new Date(value < 1e12 ? value * 1000 : value) : new Date(value);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function formatElapsed(milliseconds: number): string {
  const totalSeconds = Math.floor(milliseconds / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  return hours
    ? `${hours}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`
    : `${minutes}:${String(seconds).padStart(2, "0")}`;
}

function formatDuration(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  if (total < 60) return `${total}s`;
  if (total < 3600) return `${Math.floor(total / 60)}m ${total % 60}s`;
  return `${Math.floor(total / 3600)}:${String(Math.floor((total % 3600) / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

type MachineActivityItem = {
  id: string;
  label: string;
  detail: string;
  silentGate?: boolean;
};

type TranscriptTurn = {
  id: string;
  userMessage?: TranscriptMessage;
  startUserMessage?: TranscriptMessage;
  assistantMessages: Array<TranscriptMessage & { afterSilentGate?: boolean }>;
  machineMessages: MachineActivityItem[];
};

function timestampMilliseconds(value: TranscriptMessage["timestamp"]): number | null {
  if (value === null || value === undefined) return null;
  const timestamp = typeof value === "number" ? (value < 1e12 ? value * 1000 : value) : Date.parse(value);
  return Number.isFinite(timestamp) ? timestamp : null;
}

function isMachineUserMessage(message: TranscriptMessage): boolean {
  if (Boolean(message.is_machine) || message.display_role === "system" || message.display_role === "background_task") return true;
  const cleaned = message.content.replace(/<system-reminder>[\s\S]*?<\/system-reminder>/gi, "").trim();
  if (!cleaned) return true;
  const lower = cleaned.toLowerCase();
  if (lower.startsWith("you have ") && lower.includes(" incomplete todo") && lower.endsWith("update the todo tool.")) return true;
  return [
    "[auto]", "[automated ", "[recovered", "[scheduled task]", "[attached image associated with the preceding tool result:",
    "🐝 **swarm await finished**", "**background task**", "**background task started**", "**background task progress**", "**background task stalled**",
    "⚠ file activity:", "dm from ", "broadcast from ", "task assigned to you by coordinator:", "plan updated", "plan approved by coordinator:",
    "plan attached to this session", "your alignment score is not high enough.", "understand the user's intent better.",
    "your understanding of the user's intent is not high enough.", "improve the goal's feedback loop.", "your feedback loop is not closed.",
    "your hill-climbability is not high enough.", "before you treat this turn as finished, double-check the weak points",
  ].some((prefix) => lower.startsWith(prefix));
}

function summarizeMachineMessage(content: string): { label: string; preview: string; silentGate: boolean } {
  const trimmed = content.trim();
  const firstLine = trimmed.split("\n", 1)[0].trim();
  if (/^🐝\s*\*\*swarm await finished\*\*/i.test(trimmed)) {
    return { label: "swarm await", preview: trimmed.split("\n").slice(1).find((line) => line.trim())?.trim() ?? "", silentGate: false };
  }
  if (/^you have \d+ incomplete todo/i.test(trimmed)) return { label: "auto-poke", preview: trimmed, silentGate: false };
  if (/^\[auto\]\s*quality checks passed/i.test(trimmed)) return { label: "quality gate", preview: "Quality checks passed · final response", silentGate: false };
  if (/^you are continuing this session\./i.test(trimmed)) return { label: "context", preview: "continuation instructions sent to server", silentGate: false };
  if (/^\[(?:auto|automated\b)[^\]]*\]/i.test(trimmed) && /do not reply/i.test(trimmed)) {
    const afterPrefix = trimmed.replace(/^\[(?:auto|automated\b)[^\]]*\]\s*/i, "");
    const sentence = afterPrefix.match(/^[\s\S]*?[.!?](?:\s|$)/)?.[0]?.trim() ?? afterPrefix.split("\n", 1)[0].trim();
    return { label: "context check", preview: sentence, silentGate: true };
  }
  if (/^\*\*background task/i.test(trimmed)) return { label: "background task", preview: firstLine.replace(/^\*+|\*+$/g, ""), silentGate: false };
  if (/^dm from /i.test(trimmed)) return { label: "swarm dm", preview: firstLine, silentGate: false };
  if (/^⚠ file activity:/i.test(trimmed)) return { label: "file activity", preview: firstLine, silentGate: false };
  if (/^you are entering planning mode\./i.test(trimmed)) return { label: "context", preview: "planning mode instructions sent to server", silentGate: false };
  return { label: "context", preview: firstLine.slice(0, 90), silentGate: /\bdo not reply\b/i.test(content) };
}

function buildPlanPrompt(goal?: string): string {
  const trimmed = goal?.trim() ?? "";
  const goalLine = trimmed
    ? `Goal: ${trimmed}\n\n`
    : "Goal: produce a plan for the task or request currently in focus in this session. If the goal is ambiguous, infer the most useful interpretation from the recent conversation and repo state, and state your assumption.\n\n";
  return (
    "You are entering planning mode.\n\n" +
    goalLine +
    "Your job is to produce a clear, concrete, actionable plan. Do NOT implement anything yet: do not edit files, write patches, or change git state. You may freely read, search, run read-only commands, and analyze the codebase so the plan is grounded in how things actually work.\n\n" +
    "When the plan is ready, present it directly in your reply inside a fenced code block whose language is `plan` (```plan ... ```). The UI renders that block as a dedicated plan card. Structure the plan inside the block with these sections: a top-level `# <short plan title>` heading, then Goal, Scope / affected areas, Approach (concrete ordered steps), Validation (how each part will be verified), and Open questions / decisions.\n\n" +
    "Keep it tight and high-signal. Avoid speculative rewrites and busywork. After presenting the plan card, stop and wait for the user. Do not start implementing.\n\n" +
    "Only once the user approves, use the `todo` tool to turn the plan into an executable todo list and then begin the work."
  );
}

function parsePlanPrompt(content: string): { commandLabel: string; contextPrompt: string } | null {
  if (!content.trimStart().startsWith("You are entering planning mode.") || !content.includes("```plan")) return null;
  const goal = content.match(/^Goal:\s*(.+)$/m)?.[1] ?? "";
  const commandLabel = goal.startsWith("produce a plan for the task or request currently in focus") ? "/plan" : `/plan ${goal.trim()}`;
  return { commandLabel, contextPrompt: content };
}

function buildContinuePrompt(note?: string): string {
  const trimmed = note?.trim() ?? "";
  const extra = trimmed ? `\n\nAdditional instructions: ${trimmed}` : "";
  return (
    "You are continuing this session.\n\n" +
    "Continue where you left off. Check any incomplete todos, interrupted work, or remaining steps in this session and proceed to completion." +
    extra
  );
}

function parseContinuePrompt(content: string): { commandLabel: string; contextPrompt: string } | null {
  if (!content.trimStart().startsWith("You are continuing this session.") || !content.includes("Continue where you left off.")) return null;
  const extra = content.match(/Additional instructions:\s*([\s\S]+)/)?.[1];
  return { commandLabel: extra ? `/continue ${extra.trim()}` : "/continue", contextPrompt: content };
}

function groupTranscriptTurns(messages: TranscriptMessage[]): TranscriptTurn[] {
  const turns: TranscriptTurn[] = [];
  let current: TranscriptTurn | undefined;
  let afterSilentGate = false;
  for (const message of messages) {
    if (message.role === "system") continue;
    if (message.role === "user") {
      if (!isMachineUserMessage(message)) {
        const commandPrompt = parsePlanPrompt(message.content) ?? parseContinuePrompt(message.content);
        current = {
          id: message.id,
          userMessage: commandPrompt ? { ...message, content: commandPrompt.commandLabel } : message,
          startUserMessage: message,
          assistantMessages: [],
          machineMessages: commandPrompt ? [{ id: `${message.id}-command-ctx`, label: "context", detail: commandPrompt.contextPrompt }] : [],
        };
        turns.push(current);
        afterSilentGate = false;
      } else {
        if (!current) {
          current = { id: message.id, startUserMessage: message, assistantMessages: [], machineMessages: [] };
          turns.push(current);
        }
        const summary = summarizeMachineMessage(message.content);
        current.machineMessages.push({ id: message.id, label: summary.label, detail: message.content, silentGate: summary.silentGate });
        afterSilentGate = summary.silentGate;
      }
      continue;
    }
    if (!current) {
      current = { id: message.id, assistantMessages: [], machineMessages: [] };
      turns.push(current);
    }
    current.assistantMessages.push({ ...message, afterSilentGate });
  }
  return turns;
}

function turnTimestampDuration(turn: TranscriptTurn): number | undefined {
  const userTimestamp = timestampMilliseconds(turn.startUserMessage?.timestamp);
  const assistantTimestamp = turn.assistantMessages
    .map((message) => timestampMilliseconds(message.timestamp))
    .filter((timestamp): timestamp is number => timestamp !== null)
    .at(-1);
  if (userTimestamp === null || assistantTimestamp === undefined || assistantTimestamp < userTimestamp) return undefined;
  return Math.floor((assistantTimestamp - userTimestamp) / 1000);
}

function modelIdFor(sessionModel: string | undefined, models: ModelOption[]): string {
  if (!sessionModel) return "";
  return models.find((model) => model.id === sessionModel || model.model === sessionModel || model.id.endsWith(`:${sessionModel}`))?.id ?? sessionModel;
}

const PROVIDER_LABELS: Record<string, string> = {
  "openai-oauth": "OpenAI",
  openai: "OpenAI",
  "antigravity-cliproxy": "Antigravity",
  antigravity: "Antigravity",
  deepseek: "DeepSeek",
  zai: "Z.AI",
  "z.ai": "Z.AI",
};

function modelProviderId(model: ModelOption): string {
  return model.provider.split(":", 1)[0].trim() || model.id.split(":", 1)[0].trim();
}

function modelProviderLabel(model: ModelOption): string {
  const provider = model.provider_label?.trim() || modelProviderId(model);
  const knownLabel = PROVIDER_LABELS[provider.toLowerCase()];
  return knownLabel ?? provider.replace(/[-_]+/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function modelLabel(value: ModelOption | string): string {
  const raw = typeof value === "string" ? value : value.label || value.model || value.id;
  const name = raw.trim().replace(/^[^:\s]+:\s*/, "");
  if (!name) return "Model n/a";
  if (!/^[a-z0-9]+(?:[-_][a-z0-9.]+)*$/i.test(name)) return name;

  const words = name.split(/[-_]+/).filter(Boolean).map((word) => {
    const lower = word.toLowerCase();
    if (lower === "gpt") return "GPT";
    if (lower === "glm") return "GLM";
    if (lower === "deepseek") return "DeepSeek";
    if (/^\d+(?:\.\d+)*$/.test(word)) return word;
    return `${word[0].toUpperCase()}${word.slice(1)}`;
  });
  if (words[0] === "GPT" && /^\d/.test(words[1] ?? "")) words.splice(0, 2, `GPT-${words[1]}`);
  return words.join(" ");
}

export function ChatWorkspace() {
  const router = useRouter();
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [sessionsLoading, setSessionsLoading] = useState(true);
  const [sessionsError, setSessionsError] = useState("");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [workerContext, setWorkerContext] = useState<{ id: string; label: string; parentId?: string } | null>(null);
  const [search, setSearch] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [draft, setDraft] = useState("");
  const [renameOpen, setRenameOpen] = useState(false);
  const [renameDraft, setRenameDraft] = useState("");
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [sidebarPreferenceLoaded, setSidebarPreferenceLoaded] = useState(false);
  const [modelPickerOpen, setModelPickerOpen] = useState(false);
  const [pickerEffort, setPickerEffort] = useState<string | null>(null);
  const [mobilePanel, setMobilePanel] = useState<"sessions" | "chat" | "inspector">("chat");
  const [slashIndex, setSlashIndex] = useState(0);
  const [creating, setCreating] = useState(false);
  const [notice, setNotice] = useState("");
  const [activeProvider, setActiveProvider] = useState("");
  const [attachments, setAttachments] = useState<ComposerAttachment[]>([]);
  const [attachmentError, setAttachmentError] = useState("");
  const [inlineFileStatus, setInlineFileStatus] = useState("");
  const [attachmentsProcessing, setAttachmentsProcessing] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const turnStartRef = useRef<number | null>(null);
  const turnProcessingRef = useRef<{ sessionId: string | null; processing: boolean }>({ sessionId: null, processing: false });
  const [lastTurnDuration, setLastTurnDuration] = useState<{ sessionId: string; seconds: number } | null>(null);
  const [turnStartedAt, setTurnStartedAt] = useState<number | null>(null);
  const [elapsedMs, setElapsedMs] = useState(0);
  const streamRef = useRef<HTMLDivElement>(null);
  const sessionsSeqRef = useRef(0);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const modelPickerRef = useRef<HTMLDivElement>(null);
  const modelPickerButtonRef = useRef<HTMLButtonElement>(null);
  const renameRef = useRef<HTMLInputElement>(null);
  const attachmentInputRef = useRef<HTMLInputElement>(null);
  const attachmentsRef = useRef<ComposerAttachment[]>([]);
  const processingAttachmentsRef = useRef(false);
  const previewUrlsRef = useRef(new Set<string>());
  const newSessionDefaultsRef = useRef<string | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    try { setSidebarCollapsed(window.localStorage.getItem("chat-sidebar-collapsed") === "1"); } catch { /* Storage can be unavailable in private browsing. */ }
    setSidebarPreferenceLoaded(true);
  }, []);

  useEffect(() => {
    if (!sidebarPreferenceLoaded || typeof window === "undefined") return;
    try { window.localStorage.setItem("chat-sidebar-collapsed", sidebarCollapsed ? "1" : "0"); } catch { /* Storage can be unavailable in private browsing. */ }
  }, [sidebarCollapsed, sidebarPreferenceLoaded]);

  useEffect(() => {
    if (!modelPickerOpen) return;
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && !modelPickerRef.current?.contains(event.target)) setModelPickerOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setModelPickerOpen(false);
        modelPickerButtonRef.current?.focus();
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [modelPickerOpen]);

  const updateAttachments = (next: ComposerAttachment[]) => {
    attachmentsRef.current = next;
    setAttachments(next);
  };
  const releasePreviewUrl = (url: string) => {
    URL.revokeObjectURL(url);
    previewUrlsRef.current.delete(url);
  };
  const clearAttachments = () => {
    attachmentsRef.current.forEach((attachment) => { if (attachment.previewUrl) releasePreviewUrl(attachment.previewUrl); });
    updateAttachments([]);
  };
  useEffect(() => () => {
    previewUrlsRef.current.forEach((url) => URL.revokeObjectURL(url));
    previewUrlsRef.current.clear();
  }, []);

  const addFiles = useCallback(async (files: File[]) => {
    if (processingAttachmentsRef.current || !files.length) return;
    processingAttachmentsRef.current = true;
    setAttachmentsProcessing(true);
    setAttachmentError("");
    setInlineFileStatus("");
    const next = [...attachmentsRef.current];
    const errors: string[] = [];
    try {
      for (const file of files) {
        const isImage = file.type.startsWith("image/");
        const isVideo = file.type.startsWith("video/");
        if (!isImage && !isVideo) {
          if (!(file.type.startsWith("text/") || INLINE_TEXT_EXTENSIONS.test(file.name)) || file.size > MAX_INLINE_TEXT_BYTES) {
            errors.push(`${file.name} is not supported: attach images/videos or keep text files under 200 KB.`);
            continue;
          }
          try {
            const content = await file.text();
            const extension = file.name.match(/\.([^.]+)$/)?.[1]?.toLowerCase() ?? "";
            const fence = /^ {0,3}`{3,}[ \t]*$/m.test(content) ? "~~~~" : "```";
            setDraft((current) => `${current}\n${fence}${extension}\n${content}${content.endsWith("\n") ? "" : "\n"}${fence}\n`);
            setInlineFileStatus(`inlined ${file.name} (${Math.max(1, Math.round(file.size / 1024))} KB)`);
          } catch (reason) {
            errors.push(`${file.name}: ${reason instanceof Error ? reason.message : "could not be read"}`);
          }
          continue;
        }
        if (next.length >= MAX_ATTACHMENT_FILES) {
          errors.push(`Choose at most ${MAX_ATTACHMENT_FILES} files.`);
          break;
        }
        if (!file.size || file.size > MAX_ATTACHMENT_FILE_BYTES) {
          errors.push(`${file.name}: file must be smaller than 12 MB.`);
          continue;
        }
        let previewUrl: string | undefined;
        try {
          let attachment: ComposerAttachment;
          if (isImage) {
            previewUrl = URL.createObjectURL(file);
            previewUrlsRef.current.add(previewUrl);
            attachment = await prepareImage(file, previewUrl);
          } else if (isVideo) {
            attachment = await prepareVideo(file);
          } else continue;
          if (attachment.images.some((image) => decodedBase64Size(image.data_base64) > MAX_IMAGE_PAYLOAD_BYTES)) throw new Error("Each image or video frame must be 4 MB or smaller after compression.");
          const candidateImages = [...next.flatMap((item) => item.images), ...attachment.images];
          if (candidateImages.length > MAX_IMAGES_PER_SEND) throw new Error(`A message can contain at most ${MAX_IMAGES_PER_SEND} images or sampled frames.`);
          if (candidateImages.reduce((total, image) => total + decodedBase64Size(image.data_base64), 0) > MAX_TOTAL_IMAGE_PAYLOAD_BYTES) throw new Error("Images and sampled frames must total no more than 12 MB after compression.");
          if (imagePayloadSize(candidateImages) > MAX_ATTACHMENT_PAYLOAD_BYTES) throw new Error("Attachments exceed the 5 MB message limit. Remove a file or choose smaller images.");
          next.push(attachment);
        } catch (reason) {
          if (previewUrl) releasePreviewUrl(previewUrl);
          errors.push(`${file.name}: ${reason instanceof Error ? reason.message : "could not be processed"}`);
        }
      }
      updateAttachments(next);
      setAttachmentError(errors.join(" "));
    } finally {
      processingAttachmentsRef.current = false;
      setAttachmentsProcessing(false);
    }
  }, []);

  const removeAttachment = (id: string) => {
    const attachment = attachmentsRef.current.find((item) => item.id === id);
    if (attachment?.previewUrl) releasePreviewUrl(attachment.previewUrl);
    updateAttachments(attachmentsRef.current.filter((item) => item.id !== id));
    setAttachmentError("");
  };

  const refreshSessions = useCallback(async (query = "") => {
    const seq = ++sessionsSeqRef.current;
    setSessionsLoading(true);
    try {
      const response = await api.sessions(query ? SESSION_SEARCH_LIMIT : SESSION_LIST_LIMIT, false, query);
      if (seq !== sessionsSeqRef.current) return [];
      setSessions(response.sessions);
      setSessionsError("");
      return response.sessions;
    } catch (reason) {
      if (seq === sessionsSeqRef.current) setSessionsError(reason instanceof Error ? reason.message : "Unable to load sessions");
      return [];
    } finally {
      if (seq === sessionsSeqRef.current) setSessionsLoading(false);
    }
  }, []);

  // Sessions are listed a page at a time, so search has to ask the server instead of filtering
  // whatever page happens to be loaded.
  useEffect(() => {
    const timer = window.setTimeout(() => setSearchQuery(search.trim()), SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [search]);

  const firstSearchRef = useRef(true);
  useEffect(() => {
    if (firstSearchRef.current) {
      firstSearchRef.current = false;
      return; // The mount effect below already requested the unfiltered list.
    }
    void refreshSessions(searchQuery);
  }, [searchQuery, refreshSessions]);

  useEffect(() => {
    let active = true;
    const initialId = new URLSearchParams(window.location.search).get("session");
    const popstate = () => setSessionId(new URLSearchParams(window.location.search).get("session"));
    window.addEventListener("popstate", popstate);
    // Shares the search sequence, so whichever request started last owns the list.
    const seq = ++sessionsSeqRef.current;
    void api.sessions(SESSION_LIST_LIMIT, false).then((response) => {
      if (!active) return;
      if (seq === sessionsSeqRef.current) {
        // A search may have started while this page was in flight; it already replaced the list.
        setSessions(response.sessions);
        setSessionsError("");
      }
      const selected = initialId ?? response.sessions[0]?.id ?? null;
      setSessionId((current) => current ?? selected);
      if (selected && !initialId) router.replace(`/chat?session=${encodeURIComponent(selected)}`, { scroll: false });
    }).catch((reason: unknown) => {
      if (active && seq === sessionsSeqRef.current) setSessionsError(reason instanceof Error ? reason.message : "Unable to load sessions");
    }).finally(() => { if (active && seq === sessionsSeqRef.current) setSessionsLoading(false); });
    return () => { active = false; window.removeEventListener("popstate", popstate); };
  }, [router]);

  const selectedSummary = useMemo(() => {
    const selected = sessions.find((item) => item.id === sessionId) ?? null;
    if (workerContext?.id === sessionId) {
      if (selected) return { ...selected, ...(workerContext.parentId ? { parent_id: workerContext.parentId } : {}) };
      const parent = sessions.find((item) => item.id === workerContext.parentId);
      return {
        id: sessionId,
        title: workerContext.label,
        short_name: shortSessionName(sessionId),
        working_dir: parent?.working_dir || "/home/ubuntu",
        status: "Active",
        alive: true,
        last_active_at: Date.now(),
        created_at: new Date().toISOString(),
        is_internal: true,
        ...(workerContext.parentId ? { parent_id: workerContext.parentId } : {}),
      };
    }
    return selected;
  }, [sessionId, sessions, workerContext]);
  const chat = useSessionChat(sessionId, selectedSummary);
  const { setModel: setSessionModel, setReasoningEffort: setSessionReasoningEffort } = chat;
  const session = chat.session;
  useEffect(() => {
    const previous = turnProcessingRef.current;
    const sameSession = previous.sessionId === sessionId;
    if (!sameSession) {
      turnStartRef.current = null;
      setTurnStartedAt(null);
      setElapsedMs(0);
      setLastTurnDuration(null);
    }
    if (chat.isProcessing && (!sameSession || !previous.processing)) {
      const startedAt = Date.now();
      turnStartRef.current = startedAt;
      setTurnStartedAt(startedAt);
      setElapsedMs(0);
      setLastTurnDuration(null);
    } else if (!chat.isProcessing && sameSession && previous.processing && turnStartRef.current !== null) {
      const duration = Date.now() - turnStartRef.current;
      turnStartRef.current = null;
      setTurnStartedAt(null);
      setElapsedMs(duration);
      if (sessionId) setLastTurnDuration({ sessionId, seconds: Math.floor(duration / 1000) });
    }
    turnProcessingRef.current = { sessionId, processing: chat.isProcessing };
  }, [chat.isProcessing, sessionId]);
  useEffect(() => {
    if (!chat.isProcessing || turnStartedAt === null) return;
    const updateElapsed = () => setElapsedMs(Date.now() - turnStartedAt);
    updateElapsed();
    const interval = window.setInterval(updateElapsed, 1000);
    return () => window.clearInterval(interval);
  }, [chat.isProcessing, turnStartedAt]);
  const title = session?.title || displayName(session ?? { id: sessionId ?? "", title: "New session", working_dir: "", status: "idle", alive: false, last_active_at: null, created_at: null, is_internal: false });
  const name = session ? displayName(session) : "new session";
  const workers = chat.swarmWorkers;
  const workerCount = workers.length;
  // Workers report in one event at a time, so the count is partial until the metadata read lands.
  const workerCountLabel = chat.metadataLoading ? "…" : String(workerCount);
  const availableModels = useMemo(() => chat.availableModels.filter((model) => model.available !== false), [chat.availableModels]);
  const modelValue = modelIdFor(session?.model || chat.selectedModel, availableModels);
  const selectedModelOption = availableModels.find((model) => model.id === modelValue);
  const latestTranscriptMessage = [...chat.messages].reverse().find((message) => message.role !== "system");
  const latestInputTokens = latestTranscriptMessage?.role === "assistant" && typeof latestTranscriptMessage.input_tokens === "number" && Number.isFinite(latestTranscriptMessage.input_tokens) && latestTranscriptMessage.input_tokens >= 0 ? latestTranscriptMessage.input_tokens : null;
  const contextWindow = selectedModelOption?.context_window;
  const contextKnown = typeof contextWindow === "number" && Number.isFinite(contextWindow) && contextWindow > 0;
  const usagePercent = latestInputTokens !== null && contextKnown && typeof contextWindow === "number" ? Math.min(100, Math.round(latestInputTokens / contextWindow * 100)) : null;
  const usageDetail = latestInputTokens !== null && contextKnown && typeof contextWindow === "number" && usagePercent !== null
    ? `${formatCompact(latestInputTokens)} / ${formatCompact(contextWindow)} tokens · ${usagePercent}% · latest turn estimate`
    : latestTranscriptMessage?.role === "user"
      ? "Latest-turn usage is unknown or stale while a newer user turn is pending. Session totals are not used."
      : latestInputTokens === null
        ? "Provider-reported input tokens for the latest assistant turn are unavailable. Session totals are not used."
        : "The selected model's context capacity is not configured. Session totals are not used.";
  const selectedModelProvider = selectedModelOption ? modelProviderId(selectedModelOption) : "";
  const providerOptions = useMemo(() => {
    const groups = new Map<string, string>();
    availableModels.forEach((model) => {
      const id = modelProviderId(model);
      if (id && !groups.has(id)) groups.set(id, modelProviderLabel(model));
    });
    return [...groups].map(([id, label]) => ({ id, label }));
  }, [availableModels]);
  const providerValue = providerOptions.some((provider) => provider.id === activeProvider)
    ? activeProvider
    : selectedModelProvider || providerOptions[0]?.id || "";
  const providerModels = chat.availableModels.filter((model) => modelProviderId(model) === providerValue);
  const currentModel = providerModels.some((model) => model.id === modelValue) ? modelValue : providerModels.find((model) => model.available !== false)?.id || providerModels[0]?.id || modelValue || availableModels[0]?.id || "";
  const currentEffort = session?.reasoning_effort || chat.defaultEffort;
  const displayedEffort = pickerEffort ?? currentEffort;
  const currentEffortIndex = Math.max(0, EFFORTS.indexOf(displayedEffort));
  useEffect(() => {
    if (selectedModelProvider) setActiveProvider(selectedModelProvider);
  }, [selectedModelProvider]);
  useEffect(() => setPickerEffort(null), [currentEffort, sessionId]);
  const filteredSessions = useMemo(() => {
    if (searchQuery) return sessions; // Already filtered server-side.
    const query = search.trim().toLowerCase();
    if (!query) return sessions;
    return sessions.filter((item) => [item.title, item.short_name, item.id, item.working_dir].some((value) => value?.toLowerCase().includes(query)));
  }, [search, searchQuery, sessions]);
  const slashSuggestions = useMemo(() => {
    if (!draft.startsWith("/")) return [];
    const first = draft.trimStart().split(/\s/, 1)[0].toLowerCase();
    return SLASH_COMMANDS.filter((item) => item.command.startsWith(first));
  }, [draft]);

  const lastMessage = chat.messages.at(-1);
  const lastAssistantMessage = [...chat.messages].reverse().find((message) => message.role === "assistant");
  const elapsedLabel = formatElapsed(elapsedMs);
  const completedTurn = sessionId && lastTurnDuration?.sessionId === sessionId ? lastTurnDuration : null;
  const transcriptTurns = useMemo(() => groupTranscriptTurns(chat.messages), [chat.messages]);
  // Autoscroll guard: follow the stream only while the user is pinned near the bottom (or just sent a message), so prepends and background refreshes never yank the viewport.
  const pinnedRef = useRef(true);
  const handleStreamScroll = useCallback(() => {
    const node = streamRef.current;
    if (!node) return;
    pinnedRef.current = node.scrollHeight - node.scrollTop - node.clientHeight <= 80;
  }, []);
  // Prepending happens above the viewport, so the stream has to be pushed down by exactly the
  // height the new page added, otherwise the reader is thrown into a different message.
  const prependAnchorRef = useRef<{ height: number; top: number } | null>(null);
  const loadOlder = chat.loadOlder;
  const loadOlderMessages = useCallback(() => {
    const node = streamRef.current;
    if (node) {
      prependAnchorRef.current = { height: node.scrollHeight, top: node.scrollTop };
      pinnedRef.current = false;
    }
    void loadOlder();
  }, [loadOlder]);
  useLayoutEffect(() => {
    const anchor = prependAnchorRef.current;
    const node = streamRef.current;
    if (!anchor || !node) return;
    prependAnchorRef.current = null;
    const delta = node.scrollHeight - anchor.height;
    if (delta > 0) node.scrollTop = anchor.top + delta;
  }, [chat.olderToken]);
  useEffect(() => {
    pinnedRef.current = true;
  }, [sessionId]);
  useEffect(() => {
    const node = streamRef.current;
    if (node && pinnedRef.current) node.scrollTop = node.scrollHeight;
  }, [chat.messages.length, chat.isProcessing, lastMessage?.content, lastMessage?.reasoning, lastMessage?.tool_calls?.length, notice]);
  useEffect(() => {
    if (renameOpen) { setRenameDraft(session?.title ?? ""); renameRef.current?.focus(); }
  }, [renameOpen, session?.title]);
  useEffect(() => { setNotice(chat.notice); }, [chat.notice]);

  useEffect(() => {
    if (!sessionId || sessionId !== newSessionDefaultsRef.current) return;
    newSessionDefaultsRef.current = null;
    void setSessionModel("zai:glm-5.3-flash").catch(() => undefined);
    void setSessionReasoningEffort("max").catch(() => undefined);
  }, [setSessionModel, setSessionReasoningEffort, sessionId]);

  const selectSession = useCallback((id: string, workerLabel?: string, workerParentId?: string) => {
    setWorkerContext(workerLabel ? { id, label: workerLabel, parentId: workerParentId } : null);
    setSessionId(id);
    setMobilePanel("chat");
    router.replace(`/chat?session=${encodeURIComponent(id)}`, { scroll: false });
  }, [router]);

  const createSession = useCallback(async () => {
    setCreating(true);
    try {
      const created = await api.createSession({ working_dir: session?.working_dir || "/home/ubuntu" });
      const list = await refreshSessions(searchQuery);
      if (!list.some((item) => item.id === created.session_id)) {
        setSessions((current) => [{ id: created.session_id, title: "New session", short_name: shortSessionName(created.session_id), working_dir: created.working_dir, status: "New", alive: true, last_active_at: Date.now(), created_at: new Date().toISOString(), is_internal: false }, ...current]);
      }
      newSessionDefaultsRef.current = created.session_id;
      selectSession(created.session_id);
    } catch (reason) {
      setSessionsError(reason instanceof Error ? reason.message : "Unable to create session");
    } finally {
      setCreating(false);
    }
  }, [refreshSessions, searchQuery, selectSession, session?.working_dir]);

  const onModelChange = (value: string) => {
    if (value) void chat.setModel(value).catch(() => undefined);
  };
  const onEffortChange = (value: string) => {
    if (value) void chat.setReasoningEffort(value).catch(() => undefined);
  };
  const onComposerModelChange = (value: string) => {
    const selected = availableModels.find((model) => model.id === value);
    if (selected) setActiveProvider(modelProviderId(selected));
    onModelChange(value);
  };

  const submit = async () => {
    const value = draft.trim();
    const images = attachments.flatMap((attachment) => attachment.images);
    if ((!value && !images.length) || !sessionId || attachmentsProcessing) return;
    if (value.startsWith("/") && !images.length) {
      const [command, ...args] = value.split(/\s+/);
      const argument = args.join(" ");
      if (command === "/model") {
        if (!argument) { modelPickerButtonRef.current?.focus(); setDraft(""); return; }
        const option = chat.availableModels.find((item) => item.id.toLowerCase() === argument.toLowerCase() || item.model.toLowerCase() === argument.toLowerCase() || item.label.toLowerCase() === argument.toLowerCase());
        onModelChange(option?.id ?? argument);
        setDraft("");
        return;
      }
      if (command === "/effort") {
        if (EFFORTS.includes(argument)) onEffortChange(argument);
        else if (!argument) {
          const current = session?.reasoning_effort ?? chat.defaultEffort;
          onEffortChange(EFFORTS[(EFFORTS.indexOf(current) + 1 + EFFORTS.length) % EFFORTS.length]);
        }
        setDraft("");
        return;
      }
      if (command === "/plan") {
        try {
          await chat.sendMessage(buildPlanPrompt(argument));
          pinnedRef.current = true;
          setDraft("");
          clearAttachments();
          setInlineFileStatus("");
          setAttachmentError("");
          if (textareaRef.current) textareaRef.current.style.height = "auto";
        } catch { /* The hook exposes delivery errors. */ }
        return;
      }
      if (command === "/continue") {
        try {
          await chat.sendMessage(buildContinuePrompt(argument));
          pinnedRef.current = true;
          setDraft("");
          clearAttachments();
          setInlineFileStatus("");
          setAttachmentError("");
          if (textareaRef.current) textareaRef.current.style.height = "auto";
        } catch { /* The hook exposes delivery errors. */ }
        return;
      }
      if (command === "/compact" || command === "/clear" || command === "/handoff") {
        try {
          const response = await chat.runAction({ action: command.slice(1) as "compact" | "clear" | "handoff" });
          if (command === "/handoff") setNotice(response?.detail || "Handoff sent to Discord.");
        } catch { /* The hook exposes the request error in the stream header. */ }
        setDraft("");
        return;
      }
      if (command === "/new") { setDraft(""); await createSession(); return; }
      if (command === "/rename") {
        if (argument) {
          try { await chat.runAction({ action: "rename", content: argument }); setRenameOpen(false); } catch { /* Keep the error visible in the header. */ }
        } else setRenameOpen(true);
        setDraft("");
        return;
      }
    }
    const action = chat.isProcessing ? "soft_interrupt" : "message";
    if (images.some((image) => decodedBase64Size(image.data_base64) > MAX_IMAGE_PAYLOAD_BYTES) || images.reduce((total, image) => total + decodedBase64Size(image.data_base64), 0) > MAX_TOTAL_IMAGE_PAYLOAD_BYTES) {
      setAttachmentError("Each image must be at most 4 MB and all images must total no more than 12 MB after compression.");
      return;
    }
    if (images.length && new TextEncoder().encode(JSON.stringify({ action, content: value, images })).byteLength > MAX_ATTACHMENT_PAYLOAD_BYTES) {
      setAttachmentError("Message and attachments exceed the 5 MB payload limit. Shorten the message or remove a file.");
      return;
    }
    try {
      await chat.sendMessage(value, images);
      pinnedRef.current = true;
      setDraft("");
      clearAttachments();
      setInlineFileStatus("");
      setAttachmentError("");
      if (textareaRef.current) textareaRef.current.style.height = "auto";
    } catch { /* The hook exposes delivery errors. */ }
  };

  const handleComposerKeyDown = (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (slashSuggestions.length && event.key === "ArrowDown") { event.preventDefault(); setSlashIndex((index) => (index + 1) % slashSuggestions.length); return; }
    if (slashSuggestions.length && event.key === "ArrowUp") { event.preventDefault(); setSlashIndex((index) => (index + slashSuggestions.length - 1) % slashSuggestions.length); return; }
    if (slashSuggestions.length && event.key === "Enter" && !event.shiftKey) {
      const [command] = draft.trim().split(/\s+/, 1);
      const complete = SLASH_COMMANDS.some((item) => item.command === command);
      if (!complete || draft.trim() === command) {
        event.preventDefault();
        if (draft.trim() === command && ["/plan", "/continue", "/effort", "/compact", "/clear", "/handoff", "/new", "/rename"].includes(command)) void submit();
        else {
          setDraft(`${slashSuggestions[slashIndex]?.command ?? slashSuggestions[0].command} `);
          setSlashIndex(0);
          if (command === "/model") window.setTimeout(() => modelPickerButtonRef.current?.focus(), 0);
        }
        return;
      }
    }
    if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void submit(); }
  };

  const setWorkerSession = (worker: SwarmWorkerSummary) => selectSession(worker.id, worker.label || worker.short_name, worker.parent_id || session?.id || undefined);
  const parentId = session?.parent_id || (workerContext?.id === sessionId ? workerContext.parentId : undefined);
  const parentName = parentId ? sessions.find((item) => item.id === parentId)?.short_name || shortSessionName(parentId) : "";
  const isOffline = chat.connection === "offline" || chat.phase === "offline";
  const phaseLabel = isOffline ? "offline" : chat.isProcessing ? chat.phase.startsWith("running ") ? chat.phase : chat.phase === "thinking" ? "thinking" : "streaming" : "idle";
  const showDescriptivePhase = /^(?:running .+|sending context|waiting for response|connecting|refreshing auth|compacting|retrying .+)$/i.test(chat.phase);

  return (
    <div className={`chat-workspace ${inspectorOpen ? "" : "inspector-collapsed"} ${sidebarCollapsed ? "sidebar-collapsed" : ""}`}>
      <nav className="chat-mobile-switcher" aria-label="Chat workspace panels">
        <button type="button" className={mobilePanel === "sessions" ? "active" : ""} onClick={() => setMobilePanel("sessions")}>Sessions <span>{sessions.length}</span></button>
        <button type="button" className={mobilePanel === "chat" ? "active" : ""} onClick={() => setMobilePanel("chat")}>Chat</button>
        <button type="button" className={mobilePanel === "inspector" ? "active" : ""} onClick={() => { setInspectorOpen(true); setMobilePanel("inspector"); }}>Swarm <span>{workerCountLabel}</span></button>
      </nav>

      <aside className={`chat-sidebar ${sidebarCollapsed ? "collapsed" : ""} ${mobilePanel === "sessions" ? "mobile-visible" : ""}`} aria-label="Sessions">
        <header className="chat-sidebar-head">
          <div><p className="chat-eyebrow">session index</p><h1>Sessions <span>{sessions.length}</span></h1></div>
          <div className="chat-sidebar-head-actions">
            <button className="chat-new-button" type="button" onClick={() => void createSession()} disabled={creating} aria-label="New session" title="New session">{creating ? "…" : sidebarCollapsed ? "+" : "+ New"}</button>
            <button className="chat-sidebar-toggle" type="button" onClick={() => setSidebarCollapsed((collapsed) => !collapsed)} aria-expanded={!sidebarCollapsed} aria-label={sidebarCollapsed ? "Expand sessions" : "Collapse sessions"} title={sidebarCollapsed ? "Expand sessions" : "Collapse sessions"}>{sidebarCollapsed ? "›" : "‹"}</button>
          </div>
        </header>
        <label className="chat-search"><span aria-hidden="true">⌕</span><input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search sessions" aria-label="Search sessions" /></label>
        {sessionsError ? <p className="chat-inline-error">{sessionsError}</p> : null}
        <div className="chat-session-list">
          {filteredSessions.map((item) => <button type="button" key={item.id} className={`chat-session-row ${sessionId === item.id ? "active" : ""}`} onClick={() => selectSession(item.id)} aria-label={item.title || item.short_name || shortSessionName(item.id)} title={item.title || item.short_name || shortSessionName(item.id)}>
            <span className={`liveness-dot ${item.alive ? "alive" : ""}`} aria-label={item.alive ? "live" : "not live"} />
            <span className="chat-session-copy">
              <span className="chat-session-title">{item.title || item.short_name || shortSessionName(item.id)}<small>{item.short_name || shortSessionName(item.id)}</small></span>
              <span className="chat-session-row-meta"><span className="chat-model-badge">{modelLabel(item.model || "model n/a")}</span><time>{formatRelativeTime(item.last_active_at)}</time></span>
              <span className="chat-session-dir" title={item.working_dir}>{item.working_dir}</span>
            </span>
          </button>)}
          {!sessionsLoading && filteredSessions.length === 0 ? <p className="chat-sidebar-empty">{search ? "No sessions match this search." : "No sessions yet. Create one to begin."}</p> : null}
          {sessionsLoading && sessions.length === 0 ? <p className="chat-sidebar-empty">Loading sessions…</p> : null}
        </div>
        <footer className="chat-sidebar-foot"><span className="connection-dot connected" />{sessions.filter((item) => item.alive).length} live · {sessions.length} shown</footer>
      </aside>

      <section className={`chat-center ${mobilePanel === "chat" ? "mobile-visible" : ""}`} aria-label="Chat conversation">
        {session ? <>
          {parentId ? <div className="chat-parent-banner">
            <button type="button" onClick={() => selectSession(parentId)}>← Back to lead session <strong>{parentName}</strong></button>
            <span>Swarm worker · {workerContext?.id === sessionId ? workerContext.label : session.title || name}</span>
          </div> : null}
          <header className="chat-header">
            <div className="chat-heading-block">
              <p className="chat-eyebrow">{name} <span>·</span> conversation</p>
              {renameOpen ? <form className="chat-rename-form" onSubmit={(event) => { event.preventDefault(); void chat.runAction({ action: "rename", content: renameDraft }).then(() => setRenameOpen(false)).catch(() => undefined); }}>
                <input ref={renameRef} value={renameDraft} onChange={(event) => setRenameDraft(event.target.value)} aria-label="Session title" />
                <button type="submit">Save</button><button type="button" onClick={() => setRenameOpen(false)}>Cancel</button>
              </form> : <div className="chat-title-row"><h2>{title}</h2><button type="button" className="chat-icon-button" aria-label="Rename session" onClick={() => setRenameOpen(true)}>✎</button></div>}
              <div className="chat-header-meta"><span className={`turn-phase ${isOffline ? "offline" : chat.isProcessing ? "busy" : ""}`}>{chat.isProcessing && !isOffline ? <WorkingBubbles label={showDescriptivePhase ? `Working · ${chat.phase}` : undefined} elapsed={elapsedLabel} /> : <><i />{phaseLabel}</>}</span><span className={`chat-connection-state ${chat.connection}`}>{chat.connection === "connected" ? "live" : chat.connection}</span><span className="chat-path" title={session.working_dir}>{session.working_dir}</span></div>
            </div>
            <div className="chat-header-controls">
              <span className="chat-token-count" title="Cumulative session tokens">{formatCompact(chat.tokenTotals.input)} in <i>/</i> {formatCompact(chat.tokenTotals.output)} out</span>
              <button className={`chat-inspector-toggle ${inspectorOpen ? "active" : ""}`} type="button" onClick={() => setInspectorOpen((open) => !open)} aria-expanded={inspectorOpen} aria-label="Toggle swarm and todo inspector">⌘ <span>{workerCountLabel}</span></button>
            </div>
          </header>
          {chat.error ? <div className="chat-error-banner" role="alert">{chat.error}<button type="button" onClick={() => void chat.refresh()}>Retry</button></div> : null}
          {notice ? <div className="chat-notice" role="status">{/^https?:\/\//i.test(notice) ? <><span>Discord thread ready</span><a href={notice} target="_blank" rel="noreferrer">Open thread ↗</a></> : <span>{notice}</span>}<button type="button" aria-label="Dismiss notice" onClick={() => setNotice("")}>×</button></div> : null}
          <div className="chat-stream" ref={streamRef} onScroll={handleStreamScroll} aria-live="polite">
            {chat.hasOlder || chat.loadingOlder ? <div className="chat-load-older">
              <button type="button" className="quiet-button" data-testid="load-older" onClick={loadOlderMessages} disabled={chat.loadingOlder} aria-busy={chat.loadingOlder}>
                {chat.loadingOlder ? "loading older…" : "load older messages"}
              </button>
            </div> : null}
            {transcriptTurns.length ? transcriptTurns.map((turn, index) => <TurnBlock key={turn.id} turn={turn} isLastTurn={index === transcriptTurns.length - 1} isProcessing={chat.isProcessing} completedDurationSeconds={!chat.isProcessing && turn.assistantMessages.some((message) => message.id === lastAssistantMessage?.id) ? completedTurn?.seconds : undefined} onCancelQueued={chat.cancelQueued} onOpenWorker={(id) => selectSession(id, shortSessionName(id), session?.id || undefined)} />) : <div className="chat-empty-state"><span className="chat-empty-mark">▸</span><h3>Continue this session.</h3><p>Send a prompt to continue. This session keeps running on the server while you’re away.</p></div>}
          </div>
          <div className={`chat-composer-wrap ${dragActive ? "drag-active" : ""}`} onDragOver={(event) => { if (event.dataTransfer.types.includes("Files")) { event.preventDefault(); setDragActive(true); } }} onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragActive(false); }} onDrop={(event) => { event.preventDefault(); setDragActive(false); void addFiles(Array.from(event.dataTransfer.files)); }}>
            {dragActive ? <div className="chat-drop-overlay" aria-hidden="true">Drop images, videos, or text files</div> : null}
            {slashSuggestions.length ? <div className="slash-menu" role="listbox" aria-label="Slash commands">
              {slashSuggestions.map((item, index) => <button type="button" role="option" aria-selected={index === slashIndex} key={item.command} onMouseDown={(event) => event.preventDefault()} onClick={() => { setDraft(`${item.command} `); setSlashIndex(0); textareaRef.current?.focus(); if (item.command === "/model") window.setTimeout(() => modelPickerButtonRef.current?.focus(), 0); }}><strong>{item.command}</strong><span>{item.description}</span><kbd>↵</kbd></button>)}
            </div> : null}
            <div className="chat-composer">
              {attachments.length ? <div className="composer-attachments" aria-label="Attachments">
                {attachments.map((attachment) => <div className="composer-attachment" key={attachment.id}>
                  <NextImage src={attachment.preview} alt="" width={90} height={54} unoptimized />
                  <span className="composer-attachment-kind">{attachment.video ? `video · ${attachment.images.length} sampled frames` : attachment.animated ? "GIF · first frame" : "image"}</span>
                  <span className="composer-attachment-name" title={attachment.name}>{attachment.name}</span>
                  <button type="button" aria-label={`Remove ${attachment.name}`} disabled={attachmentsProcessing} onClick={() => removeAttachment(attachment.id)}>×</button>
                </div>)}
              </div> : null}
              <textarea ref={textareaRef} value={draft} onChange={(event) => { setDraft(event.target.value); setSlashIndex(0); event.currentTarget.style.height = "auto"; event.currentTarget.style.height = `${Math.min(event.currentTarget.scrollHeight, 190)}px`; }} onKeyDown={handleComposerKeyDown} onPaste={(event) => { const files = Array.from(event.clipboardData.items).flatMap((item) => { const file = item.kind === "file" ? item.getAsFile() : null; return file ? [file] : []; }); if (files.length) { event.preventDefault(); void addFiles(files); } }} placeholder="Message this session…" aria-label="Message this session" rows={1} />
              {attachmentError ? <p className="composer-attachment-error" role="alert">{attachmentError}</p> : null}
              {attachmentsProcessing ? <p className="composer-attachment-status" role="status">Preparing attachments…</p> : null}
              {inlineFileStatus ? <p className="composer-inline-status" role="status">{inlineFileStatus}</p> : null}
              <div className="chat-composer-toolbar">
                <div className="chat-composer-left">
                  <div className="chat-composer-attach">
                    <input ref={attachmentInputRef} className="composer-file-input" type="file" accept="image/jpeg,image/png,image/webp,image/gif,image/avif,video/*,text/*,.txt,.md,.json,.toml,.yaml,.yml,.csv,.log,.sh,.py,.ts,.tsx,.js,.jsx,.rs,.go,.rb,.c,.cpp,.h,.css,.html,.sql,.env,.conf" multiple aria-label="Choose images, videos, or text files" onChange={(event) => { const files = Array.from(event.currentTarget.files ?? []); event.currentTarget.value = ""; void addFiles(files); }} />
                    <button className="chat-attach-button" type="button" onClick={() => attachmentInputRef.current?.click()} disabled={attachmentsProcessing} aria-label="Attach images, videos, or text files" title="Attach images, videos, or text files">
                      <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M7.2 10.7 12.8 5a3 3 0 0 1 4.2 4.2l-7.1 7.1a4.8 4.8 0 0 1-6.8-6.8l7.1-7.1" /></svg><span>Attach</span>
                    </button>
                  </div>
                  <div className="chat-composer-context">
                    <div className="chat-model-picker" ref={modelPickerRef}>
                      <button ref={modelPickerButtonRef} type="button" className="chat-model-picker-trigger" aria-haspopup="dialog" aria-expanded={modelPickerOpen} aria-controls="chat-model-picker" aria-label={`${modelLabel(currentModel)} · ${displayedEffort}`} onClick={() => setModelPickerOpen((open) => !open)}>{modelLabel(currentModel)} <span aria-hidden="true">·</span> {displayedEffort}<span className="chat-model-picker-chevron" aria-hidden="true">⌄</span></button>
                      {modelPickerOpen ? <div className="chat-model-picker-panel" id="chat-model-picker" role="dialog" aria-label="Choose model and reasoning effort">
                        <div className="chat-model-picker-columns">
                          <div className="chat-model-picker-providers" role="listbox" aria-label="Providers">
                            {providerOptions.map((provider) => <button type="button" role="option" aria-selected={providerValue === provider.id} key={provider.id} onClick={() => setActiveProvider(provider.id)}>{provider.label}</button>)}
                          </div>
                          <div className="chat-model-picker-models" role="listbox" aria-label={`${providerOptions.find((provider) => provider.id === providerValue)?.label ?? "Provider"} models`}>
                            {providerModels.map((model) => <button type="button" role="option" aria-selected={currentModel === model.id} key={model.id} disabled={model.available === false} onClick={() => { onComposerModelChange(model.id); setModelPickerOpen(false); modelPickerButtonRef.current?.focus(); }}><span>{modelLabel(model)}</span>{typeof model.context_window === "number" ? <small>{formatCompact(model.context_window)}</small> : null}</button>)}
                          </div>
                        </div>
                        <div className="chat-model-picker-effort">
                          <label htmlFor="chat-model-picker-effort"><span>Reasoning effort</span><strong>{displayedEffort}</strong></label>
                          <input id="chat-model-picker-effort" type="range" min={0} max={6} step={1} value={currentEffortIndex} aria-label="Reasoning effort" onChange={(event) => { const effort = EFFORTS[Number(event.target.value)]; setPickerEffort(effort); onEffortChange(effort); }} />
                        </div>
                      </div> : null}
                    </div>
                    <span className="composer-working-dir" title={session.working_dir}>⌁ {session.working_dir.split("/").filter(Boolean).slice(-2).join("/") || "/"}</span>
                  </div>
                </div>
                <div className="chat-composer-actions">
                  <div className="composer-usage-control">
                    <button type="button" className="composer-usage-trigger" aria-label={usageDetail} aria-describedby="composer-usage-detail">
                      <svg className={`composer-usage-gauge ${usagePercent === null ? "unknown" : ""}`} viewBox="0 0 32 32" aria-hidden="true"><circle className="composer-usage-track" cx="16" cy="16" r="12" /><circle className="composer-usage-progress" cx="16" cy="16" r="12" transform="rotate(-90 16 16)" strokeDasharray={2 * Math.PI * 12} strokeDashoffset={2 * Math.PI * 12 * (1 - (usagePercent ?? 0) / 100)} /><text x="16" y="16" textAnchor="middle" dominantBaseline="central">{usagePercent === null ? "?" : `${usagePercent}%`}</text></svg>
                    </button>
                    <span className="composer-usage-tooltip" role="tooltip" id="composer-usage-detail">{usageDetail}</span>
                  </div>
                  {chat.isProcessing ? <button className="chat-stop-button" type="button" onClick={() => void chat.runAction({ action: "cancel" }).catch(() => undefined)}>Stop</button> : null}
                  <button className="chat-send-button" type="button" onClick={() => void submit()} disabled={attachmentsProcessing || (!draft.trim() && !attachments.length)}>{chat.isProcessing ? "Queue interrupt" : "Send"}<span aria-hidden="true">↗</span></button>
                </div>
              </div>
            </div>
            <p className="composer-hint">Enter to send <span>·</span> Shift+Enter for a new line <span>·</span> / for commands <span>·</span> videos send up to 3 sampled frames</p>
          </div>
        </> : <div className="chat-no-session"><div><p className="chat-eyebrow">sessions</p><h2>{sessionsLoading ? "Loading workspace…" : "Choose a session."}</h2><p>{sessionsError || "Create a session to begin."}</p><button className="chat-send-button" type="button" onClick={() => void createSession()} disabled={creating}>{creating ? "Creating…" : "+ New session"}</button></div></div>}
      </section>

      <div className={`chat-inspector-wrap ${inspectorOpen ? "open" : ""} ${mobilePanel === "inspector" ? "mobile-visible" : ""}`}>
        {session ? <SwarmInspector workers={workers} todos={chat.todos} swarmPlan={chat.swarmPlan} metadataLoading={chat.metadataLoading} metadataError={chat.metadataError} onSelectWorker={setWorkerSession} /> : null}
      </div>
    </div>
  );
}

function TurnBlock({ turn, isLastTurn, isProcessing, completedDurationSeconds, onCancelQueued, onOpenWorker }: { turn: TranscriptTurn; isLastTurn: boolean; isProcessing: boolean; completedDurationSeconds?: number; onCancelQueued: (id: string) => void; onOpenWorker: (id: string) => void }) {
  const [activityOpen, setActivityOpen] = useState(false);
  const isWorking = turn.assistantMessages.some((message) => message.isStreaming) || (isProcessing && isLastTurn);
  const nonEmptyAssistantMessages = turn.assistantMessages.filter((message) => message.content.trim());
  const answerMessage = [...nonEmptyAssistantMessages].reverse().find((message) => !message.afterSilentGate) ?? nonEmptyAssistantMessages.at(-1);
  const intermediateAssistantMessages = nonEmptyAssistantMessages.filter((message) => message !== answerMessage);
  const hasAssistantContent = turn.assistantMessages.some((message) => message.content.trim() || message.reasoning?.trim() || message.tool_calls?.length);
  const userMessage = turn.userMessage;
  const hasActivityLine = Boolean(userMessage) || isWorking || hasAssistantContent || turn.machineMessages.length > 0;
  const timestamp = userMessage ? timeLabel(userMessage.timestamp) : "";
  const durationSeconds = !isWorking ? completedDurationSeconds ?? turnTimestampDuration(turn) : undefined;
  const expanded = activityOpen && (hasAssistantContent || turn.machineMessages.length > 0);
  const answer = answerMessage?.content.trim() ?? "";
  if (!userMessage && !hasActivityLine) return null;
  return <div className="turn-block">
    {userMessage ? <article className="user-turn">
      <div className="user-turn-meta"><span>you</span>{timestamp ? <time>{timestamp}</time> : null}{userMessage.isQueued ? <span className="queued-pill">queued interrupt</span> : null}{userMessage.isQueued ? <button type="button" className="queued-cancel" onClick={() => onCancelQueued(userMessage.id)}>cancel</button> : null}</div>
      <p>{userMessage.content}</p>
    </article> : null}
    {hasActivityLine ? <article className="assistant-turn">
      <button type="button" className={`turn-activity-toggle ${isWorking ? "running" : durationSeconds !== undefined ? "worked" : "muted"}`} onClick={() => setActivityOpen((open) => !open)} aria-expanded={expanded}>
        <span className={`turn-activity-chevron ${expanded ? "open" : ""}`} aria-hidden="true">▸</span>
        {isWorking ? <WorkingBubbles /> : durationSeconds !== undefined ? <span>Worked for {formatDuration(durationSeconds)}</span> : <span>Turn activity</span>}
      </button>
      {expanded ? <div className="turn-activity">
        {turn.machineMessages.map((item) => <MachineContextPill key={item.id} item={item} />)}
        {intermediateAssistantMessages.map((message) => <MachineContextPill key={`${message.id}-note`} item={{ id: `${message.id}-note`, label: "assistant note", detail: message.content }} />)}
        {turn.assistantMessages.map((message) => message.reasoning ? <ThoughtPill key={`${message.id}-thought`} reasoning={message.reasoning} streaming={Boolean(message.isStreaming)} /> : null)}
        {turn.assistantMessages.flatMap((message) => (message.tool_calls ?? []).map((call) => <ToolCallPill key={`${message.id}-${call.id}`} call={call} onOpenWorker={onOpenWorker} />))}
      </div> : null}
      {!isWorking && answer ? <ChatMarkdown content={answer} /> : null}
    </article> : null}
  </div>;
}

function WorkingBubbles({ label = "Working", elapsed }: { label?: string; elapsed?: string }) {
  return <span className="working-indicator" role="status" aria-live="polite">
    <span className="working-label">{label}{elapsed ? <span className="working-time"> {elapsed}</span> : null}</span>
    <span className="working-bubbles" aria-hidden="true"><i /><i /><i /></span>
  </span>;
}

function ThoughtPill({ reasoning, streaming }: { reasoning: string; streaming: boolean }) {
  const [open, setOpen] = useState(false);
  const preview = reasoning.split(/\s+/).slice(0, 12).join(" ");
  return <div className={`thought-group ${open ? "expanded" : ""}`}>
    <button type="button" className="thought-pill" onClick={() => setOpen((value) => !value)} aria-expanded={open}><span className={`thought-chevron ${open ? "open" : ""}`}>▸</span>{streaming ? <span className="thinking-dot" aria-hidden="true" /> : null}<strong>{streaming ? "Thinking…" : "Thought"}</strong><span className="thought-preview">{preview}{reasoning.split("\n").length > 1 ? ` · ${reasoning.split("\n").length} lines` : ""}</span></button>
    {open ? <pre className="thought-content">{reasoning}</pre> : null}
  </div>;
}

function MachineContextPill({ item }: { item: MachineActivityItem }) {
  const [open, setOpen] = useState(false);
  const { preview } = summarizeMachineMessage(item.detail);
  return <div className={`thought-group ${open ? "expanded" : ""}`}>
    <button type="button" className="thought-pill" onClick={() => setOpen((value) => !value)} aria-expanded={open}>
      <span className={`thought-chevron ${open ? "open" : ""}`} aria-hidden="true">▸</span>
      <strong>{item.label}</strong><span className="thought-preview">{preview}</span>
    </button>
    {open ? <pre className="thought-content">{item.detail}</pre> : null}
  </div>;
}

function ToolCallPill({ call, onOpenWorker }: { call: TranscriptToolCall; onOpenWorker: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const status = call.status === "succeeded" ? "done" : call.status === "failed" ? "failed" : call.status === "streaming" ? "streaming" : "running";
  const summary = call.intent || call.input?.split("\n")[0] || "tool call";
  const terminal = call.error || call.output || call.input || "No tool output yet.";
  const copy = async () => {
    try { await navigator.clipboard.writeText(terminal); setCopied(true); window.setTimeout(() => setCopied(false), 1300); } catch { setCopied(false); }
  };
  return <div className={`tool-call-group ${open ? "expanded" : ""}`}>
    <div className="tool-call-pill-row">
      <button type="button" className="tool-call-pill" onClick={() => setOpen((value) => !value)} aria-expanded={open}><span className={`thought-chevron ${open ? "open" : ""}`}>▸</span><strong>{call.name}</strong><span className={`tool-intent ${status === "running" || status === "streaming" ? "active" : ""}`}>· {summary}</span></button>
      <span className={`tool-status ${status}`} role="status" aria-label={`Tool ${status}`}><i className={`tool-status-dot ${status}`} aria-hidden="true" />{status === "failed" ? <span>failed</span> : null}</span>
      {call.spawned_session_id ? <button className="open-worker-chip" type="button" onClick={() => onOpenWorker(call.spawned_session_id!)}>Open worker ({shortSessionName(call.spawned_session_id)}) →</button> : null}
    </div>
    {open ? <div className="tool-terminal"><header><span>tool details</span><button type="button" onClick={() => void copy()}>{copied ? "Copied" : "Copy"}</button></header>
      {call.input ? <div><small>Input</small><pre>{call.input}</pre></div> : null}
      {call.output ? <div><small>Output</small><pre>{call.output}</pre></div> : null}
      {call.error ? <div><small>Error</small><pre className="tool-error-text">{call.error}</pre></div> : null}
      {!call.input && !call.output && !call.error ? <pre>{terminal}</pre> : null}
    </div> : null}
  </div>;
}
