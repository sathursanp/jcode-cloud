"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useState } from "react";
import type { GraphLink, GraphName, GraphResponse } from "@/lib/api";
import { nodeCommunity } from "@/lib/api";
import { Panel, PanelError, PanelSkeleton } from "@/components/dashboard/panel";
import { graphCommunities, type GraphCommunity } from "./GraphCanvas";
import { useGraphData } from "./use-graph-data";
import "./graphs.css";

const GraphCanvas = dynamic(() => import("./GraphCanvas").then((module) => module.GraphCanvas), { ssr: false });
const graphNames: GraphName[] = ["jcode", "jcode-cloud", "telemetry", "clipton", "clearbooks"];
const TOP_COMMUNITIES = "__top-communities__";
const EVERYTHING = "__everything__";
const MAX_TOP_COMMUNITY_NODES = 1200;
const MAX_EVERYTHING_NODES = 1500;
type CommunityFilter = typeof TOP_COMMUNITIES | typeof EVERYTHING | string;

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
  const nodes = data.nodes.map((node) => ({
    ...node,
    degree: typeof node.degree === "number" ? node.degree : degrees.get(String(node.id)) ?? 0,
    file: node.file || (typeof node.source_file === "string" ? node.source_file : undefined),
    community: nodeCommunity(node),
  }));
  return { ...data, nodes, links };
}

function filterGraph(data: GraphResponse, communities: GraphCommunity[], filter: CommunityFilter): GraphResponse {
  if (filter === EVERYTHING) {
    const trimmed = data.nodes.length > MAX_EVERYTHING_NODES;
    let nodes = trimmed
      ? [...data.nodes].sort((a, b) => (b.degree ?? 0) - (a.degree ?? 0)).slice(0, MAX_EVERYTHING_NODES)
      : data.nodes;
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
    let nodes = trimmed
      ? candidates
          .filter((node) => connectedIds.has(String(node.id)))
          .sort((a, b) => (b.degree ?? 0) - (a.degree ?? 0))
          .slice(0, MAX_TOP_COMMUNITY_NODES)
      : candidates;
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

export function GraphViewer() {
  const [name, setName] = useState<GraphName>("jcode");
  const [query, setQuery] = useState("");
  const [communityFilter, setCommunityFilter] = useState<CommunityFilter>(TOP_COMMUNITIES);
  const { data, error, isLoading } = useGraphData(name);
  const normalizedData = useMemo(() => (data ? normalizeGraph(data) : null), [data]);
  const communities = useMemo(() => (normalizedData ? graphCommunities(normalizedData) : []), [normalizedData]);
  const visibleData = useMemo(() => (normalizedData ? filterGraph(normalizedData, communities, communityFilter) : null), [communityFilter, communities, normalizedData]);

  useEffect(() => {
    setCommunityFilter(TOP_COMMUNITIES);
  }, [name]);

  useEffect(() => {
    if (communityFilter !== TOP_COMMUNITIES && communityFilter !== EVERYTHING && !communities.some((community) => community.name === communityFilter)) {
      setCommunityFilter(TOP_COMMUNITIES);
    }
  }, [communities, communityFilter]);

  const selectCommunity = (community: string) => {
    setCommunityFilter((current) => current === community ? TOP_COMMUNITIES : community);
  };

  return (
    <div className="graphs-page">
      <section className="page-hero" aria-labelledby="graphs-title">
        <p className="hero-kicker">graphify / topology</p>
        <h1 id="graphs-title">Explore the structure behind the code.</h1>
        <p className="hero-copy">Navigate code relationships in the generated graph.</p>
      </section>
      <Panel title="Graph explorer" eyebrow="interactive canvas" description="drag nodes · scroll to zoom · click to focus" className="graph-panel">
        <div className="graph-toolbar">
          <label>
            <span className="sr-only">Choose graph</span>
            <select value={name} onChange={(event) => setName(event.target.value as GraphName)}>
              {graphNames.map((graphName) => <option key={graphName} value={graphName}>{graphName}</option>)}
            </select>
          </label>
          <label>
            <span className="sr-only">Filter by community</span>
            <select aria-label="Filter by community" value={communityFilter} onChange={(event) => setCommunityFilter(event.target.value)}>
              <option value={TOP_COMMUNITIES}>All (top 12)</option>
              {communities.map((community) => <option key={community.name} value={community.name}>{community.name}</option>)}
              <option value={EVERYTHING}>Everything</option>
            </select>
          </label>
          <label className="graph-search">
            <span className="sr-only">Highlight a symbol</span>
            <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="highlight a symbol…" />
          </label>
          {normalizedData && visibleData ? <span className="graph-stats">showing {visibleData.nodes.length} of {normalizedData.nodes.length} nodes · {visibleData.links.length} links</span> : null}
        </div>
        {error ? <PanelError message={`graph error: ${error}`} /> : null}
        {isLoading && !data ? <PanelSkeleton rows={6} /> : null}
        {data ? (
          <>
            {visibleData?.nodes.length === 0 ? (
              <div className="graph-empty" role="status">
                <strong>No nodes to display.</strong>
                <span>Choose another graph or community.</span>
              </div>
            ) : (
              <GraphCanvas data={visibleData ?? normalizedData ?? data} query={query} communities={communities} />
            )}
            {communities.length ? (
              <div className="graph-legend" aria-label="Graph communities">
                {communities.map((community) => (
                  <button
                    key={community.name}
                    type="button"
                    aria-pressed={communityFilter === community.name}
                    aria-label={`Focus ${community.name} community`}
                    className={communityFilter === community.name ? "active" : undefined}
                    style={{ "--legend-color": community.color } as React.CSSProperties}
                    onClick={() => selectCommunity(community.name)}
                  >
                    <i aria-hidden="true" /> {community.name} · {community.count}
                  </button>
                ))}
              </div>
            ) : null}
            <p className="graph-note">{visibleData?.trimmed ? "Showing the highest-degree subgraph." : "Full graph shown."}{data.built_at_commit ? ` Built at ${data.built_at_commit}.` : ""}</p>
          </>
        ) : null}
      </Panel>
    </div>
  );
}
