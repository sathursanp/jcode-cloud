import { api, mocksEnabled } from "@/lib/api";
import { buildSubscribePayload, resolveSubscribeTarget } from "@/lib/gateway-subscribe";

export type GatewayEvent = { type?: unknown; [key: string]: unknown };
export type GatewayStatus = "connecting" | "connected" | "offline" | "mock";

export interface GatewayCallbacks {
  onEvent: (event: GatewayEvent) => void;
  onStatus?: (status: GatewayStatus) => void;
  onError?: (error: Error) => void;
}

export interface GatewayOptions {
  /** Supersede a stale owner of the session. Use for user-initiated opens only; automatic retries leave it off. */
  takeover?: boolean;
  /**
   * Session the id:1 subscribe attaches to. The token's session_id is the server's focused session, not the one
   * the tab wants, so callers that know their session pass it here. Without it the token session is used.
   */
  targetSessionId?: string | null;
}

export interface GatewayConnection {
  socket: WebSocket | null;
  sessionId: string | null;
  close: () => void;
}

/**
 * Usage smoke check: call `connectGateway({ onEvent })` with mocks disabled. In DevTools,
 * verify POST `/api/v2/gateway-token`, then a WebSocket upgrade to
 * `ws(s)://<page-host>:7643/ws?token=...`, followed by a `subscribe` message.
 * Browser WebSocket has no custom-header option, so the issued bearer token is sent
 * as the query token supported by the existing gateway protocol, not an Authorization header.
 */
export async function connectGateway(callbacks: GatewayCallbacks, workingDir = "/home/ubuntu", options: GatewayOptions = {}): Promise<GatewayConnection> {
  callbacks.onStatus?.("connecting");
  const credential = await api.gatewayToken();

  const targetSessionId = resolveSubscribeTarget(options.targetSessionId, credential.session_id);

  if (mocksEnabled) {
    callbacks.onStatus?.("mock");
    return { socket: null, sessionId: targetSessionId, close: () => undefined };
  }

  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const endpoint = new URL(`${protocol}//${window.location.hostname}:7643/ws`);
  endpoint.searchParams.set("token", credential.token);

  const socket = new WebSocket(endpoint.toString());
  socket.addEventListener("open", () => {
    socket.send(JSON.stringify(buildSubscribePayload({
      id: 1,
      workingDir,
      targetSessionId,
      takeover: options.takeover,
    })));
    callbacks.onStatus?.("connected");
  });
  socket.addEventListener("message", (message) => {
    try {
      const event: unknown = JSON.parse(String(message.data));
      if (event && typeof event === "object") callbacks.onEvent(event as GatewayEvent);
    } catch {
      callbacks.onError?.(new Error("Gateway sent malformed JSON"));
    }
  });
  socket.addEventListener("error", () => {
    callbacks.onStatus?.("offline");
    callbacks.onError?.(new Error("Gateway connection failed"));
  });
  socket.addEventListener("close", () => callbacks.onStatus?.("offline"));

  return {
    socket,
    sessionId: targetSessionId,
    close: () => socket.close(),
  };
}
