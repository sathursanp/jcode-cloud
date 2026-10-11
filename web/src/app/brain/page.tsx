"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Panel } from "@/components/shell/Panel";
import { PillButton } from "@/components/shell/PillButton";
import { QuietButton } from "@/components/shell/QuietButton";
import { Reveal } from "@/components/shell/Reveal";
import { PanelHeader } from "@/components/shell/panel-header";
import { Reader } from "@/components/brain/Reader";
import { Management } from "@/components/brain/Management";
import { splitSnippet } from "@/components/brain/snippet";
import { useIsClient } from "@/lib/use-is-client";
import "@/components/brain/brain.css";
import { ApiError, api, type BrainBacklink, type BrainPage as BrainPageData, type BrainPageSummary, type BrainSearchResult } from "@/lib/api";

interface EditorProps {
  value: string;
  onChange: (value: string) => void;
  pages: { path: string }[];
  onSave: () => void;
  disabled?: boolean;
}

const Editor = dynamic<EditorProps>(() => import("@/components/brain/Editor").then((module) => module.Editor), {
  ssr: false,
  loading: () => <div className="brain-editor-loading">Loading editor…</div>,
});

const DEFAULT_PATH = "index.md";
const CONFLICT_MESSAGE = "Page changed since it was loaded. Reload before saving.";
const LEAVE_MESSAGE = "You have unsaved changes. Leave this page and discard them?";
const SAVE_IN_PROGRESS_MESSAGE = "Save in progress. Wait for it to finish before changing pages.";

type EditorMode = "preview" | "edit";
type SaveState = "idle" | "dirty" | "saving" | "saved" | "error";

