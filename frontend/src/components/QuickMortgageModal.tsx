"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import {
  AlertTriangle,
  ArrowUpRight,
  Calculator,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Edit3,
  Loader2,
  MapPin,
  RefreshCw,
  X,
} from "lucide-react";
import {
  checkBankValuation,
  fetchOverview,
  formatHkdWan,
  formatPsf,
  saveManualBankValuation,
} from "@/lib/api";
import type {
  BankValuationStatus,
  EstateListingItem,
  ValuationCheckResponse,
} from "@/lib/types";

interface Props {
  open: boolean;
  estateCode: string;
  estateNameZh: string;
  listing: EstateListingItem | null;
  estateMedianTxPsf?: number | null;
  onClose: () => void;
}

type BankKey = "hsbc" | "hsb" | "citi";

let cachedEffectiveHCap: number | null = null;

const FLOOR_PRESETS = [
  { label: "低層 6/F", value: "6" },
  { label: "中層 18/F", value: "18" },
  { label: "高層 32/F", value: "32" },
];

const STRESS_BPS_STEPS = [
  { label: "+0.125%", deltaPct: 0.125 },
  { label: "+0.25%", deltaPct: 0.25 },
  { label: "+0.50%", deltaPct: 0.5 },
];

function parseInitialAddress(listing: EstateListingItem | null): {
  block: string;
  floor: string;
  flat: string;
} {
  if (!listing) return { block: "", floor: "18", flat: "" };
  const combined = `${listing.unit_label || ""} ${listing.title || ""}`;

  let block = listing.block_label || "";
  if (!block) {
    const mTower = combined.match(/([\u4e00-\u9fff]{2,5}閣)/);
    const mBlk = combined.match(/(?:第)?([A-Z0-9]{1,3})\s*座/i);
    if (mTower) block = mTower[1];
    else if (mBlk) block = `${mBlk[1].toUpperCase()}座`;
  }

  let floor = "18";
  const mExactFloor = combined.match(/(\d{1,2})\s*(?:樓|\/F)/i);
  if (mExactFloor) {
    floor = mExactFloor[1];
  } else {
    const bandTxt = `${listing.floor_band || ""} ${combined}`;
    if (bandTxt.includes("極高層") || bandTxt.includes("高層")) floor = "32";
    else if (bandTxt.includes("低層") || bandTxt.includes("地下")) floor = "6";
    else floor = "18";
  }

  let flat = (listing.flat_label || "").replace(/室$/, "");
  if (!flat) {
    const mFlat = combined.match(/([A-Z0-9]{1,3})\s*室/i);
    if (mFlat) flat = mFlat[1].toUpperCase();
  }

  return { block, floor, flat };
}

function formatWanInput(priceHkd: number): string {
  if (!priceHkd || priceHkd <= 0) return "";
  const wan = priceHkd / 10000;
  return Number.isInteger(wan) ? String(wan) : wan.toFixed(1);
}

/** HK Ad Valorem Stamp Duty (Scale 2 — 2025/26 Budget rates, $4M threshold = $100) */
function calcHkStampDuty(priceHkd: number): number {
  if (priceHkd <= 0) return 0;
  if (priceHkd <= 4_000_000) return 100;
  if (priceHkd <= 4_323_780) return Math.round(100 + (priceHkd - 4_000_000) * 0.2);
  if (priceHkd <= 4_500_000) return Math.round(priceHkd * 0.015);
  if (priceHkd <= 4_935_480) return Math.round(67_500 + (priceHkd - 4_500_000) * 0.1);
  if (priceHkd <= 6_000_000) return Math.round(priceHkd * 0.0225);
  if (priceHkd <= 6_642_860) return Math.round(135_000 + (priceHkd - 6_000_000) * 0.1);
  if (priceHkd <= 9_000_000) return Math.round(priceHkd * 0.03);
  if (priceHkd <= 10_080_000) return Math.round(270_000 + (priceHkd - 9_000_000) * 0.1);
  if (priceHkd <= 20_000_000) return Math.round(priceHkd * 0.0375);
  if (priceHkd <= 21_739_120) return Math.round(750_000 + (priceHkd - 20_000_000) * 0.1);
  return Math.round(priceHkd * 0.0425);
}

function calcMonthlyPayment(principal: number, annualRatePct: number, years: number): number {
  if (principal <= 0 || years <= 0) return 0;
  const n = years * 12;
  const r = annualRatePct / 100 / 12;
  if (r <= 0) return Math.round(principal / n);
  const factor = Math.pow(1 + r, n);
  return Math.round((principal * r * factor) / (factor - 1));
}

function statusPillMeta(status: BankValuationStatus): {
  label: string;
  className: string;
} {
  switch (status) {
    case "LIVE":
      return {
        label: "即時估價",
        className:
          "border-emerald-600/35 bg-emerald-600/12 text-emerald-700 dark:text-emerald-300",
      };
    case "MANUAL":
      return {
        label: "手動更新",
        className: "border-sky-600/35 bg-sky-600/12 text-accent-ask",
      };
    case "BLOCKED":
      return {
        label: "需官網查價",
        className: "border-amber-600/35 bg-amber-600/10 text-accent-warn",
      };
    case "NOT_FOUND":
      return {
        label: "未配對單位",
        className: "border-line bg-inset text-muted",
      };
    default:
      return {
        label: "暫無數據",
        className: "border-line bg-inset text-subtle",
      };
  }
}

