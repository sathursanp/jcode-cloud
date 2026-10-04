"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import type { ForceGraphMethods, NodeObject } from "react-force-graph-2d";
import { nodeCommunity, type GraphNode, type GraphResponse } from "@/lib/api";

type ForceGraphComponent = typeof import("react-force-graph-2d").default;

const palette = ["#3ba9f0", "#6ec7ff", "#f7c873", "#ff7f72", "#b89aff", "#71e0e0"];

export interface GraphCommunity {
  name: string;
  count: number;
  color: string;
}

export function GraphCanvas({ data, query, communities }: { data: GraphResponse; query: string; communities?: GraphCommunity[] }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const graphRef = useRef<ForceGraphMethods<GraphNode> | undefined>(undefined);
  const [size, setSize] = useState({ width: 900, height: 540 });
  const [ForceGraph2D, setForceGraph2D] = useState<ForceGraphComponent | null>(null);
  const colorMap = useMemo(() => {
    const map = new Map<string, string>();
    (communities ?? graphCommunities(data)).forEach((community) => map.set(community.name, community.color));
    data.nodes.forEach((node) => {
      const community = nodeCommunity(node);
      if (!map.has(community)) map.set(community, palette[map.size % palette.length]);
    });
    return map;
  }, [communities, data]);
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
    if (!hostRef.current) return;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      setSize({ width: Math.max(320, Math.floor(entry.contentRect.width)), height: Math.max(360, Math.floor(entry.contentRect.height)) });
    });
    observer.observe(hostRef.current);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const fg = graphRef.current;
    if (!fg) return;

    const charge = fg.d3Force("charge");
    if (charge?.strength) charge.strength(-55);
    if (charge?.distanceMax) charge.distanceMax(220);
    const link = fg.d3Force("link");
    if (link?.distance) link.distance(32);

    let simNodes: NodeObject<GraphNode>[] = [];
    const gravity = Object.assign(
      (alpha: number) => {
        for (const node of simNodes) {
          node.vx = (node.vx ?? 0) - (node.x ?? 0) * 0.06 * alpha;
          node.vy = (node.vy ?? 0) - (node.y ?? 0) * 0.06 * alpha;
        }
      },
      { initialize: (nodes: NodeObject<GraphNode>[]) => { simNodes = nodes; } },
    );
    fg.d3Force("gravity", gravity);
    fg.d3ReheatSimulation();
  }, [graphData, ForceGraph2D]);

  const normalizedQuery = query.trim().toLowerCase();
  const handleCanvasKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const graph = graphRef.current;
    if (!graph) return;

    const zoom = graph.zoom();
    const { x, y } = graph.centerAt();
    const panStep = 80 / zoom;
    switch (event.key) {
      case "ArrowLeft": graph.centerAt(x - panStep, y, 150); break;
      case "ArrowRight": graph.centerAt(x + panStep, y, 150); break;
      case "ArrowUp": graph.centerAt(x, y - panStep, 150); break;
      case "ArrowDown": graph.centerAt(x, y + panStep, 150); break;
      case "+":
      case "=": graph.zoom(zoom * 1.25, 150); break;
      case "-":
      case "_": graph.zoom(zoom / 1.25, 150); break;
      case "0": graph.zoomToFit(150, 40); break;
      default: return;
    }
    event.preventDefault();
  };

  return (
    <div
      className="graph-canvas"
      ref={hostRef}
      data-testid="graphs-canvas"
      role="application"
      tabIndex={0}
      aria-label="Interactive code graph"
      aria-describedby="graph-canvas-help"
      onKeyDown={handleCanvasKeyDown}
    >
      <span className="sr-only" id="graph-canvas-help">Use arrow keys to pan, plus or minus to zoom, and zero to fit the graph. You can also drag nodes and scroll to zoom.</span>
      {ForceGraph2D ? <ForceGraph2D<GraphNode>
        ref={graphRef}
        width={size.width}
        height={size.height}
        graphData={graphData}
        backgroundColor="transparent"
        nodeId="id"
        nodeLabel={(node) => `${node.label || node.id}\n${node.file || ""}`}
        nodeVal={(node) => 1 + Math.sqrt(Number(node.degree) || 0)}
        nodeColor={(node) => {
          const label = String(node.label || "").toLowerCase();
          return normalizedQuery && !label.includes(normalizedQuery) ? "#1a2c40" : colorMap.get(nodeCommunity(node)) || palette[0];
        }}
        linkColor={() => "rgba(130, 160, 190, 0.22)"}
        linkDirectionalArrowLength={3}
        linkDirectionalArrowRelPos={1}
        enableNodeDrag
        cooldownTicks={100}
        onEngineStop={() => graphRef.current?.zoomToFit(150, 40)}
        onNodeClick={(node) => {
          if (typeof node.x === "number" && typeof node.y === "number") {
            graphRef.current?.centerAt(node.x, node.y, 150);
            graphRef.current?.zoom(4, 150);
          }
        }}
      /> : null}
    </div>
  );
}

export function graphCommunities(data: GraphResponse): GraphCommunity[] {
  const counts = new Map<string, number>();
  data.nodes.forEach((node: GraphNode) => {
    const name = nodeCommunity(node);
    counts.set(name, (counts.get(name) || 0) + 1);
  });
  return [...counts.entries()]
    .sort(([, a], [, b]) => b - a)
    .slice(0, 12)
    .map(([name, count], index) => ({ name, count, color: palette[index % palette.length] }));
}
