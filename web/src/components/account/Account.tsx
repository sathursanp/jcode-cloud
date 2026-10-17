"use client";

import { useEffect, useState } from "react";
import { api, type AuthDevice, type AuthMeResponse, type TokenUsageCounts } from "@/lib/api";
import { Panel } from "@/components/shell/Panel";
import { PanelHeader } from "@/components/shell/panel-header";
import { PillButton } from "@/components/shell/PillButton";
import { QuietButton } from "@/components/shell/QuietButton";

export default function Account() {
  const [me, setMe] = useState<AuthMeResponse | null>(null);
  const [devices, setDevices] = useState<AuthDevice[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => {
    let active = true;
    void Promise.allSettled([api.auth.me(), api.auth.devices()]).then(([meResult, devicesResult]) => {
      if (!active) return;
      if (meResult.status === "fulfilled") setMe(meResult.value);
      if (devicesResult.status === "fulfilled") setDevices(devicesResult.value);
      const failure = [meResult, devicesResult].find((result) => result.status === "rejected");
      if (failure?.status === "rejected") setError(errorMessage(failure.reason, "Could not load your account."));
    });
    return () => { active = false; };
  }, []);

  const revoke = async (device: AuthDevice) => {
    const label = device.name || "this device";
    if (!window.confirm(`Revoke ${label}? It will be signed out.`)) return;
    setBusy(`revoke:${device.id}`);
    setError("");
    try {
      await api.auth.revokeDevice(device.id);
      setDevices((current) => current?.filter((item) => item.id !== device.id) ?? null);
    } catch (reason) {
      setError(errorMessage(reason, "Could not revoke that device."));
    } finally {
      setBusy("");
    }
  };

  const logout = async () => {
    setBusy("logout");
    try {
      await api.auth.logout();
    } catch {
      // Logging out is final either way: the login page is shown even if the API call failed.
    }
    window.location.replace("/login");
  };

  return (
    <div className="account-page">
      <PanelHeader
        title="Account"
        eyebrow="Settings"
        description="Your usage against the caps, and the devices signed in to this account."
        actions={<PillButton onClick={() => void logout()} disabled={busy === "logout"}>{busy === "logout" ? "Signing out…" : "Log out"}</PillButton>}
      />

      {error ? <p className="account-error" role="alert">{error}</p> : null}

      <div className="account-grid">
        <Panel className="account-card" aria-label="Signed in as">
          <p className="account-eyebrow">Signed in as</p>
          <h2 className="account-username">{me?.username ?? (error ? "Unavailable" : "Loading…")}</h2>
        </Panel>

        <Panel className="account-card" aria-label="Token usage">
          <p className="account-eyebrow">Token usage</p>
          {me ? (
            <>
              <UsageMeter label="Today" counts={me.usage.day} cap={me.caps.daily_tokens} />
              <UsageMeter label="This month" counts={me.usage.month} cap={me.caps.monthly_tokens} />
              <p className="account-muted">Days and months are counted in UTC.</p>
            </>
          ) : <p className="account-muted">Loading usage…</p>}
        </Panel>
      </div>

      <Panel className="account-card" aria-label="Devices">
        <p className="account-eyebrow">Devices</p>
        {devices === null ? <p className="account-muted">Loading devices…</p> : null}
        {devices?.length === 0 ? <p className="account-muted">No devices are signed in.</p> : null}
        {devices && devices.length > 0 ? (
          <ul className="account-devices">
            {devices.map((device) => (
              <li className="account-device" key={device.id}>
                <div className="account-device__copy">
                  <strong>{device.name || "Unnamed device"}</strong>
                  <span className="account-muted">{device.kind}</span>
                  <span className="account-muted">Signed in {formatDate(device.created_at)} · last used {device.last_used_at ? formatDate(device.last_used_at) : "never"}</span>
                </div>
                <QuietButton onClick={() => void revoke(device)} disabled={Boolean(busy)}>
                  {busy === `revoke:${device.id}` ? "Revoking…" : "Revoke"}
                </QuietButton>
              </li>
            ))}
          </ul>
        ) : null}
      </Panel>
    </div>
  );
}

function UsageMeter({ label, counts, cap }: { label: string; counts: TokenUsageCounts; cap: number | null }) {
  const percent = cap === null ? 0 : cap > 0 ? Math.min(100, (counts.total / cap) * 100) : 100;
  const level = percent >= 90 ? "high" : percent >= 70 ? "mid" : "low";
  return (
    <div className="account-meter">
      <div className="account-meter__head">
        <span>{label}</span>
        <strong>{cap === null ? `${formatTokens(counts.total)} · unlimited` : `${formatTokens(counts.total)} / ${formatTokens(cap)}`}</strong>
      </div>
      {cap === null ? null : (
        <div className="account-bar" role="progressbar" aria-label={`${label} token usage`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(percent)}>
          <span data-level={level} style={{ width: `${percent}%` }} />
        </div>
      )}
      <p className="account-muted">{formatTokens(counts.input)} in · {formatTokens(counts.output)} out</p>
    </div>
  );
}

const compactNumber = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

function formatTokens(value: number): string {
  return compactNumber.format(value);
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}
