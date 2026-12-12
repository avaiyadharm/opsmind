import type { Metadata } from "next";
import localFont from "next/font/local";

import { Providers } from "@/components/layout/providers";

import "./globals.css";

const sans = localFont({
  src: "./fonts/inter-latin.woff2",
  weight: "100 900",
  variable: "--font-sans",
  display: "swap",
});
const mono = localFont({
  src: "./fonts/jetbrains-mono-latin.woff2",
  weight: "100 800",
  variable: "--font-mono",
  display: "swap",
  adjustFontFallback: false,
});

export const metadata: Metadata = {
  icons: {
    icon: [
      { url: "/opsmind-tab-black.png", sizes: "64x64", type: "image/png", media: "(prefers-color-scheme: light)" },
      { url: "/opsmind-tab-white.png", sizes: "64x64", type: "image/png", media: "(prefers-color-scheme: dark)" },
    ],
  },
  title: { default: "OpsMind", template: "%s · OpsMind" },
  description: "AI-powered infrastructure monitoring, anomaly detection and root cause analysis",
};

// Apply the saved theme before paint (avoids a light/dark flash). Use the system preference when no selection is saved.
const themeScript = `try{var t=localStorage.getItem('opsmind-theme');document.documentElement.classList.toggle('dark',t==='dark'||(t!=='light'&&matchMedia('(prefers-color-scheme: dark)').matches))}catch(e){document.documentElement.classList.add('dark')}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`dark ${sans.variable} ${mono.variable}`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body className="font-sans">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
