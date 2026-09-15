"use client";

import { ActivityPanel } from "./ActivityPanel";
import { LiveGaugePanel } from "./LiveGaugePanel";
import { SessionsPanel } from "./SessionsPanel";
import { SwarmPanel } from "./SwarmPanel";
import { TokenPanel } from "./TokenPanel";
import { UsagePanel } from "./UsagePanel";
import { useGateway } from "./use-gateway";

export function DashboardPage() {
  const gateway = useGateway();

  return (
    <div className="dashboard-page">
      <section className="dashboard-hero" aria-labelledby="dashboard-title">
        <div>
          <p className="hero-kicker">jcode / control room</p>
          <h1 id="dashboard-title">Signal over noise.</h1>
          <p className="hero-copy">A live readout of provider headroom, session liveness, and the turn currently on deck.</p>
        </div>
        <div className="hero-status">
          <span className={`connection-dot ${gateway.connection}`} />
          <div>
            <strong>{gateway.connection === "mock" ? "mock telemetry" : `gateway ${gateway.connection}`}</strong>
            <span>{gateway.sessionId ? "session attached" : "waiting for session"}</span>
          </div>
        </div>
      </section>

      <div className="dashboard-grid">
        <UsagePanel />
        <TokenPanel />
        <SessionsPanel />
        <div className="dashboard-stack">
          <LiveGaugePanel gateway={gateway} />
          <SwarmPanel gateway={gateway} />
        </div>
        <ActivityPanel gateway={gateway} />
      </div>
    </div>
  );
}
