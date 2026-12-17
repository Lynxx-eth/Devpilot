import { brandIcon } from "@/lib/brand-icon";

// The icon iPhone and iPad use for "Add to Home Screen".
export const size = { width: 180, height: 180 };
export const contentType = "image/png";

export default function AppleIcon() {
  return brandIcon(180);
}
