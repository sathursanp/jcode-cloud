"use client";

import type { ReactNode } from "react";
import { usePathname } from "next/navigation";
import IconRail from "@/components/shell/icon-rail";

/** The login page is shown without the navigation rail. Every other page gets the rail beside its content. */
export default function AppFrame({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  if (pathname === "/login" || pathname.startsWith("/login/")) {
    return (
      <div className="app-shell">
        <main id="main-content" className="app-main app-main--bare">{children}</main>
      </div>
    );
  }
  return (
    <div className="app-shell">
      <IconRail />
      <main id="main-content" className="app-main">{children}</main>
    </div>
  );
}
