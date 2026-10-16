import type { Metadata } from "next";
import type { ReactNode } from "react";
import AppFrame from "@/components/shell/app-frame";
import "./globals.css";

export const metadata: Metadata = {
  title: "Jcode Control Room",
  description: "A live workspace for Jcode.",
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <AppFrame>{children}</AppFrame>
      </body>
    </html>
  );
}
