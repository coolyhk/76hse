"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import type { TrendDirection } from "./types";

export type UpColorMode = "green-up" | "red-up";

interface ColorContextValue {
  mode: UpColorMode;
  toggleMode: () => void;
  getBadgeClasses: (dir: TrendDirection, hasData?: boolean) => string;
  getDeltaClasses: (val: number | null | undefined) => string;
}

const ColorContext = createContext<ColorContextValue | null>(null);

export function ColorSchemeProvider({ children }: { children: React.ReactNode }) {
  const [mode, setMode] = useState<UpColorMode>("green-up");

  useEffect(() => {
    const saved = window.localStorage.getItem("hkpp_color_mode");
    if (saved === "green-up" || saved === "red-up") {
      setMode(saved);
    }
  }, []);

  const toggleMode = () => {
    setMode((prev) => {
      const next = prev === "green-up" ? "red-up" : "green-up";
      window.localStorage.setItem("hkpp_color_mode", next);
      return next;
    });
  };

  const getBadgeClasses = (dir: TrendDirection, hasData = true): string => {
    if (!hasData) {
      return "bg-inset text-muted border-line";
    }
    if (dir === "FLAT") {
      return "bg-amber-600/10 text-accent-warn border-amber-600/25 dark:bg-amber-500/15 dark:border-amber-500/30";
    }
    const isPositiveGreen = mode === "green-up";
    if (dir === "UP") {
      return isPositiveGreen
        ? "bg-emerald-600/10 text-accent-up border-emerald-600/25 dark:bg-emerald-500/15 dark:border-emerald-500/35"
        : "bg-red-600/10 text-accent-down border-red-600/25 dark:bg-rose-500/15 dark:border-rose-500/35";
    }
    return isPositiveGreen
      ? "bg-red-600/10 text-accent-down border-red-600/25 dark:bg-rose-500/15 dark:border-rose-500/35"
      : "bg-emerald-600/10 text-accent-up border-emerald-600/25 dark:bg-emerald-500/15 dark:border-emerald-500/35";
  };

  const getDeltaClasses = (val: number | null | undefined): string => {
    if (val === null || val === undefined || val === 0) {
      return "text-muted";
    }
    const isPositiveGreen = mode === "green-up";
    if (val > 0) {
      return isPositiveGreen ? "text-accent-up" : "text-accent-down";
    }
    return isPositiveGreen ? "text-accent-down" : "text-accent-up";
  };

  return (
    <ColorContext.Provider value={{ mode, toggleMode, getBadgeClasses, getDeltaClasses }}>
      {children}
    </ColorContext.Provider>
  );
}

export function useColorScheme() {
  const ctx = useContext(ColorContext);
  if (!ctx) {
    throw new Error("useColorScheme must be used inside ColorSchemeProvider");
  }
  return ctx;
}
