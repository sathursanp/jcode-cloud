import type { GatewayState } from "./use-gateway";
import { shortSessionName } from "@/lib/format";
import { Panel } from "./panel";

function formatValue(value: number): string {
  return new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 }).format(value);
}

export function LiveGaugePanel({ gateway }: { gateway: GatewayState }) {
  const total = gateway.live.input + gateway.live.output;
  const progress = gateway.live.turns ? Math.min(100, 14 + gateway.live.turns * 8) : 0;

  return (
    <Panel
      title="Live turn gauge"
      eyebrow="gateway stream"
      description="attached session · since page load"
      className="live-panel"
    >
      <div className="live-header">
        <span className={`connection-dot ${gateway.connection}`} />
        <span>{gateway.connection === "mock" ? "mock stream" : gateway.connection}</span>
        <span className="live-session" title={gateway.sessionId ?? undefined}>{gateway.sessionId ? shortSessionName(gateway.sessionId) : "no session attached"}</span>
      </div>
      <div className="gauge-layout">
        <div className="gauge-ring" style={{ background: `conic-gradient(var(--mint) ${progress}%, rgba(255,255,255,.06) 0)` }} aria-label={`${gateway.live.turns} live turns`}>
          <div className="gauge-core">
            <strong>{gateway.live.turns}</strong>
            <span>turns</span>
          </div>
        </div>
        <div className="live-metrics">
          <Metric label="input" value={gateway.live.input} />
          <Metric label="output" value={gateway.live.output} accent />
          <Metric label="cache read" value={gateway.live.cacheRead} />
          <Metric label="cache write" value={gateway.live.cacheCreation} />
        </div>
      </div>
      <p className="live-total">{formatValue(total)} tokens observed on the attached session</p>
    </Panel>
  );
}

function Metric({ label, value, accent = false }: { label: string; value: number; accent?: boolean }) {
  return (
    <div className="live-metric">
      <span>{label}</span>
      <strong className={accent ? "accent-text" : ""}>{formatValue(value)}</strong>
    </div>
  );
}
