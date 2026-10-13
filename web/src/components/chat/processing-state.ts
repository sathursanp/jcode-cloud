import type { ChatConnectionState } from "./attach-policy";

/**
 * Busy state after a REST transcript refresh. jcode's session file has no status for the gap between model calls
 * (sending context to the provider): nothing is streaming and no tool is running, so the file alone reads as idle.
 * While the gateway socket is connected it owns the end of a turn (`done`, `interrupted`, `error`), and a refresh may
 * only raise the busy state, never clear it. Without a live socket the file is the only source.
 */
export function processingAfterRefresh({ current, serverBusy, optimisticPending, connection }: {
  current: boolean;
  serverBusy: boolean;
  optimisticPending: boolean;
  connection: ChatConnectionState;
}): boolean {
  if (optimisticPending || connection === "connected") return current || serverBusy;
  return serverBusy;
}
