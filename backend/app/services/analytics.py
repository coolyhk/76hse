from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import date, timedelta
from statistics import median
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.config import (
    DISTRICT_BY_CODE,
    DISTRICTS,
    ESTATE_BY_CODE,
    ESTATES,
    get_estate_due_diligence_defaults,
    settings,
)
from app.models import (
    CCLIndexHistory,
    CclSubIndexHistory,
    CviHistory,
    DailyDistrictSnapshot,
    EpiHistory,
    Estate,
    LandRegistryMonthly,
    MacroRateHistory,
    RawListing,
    RawTransaction,
)

TREND_LABEL_ZH = {
    "UP": "升",
    "DOWN": "跌",
    "FLAT": "橫行",
}

CCL_LABEL_ZH = {
    "CCL": "中原城市領先指數 (CCL)",
    "CCL_MASS": "大型屋苑領先指數 (CCL Mass)",
    "CCL_HK_ISLAND": "港島區指數",
    "CCL_KOWLOON": "九龍區指數",
    "CCL_NT_EAST": "新界東指數",
    "CCL_NT_WEST": "新界西指數",
}

SOURCE_PRIORITY = {"centanet": 0, "midland": 1, "28hse": 2, "ricacorp": 3}


def pct_delta(cur: float | None, prev: float | None) -> float | None:
    if cur is None or prev is None or prev <= 0:
        return None
    return round(((cur - prev) / prev) * 100.0, 2)


def classify_trend(change_30d_pct: float | None) -> tuple[str, str]:
    if change_30d_pct is None:
        return "FLAT", TREND_LABEL_ZH["FLAT"]
    if change_30d_pct > settings.trend_up_threshold_pct:
        return "UP", TREND_LABEL_ZH["UP"]
    if change_30d_pct < settings.trend_down_threshold_pct:
        return "DOWN", TREND_LABEL_ZH["DOWN"]
    return "FLAT", TREND_LABEL_ZH["FLAT"]


def _find_value_near_date(
    snaps: list[DailyDistrictSnapshot], target_dt: date, attr: str
) -> float | None:
    if not snaps:
        return None
    candidates_before = [s for s in snaps if s.snapshot_date <= target_dt]
    if candidates_before:
        val = getattr(candidates_before[-1], attr, None)
        if val is not None:
            return float(val)
    candidates_after = [
        s for s in snaps if 0 < (s.snapshot_date - target_dt).days <= 10
    ]
    if candidates_after:
        val = getattr(candidates_after[0], attr, None)
        if val is not None:
            return float(val)
    return None


def _timeframe_start(max_dt: date, timeframe: str) -> date | None:
    tf = timeframe.upper()
    mapping = {
        "30D": 30,
        "90D": 90,
        "6M": 182,
        "1Y": 365,
    }
    days = mapping.get(tf)
    return (max_dt - timedelta(days=days - 1)) if days else None


def get_latest_ccl_summary(
    db: Session, include_demo: bool = False
) -> list[dict[str, Any]]:
    """Return latest CCL benchmark indices strictly preferring live Centaline rows."""
    result: list[dict[str, Any]] = []
    for idx_type, label_zh in (
        ("CCL", "中原城市領先指數 (CCL)"),
        ("CCL_MASS", "大型屋苑領先指數 (CCL Mass)"),
        ("CCL_HK_ISLAND", "港島區指數"),
        ("CCL_KOWLOON", "九龍區指數"),
        ("CCL_NT_EAST", "新界東指數"),
        ("CCL_NT_WEST", "新界西指數"),
    ):
        # Always check live (is_demo=False) first so demo rows NEVER override real CCL
        row = db.scalars(
            select(CCLIndexHistory)
            .where(
                CCLIndexHistory.index_type == idx_type,
                CCLIndexHistory.is_demo.is_(False),
            )
            .order_by(desc(CCLIndexHistory.week_date))
            .limit(1)
        ).first()
        if not row and include_demo:
            row = db.scalars(
                select(CCLIndexHistory)
                .where(
                    CCLIndexHistory.index_type == idx_type,
                    CCLIndexHistory.is_demo.is_(True),
                )
                .order_by(desc(CCLIndexHistory.week_date))
                .limit(1)
            ).first()
        if row:
            result.append(
                {
                    "index_type": idx_type,
                    "label_zh": label_zh,
                    "week_date": row.week_date.isoformat(),
                    "index_value": row.index_value,
                    "wow_change_pct": row.wow_change_pct,
                }
            )
    return result


def get_latest_cvi_summary(db: Session) -> dict[str, Any] | None:
    """Return latest CVI value, weekly change, and sentiment classification."""
    latest = db.scalars(
        select(CviHistory).order_by(desc(CviHistory.week_date)).limit(1)
    ).first()
    if not latest:
        return None
    val = float(latest.cvi_value)
    if val >= 60.0:
        sentiment = "BULLISH"
    elif val >= 40.0:
        sentiment = "NEUTRAL"
    else:
        sentiment = "BEARISH"
    return {
        "latest_value": round(val, 2),
        "week_date": latest.week_date.isoformat(),
        "weekly_change": round(float(latest.weekly_change), 2)
        if latest.weekly_change is not None
        else None,
        "sentiment": sentiment,
    }


def get_latest_epi_summary(db: Session) -> dict[str, Any] | None:
    """Return latest 28Hse EPI (+ ERI) summary including 365-day % change."""
    rows = db.scalars(
        select(EpiHistory).order_by(EpiHistory.week_date.asc())
    ).all()
    if not rows:
        return None
    latest = rows[-1]
    target_365d = latest.week_date - timedelta(days=364)
    before = [r for r in rows if r.week_date <= target_365d]
    ref_365d = before[-1] if before else None
    if ref_365d is None:
        after = [r for r in rows if 0 < (r.week_date - target_365d).days <= 14]
        ref_365d = after[0] if after else None

    change_365d_pct = (
        pct_delta(float(latest.epi_value), float(ref_365d.epi_value))
        if ref_365d is not None
        else None
    )
    return {
        "latest_value": round(float(latest.epi_value), 2),
        "week_date": latest.week_date.isoformat(),
        "wow_pct": round(float(latest.epi_wow_pct), 2)
        if latest.epi_wow_pct is not None
        else None,
        "change_365d_pct": change_365d_pct,
        "eri_latest_value": round(float(latest.eri_value), 2)
        if latest.eri_value is not None
        else None,
    }


CCL_SUB_INDEX_META: tuple[tuple[str, str], ...] = (
    ("ccl", "CCL 領先指數"),
    ("ccl_mass", "CCL Mass 大型屋苑"),
    ("ccl_small_mid", "CCL 中小型單位"),
    ("ccl_large", "CCL 大型單位"),
    ("ccl_hki", "港島區"),
    ("ccl_kln", "九龍區"),
    ("ccl_nte", "新界東"),
    ("ccl_ntw", "新界西"),
)


