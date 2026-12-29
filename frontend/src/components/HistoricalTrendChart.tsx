"use client";

import React, { useMemo, useState } from "react";
import { Info } from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  type TooltipProps,
  XAxis,
  YAxis,
} from "recharts";
import { useTheme } from "@/lib/theme-context";
import type {
  CCLType,
  HousingType,
  SmoothingMode,
  Timeframe,
  TrendsResponse,
} from "@/lib/types";

const DISTRICT_COLORS: Record<string, string> = {
  west_kowloon: "#15803d",
  tko: "#0284c7",
  tsing_yi: "#d97706",
  to_kwa_wan: "#6d28d9",
  hung_hom: "#e11d48",
  tsuen_wan: "#0e7490",
  kowloon_bay: "#db2777",
  sha_tin: "#4f46e5",
  taikoo: "#ea580c",
  cheung_sha_wan: "#65a30d",
  nam_cheong: "#0369a1",
  olympic: "#c026d3",
};

const DISTRICT_COLORS_DARK: Record<string, string> = {
  west_kowloon: "#4ade80",
  tko: "#38bdf8",
  tsing_yi: "#fbbf24",
  to_kwa_wan: "#a78bfa",
  hung_hom: "#fb7185",
  tsuen_wan: "#5eead4",
  kowloon_bay: "#f472b6",
  sha_tin: "#818cf8",
  taikoo: "#fb923c",
  cheung_sha_wan: "#a3e635",
  nam_cheong: "#60a5fa",
  olympic: "#e879f9",
};

const TIMEFRAMES: { value: Timeframe; label: string }[] = [
  { value: "30D", label: "30日" },
  { value: "90D", label: "90日" },
  { value: "6M", label: "6個月" },
  { value: "1Y", label: "1年" },
  { value: "ALL", label: "全部" },
];

const CCL_OPTIONS: { value: CCLType; label: string }[] = [
  { value: "CCL", label: "CCL 領先指數" },
  { value: "CCL_MASS", label: "CCL 大型屋苑" },
  { value: "CCL_HK_ISLAND", label: "CCL 港島" },
  { value: "CCL_KOWLOON", label: "CCL 九龍" },
  { value: "CCL_NT_EAST", label: "CCL 新界東" },
  { value: "CCL_NT_WEST", label: "CCL 新界西" },
];

type PriceMode = "tx" | "asking" | "both";
type ScaleMode = "psf" | "indexed";

interface Props {
  data: TrendsResponse | null;
  loading: boolean;
  timeframe: Timeframe;
  onTimeframeChange: (tf: Timeframe) => void;
  housingType: HousingType;
  onHousingTypeChange: (ht: HousingType) => void;
  smoothing: SmoothingMode;
  onSmoothingChange: (sm: SmoothingMode) => void;
  cclType: CCLType;
  onCclTypeChange: (ct: CCLType) => void;
}

function getCviZoneLabel(val: number): string {
  if (val >= 60) return "睇好";
  if (val >= 40) return "好淡分界";
  return "睇淡";
}

