"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { connectGateway, type GatewayEvent, type GatewayStatus } from "@/lib/gateway";

export interface GatewayPresenceMember {
  session_id?: string;
  friendly_name?: string;
  status?: string;
  role?: string;
  provider_model?: string;
}

export interface DashboardGatewayState {
  status: GatewayStatus;
  sessionId: string | null;
  presenceReceived: boolean;
  members: GatewayPresenceMember[];
  live: { input: number; output: number; cacheRead: number; turns: number };
}

const initialState: DashboardGatewayState = {
  status: "connecting",
  sessionId: null,
  presenceReceived: false,
  members: [],
  live: { input: 0, output: 0, cacheRead: 0, turns: 0 },
};

function numberValue(value: unknown): number {
  const number = Number(value);
  return Number.isFinite(number) && number >= 0 ? number : 0;
}

function stringValue(value: unknown): string | undefined {
  return typeof value === "string" && value ? value : undefined;
}

function parseMembers(value: unknown): GatewayPresenceMember[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) => {
    if (typeof item !== "object" || item === null || Array.isArray(item)) return [];
    const member = item as Record<string, unknown>;
    return [{
      session_id: stringValue(member.session_id),
      friendly_name: stringValue(member.friendly_name),
      status: stringValue(member.status),
      role: stringValue(member.role),
      provider_model: stringValue(member.provider_model),
    }];
  });
}

export function useDashboardGateway(): DashboardGatewayState {
  const [state, setState] = useState(initialState);

  useEffect(() => {
    let mounted = true;
    let connecting = false;
    let connection: Awaited<ReturnType<typeof connectGateway>> | null = null;
    let reconnectTimer: number | null = null;
    let tokenTimer: number | null = null;
    let reconnectDelay = 1000;
    let currentSessionId: string | null = null;
    const scheduleReconnect = () => {
      if (!mounted || reconnectTimer !== null) return;
      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = null;
        void connect();
      }, reconnectDelay);
      reconnectDelay = Math.min(reconnectDelay * 2, 15000);
    };

    const onEvent = (event: GatewayEvent) => {
      if (!mounted) return;
      switch (event.type) {
        case "session": {
          const sessionId = stringValue(event.session_id) ?? null;
          currentSessionId = sessionId;
          setState((previous) => ({ ...previous, sessionId }));
          break;
        }
        case "swarm_status":
          setState((previous) => ({ ...previous, presenceReceived: true, members: parseMembers(event.members) }));
          break;
        case "tokens":
          setState((previous) => ({
            ...previous,
            live: {
              input: previous.live.input + numberValue(event.input),
              output: previous.live.output + numberValue(event.output),
              cacheRead: previous.live.cacheRead + numberValue(event.cache_read_input),
              turns: previous.live.turns + 1,
            },
          }));
          break;
        default:
          break;
      }
    };

    const onStatus = (status: GatewayStatus) => {
      if (!mounted) return;
      setState((previous) => ({ ...previous, status }));
      if (status === "connected") {
        reconnectDelay = 1000;
        if (reconnectTimer !== null) {
          window.clearTimeout(reconnectTimer);
          reconnectTimer = null;
        }
      } else if (status === "offline") {
        connection = null;
        scheduleReconnect();
      }
    };

    async function connect() {
      if (!mounted || connecting) return;
      connecting = true;
      setState((previous) => ({ ...previous, status: "connecting" }));
      try {
        const next = await connectGateway({ onEvent, onStatus });
        if (!mounted) {
          next.close();
          return;
        }
        connection = next;
        currentSessionId = next.sessionId;
        setState((previous) => ({ ...previous, sessionId: next.sessionId }));
      } catch {
        if (mounted) {
          setState((previous) => ({ ...previous, status: "offline" }));
          scheduleReconnect();
        }
      } finally {
        connecting = false;
      }
    }

    void connect();

    // The API can rotate its preferred session while the dashboard remains open.
    tokenTimer = window.setInterval(async () => {
      try {
        const latest = await api.gatewayFocus();
        if (mounted && latest.session_id !== currentSessionId) connection?.close();
      } catch {
        // Preserve the current socket if the token endpoint has a temporary failure.
      }
    }, 30000);

    return () => {
      mounted = false;
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      if (tokenTimer !== null) window.clearInterval(tokenTimer);
      connection?.close();
    };
  }, []);

  return state;
}
