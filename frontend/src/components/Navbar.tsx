"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  BarChart3,
  BookOpen,
  Building2,
  CloudMoon,
  GitCompareArrows,
  Moon,
  Palette,
} from "lucide-react";
import { useColorScheme } from "@/lib/color-context";
import { DISTRICTS_META } from "@/lib/districts-meta";
import { useTheme, type ThemeMode } from "@/lib/theme-context";
import { fetchPipelineStatus } from "@/lib/api";

const NAV_DISTRICTS = DISTRICTS_META.map((d) => ({
  code: d.code,
  label: d.label,
}));

const THEME_OPTIONS: {
  id: ThemeMode;
  label: string;
  title: string;
  Icon: typeof BookOpen;
}[] = [
  { id: "paper", label: "暖紙", title: "暖紙護眼 (Warm Paper)", Icon: BookOpen },
  { id: "twilight", label: "暮色", title: "柔光暮色 (Twilight)", Icon: CloudMoon },
  { id: "dark", label: "暗黑", title: "深邃暗黑 (Dark)", Icon: Moon },
];

export default function Navbar() {
  const pathname = usePathname();
  const { mode, toggleMode } = useColorScheme();
  const { theme, setTheme } = useTheme();
  const [healthDot, setHealthDot] = useState<"ok" | "warn" | "idle">("ok");

  useEffect(() => {
    fetchPipelineStatus()
      .then((res) => {
        const hasIssue = res.sources.some(
          (s) => s.last_status === "FAILED" || s.last_status === "PARTIAL"
        );
        setHealthDot(hasIssue ? "warn" : "ok");
      })
      .catch(() => setHealthDot("idle"));
  }, []);

  return (
    <header className="sticky top-0 z-40 border-b border-line bg-surface/95 backdrop-blur-md">
      <div className="mx-auto flex max-w-7xl items-center justify-between gap-2 px-3 py-2.5 sm:px-5">
        {/* Brand */}
        <Link href="/" className="flex shrink-0 items-center gap-2 group">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-600/15 border border-emerald-600/30 text-accent-up group-hover:bg-emerald-600/25 transition">
            <Building2 className="h-4 w-4" />
          </div>
          <div className="leading-tight">
            <div className="text-sm font-bold tracking-tight text-ink whitespace-nowrap">
              HK Property Pulse
            </div>
            <div className="hidden xl:block text-[10px] text-muted whitespace-nowrap">
              香港樓市每日走勢
            </div>
          </div>
        </Link>

        {/* Primary Desktop Nav: Fixed Overview + Compare | Single-Row Scrollable 11 Districts with Subtle Edge Fade */}
        <nav
          aria-label="主導覽列"
          className="hidden lg:flex min-w-0 flex-1 items-center gap-0.5 text-xs"
        >
          <Link
            href="/"
            className={`flex shrink-0 items-center gap-1 rounded-lg px-2 py-1.5 font-semibold transition whitespace-nowrap ${
              pathname === "/"
                ? "bg-inset text-accent-up"
                : "text-muted hover:bg-hover hover:text-ink"
            }`}
          >
            <BarChart3 className="h-3.5 w-3.5" />
            主頁一覽
          </Link>

          <Link
            href="/compare"
            className={`flex shrink-0 items-center gap-1 rounded-lg px-2 py-1.5 font-semibold transition whitespace-nowrap ${
              pathname === "/compare"
                ? "bg-inset text-accent-up"
                : "text-muted hover:bg-hover hover:text-ink"
            }`}
          >
            <GitCompareArrows className="h-3.5 w-3.5" />
            跨區對比
          </Link>

          <div className="mx-1 h-4 w-px shrink-0 bg-line" />

          <div className="relative min-w-0 flex-1">
            <div
              data-testid="desktop-district-nav"
              className="flex items-center gap-0.5 overflow-x-auto no-scrollbar pr-5"
            >
              {NAV_DISTRICTS.map((d) => {
                const href = `/districts/${d.code}`;
                const active = pathname === href;
                return (
                  <Link
                    key={d.code}
                    href={href}
                    className={`shrink-0 rounded-lg px-1.5 py-1.5 font-medium transition whitespace-nowrap ${
                      active
                        ? "bg-inset text-accent-up font-semibold"
                        : "text-muted hover:bg-hover hover:text-ink"
                    }`}
                  >
                    {d.label}
                  </Link>
                );
              })}
            </div>
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-y-0 right-0 w-6 bg-gradient-to-l from-surface to-transparent"
            />
          </div>
        </nav>

        {/* Right Compact Controls: Minimized Pipeline Icon + 3-Mode Eye-Care Pill + Color Toggle */}
        <div className="flex shrink-0 items-center gap-1.5">
          <Link
            href="/pipeline"
            title="爬蟲狀態與手動更新"
            aria-label="爬蟲狀態與手動更新"
            className={`relative flex h-8 w-8 items-center justify-center rounded-lg border transition ${
              pathname === "/pipeline"
                ? "border-emerald-600/40 bg-emerald-600/15 text-accent-up"
                : "border-line bg-inset text-muted hover:border-line-strong hover:text-ink"
            }`}
          >
            <Activity className="h-4 w-4" />
            <span
              className={`absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full ring-2 ring-surface ${
                healthDot === "ok"
                  ? "bg-emerald-500"
                  : healthDot === "warn"
                  ? "bg-amber-400"
                  : "bg-slate-400"
              }`}
            />
          </Link>

          {/* 3-Mode Eye-Care Segmented Pill: 暖紙 / 暮色 / 暗黑 */}
          <div
            role="group"
            aria-label="護眼主題切換"
            className="inline-flex h-8 items-center rounded-lg border border-line bg-inset p-0.5 text-[11px]"
          >
            {THEME_OPTIONS.map(({ id, label, title, Icon }) => {
              const active = theme === id;
              return (
                <button
                  key={id}
                  type="button"
                  title={title}
                  onClick={() => setTheme(id)}
                  className={`inline-flex h-full items-center gap-1 rounded-md px-1.5 font-medium transition whitespace-nowrap ${
                    active
                      ? "bg-surface text-ink shadow-sm border border-line"
                      : "text-muted hover:text-ink"
                  }`}
                >
                  <Icon className="h-3 w-3 shrink-0" />
                  <span className="hidden sm:inline">{label}</span>
                </button>
              );
            })}
          </div>

          <button
            type="button"
            onClick={toggleMode}
            title="切換升跌顏色模式"
            className="flex h-8 items-center gap-1 rounded-lg border border-line bg-inset px-2 text-[11px] font-medium text-muted hover:border-line-strong hover:text-ink transition whitespace-nowrap"
          >
            <Palette className="h-3.5 w-3.5 shrink-0" />
            {mode === "green-up" ? (
              <span>
                <span className="text-accent-up font-semibold">綠升</span>
                {"/"}
                <span className="text-accent-down font-semibold">紅跌</span>
              </span>
            ) : (
              <span>
                <span className="text-accent-down font-semibold">紅升</span>
                {"/"}
                <span className="text-accent-up font-semibold">綠跌</span>
              </span>
            )}
          </button>
        </div>
      </div>

      {/* Tablet/Mobile secondary scrollable nav */}
      <div
        data-testid="mobile-district-nav"
        className="flex lg:hidden items-center gap-1 overflow-x-auto no-scrollbar border-t border-line px-3 py-1.5 text-xs whitespace-nowrap"
      >
        <Link
          href="/"
          className={`shrink-0 rounded-md px-2.5 py-1 font-medium ${
            pathname === "/" ? "bg-inset text-accent-up" : "text-muted"
          }`}
        >
          主頁一覽
        </Link>
        <Link
          href="/compare"
          className={`shrink-0 rounded-md px-2.5 py-1 font-medium ${
            pathname === "/compare" ? "bg-inset text-accent-up" : "text-muted"
          }`}
        >
          跨區對比
        </Link>
        {NAV_DISTRICTS.map((d) => (
          <Link
            key={d.code}
            href={`/districts/${d.code}`}
            className={`shrink-0 rounded-md px-2.5 py-1 ${
              pathname === `/districts/${d.code}`
                ? "bg-inset text-accent-up"
                : "text-muted"
            }`}
          >
            {d.label}
          </Link>
        ))}
      </div>
    </header>
  );
}
