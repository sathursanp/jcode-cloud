import { GradientTile } from "@/components/shell/GradientTile";
import { PanelHeader } from "@/components/shell/panel-header";

export default function DashboardPage() {
  return (
    <>
      <PanelHeader title="Dashboard" eyebrow="Control room" description="Live workspace overview" />
      <GradientTile role="region" aria-label="Dashboard showcase">
        Dashboard foundation
      </GradientTile>
    </>
  );
}
