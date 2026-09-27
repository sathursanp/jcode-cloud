import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Jcode Cloud",
    short_name: "Jcode",
    description: "Chat, dashboard, brain, and graphs for Jcode Cloud.",
    start_url: "/",
    display: "standalone",
    background_color: "#060b12",
    theme_color: "#060b12",
    icons: [
      { src: "/apple-touch-icon.png", sizes: "180x180", type: "image/png" },
      { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
  };
}
