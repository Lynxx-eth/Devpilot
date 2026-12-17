import type { Metadata, Viewport } from "next";
import { Instrument_Sans } from "next/font/google";
import { ToastProvider } from "@/components/motion/toast";
import "./globals.css";

const instrument = Instrument_Sans({
  variable: "--font-instrument",
  subsets: ["latin"],
  axes: ["wdth"],
});

export const metadata: Metadata = {
  title: "DevPilot",
  description: "Your freelance business, in one place.",
  applicationName: "DevPilot",
  // Opened from the home screen it runs full-screen, named DevPilot, with no Safari bars.
  appleWebApp: { capable: true, title: "DevPilot", statusBarStyle: "black" },
};

export const viewport: Viewport = {
  themeColor: "#0a0f1c",
  colorScheme: "dark",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={`${instrument.variable} h-full`}>
      <body className="min-h-full">
        <ToastProvider>{children}</ToastProvider>
        {/* SVG filter used by the gooey "New" button */}
        <svg aria-hidden width="0" height="0" className="absolute">
          <defs>
            <filter id="goo">
              <feGaussianBlur in="SourceGraphic" stdDeviation="6" result="blur" />
              <feColorMatrix in="blur" mode="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 20 -9" result="goo" />
              <feComposite in="SourceGraphic" in2="goo" operator="atop" />
            </filter>
          </defs>
        </svg>
      </body>
    </html>
  );
}