def get_macro_pulse(db: Session) -> dict[str, Any]:
    """Assemble compact macro warning & rate pulse payload for /api/v1/overview."""
    today = date.today()

    # 1. CCL 8-sub-index breadth, YTD & 52W peak drawdown
    ccl_breadth: dict[str, Any] | None = None
    ccl_rows = db.scalars(
        select(CclSubIndexHistory).order_by(CclSubIndexHistory.week_date.asc())
    ).all()
    if ccl_rows:
        latest = ccl_rows[-1]
        prev = ccl_rows[-2] if len(ccl_rows) >= 2 else None
        recent_4w = ccl_rows[-4:]
        all_eight_down_4w = sum(1 for r in recent_4w if (r.down_count or 0) >= 8)

        # 52-week high drawdown
        cutoff_52w = latest.week_date - timedelta(days=365)
        window_52w = [r for r in ccl_rows if r.week_date >= cutoff_52w] or ccl_rows
        peak_row = max(window_52w, key=lambda r: float(r.ccl))
        drawdown_52w = pct_delta(float(latest.ccl), float(peak_row.ccl))

        # YTD % vs last week of previous calendar year (fallback: first week of current year)
        prev_year_rows = [r for r in ccl_rows if r.week_date.year < latest.week_date.year]
        curr_year_rows = [r for r in ccl_rows if r.week_date.year == latest.week_date.year]
        ytd_base = (
            prev_year_rows[-1]
            if prev_year_rows
            else (curr_year_rows[0] if curr_year_rows else None)
        )
        ytd_pct = (
            pct_delta(float(latest.ccl), float(ytd_base.ccl))
            if ytd_base is not None
            else None
        )

        sub_indices: list[dict[str, Any]] = []
        for field_key, name_zh in CCL_SUB_INDEX_META:
            cur_v = getattr(latest, field_key, None)
            prev_v = getattr(prev, field_key, None) if prev else None
            sub_indices.append(
                {
                    "key": field_key,
                    "name_zh": name_zh,
                    "value": round(float(cur_v), 2) if cur_v is not None else None,
                    "wow_pct": pct_delta(
                        float(cur_v) if cur_v is not None else None,
                        float(prev_v) if prev_v is not None else None,
                    ),
                }
            )

        ccl_breadth = {
            "latest_week": latest.week_date.isoformat(),
            "down_count": int(latest.down_count),
            "all_eight_down_count_4w": int(all_eight_down_4w),
            "ytd_pct": ytd_pct,
            "drawdown_from_52w_high_pct": drawdown_52w,
            "peak_52w_value": round(float(peak_row.ccl), 2),
            "peak_52w_date": peak_row.week_date.isoformat(),
            "sub_indices": sub_indices,
        }

    # 2. Land Registry Monthly Volume vs Value Divergence
    land_registry: dict[str, Any] | None = None
    lr_latest = db.scalars(
        select(LandRegistryMonthly).order_by(desc(LandRegistryMonthly.month)).limit(1)
    ).first()
    if lr_latest:
        mc = lr_latest.mom_count_pct
        mv = lr_latest.mom_value_pct
        if mc is not None and mv is not None:
            if mc > 0 and mv < 0:
                div_tag = "VOL_UP_VAL_DOWN"
            elif mc < 0 and mv < 0:
                div_tag = "BOTH_DOWN"
            elif mc > 0 and mv > 0:
                div_tag = "BOTH_UP"
            elif mc < 0 and mv > 0:
                div_tag = "VOL_DOWN_VAL_UP"
            else:
                div_tag = "NEUTRAL"
        else:
            div_tag = "NEUTRAL"

        land_registry = {
            "month": lr_latest.month,
            "total_count": int(lr_latest.total_asp_count),
            "total_value_hkd_b": round(float(lr_latest.total_asp_value_hkd_m) / 1000.0, 2),
            "total_value_hkd_m": round(float(lr_latest.total_asp_value_hkd_m), 1),
            "res_count": int(lr_latest.res_asp_count)
            if lr_latest.res_asp_count is not None
            else None,
            "avg_deal_hkd_m": round(float(lr_latest.avg_deal_hkd_m), 2),
            "mom_count_pct": round(float(mc), 1) if mc is not None else None,
            "mom_value_pct": round(float(mv), 1) if mv is not None else None,
            "divergence_tag": div_tag,
        }

    # 3. HK Prime / HIBOR Rates & 21-day CCL Lag Indicator
    macro_rows = db.scalars(
        select(MacroRateHistory).order_by(MacroRateHistory.record_date.asc())
    ).all()
    latest_hibor = next(
        (r for r in reversed(macro_rows) if r.hibor_1m is not None), None
    )
    latest_prime = next(
        (
            r
            for r in reversed(macro_rows)
            if r.prime_small is not None or r.effective_h_cap is not None
        ),
        None,
    )

    rates: dict[str, Any] | None = None
    if latest_hibor or latest_prime:
        last_chg_dt = latest_prime.last_prime_change_date if latest_prime else None
        days_since = (
            max(0, (today - last_chg_dt).days) if last_chg_dt is not None else None
        )
        ccl_lag_pending = bool(days_since is not None and days_since <= 21)
        rates = {
            "hibor_1m": round(float(latest_hibor.hibor_1m), 2)
            if latest_hibor and latest_hibor.hibor_1m is not None
            else None,
            "hibor_date": latest_hibor.record_date.isoformat() if latest_hibor else None,
            "prime_small": round(float(latest_prime.prime_small), 3)
            if latest_prime and latest_prime.prime_small is not None
            else None,
            "prime_large": round(float(latest_prime.prime_large), 3)
            if latest_prime and latest_prime.prime_large is not None
            else None,
            "effective_h_cap": round(float(latest_prime.effective_h_cap), 2)
            if latest_prime and latest_prime.effective_h_cap is not None
            else None,
            "last_prime_change_date": last_chg_dt.isoformat() if last_chg_dt else None,
            "last_prime_change_bps": int(latest_prime.last_prime_change_bps)
            if latest_prime and latest_prime.last_prime_change_bps is not None
            else None,
            "days_since_prime_change": days_since,
            "ccl_lag_pending": ccl_lag_pending,
        }

    # 4. Hang Seng Index Wealth-Effect Reference
    hsi_rows = [r for r in macro_rows if r.hsi_close is not None]
    hsi: dict[str, Any] | None = None
    if hsi_rows:
        lat_hsi = hsi_rows[-1]
        target_30d = lat_hsi.record_date - timedelta(days=30)
        before_30d = [r for r in hsi_rows if r.record_date <= target_30d]
        ref_30d = before_30d[-1] if before_30d else hsi_rows[0]

        prev_yr_hsi = [r for r in hsi_rows if r.record_date.year < lat_hsi.record_date.year]
        curr_yr_hsi = [r for r in hsi_rows if r.record_date.year == lat_hsi.record_date.year]
        ref_ytd = prev_yr_hsi[-1] if prev_yr_hsi else (curr_yr_hsi[0] if curr_yr_hsi else None)

        hsi = {
            "latest_close": round(float(lat_hsi.hsi_close), 2),
            "change_30d_pct": pct_delta(
                float(lat_hsi.hsi_close), float(ref_30d.hsi_close)
            )
            if ref_30d
            else None,
            "change_ytd_pct": pct_delta(
                float(lat_hsi.hsi_close), float(ref_ytd.hsi_close)
            )
            if ref_ytd
            else None,
            "record_date": lat_hsi.record_date.isoformat(),
        }

    return {
        "ccl_breadth": ccl_breadth,
        "land_registry": land_registry,
        "rates": rates,
        "hsi": hsi,
    }


def get_overview_data(
    db: Session,
    housing_type: str = "PRIVATE",
    include_demo: bool = False,
    smoothing: str = "30D",
) -> dict[str, Any]:
    ht = housing_type.upper()
    sm = smoothing.upper()
    cards: list[dict[str, Any]] = []
    latest_global_date: date | None = None

    for d in DISTRICTS:
        stmt = select(DailyDistrictSnapshot).where(
            DailyDistrictSnapshot.district_code == d.code,
            DailyDistrictSnapshot.sub_district_code == "__ALL__",
            DailyDistrictSnapshot.estate_code == "__ALL__",
            DailyDistrictSnapshot.housing_type == ht,
        )
        if not include_demo:
            stmt = stmt.where(DailyDistrictSnapshot.is_demo.is_(False))
        snaps = db.scalars(stmt.order_by(DailyDistrictSnapshot.snapshot_date.asc())).all()

        if not snaps:
            cards.append(
                {
                    "district_code": d.code,
                    "district_name_zh": d.name_zh,
                    "district_name_en": d.name_en,
                    "housing_type": ht,
                    "has_data": False,
                    "snapshot_date": None,
                    "median_tx_psf": None,
                    "median_asking_psf": None,
                    "change_7d_pct": None,
                    "change_30d_pct": None,
                    "change_90d_pct": None,
                    "change_365d_pct": None,
                    "asking_change_30d_pct": None,
                    "tx_count_30d": 0,
                    "active_listing_count": 0,
                    "price_cut_count": 0,
                    "price_cut_ratio": 0.0,
                    "trend_direction": "FLAT",
                    "trend_label_zh": "暫無數據",
                }
            )
            continue

        latest = snaps[-1]
        if latest_global_date is None or latest.snapshot_date > latest_global_date:
            latest_global_date = latest.snapshot_date

        if sm == "30D":
            sig_attr = (
                "rolling30_tx_psf"
                if latest.rolling30_tx_psf is not None
                else "rolling30_asking_psf"
            )
            ask_attr = "rolling30_asking_psf"
            cur_signal = getattr(latest, sig_attr)
            display_tx_psf = latest.rolling30_tx_psf or latest.median_tx_psf
            display_ask_psf = latest.rolling30_asking_psf or latest.median_asking_psf
        else:
            sig_attr = "ma7_tx_psf" if latest.ma7_tx_psf is not None else "ma7_asking_psf"
            ask_attr = "ma7_asking_psf"
            cur_signal = latest.ma7_tx_psf or latest.median_tx_psf or latest.ma7_asking_psf
            display_tx_psf = latest.median_tx_psf
            display_ask_psf = latest.median_asking_psf

        val_7d = _find_value_near_date(snaps, latest.snapshot_date - timedelta(days=7), sig_attr)
        val_30d = _find_value_near_date(snaps, latest.snapshot_date - timedelta(days=30), sig_attr)
        val_90d = _find_value_near_date(snaps, latest.snapshot_date - timedelta(days=89), sig_attr)
        val_365d = _find_value_near_date(snaps, latest.snapshot_date - timedelta(days=364), sig_attr)
        ask_30d = _find_value_near_date(
            snaps, latest.snapshot_date - timedelta(days=30), ask_attr
        )

        chg_7d = pct_delta(cur_signal, val_7d)
        chg_30d = pct_delta(cur_signal, val_30d)
        chg_90d = pct_delta(cur_signal, val_90d)
        chg_365d = pct_delta(cur_signal, val_365d)
        ask_chg_30d = pct_delta(display_ask_psf, ask_30d)

        direction, label_zh = classify_trend(chg_30d if chg_30d is not None else ask_chg_30d)
        cutoff_30d = latest.snapshot_date - timedelta(days=29)
        tx_30d = sum(s.tx_count for s in snaps if s.snapshot_date >= cutoff_30d)

        cards.append(
            {
                "district_code": d.code,
                "district_name_zh": d.name_zh,
                "district_name_en": d.name_en,
                "housing_type": ht,
                "has_data": True,
                "snapshot_date": latest.snapshot_date.isoformat(),
                "median_tx_psf": display_tx_psf,
                "ma7_tx_psf": latest.ma7_tx_psf,
                "rolling30_tx_psf": latest.rolling30_tx_psf,
                "median_asking_psf": display_ask_psf,
                "ma7_asking_psf": latest.ma7_asking_psf,
                "rolling30_asking_psf": latest.rolling30_asking_psf,
                "change_7d_pct": chg_7d,
                "change_30d_pct": chg_30d,
                "change_90d_pct": chg_90d,
                "change_365d_pct": chg_365d,
                "asking_change_30d_pct": ask_chg_30d,
                "tx_count_30d": tx_30d,
                "active_listing_count": latest.active_listing_count,
                "price_cut_count": latest.price_cut_count,
                "price_cut_ratio": latest.price_cut_ratio,
                "trend_direction": direction,
                "trend_label_zh": label_zh,
                "is_demo": latest.is_demo,
            }
        )

    return {
        "as_of_date": latest_global_date.isoformat() if latest_global_date else None,
        "housing_type": ht,
        "smoothing": sm,
        "total_estates": len(ESTATES),
        "districts": cards,
        "ccl_headline": get_latest_ccl_summary(db, include_demo=include_demo),
        "cvi_summary": get_latest_cvi_summary(db),
        "epi_summary": get_latest_epi_summary(db),
        "macro_pulse": get_macro_pulse(db),
    }


