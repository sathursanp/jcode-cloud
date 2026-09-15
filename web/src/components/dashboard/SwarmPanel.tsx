import type { GatewayState } from "./use-gateway";
import { shortSessionName } from "@/lib/format";
import { Panel } from "./panel";

export function SwarmPanel({ gateway }: { gateway: GatewayState }) {
  const members = gateway.swarmMembers.filter((member) => member.session_id !== gateway.sessionId);

  return (
    <Panel
      title="Swarm agents"
      eyebrow="gateway attached"
      description={members.length ? `${members.length} attached` : "none attached"}
      className="swarm-panel"
    >
      {members.length ? (
        <div className="swarm-list">
          {members.map((member) => (
            <article className="swarm-row" key={member.session_id ?? member.friendly_name}>
              <span className={`liveness-dot ${member.status === "ready" ? "alive" : ""}`} />
              <div>
                <strong>{member.friendly_name || shortSessionName(member.session_id) || "agent"}</strong>
                <p>{[member.role, member.provider_model, member.status].filter(Boolean).join(" · ") || "no detail"}</p>
              </div>
            </article>
          ))}
        </div>
      ) : (
        <p className="empty-state">no swarm agents running</p>
      )}
    </Panel>
  );
}
