import type { HTMLAttributes, ReactNode } from "react";

export type GradientTone = "magenta" | "violet" | "orange" | "coral";

export interface GradientTileProps extends HTMLAttributes<HTMLDivElement> {
  children: ReactNode;
  tone?: GradientTone;
}

export function GradientTile({ children, tone = "violet", className = "", ...props }: GradientTileProps) {
  return (
    <div className={`gradient-tile gradient-tile--${tone}${className ? ` ${className}` : ""}`} {...props}>
      {children}
    </div>
  );
}
