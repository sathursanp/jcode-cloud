export function formatCompact(value: number): string {
  return new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 }).format(value);
}

export function formatExact(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}

export function formatRelativeTime(value: string | number | null): string {
  if (value === null || value === undefined || value === "") return "unknown";
  if (typeof value === "string" && /^(?:just now|.+\sago)$/i.test(value.trim())) return value;

  // The API sends unix seconds for last_active_at and ISO strings for reset
  // times. Normalize: numeric (or numeric-string) values are unix seconds.
  let ms: number;
  if (typeof value === "number" || (typeof value === "string" && /^\d+$/.test(value.trim()))) {
    const n = Number(value);
    if (!Number.isFinite(n) || n <= 0) return "unknown";
    ms = n < 1e12 ? n * 1000 : n; // seconds -> ms (guard if ever ms)
  } else {
    ms = new Date(value).getTime();
  }
  if (!Number.isFinite(ms)) return "unknown";

  const seconds = Math.max(0, Math.round((Date.now() - ms) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)}h ago`;
  return `${Math.round(seconds / 86400)}d ago`;
}

export function formatResetTime(value: string | null): string {
  if (!value) return "reset time unknown";
  const timestamp = new Date(value);
  if (Number.isNaN(timestamp.getTime())) return "reset time unknown";
  return `resets ${timestamp.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}`;
}

export function clampPercent(value: number): number {
  return Math.max(0, Math.min(100, Number.isFinite(value) ? value : 0));
}

export function shortSessionName(id: string | null | undefined): string {
  // Session ids look like "session_squid_1789224347610_bf0ba22b" - show the
  // animal part ("squid"), falling back to the id when the shape differs.
  if (!id) return "";
  const match = id.match(/^session_([a-z][a-z0-9-]+)_/i);
  return match ? match[1] : id;
}
