"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowUpRight,
  Building2,
  Calculator,
  ChevronDown,
  ChevronRight,
  Layers,
  RotateCcw,
  SlidersHorizontal,
  Tag,
  X,
} from "lucide-react";
import QuickMortgageModal from "@/components/QuickMortgageModal";
import {
  fetchDistrictTransactions,
  fetchEstateListings,
  formatHkdWan,
  formatPct,
  formatPsf,
  SOURCE_NAME_ZH,
} from "@/lib/api";
import { useColorScheme } from "@/lib/color-context";
import type {
  EstateListingBedroomFilter,
  EstateListingItem,
  EstateListingsResponse,
  EstateListingSortBy,
  HosMarketFilter,
  HosMarketType,
  TransactionRecord,
} from "@/lib/types";

interface Props {
  estateCode: string | null;
  estateNameZh: string;
  districtCode: string;
  housingType?: "PRIVATE" | "HOS";
  initialCount?: number;
  onClose: () => void;
}

type DrawerTab = "listings" | "transactions";

interface ListingGroup {
  groupKey: string;
  primary: EstateListingItem;
  members: EstateListingItem[];
  minPriceHkd: number;
  maxPriceHkd: number;
}

const BEDROOM_OPTIONS: { value: EstateListingBedroomFilter; label: string }[] = [
  { value: "ALL", label: "全部" },
  { value: "1", label: "1房" },
  { value: "2", label: "2房" },
  { value: "3", label: "3房" },
  { value: "4+", label: "4房+" },
];

const HOS_MARKET_OPTIONS: { value: HosMarketFilter; label: string }[] = [
  { value: "all", label: "全部市場" },
  { value: "HOS_SECOND", label: "居二未補" },
  { value: "OPEN_MARKET", label: "自由市場" },
];

const SORT_OPTIONS: { value: EstateListingSortBy; label: string }[] = [
  { value: "price_asc", label: "售價由低至高" },
  { value: "psf_asc", label: "呎價由低至高" },
  { value: "cut_desc", label: "減幅最大" },
  { value: "newest", label: "最新更新" },
  { value: "price_desc", label: "售價由高至低" },
];

