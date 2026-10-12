"use client";

import { useCallback, useEffect, useState } from "react";
import { api, type SessionGoal } from "@/lib/api";

const ACTIVE_POLL_MS = 5000;
const IDLE_POLL_MS = 30000;

/** Loads the session's /goal and keeps it fresh: fast polling while active, plus a refresh whenever a turn ends. */
export function useSessionGoal(sessionId: string | null, isProcessing: boolean) {
  const [state, setState] = useState<{ sessionId: string | null; goal: SessionGoal | null }>({ sessionId: null, goal: null });
  const goal = state.sessionId === sessionId ? state.goal : null;

  const load = useCallback(async (id: string | null) => {
    if (!id) return;
    try {
      const next = await api.goal(id);
      setState({ sessionId: id, goal: next });
    } catch { /* Goal status is best-effort; the chat stays usable. */ }
  }, []);
  const refresh = useCallback(() => load(sessionId), [load, sessionId]);

  useEffect(() => {
    if (isProcessing) return;
    const timer = window.setTimeout(() => void load(sessionId), 0);
    return () => window.clearTimeout(timer);
  }, [sessionId, isProcessing, load]);
  useEffect(() => {
    if (!sessionId) return;
    const timer = window.setInterval(() => void load(sessionId), goal?.status === "active" ? ACTIVE_POLL_MS : IDLE_POLL_MS);
    return () => window.clearInterval(timer);
  }, [sessionId, goal?.status, load]);

  return { goal, refresh };
}

const STATUS_LABEL: Record<SessionGoal["status"], string> = {
  active: "Goal",
  paused: "Goal paused",
  met: "Goal met",
  stopped: "Goal stopped",
  failed: "Goal failed",
};

export function GoalPill({ goal, onPause, onResume, onClear }: { goal: SessionGoal; onPause: () => void; onResume: () => void; onClear: () => void }) {
  const tooltip = [`${STATUS_LABEL[goal.status]}: ${goal.objective}`, goal.judging ? "Judge is checking the last turn…" : "", goal.last_reason ? `Judge: ${goal.last_reason}` : ""].filter(Boolean).join("\n\n");
  const canResume = goal.status === "paused" || goal.status === "stopped" || goal.status === "failed";
  return <div className="goal-pill-row">
    <div className={`goal-pill is-${goal.status}`} title={tooltip} role="status" aria-label={`${STATUS_LABEL[goal.status]}: ${goal.objective}, pass ${goal.turns} of ${goal.max_turns}`}>
      <svg className="goal-pill-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">{goal.status === "met" ? <path d="M5 12.5l4.5 4.5L19 7.5" /> : <><circle cx="12" cy="12" r="9" /><circle cx="12" cy="12" r="5" /><circle cx="12" cy="12" r="1" /></>}</svg>
      <span className="goal-pill-text">{goal.objective}</span>
      <span className="goal-pill-count">· {goal.turns}/{goal.max_turns}</span>
      {goal.judging ? <span className="goal-pill-judging" aria-label="Judging" /> : null}
      {goal.status === "active" ? <button type="button" onClick={onPause} aria-label="Pause goal" title="Pause goal">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true"><path d="M9 6v12M15 6v12" /></svg>
      </button> : canResume ? <button type="button" onClick={onResume} aria-label="Resume goal" title="Resume goal">
        <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5.5v13l10.5-6.5z" /></svg>
      </button> : null}
      <button type="button" onClick={onClear} aria-label="Clear goal" title="Clear goal">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
      </button>
    </div>
  </div>;
}
