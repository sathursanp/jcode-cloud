"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, type HealthResponse, type SessionsResponse, type TokensResponse, type UsageResponse } from "@/lib/api";

interface Resource<T> {
  data: T | null;
  error: string | null;
  isLoading: boolean;
  refresh: () => Promise<void>;
}

function messageOf(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

function useResource<T>(load: () => Promise<T>, intervalMs = 0): Resource<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const sequence = useRef(0);
  const mounted = useRef(false);

  // Fetches without marking loading, so the mount effect never sets state synchronously.
  const fetchData = useCallback(() => {
    const current = ++sequence.current;
    return load()
      .then((result) => {
        if (!mounted.current || current !== sequence.current) return;
        setData(result);
        setError(null);
      }, (reason: unknown) => {
        if (!mounted.current || current !== sequence.current) return;
        setError(messageOf(reason, "Unable to load dashboard data"));
      })
      .finally(() => {
        if (mounted.current && current === sequence.current) setIsLoading(false);
      });
  }, [load]);

  const refresh = useCallback(async () => {
    if (mounted.current) setIsLoading(true);
    await fetchData();
  }, [fetchData]);

  useEffect(() => {
    mounted.current = true;
    void fetchData();
    const timer = intervalMs > 0 ? window.setInterval(() => void refresh(), intervalMs) : null;
    return () => {
      mounted.current = false;
      sequence.current += 1;
      if (timer !== null) window.clearInterval(timer);
    };
  }, [intervalMs, fetchData, refresh]);

  return { data, error, isLoading, refresh };
}

function loadUsage(): Promise<UsageResponse> {
  return api.usage();
}

function loadHealth(): Promise<HealthResponse> {
  return api.health();
}

function loadSessions(): Promise<SessionsResponse> {
  return api.sessions(10, false);
}

function useTokenResource(): Resource<TokensResponse> {
  const [data, setData] = useState<TokensResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const sequence = useRef(0);
  const mounted = useRef(false);
  const reconcileTimer = useRef<number | null>(null);
  const reconcilePolls = useRef(0);
  const loadRef = useRef<(force?: boolean, quiet?: boolean) => Promise<void>>(async () => undefined);

  // Fetches without marking loading, so the mount effect never sets state synchronously.
  const fetchTokens = useCallback((force = false, quiet = false) => {
    const current = ++sequence.current;
    if (reconcileTimer.current !== null) {
      window.clearTimeout(reconcileTimer.current);
      reconcileTimer.current = null;
    }
    if (force) reconcilePolls.current = 0;

    return api.tokens(force)
      .then((response) => {
        if (!mounted.current || current !== sequence.current) return;
        setData((previous) => previous && previous.revision === response.revision && Boolean(previous.reconciling) === Boolean(response.reconciling) ? previous : response);
        setError(null);

        if (response.reconciling && reconcilePolls.current < 6) {
          reconcilePolls.current += 1;
          reconcileTimer.current = window.setTimeout(() => {
            reconcileTimer.current = null;
            void loadRef.current(false, true);
          }, 2500);
        } else if (!response.reconciling) {
          reconcilePolls.current = 0;
        }
      }, (reason: unknown) => {
        if (!mounted.current || current !== sequence.current) return;
        setError(messageOf(reason, "Unable to load token usage"));
      })
      .finally(() => {
        if (mounted.current && current === sequence.current && !quiet) setIsLoading(false);
      });
  }, []);

  const load = useCallback((force = false, quiet = false) => {
    if (!quiet && mounted.current) setIsLoading(true);
    return fetchTokens(force, quiet);
  }, [fetchTokens]);

  useEffect(() => {
    loadRef.current = fetchTokens;
  });

  useEffect(() => {
    mounted.current = true;
    void fetchTokens();
    return () => {
      mounted.current = false;
      sequence.current += 1;
      if (reconcileTimer.current !== null) window.clearTimeout(reconcileTimer.current);
      reconcileTimer.current = null;
    };
  }, [fetchTokens]);

  const refresh = useCallback(() => load(true), [load]);
  return { data, error, isLoading, refresh };
}

export function useDashboardData() {
  const usage = useResource(loadUsage, 5 * 60 * 1000);
  const health = useResource(loadHealth, 30 * 1000);
  const sessions = useResource(loadSessions, 30 * 1000);
  const tokens = useTokenResource();

  const refreshAll = async () => {
    await Promise.all([usage.refresh(), health.refresh(), sessions.refresh(), tokens.refresh()]);
  };

  return { usage, health, sessions, tokens, refreshAll };
}
