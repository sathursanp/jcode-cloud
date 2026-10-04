import type { Metadata, Viewport } from "next";
import { ControlRoomShell } from "@/components/ControlRoomShell";
import "./globals.css";

export const metadata: Metadata = {
  title: "Jcode Cloud",
  description: "Chat, dashboard, brain, and graphs for Jcode Cloud.",
  manifest: "/manifest.webmanifest",
  icons: {
    icon: [
      { url: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
    apple: "/apple-touch-icon.png",
  },
  appleWebApp: {
    capable: true,
    title: "Jcode Cloud",
    statusBarStyle: "black-translucent",
  },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  maximumScale: 1,
  viewportFit: "cover",
  themeColor: "#060b12",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script
          dangerouslySetInnerHTML={{
            __html: `(()=>{try{const saved=localStorage.getItem("jcode-theme");const theme=saved==="light"||saved==="dark"?saved:(matchMedia("(prefers-color-scheme: light)").matches?"light":"dark");document.documentElement.dataset.theme=theme}catch{document.documentElement.dataset.theme="dark"}})()`
          }}
        />
      </head>
      <body>
        <ControlRoomShell>{children}</ControlRoomShell>
      </body>
    </html>
  );
}
