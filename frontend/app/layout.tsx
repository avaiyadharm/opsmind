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
  title: { default: "OpsMind", template: "%s · OpsMind" },
  description: "AI-powered infrastructure monitoring, anomaly detection and root cause analysis",
};

// Apply the saved theme before paint (avoids a light/dark flash). Dark is the default.
const themeScript = `try{var t=localStorage.getItem('opsmind-theme');document.documentElement.classList.toggle('dark',t?t==='dark':true)}catch(e){document.documentElement.classList.add('dark')}`;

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
