import type { Metadata } from "next";
import type { ReactNode } from "react";
import IconRail from "@/components/shell/icon-rail";
import "./globals.css";

export const metadata: Metadata = {
  title: "Jcode Control Room",
  description: "A live workspace for Jcode.",
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <div className="app-shell">
          <IconRail />
          <main id="main-content" className="app-main">
            {children}
          </main>
        </div>
      </body>
    </html>
  );
}