def get_historical_trends(
    db: Session,
    timeframe: str = "90D",
    housing_type: str = "PRIVATE",
    ccl_type: str = "CCL",
    include_demo: bool = False,
) -> dict[str, Any]:
    ht = housing_type.upper()
    stmt = select(DailyDistrictSnapshot).where(
        DailyDistrictSnapshot.sub_district_code == "__ALL__",
        DailyDistrictSnapshot.estate_code == "__ALL__",
        DailyDistrictSnapshot.housing_type == ht,
    )
    if not include_demo:
        stmt = stmt.where(DailyDistrictSnapshot.is_demo.is_(False))
    snaps = db.scalars(stmt.order_by(DailyDistrictSnapshot.snapshot_date.asc())).all()

    if not snaps:
        return {
            "timeframe": timeframe,
            "housing_type": ht,
            "ccl_type": ccl_type,
            "districts_meta": [
                {"code": d.code, "name_zh": d.name_zh, "name_en": d.name_en}
                for d in DISTRICTS
            ],
            "series": [],
        }

    max_dt = max(s.snapshot_date for s in snaps)
    start_dt = _timeframe_start(max_dt, timeframe)
    if start_dt:
        snaps = [s for s in snaps if s.snapshot_date >= start_dt]

    ccl_stmt = select(CCLIndexHistory).where(
        CCLIndexHistory.index_type == ccl_type.upper()
    )
    if not include_demo:
        ccl_stmt = ccl_stmt.where(CCLIndexHistory.is_demo.is_(False))
    ccl_rows = db.scalars(ccl_stmt.order_by(CCLIndexHistory.week_date.asc())).all()
    cvi_rows = db.scalars(select(CviHistory).order_by(CviHistory.week_date.asc())).all()
    epi_rows = db.scalars(select(EpiHistory).order_by(EpiHistory.week_date.asc())).all()
    hsi_rows = db.scalars(
        select(MacroRateHistory)
        .where(MacroRateHistory.hsi_close.is_not(None))
        .order_by(MacroRateHistory.record_date.asc())
    ).all()

    def lookup_ccl(dt: date) -> float | None:
        eligible = [r for r in ccl_rows if r.week_date <= dt]
        if eligible:
            return eligible[-1].index_value
        return ccl_rows[0].index_value if ccl_rows else None

    def lookup_cvi(dt: date) -> float | None:
        eligible = [r for r in cvi_rows if r.week_date <= dt]
        if eligible:
            return round(float(eligible[-1].cvi_value), 2)
        return round(float(cvi_rows[0].cvi_value), 2) if cvi_rows else None

    def lookup_epi(dt: date) -> tuple[float | None, float | None]:
        eligible = [r for r in epi_rows if r.week_date <= dt]
        row = eligible[-1] if eligible else (epi_rows[0] if epi_rows else None)
        if not row:
            return None, None
        return (
            round(float(row.epi_value), 2),
            round(float(row.eri_value), 2) if row.eri_value is not None else None,
        )

    def lookup_hsi(dt: date) -> float | None:
        eligible = [r for r in hsi_rows if r.record_date <= dt]
        row = eligible[-1] if eligible else (hsi_rows[0] if hsi_rows else None)
        if not row or row.hsi_close is None:
            return None
        return round(float(row.hsi_close), 2)

    by_date: dict[date, dict[str, DailyDistrictSnapshot]] = defaultdict(dict)
    for s in snaps:
        by_date[s.snapshot_date][s.district_code] = s

    sorted_dates = sorted(by_date.keys())
    series: list[dict[str, Any]] = []
    first_ccl: float | None = None
    first_epi: float | None = None
    first_hsi: float | None = None

    for dt in sorted_dates:
        ccl_val = lookup_ccl(dt)
        cvi_val = lookup_cvi(dt)
        epi_val, eri_val = lookup_epi(dt)
        hsi_val = lookup_hsi(dt)

        if first_ccl is None and ccl_val is not None and ccl_val > 0:
            first_ccl = float(ccl_val)
        if first_epi is None and epi_val is not None and epi_val > 0:
            first_epi = float(epi_val)
        if first_hsi is None and hsi_val is not None and hsi_val > 0:
            first_hsi = float(hsi_val)

        ccl_indexed = (
            round((float(ccl_val) / first_ccl) * 100.0, 2)
            if (ccl_val is not None and first_ccl)
            else None
        )
        epi_indexed = (
            round((float(epi_val) / first_epi) * 100.0, 2)
            if (epi_val is not None and first_epi)
            else None
        )
        hsi_indexed = (
            round((float(hsi_val) / first_hsi) * 100.0, 2)
            if (hsi_val is not None and first_hsi)
            else None
        )

        point: dict[str, Any] = {
            "date": dt.isoformat(),
            "ccl_value": ccl_val,
            "ccl_indexed": ccl_indexed,
            "cvi": cvi_val,
            "epi": epi_val,
            "epi_indexed": epi_indexed,
            "eri": eri_val,
            "hsi": hsi_val,
            "hsi_indexed": hsi_indexed,
        }
        day_map = by_date[dt]
        for d in DISTRICTS:
            snap = day_map.get(d.code)
            point[f"{d.code}_tx_psf"] = snap.median_tx_psf if snap else None
            point[f"{d.code}_asking_psf"] = snap.median_asking_psf if snap else None
            point[f"{d.code}_ma7_tx_psf"] = snap.ma7_tx_psf if snap else None
            point[f"{d.code}_ma7_asking_psf"] = snap.ma7_asking_psf if snap else None
            point[f"{d.code}_rolling30_tx_psf"] = snap.rolling30_tx_psf if snap else None
            point[f"{d.code}_rolling30_asking_psf"] = snap.rolling30_asking_psf if snap else None
            point[f"{d.code}_tx_count"] = snap.tx_count if snap else 0
            point[f"{d.code}_price_cut_ratio"] = snap.price_cut_ratio if snap else None
        series.append(point)

    return {
        "timeframe": timeframe.upper(),
        "housing_type": ht,
        "ccl_type": ccl_type.upper(),
        "districts_meta": [
            {"code": d.code, "name_zh": d.name_zh, "name_en": d.name_en}
            for d in DISTRICTS
        ],
        "series": series,
    }


_HAUNTED_KEYWORDS = ("凶宅", "事故", "另類", "無契", "法院令")
_HOS_UNPAID_KEYWORDS = ("綠表", "未補", "居二", "白居二")


def _detect_haunted_warning(
    title: str | None,
    psf: float | None,
    estate_median_psf: float | None,
) -> str | None:
    txt = title or ""
    if any(kw in txt for kw in _HAUNTED_KEYWORDS):
        return "KEYWORD"
    if "銀主" in txt:
        return "BANK_FORECLOSURE"
    if (
        psf is not None
        and estate_median_psf is not None
        and estate_median_psf > 0
        and psf < estate_median_psf * 0.78
        and not any(kw in txt for kw in _HOS_UNPAID_KEYWORDS)
    ):
        return "ABNORMAL_DISCOUNT"
    return None


def _get_estate_90d_median_psf(
    db: Session,
    district_code: str,
    include_demo: bool = False,
) -> tuple[dict[str, float], float | None]:
    cutoff = date.today() - timedelta(days=90)
    stmt = select(RawTransaction.estate_code, RawTransaction.price_per_sqft).where(
        RawTransaction.district_code == district_code,
        RawTransaction.tx_date >= cutoff,
    )
    if not include_demo:
        stmt = stmt.where(RawTransaction.is_demo.is_(False))
    rows = db.execute(stmt).all()
    by_est: dict[str, list[float]] = defaultdict(list)
    all_vals: list[float] = []
    for e_code, psf in rows:
        if psf and psf > 0:
            by_est[e_code].append(float(psf))
            all_vals.append(float(psf))
    est_medians = {k: float(median(v)) for k, v in by_est.items() if v}
    dist_median = float(median(all_vals)) if all_vals else None
    return est_medians, dist_median


