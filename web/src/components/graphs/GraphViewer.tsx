"use client";

import dynamic from "next/dynamic";
import { useMemo, useState, type CSSProperties } from "react";
import { useIsClient } from "@/lib/use-is-client";
import { useResolvedTheme } from "@/lib/use-resolved-theme";
import { Panel } from "@/components/shell/Panel";
import { SkeletonLine } from "@/components/shell/SkeletonLine";
import { mocksEnabled, nodeCommunity, type GraphLink, type GraphName, type GraphResponse } from "@/lib/api";
import { useGraphData, useGraphRebuild } from "./use-graph-data";
import "./graphs.css";

const GraphCanvas = dynamic(() => import("./GraphCanvas").then((module) => module.GraphCanvas), {
  ssr: false,
  loading: () => <div className="graph-loading" role="status">Preparing interactive canvas…</div>,
});

const GRAPH_NAMES: GraphName[] = ["jcode", "jcode-cloud", "telemetry", "clipton", "clearbooks"];
const TOP_COMMUNITIES = "__top-communities__";
const EVERYTHING = "__everything__";
const COMMUNITY_TOKENS = ["--accent", "--grad-magenta", "--grad-violet", "--grad-orange", "--grad-coral"] as const;
const MAX_TOP_COMMUNITY_NODES = 1200;
const MAX_EVERYTHING_NODES = 1500;
type CommunityFilter = typeof TOP_COMMUNITIES | typeof EVERYTHING | string;
type GraphCommunity = { name: string; count: number; color: string };
type GraphColors = { communities: string[]; quiet: string; link: string };

function endpointId(endpoint: GraphLink["source"] | { id: string | number }): string {
  return String(typeof endpoint === "object" && endpoint !== null ? endpoint.id : endpoint);
}

function normalizeGraph(data: GraphResponse): GraphResponse {
  const nodeIds = new Set(data.nodes.map((node) => String(node.id)));
  const links = data.links.filter((link) => {
    const source = endpointId(link.source);
    const target = endpointId(link.target);
    return source !== target && nodeIds.has(source) && nodeIds.has(target);
  });
  const degrees = new Map<string, number>();
  links.forEach((link) => {
    const source = endpointId(link.source);
    const target = endpointId(link.target);
    degrees.set(source, (degrees.get(source) ?? 0) + 1);
    degrees.set(target, (degrees.get(target) ?? 0) + 1);
  });
  return {
    ...data,
    nodes: data.nodes.map((node) => ({
      ...node,
      degree: typeof node.degree === "number" ? node.degree : degrees.get(String(node.id)) ?? 0,
      file: node.file || (typeof node.source_file === "string" ? node.source_file : undefined),
      community: nodeCommunity(node),
    })),
    links,
  };
}

