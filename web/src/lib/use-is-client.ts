"use client";

import { useSyncExternalStore } from "react";

const subscribe = () => () => undefined;

// False during SSR and hydration, true once the client can read browser-only state.
export function useIsClient(): boolean {
  return useSyncExternalStore(subscribe, () => true, () => false);
}
