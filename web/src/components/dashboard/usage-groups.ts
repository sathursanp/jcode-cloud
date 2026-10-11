export interface GroupableUsageWindow {
  label: string;
  group?: string | null;
  window?: string | null;
}

export interface UsageWindowGroup<T extends GroupableUsageWindow> {
  group: string | null;
  windows: T[];
}

/**
 * Groups windows by their `group` field, keeping groups in order of first appearance
 * and windows in API order within each group. Windows without a group share one
 * null-keyed bucket.
 */
export function groupUsageWindows<T extends GroupableUsageWindow>(windows: T[]): UsageWindowGroup<T>[] {
  const groups: UsageWindowGroup<T>[] = [];
  const byName = new Map<string | null, UsageWindowGroup<T>>();
  for (const window of windows) {
    const key = window.group ?? null;
    let bucket = byName.get(key);
    if (!bucket) {
      bucket = { group: key, windows: [] };
      byName.set(key, bucket);
      groups.push(bucket);
    }
    bucket.windows.push(window);
  }
  return groups;
}

export function hasUsageGroups(windows: GroupableUsageWindow[]): boolean {
  return windows.some((window) => Boolean(window.group));
}

/** Row label inside a group: "weekly" -> "Weekly", "5h" -> "5-hour", otherwise the API label. */
export function groupedWindowLabel(window: GroupableUsageWindow): string {
  switch (window.window) {
    case "weekly": return "Weekly";
    case "5h": return "5-hour";
    default: return window.label;
  }
}

/**
 * Sentence case for a group name: first word kept as given, following words lowercased
 * unless they are all-caps acronyms (so "Claude and GPT Models" -> "Claude and GPT models").
 */
export function groupHeadingText(group: string): string {
  return group
    .trim()
    .split(/\s+/)
    .map((word, index) => {
      if (index === 0) return word;
      const isAcronym = word.length > 1 && word === word.toUpperCase() && /[A-Z]/.test(word);
      return isAcronym ? word : word.toLowerCase();
    })
    .join(" ");
}

/** Plan name from extra_info (case-insensitive "Plan" entry), or null. */
export function planFromExtraInfo(extra: [string, unknown][] | undefined): string | null {
  const entry = extra?.find(([label]) => label.trim().toLowerCase() === "plan");
  if (!entry) return null;
  const value = String(entry[1] ?? "").trim();
  return value ? value : null;
}
