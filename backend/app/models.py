from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Estate(Base):
    __tablename__ = "estates"

    estate_code: Mapped[str] = mapped_column(String(64), primary_key=True)
    district_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    district_name_zh: Mapped[str] = mapped_column(String(32), nullable=False)
    sub_district_code: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    sub_district_name_zh: Mapped[str | None] = mapped_column(String(32), nullable=True)
    estate_name_zh: Mapped[str] = mapped_column(String(64), nullable=False)
    estate_name_en: Mapped[str] = mapped_column(String(128), nullable=False)
    housing_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)  # PRIVATE | HOS
    aliases_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    completion_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_units: Mapped[int | None] = mapped_column(Integer, nullable=True)
    developer: Mapped[str | None] = mapped_column(String(128), nullable=True)
    mtr_station: Mapped[str | None] = mapped_column(String(128), nullable=True)
    school_net: Mapped[str | None] = mapped_column(String(32), nullable=True)
    recommended_blocks: Mapped[str | None] = mapped_column(String(160), nullable=True)
    recommended_orientation: Mapped[str | None] = mapped_column(Text, nullable=True)
    renovation_status: Mapped[str] = mapped_column(String(32), nullable=False, default="NOT_DUE")
    renovation_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    avg_mgmt_fee_psf: Mapped[float | None] = mapped_column(Float, nullable=True)
    mgmt_fee_yoy_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    mgmt_fee_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    haunted_alert_level: Mapped[str] = mapped_column(String(16), nullable=False, default="LOW")
    haunted_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    parking_spaces: Mapped[int | None] = mapped_column(Integer, nullable=True)
    avg_parking_rent_hkd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    avg_parking_price_hkd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parking_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    parking_data_source: Mapped[str] = mapped_column(String(16), nullable=False, default="REF")
    parking_live_rent_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    parking_live_sale_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    parking_updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class RawTransaction(Base):
    __tablename__ = "raw_transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dedup_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    canonical_tx_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source_tx_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    district_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    sub_district_code: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    estate_code: Mapped[str] = mapped_column(
        String(64), ForeignKey("estates.estate_code"), nullable=False, index=True
    )
    housing_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)

    tx_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    block_or_phase: Mapped[str | None] = mapped_column(String(64), nullable=True)
    floor_band: Mapped[str | None] = mapped_column(String(32), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)

    saleable_area_sqft: Mapped[float] = mapped_column(Float, nullable=False)
    price_hkd: Mapped[int] = mapped_column(Integer, nullable=False)
    price_per_sqft: Mapped[float] = mapped_column(Float, nullable=False)
    gain_loss_pct: Mapped[float | None] = mapped_column(Float, nullable=True)

    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    scraped_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        Index("ix_raw_tx_district_date", "district_code", "tx_date"),
        Index("ix_raw_tx_estate_date", "estate_code", "tx_date"),
    )


class RawListing(Base):
    __tablename__ = "raw_listings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dedup_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    observed_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source_listing_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    listing_url: Mapped[str | None] = mapped_column(String(512), nullable=True)

    district_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    sub_district_code: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    estate_code: Mapped[str] = mapped_column(
        String(64), ForeignKey("estates.estate_code"), nullable=False, index=True
    )
    housing_type: Mapped[str] = mapped_column(String(16), nullable=False, index=True)

    title: Mapped[str | None] = mapped_column(String(256), nullable=True)
    block_or_phase: Mapped[str | None] = mapped_column(String(64), nullable=True)
    floor_band: Mapped[str | None] = mapped_column(String(32), nullable=True)

    saleable_area_sqft: Mapped[float] = mapped_column(Float, nullable=False)
    bedrooms: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    bedrooms_estimated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    asking_price_hkd: Mapped[int] = mapped_column(Integer, nullable=False)
    asking_psf: Mapped[float] = mapped_column(Float, nullable=False)

    previous_price_hkd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_cut_amount_hkd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_cut_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_price_cut: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)

    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    scraped_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        Index("ix_raw_listings_district_date", "district_code", "observed_date"),
        Index("ix_raw_listings_estate_date", "estate_code", "observed_date"),
    )


