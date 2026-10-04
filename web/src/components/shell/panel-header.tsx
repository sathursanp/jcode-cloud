import type { ReactNode } from "react";

export interface PanelHeaderProps {
  title: string;
  eyebrow?: string;
  description?: string;
  actions?: ReactNode;
}

export function PanelHeader({ title, eyebrow, description, actions }: PanelHeaderProps) {
  return (
    <header className="panel-header">
      <div className="panel-header__copy">
        {eyebrow && <p className="panel-header__eyebrow">{eyebrow}</p>}
        <h1 className="panel-header__title">{title}</h1>
        {description && <p className="panel-header__description">{description}</p>}
      </div>
      {actions && <div className="panel-header__actions">{actions}</div>}
    </header>
  );
}
