"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Building,
  Car,
  CheckCircle2,
  Compass,
  Filter,
  GraduationCap,
  Pencil,
  Train,
  Wrench,
  X,
} from "lucide-react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import TransactionTable from "@/components/TransactionTable";
import NotablePriceCuts from "@/components/NotablePriceCuts";
import EstateListingsDrawer from "@/components/EstateListingsDrawer";
import {
  fetchDistrictDrilldown,
  fetchDistrictPriceCuts,
  fetchDistrictTransactions,
  formatPct,
  formatPsf,
  patchEstateNotes,
  RENOVATION_STATUS_META,
} from "@/lib/api";
import { useColorScheme } from "@/lib/color-context";
import { useTheme } from "@/lib/theme-context";
import type {
  BedroomFilter,
  CCLType,
  DistrictDrilldownResponse,
  EstateCardData,
  HauntedAlertLevel,
  HousingType,
  PriceCutRecord,
  PriceCutSortBy,
  RenovationStatus,
  SortOrder,
  Timeframe,
  TransactionRecord,
  TxSortField,
} from "@/lib/types";

const CCL_OPTIONS: { value: CCLType; label: string }[] = [
  { value: "CCL_NT_WEST", label: "新界西指數 (CCL_NT_WEST)" },
  { value: "CCL_KOWLOON", label: "九龍區指數 (CCL_KOWLOON)" },
  { value: "CCL_NT_EAST", label: "新界東指數 (CCL_NT_EAST)" },
  { value: "CCL_HK_ISLAND", label: "港島區指數 (CCL_HK_ISLAND)" },
  { value: "CCL", label: "全港 CCL 領先指數" },
  { value: "CCL_MASS", label: "大型屋苑 (CCL Mass)" },
];

const ESTATE_PALETTE_PAPER = [
  "#15803d",
  "#0284c7",
  "#b45309",
  "#7c3aed",
  "#be123c",
  "#0f766e",
  "#db2777",
  "#4338ca",
  "#c2410c",
  "#047857",
  "#0369a1",
];

const ESTATE_PALETTE_DARK = [
  "#4ade80",
  "#38bdf8",
  "#fbbf24",
  "#a78bfa",
  "#fb7185",
  "#2dd4bf",
  "#f472b6",
  "#818cf8",
  "#fb923c",
  "#34d399",
  "#22d3ee",
];

const TIMEFRAMES: { value: Timeframe; label: string }[] = [
  { value: "30D", label: "30日" },
  { value: "90D", label: "90日" },
  { value: "6M", label: "6個月" },
  { value: "1Y", label: "1年" },
  { value: "ALL", label: "全部" },
];

