"use client";

import dynamic from "next/dynamic";
import { GradientTile } from "@/components/shell/GradientTile";
import { PanelHeader } from "@/components/shell/panel-header";
import { Reveal } from "@/components/shell/Reveal";
import "@/components/graphs/graphs.css";

const GraphViewer = dynamic(() => import("@/components/graphs/GraphViewer").then((module) => module.GraphViewer), {
  ssr: false,
  loading: () => <div className="graph-page-loading" role="status">Loading graph explorer…</div>,
});

export default function GraphsPage() {
  return (
    <div className="graphs-page">
      <PanelHeader title="Graphs" eyebrow="Connections" description="Explore the relationships that shape your workspace." />
      <Reveal className="graphs-showcase-reveal">
        <GradientTile className="graphs-showcase" tone="magenta" role="region" aria-label="Graph topology">
          <div>
            <p className="graphs-showcase__eyebrow">Workspace topology</p>
            <h2>See the shape<br />of your system.</h2>
            <p>Move through the communities and connections behind the code.</p>
          </div>
          <span className="graphs-showcase__mark" aria-hidden="true">↗</span>
        </GradientTile>
      </Reveal>
      <Reveal className="graphs-explorer-reveal" delay={120}>
        <GraphViewer />
      </Reveal>
    </div>
  );
}
