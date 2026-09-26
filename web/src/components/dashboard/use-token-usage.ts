"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, type TokensResponse } from "@/lib/api";

export function useTokenUsage() {
  const [data, setData] = useState<TokensResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const requestSeq = useRef(0);

  const refresh = useCallback(async () => {
    const seq = ++requestSeq.current;
    setIsLoading(true);
    try {
      const response = await api.tokens();
      if (seq !== requestSeq.current) return;
      setData(response);
      setError(null);
    } catch (reason) {
      if (seq !== requestSeq.current) return;
      setError(reason instanceof Error ? reason.message : "Unable to load token usage");
    } finally {
      if (seq === requestSeq.current) setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { data, error, isLoading, refresh };
}
