"use client";

import React, { useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, ArrowUpRight, RotateCcw, ShieldAlert } from "lucide-react";
import type {
  BedroomFilter,
  SortOrder,
  TransactionRecord,
  TxSortField,
} from "@/lib/types";
import {
  formatHkdWan,
  formatPct,
  formatPsf,
  HAUNTED_WARNING_META,
  SOURCE_NAME_ZH,
} from "@/lib/api";
import { useColorScheme } from "@/lib/color-context";

const AREA_MIN = 150;
const AREA_MAX = 1500;
const AREA_STEP = 10;

const AREA_PRESETS: { label: string; min: number; max: number }[] = [
  { label: "全部面積", min: AREA_MIN, max: AREA_MAX },
  { label: "300–600呎", min: 300, max: 600 },
  { label: "400–700呎", min: 400, max: 700 },
  { label: "600–900呎", min: 600, max: 900 },
];

const BEDROOM_OPTIONS: { value: BedroomFilter; label: string }[] = [
  { value: "ALL", label: "全部" },
  { value: "2", label: "兩房" },
  { value: "3", label: "三房" },
  { value: "OTHER", label: "一房/四房+" },
];

const SORT_FIELDS: { field: TxSortField; label: string }[] = [
  { field: "tx_date", label: "日期" },
  { field: "saleable_area_sqft", label: "實用面積" },
  { field: "price_hkd", label: "成交價" },
  { field: "price_per_sqft", label: "實呎價" },
  { field: "gain_loss_pct", label: "賺蝕幅" },
];

interface Props {
  items: TransactionRecord[];
  loading: boolean;
  minArea: number;
  maxArea: number;
  onAreaChange: (min: number, max: number) => void;
  bedroomFilter: BedroomFilter;
  onBedroomFilterChange: (next: BedroomFilter) => void;
  sortBy: TxSortField;
  sortOrder: SortOrder;
  onSortChange: (field: TxSortField, order: SortOrder) => void;
}

