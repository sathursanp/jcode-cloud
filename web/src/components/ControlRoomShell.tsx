"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import Aurora from "@/components/Aurora";

const navigation = [
  { href: "/", label: "Dashboard", shortLabel: "Home" },
  { href: "/chat", label: "Chat", shortLabel: "Chat" },
  { href: "/brain", label: "Brain", shortLabel: "Brain" },
  { href: "/graphs", label: "Graphs", shortLabel: "Graph" },
];

export function ControlRoomShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();

  return (
    <div className="app-shell">
      <div className="aurora-layer" aria-hidden="true">
        <Aurora colorStops={["#0a2f4d", "#1f8bf0", "#081d2d"]} amplitude={0.7} blend={0.65} speed={0.7} />
      </div>
      <div className="grid-overlay" aria-hidden="true" />
      <div className="app-content">
        <header className="site-header">
          <Link className="brand-lockup" href="/" aria-label="jcode control dashboard">
            <span className="brand-mark" aria-hidden="true"><span className="brand-mark-glyph">▸</span></span>
            <span>
              <strong>jcode control</strong>
              <small>operator surface / v2</small>
            </span>
          </Link>
          <nav className="desktop-nav" aria-label="Primary navigation">
            {navigation.map((item) => (
              <NavItem active={pathname === item.href} href={item.href} label={item.label} key={item.href} />
            ))}
          </nav>
          <div className="header-readout">
            <span className="readout-dot" />
            <span>gateway / 7643</span>
          </div>
        </header>
        <main className="page-frame">{children}</main>
        <nav className="mobile-tab-bar" aria-label="Mobile navigation">
          {navigation.map((item) => (
            <NavItem active={pathname === item.href} href={item.href} label={item.shortLabel} key={item.href} />
          ))}
        </nav>
        <footer className="site-footer">
          <span>tailscale-only control plane</span>
          <span>direct gateway telemetry</span>
        </footer>
      </div>
    </div>
  );
}

function NavItem({ active, href, label }: { active: boolean; href: string; label: string }) {
  return (
    <Link className={`nav-item ${active ? "active" : ""}`} href={href} aria-current={active ? "page" : undefined}>
      <span className="nav-pip" aria-hidden="true" />
      {label}
    </Link>
  );
}
