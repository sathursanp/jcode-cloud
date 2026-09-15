import type { GatewayState } from "./use-gateway";
import { Panel } from "./panel";

export function ActivityPanel({ gateway }: { gateway: GatewayState }) {
  return (
    <Panel
      title="Activity"
      eyebrow="event feed"
      description="gateway tool and status events only"
      className="activity-panel"
    >
      <div className="activity-feed" data-testid="activity-feed" aria-live="polite">
        {gateway.feed.length ? (
          gateway.feed.map((item) => (
            <div className="activity-line" key={item.id}>
              <time>{item.stamp}</time>
              <strong>{item.name}</strong>
              <span>{item.text}</span>
            </div>
          ))
        ) : (
          <p className="empty-state">no events yet</p>
        )}
      </div>
    </Panel>
  );
}
