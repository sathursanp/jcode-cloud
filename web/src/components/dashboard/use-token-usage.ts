"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, type TokensResponse } from "@/lib/api";

/** While the API rebuilds its snapshot it serves the previous one, so poll briefly for the result. */
const RECONCILE_POLL_MS = 2500;
const RECONCILE_MAX_POLLS = 6;

export function useTokenUsage() {
  const [data, setData] = useState<TokensResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const requestSeq = useRef(0);
  const reconcileTimer = useRef<number | null>(null);
  const reconcilePolls = useRef(0);
  const loadRef = useRef<(quiet: boolean) => Promise<void>>(async () => undefined);

  const scheduleReconcile = useCallback((reconciling: boolean) => {
    if (reconcileTimer.current !== null) {
      window.clearTimeout(reconcileTimer.current);
      reconcileTimer.current = null;
    }
    if (!reconciling) {
      reconcilePolls.current = 0;
      return;
    }
    if (reconcilePolls.current >= RECONCILE_MAX_POLLS) return;
    reconcilePolls.current += 1;
    reconcileTimer.current = window.setTimeout(() => {
      reconcileTimer.current = null;
      void loadRef.current(true);
    }, RECONCILE_POLL_MS);
  }, []);

  const load = useCallback(async (quiet: boolean, force = false) => {
    const seq = ++requestSeq.current;
    if (!quiet) setIsLoading(true);
    // An explicit refresh starts a new reconcile, so it gets a fresh follow-up budget.
    if (force) reconcilePolls.current = 0;
    try {
      const response = await api.tokens(force);
      if (seq !== requestSeq.current) return;
      // An unchanged snapshot id means the payload is identical, so keep the previous object and
      // let React bail out instead of re-rendering (and re-animating) the panel.
      setData((current) => current && current.revision === response.revision && Boolean(current.reconciling) === Boolean(response.reconciling) ? current : response);
      setError(null);
      scheduleReconcile(Boolean(response.reconciling));
    } catch (reason) {
      if (seq !== requestSeq.current) return;
      setError(reason instanceof Error ? reason.message : "Unable to load token usage");
    } finally {
      if (seq === requestSeq.current && !quiet) setIsLoading(false);
    }
  }, [scheduleReconcile]);

  loadRef.current = load;

  useEffect(() => {
    void load(false);
    return () => {
      if (reconcileTimer.current !== null) window.clearTimeout(reconcileTimer.current);
      reconcileTimer.current = null;
    };
  }, [load]);

  // An explicit refresh asks the API to reconcile its snapshot instead of serving the cached one.
  const refresh = useCallback(() => load(false, true), [load]);

  return { data, error, isLoading, refresh };
}
