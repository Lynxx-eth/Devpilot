import { ImageResponse } from "next/og";

/** The DevPilot mark as a full-bleed square (iOS and Android round the corners themselves). */
const MARK = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <defs>
    <radialGradient id="glow" cx="50%" cy="45%" r="65%">
      <stop offset="0" stop-color="#16244d"/>
      <stop offset="1" stop-color="#0a0f1c"/>
    </radialGradient>
    <linearGradient id="needle" x1="4" y1="26" x2="28" y2="4" gradientUnits="userSpaceOnUse">
      <stop stop-color="#2448d8"/>
      <stop offset="0.6" stop-color="#4c7dff"/>
      <stop offset="1" stop-color="#3dd6e6"/>
    </linearGradient>
  </defs>
  <rect width="32" height="32" fill="url(#glow)"/>
  <g transform="translate(16 16) scale(0.78) translate(-16 -16)">
    <circle cx="16" cy="16" r="11" stroke="#2a3a63" stroke-width="1.2" fill="none"/>
    <path d="M6 22.5 27 5l-7.5 21.5-3.2-8.8z" fill="url(#needle)"/>
    <circle cx="8.5" cy="9" r="1.6" fill="#3dd6e6"/>
    <circle cx="24.5" cy="22.5" r="1.4" fill="#3dd6e6"/>
  </g>
</svg>`;

const SRC = `data:image/svg+xml;base64,${Buffer.from(MARK).toString("base64")}`;

export function brandIcon(px: number) {
  return new ImageResponse(
    (
      // eslint-disable-next-line @next/next/no-img-element
      <img src={SRC} width={px} height={px} alt="" />
    ),
    { width: px, height: px },
  );
}
