"use client";

import React, { useMemo, useState } from "react";
import { ExternalLink, ShieldAlert, TrendingDown } from "lucide-react";
import type { BedroomFilter, PriceCutRecord, PriceCutSortBy } from "@/lib/types";
import {
  formatHkdWan,
  formatPsf,
  HAUNTED_WARNING_META,
  SOURCE_NAME_ZH,
} from "@/lib/api";

const BEDROOM_OPTIONS: { value: BedroomFilter; label: string }[] = [
  { value: "ALL", label: "全部" },
  { value: "2", label: "兩房" },
  { value: "3", label: "三房" },
  { value: "OTHER", label: "一房/四房+" },
];

const SORT_OPTIONS: { value: PriceCutSortBy; label: string }[] = [
  { value: "cut_pct_desc", label: "減幅最大" },
  { value: "price_asc", label: "樓價由低至高" },
  { value: "psf_asc", label: "呎價由低至高" },
];

function formatRoomTag(
  bedrooms: number | null | undefined,
  estimated?: boolean
): string | null {
  if (bedrooms === null || bedrooms === undefined) return null;
  if (bedrooms === 0) return estimated ? "約開放式" : "開放式";
  const prefix = estimated ? "約" : "";
  return `${prefix}${bedrooms}房`;
}

export default function NotablePriceCuts({
  items,
  loading,
  bedroomFilter,
  onBedroomFilterChange,
  sortBy,
  onSortByChange,
}: {
  items: PriceCutRecord[];
  loading: boolean;
  bedroomFilter: BedroomFilter;
  onBedroomFilterChange: (next: BedroomFilter) => void;
  sortBy: PriceCutSortBy;
  onSortByChange: (next: PriceCutSortBy) => void;
}) {
  const [hideFlagged, setHideFlagged] = useState<boolean>(false);

  const visibleItems = useMemo(() => {
    if (!hideFlagged) return items;
    return items.filter((item) => !item.haunted_warning_type);
  }, [items, hideFlagged]);

  const flaggedCount = useMemo(
    () => items.filter((item) => Boolean(item.haunted_warning_type)).length,
    [items]
  );

  return (
    <div className="rounded-2xl border border-line bg-surface p-4 sm:p-5 shadow-sm">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <TrendingDown className="h-4 w-4 text-accent-warn" />
          <div>
            <h3 className="text-base font-bold text-ink">
              最新減價盤 (Notable Price Cuts)
            </h3>
            <p className="text-xs text-muted">
              追蹤業主調低叫價或標示激筍減價之活躍放盤
            </p>
          </div>
        </div>
        <span className="rounded-md bg-amber-600/10 border border-amber-600/25 px-2.5 py-1 text-xs font-semibold text-accent-warn tabular-nums">
          {visibleItems.length} 個減價盤
        </span>
      </div>

      {/* Bedroom Count & Sort Segmented Filter Pills */}
      <div className="mb-3 flex flex-col gap-2 border-t border-line pt-2.5 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-1.5">
          <span className="text-[11px] font-medium text-muted">房型篩選：</span>
          <div
            role="group"
            aria-label="減價盤房型篩選"
            className="inline-flex flex-wrap rounded-lg border border-line bg-inset p-0.5"
          >
            {BEDROOM_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => onBedroomFilterChange(opt.value)}
                className={`rounded-md px-2 py-1 text-[11px] font-medium transition whitespace-nowrap ${
                  bedroomFilter === opt.value
                    ? "bg-surface text-accent-warn border border-line shadow-sm"
                    : "text-muted hover:text-ink"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-1.5">
          <span className="text-[11px] font-medium text-muted">排序方式：</span>
          <div
            role="group"
            aria-label="減價盤排序"
            className="inline-flex flex-wrap rounded-lg border border-line bg-inset p-0.5"
          >
            {SORT_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => onSortByChange(opt.value)}
                className={`rounded-md px-2 py-1 text-[11px] font-medium transition whitespace-nowrap ${
                  sortBy === opt.value
                    ? "bg-surface text-accent-ask border border-line shadow-sm"
                    : "text-muted hover:text-ink"
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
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

      {loading && visibleItems.length === 0 ? (
        <div className="py-10 text-center text-xs text-muted">
          載入減價放盤中...
        </div>
      ) : visibleItems.length === 0 ? (
        <div className="my-4 rounded-lg border border-dashed border-line px-4 py-8 text-center">
          <p className="text-xs font-medium text-muted">
            所選篩選條件下暫無減價盤紀錄
          </p>
          <p className="mt-1 text-xs text-subtle">
            嘗試放寬房型或取消勾選隱藏疑似低水盤
          </p>
        </div>
      ) : (
        <div
          className={`divide-y divide-line max-h-[560px] overflow-y-auto pr-1 -mx-1 px-1 transition-opacity duration-150 ${
            loading ? "opacity-60" : "opacity-100"
          }`}
        >
          {visibleItems.map((item) => {
            const roomTag = formatRoomTag(
              item.bedrooms,
              item.bedrooms_estimated
            );
            const warnMeta = item.haunted_warning_type
              ? HAUNTED_WARNING_META[item.haunted_warning_type]
              : null;
            return (
              <div
                key={item.id}
                className="flex flex-col justify-between gap-2.5 py-3 px-2 -mx-2 rounded-lg hover:bg-hover/40 transition-colors duration-150 sm:flex-row sm:items-start"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-bold text-sm text-ink">
                      {item.estate_name_zh}
                    </span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                        item.housing_type === "HOS"
                          ? "bg-amber-600/12 text-accent-warn border border-amber-600/25"
                          : "bg-inset text-muted border border-line"
                      }`}
                    >
                      {item.housing_type === "HOS" ? "居屋" : "私樓"}
                    </span>
                    {roomTag && (
                      <span className="rounded bg-sky-600/10 border border-sky-600/25 px-1.5 py-0.5 text-[11px] font-medium text-accent-ask">
                        {roomTag}
                      </span>
                    )}
                    <span className="text-xs text-muted tabular-nums">
                      實 {Math.round(item.saleable_area_sqft)} 呎
                    </span>
                  </div>

                  {(item.block_or_phase || item.floor_band) && (
                    <div className="mt-0.5 text-xs text-muted truncate">
                      {[item.block_or_phase, item.floor_band]
                        .filter(Boolean)
                        .join(" · ")}
                    </div>
                  )}

                  {warnMeta && (
                    <div className="mt-1">
                      <span
                        className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[11px] font-semibold ${warnMeta.badgeClass}`}
                      >
                        {warnMeta.label}
                      </span>
                    </div>
                  )}

                  {item.title && (
                    <p
                      className="mt-1 truncate text-xs text-subtle"
                      title={item.title}
                    >
                      {item.title}
                    </p>
                  )}

                  <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-subtle">
                    <span>{SOURCE_NAME_ZH[item.source] || item.source}</span>
                    <span>·</span>
                    <span className="tabular-nums">{item.observed_date}</span>
                    {item.listing_url && (
                      <>
                        <span>·</span>
                        <a
                          href={item.listing_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-0.5 font-medium text-accent-ask hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ask/50 rounded"
                        >
                          查看放盤
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      </>
                    )}
                  </div>
                </div>

                <div className="flex items-baseline justify-between gap-2 sm:flex-col sm:items-end sm:justify-start shrink-0">
                  <div className="text-right">
                    <div className="flex items-baseline justify-end gap-1.5">
                      {item.previous_price_hkd ? (
                        <span className="text-[11px] text-subtle line-through tabular-nums">
                          {formatHkdWan(item.previous_price_hkd)}
                        </span>
                      ) : null}
                      <span className="text-base font-bold text-ink tabular-nums">
                        {formatHkdWan(item.asking_price_hkd)}
                      </span>
                    </div>
                    <div className="text-xs font-medium text-accent-ask tabular-nums">
                      {formatPsf(item.asking_psf)}/呎
                    </div>
                  </div>

                  <span className="rounded-full bg-amber-600/12 border border-amber-600/30 px-2 py-0.5 text-[11px] font-bold text-accent-warn tabular-nums">
                    {item.price_cut_pct
                      ? `-${item.price_cut_pct.toFixed(1)}%`
                      : "業主減價"}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
