"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, type SessionsResponse } from "@/lib/api";

/** Latest sessions shown on the dashboard panel. The full list lives in the chat sidebar. */
export const SESSION_LIMIT = 5;

export function useSessions() {
  const [data, setData] = useState<SessionsResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const requestSeq = useRef(0);

  const refresh = useCallback(async () => {
    const seq = ++requestSeq.current;
    setIsLoading(true);
    try {
      const response = await api.sessions(SESSION_LIMIT, false);
      if (seq !== requestSeq.current) return;
      // The panel renders the newest few; `counts` still carries the full total.
      setData({ ...response, sessions: response.sessions.slice(0, SESSION_LIMIT) });
      setError(null);
    } catch (reason) {
      if (seq !== requestSeq.current) return;
      setError(reason instanceof Error ? reason.message : "Unable to load sessions");
    } finally {
      if (seq === requestSeq.current) setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { data, error, isLoading, refresh };
}
