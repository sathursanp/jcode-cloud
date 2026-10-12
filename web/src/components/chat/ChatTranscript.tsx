"use client";

import { useMemo, useState } from "react";
import { api, type SessionAttachment, type TranscriptImage, type TranscriptMessage } from "@/lib/api";
import { GradientTile } from "@/components/shell/GradientTile";
import { ChatMarkdown } from "./ChatMarkdown";
import { turnAssistantContent } from "./turn-assistant-content";
import { splitAttachmentContent, type DraftAttachment } from "./attachments";

type MachineItem = { id: string; label: string; detail: string; silentGate?: boolean };
type Turn = { id: string; userMessage?: TranscriptMessage; startUserMessage?: TranscriptMessage; assistantMessages: Array<TranscriptMessage & { afterSilentGate?: boolean }>; machineMessages: MachineItem[]; attachmentIds?: string[] };

export function isMachineUserMessage(message: TranscriptMessage) {
  if (Boolean(message.is_machine) || message.display_role === "system" || message.display_role === "background_task") return true;
  const content = message.content.replace(/<system-reminder>[\s\S]*?<\/system-reminder>/gi, "").trim();
  const lower = content.toLowerCase();
  if (!content || lower.startsWith("you have ") && lower.includes(" incomplete todo") && lower.endsWith("update the todo tool.")) return true;
  return ["[auto]", "[automated ", "[recovered", "[scheduled task]", "[attached image associated with the preceding tool result:", "🐝 **swarm await finished**", "**background task**", "**background task started**", "**background task progress**", "**background task stalled**", "⚠ file activity:", "dm from ", "broadcast from ", "task assigned to you by coordinator:", "plan updated", "plan approved by coordinator:", "plan attached to this session", "your alignment score is not high enough.", "understand the user's intent better.", "your understanding of the user's intent is not high enough.", "improve the goal's feedback loop.", "your feedback loop is not closed.", "your hill-climbability is not high enough.", "before you treat this turn as finished, double-check the weak points"].some((prefix) => lower.startsWith(prefix));
}

function summarizeMachineMessage(content: string): { label: string; silentGate: boolean } {
  const trimmed = content.trim();
  if (/^🐝\s*\*\*swarm await finished\*\*/i.test(trimmed)) return { label: "swarm await", silentGate: false };
  if (/^you have \d+ incomplete todo/i.test(trimmed)) return { label: "auto-poke", silentGate: false };
  if (/^\[auto\]\s*quality checks passed/i.test(trimmed)) return { label: "quality gate", silentGate: false };
  if (/^\*\*background task/i.test(trimmed)) return { label: "background task", silentGate: false };
  if (/^dm from /i.test(trimmed)) return { label: "swarm dm", silentGate: false };
  if (/^⚠ file activity:/i.test(trimmed)) return { label: "file activity", silentGate: false };
  if (/^\[(?:auto|automated\b)[^\]]*\]/i.test(trimmed) && /do not reply/i.test(trimmed)) return { label: "context check", silentGate: true };
  return { label: /^you are (?:continuing|entering)/i.test(trimmed) ? "context" : "context", silentGate: /\bdo not reply\b/i.test(content) };
}

function commandLabel(content: string): string | null {
  if (content.trimStart().startsWith("You are entering planning mode.") && content.includes("```plan")) {
    const goal = content.match(/^Goal:\s*(.+)$/m)?.[1] ?? "";
    return goal.startsWith("produce a plan for the task or request currently in focus") ? "/plan" : `/plan ${goal.trim()}`;
  }
  if (content.trimStart().startsWith("You are continuing this session.") && content.includes("Continue where you left off.")) {
    const extra = content.match(/Additional instructions:\s*([\s\S]+)/)?.[1];
    return extra ? `/continue ${extra.trim()}` : "/continue";
  }
  return null;
}

