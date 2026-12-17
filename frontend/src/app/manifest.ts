import type { MetadataRoute } from "next";

// Lets phones install DevPilot like an app: its own icon, name and full-screen window.
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "DevPilot",
    short_name: "DevPilot",
    description: "Your freelance business, in one place.",
    start_url: "/",
    display: "standalone",
    background_color: "#0a0f1c",
    theme_color: "#0a0f1c",
    icons: [
      { src: "/icon", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/apple-icon", sizes: "180x180", type: "image/png" },
    ],
  };
}
