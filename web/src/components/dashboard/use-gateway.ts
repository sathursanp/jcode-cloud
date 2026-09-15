"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, mocksEnabled } from "@/lib/api";

type GatewayConnection = "connecting" | "connected" | "warning" | "offline" | "mock";

export interface GatewayFeedItem {
  id: number;
  stamp: string;
  name: string;
  text: string;
}

export interface LiveTurnState {
  input: number;
  output: number;
  cacheRead: number;
  cacheCreation: number;
  turns: number;
}

export interface SwarmMember {
  session_id?: string;
  friendly_name?: string;
  status?: string;
  role?: string;
  provider_model?: string;
  live_attachments?: number;
  last_activity_age_secs?: number;
  files_touched?: string[];
}

export interface GatewayState {
  connection: GatewayConnection;
  sessionId: string | null;
  live: LiveTurnState;
  feed: GatewayFeedItem[];
  swarmMembers: SwarmMember[];
}

interface GatewayEvent {
  type?: unknown;
  [key: string]: unknown;
}

const emptyLive: LiveTurnState = { input: 0, output: 0, cacheRead: 0, cacheCreation: 0, turns: 0 };

function numberValue(value: unknown): number {
  const number = Number(value);
  return Number.isFinite(number) && number >= 0 ? number : 0;
}

function stringValue(value: unknown): string {
  return typeof value === "string" ? value : "";
}

export function useGateway(): GatewayState {
  const [state, setState] = useState<GatewayState>({
    connection: mocksEnabled ? "mock" : "connecting",
    sessionId: null,
    live: emptyLive,
    feed: [],
    swarmMembers: [],
  });
  const socketRef = useRef<WebSocket | null>(null);
  const sessionRef = useRef<string | null>(null);
  const reconnectRef = useRef<number | null>(null);
  const reconnectDelayRef = useRef(1000);
  const mountedRef = useRef(true);
  const feedIdRef = useRef(0);

  const pushFeed = useCallback((name: string, text: string) => {
    setState((current) => ({
      ...current,
      feed: [
        { id: feedIdRef.current++, stamp: new Date().toLocaleTimeString(), name, text },
        ...current.feed,
      ].slice(0, 60),
    }));
  }, []);

  const handleEvent = useCallback(
    (message: GatewayEvent) => {
      const type = stringValue(message.type);
      switch (type) {
        case "ack":
          setState((current) => ({ ...current, connection: "connected" }));
          break;
        case "session": {
          const sessionId = stringValue(message.session_id) || null;
          sessionRef.current = sessionId;
          setState((current) => ({ ...current, connection: "connected", sessionId }));
          break;
        }
        case "swarm_status":
          setState((current) => ({
            ...current,
            swarmMembers: Array.isArray(message.members) ? (message.members as SwarmMember[]) : [],
          }));
          break;
        case "tokens":
          setState((current) => ({
            ...current,
            live: {
              input: current.live.input + numberValue(message.input),
              output: current.live.output + numberValue(message.output),
              cacheRead: current.live.cacheRead + numberValue(message.cache_read_input),
              cacheCreation: current.live.cacheCreation + numberValue(message.cache_creation_input),
              turns: current.live.turns + 1,
            },
          }));
          break;
        case "tool_start":
        case "tool_exec":
          pushFeed(stringValue(message.name) || "tool", "started");
          break;
        case "tool_done":
          pushFeed(stringValue(message.name) || "tool", message.error ? `failed: ${String(message.error)}` : "done");
          break;
        case "status_detail":
          if (message.detail) pushFeed("status", String(message.detail));
          break;
        case "error":
          pushFeed("error", stringValue(message.message) || "unknown error");
          break;
        default:
          break;
      }
    },
    [pushFeed],
  );

  const closeSocket = useCallback(() => {
    if (reconnectRef.current !== null) {
      window.clearTimeout(reconnectRef.current);
      reconnectRef.current = null;
    }
    if (socketRef.current) {
      socketRef.current.onclose = null;
      socketRef.current.close();
      socketRef.current = null;
    }
  }, []);

  const connect = useCallback(async () => {
    if (!mountedRef.current || mocksEnabled) return;

    closeSocket();
    setState((current) => ({ ...current, connection: "connecting" }));

    try {
      const body = await api.gatewayToken();
      if (!mountedRef.current) return;
      sessionRef.current = body.session_id;
      setState((current) => ({ ...current, sessionId: body.session_id }));

      // The API sits behind the Next proxy, so its gateway_ws host is the proxy
      // hop (127.0.0.1), not this browser's host. The gateway port is stable;
      // always target the same host the page itself was served from.
      const pageHost = window.location.hostname;
      const endpoint = `ws://${pageHost}:7643/ws`;
      const url = new URL(endpoint);
      url.searchParams.set("token", body.token);
      const socket = new WebSocket(url.toString());
      socketRef.current = socket;

      socket.onopen = () => {
        reconnectDelayRef.current = 1000;
        setState((current) => ({ ...current, connection: "warning" }));
        const subscribe: Record<string, unknown> = {
          type: "subscribe",
          id: 1,
          working_dir: "/home/ubuntu",
          allow_session_takeover: false,
          crash_on_disconnect: false,
        };
        if (body.session_id) subscribe.target_session_id = body.session_id;
        socket.send(JSON.stringify(subscribe));
      };
      socket.onmessage = (event) => {
        try {
          handleEvent(JSON.parse(event.data) as GatewayEvent);
        } catch {
          pushFeed("gateway", "ignored malformed event");
        }
      };
      socket.onerror = () => {
        setState((current) => ({ ...current, connection: "offline" }));
      };
      socket.onclose = () => {
        if (!mountedRef.current) return;
        socketRef.current = null;
        setState((current) => ({ ...current, connection: "offline" }));
        reconnectRef.current = window.setTimeout(() => void connect(), reconnectDelayRef.current);
        reconnectDelayRef.current = Math.min(reconnectDelayRef.current * 2, 15000);
      };
    } catch (reason) {
      if (!mountedRef.current) return;
      setState((current) => ({ ...current, connection: "offline" }));
      pushFeed("gateway", reason instanceof Error ? reason.message : "token unavailable");
    }
  }, [closeSocket, handleEvent, pushFeed]);

  useEffect(() => {
    mountedRef.current = true;
    if (mocksEnabled) {
      setState((current) => ({
        ...current,
        connection: "mock",
        sessionId: "session_squid_1789224347610",
      }));
      pushFeed("gateway", "mock stream ready");
      const mockInterval = window.setInterval(() => {
        handleEvent({
          type: "tokens",
          input: 2800,
          output: 420,
          cache_read_input: 1900,
          cache_creation_input: 90,
        });
        handleEvent({ type: "status_detail", detail: "mock turn telemetry" });
      }, 2400);
      return () => window.clearInterval(mockInterval);
    }

    void connect();
    const tokenPoll = window.setInterval(async () => {
      try {
        const body = await api.gatewayToken();
        if (body.session_id !== sessionRef.current) void connect();
      } catch {
        // Keep the existing socket alive while token polling is unavailable.
      }
    }, 30000);

    return () => {
      mountedRef.current = false;
      window.clearInterval(tokenPoll);
      closeSocket();
    };
  }, [closeSocket, connect, handleEvent, pushFeed]);

  return state;
}