def get_district_drilldown(
    db: Session,
    district_code: str,
    timeframe: str = "90D",
    housing_type: str = "ALL",
    sub_district: str | None = None,
    ccl_type: str | None = None,
    include_demo: bool = False,
) -> dict[str, Any]:
    dist_def = DISTRICT_BY_CODE.get(district_code)
    if not dist_def:
        raise KeyError(f"Unknown district: {district_code}")

    ht = housing_type.upper()
    estates_in_dist = [
        e
        for e in ESTATES
        if e.district_code == district_code
        and (ht == "ALL" or e.housing_type == ht)
        and (not sub_district or e.sub_district_code == sub_district)
    ]
    estate_codes = [e.code for e in estates_in_dist]

    est_snaps: list[DailyDistrictSnapshot] = []
    if estate_codes:
        est_stmt = select(DailyDistrictSnapshot).where(
            DailyDistrictSnapshot.district_code == district_code,
            DailyDistrictSnapshot.estate_code.in_(estate_codes),
        )
        if not include_demo:
            est_stmt = est_stmt.where(DailyDistrictSnapshot.is_demo.is_(False))
        est_snaps = db.scalars(
            est_stmt.order_by(DailyDistrictSnapshot.snapshot_date.asc())
        ).all()

    max_dt = max((s.snapshot_date for s in est_snaps), default=None)
    start_dt = _timeframe_start(max_dt, timeframe) if max_dt else None

    snaps_by_estate: dict[str, list[DailyDistrictSnapshot]] = defaultdict(list)
    for s in est_snaps:
        snaps_by_estate[s.estate_code].append(s)

    estate_db_map: dict[str, Estate] = {}
    if estate_codes:
        db_estates = db.scalars(
            select(Estate).where(Estate.estate_code.in_(estate_codes))
        ).all()
        estate_db_map = {e.estate_code: e for e in db_estates}

    est_medians, dist_median = _get_estate_90d_median_psf(
        db, district_code, include_demo=include_demo
    )

    # Count active listings in the last 30 days triggering KEYWORD or ABNORMAL_DISCOUNT
    haunted_count_by_estate: dict[str, int] = defaultdict(int)
    if estate_codes:
        ls_cutoff = date.today() - timedelta(days=30)
        ls_stmt = select(
            RawListing.estate_code,
            RawListing.title,
            RawListing.asking_psf,
        ).where(
            RawListing.district_code == district_code,
            RawListing.estate_code.in_(estate_codes),
            RawListing.observed_date >= ls_cutoff,
        )
        if not include_demo:
            ls_stmt = ls_stmt.where(RawListing.is_demo.is_(False))
        for e_code, title, ask_psf in db.execute(ls_stmt).all():
            med = est_medians.get(e_code) or dist_median
            warn = _detect_haunted_warning(title, ask_psf, med)
            if warn in ("KEYWORD", "ABNORMAL_DISCOUNT"):
                haunted_count_by_estate[e_code] += 1

    estate_cards: list[dict[str, Any]] = []
    current_year = date.today().year
    live_active_counts = _get_live_active_listing_counts(
        db,
        [e.code for e in estates_in_dist],
        include_demo=include_demo,
    )
    for est in estates_in_dist:
        e_snaps = snaps_by_estate.get(est.code, [])
        db_est = estate_db_map.get(est.code)
        dd = get_estate_due_diligence_defaults(est)
        meta_fields = {
            "completion_year": est.completion_year,
            "building_age": max(0, current_year - est.completion_year),
            "total_units": est.total_units,
            "developer": est.developer,
            "mtr_station": est.mtr_station,
            "school_net": est.school_net,
            "recommended_blocks": est.recommended_blocks,
            "recommended_orientation": est.recommended_orientation,
            "renovation_status": (db_est.renovation_status if db_est and db_est.renovation_status else dd["renovation_status"]),
            "renovation_note": (db_est.renovation_note if db_est and db_est.renovation_note is not None else dd["renovation_note"]),
            "avg_mgmt_fee_psf": (db_est.avg_mgmt_fee_psf if db_est and db_est.avg_mgmt_fee_psf is not None else dd["avg_mgmt_fee_psf"]),
            "mgmt_fee_yoy_pct": (db_est.mgmt_fee_yoy_pct if db_est and db_est.mgmt_fee_yoy_pct is not None else dd["mgmt_fee_yoy_pct"]),
            "mgmt_fee_note": (db_est.mgmt_fee_note if db_est and db_est.mgmt_fee_note is not None else dd["mgmt_fee_note"]),
            "haunted_alert_level": (db_est.haunted_alert_level if db_est and db_est.haunted_alert_level else dd["haunted_alert_level"]),
            "haunted_note": (db_est.haunted_note if db_est and db_est.haunted_note is not None else dd["haunted_note"]),
            "estate_haunted_count_30d": haunted_count_by_estate.get(est.code, 0),
            "parking_spaces": (db_est.parking_spaces if db_est and db_est.parking_spaces is not None else dd["parking_spaces"]),
            "avg_parking_rent_hkd": (db_est.avg_parking_rent_hkd if db_est and db_est.avg_parking_rent_hkd is not None else dd["avg_parking_rent_hkd"]),
            "avg_parking_price_hkd": (db_est.avg_parking_price_hkd if db_est and (db_est.avg_parking_price_hkd is not None or db_est.parking_note) else dd["avg_parking_price_hkd"]),
            "parking_note": (db_est.parking_note if db_est and db_est.parking_note is not None else dd["parking_note"]),
            "parking_data_source": (db_est.parking_data_source if db_est and db_est.parking_data_source else "REF"),
            "parking_live_rent_count": (db_est.parking_live_rent_count if db_est else 0),
            "parking_live_sale_count": (db_est.parking_live_sale_count if db_est else 0),
            "parking_updated_at": (db_est.parking_updated_at.isoformat() if db_est and db_est.parking_updated_at else None),
        }
        if not e_snaps:
            estate_cards.append(
                {
                    "estate_code": est.code,
                    "estate_name_zh": est.name_zh,
                    "estate_name_en": est.name_en,
                    "sub_district_code": est.sub_district_code,
                    "sub_district_name_zh": est.sub_district_name_zh,
                    "housing_type": est.housing_type,
                    **meta_fields,
                    "median_tx_psf": None,
                    "median_asking_psf": None,
                    "asking_spread_pct": None,
                    "change_30d_pct": None,
                    "tx_count_30d": 0,
                    "active_listing_count": live_active_counts.get(est.code, 0),
                    "price_cut_count": 0,
                    "price_cut_ratio": 0.0,
                    "trend_direction": "FLAT",
                    "trend_label_zh": "暫無數據",
                }
            )
            continue

        latest = e_snaps[-1]
        sig_attr = "ma7_tx_psf" if latest.ma7_tx_psf is not None else "ma7_asking_psf"
        cur_sig = getattr(latest, sig_attr)
        val_30d = _find_value_near_date(
            e_snaps, latest.snapshot_date - timedelta(days=30), sig_attr
        )
        chg_30d = pct_delta(cur_sig, val_30d)
        direction, label_zh = classify_trend(chg_30d)
        cutoff_30 = latest.snapshot_date - timedelta(days=29)
        tx_30 = sum(s.tx_count for s in e_snaps if s.snapshot_date >= cutoff_30)
        spread_pct = (
            pct_delta(latest.median_asking_psf, latest.median_tx_psf)
            if (latest.median_asking_psf and latest.median_tx_psf)
            else None
        )

        estate_cards.append(
            {
                "estate_code": est.code,
                "estate_name_zh": est.name_zh,
                "estate_name_en": est.name_en,
                "sub_district_code": est.sub_district_code,
                "sub_district_name_zh": est.sub_district_name_zh,
                "housing_type": est.housing_type,
                **meta_fields,
                "median_tx_psf": latest.median_tx_psf,
                "ma7_tx_psf": latest.ma7_tx_psf,
                "median_asking_psf": latest.median_asking_psf,
                "asking_spread_pct": spread_pct,
                "change_30d_pct": chg_30d,
                "tx_count_30d": tx_30,
                "active_listing_count": live_active_counts.get(
                    est.code, latest.active_listing_count
                ),
                "price_cut_count": latest.price_cut_count,
                "price_cut_ratio": latest.price_cut_ratio,
                "trend_direction": direction,
                "trend_label_zh": label_zh,
            }
        )

    sub_district_summaries: list[dict[str, Any]] = []
    for sub_code, sub_zh in dist_def.sub_districts:
        sub_stmt = select(DailyDistrictSnapshot).where(
            DailyDistrictSnapshot.district_code == district_code,
            DailyDistrictSnapshot.sub_district_code == sub_code,
            DailyDistrictSnapshot.estate_code == "__ALL__",
            DailyDistrictSnapshot.housing_type == ht,
        )
        if not include_demo:
            sub_stmt = sub_stmt.where(DailyDistrictSnapshot.is_demo.is_(False))
        sub_snaps = db.scalars(
            sub_stmt.order_by(DailyDistrictSnapshot.snapshot_date.asc())
        ).all()
        if sub_snaps:
            lat = sub_snaps[-1]
            v30 = _find_value_near_date(
                sub_snaps, lat.snapshot_date - timedelta(days=30), "ma7_tx_psf"
            )
            c30 = pct_delta(lat.ma7_tx_psf, v30)
            t_dir, t_lbl = classify_trend(c30)
            sub_district_summaries.append(
                {
                    "sub_district_code": sub_code,
                    "sub_district_name_zh": sub_zh,
                    "median_tx_psf": lat.median_tx_psf,
                    "median_asking_psf": lat.median_asking_psf,
                    "change_30d_pct": c30,
                    "active_listing_count": lat.active_listing_count,
                    "price_cut_ratio": lat.price_cut_ratio,
                    "trend_direction": t_dir,
                    "trend_label_zh": t_lbl,
                }
            )

    # Load weekly CCL benchmark series for overlay
    active_ccl = ccl_type.upper() if ccl_type else dist_def.ccl_benchmark
    ccl_stmt = select(CCLIndexHistory).where(
        CCLIndexHistory.index_type == active_ccl
    )
    if not include_demo:
        ccl_stmt = ccl_stmt.where(CCLIndexHistory.is_demo.is_(False))
    ccl_rows = db.scalars(ccl_stmt.order_by(CCLIndexHistory.week_date.asc())).all()

    def lookup_ccl(dt: date) -> float | None:
        eligible = [r for r in ccl_rows if r.week_date <= dt]
        if eligible:
            return eligible[-1].index_value
        return ccl_rows[0].index_value if ccl_rows else None

    filtered_snaps = [
        s for s in est_snaps if (start_dt is None or s.snapshot_date >= start_dt)
    ]
    by_dt: dict[date, dict[str, DailyDistrictSnapshot]] = defaultdict(dict)
    for s in filtered_snaps:
        by_dt[s.snapshot_date][s.estate_code] = s

    chart_series: list[dict[str, Any]] = []
    for dt in sorted(by_dt.keys()):
        pt: dict[str, Any] = {
            "date": dt.isoformat(),
            "ccl_value": lookup_ccl(dt),
        }
        for est in estates_in_dist:
            sp = by_dt[dt].get(est.code)
            pt[f"{est.code}_tx_psf"] = sp.median_tx_psf if sp else None
            pt[f"{est.code}_asking_psf"] = sp.median_asking_psf if sp else None
            pt[f"{est.code}_ma7_tx_psf"] = sp.ma7_tx_psf if sp else None
            pt[f"{est.code}_rolling30_tx_psf"] = sp.rolling30_tx_psf if sp else None
        chart_series.append(pt)

    return {
        "district_code": dist_def.code,
        "district_name_zh": dist_def.name_zh,
        "district_name_en": dist_def.name_en,
        "ccl_benchmark": dist_def.ccl_benchmark,
        "active_ccl_type": active_ccl,
        "ccl_label_zh": CCL_LABEL_ZH.get(active_ccl, active_ccl),
        "sub_districts": sub_district_summaries,
        "estates": estate_cards,
        "series": chart_series,
    }


