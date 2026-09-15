"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import ForceGraph2D, { type ForceGraphMethods } from "react-force-graph-2d";
import type { GraphNode, GraphResponse } from "@/lib/api";

const palette = ["#3ba9f0", "#6ec7ff", "#f7c873", "#ff7f72", "#b89aff", "#71e0e0"];

export interface GraphCommunity {
  name: string;
  count: number;
  color: string;
}

export function GraphCanvas({ data, query, communities }: { data: GraphResponse; query: string; communities?: GraphCommunity[] }) {
  const hostRef = useRef<HTMLDivElement>(null);
  const graphRef = useRef<ForceGraphMethods | undefined>(undefined);
  const [size, setSize] = useState({ width: 900, height: 540 });
  const colorMap = useMemo(() => {
    const map = new Map<string, string>();
    (communities ?? graphCommunities(data)).forEach((community) => map.set(community.name, community.color));
    data.nodes.forEach((node) => {
      const community = node.community || "(none)";
      if (!map.has(community)) map.set(community, palette[map.size % palette.length]);
    });
    return map;
  }, [communities, data]);
  const graphData = useMemo(() => ({
    nodes: data.nodes.map((node) => ({ ...node })),
    links: data.links.map((link) => ({ ...link })),
  }), [data]);

  useEffect(() => {
    if (!hostRef.current) return;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      setSize({ width: Math.max(320, Math.floor(entry.contentRect.width)), height: Math.max(360, Math.floor(entry.contentRect.height)) });
    });
    observer.observe(hostRef.current);
    return () => observer.disconnect();
  }, []);

  const normalizedQuery = query.trim().toLowerCase();

  return (
    <div className="graph-canvas" ref={hostRef} data-testid="graphs-canvas" aria-label="Interactive code graph">
      <ForceGraph2D
        ref={graphRef}
        width={size.width}
        height={size.height}
        graphData={graphData}
        backgroundColor="#080f13"
        nodeId="id"
        nodeLabel={(node) => `${node.label || node.id}\n${node.file || ""}`}
        nodeVal={(node) => 1 + Math.sqrt(Number(node.degree) || 0)}
        nodeColor={(node) => {
          const label = String(node.label || "").toLowerCase();
          return normalizedQuery && !label.includes(normalizedQuery) ? "#1a2c40" : colorMap.get(String(node.community || "(none)")) || palette[0];
        }}
        linkColor={() => "rgba(130, 160, 190, 0.22)"}
        linkDirectionalArrowLength={3}
        linkDirectionalArrowRelPos={1}
        enableNodeDrag
        cooldownTicks={100}
        onNodeClick={(node) => {
          if (typeof node.x === "number" && typeof node.y === "number") {
            graphRef.current?.centerAt(node.x, node.y, 600);
            graphRef.current?.zoom(4, 600);
          }
        }}
      />
    </div>
  );
}

export function graphCommunities(data: GraphResponse): GraphCommunity[] {
  const counts = new Map<string, number>();
  data.nodes.forEach((node: GraphNode) => {
    const name = node.community || "(none)";
    counts.set(name, (counts.get(name) || 0) + 1);
  });
  return [...counts.entries()]
    .sort(([, a], [, b]) => b - a)
    .slice(0, 12)
    .map(([name, count], index) => ({ name, count, color: palette[index % palette.length] }));
}
