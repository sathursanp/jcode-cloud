"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import ThemeToggle from "./ThemeToggle";

type IconName = "dashboard" | "chat" | "brain" | "graphs" | "account";

const items: { href: string; label: string; icon: IconName }[] = [
  { href: "/", label: "Dashboard", icon: "dashboard" },
  { href: "/chat", label: "Chat", icon: "chat" },
  { href: "/brain", label: "Brain", icon: "brain" },
  { href: "/graphs", label: "Graphs", icon: "graphs" },
  { href: "/account", label: "Account", icon: "account" },
];

function RailIcon({ name }: { name: IconName }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      {name === "dashboard" && <><rect x="3.5" y="3.5" width="7" height="7" rx="1.5" /><rect x="13.5" y="3.5" width="7" height="7" rx="1.5" /><rect x="3.5" y="13.5" width="7" height="7" rx="1.5" /><rect x="13.5" y="13.5" width="7" height="7" rx="1.5" /></>}
      {name === "chat" && <path d="M20.5 11.5a8.5 8.5 0 0 1-12.4 7.6L3.5 20.5l1.4-4.1A8.5 8.5 0 1 1 20.5 11.5Z" />}
      {name === "brain" && <><path d="M12 4.8a3.3 3.3 0 0 0-5.8 2.1 3.6 3.6 0 0 0-1.1 6.7 3.4 3.4 0 0 0 3.3 5.7c1.8 1.5 3.6.2 3.6-1.5V5.8" /><path d="M12 4.8a3.3 3.3 0 0 1 5.8 2.1 3.6 3.6 0 0 1 1.1 6.7 3.4 3.4 0 0 1-3.3 5.7c-1.8 1.5-3.6.2-3.6-1.5V5.8" /><path d="M8.3 9.3c1.7 0 2.4 1.1 2.4 2.2M15.7 9.3c-1.7 0-2.4 1.1-2.4 2.2M8.2 15.2c1.2-.1 2 .5 2.4 1.5M15.8 15.2c-1.2-.1-2 .5-2.4 1.5" /></>}
      {name === "graphs" && <><path d="M4 19.5h16" /><rect x="5.5" y="12" width="3.5" height="6" rx="1" /><rect x="10.25" y="8" width="3.5" height="10" rx="1" /><rect x="15" y="4.5" width="3.5" height="13.5" rx="1" /></>}
      {name === "account" && <><circle cx="12" cy="8.5" r="3.7" /><path d="M4.8 20c.9-3.6 3.8-5.6 7.2-5.6s6.3 2 7.2 5.6" /></>}
    </svg>
  );
}

export default function IconRail() {
  const pathname = usePathname();

  return (
    <nav className="icon-rail" aria-label="Main navigation">
      <Link className="rail-brand" href="/" aria-label="jcode Cloud home">
        <svg aria-hidden="true" viewBox="0 0 1024 1024">
          <rect className="rail-brand__tile" width="1024" height="1024" rx="230" />
          <polyline className="rail-brand__accent" points="282,410 412,525 282,640" fill="none" strokeWidth="96" strokeLinecap="round" strokeLinejoin="round" />
          <path className="rail-brand__stem" d="M712 420 V690 Q712 806 596 806 H560" fill="none" strokeWidth="108" strokeLinecap="round" strokeLinejoin="round" />
          <circle className="rail-brand__dot" cx="712" cy="272" r="66" />
        </svg>
      </Link>
      <span className="rail-divider" aria-hidden="true" />
      {items.map(({ href, label, icon }) => {
        const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
        return (
          <Link key={href} className="rail-link" href={href} aria-label={label} aria-current={active ? "page" : undefined}>
            <RailIcon name={icon} />
          </Link>
        );
      })}
      <ThemeToggle />
    </nav>
  );
}
