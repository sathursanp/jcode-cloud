"use client";

import { useEffect, useState } from "react";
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
  const isChat = pathname === "/chat" || pathname?.startsWith("/chat/");
  const [theme, setTheme] = useState<"dark" | "light">("dark");

  useEffect(() => {
    setTheme(document.documentElement.dataset.theme === "light" ? "light" : "dark");
  }, []);

  const toggleTheme = () => {
    const nextTheme = theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = nextTheme;
    setTheme(nextTheme);
    try {
      window.localStorage.setItem("jcode-theme", nextTheme);
    } catch {
      // Keep the active theme usable when browser storage is unavailable.
    }
  };

  useEffect(() => {
    if (!isChat || !window.visualViewport) return;

    const viewport = window.visualViewport;
    const updateHeight = () => {
      document.documentElement.style.setProperty("--chat-visual-height", `${viewport.height}px`);
    };
    updateHeight();
    viewport.addEventListener("resize", updateHeight);
    return () => {
      viewport.removeEventListener("resize", updateHeight);
      document.documentElement.style.removeProperty("--chat-visual-height");
    };
  }, [isChat]);

  return (
    <div className={`app-shell${isChat ? " is-chat-route" : ""}`}>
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
          {isChat ? <Link className="mobile-chat-exit" href="/">← Dashboard</Link> : null}
          <nav className="desktop-nav" aria-label="Primary navigation">
            {navigation.map((item) => (
              <NavItem active={pathname === item.href} href={item.href} label={item.label} key={item.href} />
            ))}
          </nav>
          <div className="header-actions">
            <div className="header-readout">
              <span className="readout-dot" />
              <span>gateway / 7643</span>
            </div>
            <button
              className="theme-toggle"
              type="button"
              aria-label={`Switch to ${theme === "light" ? "dark" : "light"} theme`}
              aria-pressed={theme === "light"}
              onClick={toggleTheme}
            >
              {theme === "light" ? (
                <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M20.2 15.4A8.4 8.4 0 0 1 8.6 3.8 8.5 8.5 0 1 0 20.2 15.4Z" />
                </svg>
              ) : (
                <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
                  <circle cx="12" cy="12" r="4" />
                  <path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l1.42-1.42m11.3-11.3 1.42-1.42" />
                </svg>
              )}
            </button>
          </div>
        </header>
        <main className="page-frame">{children}</main>
        {!isChat ? (
          <nav className="mobile-tab-bar" aria-label="Mobile navigation">
            {navigation.map((item) => (
              <NavItem active={pathname === item.href} href={item.href} label={item.shortLabel} key={item.href} />
            ))}
          </nav>
        ) : null}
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
