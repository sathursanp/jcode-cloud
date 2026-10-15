"use client";

import { useSyncExternalStore } from "react";
import { THEME_CHANGE_EVENT, applyPreference, nextPreference, readPreference, type ThemePreference } from "@/lib/theme";

const LABELS: Record<ThemePreference, string> = {
  system: "Theme: System",
  light: "Theme: Light",
  dark: "Theme: Dark",
};

function ThemeIcon({ preference }: { preference: ThemePreference }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      {preference === "system" && <><rect x="3.5" y="4.5" width="17" height="11.5" rx="2" /><path d="M9 20h6M12 16v4" /></>}
      {preference === "light" && <><circle cx="12" cy="12" r="4" /><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" /></>}
      {preference === "dark" && <path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5Z" />}
    </svg>
  );
}

function subscribe(onChange: () => void) {
  window.addEventListener(THEME_CHANGE_EVENT, onChange);
  return () => window.removeEventListener(THEME_CHANGE_EVENT, onChange);
}

export default function ThemeToggle() {
  // The server render says "system"; the stored choice takes over once hydrated.
  const preference = useSyncExternalStore(subscribe, readPreference, () => "system" as ThemePreference);

  const label = LABELS[preference];
  return (
    <button
      type="button"
      className="rail-link rail-theme"
      aria-label={label}
      title={label}
      onClick={() => applyPreference(nextPreference(preference))}
    >
      <ThemeIcon preference={preference} />
    </button>
  );
}
