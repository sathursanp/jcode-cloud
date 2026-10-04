"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import type { ForceGraphMethods, NodeObject } from "react-force-graph-2d";
import type { GraphNode, GraphResponse } from "@/lib/api";

type ForceGraphComponent = typeof import("react-force-graph-2d").default;
export interface GraphCommunity { name: string; count: number; color: string }
export interface GraphColors { communities: string[]; quiet: string; link: string }

export function GraphCanvas({
  data,
  query,
  communities,
  colors,
}: {
  data: GraphResponse;
  query: string;
  communities: GraphCommunity[];
  colors: GraphColors;
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const graphRef = useRef<ForceGraphMethods<GraphNode> | undefined>(undefined);
  const [size, setSize] = useState({ width: 900, height: 540 });
  const [ForceGraph2D, setForceGraph2D] = useState<ForceGraphComponent | null>(null);
  const [reducedMotion, setReducedMotion] = useState(false);
  const colorMap = useMemo(() => {
    const map = new Map<string, string>();
    communities.forEach((community) => map.set(community.name, community.color));
    data.nodes.forEach((node) => {
      const name = String(node.community_name || node.community || "(none)");
      if (!map.has(name)) map.set(name, colors.communities[map.size % Math.max(1, colors.communities.length)] || colors.communities[0]);
    });
    return map;
  }, [colors.communities, communities, data.nodes]);
  const graphData = useMemo(() => ({
    nodes: data.nodes.map((node) => ({ ...node })),
    links: data.links.map((link) => ({ ...link })),
  }), [data]);

  useEffect(() => {
    let mounted = true;
    void import("react-force-graph-2d").then(({ default: ForceGraph }) => {
      if (mounted) setForceGraph2D(() => ForceGraph);
    });
    return () => { mounted = false; };
  }, []);

  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReducedMotion(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    const host = hostRef.current;
    if (!host || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setSize({ width: Math.max(320, Math.floor(entry.contentRect.width)), height: Math.max(360, Math.floor(entry.contentRect.height)) });
    });
    observer.observe(host);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const graph = graphRef.current;
    if (!graph) return;
    const charge = graph.d3Force("charge");
    if (charge?.strength) charge.strength(-55);
    if (charge?.distanceMax) charge.distanceMax(220);
    const link = graph.d3Force("link");
    if (link?.distance) link.distance(32);
    let nodes: NodeObject<GraphNode>[] = [];
    const gravity = Object.assign((alpha: number) => {
      for (const node of nodes) {
        node.vx = (node.vx ?? 0) - (node.x ?? 0) * 0.06 * alpha;
        node.vy = (node.vy ?? 0) - (node.y ?? 0) * 0.06 * alpha;
      }
    }, { initialize: (nextNodes: NodeObject<GraphNode>[]) => { nodes = nextNodes; } });
    graph.d3Force("gravity", gravity);
    graph.d3ReheatSimulation();
  }, [ForceGraph2D, graphData, reducedMotion]);

  const normalizedQuery = query.trim().toLowerCase();
  const handleCanvasKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const graph = graphRef.current;
    if (!graph) return;
    const zoom = graph.zoom();
    const { x, y } = graph.centerAt();
    const panStep = 80 / zoom;
    const duration = reducedMotion ? 0 : 150;
    switch (event.key) {
      case "ArrowLeft": graph.centerAt(x - panStep, y, duration); break;
      case "ArrowRight": graph.centerAt(x + panStep, y, duration); break;
      case "ArrowUp": graph.centerAt(x, y - panStep, duration); break;
      case "ArrowDown": graph.centerAt(x, y + panStep, duration); break;
      case "+":
      case "=": graph.zoom(zoom * 1.25, duration); break;
      case "-":
      case "_": graph.zoom(zoom / 1.25, duration); break;
      case "0": graph.zoomToFit(duration, 40); break;
      default: return;
    }
    event.preventDefault();
  };

  return (
    <div className="graph-canvas" ref={hostRef} data-testid="graphs-canvas" role="application" tabIndex={0} aria-label="Interactive code graph" aria-describedby="graph-canvas-help" aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown + - 0" onKeyDown={handleCanvasKeyDown}>
      <span className="sr-only" id="graph-canvas-help">Use arrow keys to pan, plus or minus to zoom, and zero to fit the graph. You can also drag nodes and scroll to zoom.</span>
      {ForceGraph2D && colors.communities.length ? <ForceGraph2D<GraphNode>
        ref={graphRef}
        width={size.width}
        height={size.height}
        graphData={graphData}
        backgroundColor="transparent"
        nodeId="id"
        nodeLabel={(node) => `${node.label || node.id}${node.file ? `\n${node.file}` : ""}`}
        nodeVal={(node) => 1 + Math.sqrt(Number(node.degree) || 0)}
        nodeColor={(node) => {
          const label = String(node.label || "").toLowerCase();
          return normalizedQuery && !label.includes(normalizedQuery)
            ? colors.quiet
            : colorMap.get(String(node.community_name || node.community || "(none)")) || colors.communities[0];
        }}
        linkColor={() => withAlpha(colors.link, 0.28)}
        linkDirectionalArrowLength={3}
        linkDirectionalArrowRelPos={1}
        linkDirectionalArrowColor={() => withAlpha(colors.link, 0.5)}
        enableNodeDrag
        cooldownTicks={reducedMotion ? 1 : 100}
        onEngineStop={() => graphRef.current?.zoomToFit(reducedMotion ? 0 : 150, 40)}
        onNodeClick={(node) => {
          if (typeof node.x === "number" && typeof node.y === "number") {
            graphRef.current?.centerAt(node.x, node.y, reducedMotion ? 0 : 150);
            graphRef.current?.zoom(4, reducedMotion ? 0 : 150);
          }
        }}
      /> : null}
    </div>
  );
}

function withAlpha(color: string, opacity: number): string {
  const match = color.match(/^#([\da-f]{2})([\da-f]{2})([\da-f]{2})$/i);
  return match ? `rgba(${parseInt(match[1], 16)}, ${parseInt(match[2], 16)}, ${parseInt(match[3], 16)}, ${opacity})` : color;
}
