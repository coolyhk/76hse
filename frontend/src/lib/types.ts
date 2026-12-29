export type HousingType = "PRIVATE" | "HOS" | "ALL";
export type BedroomFilter = "ALL" | "2" | "3" | "OTHER";
export type TxSortField =
  | "tx_date"
  | "saleable_area_sqft"
  | "price_hkd"
  | "price_per_sqft"
  | "gain_loss_pct";
export type SortOrder = "asc" | "desc";
export type PriceCutSortBy = "cut_pct_desc" | "price_asc" | "psf_asc";
export type EstateListingBedroomFilter = "ALL" | "1" | "2" | "3" | "4+";
export type HosMarketType = "HOS_SECOND" | "OPEN_MARKET" | "UNKNOWN";
export type HosMarketFilter = "all" | "HOS_SECOND" | "OPEN_MARKET";
export type EstateListingSortBy =
  | "price_asc"
  | "price_desc"
  | "psf_asc"
  | "psf_desc"
  | "cut_desc"
  | "newest";

export interface EstateListingItem {
  id: number;
  unit_label: string;
  block_label?: string | null;
  floor_band?: string | null;
  flat_label?: string | null;
  title: string | null;
  usable_area_sqft: number;
  bedrooms: number | null;
  bedrooms_estimated?: boolean;
  asking_price_hkd: number;
  asking_psf: number;
  original_price_hkd: number | null;
  price_cut_pct: number | null;
  is_price_cut: boolean;
  market_type?: HosMarketType;
  source: string;
  source_url: string | null;
  observed_date: string;
  updated_at: string;
  scraped_at: string;
}

export interface EstateListingsResponse {
  estate_code: string;
  name_zh: string;
  district_code: string;
  housing_type?: "PRIVATE" | "HOS";
  active_listing_count: number;
  filtered_count: number;
  median_asking_price_hkd: number | null;
  median_asking_psf: number | null;
  median_tx_psf_30d?: number | null;
  items: EstateListingItem[];
}

export type BankValuationStatus =
  | "LIVE"
  | "MANUAL"
  | "BLOCKED"
  | "NOT_FOUND"
  | "UNAVAILABLE";

export type ValuationVerdict =
  | "UNDER_OR_FAIR"
  | "SLIGHTLY_HIGH"
  | "OVERPRICED"
  | "UNKNOWN";

export interface BankQuoteItem {
  val_hkd: number | null;
  status: BankValuationStatus;
  url: string;
}

export interface ValuationCheckResponse {
  estate_code: string;
  estate_name_zh: string;
  block: string;
  floor: string;
  flat: string;
  usable_area_sqft: number | null;
  asking_price_hkd: number;
  comp_estimated_hkd: number | null;
  comp_median_psf: number | null;
  comp_sample_count: number;
  banks: {
    hsbc: BankQuoteItem;
    hsb: BankQuoteItem;
    citi: BankQuoteItem;
  };
  bank_avg_hkd: number | null;
  bank_min_hkd: number | null;
  reference_val_hkd: number | null;
  reference_source: "BANK_AVG" | "COMP_ESTIMATE" | "NONE";
  reference_label_zh: string;
  diff_vs_asking_pct: number | null;
  verdict: ValuationVerdict;
  verdict_label_zh: string;
  bank_links: {
    hsbc: string;
    hsb: string;
    citi: string;
  };
  from_cache: boolean;
  updated_at: string | null;
}
export type RenovationStatus =
  | "COMPLETED"
  | "IN_PROGRESS"
  | "UPCOMING_MBIS"
  | "NOT_DUE";
export type HauntedAlertLevel = "HIGH" | "MODERATE" | "LOW";
export type HauntedWarningType =
  | "KEYWORD"
  | "BANK_FORECLOSURE"
  | "ABNORMAL_DISCOUNT";
export type ParkingDataSource = "LIVE" | "MANUAL" | "REF";
export type SmoothingMode = "30D" | "7D";
export type TrendDirection = "UP" | "DOWN" | "FLAT";
export type Timeframe = "30D" | "90D" | "6M" | "1Y" | "ALL";
export type CCLType =
  | "CCL"
  | "CCL_MASS"
  | "CCL_HK_ISLAND"
  | "CCL_KOWLOON"
  | "CCL_NT_EAST"
  | "CCL_NT_WEST";

export interface DistrictSummaryCardData {
  district_code: string;
  district_name_zh: string;
  district_name_en: string;
  housing_type: HousingType;
  has_data: boolean;
  snapshot_date: string | null;
  median_tx_psf: number | null;
  ma7_tx_psf?: number | null;
  rolling30_tx_psf?: number | null;
  median_asking_psf: number | null;
  ma7_asking_psf?: number | null;
  rolling30_asking_psf?: number | null;
  change_7d_pct: number | null;
  change_30d_pct: number | null;
  change_90d_pct: number | null;
  change_365d_pct?: number | null;
  asking_change_30d_pct: number | null;
  tx_count_30d: number;
  active_listing_count: number;
  price_cut_count: number;
  price_cut_ratio: number;
  trend_direction: TrendDirection;
  trend_label_zh: string;
  is_demo?: boolean;
}