def _estimate_bedrooms_from_area(area_sqft: float) -> int:
    if area_sqft < 330:
        return 1
    if area_sqft <= 565:
        return 2
    if area_sqft <= 860:
        return 3
    return 4


def get_district_transactions(
    db: Session,
    district_code: str,
    estate_code: str | None = None,
    housing_type: str | None = None,
    sub_district: str | None = None,
    min_area: float | None = None,
    max_area: float | None = None,
    bedrooms: str | None = None,
    sort_by: str = "tx_date",
    sort_order: str = "desc",
    limit: int = 50,
    offset: int = 0,
    include_demo: bool = False,
) -> list[dict[str, Any]]:
    """Return deduplicated recent actual transactions (Centaline > Midland > 28Hse > Ricacorp)."""
    stmt = select(RawTransaction).where(RawTransaction.district_code == district_code)
    if not include_demo:
        stmt = stmt.where(RawTransaction.is_demo.is_(False))
    if estate_code:
        stmt = stmt.where(RawTransaction.estate_code == estate_code)
    if housing_type and housing_type.upper() != "ALL":
        stmt = stmt.where(RawTransaction.housing_type == housing_type.upper())
    if sub_district:
        stmt = stmt.where(RawTransaction.sub_district_code == sub_district)
    if min_area is not None:
        stmt = stmt.where(RawTransaction.saleable_area_sqft >= min_area)
    if max_area is not None:
        stmt = stmt.where(RawTransaction.saleable_area_sqft <= max_area)
    if bedrooms and bedrooms.upper() != "ALL":
        b_up = bedrooms.upper()
        if b_up == "1":
            stmt = stmt.where(RawTransaction.saleable_area_sqft < 330)
        elif b_up == "2":
            stmt = stmt.where(
                RawTransaction.saleable_area_sqft >= 330,
                RawTransaction.saleable_area_sqft <= 565,
            )
        elif b_up == "3":
            stmt = stmt.where(
                RawTransaction.saleable_area_sqft >= 566,
                RawTransaction.saleable_area_sqft <= 860,
            )
        elif b_up == "4+":
            stmt = stmt.where(RawTransaction.saleable_area_sqft > 860)
        elif b_up == "OTHER":
            stmt = stmt.where(
                (RawTransaction.saleable_area_sqft < 330)
                | (RawTransaction.saleable_area_sqft > 860)
            )

    raw_rows = db.scalars(
        stmt.order_by(desc(RawTransaction.tx_date), desc(RawTransaction.id))
    ).all()

    best_by_canonical: dict[str, RawTransaction] = {}
    for r in raw_rows:
        ch = r.canonical_tx_hash
        prio = SOURCE_PRIORITY.get(r.source, 99)
        if ch not in best_by_canonical:
            best_by_canonical[ch] = r
        else:
            existing_prio = SOURCE_PRIORITY.get(best_by_canonical[ch].source, 99)
            if prio < existing_prio:
                best_by_canonical[ch] = r

    is_desc = sort_order.lower() != "asc"
    sort_field = sort_by.lower()
    deduped_vals = list(best_by_canonical.values())

    if sort_field == "gain_loss_pct":
        non_null = [r for r in deduped_vals if r.gain_loss_pct is not None]
        nulls = [r for r in deduped_vals if r.gain_loss_pct is None]
        non_null.sort(
            key=lambda r: (r.gain_loss_pct, r.tx_date, r.id),
            reverse=is_desc,
        )
        nulls.sort(key=lambda r: (r.tx_date, r.id), reverse=True)
        deduped = non_null + nulls
    elif sort_field == "saleable_area_sqft":
        deduped = sorted(
            deduped_vals,
            key=lambda r: (r.saleable_area_sqft, r.tx_date, r.id),
            reverse=is_desc,
        )
    elif sort_field == "price_hkd":
        deduped = sorted(
            deduped_vals,
            key=lambda r: (r.price_hkd, r.tx_date, r.id),
            reverse=is_desc,
        )
    elif sort_field == "price_per_sqft":
        deduped = sorted(
            deduped_vals,
            key=lambda r: (r.price_per_sqft, r.tx_date, r.id),
            reverse=is_desc,
        )
    else:
        deduped = sorted(
            deduped_vals,
            key=lambda r: (r.tx_date, r.id),
            reverse=is_desc,
        )

    page_rows = deduped[offset : offset + limit]
    est_medians, dist_median = _get_estate_90d_median_psf(
        db, district_code, include_demo=include_demo
    )

    out: list[dict[str, Any]] = []
    for r in page_rows:
        est = ESTATE_BY_CODE.get(r.estate_code)
        med_psf = est_medians.get(r.estate_code) or dist_median
        haunted_warn = _detect_haunted_warning(None, r.price_per_sqft, med_psf)
        out.append(
            {
                "id": r.id,
                "tx_date": r.tx_date.isoformat(),
                "estate_code": r.estate_code,
                "estate_name_zh": est.name_zh if est else r.estate_code,
                "sub_district_name_zh": est.sub_district_name_zh if est else None,
                "housing_type": r.housing_type,
                "block_or_phase": r.block_or_phase,
                "floor_band": r.floor_band,
                "unit": r.unit,
                "saleable_area_sqft": r.saleable_area_sqft,
                "estimated_bedrooms": _estimate_bedrooms_from_area(r.saleable_area_sqft),
                "price_hkd": r.price_hkd,
                "price_per_sqft": r.price_per_sqft,
                "gain_loss_pct": r.gain_loss_pct,
                "haunted_warning_type": haunted_warn,
                "source": r.source,
                "source_url": r.source_url,
                "is_demo": r.is_demo,
            }
        )
    return out


def get_district_price_cuts(
    db: Session,
    district_code: str,
    estate_code: str | None = None,
    housing_type: str | None = None,
    sub_district: str | None = None,
    bedrooms: str | None = None,
    sort_by: str = "cut_pct_desc",
    limit: int = 30,
    include_demo: bool = False,
) -> list[dict[str, Any]]:
    latest_stmt = select(RawListing.observed_date).where(
        RawListing.district_code == district_code
    )
    if not include_demo:
        latest_stmt = latest_stmt.where(RawListing.is_demo.is_(False))
    latest_dt = db.scalars(
        latest_stmt.order_by(desc(RawListing.observed_date)).limit(1)
    ).first()

    stmt = select(RawListing).where(
        RawListing.district_code == district_code,
        RawListing.is_price_cut.is_(True),
    )
    if not include_demo:
        stmt = stmt.where(RawListing.is_demo.is_(False))
    if latest_dt:
        stmt = stmt.where(RawListing.observed_date >= (latest_dt - timedelta(days=3)))
    if estate_code:
        stmt = stmt.where(RawListing.estate_code == estate_code)
    if housing_type and housing_type.upper() != "ALL":
        stmt = stmt.where(RawListing.housing_type == housing_type.upper())
    if sub_district:
        stmt = stmt.where(RawListing.sub_district_code == sub_district)
    if bedrooms and bedrooms.upper() != "ALL":
        b_up = bedrooms.upper()
        if b_up == "1":
            stmt = stmt.where(RawListing.bedrooms.is_not(None), RawListing.bedrooms <= 1)
        elif b_up == "2":
            stmt = stmt.where(RawListing.bedrooms == 2)
        elif b_up == "3":
            stmt = stmt.where(RawListing.bedrooms == 3)
        elif b_up == "4+":
            stmt = stmt.where(RawListing.bedrooms.is_not(None), RawListing.bedrooms >= 4)
        elif b_up == "OTHER":
            stmt = stmt.where(
                RawListing.bedrooms.is_not(None),
                (RawListing.bedrooms <= 1) | (RawListing.bedrooms >= 4),
            )

    sort_key = (sort_by or "cut_pct_desc").lower()
    if sort_key == "price_asc":
        order_clauses = (RawListing.asking_price_hkd.asc(), RawListing.asking_psf.asc())
    elif sort_key == "psf_asc":
        order_clauses = (RawListing.asking_psf.asc(), RawListing.asking_price_hkd.asc())
    else:
        order_clauses = (
            desc(RawListing.observed_date),
            desc(RawListing.price_cut_pct),
            RawListing.asking_psf.asc(),
        )

    rows = db.scalars(stmt.order_by(*order_clauses).limit(limit)).all()
    est_medians, dist_median = _get_estate_90d_median_psf(
        db, district_code, include_demo=include_demo
    )

    out: list[dict[str, Any]] = []
    for r in rows:
        est = ESTATE_BY_CODE.get(r.estate_code)
        med_psf = est_medians.get(r.estate_code) or dist_median
        haunted_warn = _detect_haunted_warning(r.title, r.asking_psf, med_psf)
        out.append(
            {
                "id": r.id,
                "observed_date": r.observed_date.isoformat(),
                "estate_code": r.estate_code,
                "estate_name_zh": est.name_zh if est else r.estate_code,
                "sub_district_name_zh": est.sub_district_name_zh if est else None,
                "housing_type": r.housing_type,
                "title": r.title,
                "block_or_phase": r.block_or_phase,
                "floor_band": r.floor_band,
                "saleable_area_sqft": r.saleable_area_sqft,
                "bedrooms": r.bedrooms,
                "bedrooms_estimated": bool(r.bedrooms_estimated),
                "asking_price_hkd": r.asking_price_hkd,
                "asking_psf": r.asking_psf,
                "previous_price_hkd": r.previous_price_hkd,
                "price_cut_amount_hkd": r.price_cut_amount_hkd,
                "price_cut_pct": r.price_cut_pct,
                "haunted_warning_type": haunted_warn,
                "source": r.source,
                "listing_url": r.listing_url,
                "is_demo": r.is_demo,
            }
        )
    return out


