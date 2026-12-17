import { brandIcon } from "@/lib/brand-icon";

// Browser tab and Android home-screen icon.
export const size = { width: 512, height: 512 };
export const contentType = "image/png";

export default function Icon() {
  return brandIcon(512);
}
