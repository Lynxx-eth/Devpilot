import { cx } from "@/lib/format";

/** The DevPilot mark: a heading needle crossing a dial, after the cover of the build plan. */
export function Logo({ size = 28, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" className={cx("shrink-0", className)} aria-hidden>
      <defs>
        <linearGradient id="dp-needle" x1="4" y1="26" x2="28" y2="4" gradientUnits="userSpaceOnUse">
          <stop stopColor="#2448d8" />
          <stop offset="0.6" stopColor="#4c7dff" />
          <stop offset="1" stopColor="#3dd6e6" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill="#0e1630" />
      <circle cx="16" cy="16" r="11" stroke="#233050" strokeWidth="1.2" fill="none" />
      <path d="M6 22.5 27 5l-7.5 21.5-3.2-8.8z" fill="url(#dp-needle)" />
      <circle cx="8.5" cy="9" r="1.6" fill="#3dd6e6" />
      <circle cx="24.5" cy="22.5" r="1.4" fill="#3dd6e6" />
    </svg>
  );
}
