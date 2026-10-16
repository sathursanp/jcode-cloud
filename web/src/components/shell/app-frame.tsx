"use client";

import type { ReactNode } from "react";
import { usePathname } from "next/navigation";
import BootScreen from "@/components/shell/BootScreen";
import IconRail from "@/components/shell/icon-rail";

/**
 * The login page is shown without the navigation rail. Every other page gets the rail beside its content.
 * The boot screen covers both until the API's health check answers.
 */
export default function AppFrame({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  if (pathname === "/login" || pathname.startsWith("/login/")) {
    return (
      <>
        <div className="app-shell">
          <main id="main-content" className="app-main app-main--bare">{children}</main>
        </div>
        <BootScreen />
      </>
    );
  }
  return (
    <>
      <div className="app-shell">
        <IconRail />
        <main id="main-content" className="app-main">{children}</main>
      </div>
      <BootScreen />
    </>
  );
}
