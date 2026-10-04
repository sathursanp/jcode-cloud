import { GradientTile } from "@/components/shell/GradientTile";
import { PanelHeader } from "@/components/shell/panel-header";

export default function GraphsPage() {
  return (
    <>
      <PanelHeader title="Graphs" eyebrow="Connections" description="Explore linked systems" />
      <GradientTile role="region" aria-label="Graphs showcase">
        Graphs foundation
      </GradientTile>
    </>
  );
}