export default function QuickMortgageModal({
  open,
  estateCode,
  estateNameZh,
  listing,
  estateMedianTxPsf,
  onClose,
}: Props) {
  const [block, setBlock] = useState("");
  const [floor, setFloor] = useState("18");
  const [flat, setFlat] = useState("");
  const [addressEditorOpen, setAddressEditorOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  const [result, setResult] = useState<ValuationCheckResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Collapsible all-banks manual entry state (in 萬 HKD)
  const [manualOpen, setManualOpen] = useState(false);
  const [manualHsbcWan, setManualHsbcWan] = useState("");
  const [manualHsbWan, setManualHsbWan] = useState("");
  const [manualCitiWan, setManualCitiWan] = useState("");
  const [savingManual, setSavingManual] = useState(false);

  // Inline single-bank quick entry state
  const [inlineBank, setInlineBank] = useState<BankKey | null>(null);
  const [inlineValWan, setInlineValWan] = useState("");
  const [savingInline, setSavingInline] = useState(false);

  // Mortgage calculator controls (sync live effective_h_cap from /api/v1/overview)
  const [liveEffectiveCap, setLiveEffectiveCap] = useState<number>(
    cachedEffectiveHCap ?? 3.75
  );
  const [rateTouched, setRateTouched] = useState<boolean>(false);
  const [offerPriceWan, setOfferPriceWan] = useState<string>("");
  const [ltvPct, setLtvPct] = useState<70 | 80 | 90>(70);
  const [ratePct, setRatePct] = useState<string>(
    (cachedEffectiveHCap ?? 3.75).toFixed(2)
  );
  const [tenorYears, setTenorYears] = useState<25 | 30>(30);

  useEffect(() => {
    if (!open) return;
    if (cachedEffectiveHCap !== null) {
      setLiveEffectiveCap(cachedEffectiveHCap);
      if (!rateTouched) {
        setRatePct(cachedEffectiveHCap.toFixed(2));
      }
      return;
    }
    let cancelled = false;
    fetchOverview("PRIVATE", "30D")
      .then((ov) => {
        const cap = ov?.macro_pulse?.rates?.effective_h_cap;
        if (!cancelled && typeof cap === "number" && cap > 0) {
          cachedEffectiveHCap = cap;
          setLiveEffectiveCap(cap);
          setRatePct((prev) => (rateTouched ? prev : cap.toFixed(2)));
        }
      })
      .catch(() => {
        // keep 3.75% fallback
      });
    return () => {
      cancelled = true;
    };
  }, [open, rateTouched]);

  const ratePresets = useMemo(
    () => [
      {
        label: `H按封頂 ${liveEffectiveCap.toFixed(2)}%`,
        value: liveEffectiveCap.toFixed(2),
      },
      { label: "定息 2.93%", value: "2.93" },
    ],
    [liveEffectiveCap]
  );

  const runLookup = useCallback(
    async (
      blk: string,
      fl: string,
      ft: string,
      forceRefresh: boolean = false
    ) => {
      if (!listing) return;
      setLoading(true);
      setError(null);
      setInlineBank(null);
      try {
        const res = await checkBankValuation({
          estate_code: estateCode,
          estate_name_zh: estateNameZh,
          block: blk,
          floor: fl,
          flat: ft,
          usable_area_sqft: listing.usable_area_sqft,
          asking_price_hkd: listing.asking_price_hkd,
          force_refresh: forceRefresh,
        });
        setResult(res);
        setManualHsbcWan(
          res.banks.hsbc.val_hkd ? String(Math.round(res.banks.hsbc.val_hkd / 10000)) : ""
        );
        setManualHsbWan(
          res.banks.hsb.val_hkd ? String(Math.round(res.banks.hsb.val_hkd / 10000)) : ""
        );
        setManualCitiWan(
          res.banks.citi.val_hkd ? String(Math.round(res.banks.citi.val_hkd / 10000)) : ""
        );
      } catch (err) {
        setError(err instanceof Error ? err.message : "估價查詢失敗");
      } finally {
        setLoading(false);
      }
    },
    [estateCode, estateNameZh, listing]
  );

  // Auto-populate address, counter-offer price & trigger cached/live lookup on open
  useEffect(() => {
    if (!open || !listing) return;
    const parsed = parseInitialAddress(listing);
    setBlock(parsed.block);
    setFloor(parsed.floor);
    setFlat(parsed.flat);
    setAddressEditorOpen(!parsed.block || !parsed.flat);
    setOfferPriceWan(formatWanInput(listing.asking_price_hkd));
    setManualOpen(false);
    setInlineBank(null);
    setInlineValWan("");
    setCopied(false);
    setResult(null);
    runLookup(parsed.block, parsed.floor, parsed.flat, false);
  }, [open, listing, runLookup]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [open, onClose]);

  const fullAddressStr = useMemo(() => {
    const parts = [
      estateNameZh,
      block,
      floor ? `${floor}樓` : "",
      flat ? `${flat}室` : "",
    ].filter(Boolean);
    return parts.join(" ");
  }, [estateNameZh, block, floor, flat]);

  const handleCopyAddress = async () => {
    try {
      await navigator.clipboard.writeText(fullAddressStr);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard denial
    }
  };

  const handleSaveManual = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!listing) return;
    setSavingManual(true);
    setError(null);
    const parseWan = (s: string): number | undefined => {
      const t = s.trim();
      if (!t) return undefined;
      const n = Number(t);
      if (Number.isNaN(n) || n <= 0) return undefined;
      return Math.round(n * 10000);
    };
    try {
      const res = await saveManualBankValuation({
        estate_code: estateCode,
        estate_name_zh: estateNameZh,
        block,
        floor,
        flat,
        usable_area_sqft: listing.usable_area_sqft,
        asking_price_hkd: listing.asking_price_hkd,
        hsbc_val_hkd: parseWan(manualHsbcWan),
        hsb_val_hkd: parseWan(manualHsbWan),
        citi_val_hkd: parseWan(manualCitiWan),
      });
      setResult(res);
      setManualOpen(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "儲存手動估價失敗");
    } finally {
      setSavingManual(false);
    }
  };

  const handleSaveInlineBank = async (bankKey: BankKey) => {
    if (!listing) return;
    const n = Number(inlineValWan.trim());
    if (Number.isNaN(n) || n <= 0) return;
    const valHkd = Math.round(n * 10000);
    setSavingInline(true);
    setError(null);
    try {
      const payload: {
        estate_code: string;
        estate_name_zh: string;
        block: string;
        floor: string;
        flat: string;
        usable_area_sqft: number;
        asking_price_hkd: number;
        hsbc_val_hkd?: number;
        hsb_val_hkd?: number;
        citi_val_hkd?: number;
      } = {
        estate_code: estateCode,
        estate_name_zh: estateNameZh,
        block,
        floor,
        flat,
        usable_area_sqft: listing.usable_area_sqft,
        asking_price_hkd: listing.asking_price_hkd,
      };
      if (bankKey === "hsbc") payload.hsbc_val_hkd = valHkd;
      if (bankKey === "hsb") payload.hsb_val_hkd = valHkd;
      if (bankKey === "citi") payload.citi_val_hkd = valHkd;

      const res = await saveManualBankValuation(payload);
      setResult(res);
      if (bankKey === "hsbc") setManualHsbcWan(String(Math.round(valHkd / 10000)));
      if (bankKey === "hsb") setManualHsbWan(String(Math.round(valHkd / 10000)));
      if (bankKey === "citi") setManualCitiWan(String(Math.round(valHkd / 10000)));
      setInlineBank(null);
      setInlineValWan("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "儲存手動估價失敗");
    } finally {
      setSavingInline(false);
    }
  };

  const askingPriceHkd = listing?.asking_price_hkd || 0;
  const usableArea = listing?.usable_area_sqft || 0;

  const effectivePriceHkd = useMemo(() => {
    const parsed = Number(offerPriceWan);
    if (!Number.isNaN(parsed) && parsed > 0) {
      return Math.round(parsed * 10000);
    }
    return askingPriceHkd;
  }, [offerPriceWan, askingPriceHkd]);

  const isCounterOffer =
    askingPriceHkd > 0 && Math.abs(effectivePriceHkd - askingPriceHkd) >= 1000;

  const valuationReady = !loading && Boolean(result?.reference_val_hkd);

  // Live verdict recalculated against effectivePriceHkd
  const liveVerdict = useMemo(() => {
    const refVal = result?.reference_val_hkd;
    if (!refVal || refVal <= 0 || effectivePriceHkd <= 0) {
      return {
        diffPct: null as number | null,
        code: "UNKNOWN" as ValuationCheckResponse["verdict"],
        label: "",
      };
    }
    const diffPct = ((effectivePriceHkd - refVal) / refVal) * 100;
    if (diffPct <= 0) {
      return {
        diffPct,
        code: "UNDER_OR_FAIR" as const,
        label: "估足價 / 低水合理",
      };
    }
    if (diffPct <= 5) {
      return {
        diffPct,
        code: "SLIGHTLY_HIGH" as const,
        label: "略高於估價，有議價空間",
      };
    }
    return {
      diffPct,
      code: "OVERPRICED" as const,
      label: "明顯高於估價 / 抬錢風險",
    };
  }, [result?.reference_val_hkd, effectivePriceHkd]);

  const fallbackCompEstHkd = useMemo(() => {
    if (!estateMedianTxPsf || estateMedianTxPsf <= 0 || usableArea <= 0) return null;
    return Math.round(estateMedianTxPsf * usableArea);
  }, [estateMedianTxPsf, usableArea]);

  // Mortgage & upfront cash calculations
  const mortgage = useMemo(() => {
    const price = effectivePriceHkd;
    const refVal = valuationReady && result?.reference_val_hkd ? result.reference_val_hkd : price;
    const lendingBase = Math.min(price, refVal);
    const shortfall = valuationReady ? Math.max(0, price - refVal) : 0;
    const loanAmount = Math.round(lendingBase * (ltvPct / 100));
    const totalDownPayment = Math.max(0, price - loanAmount);
    const baseDownPayment = Math.max(0, lendingBase - loanAmount);
    const rate = Math.max(0.1, Number(ratePct) || liveEffectiveCap || 3.75);
    const monthlyPayment = calcMonthlyPayment(loanAmount, rate, tenorYears);
    const stressTests = STRESS_BPS_STEPS.map((step) => {
      const stressedRate = rate + step.deltaPct;
      const stressedMonthly = calcMonthlyPayment(loanAmount, stressedRate, tenorYears);
      return {
        label: step.label,
        stressedRate,
        stressedMonthly,
        extraMonthly: Math.max(0, stressedMonthly - monthlyPayment),
        minIncome: Math.round(stressedMonthly * 2),
      };
    });
    const stampDuty = calcHkStampDuty(price);
    const agencyCommission = Math.round(price * 0.01);
    const legalFee = 10_000;
    const totalUpfrontCash = totalDownPayment + stampDuty + agencyCommission + legalFee;
    const minIncomeRequired = Math.round(monthlyPayment * 2);
    const mipRate =
      ltvPct === 80
        ? tenorYears === 30
          ? 0.0215
          : 0.0195
        : ltvPct === 90
        ? tenorYears === 30
          ? 0.0435
          : 0.039
        : 0;
    const estMipHkd = mipRate > 0 ? Math.round(loanAmount * mipRate) : 0;

    return {
      price,
      refVal,
      lendingBase,
      shortfall,
      loanAmount,
      totalDownPayment,
      baseDownPayment,
      rate,
      monthlyPayment,
      stressTests,
      stampDuty,
      agencyCommission,
      legalFee,
      totalUpfrontCash,
      minIncomeRequired,
      estMipHkd,
    };
  }, [
    effectivePriceHkd,
    valuationReady,
    result?.reference_val_hkd,
    ltvPct,
    ratePct,
    liveEffectiveCap,
    tenorYears,
  ]);

  if (!open || !listing || typeof document === "undefined") return null;

  const verdictBadgeClass =
    liveVerdict.code === "UNDER_OR_FAIR"
      ? "border-emerald-600/35 bg-emerald-600/12 text-emerald-700 dark:text-emerald-300"
      : liveVerdict.code === "SLIGHTLY_HIGH"
      ? "border-amber-600/40 bg-amber-600/15 text-accent-warn"
      : liveVerdict.code === "OVERPRICED"
      ? "border-red-600/40 bg-red-600/12 text-accent-down"
      : "border-line bg-inset text-muted";

  const applyDiscount = (factor: number) => {
    if (!askingPriceHkd) return;
    const discountedWan = Math.round((askingPriceHkd * factor) / 10000);
    setOfferPriceWan(String(discountedWan));
  };

  const modalNode = (
    <div
      data-testid="quick-mortgage-overlay"
      className="fixed inset-0 z-[60] flex items-end md:items-center justify-center bg-black/60 backdrop-blur-[2px] p-0 md:p-4"
      role="dialog"
      aria-modal="true"
      aria-label={`${estateNameZh} 估價與按揭快查`}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      {/* Modal / Bottom Sheet */}
      <div
        data-testid="quick-mortgage-panel"
        className="relative flex max-h-[90dvh] w-full md:max-w-2xl flex-col rounded-t-2xl md:rounded-2xl border border-line bg-surface shadow-2xl overflow-hidden"
      >
        {/* Top Header */}
        <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3 md:px-6 md:py-4 shrink-0">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Calculator className="h-4.5 w-4.5 shrink-0 text-accent-ask" />
              <h3 className="text-base md:text-[17px] font-bold tracking-tight text-ink truncate">
                {estateNameZh} · 估價與按揭快查
              </h3>
            </div>
            <div className="mt-0.5 text-xs text-muted tabular-nums">
              叫價{" "}
              <strong className="font-semibold text-ink">
                {formatHkdWan(listing.asking_price_hkd)}
              </strong>{" "}
              · 實 {Math.round(listing.usable_area_sqft)} 呎 (
              {formatPsf(listing.asking_psf)}/呎)
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="關閉估價按揭視窗"
            className="shrink-0 rounded-lg border border-line bg-inset p-1.5 text-muted hover:border-line-strong hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500/50 transition"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Compact Address Context Bar (expands editor only on click or missing block/flat) */}
        <div className="border-b border-line bg-inset/45 px-4 py-2 md:px-6 shrink-0 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 min-w-0">
              <MapPin className="h-3.5 w-3.5 shrink-0 text-muted" />
              <span className="font-semibold text-ink truncate">
                {fullAddressStr || estateNameZh}
              </span>
              <button
                type="button"
                onClick={() => setAddressEditorOpen((v) => !v)}
                className="inline-flex items-center gap-0.5 rounded-md px-1.5 py-0.5 text-[11px] font-medium text-accent-ask hover:bg-sky-600/10 transition shrink-0"
              >
                {addressEditorOpen ? "收起地址" : "修改單位"}
                {addressEditorOpen ? (
                  <ChevronUp className="h-3 w-3" />
                ) : (
                  <ChevronDown className="h-3 w-3" />
                )}
              </button>
            </div>

            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                disabled={loading}
                onClick={() => runLookup(block, floor, flat, true)}
                className="inline-flex items-center gap-1 rounded-md bg-sky-700 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-sky-600 dark:bg-sky-500 dark:text-slate-950 dark:hover:bg-sky-400 disabled:opacity-50 transition"
              >
                {loading ? (
                  <Loader2 className="h-3 w-3 animate-spin" />
                ) : (
                  <RefreshCw className="h-3 w-3" />
                )}
                查詢 3 銀行估價
              </button>
              <button
                type="button"
                onClick={handleCopyAddress}
                title="複製完整單位地址"
                className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2 py-1 text-[11px] font-medium text-muted hover:border-line-strong hover:text-ink transition"
              >
                {copied ? (
                  <>
                    <Check className="h-3 w-3 text-accent-up" />
                    已複製
                  </>
                ) : (
                  <>
                    <Copy className="h-3 w-3" />
                    複製
                  </>
                )}
              </button>
              <button
                type="button"
                onClick={() => setManualOpen((v) => !v)}
                className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2 py-1 text-[11px] font-medium text-muted hover:border-line-strong hover:text-ink transition"
              >
                <Edit3 className="h-3 w-3" />
                手動
              </button>
            </div>
          </div>

          {addressEditorOpen && (
            <div className="mt-2.5 pt-2.5 border-t border-line/70 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[11px] text-muted">
                  調整座數、樓層或室號後按「查詢 3 銀行估價」
                </span>
                <div className="flex items-center gap-1">
                  {FLOOR_PRESETS.map((fp) => (
                    <button
                      key={fp.value}
                      type="button"
                      onClick={() => setFloor(fp.value)}
                      className={`rounded-md border px-2 py-0.5 text-[11px] font-medium transition ${
                        floor === fp.value
                          ? "border-sky-600/45 bg-sky-600/12 text-accent-ask font-semibold"
                          : "border-line bg-surface text-muted hover:text-ink"
                      }`}
                    >
                      {fp.label}
                    </button>
                  ))}
                </div>
              </div>
              <div className="grid grid-cols-3 gap-2">
                <label className="block">
                  <span className="text-[11px] text-muted">座數 / 大廈</span>
                  <input
                    type="text"
                    value={block}
                    onChange={(e) => setBlock(e.target.value)}
                    placeholder="如 3座 / 華奐閣"
                    className="mt-0.5 w-full rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs font-medium text-ink focus:border-line-strong focus:outline-none"
                  />
                </label>
                <label className="block">
                  <span className="text-[11px] text-muted">樓層</span>
                  <input
                    type="text"
                    value={floor}
                    onChange={(e) => setFloor(e.target.value)}
                    placeholder="如 18"
                    className="mt-0.5 w-full rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs font-medium tabular-nums text-ink focus:border-line-strong focus:outline-none"
                  />
                </label>
                <label className="block">
                  <span className="text-[11px] text-muted">室號</span>
                  <input
                    type="text"
                    value={flat}
                    onChange={(e) => setFlat(e.target.value)}
                    placeholder="如 F / 13"
                    className="mt-0.5 w-full rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs font-medium uppercase text-ink focus:border-line-strong focus:outline-none"
                  />
                </label>
              </div>
            </div>
          )}
        </div>

        {/* Scrollable Content */}
        <div className="flex-1 min-h-0 overflow-y-auto px-4 py-4 md:px-6 md:py-5 space-y-5 text-xs">
          {error && (
            <div className="rounded-xl border border-red-600/30 bg-red-600/10 p-3 text-xs text-accent-down">
              {error}
            </div>
          )}

          {/* BAND 1: Bank Valuation Verdict & Unified 3-Bank Ledger */}
          <section className="space-y-2.5">
            {/* Verdict Headline */}
            <div className="flex flex-wrap items-center justify-between gap-2 min-h-[44px]">
              <div>
                <div className="text-[11px] font-medium text-muted">
                  參考估價 ({loading ? "查詢銀行中..." : result?.reference_label_zh || "暫無"})
                  {!loading && result?.from_cache && (
                    <span className="ml-1.5 text-subtle">· 7日快取</span>
                  )}
                </div>
                <div className="mt-0.5 flex flex-wrap items-baseline gap-x-2.5 gap-y-0.5 tabular-nums">
                  {loading ? (
                    <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted">
                      <Loader2 className="h-3.5 w-3.5 animate-spin text-accent-ask" />
                      查詢中...
                    </span>
                  ) : (
                    <>
                      <span className="text-2xl font-bold tracking-tight text-ink">
                        {formatHkdWan(result?.reference_val_hkd)}
                      </span>
                      {result?.reference_val_hkd && usableArea > 0 && (
                        <span className="text-xs font-medium text-muted">
                          {formatPsf(Math.round(result.reference_val_hkd / usableArea))}/呎
                        </span>
                      )}
                      {liveVerdict.diffPct !== null && (
                        <span
                          className={`text-xs font-bold ${
                            liveVerdict.diffPct <= 0
                              ? "text-accent-up"
                              : liveVerdict.diffPct <= 5
                              ? "text-accent-warn"
                              : "text-accent-down"
                          }`}
                        >
                          {isCounterOffer ? "試算價" : "叫價"}{" "}
                          {liveVerdict.diffPct > 0 ? "+" : ""}
                          {liveVerdict.diffPct.toFixed(1)}%
                        </span>
                      )}
                    </>
                  )}
                </div>
              </div>

              {!loading && result && liveVerdict.label && (
                <span
                  className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-semibold ${verdictBadgeClass}`}
                >
                  {liveVerdict.code === "UNDER_OR_FAIR" ? (
                    <CheckCircle2 className="h-3.5 w-3.5" />
                  ) : (
                    <AlertTriangle className="h-3.5 w-3.5" />
                  )}
                  {liveVerdict.label}
                </span>
              )}
            </div>

            {/* Unified 3-Bank Ledger (single outer container with hairline dividers) */}
            <div className="grid grid-cols-3 divide-x divide-line rounded-xl border border-line bg-inset/35 overflow-hidden">
              {(
                [
                  { key: "hsbc" as const, name: "HSBC 滙豐" },
                  { key: "hsb" as const, name: "HSB 恒生" },
                  { key: "citi" as const, name: "Citi 花旗" },
                ] as const
              ).map(({ key, name }) => {
                const quote = result?.banks[key];
                const meta = statusPillMeta(quote?.status || "UNAVAILABLE");
                const isInlineEditing = inlineBank === key;
                const canInlineEdit = !loading && !quote?.val_hkd;
                const bankPsf =
                  quote?.val_hkd && usableArea > 0
                    ? Math.round(quote.val_hkd / usableArea)
                    : null;

                return (
                  <div
                    key={key}
                    data-testid={`bank-card-${key}`}
                    className="flex flex-col justify-between p-3 min-h-[94px]"
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-semibold text-ink truncate">
                        {name}
                      </span>
                      <a
                        href={quote?.url || "#"}
                        target="_blank"
                        rel="noopener noreferrer"
                        title={`前往 ${name} 官網估價`}
                        className="inline-flex items-center text-[11px] font-medium text-accent-ask hover:underline shrink-0"
                      >
                        官網
                        <ArrowUpRight className="h-3 w-3" />
                      </a>
                    </div>

                    {loading ? (
                      <>
                        <div className="mt-2 space-y-1.5">
                          <div className="h-5 w-16 rounded bg-inset animate-pulse" />
                          <div className="h-3 w-14 rounded bg-inset/80 animate-pulse" />
                        </div>
                        <div className="mt-1.5">
                          <span className="inline-flex items-center gap-1 rounded border border-sky-600/30 bg-sky-600/10 px-1.5 py-0.5 text-[10px] font-semibold text-accent-ask">
                            查詢中...
                          </span>
                        </div>
                      </>
                    ) : isInlineEditing ? (
                      <form
                        onSubmit={(e) => {
                          e.preventDefault();
                          handleSaveInlineBank(key);
                        }}
                        className="mt-1.5 space-y-1.5"
                      >
                        <div className="flex items-center gap-1">
                          <input
                            type="number"
                            step="1"
                            min="50"
                            autoFocus
                            value={inlineValWan}
                            onChange={(e) => setInlineValWan(e.target.value)}
                            placeholder="萬"
                            className="w-full min-w-0 rounded-md border border-sky-600/45 bg-surface px-1.5 py-1 text-xs font-semibold tabular-nums text-ink focus:outline-none"
                          />
                          <span className="text-[11px] text-muted shrink-0">萬</span>
                        </div>
                        <div className="flex items-center justify-end gap-1">
                          <button
                            type="button"
                            onClick={() => {
                              setInlineBank(null);
                              setInlineValWan("");
                            }}
                            aria-label="取消輸入"
                            className="rounded border border-line bg-surface p-1 text-muted hover:text-ink"
                          >
                            <X className="h-3 w-3" />
                          </button>
                          <button
                            type="submit"
                            disabled={savingInline || !inlineValWan.trim()}
                            aria-label="儲存銀行估價"
                            className="rounded bg-emerald-700 p-1 text-white hover:bg-emerald-600 disabled:opacity-50"
                          >
                            <Check className="h-3 w-3" />
                          </button>
                        </div>
                      </form>
                    ) : (
                      <>
                        <div className="mt-1.5">
                          {quote?.val_hkd ? (
                            <>
                              <div className="text-base font-bold tabular-nums text-ink leading-tight">
                                {formatHkdWan(quote.val_hkd)}
                              </div>
                              {bankPsf && (
                                <div className="mt-0.5 text-xs tabular-nums text-muted">
                                  {formatPsf(bankPsf)}/呎
                                </div>
                              )}
                            </>
                          ) : (
                            <button
                              type="button"
                              onClick={() => {
                                setInlineBank(key);
                                setInlineValWan("");
                              }}
                              title={`點擊手動輸入 ${name} 估價`}
                              className="text-left text-base font-bold tabular-nums text-muted hover:text-accent-ask transition cursor-pointer"
                            >
                              —
                            </button>
                          )}
                        </div>

                        <div className="mt-1.5">
                          {canInlineEdit ? (
                            <button
                              type="button"
                              onClick={() => {
                                setInlineBank(key);
                                setInlineValWan("");
                              }}
                              title={`點擊手動輸入 ${name} 估價`}
                              className={`inline-flex items-center gap-0.5 rounded border px-1.5 py-0.5 text-[10px] font-semibold hover:brightness-95 dark:hover:brightness-110 transition cursor-pointer ${meta.className}`}
                            >
                              {meta.label}
                            </button>
                          ) : (
                            <span
                              className={`inline-block rounded border px-1.5 py-0.5 text-[10px] font-semibold ${meta.className}`}
                            >
                              {meta.label}
                            </span>
                          )}
                        </div>
                      </>
                    )}
                  </div>
                );
              })}
            </div>

            {/* Clean Internal Comp Benchmark Caption (no redundant box) */}
            <div
              data-testid="comp-benchmark-row"
              className="flex flex-wrap items-center justify-between gap-2 px-0.5 text-[11px] text-muted tabular-nums min-h-[20px]"
            >
              {result?.comp_estimated_hkd ? (
                <>
                  <span>
                    同屋苑成交推算參考（近90日 {result.comp_sample_count} 宗相近面積成交）
                  </span>
                  <span className="font-semibold text-ink">
                    {formatHkdWan(result.comp_estimated_hkd)} (
                    {formatPsf(result.comp_median_psf)}/呎)
                  </span>
                </>
              ) : fallbackCompEstHkd ? (
                <>
                  <span>同屋苑成交推算參考（近30日屋苑成交中位實呎）</span>
                  <span className="font-semibold text-ink">
                    {formatHkdWan(fallbackCompEstHkd)} (
                    {formatPsf(estateMedianTxPsf)}/呎)
                  </span>
                </>
              ) : loading ? (
                <>
                  <span>同屋苑成交推算參考（計算近90日成交中...）</span>
                  <span className="h-3.5 w-28 rounded bg-inset animate-pulse" />
                </>
              ) : (
                <>
                  <span>同屋苑成交推算參考</span>
                  <span className="text-subtle">暫無相近成交紀錄</span>
                </>
              )}
            </div>

            {/* Collapsible Manual Bank Valuation Form */}
            {manualOpen && (
              <form
                onSubmit={handleSaveManual}
                className="rounded-xl border border-sky-600/35 bg-sky-600/5 p-3 space-y-2.5"
              >
                <div className="font-semibold text-ink">
                  手動貼上銀行官網估價（單位：萬 HKD，儲存 7 日快取）
                </div>
                <div className="grid grid-cols-3 gap-2">
                  <label className="block">
                    <span className="text-[11px] text-muted">HSBC (萬)</span>
                    <input
                      type="number"
                      step="1"
                      min="100"
                      value={manualHsbcWan}
                      onChange={(e) => setManualHsbcWan(e.target.value)}
                      placeholder="如 851"
                      className="mt-0.5 w-full rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs tabular-nums text-ink focus:outline-none"
                    />
                  </label>
                  <label className="block">
                    <span className="text-[11px] text-muted">恒生 HSB (萬)</span>
                    <input
                      type="number"
                      step="1"
                      min="100"
                      value={manualHsbWan}
                      onChange={(e) => setManualHsbWan(e.target.value)}
                      placeholder="如 850"
                      className="mt-0.5 w-full rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs tabular-nums text-ink focus:outline-none"
                    />
                  </label>
                  <label className="block">
                    <span className="text-[11px] text-muted">花旗 Citi (萬)</span>
                    <input
                      type="number"
                      step="1"
                      min="100"
                      value={manualCitiWan}
                      onChange={(e) => setManualCitiWan(e.target.value)}
                      placeholder="如 840"
                      className="mt-0.5 w-full rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs tabular-nums text-ink focus:outline-none"
                    />
                  </label>
                </div>
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setManualOpen(false)}
                    className="rounded-lg border border-line bg-surface px-3 py-1 text-xs font-medium text-muted hover:text-ink"
                  >
                    取消
                  </button>
                  <button
                    type="submit"
                    disabled={savingManual}
                    className="rounded-lg bg-emerald-700 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-600 disabled:opacity-50"
                  >
                    {savingManual ? "儲存中..." : "儲存並重算按揭"}
                  </button>
                </div>
              </form>
            )}
          </section>

          {/* BAND 2: HK Mortgage & Upfront Cash Workbench */}
          <section className="border-t border-line pt-4 space-y-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-sm font-bold text-ink">
                香港按揭與首期試算
                <span className="ml-1.5 text-[11px] font-normal text-muted">
                  （以樓價與估價較低者承造）
                </span>
              </h4>
              {valuationReady && mortgage.shortfall > 0 && (
                <span className="inline-flex items-center gap-1 rounded-full border border-red-600/35 bg-red-600/12 px-2.5 py-0.5 text-[11px] font-bold text-accent-down tabular-nums">
                  <AlertTriangle className="h-3 w-3" />
                  估價不足 · 需額外抬錢 {formatHkdWan(mortgage.shortfall)}
                </span>
              )}
            </div>

            {/* Streamlined Controls: Counter-Offer + LTV / Tenor / Rate */}
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <label className="inline-flex items-center gap-1.5 text-muted">
                  <span className="font-medium text-ink whitespace-nowrap">試算樓價</span>
                  <input
                    type="number"
                    step="5"
                    min="50"
                    aria-label="試算樓價 萬"
                    value={offerPriceWan}
                    onChange={(e) => setOfferPriceWan(e.target.value)}
                    className="w-20 rounded-lg border border-line bg-inset/50 px-2 py-1 text-xs font-bold tabular-nums text-ink focus:border-line-strong focus:bg-surface focus:outline-none"
                  />
                  <span>萬</span>
                </label>

                <div className="flex flex-wrap items-center gap-1">
                  <button
                    type="button"
                    onClick={() => applyDiscount(0.97)}
                    className="rounded-md border border-line bg-inset/60 px-2 py-1 text-[11px] font-semibold text-ink hover:border-sky-600/45 hover:text-accent-ask transition"
                  >
                    -3%
                  </button>
                  <button
                    type="button"
                    onClick={() => applyDiscount(0.95)}
                    className="rounded-md border border-line bg-inset/60 px-2 py-1 text-[11px] font-semibold text-ink hover:border-sky-600/45 hover:text-accent-ask transition"
                  >
                    -5%
                  </button>
                  <button
                    type="button"
                    disabled={!isCounterOffer}
                    onClick={() => setOfferPriceWan(formatWanInput(askingPriceHkd))}
                    className="rounded-md border border-line bg-surface px-2 py-1 text-[11px] font-medium text-muted hover:border-line-strong hover:text-ink disabled:opacity-40 transition"
                  >
                    還原叫價
                  </button>
                </div>

                {usableArea > 0 && effectivePriceHkd > 0 && (
                  <span className="ml-auto text-[11px] tabular-nums text-muted whitespace-nowrap">
                    實呎 {formatPsf(Math.round(effectivePriceHkd / usableArea))}/呎
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <div className="inline-flex items-center rounded-lg border border-line bg-inset/60 p-0.5">
                  {([70, 80, 90] as const).map((pct) => (
                    <button
                      key={pct}
                      type="button"
                      onClick={() => setLtvPct(pct)}
                      className={`rounded-md px-2.5 py-1 text-xs font-semibold transition ${
                        ltvPct === pct
                          ? "bg-surface text-accent-ask shadow-xs"
                          : "text-muted hover:text-ink"
                      }`}
                    >
                      {pct}% 按揭
                    </button>
                  ))}
                </div>

                <div className="inline-flex items-center rounded-lg border border-line bg-inset/60 p-0.5">
                  {([25, 30] as const).map((yr) => (
                    <button
                      key={yr}
                      type="button"
                      onClick={() => setTenorYears(yr)}
                      className={`rounded-md px-2 py-1 text-xs font-medium transition ${
                        tenorYears === yr
                          ? "bg-surface text-ink font-semibold shadow-xs"
                          : "text-muted hover:text-ink"
                      }`}
                    >
                      {yr}年
                    </button>
                  ))}
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <label className="inline-flex items-center gap-1 text-muted">
                    <span>息率</span>
                    <input
                      type="number"
                      step="0.05"
                      min="1"
                      max="10"
                      aria-label="按揭息率"
                      value={ratePct}
                      onChange={(e) => {
                        setRateTouched(true);
                        setRatePct(e.target.value);
                      }}
                      className="w-16 rounded-lg border border-line bg-inset/50 px-2 py-1 text-xs font-semibold tabular-nums text-ink focus:border-line-strong focus:bg-surface focus:outline-none"
                    />
                    <span>%</span>
                  </label>

                  {ratePresets.map((rp) => (
                    <button
                      key={rp.value}
                      type="button"
                      onClick={() => {
                        setRateTouched(true);
                        setRatePct(rp.value);
                      }}
                      className={`rounded-md border px-2 py-1 text-[11px] font-medium whitespace-nowrap transition ${
                        ratePct === rp.value
                          ? "border-sky-600/45 bg-sky-600/12 text-accent-ask font-semibold"
                          : "border-line bg-surface text-muted hover:text-ink"
                      }`}
                    >
                      {rp.label}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* Unified 4-Metric Ledger (clear hierarchy: Monthly Payment + Down Payment lead) */}
            <div className="rounded-xl border border-line bg-inset/35 overflow-hidden">
              <div className="grid grid-cols-2 md:grid-cols-4 divide-y md:divide-y-0 md:divide-x divide-line">
                <div className="p-3">
                  <div className="text-[11px] text-muted">
                    每月供款 ({tenorYears}年)
                  </div>
                  <div className="mt-1 text-lg font-bold tabular-nums text-accent-ask leading-tight">
                    ${mortgage.monthlyPayment.toLocaleString("en-HK")}
                  </div>
                  <div className="mt-0.5 text-[10px] text-subtle tabular-nums">
                    建議入息 ≥${mortgage.minIncomeRequired.toLocaleString("en-HK")}
                  </div>
                </div>

                <div className="p-3">
                  <div className="text-[11px] text-muted">總首期（含抬錢）</div>
                  <div
                    className={`mt-1 text-lg font-bold tabular-nums leading-tight ${
                      valuationReady && mortgage.shortfall > 0
                        ? "text-accent-down"
                        : "text-ink"
                    }`}
                  >
                    {formatHkdWan(mortgage.totalDownPayment)}
                  </div>
                  <div
                    data-testid="downpayment-sublabel"
                    className="mt-0.5 text-[10px] text-subtle tabular-nums"
                  >
                    {!valuationReady
                      ? "以叫價暫算（等待估價）"
                      : mortgage.shortfall > 0
                      ? `首期 ${formatHkdWan(mortgage.baseDownPayment)} + 抬錢 ${formatHkdWan(
                          mortgage.shortfall
                        )}`
                      : "估足價 · 無需抬錢"}
                  </div>
                </div>

                <div className="p-3">
                  <div className="text-[11px] text-muted">貸款額 ({ltvPct}%)</div>
                  <div className="mt-1 text-base font-bold tabular-nums text-ink leading-tight">
                    {formatHkdWan(mortgage.loanAmount)}
                  </div>
                  <div className="mt-0.5 text-[10px] text-subtle">
                    {ltvPct > 70 ? "需申請按揭保險" : "無需按揭保險"}
                  </div>
                </div>

                <div className="p-3">
                  <div className="text-[11px] text-muted">從價印花稅 (AVD)</div>
                  <div className="mt-1 text-base font-bold tabular-nums text-ink leading-tight">
                    ${mortgage.stampDuty.toLocaleString("en-HK")}
                  </div>
                  <div className="mt-0.5 text-[10px] text-subtle">
                    {mortgage.price <= 4_000_000 ? "400萬以下$100" : "第2標準稅率"}
                  </div>
                </div>
              </div>

              {/* Integrated Total Upfront Cash Footer */}
              <div
                data-testid="upfront-cash-strip"
                className="border-t border-line bg-inset/50 px-3.5 py-2.5 space-y-1 tabular-nums"
              >
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="font-semibold text-ink">預算總入場現金</span>
                  <span className="text-base font-bold text-ink">
                    {formatHkdWan(mortgage.totalUpfrontCash)}
                  </span>
                </div>
                <div className="text-[11px] text-muted">
                  首期(含抬錢) {formatHkdWan(mortgage.totalDownPayment)} + 印花稅{" "}
                  ${mortgage.stampDuty.toLocaleString("en-HK")} + 佣金(1%){" "}
                  ${mortgage.agencyCommission.toLocaleString("en-HK")} + 律師費約 $10,000
                </div>
                {ltvPct > 70 && mortgage.estMipHkd > 0 && (
                  <div className="text-[11px] text-accent-warn">
                    HKMC {ltvPct}% 按揭保險費參考：約{" "}
                    <strong className="font-semibold">
                      {formatHkdWan(mortgage.estMipHkd)}
                    </strong>
                    （一般可加借入按揭分期供款，無需即時現金支付）
                  </div>
                )}
              </div>
            </div>

            {/* Rate Stress Test (+0.125% / +0.25% / +0.50%) — clean inline 3-col strip */}
            <div
              data-testid="rate-stress-test-strip"
              className="space-y-1.5 tabular-nums"
            >
              <div className="flex flex-wrap items-center justify-between gap-1 px-0.5">
                <span className="text-[11px] font-semibold text-ink">
                  加息壓力測試（以現時 {mortgage.rate.toFixed(2)}% 往上推演）
                </span>
                <span className="text-[10px] text-subtle">
                  每月多供款 / 50% DTI 最低入息
                </span>
              </div>
              <div className="grid grid-cols-3 divide-x divide-line rounded-xl border border-line bg-inset/25 overflow-hidden">
                {mortgage.stressTests.map((st) => (
                  <div key={st.label} className="px-2.5 py-2">
                    <div className="flex items-center justify-between gap-1 text-[10px] text-muted">
                      <span className="font-semibold text-ink">{st.label}</span>
                      <span>({st.stressedRate.toFixed(2)}%)</span>
                    </div>
                    <div className="mt-0.5 text-xs font-bold text-accent-warn">
                      +${st.extraMonthly.toLocaleString("en-HK")}/月
                    </div>
                    <div className="text-[10px] text-subtle truncate">
                      入息 ≥${st.minIncome.toLocaleString("en-HK")}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </section>
        </div>
      </div>
    </div>
  );

  return createPortal(modalNode, document.body);
}