def _dedupe_active_listings(rows: list[RawListing]) -> list[RawListing]:
    """Deduplicate multi-day scrapes of the same listing, keeping the latest observation."""
    by_key: dict[tuple[Any, ...], RawListing] = {}
    for r in rows:
        if r.source_listing_id:
            key: tuple[Any, ...] = (r.source, "id", r.source_listing_id)
        else:
            key = (
                r.source,
                "sig",
                r.estate_code,
                round(r.saleable_area_sqft),
                r.asking_price_hkd,
                (r.title or "").strip()[:60],
            )
        prev = by_key.get(key)
        if prev is None or (r.observed_date, r.scraped_at, r.id) > (
            prev.observed_date,
            prev.scraped_at,
            prev.id,
        ):
            by_key[key] = r
    return list(by_key.values())


def _get_live_active_listing_counts(
    db: Session,
    estate_codes: list[str],
    include_demo: bool = False,
) -> dict[str, int]:
    """Return deduplicated active listing count per estate over its latest 3-day window."""
    if not estate_codes:
        return {}
    stmt = select(RawListing).where(RawListing.estate_code.in_(estate_codes))
    if not include_demo:
        stmt = stmt.where(RawListing.is_demo.is_(False))
    rows = db.scalars(stmt).all()
    if not rows:
        return {code: 0 for code in estate_codes}

    by_est: dict[str, list[RawListing]] = defaultdict(list)
    for r in rows:
        by_est[r.estate_code].append(r)

    counts: dict[str, int] = {}
    for code in estate_codes:
        est_rows = by_est.get(code, [])
        if not est_rows:
            counts[code] = 0
            continue
        latest_obs = max(r.observed_date for r in est_rows)
        cutoff = latest_obs - timedelta(days=2)
        recent = [r for r in est_rows if r.observed_date >= cutoff]
        counts[code] = len(_dedupe_active_listings(recent))
    return counts


_FLOOR_MARKERS = ("極高層", "高層", "中層", "低層", "地下", "連天台")
_HOS_SECOND_KEYWORDS = ("未補", "免補", "居二", "綠表", "白居二", "第二市場")
_HOS_OPEN_KEYWORDS = ("自由市場", "已補地價", "已補")


def _detect_hos_market_type(housing_type: str, text: str) -> str:
    if housing_type.upper() != "HOS":
        return "UNKNOWN"
    txt = text or ""
    if any(kw in txt for kw in _HOS_SECOND_KEYWORDS):
        return "HOS_SECOND"
    if any(kw in txt for kw in _HOS_OPEN_KEYWORDS):
        return "OPEN_MARKET"
    return "UNKNOWN"


def _extract_block_label(
    block_or_phase: str | None,
    title: str | None,
    estate_name_zh: str,
) -> str | None:
    """Extract a canonical tower/block name (e.g., '華碧閣', '3座', 'A座') for grouping & filtering."""
    for raw in (block_or_phase or "", title or ""):
        if not raw:
            continue
        cleaned = raw.replace(estate_name_zh, " ")
        # 1. Named tower ending in 閣 / 樓 / 軒 / 苑 (e.g. 華奐閣, 麗榕閣)
        m_tower = re.search(r"([\u4e00-\u9fff]{2,5}閣)", cleaned)
        if m_tower:
            return m_tower.group(1)
        # 2. Numbered or lettered block (e.g. 3座, A座, 第2座, 1期3座 -> 3座)
        m_blk = re.search(r"(?:第)?([A-Z0-9]{1,3})\s*座", cleaned, flags=re.IGNORECASE)
        if m_blk:
            return f"{m_blk.group(1).upper()}座"
        m_zh_blk = re.search(r"第?([一二三四五六七八九十]+)\s*座", cleaned)
        if m_zh_blk:
            return f"{m_zh_blk.group(1)}座"
    return None


def _extract_flat_label(block_or_phase: str | None, title: str | None) -> str | None:
    for raw in (block_or_phase or "", title or ""):
        if not raw:
            continue
        m_flat = re.search(r"([A-Z0-9]{1,3})\s*室", raw, flags=re.IGNORECASE)
        if m_flat:
            return f"{m_flat.group(1).upper()}室"
    return None


def _format_clean_unit_label(
    block_or_phase: str | None,
    floor_band: str | None,
    title: str | None,
    fallback_name: str,
) -> str:
    blk = re.sub(r"\s+", " ", (block_or_phase or "")).strip()
    fl = re.sub(r"\s+", " ", (floor_band or "")).strip()
    if blk and fl:
        # Never duplicate floor suffix if block_or_phase already contains a floor band
        if fl in blk or any(m in blk for m in _FLOOR_MARKERS):
            return blk
        return f"{blk} · {fl}"
    if blk:
        return blk
    if fl:
        return fl
    return re.sub(r"\s+", " ", (title or fallback_name)).strip()


