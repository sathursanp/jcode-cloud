import { api, mocksEnabled } from "@/lib/api";

export type GatewayEvent = { type?: unknown; [key: string]: unknown };
export type GatewayStatus = "connecting" | "connected" | "offline" | "mock";

export interface GatewayCallbacks {
  onEvent: (event: GatewayEvent) => void;
  onStatus?: (status: GatewayStatus) => void;
  onError?: (error: Error) => void;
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
export async function connectGateway(callbacks: GatewayCallbacks, workingDir = "/home/ubuntu"): Promise<GatewayConnection> {
  callbacks.onStatus?.("connecting");
  const credential = await api.gatewayToken();

  if (mocksEnabled) {
    callbacks.onStatus?.("mock");
    return { socket: null, sessionId: credential.session_id, close: () => undefined };
  }

  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const endpoint = new URL(`${protocol}//${window.location.hostname}:7643/ws`);
  endpoint.searchParams.set("token", credential.token);

  const socket = new WebSocket(endpoint.toString());
  socket.addEventListener("open", () => {
    const subscribe: Record<string, unknown> = {
      type: "subscribe",
      id: 1,
      working_dir: workingDir,
      allow_session_takeover: false,
      crash_on_disconnect: false,
    };
    if (credential.session_id) subscribe.target_session_id = credential.session_id;
    socket.send(JSON.stringify(subscribe));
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
    sessionId: credential.session_id,
    close: () => socket.close(),
  };
}
