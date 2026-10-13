"use client";

import Link from "next/link";
import { useState, type CSSProperties, type ReactNode } from "react";
import { CountUp } from "@/components/shell/CountUp";
import { GradientTile } from "@/components/shell/GradientTile";
import { Panel } from "@/components/shell/Panel";
import { QuietButton } from "@/components/shell/QuietButton";
import { Reveal } from "@/components/shell/Reveal";
import { SkeletonLine } from "@/components/shell/SkeletonLine";
import type { ProviderUsage, ProviderWindow, SessionSummary, TokenSeriesPoint, TokenProvider, UsageResponse } from "@/lib/api";
import { clampPercent, formatCompact, formatExact, formatRelativeTime, formatResetTime, providerStatus, shortSessionName } from "./dashboard-utils";
import styles from "./dashboard.module.css";
import { useDashboardData } from "./use-dashboard-data";
import { useDashboardGateway, type DashboardGatewayState } from "./use-dashboard-gateway";
import { groupHeadingText, groupUsageWindows, groupedWindowLabel, hasUsageGroups, planFromExtraInfo } from "./usage-groups";

export default function Dashboard() {
  const data = useDashboardData();
  const gateway = useDashboardGateway();
  const refreshing = data.usage.isLoading || data.health.isLoading || data.sessions.isLoading || data.tokens.isLoading;

  return (
    <div className={styles.dashboard}>
      <header className={styles.topline}>
        <div>
          <p className={styles.eyebrow}>Jcode / Operations</p>
          <p className={styles.toplineDescription}>A live view of the workspace.</p>
        </div>
        <QuietButton onClick={() => void data.refreshAll()} disabled={refreshing}>
          {refreshing ? "syncing" : "refresh all"}
        </QuietButton>
      </header>

      <Reveal className={styles.heroReveal} delay={0}>
        <section className={styles.hero} aria-label="Workspace overview">
          <Panel className={styles.heroCopy}>
            <p className={styles.eyebrow}>The control room</p>
            <h1 className={styles.displayTitle}>Jcode,<br />in motion.</h1>
            <p className={styles.heroDescription}>Provider capacity, token flow, recent sessions, and live gateway presence. One clear view of the work.</p>
          </Panel>
          <GradientTile tone="magenta" className={styles.heroTile} role="region" aria-label="Gateway status">
            <div className={styles.tileTopline}>
              <span className={styles.tileEyebrow}>JCODE / LIVE SYSTEM</span>
              <span className={styles.tileIndex}>01 — CLOUD</span>
            </div>
            <p className={styles.tileTitle}>Built to keep<br />the work moving.</p>
            <div className={styles.tileFooter}>
              <div className={styles.tileStatus} aria-live="polite">
                <span className={styles.statusDot} data-status={gateway.status} aria-hidden="true" />
                <span>
                  <small>Gateway</small>
                  <strong>{gatewayLabel(gateway.status)}</strong>
                </span>
              </div>
              <div className={styles.tileStatus}>
                <span className={styles.apiMark} aria-hidden="true">API</span>
                <span>
                  <small>{data.health.data?.version ?? "health endpoint"}</small>
                  <strong>{data.health.data?.status ?? (data.health.error ? "unavailable" : "checking")}</strong>
                </span>
              </div>
            </div>
          </GradientTile>
        </section>
      </Reveal>

      <div className={styles.panelGrid}>
        <Reveal className={styles.usageWrap} delay={80}>
          <UsagePanel resource={data.usage} />
        </Reveal>
        <Reveal className={styles.tokensWrap} delay={160}>
          <TokenPanel resource={data.tokens} />
        </Reveal>
        <Reveal className={styles.sessionsWrap} delay={240}>
          <SessionsPanel resource={data.sessions} />
        </Reveal>
        <Reveal className={styles.liveWrap} delay={320}>
          <LiveGaugePanel gateway={gateway} />
        </Reveal>
      </div>
    </div>
  );
}

function gatewayLabel(status: DashboardGatewayState["status"]): string {
  switch (status) {
    case "connected": return "connected";
    case "connecting": return "connecting";
    case "mock": return "mock mode";
    default: return "offline";
  }
}