export interface CCLHeadlineItem {
  index_type: CCLType;
  label_zh: string;
  week_date: string;
  index_value: number;
  wow_change_pct: number | null;
}

export type CviSentiment = "BULLISH" | "NEUTRAL" | "BEARISH";

export interface CviSummary {
  latest_value: number;
  week_date: string;
  weekly_change: number | null;
  sentiment: CviSentiment;
}

export interface EpiSummary {
  latest_value: number;
  week_date: string;
  wow_pct: number | null;
  change_365d_pct: number | null;
  eri_latest_value: number | null;
}

export interface CclSubIndexItem {
  key: string;
  name_zh: string;
  value: number | null;
  wow_pct: number | null;
}

export interface CclBreadthSummary {
  latest_week: string;
  down_count: number;
  all_eight_down_count_4w: number;
  ytd_pct: number | null;
  drawdown_from_52w_high_pct: number | null;
  peak_52w_value: number | null;
  peak_52w_date: string | null;
  sub_indices: CclSubIndexItem[];
}

export type LandRegistryDivergenceTag =
  | "VOL_UP_VAL_DOWN"
  | "BOTH_DOWN"
  | "BOTH_UP"
  | "VOL_DOWN_VAL_UP"
  | "NEUTRAL";

export interface LandRegistrySummary {
  month: string;
  total_count: number;
  total_value_hkd_b: number;
  total_value_hkd_m?: number;
  res_count: number | null;
  avg_deal_hkd_m: number;
  mom_count_pct: number | null;
  mom_value_pct: number | null;
  divergence_tag: LandRegistryDivergenceTag;
}

export interface MacroRatesSummary {
  hibor_1m: number | null;
  hibor_date?: string | null;
  prime_small: number | null;
  prime_large: number | null;
  effective_h_cap: number | null;
  last_prime_change_date: string | null;
  last_prime_change_bps: number | null;
  days_since_prime_change: number | null;
  ccl_lag_pending: boolean;
}

export interface HsiSummary {
  latest_close: number;
  change_30d_pct: number | null;
  change_ytd_pct: number | null;
  record_date: string;
}

export interface MacroPulseData {
  ccl_breadth: CclBreadthSummary | null;
  land_registry: LandRegistrySummary | null;
  rates: MacroRatesSummary | null;
  hsi: HsiSummary | null;
}

export interface OverviewResponse {
  as_of_date: string | null;
  housing_type: HousingType;
  smoothing?: SmoothingMode;
  total_estates?: number;
  districts: DistrictSummaryCardData[];
  ccl_headline: CCLHeadlineItem[];
  cvi_summary?: CviSummary | null;
  epi_summary?: EpiSummary | null;
  macro_pulse?: MacroPulseData | null;
}

export interface TrendsResponse {
  timeframe: Timeframe;
  housing_type: HousingType;
  ccl_type: CCLType;
  districts_meta: { code: string; name_zh: string; name_en: string }[];
  series: Record<string, string | number | null>[];
}

export interface SubDistrictSummary {
  sub_district_code: string;
  sub_district_name_zh: string;
  median_tx_psf: number | null;
  median_asking_psf: number | null;
  change_30d_pct: number | null;
  active_listing_count: number;
  price_cut_ratio: number;
  trend_direction: TrendDirection;
  trend_label_zh: string;
}

export interface EstateCardData {
  estate_code: string;
  estate_name_zh: string;
  estate_name_en: string;
  sub_district_code: string | null;
  sub_district_name_zh: string | null;
  housing_type: "PRIVATE" | "HOS";
  completion_year?: number | null;
  building_age?: number | null;
  total_units?: number | null;
  developer?: string | null;
  mtr_station?: string | null;
  school_net?: string | null;
  recommended_blocks?: string | null;
  recommended_orientation?: string | null;
  renovation_status?: RenovationStatus | null;
  renovation_note?: string | null;
  avg_mgmt_fee_psf?: number | null;
  mgmt_fee_yoy_pct?: number | null;
  mgmt_fee_note?: string | null;
  haunted_alert_level?: HauntedAlertLevel | null;
  haunted_note?: string | null;
  estate_haunted_count_30d?: number;
  parking_spaces?: number | null;
  avg_parking_rent_hkd?: number | null;
  avg_parking_price_hkd?: number | null;
  parking_note?: string | null;
  parking_data_source?: ParkingDataSource | null;
  parking_live_rent_count?: number;
  parking_live_sale_count?: number;
  parking_updated_at?: string | null;
  median_tx_psf: number | null;
  ma7_tx_psf?: number | null;
  median_asking_psf: number | null;
  asking_spread_pct?: number | null;
  change_30d_pct: number | null;
  tx_count_30d: number;
  active_listing_count: number;
  price_cut_count: number;
  price_cut_ratio: number;
  trend_direction: TrendDirection;
  trend_label_zh: string;
}

