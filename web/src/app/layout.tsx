import type { Metadata } from "next";
import { ControlRoomShell } from "@/components/ControlRoomShell";
import "./globals.css";

export const metadata: Metadata = {
  title: "jcode control / v2",
  description: "Live jcode control-room telemetry.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <ControlRoomShell>{children}</ControlRoomShell>
      </body>
    </html>
  );
}