function PanelHeading({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: ReactNode }) {
  return (
    <div className={styles.panelHeading}>
      <div className={styles.panelHeadingCopy}>
        <p className={styles.eyebrow}>{eyebrow}</p>
        <h2>{title}</h2>
        <p className={styles.panelDescription}>{description}</p>
      </div>
      {action}
    </div>
  );
}

function ErrorMessage({ children }: { children: string }) {
  return <p className={styles.errorMessage} role="alert">{children}</p>;
}

function LoadingLines({ rows = 4 }: { rows?: number }) {
  return <div className={styles.loadingLines} aria-label="Loading dashboard data">
    {Array.from({ length: rows }, (_, index) => <SkeletonLine key={index} width={`${76 - (index % 3) * 12}%`} />)}
  </div>;
}

function UsagePanel({ resource }: { resource: ReturnType<typeof useDashboardData>["usage"] }) {
  return (
    <Panel className={`${styles.resourcePanel} ${styles.usagePanel}`} aria-label="Provider quota usage">
      <PanelHeading
        eyebrow="Provider capacity"
        title="Usage windows"
        description={resource.data ? `${resource.data.providers.length} providers · reset times in EDT` : "Quota and reset telemetry"}
        action={<QuietButton onClick={() => void resource.refresh()} disabled={resource.isLoading}>{resource.isLoading ? "syncing" : "refresh"}</QuietButton>}
      />
      {resource.error && <ErrorMessage>{`usage error: ${resource.error}`}</ErrorMessage>}
      {resource.isLoading && !resource.data && <LoadingLines rows={5} />}
      {resource.data && <ProviderGrid data={resource.data} />}
      {!resource.isLoading && !resource.data && !resource.error && <p className={styles.emptyMessage}>No provider usage is available.</p>}
    </Panel>
  );
}

function ProviderGrid({ data }: { data: UsageResponse }) {
  if (!data.providers.length) return <p className={styles.emptyMessage}>No providers reported usage.</p>;
  return (
    <div className={styles.providerGrid}>
      {data.providers.map((provider) => <ProviderCard key={provider.id} provider={provider} />)}
    </div>
  );
}

function ProviderCard({ provider }: { provider: ProviderUsage }) {
  const extra = provider.extra_info?.filter(([label]) => label.trim().toLowerCase() !== "last used") ?? [];
  const keyStatus = extra.find(([label]) => label.trim().toLowerCase() === "key status")?.[1];
  const balance = Number.parseFloat(String(extra.find(([label]) => label.trim().toLowerCase() === "balance")?.[1] ?? ""));
  const depleted = provider.id === "deepseek"
    ? /exhausted|invalid/i.test(String(keyStatus ?? "")) || (Number.isFinite(balance) && balance <= 0)
    : provider.windows.some((window) => clampPercent(window.percent_left) <= 0);
  const low = provider.windows.some((window) => clampPercent(window.percent_left) <= 10);
  const status = providerStatus({ missing: provider.missing, error: provider.error, depleted, low });
  const grouped = hasUsageGroups(provider.windows);
  const plan = planFromExtraInfo(provider.extra_info);
  const subtitle = [provider.source || provider.kind, plan].filter(Boolean).join(" · ");

  return (
    <article className={styles.providerCard} data-depleted={status === "depleted"}>
      <div className={styles.providerHeading}>
        <div>
          <h3>{provider.name}</h3>
          <p>{subtitle}</p>
        </div>
        <span className={styles.providerState} data-depleted={status === "depleted"} data-status={status}>
          <span className={styles.statusDot} data-status={status} aria-hidden="true" />
          {status}
        </span>
      </div>

      {status === "error" && provider.error && <ErrorMessage>{`provider usage error: ${provider.error}`}</ErrorMessage>}
      {provider.windows.length ? (
        grouped ? (
          <div className={styles.usageWindows}>
            {groupUsageWindows(provider.windows).map((bucket) => (
              <section className={styles.usageGroup} key={`${provider.id}-group-${bucket.group ?? "ungrouped"}`}>
                {bucket.group && <h4 className={styles.usageGroupHeading}>{groupHeadingText(bucket.group)}</h4>}
                {bucket.windows.map((window) => (
                  <UsageWindowRow
                    key={`${provider.id}-${window.group ?? ""}-${window.label}`}
                    label={groupedWindowLabel(window)}
                    ariaLabel={`${provider.name} ${bucket.group ? `${bucket.group} ` : ""}${groupedWindowLabel(window)}`}
                    window={window}
                  />
                ))}
              </section>
            ))}
          </div>
        ) : (
          <div className={styles.usageWindows}>
            {provider.windows.map((window) => (
              <UsageWindowRow
                key={`${provider.id}-${window.label}`}
                label={window.label}
                ariaLabel={`${provider.name} ${window.label}`}
                window={window}
              />
            ))}
          </div>
        )
      ) : extra.length ? (
        <dl className={styles.providerDetails}>
          {extra.map(([label, value], index) => (
            <div key={`${provider.id}-${label}-${index}`}><dt>{label}</dt><dd>{String(value)}</dd></div>
          ))}
        </dl>
      ) : <p className={styles.providerEmpty}>No usage window reported.</p>}

      <p className={styles.lastUsed}>Last used {provider.last_used ? formatRelativeTime(provider.last_used) : "never"}</p>
    </article>
  );
}

