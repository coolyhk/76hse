"use client";

import Link from "next/link";
import { ArrowDownRight, ArrowUpRight, ChevronRight, Minus, Tag } from "lucide-react";
import type { DistrictSummaryCardData } from "@/lib/types";
import { formatPct, formatPsf } from "@/lib/api";
import { useColorScheme } from "@/lib/color-context";

export default function DistrictSummaryCard({
  card,
}: {
  card: DistrictSummaryCardData;
}) {
  const { getBadgeClasses, getDeltaClasses } = useColorScheme();

  const TrendIcon =
    card.trend_direction === "UP"
      ? ArrowUpRight
      : card.trend_direction === "DOWN"
      ? ArrowDownRight
      : Minus;

  const askingSpreadPct =
    card.has_data &&
    card.median_tx_psf != null &&
    card.median_tx_psf > 0 &&
    card.median_asking_psf != null
      ? ((card.median_asking_psf - card.median_tx_psf) / card.median_tx_psf) * 100
      : null;

  return (
    <Link
      href={`/districts/${card.district_code}`}
      className="group relative flex flex-col justify-between rounded-xl border border-line bg-surface p-5 shadow-sm transition-colors duration-150 hover:border-line-strong hover:bg-hover/35 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-ask/50 focus-visible:ring-offset-2 focus-visible:ring-offset-canvas"
    >
      <div>
        {/* 1. Identity & Primary Market Signal */}
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="text-base font-bold leading-snug text-ink transition-colors duration-150 group-hover:text-accent-up truncate">
              {card.district_name_zh}
            </h3>
            <p className="mt-0.5 text-xs text-muted truncate">
              {card.district_name_en}
            </p>
          </div>

          <span
            className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold ${getBadgeClasses(
              card.trend_direction,
              card.has_data
            )}`}
          >
            {card.has_data && <TrendIcon className="h-3.5 w-3.5 shrink-0" />}
            {card.trend_label_zh}
          </span>
        </div>

        {/* 2. Price Anchor (flat on card surface — no nested card chrome) */}
        {card.has_data ? (
          <>
            <div className="mt-4">
              <div className="flex items-baseline justify-between gap-2">
                <span className="text-xs font-medium text-muted whitespace-nowrap">
                  成交實呎中位
                </span>
                <span className="text-xs tabular-nums text-subtle whitespace-nowrap">
                  30日 {card.tx_count_30d} 宗
                </span>
              </div>

              <div className="mt-1 text-2xl font-bold leading-tight tracking-tight tabular-nums text-ink whitespace-nowrap">
                {formatPsf(card.median_tx_psf)}
              </div>

              {/* Secondary Asking Price + Live Asking Spread */}
              <div className="mt-2.5 flex items-baseline justify-between gap-2 text-xs">
                <div className="flex items-baseline gap-1.5 min-w-0">
                  <span className="text-muted whitespace-nowrap">放盤叫價</span>
                  <span className="font-semibold tabular-nums text-accent-ask whitespace-nowrap">
                    {formatPsf(card.median_asking_psf)}
                  </span>
                  {askingSpreadPct !== null && (
                    <span className="tabular-nums text-subtle whitespace-nowrap">
                      ({askingSpreadPct >= 0 ? "+" : ""}
                      {askingSpreadPct.toFixed(1)}%)
                    </span>
                  )}
                </div>
                <span className="tabular-nums text-subtle whitespace-nowrap shrink-0">
                  {card.active_listing_count} 盤
                </span>
              </div>
            </div>

            {/* 3. Multi-Horizon Momentum Strip */}
            <div className="mt-4 grid grid-cols-4 gap-2 border-t border-line pt-3">
              {[
                { label: "7日", val: card.change_7d_pct, primary: false },
                { label: "30日", val: card.change_30d_pct, primary: true },
                { label: "90日", val: card.change_90d_pct, primary: false },
                { label: "1年", val: card.change_365d_pct, primary: false },
              ].map((item) => (
                <div key={item.label} className="min-w-0">
                  <div
                    className={`text-xs whitespace-nowrap ${
                      item.primary ? "font-medium text-ink" : "text-subtle"
                    }`}
                  >
                    {item.label}
                  </div>
                  <div
                    className={`mt-0.5 text-xs font-bold tabular-nums whitespace-nowrap ${getDeltaClasses(
                      item.val
                    )}`}
                  >
                    {formatPct(item.val)}
                  </div>
                </div>
              ))}
            </div>
          </>
        ) : (
          <div className="my-7 flex flex-col items-center justify-center rounded-lg border border-dashed border-line px-3 py-5 text-center">
            <p className="text-xs font-medium text-muted">
              此分區暫無所選類別指標屋苑
            </p>
            <p className="mt-1 text-xs text-subtle">
              切換「全部」或「私樓」檢視數據
            </p>
          </div>
        )}
      </div>

      {/* 4. Price-Cut Pressure & Drill-down Action */}
      <div className="mt-4 flex items-center justify-between gap-2 border-t border-line pt-3 text-xs">
        {card.has_data ? (
          <div className="flex items-center gap-1.5 whitespace-nowrap text-muted min-w-0">
            <Tag className="h-3.5 w-3.5 shrink-0 text-accent-warn" />
            <span>減價盤</span>
            <span className="font-semibold tabular-nums text-accent-warn">
              {card.price_cut_ratio.toFixed(1)}%
            </span>
            <span className="tabular-nums text-subtle">
              ({card.price_cut_count}伙)
            </span>
          </div>
        ) : (
          <span className="text-subtle">—</span>
        )}

        <span className="inline-flex shrink-0 items-center gap-0.5 whitespace-nowrap font-medium text-muted transition-colors duration-150 group-hover:text-accent-up">
          屋苑明細
          <ChevronRight className="h-3.5 w-3.5 shrink-0 transition-transform duration-150 group-hover:translate-x-0.5" />
        </span>
      </div>
    </Link>
  );
}