def get_estate_active_listings(
    db: Session,
    estate_code: str,
    bedrooms: str | None = None,
    min_area: float | None = None,
    max_area: float | None = None,
    price_cut_only: bool = False,
    market_type: str | None = None,
    sort_by: str = "price_asc",
    limit: int = 100,
    include_demo: bool = False,
) -> dict[str, Any]:
    """Return active listings and asking summary for a single benchmark estate."""
    est_def = ESTATE_BY_CODE.get(estate_code)
    db_est = db.scalar(select(Estate).where(Estate.estate_code == estate_code))
    if not est_def and not db_est:
        raise KeyError(f"Unknown estate_code: {estate_code}")

    name_zh = est_def.name_zh if est_def else db_est.estate_name_zh  # type: ignore[union-attr]
    district_code = (
        est_def.district_code if est_def else db_est.district_code  # type: ignore[union-attr]
    )
    housing_type = (
        est_def.housing_type if est_def else db_est.housing_type  # type: ignore[union-attr]
    )

    # Fetch estate 30D median transaction PSF for asking-vs-closed-deal comparison
    snap_stmt = select(DailyDistrictSnapshot).where(
        DailyDistrictSnapshot.estate_code == estate_code,
    )
    if not include_demo:
        snap_stmt = snap_stmt.where(DailyDistrictSnapshot.is_demo.is_(False))
    latest_snap = db.scalars(
        snap_stmt.order_by(desc(DailyDistrictSnapshot.snapshot_date)).limit(1)
    ).first()
    median_tx_psf_30d: float | None = None
    if latest_snap:
        raw_med = latest_snap.rolling30_tx_psf or latest_snap.ma7_tx_psf or latest_snap.median_tx_psf
        if raw_med and raw_med > 0:
            median_tx_psf_30d = round(float(raw_med), 1)

    stmt = select(RawListing).where(RawListing.estate_code == estate_code)
    if not include_demo:
        stmt = stmt.where(RawListing.is_demo.is_(False))
    all_rows = db.scalars(stmt).all()

    if not all_rows:
        return {
            "estate_code": estate_code,
            "name_zh": name_zh,
            "district_code": district_code,
            "housing_type": housing_type,
            "active_listing_count": 0,
            "filtered_count": 0,
            "median_asking_price_hkd": None,
            "median_asking_psf": None,
            "median_tx_psf_30d": median_tx_psf_30d,
            "items": [],
        }

    latest_obs = max(r.observed_date for r in all_rows)
    cutoff = latest_obs - timedelta(days=2)
    active_all = _dedupe_active_listings(
        [r for r in all_rows if r.observed_date >= cutoff]
    )

    total_active = len(active_all)
    prices_all = [r.asking_price_hkd for r in active_all if r.asking_price_hkd > 0]
    psfs_all = [r.asking_psf for r in active_all if r.asking_psf > 0]
    med_price = int(round(median(prices_all))) if prices_all else None
    med_psf = round(float(median(psfs_all)), 1) if psfs_all else None

    # Precompute market_type per row for filtering & output
    row_market_map: dict[int, str] = {}
    for r in active_all:
        combined_txt = f"{r.block_or_phase or ''} {r.title or ''}"
        row_market_map[r.id] = _detect_hos_market_type(housing_type, combined_txt)

    filtered = active_all
    if bedrooms and bedrooms.upper() != "ALL":
        b_up = bedrooms.upper()
        if b_up == "1":
            filtered = [r for r in filtered if r.bedrooms is not None and r.bedrooms <= 1]
        elif b_up == "2":
            filtered = [r for r in filtered if r.bedrooms == 2]
        elif b_up == "3":
            filtered = [r for r in filtered if r.bedrooms == 3]
        elif b_up == "4+":
            filtered = [r for r in filtered if r.bedrooms is not None and r.bedrooms >= 4]
    if min_area is not None:
        filtered = [r for r in filtered if r.saleable_area_sqft >= min_area]
    if max_area is not None:
        filtered = [r for r in filtered if r.saleable_area_sqft <= max_area]
    if price_cut_only:
        filtered = [r for r in filtered if r.is_price_cut]
    if market_type and market_type.upper() != "ALL":
        mt_up = market_type.upper()
        filtered = [r for r in filtered if row_market_map.get(r.id) == mt_up]

    sk = (sort_by or "price_asc").lower()
    if sk == "price_desc":
        filtered.sort(key=lambda r: (-r.asking_price_hkd, -r.asking_psf, r.id))
    elif sk == "psf_asc":
        filtered.sort(key=lambda r: (r.asking_psf, r.asking_price_hkd, r.id))
    elif sk == "psf_desc":
        filtered.sort(key=lambda r: (-r.asking_psf, -r.asking_price_hkd, r.id))
    elif sk == "cut_desc":
        filtered.sort(
            key=lambda r: (
                0 if r.is_price_cut else 1,
                -(r.price_cut_pct or 0.0),
                r.asking_price_hkd,
            )
        )
    elif sk == "newest":
        filtered.sort(key=lambda r: (r.scraped_at, r.observed_date, r.id), reverse=True)
    else:  # price_asc
        filtered.sort(key=lambda r: (r.asking_price_hkd, r.asking_psf, r.id))

    items: list[dict[str, Any]] = []
    for r in filtered[:limit]:
        unit_label = _format_clean_unit_label(
            r.block_or_phase, r.floor_band, r.title, name_zh
        )
        block_label = _extract_block_label(r.block_or_phase, r.title, name_zh)
        flat_label = _extract_flat_label(r.block_or_phase, r.title)
        items.append(
            {
                "id": r.id,
                "unit_label": unit_label,
                "block_label": block_label,
                "floor_band": r.floor_band,
                "flat_label": flat_label,
                "title": r.title,
                "usable_area_sqft": round(float(r.saleable_area_sqft), 1),
                "bedrooms": r.bedrooms,
                "bedrooms_estimated": bool(r.bedrooms_estimated),
                "asking_price_hkd": r.asking_price_hkd,
                "asking_psf": round(float(r.asking_psf), 1),
                "original_price_hkd": r.previous_price_hkd,
                "price_cut_pct": round(float(r.price_cut_pct), 2)
                if r.price_cut_pct is not None
                else None,
                "is_price_cut": bool(r.is_price_cut),
                "market_type": row_market_map.get(r.id, "UNKNOWN"),
                "source": r.source,
                "source_url": r.listing_url,
                "observed_date": r.observed_date.isoformat(),
                "updated_at": r.scraped_at.isoformat(),
                "scraped_at": r.scraped_at.isoformat(),
            }
        )

    return {
        "estate_code": estate_code,
        "name_zh": name_zh,
        "district_code": district_code,
        "housing_type": housing_type,
        "active_listing_count": total_active,
        "filtered_count": len(filtered),
        "median_asking_price_hkd": med_price,
        "median_asking_psf": med_psf,
        "median_tx_psf_30d": median_tx_psf_30d,
        "items": items,
    }


