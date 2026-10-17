import { api, mocksEnabled, type GraphName, type GraphResponse } from "@/lib/api";
import { redirectToLogin } from "@/lib/auth-redirect";

export interface GraphJob {
  id: string;
  name: GraphName;
  status: "queued" | "running" | "succeeded" | "failed";
  created_at: number;
  started_at: number | null;
  finished_at: number | null;
  error: string | null;
}

async function graphRequest<T>(path: string, init: RequestInit): Promise<T> {
  const response = await fetch(`/api/v2/graphs/${path}`, {
    credentials: "same-origin",
    ...init,
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    if (response.status === 401) redirectToLogin();
    let detail = "";
    try {
      const body = await response.json() as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // Keep the HTTP status when the response is not JSON.
    }
    throw new Error(detail || `Graph request failed (${response.status})`);
  }
  return response.json() as Promise<T>;
}

export function publishedGraph(name: GraphName, refresh: boolean, signal: AbortSignal) {
  if (mocksEnabled) return api.graph(name);
  // Explicit refresh uses the server's published-data path, never a rebuild.
  return graphRequest<GraphResponse>(`${encodeURIComponent(name)}${refresh ? "?refresh=1" : ""}`, {
    signal,
    ...(refresh ? { cache: "no-cache" as const } : {}),
  });
}

export async function graphJob(name: GraphName, signal: AbortSignal): Promise<GraphJob | null> {
  const response = await graphRequest<{ job: GraphJob | null }>(`${encodeURIComponent(name)}/job`, {
    signal,
    cache: "no-store",
  });
  return response.job;
}

export async function rebuildGraph(name: GraphName, signal: AbortSignal): Promise<GraphJob> {
  const response = await graphRequest<{ job: GraphJob }>(`${encodeURIComponent(name)}/rebuild`, {
    method: "POST",
    signal,
    cache: "no-store",
  });
  return response.job;
}