export default function TransactionTable({
  items,
  loading,
  minArea,
  maxArea,
  onAreaChange,
  bedroomFilter,
  onBedroomFilterChange,
  sortBy,
  sortOrder,
  onSortChange,
}: Props) {
  const { getDeltaClasses } = useColorScheme();
  const [hideFlagged, setHideFlagged] = useState<boolean>(false);

  const visibleItems = useMemo(() => {
    if (!hideFlagged) return items;
    return items.filter((tx) => !tx.haunted_warning_type);
  }, [items, hideFlagged]);

  const flaggedCount = useMemo(
    () => items.filter((tx) => Boolean(tx.haunted_warning_type)).length,
    [items]
  );

  const handleHeaderSort = (field: TxSortField) => {
    if (sortBy === field) {
      onSortChange(field, sortOrder === "desc" ? "asc" : "desc");
    } else {
      onSortChange(field, "desc");
    }
  };

  const renderSortIcon = (field: TxSortField) => {
    if (sortBy !== field) {
      return <ArrowUpDown className="inline h-3 w-3 ml-0.5 opacity-45" />;
    }
    return sortOrder === "desc" ? (
      <ArrowDown className="inline h-3 w-3 ml-0.5 text-accent-up" />
    ) : (
      <ArrowUp className="inline h-3 w-3 ml-0.5 text-accent-ask" />
    );
  };

  const minPct = ((minArea - AREA_MIN) / (AREA_MAX - AREA_MIN)) * 100;
  const maxPct = ((maxArea - AREA_MIN) / (AREA_MAX - AREA_MIN)) * 100;
  const isFiltered =
    minArea > AREA_MIN ||
    maxArea < AREA_MAX ||
    bedroomFilter !== "ALL" ||
    sortBy !== "tx_date" ||
    sortOrder !== "desc";

  return (
    <div className="rounded-2xl border border-line bg-surface p-4 sm:p-5 shadow-sm">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-base font-bold text-ink">
            最新實質成交紀錄 (Actual Transactions)
          </h3>
          <p className="text-xs text-muted">
            顯示最新買賣市場註冊及代理行促成成交（已排除車位及租務）
          </p>
        </div>
        <div className="flex items-center gap-2">
          {isFiltered && (
            <button
              type="button"
              onClick={() => {
                onAreaChange(AREA_MIN, AREA_MAX);
                onBedroomFilterChange("ALL");
                onSortChange("tx_date", "desc");
              }}
              className="inline-flex items-center gap-1 rounded-md border border-line bg-inset px-2 py-1 text-[11px] font-medium text-muted hover:border-line-strong hover:text-ink transition"
            >
              <RotateCcw className="h-3 w-3" />
              重設篩選
            </button>
          )}
          <span
            className={`min-w-[92px] text-center rounded-md border border-line bg-inset px-2.5 py-1 text-xs text-muted tabular-nums transition-opacity duration-150 ${
              loading ? "opacity-60" : "opacity-100"
            }`}
          >
            共 {visibleItems.length} 宗紀錄
          </span>
        </div>
      </div>

      {/* Interactive Filter & Sort Toolbar — flat full-bleed band (no nested card box) */}
      <div className="mb-3 -mx-4 sm:-mx-5 space-y-2.5 border-y border-line bg-inset/50 px-4 sm:px-5 py-3 text-xs">
        {/* Row 1: Dual-Thumb Saleable Area Slider + Presets */}
        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5">
              <span className="text-[11px] font-semibold text-muted">
                實用面積：
              </span>
              <span className="rounded bg-surface border border-line px-2 py-0.5 text-[11px] font-bold text-ink tabular-nums">
                {minArea} – {maxArea} 呎
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-1">
              {AREA_PRESETS.map((p) => {
                const active = minArea === p.min && maxArea === p.max;
                return (
                  <button
                    key={p.label}
                    type="button"
                    onClick={() => onAreaChange(p.min, p.max)}
                    className={`rounded-md border px-2 py-0.5 text-[11px] font-medium transition whitespace-nowrap ${
                      active
                        ? "border-emerald-600/40 bg-surface text-accent-up shadow-sm"
                        : "border-line bg-surface/60 text-muted hover:text-ink"
                    }`}
                  >
                    {p.label}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Dual-Handle Range Slider */}
          <div className="relative flex h-6 items-center">
            <div className="h-1.5 w-full rounded-full bg-line" />
            <div
              className="absolute h-1.5 rounded-full bg-accent-up"
              style={{
                left: `${minPct}%`,
                width: `${Math.max(0, maxPct - minPct)}%`,
              }}
            />
            <input
              type="range"
              aria-label="最小實用面積"
              min={AREA_MIN}
              max={AREA_MAX}
              step={AREA_STEP}
              value={minArea}
              onChange={(e) => {
                const next = Math.min(Number(e.target.value), maxArea - AREA_STEP);
                onAreaChange(next, maxArea);
              }}
              className="pointer-events-none absolute inset-0 h-full w-full appearance-none bg-transparent [&::-webkit-slider-thumb]:pointer-events-auto [&::-webkit-slider-thumb]:h-4 [&::-webkit-slider-thumb]:w-4 [&::-webkit-slider-thumb]:cursor-pointer [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:border-2 [&::-webkit-slider-thumb]:border-surface [&::-webkit-slider-thumb]:bg-accent-up [&::-webkit-slider-thumb]:shadow"
            />
            <input
              type="range"
              aria-label="最大實用面積"
              min={AREA_MIN}
              max={AREA_MAX}
              step={AREA_STEP}
              value={maxArea}
              onChange={(e) => {
                const next = Math.max(Number(e.target.value), minArea + AREA_STEP);
                onAreaChange(minArea, next);
              }}
              className="pointer-events-none absolute inset-0 h-full w-full appearance-none bg-transparent [&::-webkit-slider-thumb]:pointer-events-auto [&::-webkit-slider-thumb]:h-4 [&::-webkit-slider-thumb]:w-4 [&::-webkit-slider-thumb]:cursor-pointer [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:border-2 [&::-webkit-slider-thumb]:border-surface [&::-webkit-slider-thumb]:bg-accent-ask [&::-webkit-slider-thumb]:shadow"
            />
          </div>
        </div>

        {/* Row 2: Bedroom Pills + Quick Sort Bar */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-2.5">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-medium text-muted">房型：</span>
            <div
              role="group"
              aria-label="成交房型篩選"
              className="inline-flex rounded-lg border border-line bg-surface p-0.5"
            >
              {BEDROOM_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => onBedroomFilterChange(opt.value)}
                  className={`rounded-md px-2 py-0.5 text-[11px] font-medium transition whitespace-nowrap ${
                    bedroomFilter === opt.value
                      ? "bg-inset text-accent-up border border-line shadow-sm"
                      : "text-muted hover:text-ink"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-medium text-muted">排序：</span>
            <select
              aria-label="選擇成交排序欄位"
              value={sortBy}
              onChange={(e) => onSortChange(e.target.value as TxSortField, sortOrder)}
              className="rounded-md border border-line bg-surface px-2 py-1 text-[11px] text-ink focus:outline-none"
            >
              {SORT_FIELDS.map((s) => (
                <option key={s.field} value={s.field} className="bg-surface text-ink">
                  {s.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() =>
                onSortChange(sortBy, sortOrder === "desc" ? "asc" : "desc")
              }
              className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2 py-1 text-[11px] font-semibold text-ink hover:border-line-strong transition whitespace-nowrap"
            >
              {sortOrder === "desc" ? (
                <>
                  <ArrowDown className="h-3 w-3 text-accent-up" />
                  大至細
                </>
              ) : (
                <>
                  <ArrowUp className="h-3 w-3 text-accent-ask" />
                  細至大
                </>
              )}
            </button>
          </div>
        </div>

        {/* Row 3: Hide Suspected Stigmatized / Abnormal Discount Toggle */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-2">
          <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11px] font-medium text-muted hover:text-ink">
            <input
              type="checkbox"
              checked={hideFlagged}
              onChange={(e) => setHideFlagged(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-line accent-amber-600"
            />
            <ShieldAlert className="h-3.5 w-3.5 text-accent-down" />
            <span>隱藏疑似事故/異常低水盤</span>
            {flaggedCount > 0 && (
              <span className="rounded bg-red-600/10 px-1.5 py-0.5 text-[10px] font-semibold text-accent-down">
                {flaggedCount} 宗提示
              </span>
            )}
          </label>
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-[700px] table-fixed text-left text-xs">
          <thead>
            <tr className="border-b border-line text-muted">
              <th className="w-[84px] py-2 pr-1.5 font-medium whitespace-nowrap">
                <button
                  type="button"
                  onClick={() => handleHeaderSort("tx_date")}
                  className="inline-flex items-center hover:text-ink transition"
                >
                  成交日期
                  {renderSortIcon("tx_date")}
                </button>
              </th>
              <th className="w-[148px] py-2 px-1.5 font-medium whitespace-nowrap">
                屋苑 / 類別
              </th>
              <th className="py-2 px-1.5 font-medium whitespace-nowrap">
                座數 / 樓層 / 室
              </th>
              <th className="w-[70px] py-2 px-1.5 text-right font-medium whitespace-nowrap">
                <button
                  type="button"
                  onClick={() => handleHeaderSort("saleable_area_sqft")}
                  className="inline-flex items-center hover:text-ink transition"
                >
                  實用面積
                  {renderSortIcon("saleable_area_sqft")}
                </button>
              </th>
              <th className="w-[70px] py-2 px-1.5 text-right font-medium whitespace-nowrap">
                <button
                  type="button"
                  onClick={() => handleHeaderSort("price_hkd")}
                  className="inline-flex items-center hover:text-ink transition"
                >
                  成交價
                  {renderSortIcon("price_hkd")}
                </button>
              </th>
              <th className="w-[74px] py-2 px-1.5 text-right font-medium whitespace-nowrap">
                <button
                  type="button"
                  onClick={() => handleHeaderSort("price_per_sqft")}
                  className="inline-flex items-center hover:text-ink transition"
                >
                  實呎價
                  {renderSortIcon("price_per_sqft")}
                </button>
              </th>
              <th className="w-[70px] py-2 px-1.5 text-right font-medium whitespace-nowrap">
                <button
                  type="button"
                  onClick={() => handleHeaderSort("gain_loss_pct")}
                  className="inline-flex items-center hover:text-ink transition"
                >
                  賺蝕幅
                  {renderSortIcon("gain_loss_pct")}
                </button>
              </th>
              <th className="w-[62px] py-2 pl-1.5 text-right font-medium whitespace-nowrap">
                來源
              </th>
            </tr>
          </thead>
          <tbody
            className={`divide-y divide-line transition-opacity duration-150 ${
              loading && visibleItems.length > 0 ? "opacity-60" : "opacity-100"
            }`}
          >
            {loading && visibleItems.length === 0 ? (
              <tr>
                <td colSpan={8} className="py-8 text-center text-muted">
                  載入成交紀錄中...
                </td>
              </tr>
            ) : visibleItems.length === 0 ? (
              <tr>
                <td colSpan={8} className="py-8 text-center text-subtle">
                  暫無符合條件的成交紀錄
                </td>
              </tr>
            ) : (
              visibleItems.map((tx) => {
                const warnMeta = tx.haunted_warning_type
                  ? HAUNTED_WARNING_META[tx.haunted_warning_type]
                  : null;
                const fullUnitText =
                  [tx.block_or_phase, tx.floor_band, tx.unit]
                    .filter(Boolean)
                    .join(" ") || "—";
                return (
                  <tr
                    key={tx.id}
                    className="hover:bg-hover/40 transition-colors duration-150 text-ink"
                  >
                    <td className="py-2.5 pr-1.5 tabular-nums text-muted whitespace-nowrap">
                      {tx.tx_date}
                    </td>
                    <td className="py-2.5 px-1.5 whitespace-nowrap">
                      <div className="flex items-center gap-1">
                        <span className="font-semibold text-ink">
                          {tx.estate_name_zh}
                        </span>
                        <span
                          className={`rounded px-1 py-0.5 text-[10px] font-semibold ${
                            tx.housing_type === "HOS"
                              ? "bg-amber-600/15 text-accent-warn border border-amber-600/25"
                              : "bg-inset text-muted border border-line"
                          }`}
                        >
                          {tx.housing_type === "HOS" ? "居屋" : "私樓"}
                        </span>
                        {tx.estimated_bedrooms ? (
                          <span className="rounded bg-sky-600/10 border border-sky-600/20 px-1 py-0.5 text-[10px] font-medium text-accent-ask">
                            約{tx.estimated_bedrooms}房
                          </span>
                        ) : null}
                      </div>
                      {warnMeta && (
                        <div className="mt-1">
                          <span
                            className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-bold ${warnMeta.badgeClass}`}
                          >
                            {warnMeta.label}
                          </span>
                        </div>
                      )}
                    </td>
                    <td className="py-2 px-1.5">
                      {(() => {
                        const hasDirectUrl = Boolean(tx.source_url);
                        const unitSearchPart =
                          fullUnitText !== "—" ? fullUnitText : "";
                        const href =
                          tx.source_url ||
                          `https://www.google.com/search?q=${encodeURIComponent(
                            `${tx.estate_name_zh} ${unitSearchPart} 平面圖`.trim()
                          )}`;
                        const tooltipText = hasDirectUrl
                          ? `查看原網站成交及平面圖 (${fullUnitText})`
                          : `搜尋該單位平面圖 (${tx.estate_name_zh}${
                              unitSearchPart ? ` ${unitSearchPart}` : ""
                            })`;
                        return (
                          <a
                            href={href}
                            target="_blank"
                            rel="noopener noreferrer"
                            title={tooltipText}
                            className="group inline-flex max-w-full items-center gap-0.5 text-muted hover:text-accent-ask hover:underline underline-offset-2 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-sky-500/60 rounded transition-colors"
                          >
                            <span className="truncate">{fullUnitText}</span>
                            <ArrowUpRight className="h-3 w-3 shrink-0 opacity-55 group-hover:opacity-100 transition-opacity" />
                          </a>
                        );
                      })()}
                    </td>
                    <td className="py-2 px-1.5 text-right tabular-nums whitespace-nowrap">
                      {Math.round(tx.saleable_area_sqft)} 呎
                    </td>
                    <td className="py-2 px-1.5 text-right font-semibold tabular-nums text-ink whitespace-nowrap">
                      {formatHkdWan(tx.price_hkd)}
                    </td>
                    <td className="py-2 px-1.5 text-right font-bold tabular-nums text-accent-up whitespace-nowrap">
                      {formatPsf(tx.price_per_sqft)}
                    </td>
                    <td
                      className={`py-2 px-1.5 text-right font-semibold tabular-nums whitespace-nowrap ${getDeltaClasses(
                        tx.gain_loss_pct
                      )}`}
                    >
                      {formatPct(tx.gain_loss_pct)}
                    </td>
                    <td className="py-2 pl-1.5 text-right whitespace-nowrap">
                      <span className="inline-flex items-center gap-1 rounded border border-line bg-inset px-1.5 py-0.5 text-[10px] text-muted">
                        {SOURCE_NAME_ZH[tx.source] || tx.source}
                        {!tx.is_demo && (
                          <span
                            className="h-1.5 w-1.5 rounded-full bg-emerald-500"
                            title="實時抓取紀錄"
                          />
                        )}
                      </span>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
