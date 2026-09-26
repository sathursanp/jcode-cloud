"use client";

import { useEffect, useState } from "react";
import CountUp from "@/components/CountUp";
import { formatCompact, formatExact } from "@/lib/format";
import { Panel, PanelError, PanelSkeleton } from "./panel";
import { useTokenUsage } from "./use-token-usage";

type DailyTokenPoint = {
  day: string;
  input: number;
  output: number;
  cache_read?: number;
};

function TokenStat({ label, value, accent = false, percentage = false }: { label: string; value: number; accent?: boolean; percentage?: boolean }) {
  const displayValue = percentage ? value * 100 : Math.round(value);

  return (
    <div className={`token-stat ${accent ? "accent" : ""}`}>
      <p className="token-label">{label}</p>
      <p className="token-value">
        <CountUp
          to={displayValue}
          decimalPlaces={percentage ? 1 : undefined}
          separator={percentage ? "" : ","}
          duration={1.4}
        />
        {percentage ? "%" : null}
      </p>
      <p className="token-detail">
        {percentage ? `${displayValue.toFixed(1)}% of prompt input` : `${formatCompact(value)} exact · ${formatExact(value)}`}
      </p>
    </div>
  );
}

export function TokenPanel() {
  const { data, error, isLoading, refresh } = useTokenUsage();
  const [focusedDay, setFocusedDay] = useState<string | null>(null);
  const [selectedDay, setSelectedDay] = useState<string | null>(null);
  const total = data ? data.totals.input + data.totals.output : 0;
  const cacheRate = data && data.totals.input > 0 ? data.totals.cache_read / data.totals.input : 0;
  const maxDay = data ? Math.max(...data.series.map((point) => point.input + point.output), 1) : 1;

  useEffect(() => {
    if (!selectedDay) return;

    const dismissSelectedBar = (event: PointerEvent) => {
      const target = event.target;
      if (!(target instanceof Element) || !target.closest(".token-series .series-bar-wrap")) {
        setSelectedDay(null);
      }
    };

    document.addEventListener("pointerdown", dismissSelectedBar);
    return () => document.removeEventListener("pointerdown", dismissSelectedBar);
  }, [selectedDay]);

  const handleBarClick = (day: string) => {
    const closing = selectedDay === day;
    setSelectedDay(closing ? null : day);
    if (closing) setFocusedDay(null);
  };

  return (
    <Panel
      title="Token usage"
      eyebrow="stored history"
      description="all machines · prompt plus generated tokens"
      className="token-panel"
      action={
        <span className="token-panel-actions">
          {data?.reconciling ? <span className="token-reconcile-badge" role="status" title="The API is rebuilding this snapshot; the figures below are the previous ones.">reconciling</span> : null}
          <button className="quiet-button" type="button" onClick={() => void refresh()} disabled={isLoading}>
            {isLoading ? "syncing" : "refresh"}
          </button>
        </span>
      }
    >
      {error ? <PanelError message={`token usage error: ${error}`} /> : null}
      {isLoading && !data ? <PanelSkeleton rows={5} /> : null}
      {data ? (
        <>
          <div className="token-hero">
            <div>
              <p className="panel-eyebrow">lifetime processed</p>
              <p className="token-hero-value">
                <CountUp to={Math.round(total)} separator="," duration={1.8} />
              </p>
              <p className="token-hero-note">input plus output · cache is included in prompt input</p>
            </div>
            <div className="token-pulse" aria-hidden="true" />
          </div>
          <div className="token-stat-grid">
            <TokenStat label="prompt input" value={data.totals.input} />
            <TokenStat label="generated output" value={data.totals.output} accent />
            <TokenStat label="cache read" value={data.totals.cache_read} />
            <TokenStat label="cache rate" value={cacheRate} percentage />
          </div>
          <div className="token-series" aria-label="Daily token totals">
            <div className="series-head">
              <span>daily processed</span>
              <span>last {data.series.length} days</span>
            </div>
            <div className="series-bars">
              {data.series.map((point: DailyTokenPoint) => {
                const value = point.input + point.output;
                const cacheRead = Math.min(point.input, Math.max(0, point.cache_read ?? 0));
                const tooltipId = `token-tooltip-${point.day}`;
                return (
                  <div
                    className={`series-bar-wrap${focusedDay === point.day ? " focused" : ""}${selectedDay === point.day ? " selected" : ""}`}
                    key={point.day}
                  >
                    <button
                      aria-describedby={focusedDay === point.day || selectedDay === point.day ? tooltipId : undefined}
                      aria-label={`${point.day}, ${formatExact(value)} total processed tokens`}
                      className="series-bar"
                      type="button"
                      onBlur={() => setFocusedDay((current) => (current === point.day ? null : current))}
                      onClick={() => handleBarClick(point.day)}
                      onFocus={() => {
                        setFocusedDay(point.day);
                        setSelectedDay((current) => (current === point.day ? current : null));
                      }}
                      style={{ height: `${Math.max(5, (value / maxDay) * 100)}%` }}
                    />
                    <div className="series-tooltip" id={tooltipId} role="tooltip">
                      <p className="series-tooltip-day">{point.day}</p>
                      <p className="series-tooltip-total">{formatExact(value)} total processed</p>
                      <dl className="series-tooltip-breakdown">
                        <div className="series-tooltip-row">
                          <dt>input</dt>
                          <dd>{formatExact(point.input)}</dd>
                        </div>
                        <div className="series-tooltip-row">
                          <dt>output</dt>
                          <dd>{formatExact(point.output)}</dd>
                        </div>
                        <div className="series-tooltip-row">
                          <dt>
                            cache read <span>(subset of input)</span>
                          </dt>
                          <dd>{formatExact(cacheRead)}</dd>
                        </div>
                      </dl>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </>
      ) : null}
    </Panel>
  );
}
