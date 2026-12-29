import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        canvas: "rgb(var(--bg-canvas) / <alpha-value>)",
        surface: "rgb(var(--bg-surface) / <alpha-value>)",
        inset: "rgb(var(--bg-inset) / <alpha-value>)",
        hover: "rgb(var(--bg-hover) / <alpha-value>)",
        line: "rgb(var(--border-line) / <alpha-value>)",
        "line-strong": "rgb(var(--border-strong) / <alpha-value>)",
        ink: "rgb(var(--text-ink) / <alpha-value>)",
        muted: "rgb(var(--text-muted) / <alpha-value>)",
        subtle: "rgb(var(--text-subtle) / <alpha-value>)",
        "accent-up": "rgb(var(--accent-up) / <alpha-value>)",
        "accent-down": "rgb(var(--accent-down) / <alpha-value>)",
        "accent-ask": "rgb(var(--accent-ask) / <alpha-value>)",
        "accent-warn": "rgb(var(--accent-warn) / <alpha-value>)",
      },
    },
  },
  plugins: [],
};

export default config;
