import { GradientTile } from "@/components/shell/GradientTile";
import { PanelHeader } from "@/components/shell/panel-header";

export default function ChatPage() {
  return (
    <>
      <PanelHeader title="Chat" eyebrow="Workspace" description="Live sessions and messages" />
      <GradientTile role="region" aria-label="Chat showcase">
        Chat foundation
      </GradientTile>
    </>
  );
}