export default function HistoricalTrendChart({
  data,
  loading,
  timeframe,
  onTimeframeChange,
  housingType,
  onHousingTypeChange,
  smoothing,
  onSmoothingChange,
  cclType,
  onCclTypeChange,
}: Props) {
  const { isDarkLike, chartTheme } = useTheme();
  const [priceMode, setPriceMode] = useState<PriceMode>("tx");
  const [scaleMode, setScaleMode] = useState<ScaleMode>("psf");
  const [useMa7, setUseMa7] = useState<boolean>(true);
  const [showCcl, setShowCcl] = useState<boolean>(true);
  const [showCvi, setShowCvi] = useState<boolean>(true);
  const [showEpi, setShowEpi] = useState<boolean>(true);
  const [showHsi, setShowHsi] = useState<boolean>(false);
  const [selectedDistricts, setSelectedDistricts] = useState<string[]>([
    "west_kowloon",
    "tko",
    "tsing_yi",
    "to_kwa_wan",
    "hung_hom",
    "tsuen_wan",
    "kowloon_bay",
    "sha_tin",
    "taikoo",
    "cheung_sha_wan",
    "nam_cheong",
    "olympic",
  ]);

  const palette = isDarkLike ? DISTRICT_COLORS_DARK : DISTRICT_COLORS;

  const toggleDistrict = (code: string) => {
    setSelectedDistricts((prev) =>
      prev.includes(code)
        ? prev.length > 1
          ? prev.filter((c) => c !== code)
          : prev
        : [...prev, code]
    );
  };

  const districtsMeta = useMemo(
    () =>
      data?.districts_meta || [
        { code: "west_kowloon", name_zh: "四小龍", name_en: "West Kowloon" },
        { code: "tko", name_zh: "將軍澳", name_en: "Tseung Kwan O" },
        { code: "tsing_yi", name_zh: "青衣", name_en: "Tsing Yi" },
        { code: "to_kwa_wan", name_zh: "土瓜灣", name_en: "To Kwa Wan" },
        { code: "hung_hom", name_zh: "紅磡", name_en: "Hung Hom" },
        { code: "tsuen_wan", name_zh: "荃灣", name_en: "Tsuen Wan" },
        { code: "kowloon_bay", name_zh: "九龍灣", name_en: "Kowloon Bay" },
        { code: "sha_tin", name_zh: "沙田", name_en: "Sha Tin" },
        {
          code: "taikoo",
          name_zh: "太古／鰂魚涌",
          name_en: "Taikoo / Quarry Bay",
        },
        {
          code: "cheung_sha_wan",
          name_zh: "長沙灣",
          name_en: "Cheung Sha Wan",
        },
        {
          code: "nam_cheong",
          name_zh: "南昌",
          name_en: "Nam Cheong",
        },
        {
          code: "olympic",
          name_zh: "奧運",
          name_en: "Olympic",
        },
      ],
    [data?.districts_meta]
  );

  const series = useMemo(() => {
    const raw = data?.series || [];
    if (raw.length === 0) return raw;

    // First-point bases for normalized (base=100) district comparison mode
    const firstBase: Record<string, number> = {};
    const keysToBase: string[] = [];
    for (const d of districtsMeta) {
      keysToBase.push(
        `${d.code}_tx_psf`,
        `${d.code}_ma7_tx_psf`,
        `${d.code}_rolling30_tx_psf`,
        `${d.code}_asking_psf`,
        `${d.code}_ma7_asking_psf`,
        `${d.code}_rolling30_asking_psf`
      );
    }

    const enrichedRows = raw.map((row) => {
      const enriched: Record<string, string | number | null> = { ...row };
      for (const d of districtsMeta) {
        const rawAsk = row[`${d.code}_asking_psf`];
        const ma7Ask = row[`${d.code}_ma7_asking_psf`] ?? rawAsk ?? null;
        const r30Ask =
          row[`${d.code}_rolling30_asking_psf`] ?? ma7Ask ?? rawAsk ?? null;
        enriched[`${d.code}_ma7_asking_psf`] = ma7Ask;
        enriched[`${d.code}_rolling30_asking_psf`] = r30Ask;
      }
      for (const k of keysToBase) {
        if (firstBase[k] === undefined) {
          const v = enriched[k];
          if (typeof v === "number" && v > 0) {
            firstBase[k] = v;
          }
        }
      }
      return enriched;
    });

    if (scaleMode === "psf") {
      return enrichedRows;
    }

    return enrichedRows.map((row) => {
      const indexedRow: Record<string, string | number | null> = { ...row };
      for (const k of keysToBase) {
        const base = firstBase[k];
        const v = row[k];
        indexedRow[`${k}_idx`] =
          base && typeof v === "number" && v > 0
            ? Number(((v / base) * 100).toFixed(2))
            : null;
      }
      return indexedRow;
    });
  }, [data, districtsMeta, scaleMode]);

  const { askingDaysCount, firstAskingDate } = useMemo(() => {
    let count = 0;
    let firstDate: string | null = null;
    for (const row of series) {
      const hasAsk = selectedDistricts.some((code) => {
        const v =
          row[`${code}_rolling30_asking_psf`] ??
          row[`${code}_ma7_asking_psf`] ??
          row[`${code}_asking_psf`];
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
  }, [series, selectedDistricts]);

  const countNonNullPoints = (key: string) => {
    let n = 0;
    for (const row of series) {
      const v = row[key];
      if (typeof v === "number" && !Number.isNaN(v)) n += 1;
    }
    return n;
  };

  const hasCviData = useMemo(() => countNonNullPoints("cvi") > 0, [series]);
  const hasEpiData = useMemo(
    () => countNonNullPoints("epi_indexed") > 0,
    [series]
  );
  const hasHsiData = useMemo(
    () => countNonNullPoints("hsi_indexed") > 0,
    [series]
  );

  // Axis allocation:
  // - In "indexed" mode, Districts + CCL (indexed) + EPI (indexed) + HSI (indexed) all share the single visible left axis ("psf", formatted as Base-100).
  // - In "psf" mode, Districts use left visible axis ("psf", formatted as $k), while EPI/CCL/HSI (indexed) share a synchronized base-100 axis ("macro_idx").
  // - CVI ALWAYS uses its dedicated visible right Y-axis ("cvi", domain 0-100) with ReferenceLine at y=50.
  const cclAxisId = scaleMode === "indexed" ? "psf" : "macro_idx";
  const epiAxisId = scaleMode === "indexed" ? "psf" : "macro_idx";
  const hsiAxisId = scaleMode === "indexed" ? "psf" : "macro_idx";
  const showMacroRightAxis =
    scaleMode === "psf" &&
    !showCvi &&
    (showCcl || (showEpi && hasEpiData) || (showHsi && hasHsiData));
  const showCviRightAxis = showCvi && hasCviData;

  const cclLabel =
    CCL_OPTIONS.find((c) => c.value === cclType)?.label || "CCL 領先指數";

  const renderCustomTooltip = ({
    active,
    payload,
    label,
  }: TooltipProps<number | string, string>) => {
    if (!active || !payload || payload.length === 0) return null;
    const rawPoint = (payload[0]?.payload || {}) as Record<
      string,
      string | number | null
    >;

    const macroRows: {
      key: string;
      color: string;
      name: string;
      valueText: string;
    }[] = [];

    if (showCcl && typeof rawPoint.ccl_value === "number") {
      const idx =
        typeof rawPoint.ccl_indexed === "number" ? rawPoint.ccl_indexed : null;
      const pct = idx !== null ? idx - 100 : null;
      macroRows.push({
        key: "ccl",
        color: chartTheme.cclLineStroke,
        name: cclLabel,
        valueText: `${rawPoint.ccl_value.toFixed(2)}${
          pct !== null ? ` (${pct >= 0 ? "+" : ""}${pct.toFixed(1)}%)` : ""
        }`,
      });
    }

    if (showEpi && typeof rawPoint.epi === "number") {
      const idx =
        typeof rawPoint.epi_indexed === "number" ? rawPoint.epi_indexed : null;
      const pct = idx !== null ? idx - 100 : null;
      const eriStr =
        typeof rawPoint.eri === "number"
          ? ` · ERI ${rawPoint.eri.toFixed(2)}`
          : "";
      macroRows.push({
        key: "epi",
        color: chartTheme.epiLineStroke,
        name: "易發樓價指數 (EPI)",
        valueText: `${rawPoint.epi.toFixed(2)}${
          pct !== null ? ` (${pct >= 0 ? "+" : ""}${pct.toFixed(1)}%)` : ""
        }${eriStr}`,
      });
    }

    if (showCvi && typeof rawPoint.cvi === "number") {
      macroRows.push({
        key: "cvi",
        color: chartTheme.cviLineStroke,
        name: "中原估價指數 (CVI)",
        valueText: `${rawPoint.cvi.toFixed(2)} (${getCviZoneLabel(
          rawPoint.cvi
        )})`,
      });
    }

    if (showHsi && typeof rawPoint.hsi === "number") {
      const idx =
        typeof rawPoint.hsi_indexed === "number" ? rawPoint.hsi_indexed : null;
      const pct = idx !== null ? idx - 100 : null;
      macroRows.push({
        key: "hsi",
        color: chartTheme.hsiLineStroke,
        name: "恒生指數 (HSI)",
        valueText: `${Math.round(rawPoint.hsi).toLocaleString("en-HK")}${
          pct !== null ? ` (${pct >= 0 ? "+" : ""}${pct.toFixed(1)}%)` : ""
        }`,
      });
    }

    const districtEntries = payload.filter(
      (item) =>
        item.dataKey !== "ccl_indexed" &&
        item.dataKey !== "ccl_value" &&
        item.dataKey !== "epi_indexed" &&
        item.dataKey !== "hsi_indexed" &&
        item.dataKey !== "cvi" &&
        typeof item.value === "number" &&
        !Number.isNaN(item.value)
    );

    return (
      <div
        style={chartTheme.tooltipStyle}
        className="min-w-[230px] max-w-[320px] border px-3 py-2.5 text-xs"
      >
        <div className="mb-1.5 border-b border-line pb-1 font-semibold tabular-nums text-ink">
          {label}
        </div>

        {macroRows.length > 0 && (
          <div className="mb-1.5 space-y-1 border-b border-line pb-1.5">
            {macroRows.map((m) => (
              <div
                key={m.key}
                className="flex items-center justify-between gap-3"
              >
                <span className="inline-flex items-center gap-1.5 text-muted">
                  <span
                    className="h-2 w-2 rounded-full shrink-0"
                    style={{ backgroundColor: m.color }}
                  />
                  {m.name}
                </span>
                <span className="font-semibold tabular-nums text-ink whitespace-nowrap">
                  {m.valueText}
                </span>
              </div>
            ))}
          </div>
        )}

        <div className="space-y-0.5">
          {districtEntries.map((item) => {
            const num = Number(item.value);
            const rawKey = String(item.dataKey || "").replace(/_idx$/, "");
            const rawPsf = rawPoint[rawKey];
            const formatted =
              scaleMode === "indexed"
                ? `${num.toFixed(1)} (${num - 100 >= 0 ? "+" : ""}${(
                    num - 100
                  ).toFixed(1)}%)${
                    typeof rawPsf === "number"
                      ? ` · $${Math.round(rawPsf).toLocaleString("en-HK")}`
                      : ""
                  }`
                : `$${Math.round(num).toLocaleString("en-HK")}/呎`;
            return (
              <div
                key={String(item.dataKey)}
                className="flex items-center justify-between gap-3"
              >
                <span className="inline-flex items-center gap-1.5 truncate text-muted">
                  <span
                    className="h-2 w-2 rounded-full shrink-0"
                    style={{ backgroundColor: item.color || "#94a3b8" }}
                  />
                  <span className="truncate">{item.name}</span>
                </span>
                <span className="font-semibold tabular-nums text-ink whitespace-nowrap">
                  {formatted}
                </span>
              </div>
            );
          })}
        </div>
      </div>
    );
  };

  return (
    <section className="rounded-2xl border border-line bg-surface p-4 sm:p-6 shadow-sm">
      {/* Top Toolbar */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h2 className="text-lg font-bold text-ink">
            十二大目標分區歷史呎價走勢圖
          </h2>
          <p className="text-xs text-muted">
            對比實質成交實呎、放盤叫價、中原城市領先指數 (CCL)、易發樓價指數 (EPI) 及中原估價指數 (CVI)
          </p>
        </div>

        {/* Timeframe + Scale pills */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-line bg-inset p-1">
            {(
              [
                ["psf", "實呎 ($/呎)"],
                ["indexed", "基數=100 對比"],
              ] as [ScaleMode, string][]
            ).map(([val, lbl]) => (
              <button
                key={val}
                type="button"
                onClick={() => setScaleMode(val)}
                className={`rounded-md px-2.5 py-1 text-xs font-semibold transition whitespace-nowrap ${
                  scaleMode === val
                    ? "bg-surface text-ink border border-line shadow-sm"
                    : "text-muted hover:text-ink"
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>

          <div className="inline-flex rounded-lg border border-line bg-inset p-1">
            {TIMEFRAMES.map((tf) => (
              <button
                key={tf.value}
                type="button"
                onClick={() => onTimeframeChange(tf.value)}
                className={`rounded-md px-2.5 py-1 text-xs font-semibold transition ${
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
      </div>

      {/* Analytical Toggles Row */}
      <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-4 text-xs">
        <div className="inline-flex items-center rounded-lg border border-line bg-inset p-0.5">
          {[
            { id: "tx" as PriceMode, label: "成交實呎" },
            { id: "asking" as PriceMode, label: "放盤叫價" },
            { id: "both" as PriceMode, label: "成交 vs 叫價" },
          ].map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => setPriceMode(opt.id)}
              className={`rounded-md px-2.5 py-1 font-medium transition ${
                priceMode === opt.id
                  ? "bg-surface text-ink border border-line shadow-sm"
                  : "text-muted hover:text-ink"
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <div className="inline-flex items-center rounded-lg border border-line bg-inset p-0.5">
          {[
            { id: "PRIVATE" as HousingType, label: "私樓 (Private)" },
            { id: "HOS" as HousingType, label: "居屋 (HOS)" },
            { id: "ALL" as HousingType, label: "全部合併" },
          ].map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => onHousingTypeChange(opt.id)}
              className={`rounded-md px-2.5 py-1 font-medium transition ${
                housingType === opt.id
                  ? "bg-surface text-accent-ask border border-line shadow-sm"
                  : "text-muted hover:text-ink"
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <div className="inline-flex items-center rounded-lg border border-line bg-inset p-0.5">
          {(
            [
              ["30D", "30日滾動中位"],
              ["7D", "7日短期窗口"],
            ] as [SmoothingMode, string][]
          ).map(([val, lbl]) => (
            <button
              key={val}
              type="button"
              onClick={() => onSmoothingChange(val)}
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

        {smoothing === "7D" && (
          <button
            type="button"
            onClick={() => setUseMa7((v) => !v)}
            className={`rounded-lg border px-2.5 py-1.5 font-medium transition ${
              useMa7
                ? "border-emerald-600/35 bg-emerald-600/10 text-accent-up"
                : "border-line bg-inset text-muted"
            }`}
          >
            7D MA：{useMa7 ? "開" : "關"}
          </button>
        )}

        {/* Macro Index Overlay Toggles: CCL + EPI + CVI */}
        <div className="inline-flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setShowCcl((v) => !v)}
            className={`rounded-lg border px-2.5 py-1.5 font-medium transition whitespace-nowrap ${
              showCcl
                ? "border-amber-600/40 bg-amber-600/10 text-accent-warn"
                : "border-line bg-inset text-muted hover:text-ink"
            }`}
          >
            CCL：{showCcl ? "開" : "關"}
          </button>

          {showCcl && (
            <select
              aria-label="選擇 CCL 指數類別"
              value={cclType}
              onChange={(e) => onCclTypeChange(e.target.value as CCLType)}
              className="rounded-lg border border-line bg-inset px-2 py-1.5 text-xs text-accent-warn focus:border-line-strong focus:outline-none"
            >
              {CCL_OPTIONS.map((o) => (
                <option key={o.value} value={o.value} className="bg-surface text-ink">
                  {o.label}
                </option>
              ))}
            </select>
          )}

          <button
            type="button"
            aria-pressed={showEpi}
            onClick={() => setShowEpi((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 font-medium transition whitespace-nowrap ${
              showEpi
                ? "border-teal-600/40 bg-teal-600/10 text-teal-700 dark:text-teal-300"
                : "border-line bg-inset text-muted hover:text-ink"
            }`}
          >
            <span
              className="h-2 w-2 rounded-full"
              style={{ backgroundColor: chartTheme.epiLineStroke }}
            />
            對比易發指數 (EPI)
          </button>

          <button
            type="button"
            aria-pressed={showCvi}
            onClick={() => setShowCvi((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 font-medium transition whitespace-nowrap ${
              showCvi
                ? "border-purple-600/40 bg-purple-600/10 text-purple-700 dark:text-purple-300"
                : "border-line bg-inset text-muted hover:text-ink"
            }`}
          >
            <span
              className="h-2 w-2 rounded-full"
              style={{ backgroundColor: chartTheme.cviLineStroke }}
            />
            疊加 CVI (右軸)
          </button>

          <button
            type="button"
            aria-pressed={showHsi}
            onClick={() => setShowHsi((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 font-medium transition whitespace-nowrap ${
              showHsi
                ? "border-rose-600/40 bg-rose-600/10 text-rose-700 dark:text-rose-300"
                : "border-line bg-inset text-muted hover:text-ink"
            }`}
          >
            <span
              className="h-2 w-2 rounded-full"
              style={{ backgroundColor: chartTheme.hsiLineStroke }}
            />
            對比恒指 (HSI)
          </button>
        </div>
      </div>

      {/* Interactive District Filter Pills */}
      <div className="mt-3 flex flex-wrap items-center gap-1.5">
        <span className="text-xs text-subtle">顯示分區：</span>
        {districtsMeta.map((d) => {
          const active = selectedDistricts.includes(d.code);
          const color = palette[d.code] || "#94a3b8";
          return (
            <button
              key={d.code}
              type="button"
              onClick={() => toggleDistrict(d.code)}
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition ${
                active
                  ? "border-line-strong bg-inset text-ink"
                  : "border-line bg-canvas text-subtle opacity-55"
              }`}
            >
              <span
                className="h-2.5 w-2.5 rounded-full"
                style={{ backgroundColor: color }}
              />
              {d.name_zh}
            </button>
          );
        })}
      </div>

      {/* Accumulation Banner for Early Asking-Price Snapshots */}
      {(priceMode === "asking" || priceMode === "both") &&
        !loading &&
        askingDaysCount < 3 && (
          <div className="mt-3 flex items-start gap-2 rounded-xl border border-line bg-inset px-3.5 py-2.5 text-xs text-muted">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-accent-ask" />
            <span>
              註：放盤叫價自 {firstAskingDate} 起每日 08:30 自動累積（目前已累積{" "}
              <span className="font-semibold text-ink">{askingDaysCount}</span>{" "}
              日數據，圖表右側圓點為最新叫價中位，累積滿 2 日後將自動連成走勢線）。
            </span>
          </div>
        )}

      {/* Chart Canvas */}
      <div className="mt-5 h-[440px] w-full">
        {loading ? (
          <div className="flex h-full items-center justify-center text-sm text-muted">
            載入歷史走勢數據中...
          </div>
        ) : series.length === 0 ? (
          <div className="flex h-full items-center justify-center text-sm text-muted">
            所選條件下暫無歷史數據
          </div>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart
              data={series}
              margin={{
                top: 12,
                right: showCviRightAxis || showMacroRightAxis ? 18 : 10,
                left: 8,
                bottom: 5,
              }}
            >
              <CartesianGrid
                strokeDasharray="3 3"
                stroke={chartTheme.gridStroke}
              />
              <XAxis
                dataKey="date"
                stroke={chartTheme.axisStroke}
                tick={{ fontSize: 11, fill: chartTheme.tickFill }}
                tickFormatter={(v: string) => v.slice(5)}
                minTickGap={28}
              />
              <YAxis
                yAxisId="psf"
                stroke={chartTheme.axisStroke}
                tick={{ fontSize: 11, fill: chartTheme.tickFill }}
                domain={["auto", "auto"]}
                tickFormatter={(v: number) =>
                  scaleMode === "indexed"
                    ? `${v.toFixed(0)}`
                    : `$${(v / 1000).toFixed(1)}k`
                }
                width={56}
              />

              {/* Synchronized Base-100 Axis for CCL + EPI + HSI when left axis is in HKD/sqft mode */}
              {scaleMode === "psf" &&
                (showCcl ||
                  (showEpi && hasEpiData) ||
                  (showHsi && hasHsiData)) && (
                <YAxis
                  yAxisId="macro_idx"
                  orientation="right"
                  hide={!showMacroRightAxis}
                  stroke={chartTheme.cclLineStroke}
                  tick={{ fontSize: 11, fill: chartTheme.cclTickFill }}
                  domain={["dataMin - 1.5", "dataMax + 1.5"]}
                  tickFormatter={(v: number) => `${v.toFixed(0)}`}
                  width={showMacroRightAxis ? 46 : 0}
                />
              )}

              {/* Dedicated Right Y-Axis for CVI (0-100) */}
              {showCviRightAxis && (
                <YAxis
                  yAxisId="cvi"
                  orientation="right"
                  stroke={chartTheme.cviLineStroke}
                  tick={{ fontSize: 11, fill: chartTheme.cviTickFill }}
                  domain={[0, 100]}
                  ticks={[0, 20, 40, 50, 60, 80, 100]}
                  width={44}
                />
              )}

              {showCviRightAxis && (
                <ReferenceLine
                  yAxisId="cvi"
                  y={50}
                  stroke={chartTheme.cviRefStroke}
                  strokeDasharray="4 4"
                  strokeOpacity={0.75}
                  label={{
                    value: "CVI 50 好淡分界",
                    position: "insideTopRight",
                    fill: chartTheme.cviTickFill,
                    fontSize: 11,
                    fontWeight: 600,
                  }}
                />
              )}

              <Tooltip content={renderCustomTooltip} />
              <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />

              {districtsMeta
                .filter((d) => selectedDistricts.includes(d.code))
                .map((d) => {
                  const color = palette[d.code] || "#38bdf8";
                  const rawTxKey =
                    smoothing === "30D"
                      ? `${d.code}_rolling30_tx_psf`
                      : useMa7
                      ? `${d.code}_ma7_tx_psf`
                      : `${d.code}_tx_psf`;
                  const rawAskKey =
                    smoothing === "30D"
                      ? `${d.code}_rolling30_asking_psf`
                      : useMa7
                      ? `${d.code}_ma7_asking_psf`
                      : `${d.code}_asking_psf`;
                  const txKey =
                    scaleMode === "indexed" ? `${rawTxKey}_idx` : rawTxKey;
                  const askKey =
                    scaleMode === "indexed" ? `${rawAskKey}_idx` : rawAskKey;
                  const txLabel =
                    smoothing === "30D"
                      ? "30D成交"
                      : useMa7
                      ? "7D成交"
                      : "成交";
                  const askLabel =
                    smoothing === "30D"
                      ? "30D叫價"
                      : useMa7
                      ? "7D叫價"
                      : "叫價";

                  const lines: React.ReactNode[] = [];
                  if (priceMode === "tx" || priceMode === "both") {
                    const txCount = countNonNullPoints(txKey);
                    const txDot =
                      txCount >= 1 && txCount <= 3
                        ? { r: 4, strokeWidth: 2, fill: color }
                        : false;
                    lines.push(
                      <Line
                        key={txKey}
                        yAxisId="psf"
                        type="monotone"
                        dataKey={txKey}
                        name={`${d.name_zh} (${txLabel})`}
                        stroke={color}
                        strokeWidth={2}
                        dot={txDot}
                        activeDot={{ r: 4.5 }}
                        isAnimationActive={false}
                        connectNulls
                      />
                    );
                  }
                  if (priceMode === "asking" || priceMode === "both") {
                    const askCount = countNonNullPoints(askKey);
                    const askDot =
                      askCount >= 1 && askCount <= 3
                        ? { r: 4, strokeWidth: 2, fill: color }
                        : false;
                    lines.push(
                      <Line
                        key={askKey}
                        yAxisId="psf"
                        type="monotone"
                        dataKey={askKey}
                        name={`${d.name_zh} (${askLabel})`}
                        stroke={color}
                        strokeWidth={priceMode === "both" ? 1.5 : 2}
                        strokeDasharray={
                          priceMode === "both" ? "5 4" : undefined
                        }
                        dot={askDot}
                        activeDot={{ r: 4.5 }}
                        isAnimationActive={false}
                        connectNulls
                      />
                    );
                  }
                  return lines;
                })}

              {showCcl && (
                <Line
                  yAxisId={cclAxisId}
                  type="stepAfter"
                  dataKey="ccl_indexed"
                  name={`${cclLabel} (基數100)`}
                  stroke={chartTheme.cclLineStroke}
                  strokeWidth={2.2}
                  strokeDasharray="3 3"
                  dot={false}
                  isAnimationActive={false}
                  connectNulls
                />
              )}

              {showEpi && hasEpiData && (
                <Line
                  yAxisId={epiAxisId}
                  type="stepAfter"
                  dataKey="epi_indexed"
                  name="易發樓價指數 EPI (基數100)"
                  stroke={chartTheme.epiLineStroke}
                  strokeWidth={2.4}
                  dot={false}
                  activeDot={{ r: 4.5 }}
                  isAnimationActive={false}
                  connectNulls
                />
              )}

              {showCviRightAxis && (
                <Line
                  yAxisId="cvi"
                  type="stepAfter"
                  dataKey="cvi"
                  name="中原估價指數 CVI (右軸)"
                  stroke={chartTheme.cviLineStroke}
                  strokeWidth={2.2}
                  strokeDasharray="6 3"
                  dot={false}
                  activeDot={{ r: 4.5 }}
                  isAnimationActive={false}
                  connectNulls
                />
              )}

              {showHsi && hasHsiData && (
                <Line
                  yAxisId={hsiAxisId}
                  type="monotone"
                  dataKey="hsi_indexed"
                  name="恒生指數 HSI (基數100)"
                  stroke={chartTheme.hsiLineStroke}
                  strokeWidth={2}
                  strokeDasharray="4 2"
                  dot={false}
                  activeDot={{ r: 4.5 }}
                  isAnimationActive={false}
                  connectNulls
                />
              )}
            </LineChart>
          </ResponsiveContainer>
        )}
      </div>
    </section>
  );
}