class DailyDistrictSnapshot(Base):
    __tablename__ = "daily_district_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    snapshot_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    district_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    sub_district_code: Mapped[str] = mapped_column(String(32), nullable=False, default="__ALL__")
    estate_code: Mapped[str] = mapped_column(String(64), nullable=False, default="__ALL__", index=True)
    housing_type: Mapped[str] = mapped_column(String(16), nullable=False, default="PRIVATE")

    median_tx_psf: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_tx_psf: Mapped[float | None] = mapped_column(Float, nullable=True)
    tx_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    median_asking_psf: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_asking_psf: Mapped[float | None] = mapped_column(Float, nullable=True)
    active_listing_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    price_cut_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    price_cut_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    ma7_tx_psf: Mapped[float | None] = mapped_column(Float, nullable=True)
    ma7_asking_psf: Mapped[float | None] = mapped_column(Float, nullable=True)
    rolling30_tx_psf: Mapped[float | None] = mapped_column(Float, nullable=True)
    rolling30_asking_psf: Mapped[float | None] = mapped_column(Float, nullable=True)

    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "snapshot_date",
            "district_code",
            "sub_district_code",
            "estate_code",
            "housing_type",
            name="uq_daily_snapshot_key",
        ),
        Index(
            "ix_snapshot_lookup",
            "district_code",
            "estate_code",
            "housing_type",
            "snapshot_date",
        ),
    )


class CCLIndexHistory(Base):
    __tablename__ = "ccl_index_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    week_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    index_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    index_value: Mapped[float] = mapped_column(Float, nullable=False)
    wow_change_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    scraped_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        UniqueConstraint("week_date", "index_type", name="uq_ccl_week_type"),
    )


class CviHistory(Base):
    __tablename__ = "cvi_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    week_date: Mapped[date] = mapped_column(Date, unique=True, nullable=False, index=True)
    cvi_value: Mapped[float] = mapped_column(Float, nullable=False)
    weekly_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class EpiHistory(Base):
    __tablename__ = "epi_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    week_date: Mapped[date] = mapped_column(Date, unique=True, nullable=False, index=True)
    epi_value: Mapped[float] = mapped_column(Float, nullable=False)
    epi_wow_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    eri_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class BankValuationCache(Base):
    __tablename__ = "bank_valuations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    estate_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    block: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    floor: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    flat: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    hsbc_val_hkd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hsb_val_hkd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    citi_val_hkd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hsbc_status: Mapped[str] = mapped_column(String(16), nullable=False, default="UNAVAILABLE")
    hsb_status: Mapped[str] = mapped_column(String(16), nullable=False, default="UNAVAILABLE")
    citi_status: Mapped[str] = mapped_column(String(16), nullable=False, default="UNAVAILABLE")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "estate_code",
            "block",
            "floor",
            "flat",
            name="uq_bank_valuation_unit",
        ),
    )


class CclSubIndexHistory(Base):
    __tablename__ = "ccl_sub_index_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    week_date: Mapped[date] = mapped_column(Date, unique=True, nullable=False, index=True)
    ccl: Mapped[float] = mapped_column(Float, nullable=False)
    ccl_mass: Mapped[float | None] = mapped_column(Float, nullable=True)
    ccl_small_mid: Mapped[float | None] = mapped_column(Float, nullable=True)
    ccl_large: Mapped[float | None] = mapped_column(Float, nullable=True)
    ccl_hki: Mapped[float | None] = mapped_column(Float, nullable=True)
    ccl_kln: Mapped[float | None] = mapped_column(Float, nullable=True)
    ccl_nte: Mapped[float | None] = mapped_column(Float, nullable=True)
    ccl_ntw: Mapped[float | None] = mapped_column(Float, nullable=True)
    down_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class LandRegistryMonthly(Base):
    __tablename__ = "land_registry_monthly"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    month: Mapped[str] = mapped_column(String(7), unique=True, nullable=False, index=True)
    total_asp_count: Mapped[int] = mapped_column(Integer, nullable=False)
    total_asp_value_hkd_m: Mapped[float] = mapped_column(Float, nullable=False)
    res_asp_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    res_asp_value_hkd_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_deal_hkd_m: Mapped[float] = mapped_column(Float, nullable=False)
    mom_count_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    mom_value_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class MacroRateHistory(Base):
    __tablename__ = "macro_rate_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    record_date: Mapped[date] = mapped_column(Date, unique=True, nullable=False, index=True)
    hibor_1m: Mapped[float | None] = mapped_column(Float, nullable=True)
    prime_small: Mapped[float | None] = mapped_column(Float, nullable=True)
    prime_large: Mapped[float | None] = mapped_column(Float, nullable=True)
    effective_h_cap: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_prime_change_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_prime_change_bps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hsi_close: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class ScraperRun(Base):
    __tablename__ = "scraper_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    trigger_type: Mapped[str] = mapped_column(String(16), nullable=False, default="MANUAL")
    source: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="RUNNING")
    tx_added: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    listings_added: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_trace: Mapped[str | None] = mapped_column(Text, nullable=True)
