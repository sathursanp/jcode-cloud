import type { HTMLAttributes, ReactNode } from "react";
import type { GradientTone } from "./GradientTile";

export interface SpotlightPanelProps extends HTMLAttributes<HTMLElement> {
  children: ReactNode;
  tone?: GradientTone;
}

export function SpotlightPanel({ children, tone = "violet", className = "", ...props }: SpotlightPanelProps) {
  return (
    <article className={`spotlight-panel spotlight-panel--${tone}${className ? ` ${className}` : ""}`} {...props}>
      {children}
    </article>
  );
}
