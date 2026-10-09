export function formatCompact(value: number): string {
  return new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 }).format(value);
}

export function formatExact(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}

export function clampPercent(value: number): number {
  return Math.max(0, Math.min(100, Number.isFinite(value) ? value : 0));
}

export function providerStatus({
  missing,
  error,
  depleted,
  low,
}: {
  missing?: boolean;
  error?: string | null;
  depleted: boolean;
  low: boolean;
}): "error" | "missing" | "depleted" | "low" | "available" {
  if (error) return "error";
  if (missing) return "missing";
  if (depleted) return "depleted";
  if (low) return "low";
  return "available";
}

export function formatRelativeTime(value: string | number | null): string {
  if (value === null || value === undefined || value === "") return "unknown";
  if (typeof value === "string" && /^(?:just now|.+\sago)$/i.test(value.trim())) return value;

  const numeric = typeof value === "number" || (typeof value === "string" && /^\d+$/.test(value.trim()));
  const raw = numeric ? Number(value) : new Date(value).getTime();
  const timestamp = numeric ? (raw < 1e12 ? raw * 1000 : raw) : raw;
  if (!Number.isFinite(timestamp)) return "unknown";

  const seconds = Math.max(0, Math.round((Date.now() - timestamp) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)}h ago`;
  return `${Math.round(seconds / 86400)}d ago`;
}

export function formatResetTime(value: string | null): string {
  if (!value) return "reset time unknown";
  const timestamp = new Date(value);
  if (Number.isNaN(timestamp.getTime())) return "reset time unknown";
  const formatted = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/Toronto",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  }).format(timestamp);
  return `resets ${formatted}`;
}

export function shortSessionName(id: string | null | undefined): string {
  if (!id) return "";
  const match = id.match(/^session_([a-z][a-z0-9-]+)_/i);
  return match ? match[1] : id;
}
