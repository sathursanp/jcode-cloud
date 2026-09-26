"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, type SessionsResponse } from "@/lib/api";

/** One page of sessions; the API accepts up to 50. */
const SESSION_LIMIT = 30;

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
      setData(response);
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