function UsageWindowRow({ label, ariaLabel, window }: { label: string; ariaLabel: string; window: ProviderWindow }) {
  const left = clampPercent(window.percent_left);
  const warning = left <= 10;
  return (
    <div className={styles.usageWindow}>
      <div className={styles.usageLabel}>
        <span>{label}</span>
        <strong data-warning={warning}>{Math.round(left)}% left</strong>
      </div>
      <div className={styles.progressTrack} role="progressbar" aria-label={`${ariaLabel} remaining`} aria-valuenow={left} aria-valuemin={0} aria-valuemax={100}>
        <span className={styles.progressFill} data-warning={warning} style={{ width: `${left}%` }} />
      </div>
      <p className={styles.resetTime}>{formatResetTime(window.resets_at)}</p>
    </div>
  );
}

function TokenPanel({ resource }: { resource: ReturnType<typeof useDashboardData>["tokens"] }) {
  const [selectedDay, setSelectedDay] = useState<string | null>(null);
  const data = resource.data;
  const points = data?.series.slice(-30) ?? [];
  const selected = points.find((point) => point.day === selectedDay) ?? null;
  const total = data ? data.totals.input + data.totals.output : 0;
  const cacheRate = data && data.totals.input > 0 ? data.totals.cache_read / data.totals.input : 0;

  return (
    <Panel className={`${styles.resourcePanel} ${styles.tokenPanel}`} aria-label="Token processing history">
      <PanelHeading
        eyebrow="Stored history"
        title="Token flow"
        description="Input + output · cache reads are a subset of input"
        action={<QuietButton onClick={() => void resource.refresh()} disabled={resource.isLoading}>{resource.isLoading ? "syncing" : "refresh"}</QuietButton>}
      />
      {resource.error && <ErrorMessage>{`token usage error: ${resource.error}`}</ErrorMessage>}
      {resource.isLoading && !data && <LoadingLines rows={4} />}
      {data && (
        <>
          <div className={styles.lifetimeBlock}>
            <p className={styles.eyebrow}>Lifetime processed</p>
            <strong className={styles.lifetimeValue}><CountUp value={Math.round(total)} duration={900} /></strong>
            <p className={styles.mutedLine}>all sessions · input plus generated output</p>
          </div>
          <div className={styles.tokenStats}>
            <TokenStat label="Prompt input" value={data.totals.input} />
            <TokenStat label="Generated output" value={data.totals.output} />
            <div className={styles.tokenStat}>
              <span>Cache hit</span>
              <strong><CountUp value={cacheRate * 100} duration={900} formatOptions={{ minimumFractionDigits: 1, maximumFractionDigits: 1 }} />%</strong>
              <small>{formatCompact(data.totals.cache_read)} tokens reused</small>
            </div>
          </div>
          <div className={styles.chartSection}>
            <div className={styles.chartHeader}>
              <span>Daily processed</span>
              <span>Last {points.length} days</span>
            </div>
            {points.length ? <TokenChart points={points} selectedDay={selectedDay} onSelect={setSelectedDay} /> : <p className={styles.emptyMessage}>No daily token history yet.</p>}
          </div>
          {selected && <SelectedDay point={selected} onClose={() => setSelectedDay(null)} />}
          {data.reconciling && <p className={styles.syncNote} role="status">Token snapshot is reconciling in the background.</p>}
        </>
      )}
      {!resource.isLoading && !data && !resource.error && <p className={styles.emptyMessage}>No token history is available.</p>}
    </Panel>
  );
}

