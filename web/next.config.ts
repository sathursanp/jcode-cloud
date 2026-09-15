import path from "node:path";
import type { NextConfig } from "next";

const apiOrigin = (process.env.API_ORIGIN || "http://127.0.0.1:8081").replace(/\/$/, "");

const nextConfig: NextConfig = {
  outputFileTracingRoot: path.join(__dirname, ".."),
  env: {
    NEXT_PUBLIC_MOCKS: process.env.MOCKS === "1" ? "1" : "",
  },
  async rewrites() {
    return [
      {
        source: "/api/v2/:path*",
        destination: `${apiOrigin}/api/v2/:path*`,
      },
    ];
  },
};

export default nextConfig;
