"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { mocksEnabled, type GraphName, type GraphResponse } from "@/lib/api";
import { graphJob, publishedGraph, rebuildGraph, type GraphJob } from "./rebuild-client";

export function useGraphData(name: GraphName) {
  // `request` identifies the load that produced `data`; `undefined` means nothing has loaded yet.
  const [state, setState] = useState({
    name,
    request: undefined as { name: GraphName } | null | undefined,
    data: null as GraphResponse | null,
    error: null as string | null,
  });
  const [refreshRequest, setRefreshRequest] = useState<{ name: GraphName } | null>(null);
  const reload = useCallback(() => setRefreshRequest({ name }), [name]);

  useEffect(() => {
    const controller = new AbortController();
    void publishedGraph(name, refreshRequest?.name === name, controller.signal).then((data) => {
      if (!controller.signal.aborted) setState({ name, request: refreshRequest, data, error: null });
    }).catch((reason: unknown) => {
      if (!controller.signal.aborted) setState((current) => ({
        name,
        request: refreshRequest,
        // Never keep the previous project's canvas after a project switch.
        data: current.name === name ? current.data : null,
        error: reason instanceof Error ? reason.message : "Unable to load graph",
      }));
    });
    return () => controller.abort();
  }, [name, refreshRequest]);

  // Pending while the project or the reload request differs from the one that produced `data`.
  const isLoading = state.name !== name || state.request !== refreshRequest;
  const selectedState = {
    data: state.name === name ? state.data : null,
    isLoading,
    error: isLoading ? null : state.error,
  };
  return { ...selectedState, reload };
}

// The viewer keys rebuild controls by project, so selection also cancels polling/submission.
export function useGraphRebuild(name: GraphName, onSucceeded: () => void) {
  const [job, setJob] = useState<GraphJob | null>(null);
  const [isStarting, setIsStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [pollRevision, setPollRevision] = useState(0);
  const requestRef = useRef<AbortController | null>(null);
  const startingRef = useRef(false);
  const pollGeneration = useRef(0);
  const lastSucceededId = useRef<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    requestRef.current = controller;
    return () => controller.abort();
  }, [name]);

  useEffect(() => {
    if (mocksEnabled) return;
    const controller = new AbortController();
    const generation = pollGeneration.current;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const current = () => !controller.signal.aborted && generation === pollGeneration.current;
    const poll = async () => {
      try {
        const nextJob = await graphJob(name, controller.signal);
        if (!current()) return;
        setJob(nextJob);
        setPollError(null);
        if (nextJob?.status === "succeeded" && nextJob.id !== lastSucceededId.current) {
          lastSucceededId.current = nextJob.id;
          onSucceeded();
        }
        if (nextJob?.status !== "queued" && nextJob?.status !== "running") return;
      } catch (reason) {
        if (!current()) return;
        setPollError(reason instanceof Error ? reason.message : "Unable to check rebuild status");
      }
      if (current()) timer = setTimeout(() => { void poll(); }, 2000);
    };
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [name, onSucceeded, pollRevision]);

  const rebuild = async () => {
    const controller = requestRef.current;
    if (mocksEnabled || startingRef.current || !controller || controller.signal.aborted) return;
    startingRef.current = true;
    pollGeneration.current += 1;
    setIsStarting(true);
    setError(null);
    setPollError(null);
    try {
      const nextJob = await rebuildGraph(name, controller.signal);
      if (!controller.signal.aborted) setJob(nextJob);
    } catch (reason) {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "Unable to start rebuild");
    } finally {
      startingRef.current = false;
      if (!controller.signal.aborted) {
        setIsStarting(false);
        // Also check after a lost POST response: the server may have accepted it.
        setPollRevision((revision) => revision + 1);
      }
    }
  };

  return { job, error, pollError, isStarting, isRebuilding: isStarting || job?.status === "queued" || job?.status === "running", rebuild };
}
