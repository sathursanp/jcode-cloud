import type { HTMLAttributes, ReactNode } from "react";

export interface PanelProps extends HTMLAttributes<HTMLElement> {
  children: ReactNode;
}

export function Panel({ children, className = "", ...props }: PanelProps) {
  return (
    <section className={`panel${className ? ` ${className}` : ""}`} {...props}>
      {children}
    </section>
  );
}
