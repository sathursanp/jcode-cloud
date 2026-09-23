"use client";

import SpotlightCard from "@/components/SpotlightCard";
import { clampPercent, formatRelativeTime, formatResetTime } from "@/lib/format";
import { Panel, PanelError, PanelSkeleton } from "./panel";
import { useUsage } from "./use-usage";

export function UsagePanel() {
  const { data, error, isLoading, refresh } = useUsage();

  return (
    <Panel
      title="Platform usage"
      eyebrow="quota telemetry"
      description="ChatGPT · Z.AI · DeepSeek"
      className="usage-panel"
      action={
        <button className="quiet-button" type="button" onClick={() => void refresh()} disabled={isLoading}>
          {isLoading ? "syncing" : "refresh"}
        </button>
      }
    >
      {error ? <PanelError message={`usage error: ${error}`} /> : null}
      {isLoading && !data ? <PanelSkeleton rows={4} /> : null}
      {data ? (
        <div className="provider-grid" data-testid="provider-cards">
          {data.providers.map((provider) => {
            const extraInfo = provider.extra_info?.filter(([label]) => label.trim().toLowerCase() !== "last used") ?? [];
            const keyStatus = extraInfo.find(([label]) => label.trim().toLowerCase() === "key status")?.[1];
            const balance = Number.parseFloat(String(extraInfo.find(([label]) => label.trim().toLowerCase() === "balance")?.[1] ?? ""));
            const depleted = provider.id === "deepseek"
              ? /exhausted|invalid/i.test(String(keyStatus ?? "")) || (Number.isFinite(balance) && balance <= 0)
              : provider.windows.some((window) => clampPercent(window.percent_left) <= 0);

            return (
              <SpotlightCard
                key={provider.id}
                className={`provider-card provider-${provider.id}${depleted ? " is-depleted" : ""}`}
                spotlightColor="rgba(59, 169, 240, 0.2)"
              >
                <div className="provider-card-head">
                  <div>
                    <p className="provider-name" data-testid={`provider-${provider.id}`}>
                      {provider.name}
                    </p>
                    <p className="provider-meta">{provider.source}</p>
                  </div>
                  <span className="provider-orb" aria-hidden="true" />
                </div>
                {provider.windows.length ? (
                  <div className="usage-bars">
                    {provider.windows.map((window) => {
                      const left = clampPercent(window.percent_left);
                      const severity = left <= 10 ? "critical" : left <= 30 ? "caution" : "";
                      return (
                        <div className="usage-bar" key={`${provider.id}-${window.label}`}>
                          <div className="usage-bar-label">
                            <span>{window.label}</span>
                            <strong className={severity}>{Math.round(left)}% left</strong>
                          </div>
                          <div className="usage-track" role="progressbar" aria-valuenow={left} aria-valuemin={0} aria-valuemax={100}>
                            <span className={`usage-fill ${severity}`} style={{ width: `${left}%` }} />
                          </div>
                          <p className="usage-reset">{formatResetTime(window.resets_at)}</p>
                        </div>
                      );
                    })}
                  </div>
                ) : extraInfo.length ? (
                  <div className="usage-bars">
                    {extraInfo.map(([label, value], index) => (
                      <div className="usage-bar-label" key={`${provider.id}-${label}-${index}`}>
                        <span>{label}</span>
                        <strong>{String(value)}</strong>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="provider-empty">no usage window reported</p>
                )}
                <p className="provider-last">last used {provider.last_used == null ? "never used" : formatRelativeTime(provider.last_used)}</p>
              </SpotlightCard>
            );
          })}
        </div>
      ) : null}
    </Panel>
  );
}
