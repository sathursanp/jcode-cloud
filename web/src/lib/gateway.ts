import { api, mocksEnabled } from "@/lib/api";
import { redirectToLogin } from "@/lib/auth-redirect";
import { buildSubscribePayload, resolveSubscribeTarget } from "@/lib/gateway-subscribe";
import { gatewayWsUrl } from "@/lib/gateway-url";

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
   * Session the id:1 subscribe attaches to. Without it the gateway's focused session is used, because a subscribe
   * with no target creates a new session on the server.
   */
  targetSessionId?: string | null;
}

export interface GatewayConnection {
  socket: WebSocket | null;
  sessionId: string | null;
  close: () => void;
}

/** Close code the API sends on the gateway socket when the session cookie is missing or expired. */
const CLOSE_UNAUTHENTICATED = 4401;

/**
 * Opens the gateway through the API's authenticated WebSocket proxy (`/api/v2/gateway/ws`). The browser sends its
 * session cookie with the upgrade, so no gateway credential ever reaches the page. A 4401 close sends the browser to
 * the login page.
 *
 * Usage smoke check: call `connectGateway({ onEvent })` with mocks disabled. In DevTools, the WebSocket upgrade goes
 * to `ws(s)://<page-host>/api/v2/gateway/ws`, followed by a `subscribe` message.
 */
export async function connectGateway(callbacks: GatewayCallbacks, workingDir = "/home/ubuntu", options: GatewayOptions = {}): Promise<GatewayConnection> {
  callbacks.onStatus?.("connecting");

  if (mocksEnabled) {
    const targetSessionId = resolveSubscribeTarget(options.targetSessionId, null);
    callbacks.onStatus?.("mock");
    return { socket: null, sessionId: targetSessionId, close: () => undefined };
  }

  // Not caught: a failed focus lookup fails this connection, and the caller retries it.
  const focus = options.targetSessionId ? null : await api.gatewayFocus();
  const targetSessionId = resolveSubscribeTarget(options.targetSessionId, focus?.session_id);

  const socket = new WebSocket(gatewayWsUrl(window.location, process.env.NEXT_PUBLIC_API_WS_ORIGIN));
  let opened = false;
  socket.addEventListener("open", () => {
    opened = true;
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
  socket.addEventListener("close", (event) => {
    if (event.code === CLOSE_UNAUTHENTICATED) {
      redirectToLogin();
      return;
    }
    if (!opened) {
      // A rejected upgrade closes without a gateway code. A 401 from the API sends the browser to login.
      void api.auth.me().catch(() => undefined);
    }
    callbacks.onStatus?.("offline");
  });

  return {
    socket,
    sessionId: targetSessionId,
    close: () => socket.close(),
  };
}
