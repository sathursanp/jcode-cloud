export interface SubscribeOptions {
  id: number;
  workingDir: string;
  targetSessionId?: string | null;
  /** True for a user-initiated open: the gateway supersedes a stale owner ("last device wins"). */
  takeover?: boolean;
}

/**
 * Builds a gateway `subscribe` message. Without takeover the payload is the original one. With takeover it adds
 * `allow_session_takeover: true` and `client_has_local_history: true`, and never carries a client_instance_id.
 */
export function buildSubscribePayload({ id, workingDir, targetSessionId, takeover = false }: SubscribeOptions): Record<string, unknown> {
  const payload: Record<string, unknown> = {
    type: "subscribe",
    id,
    working_dir: workingDir,
    allow_session_takeover: takeover,
    crash_on_disconnect: false,
  };
  if (takeover) payload.client_has_local_history = true;
  if (targetSessionId) payload.target_session_id = targetSessionId;
  return payload;
}

/**
 * Picks the session the id:1 subscribe attaches to. A caller-supplied target always wins. The token's session is the
 * server's focused session and is only a fallback for callers that name no session.
 */
export function resolveSubscribeTarget(targetSessionId: string | null | undefined, credentialSessionId: string | null | undefined): string | null {
  return targetSessionId || credentialSessionId || null;
}
