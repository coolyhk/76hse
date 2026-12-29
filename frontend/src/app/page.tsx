"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  Activity,
  BarChart3,
  Clock,
  GitCompareArrows,
  Info,
  Landmark,
  Percent,
  TrendingUp,
  X,
} from "lucide-react";
import DistrictSummaryCard from "@/components/DistrictSummaryCard";
import HistoricalTrendChart from "@/components/HistoricalTrendChart";
import { fetchOverview, fetchTrends, formatPct } from "@/lib/api";
import { useColorScheme } from "@/lib/color-context";
import type {
  CCLType,
  CviSentiment,
  HousingType,
  LandRegistryDivergenceTag,
  OverviewResponse,
  SmoothingMode,
  Timeframe,
  TrendsResponse,
} from "@/lib/types";

function getCviSentimentMeta(sentiment: CviSentiment): {
  label: string;
  badgeClass: string;
} {
  if (sentiment === "BULLISH") {
    return {
      label: "睇好",
      badgeClass:
        "border-emerald-600/30 bg-emerald-600/12 text-emerald-700 dark:text-emerald-300",
    };
  }
  if (sentiment === "NEUTRAL") {
    return {
      label: "好淡分界",
      badgeClass:
        "border-amber-600/30 bg-amber-600/12 text-amber-700 dark:text-amber-300",
    };
  }
  return {
    label: "睇淡",
    badgeClass:
      "border-red-600/30 bg-red-600/12 text-red-700 dark:text-red-300",
  };
}

function getLandRegTagMeta(tag: LandRegistryDivergenceTag): {
  label: string;
  badgeClass: string;
} {
  switch (tag) {
    case "VOL_UP_VAL_DOWN":
      return {
        label: "量升值跌",
        badgeClass:
          "border-amber-600/40 bg-amber-600/15 text-amber-800 dark:text-amber-300",
      };
    case "BOTH_DOWN":
      return {
        label: "量價齊跌",
        badgeClass:
          "border-red-600/35 bg-red-600/12 text-red-700 dark:text-red-300",
      };
    case "BOTH_UP":
      return {
        label: "量價齊升",
        badgeClass:
          "border-emerald-600/35 bg-emerald-600/12 text-emerald-700 dark:text-emerald-300",
      };
    case "VOL_DOWN_VAL_UP":
      return {
        label: "量跌值升",
        badgeClass:
          "border-sky-600/35 bg-sky-600/12 text-accent-ask",
      };
    default:
      return {
        label: "平穩",
        badgeClass: "border-line bg-inset text-muted",
      };
  }
}

function formatSignedPoints(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const sign = val > 0 ? "+" : "";
  return `${sign}${val.toFixed(2)}`;
}

function formatCompactPct(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const sign = val > 0 ? "+" : "";
  return `${sign}${val.toFixed(1)}%`;
}