def get_compare_data(
    db: Session,
    items_spec: list[str],
    timeframe: str = "90D",
    smoothing: str = "30D",
    housing_type: str = "PRIVATE",
    include_demo: bool = False,
) -> dict[str, Any]:
    """Cross-district and cross-estate unified comparison (up to 6 items)."""
    sm = smoothing.upper()
    ht = housing_type.upper()

    parsed_items: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for raw in items_spec[:6]:
        if ":" not in raw:
            continue
        kind, code = raw.split(":", 1)
        kind = kind.strip().lower()
        code = code.strip()
        key = f"{kind}:{code}"
        if key in seen_keys:
            continue
        if kind == "district" and code in DISTRICT_BY_CODE:
            d = DISTRICT_BY_CODE[code]
            parsed_items.append(
                {
                    "key": key,
                    "kind": "district",
                    "code": d.code,
                    "label_zh": f"{d.name_zh} (全區)",
                    "sub_label": d.name_en,
                    "district_code": d.code,
                    "housing_type": ht,
                }
            )
            seen_keys.add(key)
        elif kind == "estate" and code in ESTATE_BY_CODE:
            e = ESTATE_BY_CODE[code]
            parsed_items.append(
                {
                    "key": key,
                    "kind": "estate",
                    "code": e.code,
                    "label_zh": e.name_zh,
                    "sub_label": f"{e.district_name_zh} · {'居屋' if e.housing_type == 'HOS' else '私樓'}",
                    "district_code": e.district_code,
                    "housing_type": e.housing_type,
                }
            )
            seen_keys.add(key)

    snaps_by_item: dict[str, list[DailyDistrictSnapshot]] = {}
    all_max_dates: list[date] = []

    for item in parsed_items:
        if item["kind"] == "district":
            stmt = select(DailyDistrictSnapshot).where(
                DailyDistrictSnapshot.district_code == item["code"],
                DailyDistrictSnapshot.sub_district_code == "__ALL__",
                DailyDistrictSnapshot.estate_code == "__ALL__",
                DailyDistrictSnapshot.housing_type == ht,
            )
        else:
            stmt = select(DailyDistrictSnapshot).where(
                DailyDistrictSnapshot.estate_code == item["code"],
            )
        if not include_demo:
            stmt = stmt.where(DailyDistrictSnapshot.is_demo.is_(False))
        rows = db.scalars(stmt.order_by(DailyDistrictSnapshot.snapshot_date.asc())).all()
        snaps_by_item[item["key"]] = rows
        if rows:
            all_max_dates.append(rows[-1].snapshot_date)

    max_dt = max(all_max_dates) if all_max_dates else None
    start_dt = _timeframe_start(max_dt, timeframe) if max_dt else None

    summary_rows: list[dict[str, Any]] = []
    by_date: dict[date, dict[str, DailyDistrictSnapshot]] = defaultdict(dict)

    tx_sig_attr = "rolling30_tx_psf" if sm == "30D" else "ma7_tx_psf"
    ask_sig_attr = "rolling30_asking_psf" if sm == "30D" else "ma7_asking_psf"

    db_estates_all = {e.estate_code: e for e in db.scalars(select(Estate)).all()}
    current_year = date.today().year

    def _compare_due_diligence(item_info: dict[str, Any]) -> dict[str, Any]:
        if item_info["kind"] == "estate":
            est_def = ESTATE_BY_CODE.get(item_info["code"])
            db_est = db_estates_all.get(item_info["code"])
            if not est_def:
                return {
                    "building_age": None,
                    "avg_mgmt_fee_psf": None,
                    "mgmt_fee_yoy_pct": None,
                    "renovation_status": None,
                    "haunted_alert_level": None,
                }
            dd = get_estate_due_diligence_defaults(est_def)
            return {
                "building_age": max(0, current_year - est_def.completion_year),
                "avg_mgmt_fee_psf": (
                    db_est.avg_mgmt_fee_psf
                    if db_est and db_est.avg_mgmt_fee_psf is not None
                    else dd["avg_mgmt_fee_psf"]
                ),
                "mgmt_fee_yoy_pct": (
                    db_est.mgmt_fee_yoy_pct
                    if db_est and db_est.mgmt_fee_yoy_pct is not None
                    else dd["mgmt_fee_yoy_pct"]
                ),
                "renovation_status": (
                    db_est.renovation_status
                    if db_est and db_est.renovation_status
                    else dd["renovation_status"]
                ),
                "haunted_alert_level": (
                    db_est.haunted_alert_level
                    if db_est and db_est.haunted_alert_level
                    else dd["haunted_alert_level"]
                ),
                "parking_spaces": (
                    db_est.parking_spaces
                    if db_est and db_est.parking_spaces is not None
                    else dd["parking_spaces"]
                ),
                "avg_parking_rent_hkd": (
                    db_est.avg_parking_rent_hkd
                    if db_est and db_est.avg_parking_rent_hkd is not None
                    else dd["avg_parking_rent_hkd"]
                ),
                "avg_parking_price_hkd": (
                    db_est.avg_parking_price_hkd
                    if db_est and (db_est.avg_parking_price_hkd is not None or db_est.parking_note)
                    else dd["avg_parking_price_hkd"]
                ),
                "parking_note": (
                    db_est.parking_note
                    if db_est and db_est.parking_note is not None
                    else dd["parking_note"]
                ),
                "parking_data_source": (
                    db_est.parking_data_source
                    if db_est and db_est.parking_data_source
                    else "REF"
                ),
                "parking_live_rent_count": (
                    db_est.parking_live_rent_count if db_est else 0
                ),
                "parking_live_sale_count": (
                    db_est.parking_live_sale_count if db_est else 0
                ),
                "parking_updated_at": (
                    db_est.parking_updated_at.isoformat()
                    if db_est and db_est.parking_updated_at
                    else None
                ),
            }
        # District aggregate averages
        dist_estates = [e for e in ESTATES if e.district_code == item_info["code"]]
        ages = [max(0, current_year - e.completion_year) for e in dist_estates]
        fees = []
        p_spaces_list = []
        p_rents_list = []
        p_prices_list = []
        for e in dist_estates:
            db_e = db_estates_all.get(e.code)
            dd_e = get_estate_due_diligence_defaults(e)
            f = db_e.avg_mgmt_fee_psf if (db_e and db_e.avg_mgmt_fee_psf is not None) else dd_e["avg_mgmt_fee_psf"]
            if f is not None:
                fees.append(float(f))
            ps = db_e.parking_spaces if (db_e and db_e.parking_spaces is not None) else dd_e["parking_spaces"]
            if ps is not None:
                p_spaces_list.append(int(ps))
            pr = db_e.avg_parking_rent_hkd if (db_e and db_e.avg_parking_rent_hkd is not None) else dd_e["avg_parking_rent_hkd"]
            if pr is not None:
                p_rents_list.append(int(pr))
            pp = db_e.avg_parking_price_hkd if (db_e and (db_e.avg_parking_price_hkd is not None or db_e.parking_note)) else dd_e["avg_parking_price_hkd"]
            if pp is not None:
                p_prices_list.append(int(pp))
        return {
            "building_age": round(sum(ages) / len(ages)) if ages else None,
            "avg_mgmt_fee_psf": round(sum(fees) / len(fees), 2) if fees else None,
            "mgmt_fee_yoy_pct": None,
            "renovation_status": None,
            "haunted_alert_level": None,
            "parking_spaces": sum(p_spaces_list) if p_spaces_list else None,
            "avg_parking_rent_hkd": round(sum(p_rents_list) / len(p_rents_list)) if p_rents_list else None,
            "avg_parking_price_hkd": round(sum(p_prices_list) / len(p_prices_list)) if p_prices_list else None,
            "parking_note": None,
        }

    for item in parsed_items:
        key = item["key"]
        rows = snaps_by_item.get(key, [])
        filtered = [r for r in rows if (start_dt is None or r.snapshot_date >= start_dt)]
        for r in filtered:
            by_date[r.snapshot_date][key] = r
        dd_cols = _compare_due_diligence(item)

        if not rows:
            summary_rows.append(
                {
                    **item,
                    **dd_cols,
                    "median_tx_psf": None,
                    "median_asking_psf": None,
                    "asking_spread_pct": None,
                    "change_7d_pct": None,
                    "change_30d_pct": None,
                    "change_90d_pct": None,
                    "tx_count_30d": 0,
                    "active_listing_count": 0,
                    "price_cut_ratio": 0.0,
                    "trend_direction": "FLAT",
                    "trend_label_zh": "暫無數據",
                }
            )
            continue

        latest = rows[-1]
        cur_tx = getattr(latest, tx_sig_attr) or latest.median_tx_psf
        cur_ask = getattr(latest, ask_sig_attr) or latest.median_asking_psf
        sig_attr = tx_sig_attr if getattr(latest, tx_sig_attr) is not None else ask_sig_attr
        cur_sig = getattr(latest, sig_attr)

        v7 = _find_value_near_date(rows, latest.snapshot_date - timedelta(days=7), sig_attr)
        v30 = _find_value_near_date(rows, latest.snapshot_date - timedelta(days=30), sig_attr)
        v90 = _find_value_near_date(rows, latest.snapshot_date - timedelta(days=89), sig_attr)
        c7 = pct_delta(cur_sig, v7)
        c30 = pct_delta(cur_sig, v30)
        c90 = pct_delta(cur_sig, v90)
        spread = pct_delta(cur_ask, cur_tx) if (cur_ask and cur_tx) else None
        direction, label_zh = classify_trend(c30)
        cutoff_30 = latest.snapshot_date - timedelta(days=29)
        tx_30 = sum(r.tx_count for r in rows if r.snapshot_date >= cutoff_30)

        summary_rows.append(
            {
                **item,
                **dd_cols,
                "median_tx_psf": cur_tx,
                "median_asking_psf": cur_ask,
                "asking_spread_pct": spread,
                "change_7d_pct": c7,
                "change_30d_pct": c30,
                "change_90d_pct": c90,
                "tx_count_30d": tx_30,
                "active_listing_count": latest.active_listing_count,
                "price_cut_ratio": latest.price_cut_ratio,
                "trend_direction": direction,
                "trend_label_zh": label_zh,
            }
        )

    # Compute first non-null baseline per item inside selected window for base-100 / % change indexing
    sorted_dates = sorted(by_date.keys())
    base_tx: dict[str, float] = {}
    base_ask: dict[str, float] = {}
    for dt in sorted_dates:
        day_map = by_date[dt]
        for item in parsed_items:
            k = item["key"]
            sp = day_map.get(k)
            if not sp:
                continue
            tx_v = getattr(sp, tx_sig_attr) or sp.median_tx_psf
            ask_v = getattr(sp, ask_sig_attr) or sp.median_asking_psf
            if k not in base_tx and tx_v and tx_v > 0:
                base_tx[k] = tx_v
            if k not in base_ask and ask_v and ask_v > 0:
                base_ask[k] = ask_v

    series: list[dict[str, Any]] = []
    for dt in sorted_dates:
        pt: dict[str, Any] = {"date": dt.isoformat()}
        day_map = by_date[dt]
        for item in parsed_items:
            k = item["key"]
            sp = day_map.get(k)
            tx_v = (getattr(sp, tx_sig_attr) or sp.median_tx_psf) if sp else None
            ask_v = (getattr(sp, ask_sig_attr) or sp.median_asking_psf) if sp else None
            pt[f"{k}_tx_psf"] = sp.median_tx_psf if sp else None
            pt[f"{k}_asking_psf"] = sp.median_asking_psf if sp else None
            pt[f"{k}_rolling30_tx_psf"] = sp.rolling30_tx_psf if sp else None
            pt[f"{k}_rolling30_asking_psf"] = sp.rolling30_asking_psf if sp else None
            pt[f"{k}_ma7_tx_psf"] = sp.ma7_tx_psf if sp else None
            pt[f"{k}_ma7_asking_psf"] = sp.ma7_asking_psf if sp else None
            pt[f"{k}_tx_pct"] = (
                round(((tx_v - base_tx[k]) / base_tx[k]) * 100.0, 2)
                if (tx_v is not None and k in base_tx)
                else None
            )
            pt[f"{k}_ask_pct"] = (
                round(((ask_v - base_ask[k]) / base_ask[k]) * 100.0, 2)
                if (ask_v is not None and k in base_ask)
                else None
            )
        series.append(pt)

    return {
        "timeframe": timeframe.upper(),
        "smoothing": sm,
        "housing_type": ht,
        "items": summary_rows,
        "series": series,
        "catalog": {
            "districts": [
                {"code": d.code, "name_zh": d.name_zh, "name_en": d.name_en}
                for d in DISTRICTS
            ],
            "estates": [
                {
                    "code": e.code,
                    "name_zh": e.name_zh,
                    "name_en": e.name_en,
                    "district_code": e.district_code,
                    "district_name_zh": e.district_name_zh,
                    "housing_type": e.housing_type,
                }
                for e in ESTATES
            ],
        },
    }


def export_snapshots_csv(
    db: Session,
    district_code: str | None = None,
    housing_type: str | None = None,
    include_demo: bool = False,
) -> str:
    stmt = select(DailyDistrictSnapshot).order_by(
        DailyDistrictSnapshot.snapshot_date.desc(),
        DailyDistrictSnapshot.district_code.asc(),
        DailyDistrictSnapshot.estate_code.asc(),
    )
    if not include_demo:
        stmt = stmt.where(DailyDistrictSnapshot.is_demo.is_(False))
    if district_code:
        stmt = stmt.where(DailyDistrictSnapshot.district_code == district_code)
    if housing_type:
        stmt = stmt.where(DailyDistrictSnapshot.housing_type == housing_type.upper())

    rows = db.scalars(stmt).all()
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf)
    writer.writerow(
        [
            "日期 (snapshot_date)",
            "分區代碼 (district_code)",
            "分區名稱 (district_name)",
            "子分區 (sub_district)",
            "屋苑代碼 (estate_code)",
            "屋苑名稱 (estate_name)",
            "類別 (housing_type)",
            "成交實呎中位數 (median_tx_psf)",
            "7日移動平均成交呎價 (ma7_tx_psf)",
            "單日成交宗數 (tx_count)",
            "放盤叫價實呎中位數 (median_asking_psf)",
            "7日移動平均叫價呎價 (ma7_asking_psf)",
            "活躍放盤量 (active_listing_count)",
            "減價盤數量 (price_cut_count)",
            "減價盤比例% (price_cut_ratio)",
            "模擬數據標記 (is_demo)",
        ]
    )
    for r in rows:
        d_def = DISTRICT_BY_CODE.get(r.district_code)
        e_def = ESTATE_BY_CODE.get(r.estate_code)
        writer.writerow(
            [
                r.snapshot_date.isoformat(),
                r.district_code,
                d_def.name_zh if d_def else r.district_code,
                r.sub_district_code,
                r.estate_code,
                e_def.name_zh if e_def else ("全區合計" if r.estate_code == "__ALL__" else r.estate_code),
                r.housing_type,
                r.median_tx_psf or "",
                r.ma7_tx_psf or "",
                r.tx_count,
                r.median_asking_psf or "",
                r.ma7_asking_psf or "",
                r.active_listing_count,
                r.price_cut_count,
                r.price_cut_ratio,
                int(r.is_demo),
            ]
        )
    return buf.getvalue()
