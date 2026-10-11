"use client";

import { useEffect, useRef, useState } from "react";
import { PillButton } from "@/components/shell/PillButton";
import { QuietButton } from "@/components/shell/QuietButton";
import { brainManagement, isProtectedBrainPath, newBrainPath, type BrainTrashItem, type BrainTreeNode } from "./management-client";

interface ManagementProps {
  selectedPath: string;
  selectedRevision?: string;
  folderPath: string;
  onSelectFolder: (path: string) => void;
  onSelectPage: (path: string) => void;
  onChanged: () => void;
  onBusyChange: (busy: boolean) => void;
  disabled: boolean;
  dirty: boolean;
  refreshToken: number;
}

export function Management({ selectedPath, selectedRevision, folderPath, onSelectFolder, onSelectPage, onChanged, onBusyChange, disabled, dirty, refreshToken }: ManagementProps) {
  const [tree, setTree] = useState<BrainTreeNode | null>(null);
  const [trash, setTrash] = useState<BrainTrashItem[]>([]);
  const [showTrash, setShowTrash] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [collapsed, setCollapsed] = useState<Record<string, boolean>>({});
  const [creation, setCreation] = useState<"page" | "folder" | null>(null);
  const [name, setName] = useState("");
  const busyRef = useRef(false);
  const locked = busy || disabled;
  const mutationDisabled = locked || dirty;
  const loadKey = `${showTrash}|${refresh}|${refreshToken}`;
  const [loadedKey, setLoadedKey] = useState(loadKey);
  // Restart the loading state whenever the list to load changes (adjusting state during render).
  if (loadedKey !== loadKey) {
    setLoadedKey(loadKey);
    setLoading(true);
    setError("");
  }

  useEffect(() => {
    let active = true;
    const load = showTrash ? brainManagement.trash().then((items) => { if (active) setTrash(items); })
      : brainManagement.tree().then((root) => { if (active) setTree(root); });
    load.catch((reason: unknown) => { if (active) setError(message(reason)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [showTrash, refresh, refreshToken]);

  const runMutation = async (action: () => Promise<string | undefined>, success: string) => {
    if (busyRef.current || disabled || dirty) return;
    busyRef.current = true;
    setBusy(true);
    onBusyChange(true);
    setError("");
    setNotice("");
    let nextPage: string | undefined;
    try {
      nextPage = await action();
      setNotice(success);
      setRefresh((current) => current + 1);
      onChanged();
    } catch (reason: unknown) {
      setError(message(reason));
    } finally {
      busyRef.current = false;
      setBusy(false);
      onBusyChange(false);
    }
    if (nextPage) onSelectPage(nextPage);
  };

  const create = () => {
    if (!creation) return;
    let path: string;
    try { path = newBrainPath(folderPath, name, creation); }
    catch (reason: unknown) { setError(message(reason)); return; }
    const kind = creation;
    void runMutation(async () => {
      if (kind === "page") await brainManagement.createPage(path, "");
      else await brainManagement.createFolder(path);
      setCreation(null);
      setName("");
      if (kind === "folder") {
        onSelectFolder(path);
        setCollapsed((current) => ({ ...current, [folderPath]: false, [path]: false }));
      }
      return kind === "page" ? path : undefined;
    }, kind === "page" ? "Page created. Open Edit to write it." : "Empty folder created.");
  };

  const deleteNode = (node: BrainTreeNode) => {
    if (mutationDisabled || node.protected || isProtectedBrainPath(node.path)) return;
    const isFolder = node.kind === "folder";
    if (!window.confirm(isFolder ? `Delete the empty folder “${node.path}”?` : `Move “${node.path}” to Trash? You can restore it later.`)) return;
    void runMutation(async () => {
      if (isFolder) {
        await brainManagement.deleteFolder(node.path, node.revision);
        if (folderPath === node.path) onSelectFolder(node.path.split("/").slice(0, -1).join("/"));
      } else {
        await brainManagement.deletePage(node.path, node.path === selectedPath && selectedRevision ? selectedRevision : node.revision);
      }
      return !isFolder && node.path === selectedPath ? "index.md" : undefined;
    }, isFolder ? "Empty folder deleted." : "Page moved to Trash.");
  };

  const renderNodes = (nodes: BrainTreeNode[]) => <ul className="brain-tree-list">{nodes.map((node) => {
    const folder = node.kind === "folder";
    const isCollapsed = collapsed[node.path] ?? false;
    const protectedPath = node.protected || isProtectedBrainPath(node.path);
    const canDelete = !protectedPath && (!folder || (node.empty === true && !node.children?.length));
    return <li className="brain-tree-node" key={node.path}>
      <div className="brain-tree-row">
        {folder ? <button type="button" className="brain-tree-expand" aria-label={`${isCollapsed ? "Expand" : "Collapse"} ${node.path}`} aria-expanded={!isCollapsed} disabled={locked} onClick={() => setCollapsed((current) => ({ ...current, [node.path]: !isCollapsed }))}>{isCollapsed ? "＋" : "−"}</button> : null}
        <button type="button" className={`brain-page-link ${folder ? "brain-folder-link" : ""} ${(folder ? folderPath === node.path : selectedPath === node.path) ? "active" : ""}`} disabled={locked} title={node.path} aria-current={!folder && selectedPath === node.path ? "page" : undefined} onClick={() => folder ? onSelectFolder(node.path) : onSelectPage(node.path)}>
          <strong>{node.name || node.path.split("/").at(-1)}</strong>
          {folder && node.empty ? <span>Empty folder</span> : null}
        </button>
        {canDelete ? <button type="button" className="brain-tree-delete" disabled={mutationDisabled || !node.revision} aria-label={folder ? `Delete empty folder ${node.path}` : `Move ${node.path} to Trash`} title={folder ? "Delete empty folder" : "Move to Trash"} onClick={() => deleteNode(node)}>×</button> : null}
      </div>
      {folder && !isCollapsed ? renderNodes(node.children ?? []) : null}
    </li>;
  })}</ul>;

  const folders = folderPath.split("/").filter(Boolean);
  return <>
    <div className="brain-management-toolbar">
      <QuietButton onClick={() => { setShowTrash((current) => !current); setCreation(null); setNotice(""); }} disabled={locked} aria-pressed={showTrash}>{showTrash ? "Back to pages" : "Trash"}</QuietButton>
      <QuietButton onClick={() => setRefresh((current) => current + 1)} disabled={locked || loading}>Refresh</QuietButton>
    </div>
    {error ? <p className="brain-error brain-management-notice" role="alert">{error} Refresh to reload current revisions before retrying.</p> : null}
    {notice ? <p className="brain-muted brain-management-notice" role="status">{notice}</p> : null}
    {dirty ? <p className="brain-muted brain-management-notice">Save or discard your draft before managing pages and folders.</p> : null}
    {loading ? <p className="brain-muted" role="status">{showTrash ? "Loading Trash…" : "Loading folders…"}</p> : null}
    {showTrash ? <section className="brain-trash" aria-label="Trash">
      <h3>Trash</h3><p className="brain-muted">Deleted pages stay here until you restore or permanently delete them. Nothing is purged automatically.</p>
      {!loading && !trash.length && !error ? <p className="brain-muted">Trash is empty.</p> : null}
      {trash.map((item) => <div className="brain-trash-item" key={item.id}>
        <strong>{item.path}</strong>
        <div className="brain-management-toolbar">
          <QuietButton disabled={mutationDisabled} onClick={() => void runMutation(async () => { await brainManagement.restore(item.id, item.revision); return undefined; }, `Restored ${item.path}.`)}>Restore</QuietButton>
          {!isProtectedBrainPath(item.path) ? <QuietButton className="brain-danger-button" disabled={mutationDisabled} onClick={() => {
            if (!window.confirm(`PERMANENTLY delete “${item.path}”? This cannot be undone. Restore it instead if you want to keep it.`)) return;
            void runMutation(async () => { await brainManagement.permanentlyDelete(item.id, item.revision); return undefined; }, `Permanently deleted ${item.path}.`);
          }}>Delete permanently</QuietButton> : null}
        </div>
      </div>)}
    </section> : <>
      <nav className="brain-breadcrumbs" aria-label="Selected folder">
        <button type="button" disabled={locked} onClick={() => onSelectFolder("")}>Root</button>
        {folders.map((part, index) => <span key={folders.slice(0, index + 1).join("/")}><span aria-hidden="true"> / </span><button type="button" disabled={locked} onClick={() => onSelectFolder(folders.slice(0, index + 1).join("/"))}>{part}</button></span>)}
      </nav>
      <div className="brain-management-toolbar">
        <QuietButton disabled={mutationDisabled || loading || !tree} onClick={() => { setCreation("page"); setName(""); }}>New page</QuietButton>
        <QuietButton disabled={mutationDisabled || loading || !tree} onClick={() => { setCreation("folder"); setName(""); }}>New folder</QuietButton>
      </div>
      {creation ? <form className="brain-create-form" onSubmit={(event) => { event.preventDefault(); create(); }}>
        <label htmlFor="brain-new-name">{creation === "page" ? "Markdown page name" : "Folder name"}</label>
        <input id="brain-new-name" autoFocus value={name} onChange={(event) => setName(event.target.value)} disabled={mutationDisabled} placeholder={creation === "page" ? "New note.md" : "New folder"} required />
        <p className="brain-muted">Create in {folderPath || "Root"}. {creation === "page" ? "Adds .md if needed. Existing pages are never overwritten." : "The folder starts empty."}</p>
        <div className="brain-management-toolbar"><PillButton type="submit" disabled={mutationDisabled || !name.trim()}>Create</PillButton><QuietButton disabled={locked} onClick={() => setCreation(null)}>Cancel</QuietButton></div>
      </form> : null}
      <nav className="brain-tree" aria-label="Nested Brain folders and pages">{tree ? renderNodes(tree.children ?? []) : null}</nav>
      {!loading && tree && !tree.children?.length ? <p className="brain-muted">No folders or pages yet.</p> : null}
    </>}
  </>;
}

function message(reason: unknown): string {
  return reason instanceof Error ? reason.message : "Brain management request failed.";
}
