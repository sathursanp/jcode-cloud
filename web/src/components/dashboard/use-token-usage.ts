"use client";

import { useCallback, useEffect, useState } from "react";
import { api, type TokensResponse } from "@/lib/api";

export function useTokenUsage() {
  const [data, setData] = useState<TokensResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setIsLoading(true);
    try {
      setData(await api.tokens());
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to load token usage");
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { data, error, isLoading, refresh };
}
