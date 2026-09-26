"use client";

import { formatRelativeTime, shortSessionName } from "@/lib/format";
import Link from "next/link";
import type { SessionSummary } from "@/lib/api";
import { Panel, PanelError, PanelSkeleton } from "./panel";
import { SESSION_LIMIT, useSessions } from "./use-sessions";

export function SessionsPanel() {
  const { data, error, isLoading, refresh } = useSessions();

  return (
    <Panel
      title="Sessions"
      eyebrow={`latest ${data?.sessions.length ?? SESSION_LIMIT}`}
      description={data ? `${data.counts.alive} live · ${data.counts.total} total` : "loading"}
      className="sessions-panel"
      action={
        <button className="quiet-button" type="button" onClick={() => void refresh()} disabled={isLoading}>
          {isLoading ? "syncing" : "refresh"}
        </button>
      }
    >
      {error ? <PanelError message={`sessions error: ${error}`} /> : null}
      {isLoading && !data ? <PanelSkeleton rows={5} /> : null}
      {data ? (
        <div className="session-list" data-testid="sessions-list">
          {data.sessions.length ? (
            data.sessions.map((session) => <SessionRow key={session.id} session={session} />)
          ) : (
            <p className="empty-state">no sessions found</p>
          )}
        </div>
      ) : null}
    </Panel>
  );
}

function SessionRow({ session }: { session: SessionSummary }) {
  return (
    <Link className="session-row" href={`/chat?session=${encodeURIComponent(session.id)}`} aria-label={`Open ${session.title || shortSessionName(session.id)} in chat`}>
      <span className={`liveness-dot ${session.alive ? "alive" : ""}`} aria-label={session.alive ? "live" : "not live"} />
      <div className="session-main">
        <div className="session-title-line">
          <h3>{session.title || shortSessionName(session.id)}</h3>
          <span className={session.alive ? "status-text live" : "status-text"}>{session.alive ? "live" : session.status}</span>
        </div>
        <p className="session-meta" title={`${session.id} · ${session.working_dir}`}>
          {formatRelativeTime(session.last_active_at)} · {session.working_dir}
        </p>
      </div>
      <span className="session-chat-link">chat →</span>
    </Link>
  );
}
