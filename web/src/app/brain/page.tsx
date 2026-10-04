import { GradientTile } from "@/components/shell/GradientTile";
import { PanelHeader } from "@/components/shell/panel-header";

export default function BrainPage() {
  return (
    <>
      <PanelHeader title="Brain" eyebrow="Knowledge" description="Browse and edit workspace notes" />
      <GradientTile role="region" aria-label="Brain showcase">
        Brain foundation
      </GradientTile>
    </>
  );
}