export interface DistrictDrilldownResponse {
  district_code: string;
  district_name_zh: string;
  district_name_en: string;
  ccl_benchmark: CCLType;
  active_ccl_type?: CCLType;
  ccl_label_zh?: string;
  sub_districts: SubDistrictSummary[];
  estates: EstateCardData[];
  series: Record<string, string | number | null>[];
}

export interface TransactionRecord {
  id: number;
  tx_date: string;
  estate_code: string;
  estate_name_zh: string;
  sub_district_name_zh: string | null;
  housing_type: "PRIVATE" | "HOS";
  block_or_phase: string | null;
  floor_band: string | null;
  unit: string | null;
  saleable_area_sqft: number;
  estimated_bedrooms?: number | null;
  price_hkd: number;
  price_per_sqft: number;
  gain_loss_pct: number | null;
  haunted_warning_type?: HauntedWarningType | null;
  source: string;
  source_url?: string | null;
  is_demo: boolean;
}

export interface PriceCutRecord {
  id: number;
  observed_date: string;
  estate_code: string;
  estate_name_zh: string;
  sub_district_name_zh: string | null;
  housing_type: "PRIVATE" | "HOS";
  title: string | null;
  block_or_phase: string | null;
  floor_band: string | null;
  saleable_area_sqft: number;
  bedrooms?: number | null;
  bedrooms_estimated?: boolean;
  asking_price_hkd: number;
  asking_psf: number;
  previous_price_hkd: number | null;
  price_cut_amount_hkd: number | null;
  price_cut_pct: number | null;
  haunted_warning_type?: HauntedWarningType | null;
  source: string;
  listing_url: string | null;
  is_demo: boolean;
}

export interface PipelineSourceStatus {
  source: string;
  name_zh: string;
  domain: string;
  mode: string;
  last_status: string;
  last_run_at: string | null;
  last_duration_ms: number | null;
  last_tx_added: number;
  last_listings_added: number;
  last_error: string | null;
  total_live_transactions: number;
  total_live_listings: number;
}

export interface ScraperRunItem {
  id: number;
  started_at: string;
  finished_at: string | null;
  trigger_type: string;
  source: string;
  status: string;
  tx_added: number;
  listings_added: number;
  duration_ms: number | null;
  error_trace: string | null;
}

export interface CompareItemSummary {
  key: string;
  kind: "district" | "estate";
  code: string;
  label_zh: string;
  sub_label: string;
  district_code: string;
  housing_type: string;
  building_age?: number | null;
  avg_mgmt_fee_psf?: number | null;
  mgmt_fee_yoy_pct?: number | null;
  renovation_status?: RenovationStatus | null;
  haunted_alert_level?: HauntedAlertLevel | null;
  parking_spaces?: number | null;
  avg_parking_rent_hkd?: number | null;
  avg_parking_price_hkd?: number | null;
  parking_note?: string | null;
  parking_data_source?: ParkingDataSource | null;
  parking_live_rent_count?: number;
  parking_live_sale_count?: number;
  parking_updated_at?: string | null;
  median_tx_psf: number | null;
  median_asking_psf: number | null;
  asking_spread_pct: number | null;
  change_7d_pct: number | null;
  change_30d_pct: number | null;
  change_90d_pct: number | null;
  tx_count_30d: number;
  active_listing_count: number;
  price_cut_ratio: number;
  trend_direction: TrendDirection;
  trend_label_zh: string;
}

export interface CompareResponse {
  timeframe: Timeframe;
  smoothing: SmoothingMode;
  housing_type: HousingType;
  items: CompareItemSummary[];
  series: Record<string, string | number | null>[];
  catalog: {
    districts: { code: string; name_zh: string; name_en: string }[];
    estates: {
      code: string;
      name_zh: string;
      name_en: string;
      district_code: string;
      district_name_zh: string;
      housing_type: "PRIVATE" | "HOS";
    }[];
  };
}

export interface EstateNotesPatchPayload {
  renovation_status?: RenovationStatus;
  renovation_note?: string | null;
  avg_mgmt_fee_psf?: number | null;
  mgmt_fee_yoy_pct?: number | null;
  mgmt_fee_note?: string | null;
  haunted_alert_level?: HauntedAlertLevel;
  haunted_note?: string | null;
  parking_spaces?: number | null;
  avg_parking_rent_hkd?: number | null;
  avg_parking_price_hkd?: number | null;
  parking_note?: string | null;
}

export interface PipelineStatusResponse {
  sync_state: {
    is_running: boolean;
    active_source: string | null;
    queued_sources: string[];
    started_at: string | null;
    scheduler_running: boolean;
    next_scheduled_run_hkt: string | null;
    schedule_cron: string;
  };
  db_totals: {
    total_transactions: number;
    live_transactions: number;
    total_listings: number;
    live_listings: number;
    total_snapshots: number;
    total_ccl_rows: number;
  };
  sources: PipelineSourceStatus[];
  recent_runs: ScraperRunItem[];
}
