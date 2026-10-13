/**
 * Connection state the chat hook exposes. "elsewhere" means another device owns the session and this tab stopped retrying.
 * "standby" means the session is closed and this tab intentionally has not attached; it attaches on the next explicit action (send, model or effort change, Reconnect).
 */
export type ChatConnectionState = "connecting" | "connected" | "offline" | "mock" | "elsewhere" | "standby";

/** A skipped attach leaves "connecting" behind as "standby"; any other state is left alone. */
export function connectionAfterSkippedAttach(current: ChatConnectionState): ChatConnectionState {
  return current === "connecting" ? "standby" : current;
}

/** Subscribe id used by the id:4 resubscribe that targets the selected session. */
export const RESUBSCRIBE_ID = 4;
/** Subscribe id used by the subscribe that connectGateway sends on open. */
export const GATEWAY_SUBSCRIBE_ID = 1;

export function isClosedSession(status: string | null | undefined): boolean {
  return typeof status === "string" && status.trim().toLowerCase() === "closed";
}

/**
 * Closed sessions must not attach on load. They attach only for an explicit user action (send, model/effort, Reconnect),
 * or when they are processing. Live sessions keep the automatic attach.
 */
export function mayAttachOnLoad({ status, isProcessing, explicit }: { status: string | null | undefined; isProcessing: boolean; explicit: boolean }): boolean {
  if (explicit) return true;
  return !(isClosedSession(status) && !isProcessing);
}

/** Id of the subscribe whose `done` confirms this attempt. */
export function awaitedSubscribeId(resubscribed: boolean): number {
  return resubscribed ? RESUBSCRIBE_ID : GATEWAY_SUBSCRIBE_ID;
}

/**
 * The socket closed (or errored) after it opened and the subscribe was sent, but before the `done` for that subscribe.
 * The gateway closes silently when another viewer still holds the session.
 */
export function isSubscribeRejected({ configured, awaitedId, ackedIds }: { configured: boolean; awaitedId: number | null; ackedIds: ReadonlySet<number> }): boolean {
  return configured && awaitedId !== null && !ackedIds.has(awaitedId);
}

/** Decides what an "offline" signal means: park as "elsewhere" on rejection, otherwise retry as before. */
export function decideAfterOffline(input: { configured: boolean; awaitedId: number | null; ackedIds: ReadonlySet<number> }): "elsewhere" | "retry" {
  return isSubscribeRejected(input) ? "elsewhere" : "retry";
}
