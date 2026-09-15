import type { ReactNode } from "react";

interface PanelProps {
  title: string;
  eyebrow?: string;
  description?: string;
  action?: ReactNode;
  className?: string;
  children: ReactNode;
}

export function Panel({ title, eyebrow, description, action, className = "", children }: PanelProps) {
  const headingId = `panel-${title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;

  return (
    <section className={`control-panel ${className}`} aria-labelledby={headingId}>
      <div className="panel-header">
        <div>
          {eyebrow ? <p className="panel-eyebrow">{eyebrow}</p> : null}
          <h2 id={headingId} className="panel-title">
            {title}
          </h2>
          {description ? <p className="panel-description">{description}</p> : null}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export function PanelSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="skeleton-stack" aria-label="loading">
      {Array.from({ length: rows }, (_, index) => (
        <div className="skeleton-line" key={index} />
      ))}
    </div>
  );
}

export function PanelError({ message }: { message: string }) {
  return <p className="panel-error">{message}</p>;
}
