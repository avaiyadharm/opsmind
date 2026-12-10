import type { Config } from "tailwindcss";

const c = (v: string) => `hsl(var(--${v}) / <alpha-value>)`;

export default {
  darkMode: "class",
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./hooks/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        border: c("border"),
        input: c("input"),
        ring: c("ring"),
        background: c("background"),
        foreground: c("foreground"),
        panel: c("panel"),
        muted: { DEFAULT: c("muted"), foreground: c("muted-foreground") },
        primary: { DEFAULT: c("primary"), foreground: c("primary-foreground") },
        accent: { DEFAULT: c("accent"), foreground: c("accent-foreground") },
        violet: { DEFAULT: c("violet") },
        success: c("success"),
        warning: c("warning"),
        danger: c("danger"),
        info: c("info"),
      },
      fontFamily: { sans: ["var(--font-sans)", "system-ui", "sans-serif"], mono: ["var(--font-mono)", "ui-monospace", "monospace"] },
      borderRadius: { lg: "10px", md: "8px", sm: "6px" },
      keyframes: { pulse2: { "0%,100%": { opacity: "1" }, "50%": { opacity: ".4" } } },
      animation: { pulse2: "pulse2 1.6s ease-in-out infinite" },
    },
  },
  plugins: [],
} satisfies Config;
