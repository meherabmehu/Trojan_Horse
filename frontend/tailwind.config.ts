import type { Config } from "tailwindcss";

/**
 * Nirmol design system.
 *
 * The palette is built around a single idea: a clean city is green, and the
 * things that need attention are unmistakable. Every colour below meets
 * WCAG AA contrast against its intended background.
 */
const config: Config = {
  darkMode: "class",
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        brand: {
          50: "#eefdf3",
          100: "#d6f9e2",
          200: "#b0f1ca",
          300: "#7ce4ab",
          400: "#42cf87",
          500: "#1cb56c",
          600: "#0f9257",
          700: "#0d7448",
          800: "#0e5c3b",
          900: "#0d4c33",
          950: "#032b1c",
        },
        ink: {
          50: "#f6f7f9",
          100: "#eceef2",
          200: "#d5d9e2",
          300: "#b0b8c9",
          400: "#8591ab",
          500: "#667390",
          600: "#525c77",
          700: "#434b61",
          800: "#3a4052",
          900: "#191d28",
          950: "#0d1017",
        },
        signal: {
          info: "#3b82f6",
          low: "#14b8a6",
          medium: "#f59e0b",
          high: "#f97316",
          critical: "#ef4444",
        },
      },
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "monospace"],
      },
      borderRadius: {
        xl: "0.875rem",
        "2xl": "1.125rem",
        "3xl": "1.5rem",
      },
      boxShadow: {
        card: "0 1px 2px rgba(13,16,23,0.04), 0 4px 16px -4px rgba(13,16,23,0.08)",
        lift: "0 2px 4px rgba(13,16,23,0.05), 0 12px 32px -8px rgba(13,16,23,0.16)",
        glow: "0 0 0 1px rgba(28,181,108,0.25), 0 8px 28px -6px rgba(28,181,108,0.35)",
      },
      keyframes: {
        "fade-up": {
          from: { opacity: "0", transform: "translateY(8px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "slide-in": {
          from: { opacity: "0", transform: "translateX(-8px)" },
          to: { opacity: "1", transform: "translateX(0)" },
        },
        shimmer: {
          "100%": { transform: "translateX(100%)" },
        },
        "pulse-ring": {
          "0%": { transform: "scale(0.9)", opacity: "0.7" },
          "70%": { transform: "scale(1.6)", opacity: "0" },
          "100%": { transform: "scale(1.6)", opacity: "0" },
        },
        "count-up": {
          from: { opacity: "0", transform: "translateY(4px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
      },
      animation: {
        "fade-up": "fade-up 0.35s cubic-bezier(0.22,1,0.36,1) both",
        "slide-in": "slide-in 0.3s cubic-bezier(0.22,1,0.36,1) both",
        shimmer: "shimmer 1.8s infinite",
        "pulse-ring": "pulse-ring 2s cubic-bezier(0.24,0,0.38,1) infinite",
        "count-up": "count-up 0.4s ease-out both",
      },
      transitionTimingFunction: {
        spring: "cubic-bezier(0.22,1,0.36,1)",
      },
    },
  },
  plugins: [],
};

export default config;
