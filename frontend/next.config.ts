import type { NextConfig } from "next";

const API = process.env.DEVPILOT_API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  // Lets the dev server be opened through a GitHub Codespaces forwarded address.
  allowedDevOrigins: ["*.app.github.dev"],
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  // The browser only ever talks to this origin; Next forwards /api/* to FastAPI.
  // That keeps the session cookie first-party and the Gmail OAuth redirect on one host.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
};

export default nextConfig;