function TokenStat({ label, value }: { label: string; value: number }) {
  return <div className={styles.tokenStat}><span>{label}</span><strong><CountUp value={Math.round(value)} duration={900} formatOptions={{ notation: "compact", maximumFractionDigits: 1 }} /></strong><small>{formatExact(value)}</small></div>;
}

function TokenChart({ points, selectedDay, onSelect }: { points: TokenSeriesPoint[]; selectedDay: string | null; onSelect: (day: string | null) => void }) {
  const max = Math.max(1, ...points.map((point) => point.input + point.output));
  return (
    <div className={styles.chart} role="group" aria-label="Daily processed tokens for the last 30 days">
      {points.map((point) => {
        const value = point.input + point.output;
        const height = Math.max(4, (value / max) * 100);
        return (
          <button
            key={point.day}
            className={styles.chartBar}
            type="button"
            aria-label={`${point.day}: ${formatExact(value)} processed tokens${point.by_provider?.length ? ` across ${point.by_provider.length} providers` : ""}`}
            aria-pressed={selectedDay === point.day}
            title={`${point.day} · ${formatCompact(value)} processed`}
            style={{ height: `${height}%` }}
            onClick={() => onSelect(selectedDay === point.day ? null : point.day)}
          />
        );
      })}
    </div>
  );
}

function SelectedDay({ point, onClose }: { point: TokenSeriesPoint; onClose: () => void }) {
  const cacheRead = Math.min(point.input, Math.max(0, point.cache_read ?? 0));
  const cacheRate = point.input > 0 ? (cacheRead / point.input) * 100 : 0;
  const uncached = point.uncached_input ?? Math.max(0, point.input - cacheRead);

  return (
    <section className={styles.selectedDay} aria-label={`Token breakdown for ${point.day}`} aria-live="polite">
      <div className={styles.selectedDayHeading}>
        <div><h3>{point.day}</h3><p>{formatExact(point.input + point.output)} processed tokens</p></div>
        <QuietButton aria-label="Close selected day breakdown" onClick={onClose}>close</QuietButton>
      </div>
      <dl className={styles.dayStats}>
        <div><dt>Input</dt><dd>{formatExact(point.input)}</dd></div>
        <div><dt>Output</dt><dd>{formatExact(point.output)}</dd></div>
        <div><dt>Cache hit</dt><dd>{cacheRate.toFixed(1)}%</dd></div>
        <div><dt>Uncached input</dt><dd>{formatExact(uncached)}</dd></div>
      </dl>
      <ProviderBreakdown providers={point.by_provider ?? []} />
    </section>
  );
}

function ProviderBreakdown({ providers }: { providers: TokenProvider[] }) {
  return (
    <div className={styles.providerBreakdown}>
      <p className={styles.breakdownTitle}>By provider</p>
      {providers.length ? (
        <ul>
          {providers.map((provider) => {
            const processed = provider.total ?? provider.input + provider.output;
            return <li key={provider.label}>
              <strong>{provider.label}</strong>
              <span>{formatCompact(processed)}</span>
              <small>{formatCompact(provider.input)} in · {formatCompact(provider.output)} out{provider.cache_read === undefined ? "" : ` · ${formatCompact(provider.cache_read)} cached`}</small>
            </li>;
          })}
        </ul>
      ) : <p className={styles.mutedLine}>No provider breakdown was reported for this day.</p>}
    </div>
  );
}

function SessionsPanel({ resource }: { resource: ReturnType<typeof useDashboardData>["sessions"] }) {
  const data = resource.data;
  return (
    <Panel className={`${styles.resourcePanel} ${styles.sessionsPanel}`} aria-label="Recent sessions">
      <PanelHeading
        eyebrow="Recent activity"
        title="Sessions"
        description={data ? `${data.counts.alive} alive · ${data.counts.total} total` : "Latest workspace sessions"}
        action={<QuietButton onClick={() => void resource.refresh()} disabled={resource.isLoading}>{resource.isLoading ? "syncing" : "refresh"}</QuietButton>}
      />
      {resource.error && <ErrorMessage>{`sessions error: ${resource.error}`}</ErrorMessage>}
      {resource.isLoading && !data && <LoadingLines rows={5} />}
      {data && (data.sessions.length ? (
        <div className={styles.sessionList}>
          {data.sessions.slice(0, 10).map((session) => <SessionRow key={session.id} session={session} />)}
        </div>
      ) : <p className={styles.emptyMessage}>No recent sessions.</p>)}
      {!resource.isLoading && !data && !resource.error && <p className={styles.emptyMessage}>Session data is unavailable.</p>}
    </Panel>
  );
}