function filterGraph(data: GraphResponse, communities: GraphCommunity[], filter: CommunityFilter): GraphResponse {
  if (filter === EVERYTHING) {
    const trimmed = data.nodes.length > MAX_EVERYTHING_NODES;
    let nodes = trimmed ? [...data.nodes].sort((a, b) => (b.degree ?? 0) - (a.degree ?? 0)).slice(0, MAX_EVERYTHING_NODES) : data.nodes;
    let nodeIds = new Set(nodes.map((node) => String(node.id)));
    let links = data.links.filter((link) => nodeIds.has(endpointId(link.source)) && nodeIds.has(endpointId(link.target)));
    if (nodes.length > 200) {
      const linkedIds = new Set(links.flatMap((link) => [endpointId(link.source), endpointId(link.target)]));
      nodes = nodes.filter((node) => linkedIds.has(String(node.id)));
      nodeIds = new Set(nodes.map((node) => String(node.id)));
      links = links.filter((link) => nodeIds.has(endpointId(link.source)) && nodeIds.has(endpointId(link.target)));
    }
    return { ...data, nodes, links, trimmed: Boolean(data.trimmed || trimmed) };
  }

  const topNames = new Set(communities.map((community) => community.name));
  if (filter === TOP_COMMUNITIES) {
    const candidates = data.nodes.filter((node) => topNames.has(nodeCommunity(node)));
    const trimmed = candidates.length > MAX_TOP_COMMUNITY_NODES;
    const candidateIds = new Set(candidates.map((node) => String(node.id)));
    const candidateLinks = data.links.filter((link) => candidateIds.has(endpointId(link.source)) && candidateIds.has(endpointId(link.target)));
    const connectedIds = new Set(candidateLinks.flatMap((link) => [endpointId(link.source), endpointId(link.target)]));
    let nodes = trimmed ? candidates.filter((node) => connectedIds.has(String(node.id))).sort((a, b) => (b.degree ?? 0) - (a.degree ?? 0)).slice(0, MAX_TOP_COMMUNITY_NODES) : candidates;
    let nodeIds = new Set(nodes.map((node) => String(node.id)));
    let links = candidateLinks.filter((link) => nodeIds.has(endpointId(link.source)) && nodeIds.has(endpointId(link.target)));
    if (trimmed) {
      const linkedIds = new Set(links.flatMap((link) => [endpointId(link.source), endpointId(link.target)]));
      nodes = nodes.filter((node) => linkedIds.has(String(node.id)));
      nodeIds = new Set(nodes.map((node) => String(node.id)));
      links = links.filter((link) => nodeIds.has(endpointId(link.source)) && nodeIds.has(endpointId(link.target)));
    }
    return { ...data, nodes, links, trimmed: Boolean(data.trimmed || trimmed) };
  }

  const selectedIds = new Set(data.nodes.filter((node) => nodeCommunity(node) === filter).map((node) => String(node.id)));
  const links = data.links.filter((link) => selectedIds.has(endpointId(link.source)) || selectedIds.has(endpointId(link.target)));
  const visibleIds = new Set(selectedIds);
  links.forEach((link) => {
    visibleIds.add(endpointId(link.source));
    visibleIds.add(endpointId(link.target));
  });
  return {
    ...data,
    nodes: data.nodes.filter((node) => visibleIds.has(String(node.id))),
    links: data.links.filter((link) => visibleIds.has(endpointId(link.source)) && visibleIds.has(endpointId(link.target))),
  };
}

function GraphRebuild({ name, onSucceeded }: { name: GraphName; onSucceeded: () => void }) {
  const { job, error, pollError, isStarting, isRebuilding, rebuild } = useGraphRebuild(name, onSucceeded);
  const status = isStarting ? "Starting rebuild…"
    : job?.status === "queued" ? "Rebuild queued. The published graph remains available."
    : job?.status === "running" ? "Rebuild running. You can keep exploring."
    : job?.status === "succeeded" ? "Rebuild succeeded. Published graph refresh requested."
    : job?.status === "failed" ? `Rebuild failed: ${job.error || "Last published graph kept."}`
    : mocksEnabled ? "Rebuild unavailable in preview."
    : "Rebuild updates only this project. Refresh pulls its published graph.";

  return <>
    <button className="graph-action graph-action--rebuild" type="button" onClick={() => { void rebuild(); }} disabled={isRebuilding || mocksEnabled} aria-label={`Rebuild ${name} graph`} aria-describedby="graph-rebuild-status">
      {isRebuilding ? "Rebuilding…" : "Rebuild"}
    </button>
    <p id="graph-rebuild-status" className="graph-rebuild-status" role="status" aria-live="polite" aria-atomic="true" data-state={error || job?.status === "failed" ? "failed" : job?.status}>
      <span>{name}: {status}</span>
      {error ? <span>Unable to start rebuild: {error}</span> : null}
      {pollError ? <span>Unable to check rebuild status: {pollError}. Retrying…</span> : null}
    </p>
  </>;
}