export default function BrainPage() {
  const router = useRouter();
  const [selectedPath, setSelectedPath] = useState(DEFAULT_PATH);
  const [pages, setPages] = useState<BrainPageSummary[]>([]);
  const [page, setPage] = useState<BrainPageData | null>(null);
  const [backlinks, setBacklinks] = useState<BrainBacklink[]>([]);
  const [pagesLoading, setPagesLoading] = useState(true);
  const [pageLoading, setPageLoading] = useState(true);
  const [pagesError, setPagesError] = useState("");
  const [pageError, setPageError] = useState("");
  const [backlinksError, setBacklinksError] = useState("");
  const [query, setQuery] = useState("");
  const [searchResults, setSearchResults] = useState<BrainSearchResult[]>([]);
  const [searchLoading, setSearchLoading] = useState(false);
  const [searchError, setSearchError] = useState("");
  const [selectedFolder, setSelectedFolder] = useState("");
  const [indexVersion, setIndexVersion] = useState(0);
  const [managementBusy, setManagementBusy] = useState(false);
  const managementBusyRef = useRef(false);
  const [stale, setStale] = useState(false);
  const staleRef = useRef(false);
  const [mode, setMode] = useState<EditorMode>("preview");
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const [saveError, setSaveError] = useState("");
  const selectedPathRef = useRef(DEFAULT_PATH);
  const pageRef = useRef<BrainPageData | null>(null);
  const draftRef = useRef("");
  const savingRef = useRef(false);
  const mountedRef = useRef(false);
  const saveRequestRef = useRef(0);
  const currentUrlRef = useRef("");
  const routeLeaveApprovedRef = useRef<string | null>(null);
  const isClient = useIsClient();
  const [urlSynced, setUrlSynced] = useState(false);
  const [resetPath, setResetPath] = useState(DEFAULT_PATH);

  // Read the deep-link path once on the client, without a synchronous setState in an effect.
  if (isClient && !urlSynced) {
    setUrlSynced(true);
    const initial = new URL(browserUrl(), window.location.origin);
    if (initial.pathname === "/brain") setSelectedPath(initial.searchParams.get("path") || DEFAULT_PATH);
  }
  // Reset page state when the selected path changes (adjusting state during render).
  if (resetPath !== selectedPath) {
    setResetPath(selectedPath);
    setPageLoading(true);
    setPageError("");
    setBacklinksError("");
    setBacklinks([]);
    setPage(null);
    setDraft("");
    setMode("preview");
    setSaveState("idle");
    setSaveError("");
    setStale(false);
    setSelectedFolder(selectedPath.split("/").slice(0, -1).join("/"));
  }

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);
  useEffect(() => { selectedPathRef.current = selectedPath; }, [selectedPath]);
  useEffect(() => { pageRef.current = page; }, [page]);
  useEffect(() => { draftRef.current = draft; }, [draft]);

  useEffect(() => {
    currentUrlRef.current = browserUrl();
    const updateFromHistory = (event: PopStateEvent) => {
      const nextUrl = browserUrl();
      const previousUrl = currentUrlRef.current || nextUrl;
      const next = new URL(nextUrl, window.location.origin);
      if (routeLeaveApprovedRef.current === nextUrl) {
        routeLeaveApprovedRef.current = null;
        currentUrlRef.current = nextUrl;
        return;
      }
      if (next.pathname !== "/brain") {
        if (savingRef.current || managementBusyRef.current) {
          setSaveError(SAVE_IN_PROGRESS_MESSAGE);
          window.history.pushState(null, "", previousUrl);
          event.stopImmediatePropagation();
          return;
        }
        if (hasUnsavedDraft(pageRef.current, draftRef.current) && !window.confirm(LEAVE_MESSAGE)) {
          window.history.pushState(null, "", previousUrl);
          event.stopImmediatePropagation();
          return;
        }
        currentUrlRef.current = nextUrl;
        return;
      }
      const nextPath = next.searchParams.get("path") || DEFAULT_PATH;
      if (nextPath === selectedPathRef.current) {
        currentUrlRef.current = nextUrl;
        return;
      }
      if (savingRef.current || managementBusyRef.current) {
        setSaveError(SAVE_IN_PROGRESS_MESSAGE);
        window.history.pushState(null, "", previousUrl);
        event.stopImmediatePropagation();
        return;
      }
      if (hasUnsavedDraft(pageRef.current, draftRef.current) && !window.confirm(LEAVE_MESSAGE)) {
        window.history.pushState(null, "", previousUrl);
        event.stopImmediatePropagation();
        return;
      }
      currentUrlRef.current = nextUrl;
      selectedPathRef.current = nextPath;
      setSelectedPath(nextPath);
    };
    window.addEventListener("popstate", updateFromHistory, true);
    return () => window.removeEventListener("popstate", updateFromHistory, true);
  }, []);

  useEffect(() => {
    const guardSameTabNavigation = (event: MouseEvent) => {
      if (event.defaultPrevented) return;
      const anchor = sameTabInternalLink(event);
      if (!anchor) return;
      if (savingRef.current || managementBusyRef.current) {
        event.preventDefault();
        event.stopImmediatePropagation();
        setSaveError(SAVE_IN_PROGRESS_MESSAGE);
        return;
      }
      if (!hasUnsavedDraft(pageRef.current, draftRef.current)) return;
      if (window.confirm(LEAVE_MESSAGE)) {
        const destination = new URL(anchor.href, window.location.href);
        routeLeaveApprovedRef.current = `${destination.pathname}${destination.search}${destination.hash}`;
        return;
      }
      event.preventDefault();
      event.stopImmediatePropagation();
    };
    document.addEventListener("click", guardSameTabNavigation, true);
    return () => document.removeEventListener("click", guardSameTabNavigation, true);
  }, []);

  useEffect(() => {
    const beforeUnload = (event: BeforeUnloadEvent) => {
      if (routeLeaveApprovedRef.current) {
        routeLeaveApprovedRef.current = null;
        return;
      }
      if (!savingRef.current && !managementBusyRef.current && !hasUnsavedDraft(pageRef.current, draftRef.current)) return;
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", beforeUnload);
    return () => window.removeEventListener("beforeunload", beforeUnload);
  }, []);

  useEffect(() => {
    let active = true;
    api.brainPages()
      .then((result) => { if (active) setPages(sortPages(result)); })
      .catch((error: unknown) => { if (active) setPagesError(errorMessage(error, "Could not load Brain pages.")); })
      .finally(() => { if (active) setPagesLoading(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    pageRef.current = null;
    draftRef.current = "";
    staleRef.current = false;
    api.brainPage(selectedPath)
      .then((result) => {
        if (!active) return;
        setPage(result);
        pageRef.current = result;
        setDraft(result.content);
        draftRef.current = result.content;
      })
      .catch((error: unknown) => { if (active) setPageError(errorMessage(error, `Could not load ${selectedPath}.`)); })
      .finally(() => { if (active) setPageLoading(false); });
    api.brainBacklinks(selectedPath)
      .then((result) => { if (active) setBacklinks(result); })
      .catch((error: unknown) => { if (active) setBacklinksError(errorMessage(error, "Could not load backlinks.")); });
    return () => { active = false; };
  }, [selectedPath]);

  useEffect(() => {
    const normalizedQuery = query.trim();
    if (!normalizedQuery) return;
    let active = true;
    const timeout = window.setTimeout(() => {
      setSearchLoading(true);
      setSearchError("");
      api.brainSearch(normalizedQuery)
        .then((result) => { if (active) setSearchResults(result); })
        .catch((error: unknown) => { if (active) setSearchError(errorMessage(error, "Search is unavailable.")); })
        .finally(() => { if (active) setSearchLoading(false); });
    }, 220);
    return () => { active = false; window.clearTimeout(timeout); };
  }, [query]);

  const editorPages = useMemo(() => pages.map(({ path }) => ({ path })), [pages]);
  const dirty = Boolean(page && draft !== page.content);
  const navigateToPage = (path: string) => {
    if (path === selectedPathRef.current) return;
    if (savingRef.current || managementBusyRef.current) {
      setSaveError(SAVE_IN_PROGRESS_MESSAGE);
      return;
    }
    if (hasUnsavedDraft(pageRef.current, draftRef.current) && !window.confirm(LEAVE_MESSAGE)) return;
    const nextUrl = `/brain?path=${encodeURIComponent(path)}`;
    currentUrlRef.current = nextUrl;
    selectedPathRef.current = path;
    setSelectedPath(path);
    router.push(nextUrl, { scroll: false });
  };
  const startEditing = () => {
    const currentPage = pageRef.current;
    if (!currentPage) return;
    if (!hasUnsavedDraft(pageRef.current, draftRef.current)) {
      setDraft(currentPage.content);
      draftRef.current = currentPage.content;
      setSaveState("idle");
    }
    setMode("edit");
  };
  const cancelEditing = () => {
    if (savingRef.current || managementBusyRef.current) return;
    if (hasUnsavedDraft(pageRef.current, draftRef.current) && !window.confirm("Discard your unsaved changes?")) return;
    const nextDraft = pageRef.current?.content ?? "";
    setDraft(nextDraft);
    draftRef.current = nextDraft;
    setSaveError("");
    setSaveState("idle");
    setMode("preview");
  };
  const handleDraftChange = (value: string) => {
    draftRef.current = value;
    setDraft(value);
    if (!staleRef.current) setSaveError("");
    setSaveState(value === pageRef.current?.content ? "idle" : "dirty");
  };
  const savePage = async () => {
    const currentPage = pageRef.current;
    if (!currentPage || savingRef.current || managementBusyRef.current || staleRef.current) return;
    const pathAtSave = selectedPathRef.current;
    const contentAtSave = draftRef.current;
    const requestId = saveRequestRef.current + 1;
    saveRequestRef.current = requestId;
    savingRef.current = true;
    setSaving(true);
    setSaveState("saving");
    setSaveError("");
    try {
      const savedPage = await api.brainPutPage(pathAtSave, contentAtSave, currentPage.revision);
      if (!mountedRef.current || requestId !== saveRequestRef.current || selectedPathRef.current !== pathAtSave) return;
      pageRef.current = savedPage;
      setPage(savedPage);
      setDraft(savedPage.content);
      draftRef.current = savedPage.content;
      setMode("preview");
      setSaveState("saved");
      setSaveError("");
      setIndexVersion((current) => current + 1);
      void api.brainPages().then((nextPages) => {
        if (mountedRef.current) setPages(sortPages(nextPages));
      }).catch(() => undefined);
    } catch (error: unknown) {
      if (!mountedRef.current || requestId !== saveRequestRef.current || selectedPathRef.current !== pathAtSave) return;
      const conflict = error instanceof ApiError && error.status === 409;
      if (conflict) { staleRef.current = true; setStale(true); }
      setSaveError(conflict
        ? `${error.message || CONFLICT_MESSAGE} Your draft is still here. Copy it before reloading.`
        : errorMessage(error, "Could not save this page."));
      setSaveState("error");
      setMode("edit");
    } finally {
      if (requestId === saveRequestRef.current) {
        savingRef.current = false;
        setSaving(false);
      }
    }
  };

  const refreshIndex = () => {
    setPagesError("");
    void api.brainPages().then((nextPages) => {
      if (mountedRef.current) setPages(sortPages(nextPages));
    }).catch((error: unknown) => {
      if (mountedRef.current) setPagesError(errorMessage(error, "Could not refresh Brain pages."));
    });
  };
  const copyDraft = async () => {
    try { await navigator.clipboard.writeText(draftRef.current); }
    catch { setSaveError("Could not copy your draft. Select and copy the editor content before reloading."); }
  };
  const reloadPage = async () => {
    if (savingRef.current || managementBusyRef.current) return;
    if (hasUnsavedDraft(pageRef.current, draftRef.current) && !window.confirm("Reload the latest page and discard this draft? Copy your draft first if you want to keep it.")) return;
    savingRef.current = true;
    setSaving(true);
    const path = selectedPathRef.current;
    try {
      const latest = await api.brainPage(path);
      if (!mountedRef.current || selectedPathRef.current !== path) return;
      pageRef.current = latest;
      draftRef.current = latest.content;
      setPage(latest);
      setDraft(latest.content);
      staleRef.current = false;
      setStale(false);
      setSaveError("");
      setSaveState("idle");
      setIndexVersion((current) => current + 1);
    } catch (error: unknown) {
      if (mountedRef.current) setSaveError(errorMessage(error, "Could not reload. Your draft is still here."));
    } finally {
      savingRef.current = false;
      if (mountedRef.current) setSaving(false);
    }
  };

  const statusLabel = saving ? "Saving…" : saveState === "error" ? "Save failed" : dirty ? "Unsaved changes" : saveState === "saved" ? "Saved" : "";

  return (
    <div className="brain-page">
      <PanelHeader title="Brain" eyebrow="Knowledge" description="Browse system notes, follow links, and keep context in view." />
      <Reveal className="brain-search-reveal">
        <Panel className="brain-search" aria-label="Search Brain pages">
          <label className="brain-search-label" htmlFor="brain-search-input">Search pages</label>
          <input id="brain-search-input" className="brain-search-input" type="search" value={query} onChange={(event) => {
            const next = event.target.value;
            setQuery(next);
            if (next.trim()) return;
            setSearchResults([]);
            setSearchError("");
            setSearchLoading(false);
          }} placeholder="Find a page or phrase…" />
          {query.trim() ? (
            <div className="brain-search-results" aria-live="polite">
              {searchLoading ? <p className="brain-muted">Searching…</p> : null}
              {searchError ? <p className="brain-error">{searchError}</p> : null}
              {!searchLoading && !searchError && !searchResults.length ? <p className="brain-muted">No pages match this search.</p> : null}
              {searchResults.map((result) => (
                <button className="brain-search-result" key={result.path} type="button" disabled={saving || managementBusy} onClick={() => navigateToPage(result.path)}>
                  <strong>{result.path}</strong><span>{splitSnippet(result.snippet).map((part, index) => (part.hit ? <mark key={index}>{part.text}</mark> : part.text))}</span>
                </button>
              ))}
            </div>
          ) : null}
        </Panel>
      </Reveal>

      <div className="brain-layout">
        <Reveal className="brain-layout__reveal" delay={80}>
          <Panel className="brain-tree-panel" aria-label="Brain page tree">
            <div className="brain-panel-heading"><div><p className="brain-eyebrow">Index</p><h2>Pages</h2></div><span className="brain-count">{pages.length}</span></div>
            {pagesLoading ? <p className="brain-muted">Loading pages…</p> : null}
            {pagesError ? <p className="brain-error">{pagesError}</p> : null}
            <Management selectedPath={selectedPath} selectedRevision={page?.revision} folderPath={selectedFolder} onSelectFolder={setSelectedFolder} onSelectPage={navigateToPage} onChanged={refreshIndex} onBusyChange={(busy) => { managementBusyRef.current = busy; setManagementBusy(busy); }} disabled={saving || pageLoading} dirty={dirty} refreshToken={indexVersion} />
          </Panel>
        </Reveal>

        <Reveal className="brain-layout__reveal" delay={160}>
          <Panel className="brain-reader-panel">
            {pageLoading ? <p className="brain-muted">Loading {selectedPath}…</p> : null}
            {pageError ? <div className="brain-empty"><p className="brain-error">{pageError}</p><p className="brain-muted">Choose another page from the tree or search above.</p></div> : null}
            {page ? <>
              <header className="brain-reader-header">
                <div className="brain-reader-copy">
                  <nav className="brain-breadcrumbs" aria-label="Page location">
                    <button type="button" disabled={saving || managementBusy} onClick={() => setSelectedFolder("")}>Root</button>
                    {page.path.split("/").slice(0, -1).map((part, index, parts) => <span key={parts.slice(0, index + 1).join("/")}><span aria-hidden="true"> / </span><button type="button" disabled={saving || managementBusy} onClick={() => setSelectedFolder(parts.slice(0, index + 1).join("/"))}>{part}</button></span>)}
                    <span aria-current="page"> / {page.path.split("/").at(-1)}</span>
                  </nav>
                  <h2>{page.title || pageTitle(page.path)}</h2>
                  {page.tags.length ? <div className="brain-page-tags" aria-label="Page tags">{page.tags.map((tag) => <span className="brain-tag-chip" key={tag}>#{tag.replace(/^#/, "")}</span>)}</div> : null}
                </div>
                <div className="brain-reader-controls">
                  <div className="brain-mode-toggle" role="group" aria-label="Page view">
                    <button className={mode === "preview" ? "active" : ""} type="button" aria-pressed={mode === "preview"} disabled={saving || managementBusy} onClick={() => setMode("preview")}>Preview</button>
                    <button className={mode === "edit" ? "active" : ""} type="button" aria-pressed={mode === "edit"} disabled={saving || managementBusy} onClick={startEditing}>Edit</button>
                  </div>
                  {statusLabel ? <span className={`brain-save-status brain-save-status-${saveState}`} aria-live="polite">{statusLabel}</span> : null}
                </div>
              </header>
              {mode === "edit" ? <div className="brain-editor-wrap">
                <Editor value={draft} onChange={handleDraftChange} pages={editorPages} onSave={() => void savePage()} disabled={saving || managementBusy} />
                {saveError ? <p className="brain-error" role="alert">{saveError}</p> : null}
                {stale ? <div className="brain-management-toolbar">
                  <QuietButton disabled={saving || managementBusy} onClick={() => void copyDraft()}>Copy draft</QuietButton>
                  <QuietButton disabled={saving || managementBusy} onClick={() => void reloadPage()}>Reload latest page</QuietButton>
                </div> : null}
                <div className="brain-editor-actions">
                  <QuietButton type="button" onClick={cancelEditing} disabled={saving || managementBusy}>Cancel</QuietButton>
                  <PillButton type="button" onClick={() => void savePage()} disabled={saving || managementBusy || !dirty || stale}>{saving ? "Saving…" : "Save changes"}</PillButton>
                </div>
              </div> : <>
                {dirty && saveError ? <p className="brain-error brain-draft-warning" role="alert">{saveError}</p> : null}
                {dirty && !saveError ? <p className="brain-muted brain-draft-warning">Unsaved draft preview. Return to Edit to save or Cancel to discard.</p> : null}
                <Reader content={dirty ? draft : page.content} path={page.path} />
              </>}
            </> : null}
          </Panel>
        </Reveal>

        <Reveal className="brain-layout__reveal" delay={240}>
          <Panel className="brain-backlinks-panel" aria-label="Backlinks">
            <div className="brain-panel-heading"><div><p className="brain-eyebrow">Connections</p><h2>Backlinks</h2></div><span className="brain-count">{backlinks.length}</span></div>
            {backlinksError ? <p className="brain-error">{backlinksError}</p> : null}
            {!backlinksError && !backlinks.length ? <p className="brain-muted">No pages link here yet.</p> : null}
            <div className="brain-backlinks">{backlinks.map((backlink) => (
              <button className="brain-backlink" key={backlink.path} type="button" disabled={saving || managementBusy} onClick={() => navigateToPage(backlink.path)}>
                <strong>{backlink.path}</strong><span>{backlink.snippet}</span>
              </button>
            ))}</div>
          </Panel>
        </Reveal>
      </div>
    </div>
  );
}

function sortPages(pages: BrainPageSummary[]): BrainPageSummary[] {
  return [...pages].sort((left, right) => left.path.localeCompare(right.path));
}

function pageTitle(path: string): string {
  return path.split("/").at(-1)?.replace(/\.md$/i, "") || path;
}

function hasUnsavedDraft(page: BrainPageData | null, draft: string): boolean {
  return Boolean(page && draft !== page.content);
}

function browserUrl(): string {
  return `${window.location.pathname}${window.location.search}${window.location.hash}`;
}

function sameTabInternalLink(event: MouseEvent): HTMLAnchorElement | null {
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return null;
  const target = event.target;
  if (!(target instanceof Element)) return null;
  const anchor = target.closest("a[href]");
  if (!(anchor instanceof HTMLAnchorElement) || (anchor.target && anchor.target !== "_self") || anchor.hasAttribute("download")) return null;
  const destination = new URL(anchor.href, window.location.href);
  const current = new URL(window.location.href);
  if (destination.origin !== current.origin) return null;
  if (destination.pathname === current.pathname && destination.search === current.search) return null;
  if (destination.pathname === "/brain" && current.pathname === "/brain") {
    const destinationPath = destination.searchParams.get("path") || DEFAULT_PATH;
    const currentPath = current.searchParams.get("path") || DEFAULT_PATH;
    if (destinationPath === currentPath) return null;
  }
  return anchor;
}

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}
