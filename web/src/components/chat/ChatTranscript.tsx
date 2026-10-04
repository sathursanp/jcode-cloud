"use client";

import { useMemo } from "react";
import type { TranscriptMessage } from "@/lib/api";
import { GradientTile } from "@/components/shell/GradientTile";
import { ChatMarkdown } from "./ChatMarkdown";

type MachineItem = { id: string; label: string; detail: string; silentGate?: boolean };
type Turn = { id: string; userMessage?: TranscriptMessage; startUserMessage?: TranscriptMessage; assistantMessages: Array<TranscriptMessage & { afterSilentGate?: boolean }>; machineMessages: MachineItem[] };

function isMachineUserMessage(message: TranscriptMessage) {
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
        current = {
          id: message.id,
          userMessage: command ? { ...message, content: command } : message,
          startUserMessage: message,
          assistantMessages: [],
          machineMessages: command ? [{ id: `${message.id}-ctx`, label: "context", detail: message.content }] : [],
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

function duration(seconds: number) {
  const total = Math.max(0, Math.floor(seconds));
  if (total < 60) return `${total}s`;
  if (total < 3600) return `${Math.floor(total / 60)}m ${total % 60}s`;
  return `${Math.floor(total / 3600)}:${String(Math.floor((total % 3600) / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

function MachineContext({ items }: { items: MachineItem[] }) {
  if (!items.length) return null;
  return <details className="chat-machine-context">
    <summary><span className="context-mark" aria-hidden="true">⌁</span> Machine context <span className="context-count">{items.length}</span></summary>
    <div className="context-items">{items.map((item) => <details key={item.id} className="context-item">
      <summary><strong>{item.label}</strong><span>{item.detail.trim().split("\n").find((line) => line.trim())?.slice(0, 120)}</span></summary>
      <pre>{item.detail}</pre>
    </details>)}</div>
  </details>;
}

function ToolCalls({ calls, onOpenWorker }: { calls: NonNullable<TranscriptMessage["tool_calls"]>; onOpenWorker?: (id: string) => void }) {
  if (!calls.length) return null;
  return <div className="chat-tool-list">{calls.map((call) => <details className="chat-tool-call" key={call.id}>
    <summary><i className={`tool-state tool-state--${call.status}`} /> <strong>{call.name}</strong><span>{call.intent || call.status}</span><small>{call.status}</small></summary>
    {call.input ? <pre><b>Input</b>{"\n"}{call.input}</pre> : null}
    {call.output ? <pre><b>Output</b>{"\n"}{call.output}</pre> : null}
    {call.error ? <pre className="tool-error"><b>Error</b>{"\n"}{call.error}</pre> : null}
    {call.spawned_session_id && onOpenWorker ? <button type="button" className="worker-transcript-link" onClick={() => onOpenWorker(call.spawned_session_id!)}>Open worker transcript ↗</button> : null}
  </details>)}</div>;
}

function TurnBlock({ turn, isProcessing, elapsed, completedSeconds, onOpenWorker }: { turn: Turn; isProcessing: boolean; elapsed: string; completedSeconds?: number; onOpenWorker?: (id: string) => void }) {
  const lastAssistant = turn.assistantMessages.length - 1;
  return <article className="chat-turn" id={`turn-${turn.id}`}>
    <MachineContext items={turn.machineMessages} />
    {turn.userMessage ? <div className="chat-user-row"><div className="chat-user-bubble"><ChatMarkdown content={turn.userMessage.content} />{turn.userMessage.isQueued ? <span className="queued-chip">Queued next</span> : null}</div><time>{timestampLabel(turn.userMessage.timestamp)}</time></div> : null}
    {turn.assistantMessages.map((message, index) => <div className={`chat-assistant-row${message.afterSilentGate ? " chat-assistant-row--gated" : ""}`} key={message.id}>
      <div className="assistant-mark" aria-hidden="true">J</div>
      <div className="chat-assistant-content">
        {message.reasoning ? <details className="reasoning-fold"><summary>Reasoning</summary><div><ChatMarkdown content={message.reasoning} /></div></details> : null}
        {message.content ? <ChatMarkdown content={message.content} /> : null}
        <ToolCalls calls={message.tool_calls ?? []} onOpenWorker={onOpenWorker} />
        {message.isStreaming && isProcessing ? <div className="working-inline" role="status"><span className="working-dots"><i /><i /><i /></span><span>Working</span><time>{elapsed}</time></div> : null}
        {index === lastAssistant && completedSeconds !== undefined && !isProcessing ? <span className="worked-chip">Worked for {duration(completedSeconds)}</span> : null}
      </div>
      <time>{timestampLabel(message.timestamp)}</time>
    </div>)}
  </article>;
}

export function ChatTranscript({ messages, isProcessing, elapsed, completedSeconds, hasOlder, loadingOlder, onLoadOlder, onOpenWorker }: {
  messages: TranscriptMessage[];
  isProcessing: boolean;
  elapsed: string;
  completedSeconds?: number;
  hasOlder: boolean;
  loadingOlder: boolean;
  onLoadOlder: () => void;
  onOpenWorker?: (id: string) => void;
}) {
  const turns = useMemo(() => groupTranscript(messages), [messages]);
  if (!turns.length) return <GradientTile className="chat-transcript-empty" tone="magenta" aria-label="Empty session">
    <span className="empty-glyph" aria-hidden="true">↗</span><h2>Start with a thought.</h2><p>Send a prompt to begin. This session stays available while you’re away.</p>
  </GradientTile>;
  const lastAssistant = [...messages].reverse().find((message) => message.role === "assistant");
  return <div className="chat-transcript">
    {hasOlder || loadingOlder ? <div className="older-messages"><button type="button" className="quiet-button" onClick={onLoadOlder} disabled={loadingOlder}>{loadingOlder ? "Loading…" : "Load older messages"}</button></div> : null}
    {turns.map((turn, index) => <TurnBlock key={turn.id} turn={turn} isProcessing={isProcessing} elapsed={elapsed} completedSeconds={!isProcessing && turn.assistantMessages.some((message) => message.id === lastAssistant?.id) ? completedSeconds : undefined} onOpenWorker={onOpenWorker} />)}
  </div>;
}
