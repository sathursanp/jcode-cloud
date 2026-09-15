"use client";

import { useCallback, useEffect, useState } from "react";
import { api, type GraphName, type GraphResponse } from "@/lib/api";

export function useGraphData(name: GraphName) {
  const [data, setData] = useState<GraphResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setIsLoading(true);
    try {
      setData(await api.graph(name));
      setError(null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to load graph");
    } finally {
      setIsLoading(false);
    }
  }, [name]);

  useEffect(() => {
    void load();
  }, [load]);

  return { data, error, isLoading, reload: load };
}
