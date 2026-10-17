import type { BrainPage } from "@/lib/api";

export interface BrainTreeNode {
  path: string;
  kind: "folder" | "page";
  title?: string;
  name?: string;
  revision: string;
  protected: boolean;
  empty?: boolean;
  children?: BrainTreeNode[];
}

export interface BrainTrashItem {
  id: string;
  path: string;
  revision: string;
  deleted_at?: string | number;
  title?: string;
}

export class BrainManagementError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(`${message} (${status})`);
    this.name = "BrainManagementError";
    this.status = status;
  }
}

// Same behaviour as redirectToLogin in lib/auth-redirect.ts. It is inlined because node --test, which runs this
// module's tests, cannot resolve the "@/" alias that the shared helper is imported through.
function sendToLogin(): void {
  if (typeof window === "undefined") return;
  const { pathname, search } = window.location;
  if (pathname === "/login" || pathname.startsWith("/login/")) return;
  window.location.replace(`/login?next=${encodeURIComponent(`${pathname}${search}`)}`);
}

async function request<T>(path: string, method = "GET", body?: object): Promise<T> {
  const response = await fetch(`/api/v2/brain${path}`, {
    method,
    credentials: "same-origin",
    cache: "no-store",
    headers: { Accept: "application/json", ...(body ? { "Content-Type": "application/json" } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  if (!response.ok) {
    if (response.status === 401) sendToLogin();
    let detail = "Brain request failed";
    try {
      const payload = await response.json() as { detail?: unknown };
      if (typeof payload.detail === "string") detail = payload.detail;
    } catch { /* Use the visible HTTP status if no JSON detail exists. */ }
    throw new BrainManagementError(response.status, detail);
  }
  return response.status === 204 ? undefined as T : response.json() as Promise<T>;
}

const encodePath = (path: string) => path.split("/").map(encodeURIComponent).join("/");

export function isProtectedBrainPath(path: string): boolean {
  const normalized = path.toLowerCase();
  return !path || ["index.md", "context.md", "agents.md", "settings.md", "docs/token-baseline.md"].includes(normalized)
    || ["rules", "agents"].includes(normalized.split("/")[0]);
}

export function newBrainPath(parent: string, name: string, kind: "page" | "folder"): string {
  const child = name.trim();
  if (!child || child.startsWith(".") || /[/\\\x00-\x1f\x7f]/.test(child)) {
    throw new Error("Enter one name, without slashes, hidden names or control characters.");
  }
  const filename = kind === "page" && !/\.md$/i.test(child) ? `${child}.md` : child;
  return parent ? `${parent}/${filename}` : filename;
}

export const brainManagement = {
  tree: () => request<BrainTreeNode>("/tree"),
  createPage: (path: string, content: string) => request<BrainPage>(`/pages/${encodePath(path)}`, "POST", { content }),
  createFolder: (path: string) => request<BrainTreeNode>(`/folders/${encodePath(path)}`, "POST"),
  deletePage: (path: string, revision: string) => request<void>(`/pages/${encodePath(path)}`, "DELETE", { expected_revision: revision }),
  deleteFolder: (path: string, revision: string) => request<void>(`/folders/${encodePath(path)}`, "DELETE", { expected_revision: revision }),
  trash: () => request<BrainTrashItem[]>("/trash"),
  restore: (id: string, revision: string) => request<BrainPage>(`/trash/${encodeURIComponent(id)}/restore`, "POST", { expected_revision: revision }),
  permanentlyDelete: (id: string, revision: string) => request<void>(`/trash/${encodeURIComponent(id)}`, "DELETE", { expected_revision: revision, confirmed: true }),
};
