"use client";

import { useSyncExternalStore } from "react";
import { THEME_CHANGE_EVENT, parsePreference, resolveTheme, type ResolvedTheme } from "./theme";

const LIGHT_QUERY = "(prefers-color-scheme: light)";

function subscribe(onChange: () => void) {
  const media = window.matchMedia(LIGHT_QUERY);
  window.addEventListener(THEME_CHANGE_EVENT, onChange);
  media.addEventListener("change", onChange);
  return () => {
    window.removeEventListener(THEME_CHANGE_EVENT, onChange);
    media.removeEventListener("change", onChange);
  };
}

function snapshot(): ResolvedTheme {
  const pinned = parsePreference(document.documentElement.getAttribute("data-theme"));
  return resolveTheme(pinned, window.matchMedia(LIGHT_QUERY).matches);
}

// The theme actually on screen, or null during SSR and hydration.
export function useResolvedTheme(): ResolvedTheme | null {
  return useSyncExternalStore(subscribe, snapshot, () => null);
}
