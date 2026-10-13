import type { ChatConnectionState } from "./attach-policy";

/** Quiet time on the socket before a busy session is asked for its authoritative state. */
export const BUSY_PROBE_QUIET_MS = 15000;
/** Request id of the get_history probe. Its `done` acknowledgement must never end a turn. */
export const BUSY_PROBE_ID = 9001;

/**
 * Busy state after a REST transcript refresh. jcode's session file has no status for the gap between model calls
 * (sending context to the provider): nothing is streaming and no tool is running, so the file alone reads as idle.
 * While the gateway socket is connected it owns the end of a turn (`done`, `interrupted`, `error`), and a refresh may
 * only raise the busy state, never clear it. Without a live socket the file is the only source. A sub-agent view
 * (`ownsSession` false) is subscribed to its parent, so the socket does not speak for it and the file decides.
 */
export function processingAfterRefresh({ current, serverBusy, optimisticPending, connection, ownsSession }: {
  current: boolean;
  serverBusy: boolean;
  optimisticPending: boolean;
  connection: ChatConnectionState;
  ownsSession: boolean;
}): boolean {
  if (optimisticPending) return current || serverBusy;
  if (connection === "connected" && ownsSession) return current || serverBusy;
  return serverBusy;
}

/**
 * Whether a busy, connected session that has been quiet on the socket should send a get_history probe. The reply
 * carries `activity.is_processing`, which ends a turn the socket missed.
 */
export function shouldProbeBusy({ isProcessing, connection, ownsSession, quietMs }: {
  isProcessing: boolean;
  connection: ChatConnectionState;
  ownsSession: boolean;
  quietMs: number;
}): boolean {
  return isProcessing && connection === "connected" && ownsSession && quietMs >= BUSY_PROBE_QUIET_MS;
}