export default function DistrictDetailPage() {
  const params = useParams<{ code: string }>();
  const districtCode = params.code || "west_kowloon";
  const { getBadgeClasses, getDeltaClasses } = useColorScheme();
  const { isDarkLike, chartTheme } = useTheme();

  const [timeframe, setTimeframe] = useState<Timeframe>("90D");
  const [housingType, setHousingType] = useState<HousingType>("ALL");
  const [subDistrict, setSubDistrict] = useState<string>("");
  const [selectedEstate, setSelectedEstate] = useState<string>("");
  const [bedroomFilter, setBedroomFilter] = useState<BedroomFilter>("ALL");
  const [priceCutSortBy, setPriceCutSortBy] =
    useState<PriceCutSortBy>("cut_pct_desc");
  const [txMinArea, setTxMinArea] = useState<number>(150);
  const [txMaxArea, setTxMaxArea] = useState<number>(1500);
  const [txBedrooms, setTxBedrooms] = useState<BedroomFilter>("ALL");
  const [txSortBy, setTxSortBy] = useState<TxSortField>("tx_date");
  const [txSortOrder, setTxSortOrder] = useState<SortOrder>("desc");
  const [chartMetric, setChartMetric] = useState<
    "rolling30_tx_psf" | "ma7_tx_psf" | "asking_psf"
  >("rolling30_tx_psf");
  const [showCcl, setShowCcl] = useState<boolean>(true);
  const [selectedCclType, setSelectedCclType] = useState<CCLType | "">("");

  const [detail, setDetail] = useState<DistrictDrilldownResponse | null>(null);
  const [transactions, setTransactions] = useState<TransactionRecord[]>([]);
  const [priceCuts, setPriceCuts] = useState<PriceCutRecord[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadingTables, setLoadingTables] = useState<boolean>(true);

  // Active Listings Slide-Over Drawer State
  const [listingsDrawerEstate, setListingsDrawerEstate] =
    useState<EstateCardData | null>(null);

  // Inline Due-Diligence Edit Modal State
  const [editingEstate, setEditingEstate] = useState<EstateCardData | null>(null);
  const [editRenoStatus, setEditRenoStatus] = useState<RenovationStatus>("NOT_DUE");
  const [editRenoNote, setEditRenoNote] = useState<string>("");
  const [editMgmtFee, setEditMgmtFee] = useState<string>("");
  const [editMgmtYoy, setEditMgmtYoy] = useState<string>("");
  const [editMgmtNote, setEditMgmtNote] = useState<string>("");
  const [editHauntedLevel, setEditHauntedLevel] = useState<HauntedAlertLevel>("LOW");
  const [editHauntedNote, setEditHauntedNote] = useState<string>("");
  const [editParkingSpaces, setEditParkingSpaces] = useState<string>("");
  const [editParkingRent, setEditParkingRent] = useState<string>("");
  const [editParkingPrice, setEditParkingPrice] = useState<string>("");
  const [editParkingNote, setEditParkingNote] = useState<string>("");
  const [savingNotes, setSavingNotes] = useState<boolean>(false);

  const openEditModal = (est: EstateCardData) => {
    setEditingEstate(est);
    setEditRenoStatus((est.renovation_status as RenovationStatus) || "NOT_DUE");
    setEditRenoNote(est.renovation_note || "");
    setEditMgmtFee(
      est.avg_mgmt_fee_psf !== null && est.avg_mgmt_fee_psf !== undefined
        ? String(est.avg_mgmt_fee_psf)
        : ""
    );
    setEditMgmtYoy(
      est.mgmt_fee_yoy_pct !== null && est.mgmt_fee_yoy_pct !== undefined
        ? String(est.mgmt_fee_yoy_pct)
        : ""
    );
    setEditMgmtNote(est.mgmt_fee_note || "");
    setEditHauntedLevel((est.haunted_alert_level as HauntedAlertLevel) || "LOW");
    setEditHauntedNote(est.haunted_note || "");
    setEditParkingSpaces(
      est.parking_spaces !== null && est.parking_spaces !== undefined
        ? String(est.parking_spaces)
        : ""
    );
    setEditParkingRent(
      est.avg_parking_rent_hkd !== null && est.avg_parking_rent_hkd !== undefined
        ? String(est.avg_parking_rent_hkd)
        : ""
    );
    setEditParkingPrice(
      est.avg_parking_price_hkd !== null && est.avg_parking_price_hkd !== undefined
        ? String(est.avg_parking_price_hkd)
        : ""
    );
    setEditParkingNote(est.parking_note || "");
  };

  const handleSaveNotes = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingEstate) return;
    setSavingNotes(true);
    try {
      await patchEstateNotes(editingEstate.estate_code, {
        renovation_status: editRenoStatus,
        renovation_note: editRenoNote.trim() || null,
        avg_mgmt_fee_psf: editMgmtFee ? Number(editMgmtFee) : null,
        mgmt_fee_yoy_pct: editMgmtYoy ? Number(editMgmtYoy) : null,
        mgmt_fee_note: editMgmtNote.trim() || null,
        haunted_alert_level: editHauntedLevel,
        haunted_note: editHauntedNote.trim() || null,
        parking_spaces: editParkingSpaces ? Number(editParkingSpaces) : null,
        avg_parking_rent_hkd: editParkingRent ? Number(editParkingRent) : null,
        avg_parking_price_hkd: editParkingPrice ? Number(editParkingPrice) : null,
        parking_note: editParkingNote.trim() || null,
      });
      setEditingEstate(null);
      await loadDrilldown();
    } finally {
      setSavingNotes(false);
    }
  };

  useEffect(() => {
    setSubDistrict("");
    setSelectedEstate("");
    setBedroomFilter("ALL");
    setPriceCutSortBy("cut_pct_desc");
    setTxMinArea(150);
    setTxMaxArea(1500);
    setTxBedrooms("ALL");
    setTxSortBy("tx_date");
    setTxSortOrder("desc");
    setHousingType("ALL");
    setSelectedCclType("");
  }, [districtCode]);

  const loadDrilldown = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchDistrictDrilldown(
        districtCode,
        timeframe,
        housingType,
        subDistrict || undefined,
        selectedCclType || undefined
      );
      setDetail(data);
    } finally {
      setLoading(false);
    }
  }, [districtCode, timeframe, housingType, subDistrict, selectedCclType]);

  const loadTables = useCallback(async () => {
    setLoadingTables(true);
    try {
      const [txRes, pcRes] = await Promise.all([
        fetchDistrictTransactions(districtCode, {
          estateCode: selectedEstate || undefined,
          housingType,
          subDistrict: subDistrict || undefined,
          minArea: txMinArea,
          maxArea: txMaxArea,
          bedrooms: txBedrooms,
          sortBy: txSortBy,
          sortOrder: txSortOrder,
          limit: 40,
        }),
        fetchDistrictPriceCuts(districtCode, {
          estateCode: selectedEstate || undefined,
          housingType,
          subDistrict: subDistrict || undefined,
          bedrooms: bedroomFilter,
          sortBy: priceCutSortBy,
          limit: 30,
        }),
      ]);
      setTransactions(txRes.items);
      setPriceCuts(pcRes.items);
    } finally {
      setLoadingTables(false);
    }
  }, [
    districtCode,
    selectedEstate,
    housingType,
    subDistrict,
    bedroomFilter,
    priceCutSortBy,
    txMinArea,
    txMaxArea,
    txBedrooms,
    txSortBy,
    txSortOrder,
  ]);

  useEffect(() => {
    loadDrilldown();
  }, [loadDrilldown]);

  useEffect(() => {
    loadTables();
  }, [loadTables]);

  const estates = detail?.estates || [];
  const palette = isDarkLike ? ESTATE_PALETTE_DARK : ESTATE_PALETTE_PAPER;

  return (
    <div className="space-y-6">
      {/* Header & Filters */}
      <div className="rounded-2xl border border-line bg-surface p-4 sm:p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <Link
              href="/"
              className="inline-flex items-center gap-1 text-xs text-muted hover:text-accent-up transition"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              返回主頁一覽
            </Link>
            <h1 className="mt-1 text-2xl font-bold text-ink">
              {detail?.district_name_zh || districtCode} — 分區屋苑明細
            </h1>
            <p className="text-xs text-muted">
              {detail?.district_name_en} • 共追蹤 {estates.length} 個指標屋苑
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="inline-flex rounded-lg border border-line bg-inset p-0.5">
              {(
                [
                  ["ALL", "全部屋苑"],
                  ["PRIVATE", "私樓 (Private)"],
                  ["HOS", "居屋 (HOS)"],
                ] as [HousingType, string][]
              ).map(([ht, label]) => (
                <button
                  key={ht}
                  type="button"
                  onClick={() => {
                    setHousingType(ht);
                    setSelectedEstate("");
                  }}
                  className={`rounded-md px-2.5 py-1 font-medium transition ${
                    housingType === ht
                      ? "bg-surface text-accent-up border border-line shadow-sm"
                      : "text-muted hover:text-ink"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            <div className="inline-flex rounded-lg border border-line bg-inset p-0.5">
              {TIMEFRAMES.map((tf) => (
                <button
                  key={tf.value}
                  type="button"
                  onClick={() => setTimeframe(tf.value)}
                  className={`rounded-md px-2 py-1 font-medium transition ${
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

        {/* Sub-district breakdown cards (TKO) */}
        {detail?.sub_districts && detail.sub_districts.length > 0 && (
          <div className="mt-4 border-t border-line pt-4">
            <div className="mb-2 flex items-center justify-between text-xs">
              <span className="font-semibold text-ink">
                子分區板塊比較（點擊篩選子分區屋苑）：
              </span>
              {subDistrict && (
                <button
                  type="button"
                  onClick={() => {
                    setSubDistrict("");
                    setSelectedEstate("");
                  }}
                  className="text-accent-up hover:underline"
                >
                  重設顯示全將軍澳
                </button>
              )}
            </div>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {detail.sub_districts.map((sd) => {
                const active = subDistrict === sd.sub_district_code;
                return (
                  <button
                    key={sd.sub_district_code}
                    type="button"
                    onClick={() => {
                      setSubDistrict(active ? "" : sd.sub_district_code);
                      setSelectedEstate("");
                    }}
                    className={`rounded-xl border p-3 text-left transition ${
                      active
                        ? "border-emerald-600/60 bg-emerald-600/10"
                        : "border-line bg-inset hover:border-line-strong"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-sm text-ink">
                        {sd.sub_district_name_zh}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${getBadgeClasses(
                          sd.trend_direction
                        )}`}
                      >
                        {sd.trend_label_zh}
                      </span>
                    </div>
                    <div className="mt-2 flex items-baseline justify-between">
                      <span className="text-base font-bold tabular-nums text-ink">
                        {formatPsf(sd.median_tx_psf)}
                      </span>
                      <span
                        className={`text-xs font-semibold tabular-nums ${getDeltaClasses(
                          sd.change_30d_pct
                        )}`}
                      >
                        30日 {formatPct(sd.change_30d_pct)}
                      </span>
                    </div>
                    <div className="mt-1 text-[11px] text-muted">
                      叫價 {formatPsf(sd.median_asking_psf)} • 減價盤{" "}
                      {sd.price_cut_ratio.toFixed(1)}%
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* Estate-Level Multi-Line Price Trend Chart with CCL Benchmark Overlay */}
      <section className="rounded-2xl border border-line bg-surface p-4 sm:p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <div>
            <h2 className="text-base font-bold text-ink">
              屋苑呎價走勢對比圖
            </h2>
            <p className="text-xs text-muted">
              比較區內各指標屋苑之歷史呎價軌跡，並可疊加中原城市領先指數 (CCL) 對比
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <div className="inline-flex rounded-lg border border-line bg-inset p-0.5">
              <button
                type="button"
                onClick={() => setChartMetric("rolling30_tx_psf")}
                className={`rounded-md px-2.5 py-1 font-medium transition ${
                  chartMetric === "rolling30_tx_psf"
                    ? "bg-surface text-accent-up border border-line shadow-sm"
                    : "text-muted hover:text-ink"
                }`}
              >
                30日滾動中位成交
              </button>
              <button
                type="button"
                onClick={() => setChartMetric("ma7_tx_psf")}
                className={`rounded-md px-2.5 py-1 font-medium transition ${
                  chartMetric === "ma7_tx_psf"
                    ? "bg-surface text-accent-up border border-line shadow-sm"
                    : "text-muted hover:text-ink"
                }`}
              >
                7日移動平均成交
              </button>
              <button
                type="button"
                onClick={() => setChartMetric("asking_psf")}
                className={`rounded-md px-2.5 py-1 font-medium transition ${
                  chartMetric === "asking_psf"
                    ? "bg-surface text-accent-ask border border-line shadow-sm"
                    : "text-muted hover:text-ink"
                }`}
              >
                放盤叫價實呎
              </button>
            </div>

            <div className="inline-flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setShowCcl((v) => !v)}
                className={`rounded-lg border px-2.5 py-1.5 font-medium transition ${
                  showCcl
                    ? "border-amber-600/35 bg-amber-600/10 text-accent-warn"
                    : "border-line bg-inset text-muted"
                }`}
              >
                CCL 指數對比：{showCcl ? "開" : "關"}
              </button>

              {showCcl && (
                <select
                  aria-label="選擇分區對比 CCL 指數"
                  value={
                    selectedCclType ||
                    detail?.active_ccl_type ||
                    detail?.ccl_benchmark ||
                    "CCL"
                  }
                  onChange={(e) =>
                    setSelectedCclType(e.target.value as CCLType)
                  }
                  className="rounded-lg border border-line bg-inset px-2.5 py-1.5 text-xs text-accent-warn focus:border-line-strong focus:outline-none"
                >
                  {CCL_OPTIONS.map((opt) => (
                    <option
                      key={opt.value}
                      value={opt.value}
                      className="bg-surface text-ink"
                    >
                      {opt.label}
                    </option>
                  ))}
                </select>
              )}
            </div>
          </div>
        </div>

        <div className="mt-4 h-[370px] w-full">
          {loading ? (
            <div className="flex h-full items-center justify-center text-xs text-muted">
              載入屋苑走勢中...
            </div>
          ) : !detail?.series || detail.series.length === 0 ? (
            <div className="flex h-full items-center justify-center text-xs text-subtle">
              暫無符合條件的屋苑走勢數據
            </div>
          ) : (
            <ResponsiveContainer width="100%" height="100%">
              <LineChart
                data={detail.series}
                margin={{ top: 8, right: showCcl ? 16 : 12, left: 8, bottom: 4 }}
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
                  yAxisId="left"
                  stroke={chartTheme.axisStroke}
                  tick={{ fontSize: 11, fill: chartTheme.tickFill }}
                  domain={["auto", "auto"]}
                  tickFormatter={(v: number) => `$${(v / 1000).toFixed(1)}k`}
                  width={56}
                />
                {showCcl && (
                  <YAxis
                    yAxisId="right"
                    orientation="right"
                    stroke={chartTheme.cclLineStroke}
                    tick={{ fontSize: 11, fill: chartTheme.cclTickFill }}
                    domain={["auto", "auto"]}
                    width={48}
                  />
                )}
                <Tooltip
                  contentStyle={chartTheme.tooltipStyle}
                  formatter={(value: unknown, name: string) => {
                    const num = typeof value === "number" ? value : Number(value);
                    if (Number.isNaN(num)) return ["—", name];
                    if (name.includes("CCL") || name.includes("指數")) {
                      return [num.toFixed(2), name];
                    }
                    return [`$${Math.round(num).toLocaleString("en-HK")}/呎`, name];
                  }}
                />
                <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
                {estates
                  .filter(
                    (e) => !selectedEstate || e.estate_code === selectedEstate
                  )
                  .map((est, idx) => {
                    const key = `${est.estate_code}_${chartMetric}`;
                    const strokeColor = palette[idx % palette.length];
                    let ptCount = 0;
                    for (const row of detail.series) {
                      const v = row[key];
                      if (typeof v === "number" && !Number.isNaN(v)) ptCount += 1;
                    }
                    const dotProp =
                      ptCount >= 1 && ptCount <= 3
                        ? { r: 4, strokeWidth: 2, fill: strokeColor }
                        : false;
                    return (
                      <Line
                        key={est.estate_code}
                        yAxisId="left"
                        type="monotone"
                        dataKey={key}
                        name={`${est.estate_name_zh}${
                          est.housing_type === "HOS" ? " (居屋)" : ""
                        }`}
                        stroke={strokeColor}
                        strokeWidth={2.2}
                        dot={dotProp}
                        activeDot={{ r: 5 }}
                        isAnimationActive={false}
                        connectNulls
                      />
                    );
                  })}
                {showCcl && (
                  <Line
                    yAxisId="right"
                    type="stepAfter"
                    dataKey="ccl_value"
                    name={`${detail.ccl_label_zh || "CCL 指數"} (右軸)`}
                    stroke={chartTheme.cclLineStroke}
                    strokeWidth={2}
                    strokeDasharray="3 3"
                    dot={false}
                    isAnimationActive={false}
                    connectNulls
                  />
                )}
              </LineChart>
            </ResponsiveContainer>
          )}
        </div>
      </section>

      {/* Estate Cards Selector */}
      <section>
        <div className="mb-3 flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm font-bold text-ink">
            <Building className="h-4 w-4 text-accent-up" />
            <span>指標屋苑即時行情（點擊屋苑查看現時放盤）</span>
          </div>
          {selectedEstate && (
            <button
              type="button"
              onClick={() => setSelectedEstate("")}
              className="inline-flex items-center gap-1 rounded-lg bg-emerald-600/10 border border-emerald-600/30 px-2.5 py-1 text-xs font-medium text-accent-up hover:bg-emerald-600/20"
            >
              <Filter className="h-3 w-3" />
              清除屋苑篩選（顯示全區）
            </button>
          )}
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {estates.map((est) => {
            const isSelected = selectedEstate === est.estate_code;
            return (
              <div
                key={est.estate_code}
                role="button"
                tabIndex={0}
                onClick={() => setListingsDrawerEstate(est)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    setListingsDrawerEstate(est);
                  }
                }}
                className={`group cursor-pointer flex flex-col justify-between rounded-xl border p-4 text-left transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ask/50 focus-visible:ring-offset-2 focus-visible:ring-offset-canvas ${
                  isSelected
                    ? "border-accent-up/70 bg-accent-up/5 ring-1 ring-accent-up/30"
                    : "border-line bg-surface hover:border-line-strong hover:bg-hover/25"
                }`}
              >
                <div>
                  {/* 1. Header: Estate Identity + Trend Pill */}
                  <div className="flex items-start justify-between gap-2.5">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="font-bold text-base leading-snug text-ink group-hover:text-accent-up transition-colors duration-150">
                          {est.estate_name_zh}
                        </span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                            est.housing_type === "HOS"
                              ? "bg-amber-600/12 text-accent-warn border border-amber-600/25"
                              : "bg-inset text-muted border border-line"
                          }`}
                        >
                          {est.housing_type === "HOS" ? "居屋" : "私樓"}
                        </span>
                        {est.sub_district_name_zh && (
                          <span className="rounded bg-sky-600/10 px-1.5 py-0.5 text-[11px] font-medium text-accent-ask">
                            {est.sub_district_name_zh}
                          </span>
                        )}
                      </div>
                      <div className="mt-0.5 text-xs text-muted truncate">
                        {est.estate_name_en}
                        {est.developer ? ` · ${est.developer}` : ""}
                      </div>
                    </div>

                    <span
                      className={`shrink-0 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold ${getBadgeClasses(
                        est.trend_direction
                      )}`}
                    >
                      {est.trend_label_zh}
                    </span>
                  </div>

                  {/* 2. Flat Spec Metadata Line (no multi-pill clutter) */}
                  <div className="mt-2.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
                    {est.completion_year &&
                      est.building_age !== null &&
                      est.building_age !== undefined && (
                        <span className="font-medium text-ink tabular-nums">
                          {est.building_age}年樓齡 ({est.completion_year})
                        </span>
                      )}
                    {est.school_net && (
                      <span className="inline-flex items-center gap-1 font-medium text-accent-ask">
                        <GraduationCap className="h-3.5 w-3.5 shrink-0" />
                        {est.school_net}
                      </span>
                    )}
                    {est.total_units ? (
                      <span className="tabular-nums text-subtle">
                        {est.total_units.toLocaleString("en-HK")} 伙
                      </span>
                    ) : null}
                  </div>

                  {est.mtr_station && (
                    <div className="mt-1 flex items-center gap-1.5 text-xs text-muted">
                      <Train className="h-3.5 w-3.5 shrink-0 text-accent-up" />
                      <span className="truncate">{est.mtr_station}</span>
                    </div>
                  )}

                  {/* 3. Flat Price Anchor (aligned with DistrictSummaryCard visual language) */}
                  <div className="mt-3 border-t border-line pt-3">
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="text-xs font-medium text-muted">
                        成交實呎中位
                      </span>
                      <span
                        className={`text-xs font-bold tabular-nums ${getDeltaClasses(
                          est.change_30d_pct
                        )}`}
                      >
                        30日 {formatPct(est.change_30d_pct)}
                      </span>
                    </div>

                    <div className="mt-0.5 flex items-baseline justify-between gap-2">
                      <span className="text-xl font-bold tracking-tight tabular-nums text-ink">
                        {formatPsf(est.median_tx_psf)}
                      </span>
                      <span className="text-xs tabular-nums text-subtle">
                        近30日 {est.tx_count_30d} 宗
                      </span>
                    </div>

                    <div className="mt-2 flex items-baseline justify-between gap-2 text-xs">
                      <div className="flex items-baseline gap-1.5 min-w-0">
                        <span className="text-muted whitespace-nowrap">放盤叫價</span>
                        <span className="font-semibold tabular-nums text-accent-ask whitespace-nowrap">
                          {formatPsf(est.median_asking_psf)}
                        </span>
                        {est.asking_spread_pct !== null &&
                          est.asking_spread_pct !== undefined && (
                            <span className="tabular-nums text-subtle whitespace-nowrap">
                              ({formatPct(est.asking_spread_pct)})
                            </span>
                          )}
                      </div>
                      <span className="tabular-nums text-subtle whitespace-nowrap shrink-0">
                        {est.active_listing_count}盤 · 減價{est.price_cut_ratio.toFixed(0)}%
                      </span>
                    </div>
                  </div>
                </div>

                {/* 4. Flat Hairline-Divided Due-Diligence Notes (zero nested boxes) */}
                <div className="mt-3 space-y-2 border-t border-line pt-2.5 text-xs">
                  {(est.recommended_blocks || est.recommended_orientation) && (
                    <div
                      className="flex items-start gap-1.5 leading-snug"
                      title={est.recommended_orientation || undefined}
                    >
                      <Compass className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent-up" />
                      <div className="min-w-0 flex-1">
                        {est.recommended_blocks && (
                          <span className="font-semibold text-ink mr-1.5">
                            {est.recommended_blocks}
                          </span>
                        )}
                        {est.recommended_orientation && (
                          <span className="text-muted line-clamp-1">
                            {est.recommended_orientation}
                          </span>
                        )}
                      </div>
                    </div>
                  )}

                  {/* Renovation + Edit Trigger */}
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 min-w-0">
                      <Wrench className="h-3.5 w-3.5 shrink-0 text-subtle" />
                      {est.renovation_status && (
                        <span
                          className={`shrink-0 rounded border px-1.5 py-0.5 text-[11px] font-semibold ${
                            RENOVATION_STATUS_META[est.renovation_status]
                              .badgeClass
                          }`}
                        >
                          {RENOVATION_STATUS_META[est.renovation_status].label}
                        </span>
                      )}
                      {est.renovation_note && (
                        <span
                          className="truncate text-[11px] text-muted"
                          title={est.renovation_note}
                        >
                          {est.renovation_note}
                        </span>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        openEditModal(est);
                      }}
                      className="shrink-0 inline-flex items-center gap-1 rounded-md border border-line bg-inset/60 px-2 py-0.5 text-[11px] font-medium text-muted hover:border-line-strong hover:text-ink transition-colors"
                    >
                      <Pencil className="h-2.5 w-2.5" />
                      編輯備註
                    </button>
                  </div>

                  {/* Management Fee */}
                  {est.avg_mgmt_fee_psf !== null &&
                    est.avg_mgmt_fee_psf !== undefined && (
                      <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[11px]">
                        <span className="font-semibold text-ink tabular-nums">
                          管理費 ~${est.avg_mgmt_fee_psf.toFixed(1)}/呎
                        </span>
                        {est.mgmt_fee_yoy_pct !== null &&
                          est.mgmt_fee_yoy_pct !== undefined && (
                            <span className="text-accent-warn font-medium tabular-nums">
                              +{est.mgmt_fee_yoy_pct.toFixed(1)}%/年
                            </span>
                          )}
                        <span className="text-subtle tabular-nums">
                          · 500呎約$
                          {Math.round(est.avg_mgmt_fee_psf * 500).toLocaleString(
                            "en-HK"
                          )}
                          /月
                        </span>
                      </div>
                    )}

                  {/* Compact Carpark Row */}
                  {est.parking_spaces !== null &&
                    est.parking_spaces !== undefined && (
                      <div
                        className="flex items-center justify-between gap-1.5 text-[11px] text-ink"
                        title={est.parking_note || undefined}
                      >
                        <span className="flex items-center gap-1.5 min-w-0 truncate tabular-nums">
                          <Car className="h-3.5 w-3.5 shrink-0 text-subtle" />
                          <span className="truncate">
                            {est.parking_spaces.toLocaleString("en-HK")}車位
                            {est.total_units && est.parking_spaces > 0
                              ? ` (1:${(
                                  est.total_units / est.parking_spaces
                                ).toFixed(1)})`
                              : ""}
                            {est.avg_parking_rent_hkd
                              ? ` · 租~$${est.avg_parking_rent_hkd.toLocaleString(
                                  "en-HK"
                                )}`
                              : ""}
                            {" · "}
                            <span
                              className={
                                est.avg_parking_price_hkd
                                  ? "font-semibold text-accent-ask"
                                  : "text-muted"
                              }
                            >
                              {est.avg_parking_price_hkd
                                ? `售~$${Math.round(
                                    est.avg_parking_price_hkd / 10000
                                  )}萬`
                                : "只租不賣"}
                            </span>
                          </span>
                        </span>
                        <span
                          className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-semibold whitespace-nowrap ${
                            est.parking_data_source === "LIVE"
                              ? "border-emerald-600/35 bg-emerald-600/10 text-accent-up"
                              : est.parking_data_source === "MANUAL"
                              ? "border-sky-600/35 bg-sky-600/10 text-accent-ask"
                              : "border-line bg-inset/60 text-muted"
                          }`}
                        >
                          {est.parking_data_source === "LIVE"
                            ? `實盤(${
                                (est.parking_live_rent_count || 0) +
                                (est.parking_live_sale_count || 0)
                              })`
                            : est.parking_data_source === "MANUAL"
                            ? "手動"
                            : "參考"}
                        </span>
                      </div>
                    )}

                  {/* Slim Single-Line X宅 Alert Row (Lucide icons, zero emoji) */}
                  <div className="flex items-center gap-1.5 pt-0.5 text-[11px] min-w-0">
                    <span
                      className={`shrink-0 inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-semibold whitespace-nowrap ${
                        est.haunted_alert_level === "HIGH"
                          ? "border-red-600/35 bg-red-600/10 text-accent-down"
                          : est.haunted_alert_level === "MODERATE"
                          ? "border-amber-600/35 bg-amber-600/10 text-accent-warn"
                          : "border-line bg-inset/60 text-muted"
                      }`}
                    >
                      {est.haunted_alert_level === "HIGH" ||
                      est.haunted_alert_level === "MODERATE" ? (
                        <AlertTriangle className="h-3 w-3 shrink-0" />
                      ) : (
                        <CheckCircle2 className="h-3 w-3 shrink-0" />
                      )}
                      {est.haunted_alert_level === "HIGH"
                        ? "X宅：高度留意"
                        : est.haunted_alert_level === "MODERATE"
                        ? "X宅：中度留意"
                        : "X宅：低風險"}
                    </span>
                    {est.haunted_note && (
                      <span
                        className="min-w-0 flex-1 truncate text-muted"
                        title={est.haunted_note}
                      >
                        {est.haunted_note}
                      </span>
                    )}
                    {est.estate_haunted_count_30d &&
                    est.estate_haunted_count_30d > 0 ? (
                      <span className="shrink-0 rounded bg-red-600/15 border border-red-600/30 px-1.5 py-0.5 font-semibold text-accent-down whitespace-nowrap tabular-nums">
                        {est.estate_haunted_count_30d} 宗低水
                      </span>
                    ) : null}
                  </div>

                  {/* Card Footer Action Bar: Active Listings Pill + Optional Table Filter */}
                  <div className="flex items-center justify-between gap-2 border-t border-line pt-2.5">
                    <span className="inline-flex items-center gap-1 rounded-full border border-sky-600/30 bg-sky-600/10 px-2.5 py-1 text-xs font-semibold tabular-nums text-accent-ask group-hover:bg-sky-600/20 group-hover:border-sky-600/45 transition-colors">
                      現時放盤 {est.active_listing_count} 盤
                      <ArrowRight className="h-3.5 w-3.5 transition-transform duration-150 group-hover:translate-x-0.5" />
                    </span>

                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setSelectedEstate(isSelected ? "" : est.estate_code);
                      }}
                      className={`inline-flex items-center gap-1 rounded-md border px-2 py-1 text-[11px] font-medium transition-colors ${
                        isSelected
                          ? "border-emerald-600/40 bg-emerald-600/12 text-accent-up"
                          : "border-line bg-inset/60 text-muted hover:border-line-strong hover:text-ink"
                      }`}
                    >
                      <Filter className="h-3 w-3" />
                      {isSelected ? "已篩選成交" : "篩選成交"}
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Bottom Split: Recent Transactions (8) & Notable Price Cuts (4) */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12 items-start">
        <div className="min-w-0 xl:col-span-8">
          <TransactionTable
            items={transactions}
            loading={loadingTables}
            minArea={txMinArea}
            maxArea={txMaxArea}
            onAreaChange={(min, max) => {
              setTxMinArea(min);
              setTxMaxArea(max);
            }}
            bedroomFilter={txBedrooms}
            onBedroomFilterChange={setTxBedrooms}
            sortBy={txSortBy}
            sortOrder={txSortOrder}
            onSortChange={(field, order) => {
              setTxSortBy(field);
              setTxSortOrder(order);
            }}
          />
        </div>
        <div className="min-w-0 xl:col-span-4">
          <NotablePriceCuts
            items={priceCuts}
            loading={loadingTables}
            bedroomFilter={bedroomFilter}
            onBedroomFilterChange={setBedroomFilter}
            sortBy={priceCutSortBy}
            onSortByChange={setPriceCutSortBy}
          />
        </div>
      </div>
      {/* Inline Due-Diligence Edit Modal */}
      {editingEstate && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs"
          onClick={() => setEditingEstate(null)}
        >
          <div
            className="w-full max-w-lg rounded-2xl border border-line bg-surface p-5 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-line pb-3">
              <div>
                <h3 className="text-base font-bold text-ink">
                  編輯屋苑備註 — {editingEstate.estate_name_zh}
                </h3>
                <p className="text-xs text-muted">
                  更新大維修進度、實地睇樓管理費或X宅黑名單備忘（即時寫入 SQLite）
                </p>
              </div>
              <button
                type="button"
                onClick={() => setEditingEstate(null)}
                aria-label="關閉視窗"
                className="rounded-lg p-1 text-muted hover:bg-hover hover:text-ink"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <form onSubmit={handleSaveNotes} className="mt-4 space-y-3 text-xs">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block font-semibold text-ink">
                    大維修狀態
                  </label>
                  <select
                    value={editRenoStatus}
                    onChange={(e) =>
                      setEditRenoStatus(e.target.value as RenovationStatus)
                    }
                    className="w-full rounded-lg border border-line bg-inset px-2.5 py-1.5 text-ink focus:outline-none"
                  >
                    <option value="COMPLETED">已完成大維修</option>
                    <option value="IN_PROGRESS">正在進行大維修</option>
                    <option value="UPCOMING_MBIS">已收驗樓令/籌備大維修</option>
                    <option value="NOT_DUE">樓齡較新/暫無大維修</option>
                  </select>
                </div>

                <div>
                  <label className="mb-1 block font-semibold text-ink">
                    X宅提示等級
                  </label>
                  <select
                    value={editHauntedLevel}
                    onChange={(e) =>
                      setEditHauntedLevel(e.target.value as HauntedAlertLevel)
                    }
                    className="w-full rounded-lg border border-line bg-inset px-2.5 py-1.5 text-ink focus:outline-none"
                  >
                    <option value="HIGH">高留意 (HIGH)</option>
                    <option value="MODERATE">中度留意 (MODERATE)</option>
                    <option value="LOW">低風險 (LOW)</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="mb-1 block font-semibold text-ink">
                  大維修備註
                </label>
                <textarea
                  rows={2}
                  value={editRenoNote}
                  onChange={(e) => setEditRenoNote(e.target.value)}
                  className="w-full rounded-lg border border-line bg-inset px-2.5 py-1.5 text-ink focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block font-semibold text-ink">
                    平均管理費 ($/呎/月)
                  </label>
                  <input
                    type="number"
                    step="0.1"
                    min="0"
                    value={editMgmtFee}
                    onChange={(e) => setEditMgmtFee(e.target.value)}
                    className="w-full rounded-lg border border-line bg-inset px-2.5 py-1.5 text-ink focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-semibold text-ink">
                    按年加幅 (%)
                  </label>
                  <input
                    type="number"
                    step="0.1"
                    value={editMgmtYoy}
                    onChange={(e) => setEditMgmtYoy(e.target.value)}
                    className="w-full rounded-lg border border-line bg-inset px-2.5 py-1.5 text-ink focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block font-semibold text-ink">
                  管理費備註
                </label>
                <input
                  type="text"
                  value={editMgmtNote}
                  onChange={(e) => setEditMgmtNote(e.target.value)}
                  className="w-full rounded-lg border border-line bg-inset px-2.5 py-1.5 text-ink focus:outline-none"
                />
              </div>

              <div>
                <label className="mb-1 block font-semibold text-ink">
                  X宅及黑名單備忘
                </label>
                <textarea
                  rows={2}
                  value={editHauntedNote}
                  onChange={(e) => setEditHauntedNote(e.target.value)}
                  className="w-full rounded-lg border border-line bg-inset px-2.5 py-1.5 text-ink focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-3 gap-2.5">
                <div>
                  <label className="mb-1 block font-semibold text-ink">
                    車位數量
                  </label>
                  <input
                    type="number"
                    min="0"
                    value={editParkingSpaces}
                    onChange={(e) => setEditParkingSpaces(e.target.value)}
                    className="w-full rounded-lg border border-line bg-inset px-2 py-1.5 text-ink focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-semibold text-ink">
                    平均月租 (HK$)
                  </label>
                  <input
                    type="number"
                    min="0"
                    step="100"
                    value={editParkingRent}
                    onChange={(e) => setEditParkingRent(e.target.value)}
                    className="w-full rounded-lg border border-line bg-inset px-2 py-1.5 text-ink focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block font-semibold text-ink">
                    平均售價 (HK$)
                  </label>
                  <input
                    type="number"
                    min="0"
                    step="10000"
                    placeholder="只租不賣留空"
                    value={editParkingPrice}
                    onChange={(e) => setEditParkingPrice(e.target.value)}
                    className="w-full rounded-lg border border-line bg-inset px-2 py-1.5 text-ink focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block font-semibold text-ink">
                  車位 / EV充電備註
                </label>
                <input
                  type="text"
                  value={editParkingNote}
                  onChange={(e) => setEditParkingNote(e.target.value)}
                  className="w-full rounded-lg border border-line bg-inset px-2.5 py-1.5 text-ink focus:outline-none"
                />
              </div>

              <div className="flex items-center justify-end gap-2 border-t border-line pt-3">
                <button
                  type="button"
                  onClick={() => setEditingEstate(null)}
                  className="rounded-lg border border-line bg-inset px-3 py-1.5 font-medium text-muted hover:text-ink"
                >
                  取消
                </button>
                <button
                  type="submit"
                  disabled={savingNotes}
                  className="rounded-lg bg-emerald-700 px-4 py-1.5 font-bold text-[#FAF7F0] hover:bg-emerald-600 disabled:opacity-50"
                >
                  {savingNotes ? "儲存中..." : "儲存備註"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Estate Active Listings Slide-Over Drawer */}
      <EstateListingsDrawer
        estateCode={listingsDrawerEstate?.estate_code || null}
        estateNameZh={listingsDrawerEstate?.estate_name_zh || ""}
        districtCode={districtCode}
        housingType={listingsDrawerEstate?.housing_type}
        initialCount={listingsDrawerEstate?.active_listing_count}
        onClose={() => setListingsDrawerEstate(null)}
      />
    </div>
  );
}
