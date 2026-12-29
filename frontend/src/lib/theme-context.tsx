"use client";

import React, { createContext, useContext, useEffect, useMemo, useState } from "react";

export type ThemeMode = "paper" | "twilight" | "dark";

export interface ChartThemeTokens {
  gridStroke: string;
  axisStroke: string;
  tickFill: string;
  cclTickFill: string;
  cclLineStroke: string;
  cviLineStroke: string;
  cviTickFill: string;
  cviRefStroke: string;
  epiLineStroke: string;
  hsiLineStroke: string;
  tooltipStyle: React.CSSProperties;
}

interface ThemeContextValue {
  theme: ThemeMode;
  isDarkLike: boolean;
  setTheme: (next: ThemeMode) => void;
  cycleTheme: () => void;
  chartTheme: ChartThemeTokens;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

const CHART_TOKENS: Record<ThemeMode, ChartThemeTokens> = {
  paper: {
    gridStroke: "#DDD5C7",
    axisStroke: "#A3988A",
    tickFill: "#665F57",
    cclTickFill: "#B45309",
    cclLineStroke: "#B45309",
    cviLineStroke: "#7C3AED",
    cviTickFill: "#6D28D9",
    cviRefStroke: "#9333EA",
    epiLineStroke: "#0F766E",
    hsiLineStroke: "#BE123C",
    tooltipStyle: {
      backgroundColor: "#FAF7F0",
      borderColor: "#D0C7B8",
      borderRadius: "0.75rem",
      fontSize: "12px",
      color: "#262320",
      boxShadow: "0 8px 20px -4px rgb(38 35 32 / 0.12)",
    },
  },
  twilight: {
    gridStroke: "#3E4656",
    axisStroke: "#6B778D",
    tickFill: "#9AA5B8",
    cclTickFill: "#FBBF24",
    cclLineStroke: "#FBBF24",
    cviLineStroke: "#C084FC",
    cviTickFill: "#D8B4FE",
    cviRefStroke: "#A855F7",
    epiLineStroke: "#2DD4BF",
    hsiLineStroke: "#FB7185",
    tooltipStyle: {
      backgroundColor: "#2E3440",
      borderColor: "#4C566A",
      borderRadius: "0.75rem",
      fontSize: "12px",
      color: "#ECEFF4",
      boxShadow: "0 10px 20px -4px rgb(0 0 0 / 0.35)",
    },
  },
  dark: {
    gridStroke: "#1E293B",
    axisStroke: "#64748B",
    tickFill: "#94A3B8",
    cclTickFill: "#FCD34D",
    cclLineStroke: "#FBBF24",
    cviLineStroke: "#C084FC",
    cviTickFill: "#E9D5FF",
    cviRefStroke: "#A855F7",
    epiLineStroke: "#22D3EE",
    hsiLineStroke: "#F43F5E",
    tooltipStyle: {
      backgroundColor: "#0F172A",
      borderColor: "#334155",
      borderRadius: "0.75rem",
      fontSize: "12px",
      color: "#F1F5F9",
    },
  },
};

function applyDomTheme(mode: ThemeMode) {
  const root = document.documentElement;
  root.setAttribute("data-theme", mode);
  const darkLike = mode !== "paper";
  root.classList.toggle("dark", darkLike);
  root.style.colorScheme = darkLike ? "dark" : "light";
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setThemeState] = useState<ThemeMode>("paper");

  useEffect(() => {
    const saved = window.localStorage.getItem("hkpp_theme");
    let initial: ThemeMode = "paper";
    if (saved === "paper" || saved === "twilight" || saved === "dark") {
      initial = saved;
    } else if (saved === "light") {
      initial = "paper";
    }
    setThemeState(initial);
    applyDomTheme(initial);
  }, []);

  const setTheme = (next: ThemeMode) => {
    setThemeState(next);
    window.localStorage.setItem("hkpp_theme", next);
    applyDomTheme(next);
  };

  const cycleTheme = () => {
    const order: ThemeMode[] = ["paper", "twilight", "dark"];
    const next = order[(order.indexOf(theme) + 1) % order.length];
    setTheme(next);
  };

  const value = useMemo<ThemeContextValue>(
    () => ({
      theme,
      isDarkLike: theme !== "paper",
      setTheme,
      cycleTheme,
      chartTheme: CHART_TOKENS[theme],
    }),
    [theme]
  );

  return (
    <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
  );
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    throw new Error("useTheme must be used inside ThemeProvider");
  }
  return ctx;
}