export default function HomePage() {
  const { getDeltaClasses } = useColorScheme();
  const [housingType, setHousingType] = useState<HousingType>("PRIVATE");
  const [smoothing, setSmoothing] = useState<SmoothingMode>("30D");
  const [timeframe, setTimeframe] = useState<Timeframe>("1Y");
  const [cclType, setCclType] = useState<CCLType>("CCL");

  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [trends, setTrends] = useState<TrendsResponse | null>(null);
  const [loadingOverview, setLoadingOverview] = useState<boolean>(true);
  const [loadingTrends, setLoadingTrends] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const [breadthOpen, setBreadthOpen] = useState<boolean>(false);
  const breadthRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!breadthOpen) return;
    const onDocClick = (e: MouseEvent) => {
      if (
        breadthRef.current &&
        !breadthRef.current.contains(e.target as Node)
      ) {
        setBreadthOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setBreadthOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    window.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      window.removeEventListener("keydown", onKey);
    };
  }, [breadthOpen]);

  const loadOverview = useCallback(
    async (ht: HousingType, sm: SmoothingMode) => {
      setLoadingOverview(true);
      try {
        const data = await fetchOverview(ht, sm);
        setOverview(data);
        setError(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : "無法連線至後端伺服器");
      } finally {
        setLoadingOverview(false);
      }
    },
    []
  );

  const loadTrends = useCallback(
    async (tf: Timeframe, ht: HousingType, ct: CCLType) => {
      setLoadingTrends(true);
      try {
        const data = await fetchTrends(tf, ht, ct);
        setTrends(data);
      } catch (err) {
        setError(err instanceof Error ? err.message : "載入走勢圖失敗");
      } finally {
        setLoadingTrends(false);
      }
    },
    []
  );

  useEffect(() => {
    loadOverview(housingType, smoothing);
  }, [housingType, smoothing, loadOverview]);

  useEffect(() => {
    loadTrends(timeframe, housingType, cclType);
  }, [timeframe, housingType, cclType, loadTrends]);

  const primaryCcl =
    overview?.ccl_headline?.find((c) => c.index_type === "CCL") ||
    overview?.ccl_headline?.[0] ||
    null;
  const subCclList = (overview?.ccl_headline || []).filter(
    (c) => !primaryCcl || c.index_type !== primaryCcl.index_type
  );
  const cvi = overview?.cvi_summary || null;
  const epi = overview?.epi_summary || null;
  const cviMeta = cvi ? getCviSentimentMeta(cvi.sentiment) : null;

  const macroPulse = overview?.macro_pulse || null;
  const cclBreadth = macroPulse?.ccl_breadth || null;
  const landReg = macroPulse?.land_registry || null;
  const rates = macroPulse?.rates || null;
  const hsi = macroPulse?.hsi || null;

  const worstSubIndexKey = (() => {
    if (!cclBreadth?.sub_indices?.length) return null;
    let worstKey: string | null = null;
    let minWow = Infinity;
    for (const sub of cclBreadth.sub_indices) {
      if (sub.wow_pct !== null && sub.wow_pct < minWow) {
        minWow = sub.wow_pct;
        worstKey = sub.key;
      }
    }
    return worstKey;
  })();

  const breadthBadgeMeta = (() => {
    if (!cclBreadth) return null;
    if (cclBreadth.down_count >= 8) {
      const freq =
        cclBreadth.all_eight_down_count_4w >= 2
          ? ` (4週第${cclBreadth.all_eight_down_count_4w}次)`
          : "";
      return {
        label: `八大指數齊跌${freq}`,
        isWarning: true,
        className:
          "border-red-600/40 bg-red-600/12 text-red-700 dark:text-red-300 hover:bg-red-600/20",
      };
    }
    if (cclBreadth.down_count >= 6) {
      return {
        label: `八大跌 ${cclBreadth.down_count} 項`,
        isWarning: true,
        className:
          "border-amber-600/40 bg-amber-600/15 text-amber-800 dark:text-amber-300 hover:bg-amber-600/25",
      };
    }
    return {
      label: `八大跌 ${cclBreadth.down_count}/8`,
      isWarning: false,
      className:
        "border-line bg-inset text-muted hover:border-line-strong hover:text-ink",
    };
  })();

  const landRegMeta = landReg ? getLandRegTagMeta(landReg.divergence_tag) : null;

  return (
    <div className="space-y-6">
      {/* Unified Macro Market Ledger (eliminates nested card borders) */}
      <section className="rounded-2xl border border-line bg-surface shadow-sm divide-y divide-line">
        {/* Header Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-5">
          <div>
            <div className="flex items-center gap-2">
              <TrendingUp className="h-5 w-5 text-accent-up shrink-0" />
              <h1 className="text-xl font-bold tracking-tight text-ink">
                香港十二大指標分區樓市走勢總覽
              </h1>
            </div>
            <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-muted">
              <span>
                嚴格過濾單棟唐樓雜訊，追蹤 {overview?.total_estates ?? 91}{" "}
                個指標私樓及居屋屋苑
                {overview?.as_of_date ? ` · 更新至 ${overview.as_of_date}` : ""}
              </span>
              <Link
                href="/pipeline"
                className="inline-flex items-center gap-1 font-medium text-muted hover:text-accent-up underline underline-offset-2 transition"
              >
                <Activity className="h-3 w-3" />
                數據管道狀態
              </Link>
            </div>
          </div>

          <Link
            href="/compare"
            className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-inset px-3 py-1.5 text-xs font-semibold text-ink hover:border-line-strong hover:text-accent-up transition"
          >
            <GitCompareArrows className="h-3.5 w-3.5" />
            跨區 / 跨屋苑對比
          </Link>
        </div>

        {/* Band 1: Primary Benchmarks — CCL | CVI | EPI */}
        {(primaryCcl || cvi || epi) && (
          <div className="grid grid-cols-1 md:grid-cols-3 divide-y md:divide-y-0 md:divide-x divide-line">
            {/* 1. CCL Headline */}
            {primaryCcl && (
              <div
                ref={breadthRef}
                className="relative flex flex-col justify-between gap-2 px-4 py-3.5 sm:px-5"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5 text-xs font-medium text-muted">
                      <span className="h-2 w-2 rounded-full bg-amber-600 dark:bg-amber-400 shrink-0" />
                      <span className="truncate">{primaryCcl.label_zh}</span>
                    </div>
                    <div className="mt-1 flex items-baseline gap-2 whitespace-nowrap tabular-nums">
                      <span className="text-2xl font-bold tracking-tight text-accent-warn">
                        {primaryCcl.index_value.toFixed(2)}
                      </span>
                      <span
                        className={`text-xs font-semibold ${getDeltaClasses(
                          primaryCcl.wow_change_pct
                        )}`}
                      >
                        {formatPct(primaryCcl.wow_change_pct)}
                      </span>
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <span className="inline-block rounded-md border border-line bg-inset px-2 py-0.5 text-[11px] font-medium text-muted">
                      大市基準
                    </span>
                    <div className="mt-1 text-[11px] tabular-nums text-subtle">
                      {primaryCcl.week_date}
                    </div>
                  </div>
                </div>

                {/* CCL Breadth + Peak Drawdown */}
                {cclBreadth && breadthBadgeMeta && (
                  <div className="flex flex-wrap items-center justify-between gap-1.5 pt-1 text-[11px]">
                    <button
                      type="button"
                      data-testid="ccl-breadth-trigger"
                      aria-expanded={breadthOpen}
                      onClick={() => setBreadthOpen((v) => !v)}
                      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 font-semibold whitespace-nowrap transition cursor-pointer ${breadthBadgeMeta.className}`}
                    >
                      {breadthBadgeMeta.label}
                    </button>
                    <span
                      title={
                        cclBreadth.peak_52w_value && cclBreadth.peak_52w_date
                          ? `52週高位：${cclBreadth.peak_52w_value.toFixed(2)} (${cclBreadth.peak_52w_date})`
                          : undefined
                      }
                      className="tabular-nums text-muted whitespace-nowrap"
                    >
                      距年內高位{" "}
                      <strong className="font-semibold text-ink">
                        {formatCompactPct(cclBreadth.drawdown_from_52w_high_pct)}
                      </strong>
                      {" · YTD "}
                      <strong
                        className={`font-semibold ${getDeltaClasses(
                          cclBreadth.ytd_pct
                        )}`}
                      >
                        {formatCompactPct(cclBreadth.ytd_pct)}
                      </strong>
                    </span>
                  </div>
                )}

                {/* Click Popover: All 8 CCL Sub-Indices */}
                {breadthOpen && cclBreadth && (
                  <div
                    data-testid="ccl-breadth-popover"
                    role="dialog"
                    aria-label="CCL 八大指數按週變幅"
                    className="absolute left-3 right-3 sm:right-auto sm:w-80 top-full z-40 mt-1.5 rounded-xl border border-line-strong bg-surface p-3 text-xs shadow-xl"
                  >
                    <div className="flex items-center justify-between gap-2 border-b border-line pb-2">
                      <div>
                        <div className="font-bold text-ink">
                          CCL 八大指數按週表現
                        </div>
                        <div className="text-[11px] text-muted tabular-nums">
                          {cclBreadth.latest_week} · 本週下跌{" "}
                          <strong className="text-ink">
                            {cclBreadth.down_count}/8
                          </strong>{" "}
                          項
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => setBreadthOpen(false)}
                        aria-label="關閉八大指數明細"
                        className="rounded-md border border-line bg-inset p-1 text-muted hover:text-ink"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>

                    <div className="mt-2 divide-y divide-line/60">
                      {cclBreadth.sub_indices.map((sub) => {
                        const isWorst = sub.key === worstSubIndexKey;
                        return (
                          <div
                            key={sub.key}
                            className={`flex items-center justify-between gap-2 py-1.5 tabular-nums ${
                              isWorst
                                ? "rounded-md bg-red-600/8 px-1.5 -mx-1.5"
                                : ""
                            }`}
                          >
                            <div className="flex items-center gap-1.5 min-w-0">
                              <span className="truncate font-medium text-ink">
                                {sub.name_zh}
                              </span>
                              {isWorst && (
                                <span className="shrink-0 rounded border border-red-600/35 bg-red-600/12 px-1 py-0.5 text-[10px] font-semibold leading-none text-red-700 dark:text-red-300">
                                  最弱
                                </span>
                              )}
                            </div>
                            <div className="flex items-center gap-2 shrink-0">
                              <span className="font-semibold text-ink">
                                {sub.value !== null ? sub.value.toFixed(2) : "—"}
                              </span>
                              <span
                                className={`w-14 text-right font-semibold ${getDeltaClasses(
                                  sub.wow_pct
                                )}`}
                              >
                                {formatPct(sub.wow_pct)}
                              </span>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* 2. CVI Centaline Valuation Index */}
            {cvi && cviMeta && (
              <div
                tabIndex={0}
                title="中原估價指數 (CVI) 反映主要銀行對按揭估價取態 (0–100)，通常領先 CCL 約 3–4 星期。>=60 睇好、40–60 好淡分界、<40 睇淡。"
                className="group relative flex items-start justify-between gap-3 px-4 py-3.5 sm:px-5 focus:outline-none focus-visible:ring-2 focus-visible:ring-purple-500/50"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 text-xs font-medium text-muted">
                    <span className="h-2 w-2 rounded-full bg-purple-600 dark:bg-purple-400 shrink-0" />
                    <span className="truncate">中原估價指數 (CVI)</span>
                    <Info className="h-3.5 w-3.5 shrink-0 text-subtle group-hover:text-ink transition-colors" />
                  </div>
                  <div className="mt-1 flex items-baseline gap-2 whitespace-nowrap tabular-nums">
                    <span className="text-2xl font-bold tracking-tight text-ink">
                      {cvi.latest_value.toFixed(2)}
                    </span>
                    <span
                      className={`text-xs font-semibold ${getDeltaClasses(
                        cvi.weekly_change
                      )}`}
                    >
                      ({formatSignedPoints(cvi.weekly_change)})
                    </span>
                  </div>
                  <div className="mt-1.5 text-[11px] text-subtle">
                    領先 CCL 約 3–4 週 · 銀行估價取態
                  </div>
                </div>
                <div className="text-right shrink-0">
                  <span
                    className={`inline-block rounded-full border px-2 py-0.5 text-[11px] font-semibold whitespace-nowrap ${cviMeta.badgeClass}`}
                  >
                    {cviMeta.label}
                  </span>
                  <div className="mt-1 text-[11px] tabular-nums text-subtle">
                    {cvi.week_date}
                  </div>
                </div>

                {/* Hover / Focus Tooltip */}
                <div
                  role="tooltip"
                  className="pointer-events-none invisible opacity-0 group-hover:visible group-hover:opacity-100 group-focus-within:visible group-focus-within:opacity-100 transition-opacity duration-150 absolute left-3 top-full z-30 mt-1.5 w-72 rounded-xl border border-line-strong bg-surface p-3 text-xs leading-relaxed text-ink shadow-lg"
                >
                  <div className="font-semibold text-ink">
                    中原估價指數 (CVI · 主要銀行)
                  </div>
                  <p className="mt-1 text-muted">
                    反映主要銀行對按揭估價的積極程度（0–100），通常領先 CCL 走勢約 3–4 星期。
                  </p>
                  <div className="mt-1.5 flex flex-wrap gap-1.5 text-xs">
                    <span className="text-emerald-700 dark:text-emerald-300 font-medium">
                      ≥60 睇好
                    </span>
                    <span className="text-subtle">·</span>
                    <span className="text-amber-700 dark:text-amber-300 font-medium">
                      40–60 好淡分界
                    </span>
                    <span className="text-subtle">·</span>
                    <span className="text-red-700 dark:text-red-300 font-medium">
                      &lt;40 睇淡
                    </span>
                  </div>
                </div>
              </div>
            )}

            {/* 3. 28Hse EPI Property Price Index */}
            {epi && (
              <div
                tabIndex={0}
                title={`易發樓價指數 (EPI) 由 28Hse × 香港大學編製，每週五定期公佈。${
                  epi.eri_latest_value !== null
                    ? ` 最新易發租金指數 (ERI)：${epi.eri_latest_value.toFixed(2)}。`
                    : ""
                }`}
                className="group relative flex items-start justify-between gap-3 px-4 py-3.5 sm:px-5 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-500/50"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 text-xs font-medium text-muted">
                    <span className="h-2 w-2 rounded-full bg-teal-600 dark:bg-teal-400 shrink-0" />
                    <span className="truncate">易發樓價指數 (EPI)</span>
                    <Info className="h-3.5 w-3.5 shrink-0 text-subtle group-hover:text-ink transition-colors" />
                  </div>
                  <div className="mt-1 flex items-baseline gap-2 whitespace-nowrap tabular-nums">
                    <span className="text-2xl font-bold tracking-tight text-ink">
                      {epi.latest_value.toFixed(2)}
                    </span>
                    <span
                      className={`text-xs font-semibold ${getDeltaClasses(
                        epi.wow_pct
                      )}`}
                    >
                      {formatPct(epi.wow_pct)}
                    </span>
                  </div>
                  {epi.eri_latest_value !== null && (
                    <div className="mt-1.5 text-[11px] tabular-nums text-subtle">
                      易發租金指數 ERI {epi.eri_latest_value.toFixed(2)}
                    </div>
                  )}
                </div>
                <div className="text-right shrink-0">
                  {epi.change_365d_pct !== null ? (
                    <span
                      className={`inline-block rounded-md border border-line bg-inset px-2 py-0.5 text-[11px] font-semibold tabular-nums whitespace-nowrap ${getDeltaClasses(
                        epi.change_365d_pct
                      )}`}
                    >
                      1年 {formatPct(epi.change_365d_pct)}
                    </span>
                  ) : (
                    <span className="inline-block rounded-md border border-line bg-inset px-2 py-0.5 text-[11px] font-medium text-muted">
                      28Hse × HKU
                    </span>
                  )}
                  <div className="mt-1 text-[11px] tabular-nums text-subtle">
                    {epi.week_date}
                  </div>
                </div>

                {/* Hover / Focus Tooltip */}
                <div
                  role="tooltip"
                  className="pointer-events-none invisible opacity-0 group-hover:visible group-hover:opacity-100 group-focus-within:visible group-focus-within:opacity-100 transition-opacity duration-150 absolute right-3 top-full z-30 mt-1.5 w-72 rounded-xl border border-line-strong bg-surface p-3 text-xs leading-relaxed text-ink shadow-lg"
                >
                  <div className="font-semibold text-ink">
                    28Hse × 香港大學 易發樓價指數 (EPI)
                  </div>
                  <p className="mt-1 text-muted">
                    每週五定期公佈，採用特徵價格法（2016 年 1 月 = 100）追蹤香港二手私人住宅樓價走勢。
                  </p>
                  {epi.eri_latest_value !== null && (
                    <div className="mt-2 flex items-center justify-between rounded-lg border border-line bg-inset px-2.5 py-1.5">
                      <span className="text-muted">易發租金指數 (ERI)</span>
                      <span className="font-bold tabular-nums text-ink">
                        {epi.eri_latest_value.toFixed(2)}
                      </span>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Band 2: 宏觀轉勢監察 — Land Registry | HK Rates | HSI (clean 3-col hairline grid) */}
        {(landReg || rates || hsi) && (
          <div
            data-testid="macro-pulse-strip"
            className="grid grid-cols-1 md:grid-cols-3 divide-y md:divide-y-0 md:divide-x divide-line bg-inset/35"
          >
            {/* Card A: Land Registry Volume vs Value */}
            {landReg && landRegMeta && (
              <div
                data-testid="macro-card-landreg"
                tabIndex={0}
                title="土地註冊處整體樓宇買賣合約按月統計。當低價一手新盤推高成交宗數，但總成交額下跌（量升值跌），往往反映二手交投轉弱及均價下移。"
                className="group relative flex flex-col justify-between gap-1.5 px-4 py-3 sm:px-5 text-xs focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-500/40"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-muted font-medium min-w-0">
                    <Landmark className="h-3.5 w-3.5 shrink-0 text-accent-warn" />
                    <span className="truncate">土地註冊處量價</span>
                    <span className="text-[11px] tabular-nums text-subtle shrink-0">
                      {landReg.month}
                    </span>
                  </div>
                  <span
                    className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold whitespace-nowrap shrink-0 ${landRegMeta.badgeClass}`}
                  >
                    {landRegMeta.label}
                  </span>
                </div>

                <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 tabular-nums">
                  <span className="text-sm font-bold text-ink">
                    {landReg.total_count.toLocaleString("en-HK")}宗{" "}
                    <span
                      className={`text-xs font-semibold ${getDeltaClasses(
                        landReg.mom_count_pct
                      )}`}
                    >
                      {formatCompactPct(landReg.mom_count_pct)}
                    </span>
                  </span>
                  <span className="text-subtle">·</span>
                  <span className="text-sm font-bold text-ink">
                    ${(landReg.total_value_hkd_b * 10).toFixed(1)}億{" "}
                    <span
                      className={`text-xs font-semibold ${getDeltaClasses(
                        landReg.mom_value_pct
                      )}`}
                    >
                      {formatCompactPct(landReg.mom_value_pct)}
                    </span>
                  </span>
                </div>

                <div className="flex items-center justify-between text-[11px] text-muted tabular-nums">
                  <span>
                    均價{" "}
                    <strong className="font-semibold text-ink">
                      ${Math.round(landReg.avg_deal_hkd_m * 100).toLocaleString("en-HK")}萬
                    </strong>
                    {landReg.res_count !== null && (
                      <span className="ml-1.5 text-subtle">
                        (住宅 {landReg.res_count.toLocaleString("en-HK")} 宗)
                      </span>
                    )}
                  </span>
                  <Info className="h-3 w-3 text-subtle group-hover:text-ink shrink-0" />
                </div>

                <div
                  role="tooltip"
                  className="pointer-events-none invisible opacity-0 group-hover:visible group-hover:opacity-100 group-focus-within:visible group-focus-within:opacity-100 transition-opacity duration-150 absolute left-3 top-full z-30 mt-1.5 w-72 rounded-xl border border-line-strong bg-surface p-3 text-xs leading-relaxed text-ink shadow-lg"
                >
                  <div className="font-semibold text-ink">
                    土地註冊處量價背馳提示
                  </div>
                  <p className="mt-1 text-muted">
                    當發展商低價促銷細價新盤帶動合約宗數上升，但總成交金額反跌（「量升值跌」），常意味中高價二手承接力轉弱，需留意後續樓價壓力。
                  </p>
                </div>
              </div>
            )}

            {/* Card B: HK Rates & Mortgage Pulse */}
            {rates && (
              <div
                data-testid="macro-card-rates"
                className="flex flex-col justify-between gap-1.5 px-4 py-3 sm:px-5 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-muted font-medium min-w-0">
                    <Percent className="h-3.5 w-3.5 shrink-0 text-accent-ask" />
                    <span className="truncate">港息與按揭風向</span>
                    {rates.hibor_date && (
                      <span className="text-[11px] tabular-nums text-subtle shrink-0">
                        {rates.hibor_date}
                      </span>
                    )}
                  </div>
                  {rates.effective_h_cap !== null && (
                    <span className="inline-flex items-center rounded-full border border-sky-600/35 bg-sky-600/12 px-2 py-0.5 text-[11px] font-semibold tabular-nums text-accent-ask whitespace-nowrap shrink-0">
                      實際按息 {rates.effective_h_cap.toFixed(2)}%
                    </span>
                  )}
                </div>

                <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5 tabular-nums">
                  <span className="text-muted">
                    1M HIBOR{" "}
                    <strong className="text-sm font-bold text-ink">
                      {rates.hibor_1m !== null
                        ? `${rates.hibor_1m.toFixed(2)}%`
                        : "—"}
                    </strong>
                  </span>
                  <span className="text-subtle">·</span>
                  <span className="text-muted">
                    細P{" "}
                    <strong className="font-semibold text-ink">
                      {rates.prime_small !== null ? `${rates.prime_small}%` : "—"}
                    </strong>
                    {" / 大P "}
                    <strong className="font-semibold text-ink">
                      {rates.prime_large !== null ? `${rates.prime_large}%` : "—"}
                    </strong>
                  </span>
                </div>

                {rates.ccl_lag_pending ? (
                  <div
                    data-testid="ccl-lag-alert"
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-amber-800 dark:text-amber-300"
                  >
                    <Clock className="h-3 w-3 shrink-0" />
                    <span className="truncate">
                      加息效應未完全反映於 CCL (約滯後 2–3 週)
                    </span>
                  </div>
                ) : (
                  <div className="text-[11px] text-subtle tabular-nums">
                    {rates.hibor_date
                      ? `HKMA HIBOR 更新：${rates.hibor_date}`
                      : "利率基準穩定"}
                  </div>
                )}
              </div>
            )}

            {/* Card C: HSI Wealth Effect */}
            {hsi && (
              <div
                data-testid="macro-card-hsi"
                className="flex flex-col justify-between gap-1.5 px-4 py-3 sm:px-5 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-muted font-medium min-w-0">
                    <BarChart3 className="h-3.5 w-3.5 shrink-0 text-rose-600 dark:text-rose-400" />
                    <span className="truncate">恒指財富效應 (HSI)</span>
                  </div>
                  <span className="text-[11px] tabular-nums text-subtle shrink-0">
                    {hsi.record_date}
                  </span>
                </div>

                <div className="flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5 tabular-nums">
                  <span className="text-sm font-bold text-ink">
                    {Math.round(hsi.latest_close).toLocaleString("en-HK")}
                  </span>
                  <span className="text-muted">
                    30日{" "}
                    <strong
                      className={`font-semibold ${getDeltaClasses(
                        hsi.change_30d_pct
                      )}`}
                    >
                      {formatCompactPct(hsi.change_30d_pct)}
                    </strong>
                  </span>
                  <span className="text-muted">
                    YTD{" "}
                    <strong
                      className={`font-semibold ${getDeltaClasses(
                        hsi.change_ytd_pct
                      )}`}
                    >
                      {formatCompactPct(hsi.change_ytd_pct)}
                    </strong>
                  </span>
                </div>

                <div className="text-[11px] text-subtle">
                  港股走勢通常領先住宅交投及財富效應約 1–2 個月
                </div>
              </div>
            )}
          </div>
        )}

        {/* Band 3: 5 Regional CCL Sub-Indices (clean hairline strip, no mini-card borders) */}
        {subCclList.length > 0 && (
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 divide-y sm:divide-y-0 sm:divide-x divide-line">
            {subCclList.map((ccl) => (
              <div
                key={ccl.index_type}
                className="flex items-center justify-between gap-2 px-4 py-2.5"
              >
                <div className="min-w-0">
                  <div className="text-xs font-medium text-muted truncate">
                    {ccl.label_zh.replace("大型屋苑領先指數 (CCL Mass)", "CCL Mass")}
                  </div>
                  <div className="text-[11px] tabular-nums text-subtle">
                    {ccl.week_date}
                  </div>
                </div>
                <div className="text-right shrink-0 tabular-nums">
                  <div className="text-sm font-bold text-accent-warn">
                    {ccl.index_value.toFixed(2)}
                  </div>
                  <div
                    className={`text-[11px] font-semibold whitespace-nowrap ${getDeltaClasses(
                      ccl.wow_change_pct
                    )}`}
                  >
                    {formatPct(ccl.wow_change_pct)}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {error && (
        <div className="rounded-xl border border-red-600/30 bg-red-600/10 p-4 text-sm text-accent-down">
          後端API提示：{error}
        </div>
      )}

      {/* Section 1: 9 District Summary Cards in Balanced 3x3 Grid */}
      <section>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h2 className="text-base font-bold text-ink">
              目標分區即時指標一覽
            </h2>
            <span className="rounded-md border border-line bg-inset px-2 py-0.5 text-xs text-muted">
              當前篩選：
              {housingType === "PRIVATE"
                ? "私樓 (Private)"
                : housingType === "HOS"
                ? "居屋 / 夾屋 (HOS)"
                : "私樓 + 居屋合併"}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="inline-flex rounded-lg border border-line bg-inset p-0.5">
              {(
                [
                  ["30D", "30日滾動中位 (抗波動)"],
                  ["7D", "7日短期窗口"],
                ] as [SmoothingMode, string][]
              ).map(([val, lbl]) => (
                <button
                  key={val}
                  type="button"
                  onClick={() => setSmoothing(val)}
                  className={`rounded-md px-2.5 py-1 font-semibold transition whitespace-nowrap ${
                    smoothing === val
                      ? "bg-surface text-accent-up border border-line shadow-sm"
                      : "text-muted hover:text-ink"
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>

            <div className="inline-flex rounded-lg border border-line bg-inset p-0.5">
              {(
                [
                  ["PRIVATE", "私樓"],
                  ["HOS", "居屋"],
                  ["ALL", "全部"],
                ] as [HousingType, string][]
              ).map(([val, lbl]) => (
                <button
                  key={val}
                  type="button"
                  onClick={() => setHousingType(val)}
                  className={`rounded-md px-2.5 py-1 font-medium transition ${
                    housingType === val
                      ? "bg-surface text-accent-up border border-line shadow-sm"
                      : "text-muted hover:text-ink"
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>
          </div>
        </div>

        {loadingOverview ? (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {[1, 2, 3, 4, 5, 6, 7, 8, 9].map((i) => (
              <div
                key={i}
                className="h-56 animate-pulse rounded-xl border border-line bg-surface"
              />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {(overview?.districts || []).map((card) => (
              <DistrictSummaryCard key={card.district_code} card={card} />
            ))}
          </div>
        )}
      </section>

      {/* Section 2: Interactive Historical Multi-Line Trend Chart */}
      <HistoricalTrendChart
        data={trends}
        loading={loadingTrends}
        timeframe={timeframe}
        onTimeframeChange={setTimeframe}
        housingType={housingType}
        onHousingTypeChange={setHousingType}
        smoothing={smoothing}
        onSmoothingChange={setSmoothing}
        cclType={cclType}
        onCclTypeChange={setCclType}
      />
    </div>
  );
}
