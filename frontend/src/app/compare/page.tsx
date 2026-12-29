"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { GitCompareArrows, Info, Plus, X } from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  fetchCompare,
  formatPct,
  formatPsf,
  RENOVATION_STATUS_META,
} from "@/lib/api";
import { useColorScheme } from "@/lib/color-context";
import { useTheme } from "@/lib/theme-context";
import type { CompareResponse, SmoothingMode, Timeframe } from "@/lib/types";

const LINE_COLORS_PAPER = [
  "#15803d",
  "#0284c7",
  "#b45309",
  "#7c3aed",
  "#be123c",
  "#0f766e",
];

const LINE_COLORS_DARK = [
  "#4ade80",
  "#38bdf8",
  "#fbbf24",
  "#a78bfa",
  "#fb7185",
  "#2dd4bf",
];

const TIMEFRAMES: { value: Timeframe; label: string }[] = [
  { value: "30D", label: "30日" },
  { value: "90D", label: "90日" },
  { value: "6M", label: "6個月" },
  { value: "1Y", label: "1年" },
  { value: "ALL", label: "全部" },
];

const DEFAULT_COMPARE_ITEMS = [
  "estate:belvedere_garden",
  "estate:the_rise",
  "estate:tierra_verde",
  "estate:city_one_shatin",
];

type ScaleMode = "absolute" | "indexed";
type MetricMode = "tx" | "asking";

