import type { CSSProperties } from "react";

export function SkeletonLine({ width = "60%" }: { width?: CSSProperties["width"] }) {
  return <span className="skeleton-line" style={{ width }} aria-hidden="true" />;
}
