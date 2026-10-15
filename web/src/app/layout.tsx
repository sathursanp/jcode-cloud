import type { Metadata } from "next";
import type { ReactNode } from "react";
import BootScreen from "@/components/shell/BootScreen";
import IconRail from "@/components/shell/icon-rail";
import { THEME_INIT_SCRIPT } from "@/lib/theme";
import "./globals.css";

export const metadata: Metadata = {
  title: { template: "%s - jcode Cloud", default: "jcode Cloud" },
  description: "A live workspace for Jcode.",
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body>
        <div className="app-shell">
          <IconRail />
          <main id="main-content" className="app-main">
            {children}
          </main>
        </div>
        <BootScreen />
      </body>
    </html>
  );
}
