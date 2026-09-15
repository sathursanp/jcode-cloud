"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useState } from "react";
import type { GraphLink, GraphName, GraphResponse } from "@/lib/api";
import { Panel, PanelError, PanelSkeleton } from "@/components/dashboard/panel";
import { graphCommunities, type GraphCommunity } from "./GraphCanvas";
import { useGraphData } from "./use-graph-data";

const GraphCanvas = dynamic(() => import("./GraphCanvas").then((module) => module.GraphCanvas), { ssr: false });
const graphNames: GraphName[] = ["jcode", "telemetry", "clipton"];
const TOP_COMMUNITIES = "__top-communities__";
const EVERYTHING = "__everything__";
type CommunityFilter = typeof TOP_COMMUNITIES | typeof EVERYTHING | string;

function endpointId(endpoint: GraphLink["source"] | { id: string | number }): string {
  return String(typeof endpoint === "object" && endpoint !== null ? endpoint.id : endpoint);
}

function communityName(community: string | undefined): string {
  return community || "(none)";
}

function filterGraph(data: GraphResponse, communities: GraphCommunity[], filter: CommunityFilter): GraphResponse {
  if (filter === EVERYTHING) return data;

  const topNames = new Set(communities.map((community) => community.name));
  if (filter === TOP_COMMUNITIES) {
    const nodes = data.nodes.filter((node) => topNames.has(communityName(node.community)));
    const nodeIds = new Set(nodes.map((node) => String(node.id)));
    return { ...data, nodes, links: data.links.filter((link) => nodeIds.has(endpointId(link.source)) && nodeIds.has(endpointId(link.target))) };
  }

  const selectedIds = new Set(data.nodes.filter((node) => communityName(node.community) === filter).map((node) => String(node.id)));
  const links = data.links.filter((link) => selectedIds.has(endpointId(link.source)) || selectedIds.has(endpointId(link.target)));
  const visibleIds = new Set(selectedIds);
  links.forEach((link) => {
    visibleIds.add(endpointId(link.source));
    visibleIds.add(endpointId(link.target));
  });
  return { ...data, nodes: data.nodes.filter((node) => visibleIds.has(String(node.id))), links };
}

export function GraphViewer() {
  const [name, setName] = useState<GraphName>("jcode");
  const [query, setQuery] = useState("");
  const [communityFilter, setCommunityFilter] = useState<CommunityFilter>(TOP_COMMUNITIES);
  const { data, error, isLoading } = useGraphData(name);
  const communities = useMemo(() => (data ? graphCommunities(data) : []), [data]);
  const visibleData = useMemo(() => (data ? filterGraph(data, communities, communityFilter) : null), [communityFilter, communities, data]);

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
        <h1 id="graphs-title">See the system breathe.</h1>
        <p className="hero-copy">Explore the highest-degree subgraph emitted by the code intelligence pipeline.</p>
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
          {data && visibleData ? <span className="graph-stats">showing {visibleData.nodes.length} of {data.nodes.length} nodes · {visibleData.links.length} links</span> : null}
        </div>
        {error ? <PanelError message={`graph error: ${error}`} /> : null}
        {isLoading && !data ? <PanelSkeleton rows={6} /> : null}
        {data ? (
          <>
            <GraphCanvas data={visibleData ?? data} query={query} communities={communities} />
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
            <p className="graph-note">{data.trimmed ? "Showing the highest-degree subgraph." : "Full graph shown."}{data.built_at_commit ? ` Built at ${data.built_at_commit}.` : ""}</p>
          </>
        ) : null}
      </Panel>
    </div>
  );
}