export function GraphViewer() {
  const [name, setName] = useState<GraphName>("jcode");
  const [query, setQuery] = useState("");
  const [communityFilter, setCommunityFilter] = useState<CommunityFilter>(TOP_COMMUNITIES);
  const isClient = useIsClient();
  const theme = useResolvedTheme();
  // Theme tokens are read on the client after hydration (no DOM access during SSR), and again when the theme changes.
  const colors = useMemo<GraphColors>(() => {
    if (!isClient || !theme) return { communities: [], quiet: "", link: "" };
    const style = getComputedStyle(document.documentElement);
    return {
      communities: COMMUNITY_TOKENS.map((token) => style.getPropertyValue(token).trim()),
      quiet: style.getPropertyValue("--hairline").trim(),
      link: style.getPropertyValue("--ink-faint").trim(),
    };
  }, [isClient, theme]);
  const { data, error, isLoading, reload } = useGraphData(name);

  const normalizedData = useMemo(() => data ? normalizeGraph(data) : null, [data]);
  const communities = useMemo(() => {
    if (!normalizedData) return [];
    const counts = new Map<string, number>();
    normalizedData.nodes.forEach((node) => counts.set(nodeCommunity(node), (counts.get(nodeCommunity(node)) ?? 0) + 1));
    return [...counts.entries()].sort(([, left], [, right]) => right - left).slice(0, 12)
      .map(([community, count], index) => ({ name: community, count, color: colors.communities[index % Math.max(1, colors.communities.length)] || "var(--accent)" }));
  }, [colors.communities, normalizedData]);
  const visibleData = useMemo(() => normalizedData ? filterGraph(normalizedData, communities, communityFilter) : null, [communityFilter, communities, normalizedData]);

  // Drop a community filter that no longer exists (adjusting state during render).
  if (communityFilter !== TOP_COMMUNITIES && communityFilter !== EVERYTHING && !communities.some((community) => community.name === communityFilter)) {
    setCommunityFilter(TOP_COMMUNITIES);
  }

  const selectCommunity = (community: string) => {
    setCommunityFilter((current) => current === community ? TOP_COMMUNITIES : community);
  };

  return (
    <Panel className="graph-panel" aria-label="Interactive graph explorer">
      <div className="graph-panel-heading">
        <div><p className="graph-eyebrow">Interactive canvas</p><h2>Graph explorer</h2></div>
        <p>Drag nodes · scroll to zoom · click to focus</p>
      </div>
      <div className="graph-toolbar">
        <label><span className="sr-only">Choose graph</span><select value={name} onChange={(event) => { setName(event.target.value as GraphName); setCommunityFilter(TOP_COMMUNITIES); }}>
          {GRAPH_NAMES.map((graphName) => <option key={graphName} value={graphName}>{graphName}</option>)}
        </select></label>
        <label><span className="sr-only">Filter by community</span><select aria-label="Filter by community" value={communityFilter} onChange={(event) => setCommunityFilter(event.target.value)}>
          <option value={TOP_COMMUNITIES}>All · top 12</option>
          {communities.map((community) => <option key={community.name} value={community.name}>{community.name}</option>)}
          <option value={EVERYTHING}>Everything</option>
        </select></label>
        <label className="graph-search"><span className="sr-only">Highlight a symbol</span><input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Highlight a symbol…" /></label>
        {normalizedData && visibleData ? <span className="graph-stats">Showing {visibleData.nodes.length} of {normalizedData.nodes.length} nodes · {visibleData.links.length} links</span> : null}
        <button className="graph-action" type="button" onClick={reload} disabled={isLoading} aria-label={`Refresh ${name} graph`}>
          {isLoading ? "Refreshing…" : "Refresh"}
        </button>
        <GraphRebuild key={name} name={name} onSucceeded={reload} />
      </div>
      <span className="sr-only" role="status" aria-live="polite">{isLoading ? `Loading published graph for ${name}` : error ? "" : `Published graph loaded for ${name}`}</span>
      {isLoading && !data ? <div className="graph-loading-lines" role="status" aria-label="Loading graph"><SkeletonLine width="82%" /><SkeletonLine width="66%" /><SkeletonLine width="75%" /></div> : null}
      {error ? <p className="graph-error" role="alert">Graph error: {error}</p> : null}
      {data ? <>
        {visibleData?.nodes.length === 0 ? <div className="graph-empty" role="status"><strong>No nodes to display.</strong><span>Choose another graph or community.</span></div> : (
          <GraphCanvas data={visibleData ?? normalizedData ?? data} query={query} communities={communities} colors={colors} />
        )}
        {communities.length ? <div className="graph-legend" aria-label="Graph communities">{communities.map((community) => (
          <button key={community.name} type="button" aria-pressed={communityFilter === community.name} aria-label={`Focus ${community.name} community`} className={communityFilter === community.name ? "active" : undefined} style={{ "--legend-color": community.color } as CSSProperties} onClick={() => selectCommunity(community.name)}>
            <i aria-hidden="true" />{community.name}<span>{community.count}</span>
          </button>
        ))}</div> : null}
        <p className="graph-note">{visibleData?.trimmed ? "Showing the highest-degree subgraph." : "Full graph shown."}{data.built_at_commit ? ` Built at ${data.built_at_commit}.` : ""}</p>
      </> : null}
    </Panel>
  );
}