function SessionRow({ session }: { session: SessionSummary }) {
  const title = session.title || shortSessionName(session.id) || session.id;
  const model = [session.provider_label || session.provider, session.model].filter(Boolean).join(" · ");
  return (
    <Link className={styles.sessionRow} href={`/chat?session=${encodeURIComponent(session.id)}`} aria-label={`Open ${title} in chat`}>
      <span className={styles.statusDot} data-status={session.alive ? "connected" : "offline"} aria-hidden="true" />
      <span className={styles.sessionCopy}>
        <span className={styles.sessionTitle}>{title}</span>
        <span className={styles.sessionMeta}>{model || session.working_dir} · {formatRelativeTime(session.last_active_at)}</span>
      </span>
      <span className={styles.sessionStatus}>{session.alive ? "live" : session.status}</span>
    </Link>
  );
}

function LiveGaugePanel({ gateway }: { gateway: DashboardGatewayState }) {
  const sessionIds = [gateway.sessionId, ...gateway.members.map((member) => member.session_id ?? member.friendly_name ?? "")].filter((value): value is string => Boolean(value));
  const activeSessions = gateway.presenceReceived ? new Set(sessionIds).size : null;
  const total = gateway.live.input + gateway.live.output;
  const ringStyle = { "--gauge-value": gateway.status === "connected" ? "1" : "0.28" } as CSSProperties;

  return (
    <Panel className={`${styles.resourcePanel} ${styles.livePanel}`} aria-label="Live gateway presence">
      <PanelHeading eyebrow="Gateway stream" title="Live gauge" description="Presence snapshot and events observed since page load" />
      <div className={styles.gatewayLine} aria-live="polite">
        <span className={styles.statusDot} data-status={gateway.status} aria-hidden="true" />
        <span>{gatewayLabel(gateway.status)}</span>
        <span className={styles.gatewaySession} title={gateway.sessionId ?? undefined}>{gateway.sessionId ? shortSessionName(gateway.sessionId) : "No session attached"}</span>
      </div>
      <div className={styles.gaugeBody}>
        <div className={styles.gaugeOrb} style={ringStyle}>
          <div className={styles.gaugeCenter}>
            <strong>{activeSessions === null ? "—" : <CountUp value={activeSessions} duration={900} />}</strong>
            <span>active sessions</span>
          </div>
        </div>
        <div className={styles.liveStats}>
          <LiveMetric label="Turns observed" value={gateway.live.turns} />
          <LiveMetric label="Input" value={gateway.live.input} />
          <LiveMetric label="Output" value={gateway.live.output} />
          <LiveMetric label="Cache read" value={gateway.live.cacheRead} />
        </div>
      </div>
      <div className={styles.liveFooter}>
        <span>{gateway.presenceReceived ? `${gateway.members.length} gateway members reported` : "Waiting for gateway presence"}</span>
        <strong>{formatCompact(total)} tokens observed</strong>
      </div>
      {gateway.members.length > 0 && (
        <ul className={styles.memberList} aria-label="Gateway members">
          {gateway.members.slice(0, 4).map((member, index) => (
            <li key={member.session_id ?? member.friendly_name ?? index}>
              <span>{member.friendly_name || shortSessionName(member.session_id) || "member"}</span>
              <small>{[member.role, member.provider_model, member.status].filter(Boolean).join(" · ") || "present"}</small>
            </li>
          ))}
          {gateway.members.length > 4 && <li className={styles.moreMembers}>+{gateway.members.length - 4} more</li>}
        </ul>
      )}
    </Panel>
  );
}

function LiveMetric({ label, value }: { label: string; value: number }) {
  return <div className={styles.liveMetric}><span>{label}</span><strong>{formatCompact(value)}</strong></div>;
}