export default function ComparePage() {
  const { isDarkLike, chartTheme } = useTheme();
  const { getBadgeClasses, getDeltaClasses } = useColorScheme();

  const [selectedItems, setSelectedItems] = useState<string[]>(
    DEFAULT_COMPARE_ITEMS
  );
  const [timeframe, setTimeframe] = useState<Timeframe>("90D");
  const [smoothing, setSmoothing] = useState<SmoothingMode>("30D");
  const [scaleMode, setScaleMode] = useState<ScaleMode>("absolute");
  const [metricMode, setMetricMode] = useState<MetricMode>("tx");
  const [pickerDistrict, setPickerDistrict] = useState<string>("tsuen_wan");

  const [data, setData] = useState<CompareResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const lineColors = isDarkLike ? LINE_COLORS_DARK : LINE_COLORS_PAPER;

  const loadCompare = useCallback(async () => {
    if (selectedItems.length === 0) return;
    setLoading(true);
    try {
      const res = await fetchCompare(selectedItems, timeframe, smoothing);
      setData(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "載入跨區對比失敗");
    } finally {
      setLoading(false);
    }
  }, [selectedItems, timeframe, smoothing]);

  useEffect(() => {
    loadCompare();
  }, [loadCompare]);

  const addItem = (key: string) => {
    setSelectedItems((prev) => {
      if (prev.includes(key) || prev.length >= 6) return prev;
      return [...prev, key];
    });
  };

  const removeItem = (key: string) => {
    setSelectedItems((prev) =>
      prev.length > 1 ? prev.filter((k) => k !== key) : prev
    );
  };

  const estatesForPicker = useMemo(() => {
    return (data?.catalog.estates || []).filter(
      (e) => e.district_code === pickerDistrict
    );
  }, [data?.catalog.estates, pickerDistrict]);

  const enrichedSeries = useMemo(() => {
    const raw = data?.series || [];
    const items = data?.items || [];
    if (raw.length === 0) return raw;
    return raw.map((row) => {
      const next: Record<string, string | number | null> = { ...row };
      for (const item of items) {
        const rawAsk = row[`${item.key}_asking_psf`];
        const ma7Ask = row[`${item.key}_ma7_asking_psf`] ?? rawAsk ?? null;
        const r30Ask = row[`${item.key}_rolling30_asking_psf`] ?? ma7Ask ?? rawAsk ?? null;
        next[`${item.key}_ma7_asking_psf`] = ma7Ask;
        next[`${item.key}_rolling30_asking_psf`] = r30Ask;
      }
      return next;
    });
  }, [data]);

  const { askingDaysCount, firstAskingDate } = useMemo(() => {
    const items = data?.items || [];
    let count = 0;
    let firstDate: string | null = null;
    for (const row of enrichedSeries) {
      const hasAsk = items.some((item) => {
        const v =
          row[`${item.key}_rolling30_asking_psf`] ??
          row[`${item.key}_ma7_asking_psf`] ??
          row[`${item.key}_asking_psf`];
        return typeof v === "number" && !Number.isNaN(v);
      });
      if (hasAsk) {
        count += 1;
        if (!firstDate && typeof row.date === "string") {
          firstDate = row.date;
        }
      }
    }
    return {
      askingDaysCount: count,
      firstAskingDate: firstDate || "2026-12-06",
    };
  }, [enrichedSeries, data?.items]);

  const countNonNullPoints = (key: string) => {
    let n = 0;
    for (const row of enrichedSeries) {
      const v = row[key];
      if (typeof v === "number" && !Number.isNaN(v)) n += 1;
    }
    return n;
  };

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="rounded-2xl border border-line bg-surface p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <GitCompareArrows className="h-5 w-5 text-accent-up" />
              <h1 className="text-xl font-bold text-ink">
                跨區 / 跨屋苑呎價走勢對比 (Cross-District & Estate Compare)
              </h1>
            </div>
            <p className="mt-0.5 text-xs text-muted">
              自由配搭最多 6 個目標分區或個別指標屋苑，並排比較實呎價、標準化升跌幅、叫價溢價與減價盤比例
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <button
              type="button"
              onClick={() =>
                setSelectedItems([
                  "estate:belvedere_garden",
                  "estate:the_rise",
                  "estate:tierra_verde",
                  "estate:city_one_shatin",
                ])
              }
              className="rounded-lg border border-line bg-inset px-2.5 py-1 text-muted hover:border-line-strong hover:text-ink transition"
            >
              預設：麗城 vs 昇柏山 vs 盈翠 vs 第一城
            </button>
            <button
              type="button"
              onClick={() =>
                setSelectedItems([
                  "district:tsuen_wan",
                  "district:tsing_yi",
                  "district:kowloon_bay",
                  "district:sha_tin",
                  "district:taikoo",
                ])
              }
              className="rounded-lg border border-line bg-inset px-2.5 py-1 text-muted hover:border-line-strong hover:text-ink transition"
            >
              中價五區全區對比
            </button>
          </div>
        </div>

        {/* Active Selected Chips */}
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-3.5">
          <span className="text-xs font-semibold text-muted">
            已選對比項目 ({selectedItems.length}/6)：
          </span>
          {(data?.items || []).map((item, idx) => (
            <span
              key={item.key}
              className="inline-flex items-center gap-1.5 rounded-full border border-line-strong bg-inset pl-2.5 pr-1.5 py-1 text-xs font-semibold text-ink"
            >
              <span
                className="h-2.5 w-2.5 rounded-full shrink-0"
                style={{
                  backgroundColor: lineColors[idx % lineColors.length],
                }}
              />
              <span>{item.label_zh}</span>
              <span className="text-[10px] font-normal text-subtle">
                ({item.sub_label})
              </span>
              <button
                type="button"
                onClick={() => removeItem(item.key)}
                disabled={selectedItems.length <= 1}
                aria-label={`移除 ${item.label_zh}`}
                className="rounded-full p-0.5 text-muted hover:bg-hover hover:text-ink disabled:opacity-30"
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          ))}
        </div>

        {/* Interactive Multi-Selector Panel */}
        <div className="mt-4 grid grid-cols-1 gap-3 rounded-xl border border-line bg-inset p-3.5 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <div className="mb-2 text-[11px] font-semibold text-muted">
              加入整個分區 (12大指標區)：
            </div>
            <div className="flex flex-wrap gap-1.5">
              {(data?.catalog.districts || []).map((d) => {
                const key = `district:${d.code}`;
                const added = selectedItems.includes(key);
                return (
                  <button
                    key={key}
                    type="button"
                    disabled={added || selectedItems.length >= 6}
                    onClick={() => addItem(key)}
                    className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs font-medium transition ${
                      added
                        ? "border-emerald-600/35 bg-emerald-600/10 text-accent-up"
                        : "border-line bg-surface text-ink hover:border-line-strong disabled:opacity-40"
                    }`}
                  >
                    <Plus className="h-3 w-3" />
                    {d.name_zh}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="lg:col-span-7 lg:border-l lg:border-line lg:pl-4">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <span className="text-[11px] font-semibold text-muted">
                加入個別指標屋苑：
              </span>
              <select
                aria-label="選擇屋苑所屬分區"
                value={pickerDistrict}
                onChange={(e) => setPickerDistrict(e.target.value)}
                className="rounded-lg border border-line bg-surface px-2 py-1 text-xs text-ink focus:outline-none"
              >
                {(data?.catalog.districts || []).map((d) => (
                  <option key={d.code} value={d.code} className="bg-surface text-ink">
                    {d.name_zh} ({d.name_en})
                  </option>
                ))}
              </select>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {estatesForPicker.map((e) => {
                const key = `estate:${e.code}`;
                const added = selectedItems.includes(key);
                return (
                  <button
                    key={key}
                    type="button"
                    disabled={added || selectedItems.length >= 6}
                    onClick={() => addItem(key)}
                    className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-xs font-medium transition ${
                      added
                        ? "border-emerald-600/35 bg-emerald-600/10 text-accent-up"
                        : "border-line bg-surface text-ink hover:border-line-strong disabled:opacity-40"
                    }`}
                  >
                    <Plus className="h-3 w-3" />
                    {e.name_zh}
                    {e.housing_type === "HOS" && (
                      <span className="text-[10px] text-accent-warn">(居屋)</span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-600/30 bg-red-600/10 p-4 text-sm text-accent-down">
          {error}
        </div>
      )}

      {/* Interactive Comparison Chart */}
      <section className="rounded-2xl border border-line bg-surface p-4 sm:p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg border border-line bg-inset p-0.5">
              <button
                type="button"
                onClick={() => setScaleMode("absolute")}
                className={`rounded-md px-2.5 py-1 font-semibold transition ${
                  scaleMode === "absolute"
                    ? "bg-surface text-ink border border-line shadow-sm"
                    : "text-muted hover:text-ink"
                }`}
              >
                絕對實呎 ($/呎)
              </button>
              <button
                type="button"
                onClick={() => setScaleMode("indexed")}
                className={`rounded-md px-2.5 py-1 font-semibold transition ${
                  scaleMode === "indexed"
                    ? "bg-surface text-accent-ask border border-line shadow-sm"
                    : "text-muted hover:text-ink"
                }`}
              >
                標準化升跌幅 (% 走勢對比)
              </button>
            </div>

            <div className="inline-flex rounded-lg border border-line bg-inset p-0.5">
              <button
                type="button"
                onClick={() => setMetricMode("tx")}
                className={`rounded-md px-2.5 py-1 font-medium transition ${
                  metricMode === "tx"
                    ? "bg-surface text-accent-up border border-line shadow-sm"
                    : "text-muted hover:text-ink"
                }`}
              >
                成交實呎
              </button>
              <button
                type="button"
                onClick={() => setMetricMode("asking")}
                className={`rounded-md px-2.5 py-1 font-medium transition ${
                  metricMode === "asking"
                    ? "bg-surface text-accent-ask border border-line shadow-sm"
                    : "text-muted hover:text-ink"
                }`}
              >
                放盤叫價
              </button>
            </div>

            <div className="inline-flex rounded-lg border border-line bg-inset p-0.5">
              {(
                [
                  ["30D", "30D滾動"],
                  ["7D", "7D窗口"],
                ] as [SmoothingMode, string][]
              ).map(([val, lbl]) => (
                <button
                  key={val}
                  type="button"
                  onClick={() => setSmoothing(val)}
                  className={`rounded-md px-2.5 py-1 font-medium transition ${
                    smoothing === val
                      ? "bg-surface text-accent-up border border-line shadow-sm"
                      : "text-muted hover:text-ink"
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>
          </div>

          <div className="inline-flex rounded-lg border border-line bg-inset p-0.5">
            {TIMEFRAMES.map((tf) => (
              <button
                key={tf.value}
                type="button"
                onClick={() => setTimeframe(tf.value)}
                className={`rounded-md px-2.5 py-1 font-semibold transition ${
                  timeframe === tf.value
                    ? "bg-surface text-accent-up border border-line shadow-sm"
                    : "text-muted hover:text-ink"
                }`}
              >
                {tf.label}
              </button>
            ))}
          </div>
        </div>

        {metricMode === "asking" && !loading && askingDaysCount < 3 && (
          <div className="mt-3 flex items-start gap-2 rounded-xl border border-line bg-inset px-3.5 py-2.5 text-xs text-muted">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-accent-ask" />
            <span>
              註：放盤叫價自 {firstAskingDate} 起每日 08:30 自動累積（目前已累積{" "}
              <span className="font-semibold text-ink">{askingDaysCount}</span>{" "}
              日數據，圖表右側圓點為最新叫價中位，累積滿 2 日後將自動連成走勢線）。
            </span>
          </div>
        )}

        <div className="mt-5 h-[400px] w-full">
          {loading ? (
            <div className="flex h-full items-center justify-center text-sm text-muted">
              載入對比數據中...
            </div>
          ) : enrichedSeries.length === 0 ? (
            <div className="flex h-full items-center justify-center text-sm text-subtle">
              暫無對比時間序列數據
            </div>
          ) : (
            <ResponsiveContainer width="100%" height="100%">
              <LineChart
                data={enrichedSeries}
                margin={{ top: 10, right: 16, left: 10, bottom: 5 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke={chartTheme.gridStroke} />
                <XAxis
                  dataKey="date"
                  stroke={chartTheme.axisStroke}
                  tick={{ fontSize: 11, fill: chartTheme.tickFill }}
                  tickFormatter={(v: string) => v.slice(5)}
                  minTickGap={26}
                />
                <YAxis
                  stroke={chartTheme.axisStroke}
                  tick={{ fontSize: 11, fill: chartTheme.tickFill }}
                  domain={["auto", "auto"]}
                  tickFormatter={(v: number) =>
                    scaleMode === "indexed"
                      ? `${v > 0 ? "+" : ""}${v.toFixed(1)}%`
                      : `$${(v / 1000).toFixed(1)}k`
                  }
                  width={60}
                />
                {scaleMode === "indexed" && (
                  <ReferenceLine
                    y={0}
                    stroke={chartTheme.axisStroke}
                    strokeDasharray="4 4"
                  />
                )}
                <Tooltip
                  contentStyle={chartTheme.tooltipStyle}
                  formatter={(value: unknown, name: string) => {
                    const num = typeof value === "number" ? value : Number(value);
                    if (Number.isNaN(num)) return ["—", name];
                    if (scaleMode === "indexed") {
                      return [`${num > 0 ? "+" : ""}${num.toFixed(2)}%`, name];
                    }
                    return [`$${Math.round(num).toLocaleString("en-HK")}/呎`, name];
                  }}
                />
                <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
                {(data?.items || []).map((item, idx) => {
                  const dataKey =
                    scaleMode === "indexed"
                      ? `${item.key}_${metricMode === "tx" ? "tx_pct" : "ask_pct"}`
                      : `${item.key}_${
                          smoothing === "30D"
                            ? metricMode === "tx"
                              ? "rolling30_tx_psf"
                              : "rolling30_asking_psf"
                            : metricMode === "tx"
                            ? "ma7_tx_psf"
                            : "ma7_asking_psf"
                        }`;
                  const strokeColor = lineColors[idx % lineColors.length];
                  const ptCount = countNonNullPoints(dataKey);
                  const lineDot =
                    ptCount >= 1 && ptCount <= 3
                      ? { r: 4, strokeWidth: 2, fill: strokeColor }
                      : false;
                  return (
                    <Line
                      key={item.key}
                      type="monotone"
                      dataKey={dataKey}
                      name={item.label_zh}
                      stroke={strokeColor}
                      strokeWidth={2.4}
                      dot={lineDot}
                      activeDot={{ r: 5 }}
                      isAnimationActive={false}
                      connectNulls
                    />
                  );
                })}
              </LineChart>
            </ResponsiveContainer>
          )}
        </div>
      </section>

      {/* Side-by-Side Comparison Metrics Table */}
      <section className="rounded-2xl border border-line bg-surface p-4 sm:p-5 shadow-sm">
        <h2 className="mb-3 text-base font-bold text-ink">
          關鍵指標並排對比表
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-[11px]">
            <thead>
              <tr className="border-b border-line text-muted">
                <th className="py-2 pr-2 font-medium whitespace-nowrap">對比項目</th>
                <th className="py-2 px-1.5 font-medium whitespace-nowrap">走勢</th>
                <th className="py-2 px-1.5 text-right font-medium whitespace-nowrap">成交實呎</th>
                <th className="py-2 px-1.5 text-right font-medium whitespace-nowrap">放盤叫價</th>
                <th className="py-2 px-1.5 text-right font-medium whitespace-nowrap">溢價</th>
                <th className="py-2 px-1.5 text-right font-medium whitespace-nowrap">7日</th>
                <th className="py-2 px-1.5 text-right font-medium whitespace-nowrap">30日</th>
                <th className="py-2 px-1.5 text-right font-medium whitespace-nowrap">90日</th>
                <th className="py-2 px-1.5 text-right font-medium whitespace-nowrap">30日宗</th>
                <th className="py-2 px-1.5 text-right font-medium whitespace-nowrap">減價%</th>
                <th className="py-2 px-1.5 text-right font-medium whitespace-nowrap">樓齡</th>
                <th className="py-2 px-1.5 text-right font-medium whitespace-nowrap">管理費</th>
                <th className="py-2 px-1.5 font-medium whitespace-nowrap">大維修</th>
                <th className="py-2 px-1.5 font-medium whitespace-nowrap">X宅</th>
                <th className="py-2 pl-1.5 font-medium whitespace-nowrap">車位 (數/租/售)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {(data?.items || []).map((item, idx) => (
                <tr key={item.key} className="text-ink hover:bg-hover/50">
                  <td className="py-2 pr-2 whitespace-nowrap">
                    <Link
                      href={`/districts/${item.district_code}`}
                      className="flex items-center gap-1.5 group"
                    >
                      <span
                        className="h-2 w-2 rounded-full shrink-0"
                        style={{
                          backgroundColor: lineColors[idx % lineColors.length],
                        }}
                      />
                      <div>
                        <div className="font-bold text-ink group-hover:text-accent-up">
                          {item.label_zh}
                        </div>
                        <div className="text-[10px] text-muted">
                          {item.sub_label}
                        </div>
                      </div>
                    </Link>
                  </td>
                  <td className="py-2 px-1.5 whitespace-nowrap">
                    <span
                      className={`rounded-full border px-1.5 py-0.5 text-[10px] font-bold ${getBadgeClasses(
                        item.trend_direction
                      )}`}
                    >
                      {item.trend_label_zh}
                    </span>
                  </td>
                  <td className="py-2 px-1.5 text-right font-bold tabular-nums text-ink whitespace-nowrap">
                    {formatPsf(item.median_tx_psf)}
                  </td>
                  <td className="py-2 px-1.5 text-right font-semibold tabular-nums text-accent-ask whitespace-nowrap">
                    {formatPsf(item.median_asking_psf)}
                  </td>
                  <td className="py-2 px-1.5 text-right tabular-nums text-muted whitespace-nowrap">
                    {formatPct(item.asking_spread_pct)}
                  </td>
                  <td
                    className={`py-2 px-1.5 text-right font-semibold tabular-nums whitespace-nowrap ${getDeltaClasses(
                      item.change_7d_pct
                    )}`}
                  >
                    {formatPct(item.change_7d_pct)}
                  </td>
                  <td
                    className={`py-2 px-1.5 text-right font-bold tabular-nums whitespace-nowrap ${getDeltaClasses(
                      item.change_30d_pct
                    )}`}
                  >
                    {formatPct(item.change_30d_pct)}
                  </td>
                  <td
                    className={`py-2 px-1.5 text-right font-semibold tabular-nums whitespace-nowrap ${getDeltaClasses(
                      item.change_90d_pct
                    )}`}
                  >
                    {formatPct(item.change_90d_pct)}
                  </td>
                  <td className="py-2 px-1.5 text-right tabular-nums whitespace-nowrap">
                    {item.tx_count_30d}
                  </td>
                  <td className="py-2 px-1.5 text-right font-bold tabular-nums text-accent-warn whitespace-nowrap">
                    {item.price_cut_ratio.toFixed(1)}%
                  </td>
                  <td className="py-2 px-1.5 text-right tabular-nums text-muted whitespace-nowrap">
                    {item.building_age !== null && item.building_age !== undefined
                      ? `${item.building_age}年`
                      : "—"}
                  </td>
                  <td className="py-2 px-1.5 text-right tabular-nums text-ink whitespace-nowrap">
                    {item.avg_mgmt_fee_psf !== null &&
                    item.avg_mgmt_fee_psf !== undefined
                      ? `$${item.avg_mgmt_fee_psf.toFixed(1)}`
                      : "—"}
                  </td>
                  <td className="py-2 px-1.5 whitespace-nowrap">
                    {item.renovation_status ? (
                      <span
                        className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${
                          RENOVATION_STATUS_META[item.renovation_status]
                            .badgeClass
                        }`}
                      >
                        {RENOVATION_STATUS_META[item.renovation_status].label}
                      </span>
                    ) : (
                      <span className="text-subtle">—</span>
                    )}
                  </td>
                  <td className="py-2 px-1.5 whitespace-nowrap">
                    {item.haunted_alert_level === "HIGH" ? (
                      <span className="rounded border border-red-600/35 bg-red-600/10 px-1.5 py-0.5 text-[10px] font-bold text-accent-down">
                        高留意
                      </span>
                    ) : item.haunted_alert_level === "MODERATE" ? (
                      <span className="rounded border border-amber-600/35 bg-amber-600/10 px-1.5 py-0.5 text-[10px] font-semibold text-accent-warn">
                        中留意
                      </span>
                    ) : item.haunted_alert_level === "LOW" ? (
                      <span className="rounded border border-line bg-inset px-1.5 py-0.5 text-[10px] text-muted">
                        低風險
                      </span>
                    ) : (
                      <span className="text-subtle">—</span>
                    )}
                  </td>
                  <td
                    className="py-2 pl-1.5 tabular-nums text-[10px] text-ink whitespace-nowrap"
                    title={item.parking_note || undefined}
                  >
                    {item.parking_spaces !== null &&
                    item.parking_spaces !== undefined ? (
                      <span>
                        {item.parking_spaces.toLocaleString("en-HK")}
                        {" / "}
                        {item.avg_parking_rent_hkd
                          ? `$${(item.avg_parking_rent_hkd / 1000).toFixed(1)}k`
                          : "—"}
                        {" / "}
                        <span
                          className={
                            item.avg_parking_price_hkd
                              ? "font-semibold text-accent-ask"
                              : "text-muted"
                          }
                        >
                          {item.avg_parking_price_hkd
                            ? `$${Math.round(
                                item.avg_parking_price_hkd / 10000
                              )}萬`
                            : "只租"}
                        </span>
                      </span>
                    ) : (
                      "—"
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