function stripMarkdown(raw: string | null | undefined): string {
  if (!raw) return "";
  return raw.replace(/\*\*/g, "").replace(/__/g, "").replace(/`/g, "").trim();
}

const FLOOR_BAND_ONLY_RE = /^(?:極高層|中高層|中低層|高層|中層|低層|地下)$/;

function getEnrichedUnitInfo(item: EstateListingItem): {
  unitLabel: string;
  blockLabel: string | null;
  flatLabel: string | null;
} {
  const rawUnit = (item.unit_label || "").trim();
  const cleanTitle = stripMarkdown(item.title);
  let blockLabel = item.block_label || null;
  let flatLabel = item.flat_label || null;

  const isFloorBandOnly = !rawUnit || FLOOR_BAND_ONLY_RE.test(rawUnit);
  if (!isFloorBandOnly) {
    return { unitLabel: rawUnit, blockLabel, flatLabel };
  }

  // Parse phase, block/tower, floor band, flat from title
  const phaseMatch = cleanTitle.match(/(\d+\s*期)/);
  const towerMatch = cleanTitle.match(/([\u4e00-\u9fff]{2,5}閣)/);
  const blkMatch = cleanTitle.match(/(?:第)?([A-Z0-9]{1,3})\s*座/i);
  const flatMatch = cleanTitle.match(/([A-Z0-9]{1,3})\s*室/i);
  const floorMatch = cleanTitle.match(/(極高層|中高層|中低層|高層|中層|低層|地下|\d{1,2}\s*樓)/);

  const phase = phaseMatch ? phaseMatch[1].replace(/\s+/g, "") : "";
  if (!blockLabel) {
    if (towerMatch) blockLabel = towerMatch[1];
    else if (blkMatch) blockLabel = `${blkMatch[1].toUpperCase()}座`;
  }
  if (!flatLabel && flatMatch) {
    flatLabel = `${flatMatch[1].toUpperCase()}室`;
  }

  const floorPart = rawUnit || (floorMatch ? floorMatch[1].replace(/\s+/g, "") : "");
  const leftPart = [phase, blockLabel].filter(Boolean).join(" ");
  const rightPart = [floorPart, flatLabel].filter(Boolean).join(" ");

  const combined =
    leftPart && rightPart
      ? `${leftPart} · ${rightPart}`
      : leftPart || rightPart || rawUnit || "放盤單位";

  return { unitLabel: combined, blockLabel, flatLabel };
}

function formatRoomBadge(
  bedrooms: number | null,
  estimated?: boolean
): string | null {
  if (bedrooms === null || bedrooms === undefined) return null;
  if (bedrooms === 0) return estimated ? "約開放式" : "開放式";
  return estimated ? `約${bedrooms}房` : `${bedrooms}房`;
}

function getMarketBadge(
  marketType: HosMarketType | undefined,
  isHos: boolean
): { label: string; className: string } | null {
  if (!isHos || !marketType || marketType === "UNKNOWN") return null;
  if (marketType === "HOS_SECOND") {
    return {
      label: "居二未補",
      className:
        "border-purple-600/35 bg-purple-600/12 text-purple-700 dark:text-purple-300",
    };
  }
  return {
    label: "自由市場",
    className:
      "border-emerald-600/35 bg-emerald-600/12 text-emerald-700 dark:text-emerald-300",
  };
}

function normalizeFloorKey(floorBand?: string | null, unitLabel?: string): string {
  const txt = `${floorBand || ""} ${unitLabel || ""}`;
  if (txt.includes("極高層")) return "極高層";
  if (txt.includes("高層")) return "高層";
  if (txt.includes("中層")) return "中層";
  if (txt.includes("低層")) return "低層";
  if (txt.includes("地下")) return "地下";
  return "";
}

function groupDuplicateListings(items: EstateListingItem[]): ListingGroup[] {
  const groups: ListingGroup[] = [];

  for (const item of items) {
    const blk = (item.block_label || "").trim().toUpperCase();
    const fl = normalizeFloorKey(item.floor_band, item.unit_label);
    const flat = (item.flat_label || "").trim().toUpperCase();
    const area = item.usable_area_sqft;

    let matched: ListingGroup | undefined;
    if (blk) {
      matched = groups.find((g) => {
        const gBlk = (g.primary.block_label || "").trim().toUpperCase();
        if (gBlk !== blk) return false;
        const gFl = normalizeFloorKey(g.primary.floor_band, g.primary.unit_label);
        const gFlat = (g.primary.flat_label || "").trim().toUpperCase();

        if (flat && gFlat) {
          return flat === gFlat && (!fl || !gFl || fl === gFl);
        }
        return (
          fl === gFl &&
          Math.abs(g.primary.usable_area_sqft - area) <= 5
        );
      });
    }

    if (matched) {
      matched.members.push(item);
      if (item.asking_price_hkd < matched.minPriceHkd) {
        matched.minPriceHkd = item.asking_price_hkd;
      }
      if (item.asking_price_hkd > matched.maxPriceHkd) {
        matched.maxPriceHkd = item.asking_price_hkd;
      }
    } else {
      groups.push({
        groupKey: `${item.id}`,
        primary: item,
        members: [item],
        minPriceHkd: item.asking_price_hkd,
        maxPriceHkd: item.asking_price_hkd,
      });
    }
  }

  for (const g of groups) {
    if (g.members.length > 1) {
      g.members.sort(
        (a, b) => a.asking_price_hkd - b.asking_price_hkd || a.asking_psf - b.asking_psf
      );
      g.primary = g.members[0];
      g.groupKey = g.members.map((m) => m.id).join("-");
    }
  }

  return groups;
}

export default function EstateListingsDrawer({
  estateCode,
  estateNameZh,
  districtCode,
  housingType,
  initialCount,
  onClose,
}: Props) {
  const { getDeltaClasses } = useColorScheme();
  const [activeTab, setActiveTab] = useState<DrawerTab>("listings");
  const [mobileFiltersOpen, setMobileFiltersOpen] = useState<boolean>(false);
  const [bedrooms, setBedrooms] = useState<EstateListingBedroomFilter>("ALL");
  const [marketType, setMarketType] = useState<HosMarketFilter>("all");
  const [selectedBlock, setSelectedBlock] = useState<string>("ALL");
  const [priceCutOnly, setPriceCutOnly] = useState<boolean>(false);
  const [mergeDuplicates, setMergeDuplicates] = useState<boolean>(true);
  const [sortBy, setSortBy] = useState<EstateListingSortBy>("price_asc");
  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>({});

  const [data, setData] = useState<EstateListingsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [transactions, setTransactions] = useState<TransactionRecord[]>([]);
  const [loadingTx, setLoadingTx] = useState<boolean>(false);
  const [valuationListing, setValuationListing] =
    useState<EstateListingItem | null>(null);

  // Reset filters, tabs & collapse mobile filters when switching estates
  useEffect(() => {
    if (estateCode) {
      setActiveTab("listings");
      setMobileFiltersOpen(false);
      setBedrooms("ALL");
      setMarketType("all");
      setSelectedBlock("ALL");
      setPriceCutOnly(false);
      setMergeDuplicates(true);
      setSortBy("price_asc");
      setExpandedGroups({});
      setData(null);
      setError(null);
      setTransactions([]);
      setValuationListing(null);
    }
  }, [estateCode]);

  // Close on Escape and lock body scroll while open
  useEffect(() => {
    if (!estateCode) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [estateCode, onClose]);

  const loadListings = useCallback(async () => {
    if (!estateCode) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetchEstateListings(estateCode, {
        bedrooms,
        priceCutOnly,
        marketType,
        sortBy,
        limit: 150,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "載入放盤資料失敗");
    } finally {
      setLoading(false);
    }
  }, [estateCode, bedrooms, priceCutOnly, marketType, sortBy]);

  useEffect(() => {
    loadListings();
  }, [loadListings]);

  useEffect(() => {
    if (!estateCode || !districtCode) return;
    let cancelled = false;
    setLoadingTx(true);
    fetchDistrictTransactions(districtCode, {
      estateCode,
      limit: 50,
    })
      .then((res) => {
        if (!cancelled) setTransactions(res.items || []);
      })
      .catch(() => {
        if (!cancelled) setTransactions([]);
      })
      .finally(() => {
        if (!cancelled) setLoadingTx(false);
      });
    return () => {
      cancelled = true;
    };
  }, [estateCode, districtCode]);

  const rawItems = useMemo(() => data?.items || [], [data?.items]);

  const availableBlocks = useMemo(() => {
    const set = new Set<string>();
    for (const item of rawItems) {
      if (item.block_label) set.add(item.block_label);
    }
    return Array.from(set).sort((a, b) => a.localeCompare(b, "zh-HK"));
  }, [rawItems]);

  const blockFilteredItems = useMemo(() => {
    if (selectedBlock === "ALL") return rawItems;
    return rawItems.filter((item) => item.block_label === selectedBlock);
  }, [rawItems, selectedBlock]);

  const displayGroups = useMemo<ListingGroup[]>(() => {
    if (mergeDuplicates) {
      return groupDuplicateListings(blockFilteredItems);
    }
    return blockFilteredItems.map((item) => ({
      groupKey: String(item.id),
      primary: item,
      members: [item],
      minPriceHkd: item.asking_price_hkd,
      maxPriceHkd: item.asking_price_hkd,
    }));
  }, [blockFilteredItems, mergeDuplicates]);

  if (!estateCode) return null;

  const displayName = data?.name_zh || estateNameZh;
  const isHos = (data?.housing_type || housingType) === "HOS";
  const totalCount = data?.active_listing_count ?? initialCount ?? 0;
  const medianTxPsf = data?.median_tx_psf_30d ?? null;
  const activeFilterCount =
    (bedrooms !== "ALL" ? 1 : 0) +
    (marketType !== "all" ? 1 : 0) +
    (selectedBlock !== "ALL" ? 1 : 0) +
    (priceCutOnly ? 1 : 0) +
    (!mergeDuplicates ? 1 : 0);
  const hasFilters = activeFilterCount > 0 || sortBy !== "price_asc";

  const toggleGroupExpand = (key: string) => {
    setExpandedGroups((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const renderPsfDeltaPill = (item: EstateListingItem) => {
    if (!medianTxPsf || medianTxPsf <= 0) return null;
    if (isHos && item.market_type !== "OPEN_MARKET") return null;
    const deltaPct = ((item.asking_psf - medianTxPsf) / medianTxPsf) * 100;
    if (Number.isNaN(deltaPct) || Math.abs(deltaPct) > 85) return null;
    const isBelow = deltaPct < 0;
    return (
      <span
        title={`對比屋苑30日成交中位實呎 ${formatPsf(medianTxPsf)}/呎`}
        className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[11px] font-semibold tabular-nums whitespace-nowrap ${
          isBelow
            ? "border-emerald-600/35 bg-emerald-600/12 text-emerald-700 dark:text-emerald-300"
            : deltaPct >= 10
            ? "border-red-600/35 bg-red-600/10 text-accent-down"
            : "border-amber-600/35 bg-amber-600/12 text-accent-warn"
        }`}
      >
        {isBelow
          ? `低於成交 ${deltaPct.toFixed(0)}%`
          : `+${deltaPct.toFixed(0)}%`}
      </span>
    );
  };

  const renderListingLink = (item: EstateListingItem) => {
    const unitOrTitle = item.unit_label || item.title || "";
    const href =
      item.source_url ||
      `https://www.google.com/search?q=${encodeURIComponent(
        `${displayName} ${unitOrTitle} 放盤 平面圖`.trim()
      )}`;
    const linkTooltip = item.source_url
      ? "查看原網站放盤及平面圖"
      : "搜尋該單位放盤及平面圖";
    return (
      <a
        href={href}
        target="_blank"
        rel="noopener noreferrer"
        title={linkTooltip}
        className="inline-flex items-center gap-0.5 font-semibold text-accent-ask hover:underline underline-offset-2 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-sky-500/60 rounded whitespace-nowrap shrink-0"
      >
        原盤 / 平面圖
        <ArrowUpRight className="h-3 w-3 shrink-0" />
      </a>
    );
  };

  const mobileShortCount =
    mergeDuplicates && displayGroups.length !== blockFilteredItems.length
      ? `${displayGroups.length}單位/${blockFilteredItems.length}盤`
      : `${blockFilteredItems.length}盤`;

  return (
    <div
      className="fixed inset-0 z-50 flex items-end md:items-stretch md:justify-end"
      role="dialog"
      aria-modal="true"
      aria-label={`${displayName} 現時放盤與最近成交`}
    >
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-black/50 backdrop-blur-[1px] transition-opacity"
        onClick={onClose}
      />

      {/* Drawer Panel (max-w-2xl on desktop, 94vh bottom sheet on mobile) */}
      <aside className="relative z-10 flex h-[94vh] md:h-full w-full md:max-w-2xl flex-col rounded-t-2xl md:rounded-none border-t md:border-t-0 md:border-l border-line bg-surface shadow-2xl overflow-hidden">
        {/* Pinned Top Section (strictly <= 120px on mobile when mobileFiltersOpen === false) */}
        <div data-testid="drawer-pinned-header" className="shrink-0">
          {/* Header: Row 1 (Title + Close) + Row 2 (Stats) + Row 3a (Tabs) */}
          <div className="border-b border-line px-3.5 pt-1.5 pb-1 md:px-5 md:pt-4 md:pb-3">
            {/* Row 1: Estate Name + Compact Close Button */}
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 min-w-0">
                <Building2 className="h-4 w-4 md:h-4.5 md:w-4.5 shrink-0 text-accent-ask" />
                <h2 className="text-[15px] md:text-lg font-bold leading-5 text-ink truncate">
                  {displayName}
                </h2>
                {isHos && (
                  <span className="shrink-0 rounded border border-amber-600/30 bg-amber-600/12 px-1.5 py-0.5 text-[11px] md:text-xs font-semibold leading-none text-accent-warn">
                    居屋
                  </span>
                )}
              </div>

              <button
                type="button"
                onClick={onClose}
                aria-label="關閉放盤抽屜"
                className="shrink-0 rounded-lg border border-line bg-inset p-0.5 md:p-1.5 text-muted hover:border-line-strong hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500/50 transition"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {/* Row 2 (Mobile Only): Single-line compact stats strip */}
            <div className="md:hidden mt-0.5 text-[11px] leading-[15px] text-muted tabular-nums whitespace-nowrap overflow-x-auto">
              <span>
                叫{" "}
                <strong className="font-semibold text-ink">
                  {formatHkdWan(data?.median_asking_price_hkd)}
                </strong>
                {" · "}
                <strong className="font-semibold text-accent-ask">
                  {formatPsf(data?.median_asking_psf)}/呎
                </strong>
              </span>
              {medianTxPsf && (
                <span>
                  {" | 成 "}
                  <strong className="font-semibold text-accent-up">
                    {formatPsf(medianTxPsf)}/呎
                  </strong>
                </span>
              )}
            </div>

            {/* Row 2 (Desktop Only): Detailed multi-metric stats */}
            <div className="hidden md:flex mt-1.5 flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted tabular-nums">
              <span>
                中位叫價：
                <strong className="font-semibold text-ink">
                  {formatHkdWan(data?.median_asking_price_hkd)}
                </strong>
              </span>
              <span>
                中位叫價實呎：
                <strong className="font-semibold text-accent-ask">
                  {formatPsf(data?.median_asking_psf)}/呎
                </strong>
              </span>
              {medianTxPsf && (
                <span>
                  30日成交實呎：
                  <strong className="font-semibold text-accent-up">
                    {formatPsf(medianTxPsf)}/呎
                  </strong>
                </span>
              )}
            </div>

            {/* Row 3a: Slim Dual Tabs */}
            <div
              role="tablist"
              className="mt-1 md:mt-3 flex items-center gap-1 rounded-lg border border-line bg-inset p-0.5 md:p-1 text-xs"
            >
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "listings"}
                onClick={() => setActiveTab("listings")}
                className={`flex-1 rounded-md px-2.5 py-0.5 md:py-1.5 font-semibold leading-4 tabular-nums transition ${
                  activeTab === "listings"
                    ? "bg-surface text-accent-ask border border-line shadow-xs"
                    : "text-muted hover:text-ink border border-transparent"
                }`}
              >
                <span className="md:hidden">放盤 ({totalCount})</span>
                <span className="hidden md:inline">現時放盤 ({totalCount})</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "transactions"}
                onClick={() => setActiveTab("transactions")}
                className={`flex-1 rounded-md px-2.5 py-0.5 md:py-1.5 font-semibold leading-4 tabular-nums transition ${
                  activeTab === "transactions"
                    ? "bg-surface text-accent-up border border-line shadow-xs"
                    : "text-muted hover:text-ink border border-transparent"
                }`}
              >
                <span className="md:hidden">
                  成交 ({loadingTx ? "…" : transactions.length})
                </span>
                <span className="hidden md:inline">
                  最近成交 ({loadingTx ? "…" : transactions.length})
                </span>
              </button>
            </div>
          </div>

          {/* Row 3b (Mobile Only): Slim Sort + Count + Filter Drawer Toggle */}
          {activeTab === "listings" && (
            <div className="md:hidden flex items-center justify-between gap-2 border-b border-line bg-inset/50 px-3.5 py-1">
              <div className="flex items-center gap-1.5 min-w-0">
                <select
                  aria-label="放盤排序"
                  value={sortBy}
                  onChange={(e) =>
                    setSortBy(e.target.value as EstateListingSortBy)
                  }
                  className="rounded-md border border-line bg-surface px-1.5 py-0.5 text-xs font-medium text-ink focus:border-line-strong focus:outline-none"
                >
                  {SORT_OPTIONS.map((o) => (
                    <option
                      key={o.value}
                      value={o.value}
                      className="bg-surface text-ink"
                    >
                      {o.label}
                    </option>
                  ))}
                </select>
                <span className="text-[11px] tabular-nums text-subtle whitespace-nowrap">
                  {mobileShortCount}
                </span>
              </div>

              <button
                type="button"
                aria-expanded={mobileFiltersOpen}
                onClick={() => setMobileFiltersOpen((v) => !v)}
                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold whitespace-nowrap transition ${
                  mobileFiltersOpen || activeFilterCount > 0
                    ? "border-sky-600/45 bg-sky-600/12 text-accent-ask"
                    : "border-line bg-surface text-ink"
                }`}
              >
                <SlidersHorizontal className="h-3 w-3" />
                <span>
                  篩選{activeFilterCount > 0 ? ` (${activeFilterCount})` : ""}{" "}
                  {mobileFiltersOpen ? "▴" : "▾"}
                </span>
              </button>
            </div>
          )}
        </div>

        {/* Collapsible Filter Block: hidden on mobile unless mobileFiltersOpen === true; always visible on md+ */}
        {activeTab === "listings" && (
          <div
            data-testid="drawer-filters-panel"
            className={
              mobileFiltersOpen
                ? "block shrink-0 space-y-2 border-b border-line bg-inset/50 px-3.5 py-2 text-xs md:block md:space-y-2.5 md:px-5 md:py-3"
                : "hidden shrink-0 border-b border-line bg-inset/50 text-xs md:block md:space-y-2.5 md:px-5 md:py-3"
            }
          >
            {/* Row 1: Bedrooms + Price Cut + Merge Duplicates */}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div
                role="group"
                aria-label="放盤房型篩選"
                className="inline-flex flex-wrap rounded-lg border border-line bg-surface p-0.5"
              >
                {BEDROOM_OPTIONS.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => setBedrooms(opt.value)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition whitespace-nowrap ${
                      bedrooms === opt.value
                        ? "bg-inset text-accent-ask border border-line-strong shadow-xs font-semibold"
                        : "text-muted hover:text-ink border border-transparent"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  aria-pressed={priceCutOnly}
                  onClick={() => setPriceCutOnly((v) => !v)}
                  className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition whitespace-nowrap ${
                    priceCutOnly
                      ? "border-amber-600/45 bg-amber-600/15 text-accent-warn"
                      : "border-line bg-surface text-muted hover:border-line-strong hover:text-ink"
                  }`}
                >
                  <Tag className="h-3.5 w-3.5" />
                  只看減價盤
                </button>

                <button
                  type="button"
                  aria-pressed={mergeDuplicates}
                  onClick={() => setMergeDuplicates((v) => !v)}
                  className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition whitespace-nowrap ${
                    mergeDuplicates
                      ? "border-sky-600/40 bg-sky-600/12 text-accent-ask"
                      : "border-line bg-surface text-muted hover:border-line-strong hover:text-ink"
                  }`}
                >
                  <Layers className="h-3.5 w-3.5" />
                  合併重複單位
                </button>
              </div>
            </div>

            {/* Row 2: HOS Market Filter (when HOS) + Desktop Sort + Count + Reset */}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                {isHos && (
                  <div
                    role="group"
                    aria-label="居屋市場類別篩選"
                    className="inline-flex rounded-lg border border-line bg-surface p-0.5"
                  >
                    {HOS_MARKET_OPTIONS.map((opt) => (
                      <button
                        key={opt.value}
                        type="button"
                        onClick={() => setMarketType(opt.value)}
                        className={`rounded-md px-2.5 py-1 text-xs font-medium transition whitespace-nowrap ${
                          marketType === opt.value
                            ? "bg-inset text-purple-700 dark:text-purple-300 border border-line-strong shadow-xs font-semibold"
                            : "text-muted hover:text-ink border border-transparent"
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                )}

                <div className="hidden md:flex items-center gap-1.5">
                  <label
                    htmlFor="estate-listings-sort"
                    className="text-xs font-medium text-muted whitespace-nowrap"
                  >
                    排序：
                  </label>
                  <select
                    id="estate-listings-sort"
                    value={sortBy}
                    onChange={(e) =>
                      setSortBy(e.target.value as EstateListingSortBy)
                    }
                    className="rounded-lg border border-line bg-surface px-2.5 py-1 text-xs font-medium text-ink focus:border-line-strong focus:outline-none"
                  >
                    {SORT_OPTIONS.map((o) => (
                      <option
                        key={o.value}
                        value={o.value}
                        className="bg-surface text-ink"
                      >
                        {o.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <span className="hidden md:inline text-xs tabular-nums text-subtle">
                  顯示 {displayGroups.length}
                  {mergeDuplicates && displayGroups.length !== blockFilteredItems.length
                    ? ` 個單位 (${blockFilteredItems.length} 盤)`
                    : " 盤"}
                </span>
                {hasFilters && (
                  <button
                    type="button"
                    onClick={() => {
                      setBedrooms("ALL");
                      setMarketType("all");
                      setSelectedBlock("ALL");
                      setPriceCutOnly(false);
                      setMergeDuplicates(true);
                      setSortBy("price_asc");
                    }}
                    className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2 py-1 text-xs font-medium text-muted hover:border-line-strong hover:text-ink transition"
                  >
                    <RotateCcw className="h-3 w-3" />
                    重設
                  </button>
                )}
              </div>
            </div>

            {/* Row 3: Single-line horizontally scrollable 座數 (Block) Filter Strip */}
            {availableBlocks.length >= 2 && (
              <div
                data-testid="block-filter-strip"
                className="flex items-center gap-1.5 overflow-x-auto flex-nowrap pt-0.5 pb-0.5"
              >
                <span className="text-xs text-subtle whitespace-nowrap shrink-0">
                  座數：
                </span>
                <button
                  type="button"
                  onClick={() => setSelectedBlock("ALL")}
                  className={`rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap shrink-0 transition ${
                    selectedBlock === "ALL"
                      ? "border-line-strong bg-surface text-ink font-semibold"
                      : "border-line bg-inset/60 text-muted hover:text-ink"
                  }`}
                >
                  全部座數
                </button>
                {availableBlocks.map((blk) => (
                  <button
                    key={blk}
                    type="button"
                    onClick={() => setSelectedBlock(blk)}
                    className={`rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap shrink-0 transition ${
                      selectedBlock === blk
                        ? "border-sky-600/45 bg-sky-600/12 text-accent-ask font-semibold"
                        : "border-line bg-inset/60 text-muted hover:text-ink"
                    }`}
                  >
                    {blk}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Drawer Scrollable Body */}
        <div
          data-testid="drawer-scroll-body"
          className="flex-1 min-h-0 overflow-y-auto px-3.5 md:px-5 pt-3 pb-3"
        >
          {activeTab === "listings" ? (
            <>
              {error && (
                <div className="my-3 rounded-xl border border-red-600/30 bg-red-600/10 p-3 text-xs text-accent-down">
                  {error}
                </div>
              )}

              {loading && !data ? (
                <div className="divide-y divide-line">
                  {[1, 2, 3, 4, 5, 6].map((i) => (
                    <div key={i} className="py-3 space-y-2 animate-pulse">
                      <div className="flex justify-between gap-4">
                        <div className="h-4 w-48 rounded bg-inset" />
                        <div className="h-5 w-20 rounded bg-inset" />
                      </div>
                      <div className="flex justify-between gap-4">
                        <div className="h-3.5 w-60 rounded bg-inset" />
                        <div className="h-3.5 w-24 rounded bg-inset" />
                      </div>
                    </div>
                  ))}
                </div>
              ) : displayGroups.length === 0 ? (
                <div className="my-8 rounded-xl border border-dashed border-line px-5 py-10 text-center">
                  <p className="text-sm font-semibold text-muted">
                    現時暫無符合條件的放盤
                  </p>
                  <p className="mt-1 text-xs text-subtle">
                    可嘗試放寬房型、座數、市場類別或取消「只看減價盤」篩選
                  </p>
                  {hasFilters && (
                    <button
                      type="button"
                      onClick={() => {
                        setBedrooms("ALL");
                        setMarketType("all");
                        setSelectedBlock("ALL");
                        setPriceCutOnly(false);
                        setMergeDuplicates(true);
                        setSortBy("price_asc");
                      }}
                      className="mt-3 inline-flex items-center gap-1 rounded-lg border border-line bg-inset px-3 py-1.5 text-xs font-semibold text-ink hover:border-line-strong transition"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      重設篩選條件
                    </button>
                  )}
                </div>
              ) : (
                <div
                  className={`divide-y divide-line transition-opacity duration-150 ${
                    loading ? "opacity-60" : "opacity-100"
                  }`}
                >
                  {displayGroups.map((group) => {
                    const item = group.primary;
                    const enriched = getEnrichedUnitInfo(item);
                    const enrichedItem: EstateListingItem =
                      enriched.unitLabel !== item.unit_label ||
                      enriched.blockLabel !== item.block_label ||
                      enriched.flatLabel !== item.flat_label
                        ? {
                            ...item,
                            unit_label: enriched.unitLabel,
                            block_label: enriched.blockLabel,
                            flat_label: enriched.flatLabel,
                          }
                        : item;
                    const roomBadge = formatRoomBadge(
                      item.bedrooms,
                      item.bedrooms_estimated
                    );
                    const marketBadge = getMarketBadge(item.market_type, isHos);
                    const otherMembers = group.members.filter(
                      (sub) => sub.id !== item.id
                    );
                    const hasMultiple = otherMembers.length > 0;
                    const isExpanded = Boolean(expandedGroups[group.groupKey]);
                    const priceRangeLabel =
                      group.minPriceHkd === group.maxPriceHkd
                        ? formatHkdWan(group.minPriceHkd)
                        : `${formatHkdWan(group.minPriceHkd)}–${formatHkdWan(
                            group.maxPriceHkd
                          )}`;

                    return (
                      <div
                        key={group.groupKey}
                        data-testid="listing-card-row"
                        className="py-2.5 md:py-3.5 hover:bg-hover/25 -mx-2 px-2 rounded-lg transition-colors"
                      >
                        <div className="flex items-start justify-between gap-2.5 md:gap-3">
                          {/* Left: Unit / Badges / Title */}
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="text-sm font-semibold text-ink">
                                {enriched.unitLabel}
                              </span>
                              {roomBadge && (
                                <span className="rounded bg-sky-600/10 border border-sky-600/20 px-1.5 py-0.5 text-[11px] md:text-xs font-medium text-accent-ask whitespace-nowrap">
                                  {roomBadge}
                                </span>
                              )}
                              {marketBadge && (
                                <span
                                  className={`rounded border px-1.5 py-0.5 text-[11px] md:text-xs font-semibold whitespace-nowrap ${marketBadge.className}`}
                                >
                                  {marketBadge.label}
                                </span>
                              )}
                              <span className="text-xs font-medium tabular-nums text-muted whitespace-nowrap">
                                實 {Math.round(item.usable_area_sqft)} 呎
                              </span>
                            </div>

                            {item.title && item.title !== item.unit_label && (
                              <p
                                className="mt-0.5 md:mt-1 text-xs text-muted line-clamp-1"
                                title={stripMarkdown(item.title)}
                              >
                                {stripMarkdown(item.title)}
                              </p>
                            )}
                          </div>

                          {/* Right: Price / PSF + Delta Pill / Price Cut Badge */}
                          <div className="shrink-0 text-right">
                            <div className="flex items-baseline justify-end gap-1.5">
                              {item.original_price_hkd &&
                                item.original_price_hkd > item.asking_price_hkd && (
                                  <span className="text-xs line-through tabular-nums text-subtle">
                                    {formatHkdWan(item.original_price_hkd)}
                                  </span>
                                )}
                              <span className="text-base font-bold tabular-nums text-ink">
                                {formatHkdWan(item.asking_price_hkd)}
                              </span>
                            </div>

                            <div className="mt-0.5 flex items-center justify-end gap-1.5 flex-wrap">
                              <span className="text-xs font-semibold tabular-nums text-accent-ask">
                                {formatPsf(item.asking_psf)}/呎
                              </span>
                              {renderPsfDeltaPill(item)}
                            </div>

                            {item.is_price_cut && (
                              <div className="mt-0.5">
                                <span className="inline-flex items-center rounded border border-amber-600/35 bg-amber-600/12 px-1.5 py-0.5 text-[11px] font-semibold tabular-nums text-accent-warn whitespace-nowrap">
                                  {item.price_cut_pct !== null &&
                                  item.price_cut_pct !== undefined
                                    ? `減 ${Math.abs(item.price_cut_pct).toFixed(1)}%`
                                    : "減價盤"}
                                </span>
                              </div>
                            )}
                          </div>
                        </div>

                        {/* Single-line Bottom Meta Row: Agency + Date + 估價/按揭 + Original Link (never wraps) */}
                        <div className="mt-1.5 flex items-center justify-between gap-2 text-[11px] md:text-xs text-subtle whitespace-nowrap">
                          <div className="flex items-center gap-1.5 md:gap-2 min-w-0">
                            <span className="rounded border border-line bg-inset px-1.5 py-0.5 font-medium text-muted shrink-0">
                              {SOURCE_NAME_ZH[item.source] || item.source}
                            </span>
                            <span className="tabular-nums shrink-0">
                              {item.observed_date}
                            </span>
                          </div>
                          <div className="flex items-center gap-2 shrink-0">
                            <button
                              type="button"
                              onClick={() => setValuationListing(enrichedItem)}
                              className="inline-flex items-center gap-0.5 rounded-full border border-emerald-600/35 bg-emerald-600/10 px-2 py-0.5 text-[11px] font-semibold text-accent-up hover:bg-emerald-600/20 whitespace-nowrap shrink-0 transition"
                            >
                              <Calculator className="h-3 w-3 shrink-0" />
                              估價/按揭
                            </button>
                            {renderListingLink(item)}
                          </div>
                        </div>

                        {/* Duplicate Group Expand Button (strictly single-line whitespace-nowrap) */}
                        {hasMultiple && (
                          <div className="mt-1.5">
                            <button
                              type="button"
                              onClick={() => toggleGroupExpand(group.groupKey)}
                              className="inline-flex items-center gap-1 rounded-full border border-sky-600/35 bg-sky-600/10 px-2.5 py-0.5 text-xs font-semibold tabular-nums text-accent-ask hover:bg-sky-600/20 whitespace-nowrap transition"
                            >
                              {isExpanded ? (
                                <ChevronDown className="h-3 w-3 shrink-0" />
                              ) : (
                                <ChevronRight className="h-3 w-3 shrink-0" />
                              )}
                              同盤 {group.members.length} 代理 ({priceRangeLabel})
                            </button>
                          </div>
                        )}

                        {/* Expanded Duplicate Agency Listings (excluding parent already shown above) */}
                        {hasMultiple && isExpanded && (
                          <div
                            data-testid="expanded-duplicate-list"
                            className="mt-2 ml-2.5 border-l-2 border-line pl-2.5 space-y-1.5"
                          >
                            {otherMembers.map((sub) => {
                              const subMarket = getMarketBadge(
                                sub.market_type,
                                isHos
                              );
                              const subEnriched = getEnrichedUnitInfo(sub);
                              const subForModal: EstateListingItem =
                                subEnriched.unitLabel !== sub.unit_label ||
                                subEnriched.blockLabel !== sub.block_label ||
                                subEnriched.flatLabel !== sub.flat_label
                                  ? {
                                      ...sub,
                                      unit_label: subEnriched.unitLabel,
                                      block_label: subEnriched.blockLabel,
                                      flat_label: subEnriched.flatLabel,
                                    }
                                  : sub;
                              return (
                                <div
                                  key={sub.id}
                                  data-testid="expanded-duplicate-row"
                                  className="flex items-center justify-between gap-2.5 rounded-lg border border-line bg-inset/60 px-2.5 py-2 text-xs"
                                >
                                  <div className="min-w-0 flex-1">
                                    <div className="flex items-center justify-between gap-2 text-[11px] whitespace-nowrap">
                                      <div className="flex items-center gap-1.5 min-w-0">
                                        <span className="rounded border border-line bg-surface px-1.5 py-0.5 font-medium text-muted shrink-0">
                                          {SOURCE_NAME_ZH[sub.source] || sub.source}
                                        </span>
                                        {subMarket && (
                                          <span
                                            className={`rounded border px-1.5 py-0.5 font-semibold shrink-0 ${subMarket.className}`}
                                          >
                                            {subMarket.label}
                                          </span>
                                        )}
                                        <span className="tabular-nums text-subtle shrink-0">
                                          {sub.observed_date}
                                        </span>
                                      </div>
                                      <div className="flex items-center gap-1.5 shrink-0">
                                        <button
                                          type="button"
                                          onClick={() => setValuationListing(subForModal)}
                                          className="inline-flex items-center gap-0.5 rounded-full border border-line bg-surface px-2 py-0.5 text-[11px] font-medium text-muted hover:text-accent-up hover:border-emerald-600/40 whitespace-nowrap transition"
                                        >
                                          估價/按揭
                                        </button>
                                        {renderListingLink(sub)}
                                      </div>
                                    </div>
                                    {sub.title && (
                                      <div
                                        className="mt-0.5 truncate text-muted"
                                        title={stripMarkdown(sub.title)}
                                      >
                                        {stripMarkdown(sub.title)}
                                      </div>
                                    )}
                                  </div>
                                  <div className="shrink-0 text-right tabular-nums">
                                    <div className="font-bold text-ink">
                                      {formatHkdWan(sub.asking_price_hkd)}
                                    </div>
                                    <div className="text-accent-ask">
                                      {formatPsf(sub.asking_psf)}/呎
                                    </div>
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </>
          ) : (
            /* Tab 2: 最近成交 (Recent Actual Transactions for this Estate) */
            <div>
              {loadingTx ? (
                <div className="py-10 text-center text-xs text-muted">
                  載入最近成交紀錄中...
                </div>
              ) : transactions.length === 0 ? (
                <div className="my-8 rounded-xl border border-dashed border-line px-5 py-10 text-center">
                  <p className="text-sm font-semibold text-muted">
                    此屋苑暫無近期實質成交紀錄
                  </p>
                </div>
              ) : (
                <div className="divide-y divide-line">
                  {transactions.map((tx) => {
                    const unitText =
                      [tx.block_or_phase, tx.floor_band, tx.unit]
                        .filter(Boolean)
                        .join(" ") || "—";
                    const href =
                      tx.source_url ||
                      `https://www.google.com/search?q=${encodeURIComponent(
                        `${tx.estate_name_zh} ${
                          unitText !== "—" ? unitText : ""
                        } 平面圖`.trim()
                      )}`;
                    return (
                      <div
                        key={tx.id}
                        className="flex items-center justify-between gap-3 py-2.5 md:py-3 text-xs hover:bg-hover/25 -mx-2 px-2 rounded-lg transition-colors"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="tabular-nums text-muted">
                              {tx.tx_date}
                            </span>
                            <a
                              href={href}
                              target="_blank"
                              rel="noopener noreferrer"
                              title={
                                tx.source_url
                                  ? "查看原網站成交及平面圖"
                                  : "搜尋該單位平面圖"
                              }
                              className="inline-flex items-center gap-0.5 font-semibold text-ink hover:text-accent-ask hover:underline underline-offset-2"
                            >
                              <span className="truncate max-w-[220px] md:max-w-[280px]">
                                {unitText}
                              </span>
                              <ArrowUpRight className="h-3 w-3 shrink-0 opacity-65" />
                            </a>
                          </div>
                          <div className="mt-1 flex items-center gap-2 text-subtle tabular-nums">
                            <span>實 {Math.round(tx.saleable_area_sqft)} 呎</span>
                            <span>·</span>
                            <span>{SOURCE_NAME_ZH[tx.source] || tx.source}</span>
                          </div>
                        </div>

                        <div className="shrink-0 text-right tabular-nums">
                          <div className="text-sm font-bold text-ink">
                            {formatHkdWan(tx.price_hkd)}
                          </div>
                          <div className="flex items-center justify-end gap-1.5">
                            <span className="font-semibold text-accent-up">
                              {formatPsf(tx.price_per_sqft)}/呎
                            </span>
                            {tx.gain_loss_pct !== null && (
                              <span
                                className={`font-semibold ${getDeltaClasses(
                                  tx.gain_loss_pct
                                )}`}
                              >
                                {formatPct(tx.gain_loss_pct)}
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>
      </aside>

      {/* Quick Bank Valuation & Mortgage Check Modal */}
      <QuickMortgageModal
        open={Boolean(valuationListing)}
        estateCode={estateCode}
        estateNameZh={displayName}
        listing={valuationListing}
        estateMedianTxPsf={medianTxPsf}
        onClose={() => setValuationListing(null)}
      />
    </div>
  );
}
