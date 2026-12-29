import type {
  BedroomFilter,
  CCLType,
  CompareResponse,
  DistrictDrilldownResponse,
  EstateListingBedroomFilter,
  EstateListingsResponse,
  EstateListingSortBy,
  EstateNotesPatchPayload,
  HauntedWarningType,
  HosMarketFilter,
  HousingType,
  OverviewResponse,
  PipelineStatusResponse,
  PriceCutRecord,
  PriceCutSortBy,
  RenovationStatus,
  SmoothingMode,
  SortOrder,
  Timeframe,
  TransactionRecord,
  TrendsResponse,
  TxSortField,
  ValuationCheckResponse,
} from "./types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL || "/api/v1";

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`API ${res.status}: ${text || res.statusText}`);
  }
  return res.json() as Promise<T>;
}

export function fetchOverview(
  housingType: HousingType = "PRIVATE",
  smoothing: SmoothingMode = "30D"
) {
  return fetchJson<OverviewResponse>(
    `/overview?housing_type=${housingType}&smoothing=${smoothing}`
  );
}

export function fetchTrends(
  timeframe: Timeframe = "90D",
  housingType: HousingType = "PRIVATE",
  cclType: CCLType = "CCL"
) {
  return fetchJson<TrendsResponse>(
    `/trends?timeframe=${timeframe}&housing_type=${housingType}&ccl_type=${cclType}`
  );
}

export function fetchDistrictDrilldown(
  districtCode: string,
  timeframe: Timeframe = "90D",
  housingType: HousingType = "ALL",
  subDistrict?: string,
  cclType?: CCLType
) {
  const params = new URLSearchParams({
    timeframe,
    housing_type: housingType,
  });
  if (subDistrict) params.set("sub_district", subDistrict);
  if (cclType) params.set("ccl_type", cclType);
  return fetchJson<DistrictDrilldownResponse>(
    `/districts/${districtCode}?${params.toString()}`
  );
}

export function fetchDistrictTransactions(
  districtCode: string,
  opts?: {
    estateCode?: string;
    housingType?: HousingType;
    subDistrict?: string;
    minArea?: number;
    maxArea?: number;
    bedrooms?: BedroomFilter;
    sortBy?: TxSortField;
    sortOrder?: SortOrder;
    limit?: number;
  }
) {
  const params = new URLSearchParams();
  if (opts?.estateCode) params.set("estate_code", opts.estateCode);
  if (opts?.housingType) params.set("housing_type", opts.housingType);
  if (opts?.subDistrict) params.set("sub_district", opts.subDistrict);
  if (opts?.minArea !== undefined && opts.minArea > 150) {
    params.set("min_area", String(opts.minArea));
  }
  if (opts?.maxArea !== undefined && opts.maxArea < 1500) {
    params.set("max_area", String(opts.maxArea));
  }
  if (opts?.bedrooms && opts.bedrooms !== "ALL") {
    params.set("bedrooms", opts.bedrooms);
  }
  if (opts?.sortBy) params.set("sort_by", opts.sortBy);
  if (opts?.sortOrder) params.set("sort_order", opts.sortOrder);
  params.set("limit", String(opts?.limit || 40));
  return fetchJson<{ district_code: string; items: TransactionRecord[] }>(
    `/districts/${districtCode}/transactions?${params.toString()}`
  );
}

export function fetchDistrictPriceCuts(
  districtCode: string,
  opts?: {
    estateCode?: string;
    housingType?: HousingType;
    subDistrict?: string;
    bedrooms?: BedroomFilter;
    sortBy?: PriceCutSortBy;
    limit?: number;
  }
) {
  const params = new URLSearchParams();
  if (opts?.estateCode) params.set("estate_code", opts.estateCode);
  if (opts?.housingType) params.set("housing_type", opts.housingType);
  if (opts?.subDistrict) params.set("sub_district", opts.subDistrict);
  if (opts?.bedrooms && opts.bedrooms !== "ALL") {
    params.set("bedrooms", opts.bedrooms);
  }
  if (opts?.sortBy && opts.sortBy !== "cut_pct_desc") {
    params.set("sort_by", opts.sortBy);
  }
  params.set("limit", String(opts?.limit || 30));
  return fetchJson<{ district_code: string; items: PriceCutRecord[] }>(
    `/districts/${districtCode}/price-cuts?${params.toString()}`
  );
}