function groupTranscript(messages: TranscriptMessage[]): Turn[] {
  const turns: Turn[] = [];
  let current: Turn | undefined;
  let afterSilentGate = false;
  for (const message of messages) {
    if (message.role === "system") continue;
    if (message.role === "user") {
      if (!isMachineUserMessage(message)) {
        const command = commandLabel(message.content);
        const files = splitAttachmentContent(message.content);
        current = {
          id: message.id,
          userMessage: { ...message, content: command ?? (files.content || (files.ids.length ? "Attached files" : message.content)) },
          startUserMessage: message,
          assistantMessages: [],
          machineMessages: command ? [{ id: `${message.id}-ctx`, label: "context", detail: message.content }] : [],
          attachmentIds: files.ids,
        };
        if (files.references) current.machineMessages.push({ id: `${message.id}-files`, label: "file references", detail: files.references });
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
    if (!current) { current = { id: message.id, assistantMessages: [], machineMessages: [] }; turns.push(current); }
    current.assistantMessages.push({ ...message, afterSilentGate });
  }
  return turns;
}

function timestampLabel(value: TranscriptMessage["timestamp"]) {
  if (value === null || value === undefined) return "";
  const date = typeof value === "number" ? new Date(value < 1e12 ? value * 1000 : value) : new Date(value);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function timestampMilliseconds(value: TranscriptMessage["timestamp"]): number | undefined {
  if (value === null || value === undefined) return undefined;
  const timestamp = typeof value === "number" ? (value < 1e12 ? value * 1000 : value) : Date.parse(value);
  return Number.isFinite(timestamp) ? timestamp : undefined;
}

function turnTimestampDuration(turn: Turn): number | undefined {
  const started = timestampMilliseconds(turn.startUserMessage?.timestamp ?? turn.userMessage?.timestamp);
  const ended = turn.assistantMessages
    .map((message) => timestampMilliseconds(message.timestamp))
    .filter((timestamp): timestamp is number => timestamp !== undefined)
    .at(-1);
  if (started === undefined || ended === undefined || ended < started) return undefined;
  return Math.floor((ended - started) / 1000);
}

function duration(seconds: number) {
  const total = Math.max(0, Math.floor(seconds));
  if (total < 60) return `${total}s`;
  if (total < 3600) return `${Math.floor(total / 60)}m ${total % 60}s`;
  return `${Math.floor(total / 3600)}:${String(Math.floor((total % 3600) / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

function MachineContextPill({ item }: { item: MachineItem }) {
  const [open, setOpen] = useState(false);
  const preview = item.detail.trim().split("\n").find((line) => line.trim())?.slice(0, 120) ?? "";
  return <div className={`activity-pill${open ? " is-open" : ""}`}>
    <button type="button" className="activity-pill-head" onClick={() => setOpen((value) => !value)} aria-expanded={open}>
      <span className="activity-pill-dot is-context" aria-hidden="true" />
      <strong>{item.label}</strong><span className="activity-pill-summary">{preview}</span>
    </button>
    {open ? <pre className="activity-pill-body">{item.detail}</pre> : null}
  </div>;
}

function AssistantNotePill({ message }: { message: TranscriptMessage }) {
  const [open, setOpen] = useState(false);
  const preview = message.content.trim().split("\n").find((line) => line.trim())?.slice(0, 120) ?? "";
  return <div className={`activity-pill${open ? " is-open" : ""}`}>
    <button type="button" className="activity-pill-head" onClick={() => setOpen((value) => !value)} aria-expanded={open}>
      <span className="activity-pill-dot is-note" aria-hidden="true" />
      <strong>Assistant note</strong><span className="activity-pill-summary">{preview}</span>
    </button>
    {open ? <pre className="activity-pill-body">{message.content}</pre> : null}
  </div>;
}

function ThoughtPill({ reasoning, streaming }: { reasoning: string; streaming: boolean }) {
  const [open, setOpen] = useState(false);
  const preview = reasoning.split(/\s+/).slice(0, 12).join(" ");
  const lines = reasoning.split("\n").length;
  return <div className={`activity-pill${open ? " is-open" : ""}`}>
    <button type="button" className="activity-pill-head" onClick={() => setOpen((value) => !value)} aria-expanded={open}>
      <span className={`activity-pill-dot${streaming ? " is-active" : ""}`} aria-hidden="true" />
      <strong>{streaming ? "Thinking…" : "Thought"}</strong><span className="activity-pill-summary">{preview}{lines > 1 ? ` · ${lines} lines` : ""}</span>
    </button>
    {open ? <pre className="activity-pill-body">{reasoning}</pre> : null}
  </div>;
}

type ActivityToolCall = NonNullable<TranscriptMessage["tool_calls"]>[number];

function TranscriptImages({ images, variant, label }: { images?: TranscriptImage[]; variant: "grid" | "thumb"; label: string }) {
  if (!images?.length) return null;
  return <div className={`transcript-images is-${variant}`}>{images.map((image) => <a key={image.url} href={image.url} target="_blank" rel="noreferrer" title="Open full size">
    {/* eslint-disable-next-line @next/next/no-img-element -- API-served transcript images, not static assets */}
    <img src={image.url} alt={label} loading="lazy" decoding="async" />
  </a>)}</div>;
}

function ToolCallPill({ call, onOpenWorker }: { call: ActivityToolCall; onOpenWorker?: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  return <div className={`activity-pill activity-pill-tool${open ? " is-open" : ""}`}>
    <button type="button" className="activity-pill-head" onClick={() => setOpen((value) => !value)} aria-expanded={open}>
      <span className={`activity-pill-dot is-${call.status}`} role="img" aria-label={`Tool ${call.status}`} />
      <strong>{call.name}</strong><span className="activity-pill-summary">{call.intent || call.input?.split("\n")[0] || call.status}</span>
    </button>
    {open ? <div className="activity-pill-body">
      {call.input ? <><strong>Input</strong><pre>{call.input}</pre></> : null}
      {call.output ? <><strong>Output</strong><pre>{call.output}</pre></> : null}
      {call.error ? <><strong>Error</strong><pre>{call.error}</pre></> : null}
      {!call.input && !call.output && !call.error ? <pre>No tool output yet.</pre> : null}
      {call.spawned_session_id && onOpenWorker ? <button type="button" className="worker-transcript-link" onClick={() => onOpenWorker(call.spawned_session_id!)}>Open worker transcript ↗</button> : null}
    </div> : null}
  </div>;
}

function SentAttachmentList({ attachments, sessionId, onDelete }: { attachments: SessionAttachment[]; sessionId: string; onDelete: (id: string) => void }) {
  return <div className="sent-attachment-list" aria-label="Sent files">{attachments.map((file) => <div className="sent-attachment" key={file.id}>
    {file.mime_type.startsWith("image/") ? <a className="sent-attachment-thumb" href={api.attachmentInlineUrl(sessionId, file.id)} target="_blank" rel="noreferrer">{/* eslint-disable-next-line @next/next/no-img-element -- API-served attachment */}<img src={api.attachmentInlineUrl(sessionId, file.id)} alt={file.name} loading="lazy" /></a> : <span className="attachment-file-icon" aria-hidden="true">↥</span>}<a href={api.attachmentDownloadUrl(sessionId, file.id)} download={file.name} title={file.name}>{file.name}</a><small>{Math.max(1, Math.ceil(file.size / 1024))} KiB · sent</small><button type="button" aria-label={`Delete ${file.name}`} onClick={() => onDelete(file.id)}>Delete</button>
  </div>)}</div>;
}

function TurnBlock({ turn, isLastTurn, isProcessing, elapsed, completedSeconds, onOpenWorker, attachments = [], draftAttachments = [], sessionId, onDeleteAttachment }: { turn: Turn; isLastTurn: boolean; isProcessing: boolean; elapsed: string; completedSeconds?: number; onOpenWorker?: (id: string) => void; attachments?: SessionAttachment[]; draftAttachments?: DraftAttachment[]; sessionId: string; onDeleteAttachment: (id: string) => void }) {
  const [activityOpen, setActivityOpen] = useState(false);
  const isWorking = turn.assistantMessages.some((message) => message.isStreaming) || (isProcessing && isLastTurn);
  const { answerMessage, intermediateAssistantMessages } = turnAssistantContent(turn.assistantMessages, isWorking);
  const reasoningMessages = turn.assistantMessages.filter((message) => message.reasoning?.trim());
  const hasActivityContent = Boolean(attachments.length || draftAttachments.length || turn.machineMessages.length || intermediateAssistantMessages.length || reasoningMessages.length || turn.assistantMessages.some((message) => message.tool_calls?.length));
  const durationSeconds = !isWorking ? completedSeconds ?? turnTimestampDuration(turn) : undefined;
  const hasDuration = durationSeconds !== undefined && durationSeconds >= 5;
  const timestampMessage = answerMessage ?? turn.assistantMessages.at(-1);
  const answer = answerMessage?.content.trim() ?? "";
  const toolImages = turn.assistantMessages.flatMap((message) => (message.tool_calls ?? []).flatMap((call) => call.images ?? []));
  return <article className="chat-turn" id={`turn-${turn.id}`}>
    {turn.userMessage ? <div className="chat-user-row"><div className="chat-user-bubble"><TranscriptImages images={turn.userMessage.images} variant="thumb" label="Sent image" /><ChatMarkdown content={turn.userMessage.content} />{turn.userMessage.isQueued ? <span className="queued-chip">Queued next</span> : null}</div><time>{timestampLabel(turn.userMessage.timestamp)}</time></div> : null}
    <div className={`chat-assistant-row${answerMessage?.afterSilentGate ? " chat-assistant-row--gated" : ""}`}>
      <div className="assistant-mark" aria-hidden="true">J</div>
      <div className="chat-assistant-content">
        <button type="button" className={`turn-activity-toggle ${isWorking ? "is-working" : hasDuration ? "is-worked" : "is-muted"}`} onClick={() => setActivityOpen((open) => !open)} aria-expanded={activityOpen}>
          <span className={`turn-activity-chevron${activityOpen ? " is-open" : ""}`} aria-hidden="true">▸</span>
          {isWorking ? <span className="turn-working" role="status"><span>Working</span><span className="working-dots" aria-hidden="true"><i /><i /><i /></span><time>{elapsed}</time></span> : hasDuration ? <span>Worked for {duration(durationSeconds)}</span> : <span>{draftAttachments.length ? "File preparation" : "Turn activity"}</span>}
          {toolImages.length ? <span className="turn-attachment-count">{toolImages.length} image{toolImages.length === 1 ? "" : "s"}</span> : null}
          {attachments.length || draftAttachments.length ? <span className="turn-attachment-count">{attachments.length + draftAttachments.length} file{attachments.length + draftAttachments.length === 1 ? "" : "s"}</span> : null}
        </button>
        {activityOpen ? <div className="turn-activity">
          <TranscriptImages images={toolImages} variant="grid" label="Tool image" />
          {draftAttachments.map((file) => <div className="attachment-activity" key={file.localId} role={file.state === "error" ? "alert" : "status"}><span className={`activity-pill-dot${file.state === "uploading" ? " is-active" : ""}`} aria-hidden="true" /><strong>{file.file.name}</strong><span>{file.state === "uploading" ? "Uploading to private store…" : file.state === "ready" ? "Ready, awaiting Send" : file.error}</span></div>)}
          {attachments.length ? <SentAttachmentList attachments={attachments} sessionId={sessionId} onDelete={onDeleteAttachment} /> : null}
          {turn.machineMessages.map((item) => <MachineContextPill key={item.id} item={item} />)}
          {intermediateAssistantMessages.map((message) => <AssistantNotePill key={`${message.id}-note`} message={message} />)}
          {reasoningMessages.map((message) => <ThoughtPill key={`${message.id}-thought`} reasoning={message.reasoning!} streaming={Boolean(message.isStreaming)} />)}
          {turn.assistantMessages.flatMap((message) => (message.tool_calls ?? []).map((call) => <ToolCallPill key={`${message.id}-${call.id}`} call={call} onOpenWorker={onOpenWorker} />))}
          {!hasActivityContent ? <p className="turn-activity-empty">No additional activity.</p> : null}
        </div> : null}
        {!isWorking && answer ? <ChatMarkdown content={answer} /> : null}
      </div>
      {timestampMessage ? <time>{timestampLabel(timestampMessage.timestamp)}</time> : null}
    </div>
  </article>;
}

export function ChatTranscript({ messages, isProcessing, elapsed, completedSeconds, hasOlder, loadingOlder, onLoadOlder, onOpenWorker, sessionId, sentAttachments, draftAttachments, preparingAttachments, onDeleteAttachment }: {
  messages: TranscriptMessage[];
  isProcessing: boolean;
  elapsed: string;
  completedSeconds?: number;
  hasOlder: boolean;
  loadingOlder: boolean;
  onLoadOlder: () => void;
  onOpenWorker?: (id: string) => void;
  sessionId: string;
  sentAttachments: SessionAttachment[];
  draftAttachments: DraftAttachment[];
  preparingAttachments: boolean;
  onDeleteAttachment: (id: string) => void;
}) {
  const turns = useMemo(() => groupTranscript(messages), [messages]);
  if (!turns.length && !draftAttachments.length && !sentAttachments.length) return <GradientTile className="chat-transcript-empty" tone="magenta" aria-label="Empty session">
    <span className="empty-glyph" aria-hidden="true">↗</span><h2>Start with a thought.</h2><p>Send a prompt to begin. This session stays available while you’re away.</p>
  </GradientTile>;
  const lastAssistant = [...messages].reverse().find((message) => message.role === "assistant");
  return <div className="chat-transcript">
    {hasOlder || loadingOlder ? <div className="older-messages"><button type="button" className="quiet-button" onClick={onLoadOlder} disabled={loadingOlder}>{loadingOlder ? "Loading…" : "Load older messages"}</button></div> : null}
    {turns.map((turn, index) => <TurnBlock key={turn.id} turn={turn} attachments={sentAttachments.filter((file) => turn.attachmentIds?.includes(file.id))} sessionId={sessionId} onDeleteAttachment={onDeleteAttachment} isLastTurn={index === turns.length - 1} isProcessing={isProcessing} elapsed={elapsed} completedSeconds={!isProcessing && turn.assistantMessages.some((message) => message.id === lastAssistant?.id) ? completedSeconds : undefined} onOpenWorker={onOpenWorker} />)}
    {draftAttachments.length ? <TurnBlock turn={{ id: "draft-files", assistantMessages: [], machineMessages: [] }} draftAttachments={draftAttachments} sessionId={sessionId} onDeleteAttachment={onDeleteAttachment} isLastTurn isProcessing={preparingAttachments} elapsed={elapsed} /> : null}
    {sentAttachments.length ? <details className="session-attachments"><summary>Session files · {sentAttachments.length}</summary><SentAttachmentList attachments={sentAttachments} sessionId={sessionId} onDelete={onDeleteAttachment} /></details> : null}
  </div>;
}