export function fetchEstateListings(
  estateCode: string,
  opts?: {
    bedrooms?: EstateListingBedroomFilter;
    minArea?: number;
    maxArea?: number;
    priceCutOnly?: boolean;
    marketType?: HosMarketFilter;
    sortBy?: EstateListingSortBy;
    limit?: number;
  }
) {
  const params = new URLSearchParams();
  if (opts?.bedrooms && opts.bedrooms !== "ALL") {
    params.set("bedrooms", opts.bedrooms);
  }
  if (opts?.minArea !== undefined) {
    params.set("min_area", String(opts.minArea));
  }
  if (opts?.maxArea !== undefined) {
    params.set("max_area", String(opts.maxArea));
  }
  if (opts?.priceCutOnly) {
    params.set("price_cut_only", "true");
  }
  if (opts?.marketType && opts.marketType !== "all") {
    params.set("market_type", opts.marketType);
  }
  if (opts?.sortBy) {
    params.set("sort_by", opts.sortBy);
  }
  params.set("limit", String(opts?.limit || 100));
  return fetchJson<EstateListingsResponse>(
    `/estates/${estateCode}/listings?${params.toString()}`
  );
}

export function checkBankValuation(payload: {
  estate_code: string;
  estate_name_zh: string;
  block: string;
  floor: string;
  flat: string;
  usable_area_sqft?: number | null;
  asking_price_hkd: number;
  force_refresh?: boolean;
}) {
  return fetchJson<ValuationCheckResponse>("/valuation/check", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function saveManualBankValuation(payload: {
  estate_code: string;
  estate_name_zh: string;
  block: string;
  floor: string;
  flat: string;
  usable_area_sqft?: number | null;
  asking_price_hkd: number;
  hsbc_val_hkd?: number | null;
  hsb_val_hkd?: number | null;
  citi_val_hkd?: number | null;
}) {
  return fetchJson<ValuationCheckResponse>("/valuation/manual", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function patchEstateNotes(
  estateCode: string,
  payload: EstateNotesPatchPayload
) {
  return fetchJson<EstateNotesPatchPayload & { estate_code: string }>(
    `/estates/${estateCode}/notes`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    }
  );
}

export function fetchCompare(
  items: string[],
  timeframe: Timeframe = "90D",
  smoothing: SmoothingMode = "30D",
  housingType: HousingType = "PRIVATE"
) {
  const params = new URLSearchParams({
    items: items.join(","),
    timeframe,
    smoothing,
    housing_type: housingType,
  });
  return fetchJson<CompareResponse>(`/compare?${params.toString()}`);
}

export function fetchPipelineStatus() {
  return fetchJson<PipelineStatusResponse>("/pipeline/status");
}

export function triggerManualSync(sources: string[]) {
  return fetchJson<{ accepted: boolean; message: string; queued_sources: string[] }>(
    "/pipeline/sync",
    {
      method: "POST",
      body: JSON.stringify({ sources }),
    }
  );
}

export function getSnapshotsCsvUrl(districtCode?: string, housingType?: string) {
  const params = new URLSearchParams();
  if (districtCode) params.set("district_code", districtCode);
  if (housingType) params.set("housing_type", housingType);
  const qs = params.toString();
  return `${API_BASE}/pipeline/export/snapshots.csv${qs ? `?${qs}` : ""}`;
}

export function formatPsf(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return `$${Math.round(val).toLocaleString("en-HK")}`;
}

export function formatHkdWan(hkd: number | null | undefined): string {
  if (hkd === null || hkd === undefined) return "—";
  const wan = hkd / 10000;
  return `$${wan % 1 === 0 ? wan.toFixed(0) : wan.toFixed(1)}萬`;
}

export function formatPct(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const sign = val > 0 ? "+" : "";
  return `${sign}${val.toFixed(2)}%`;
}

export const SOURCE_NAME_ZH: Record<string, string> = {
  centanet: "中原",
  "28hse": "28Hse",
  midland: "美聯",
  ricacorp: "利嘉閣",
};

export const RENOVATION_STATUS_META: Record<
  RenovationStatus,
  { label: string; badgeClass: string }
> = {
  COMPLETED: {
    label: "已完成大維修",
    badgeClass:
      "border-emerald-600/30 bg-emerald-600/10 text-accent-up",
  },
  IN_PROGRESS: {
    label: "正在進行大維修",
    badgeClass:
      "border-amber-600/35 bg-amber-600/15 text-accent-warn",
  },
  UPCOMING_MBIS: {
    label: "籌備大維修/驗樓",
    badgeClass:
      "border-orange-600/35 bg-orange-600/15 text-accent-warn",
  },
  NOT_DUE: {
    label: "暫無大維修",
    badgeClass:
      "border-line bg-inset text-muted",
  },
};

export const HAUNTED_WARNING_META: Record<
  HauntedWarningType,
  { label: string; badgeClass: string }
> = {
  KEYWORD: {
    label: "⚠️ 疑似X宅/事故盤",
    badgeClass:
      "border-red-600/40 bg-red-600/15 text-accent-down",
  },
  BANK_FORECLOSURE: {
    label: "⚠️ 銀主盤",
    badgeClass:
      "border-amber-600/40 bg-amber-600/15 text-accent-warn",
  },
  ABNORMAL_DISCOUNT: {
    label: "⚠️ 異常低水 >22% (留意X宅/同層)",
    badgeClass:
      "border-red-600/35 bg-red-600/10 text-accent-down",
  },
};
