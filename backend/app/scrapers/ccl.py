from __future__ import annotations

import asyncio
import re
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal, ensure_schema_migrations
from app.models import CCLIndexHistory, CclSubIndexHistory
from app.services.ingestion import now_hkt
from scrapers.browser import create_http_client

CCL_INDEX_PAGE_URL = "https://hk.centanet.com/CCI/index"
CCL_API_URL = "https://hk.centanet.com/CCI/api/Index/CCL"
CCL_CHART_URL = "https://hk.centanet.com/CCI/api/Index/CCLChart"
MAX_WEEKS_TO_STORE = 156  # ~3 years of weekly history


def _parse_date_str(val: str | None) -> date | None:
    if not val:
        return None
    m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", str(val))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        return round(f, 2) if f > 0 else None
    except (TypeError, ValueError):
        return None


def _to_signed_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        return round(float(val), 2)
    except (TypeError, ValueError):
        return None


def _back_calc_prev(curr: float | None, wow_pct: float | None) -> float | None:
    if curr is None or wow_pct is None:
        return None
    denom = 1.0 + (wow_pct / 100.0)
    if denom <= 0:
        return None
    return round(curr / denom, 2)


async def fetch_ccl_sub_indices() -> tuple[list[dict[str, Any]], dict[str, float | None]]:
    """Fetch weekly 8-sub-index CCL history from Centaline CCI APIs."""
    headers = {
        "Referer": CCL_INDEX_PAGE_URL,
        "Origin": "https://hk.centanet.com",
    }
    async with create_http_client(headers) as client:
        chart_resp = await client.get(CCL_CHART_URL)
        chart_resp.raise_for_status()
        raw = chart_resp.json().get("rawData") or {}

        ccl_resp = await client.get(CCL_API_URL)
        ccl_resp.raise_for_status()
        latest_payload = ccl_resp.json() or {}

    dates = raw.get("realContractEndDate") or raw.get("times") or []
    ccl_arr = raw.get("ccl") or []
    hk_arr = raw.get("cclHK") or raw.get("cclHKI") or []
    kln_arr = raw.get("cclKLN") or []
    nte_arr = raw.get("cclNTE") or []
    ntw_arr = raw.get("cclNTW") or []

    by_week: dict[date, dict[str, Any]] = {}
    for idx, raw_dt in enumerate(dates):
        wk = _parse_date_str(raw_dt)
        if not wk:
            continue
        ccl_v = _to_float(ccl_arr[idx]) if idx < len(ccl_arr) else None
        if ccl_v is None:
            continue
        by_week[wk] = {
            "week_date": wk,
            "ccl": ccl_v,
            "ccl_mass": None,
            "ccl_small_mid": None,
            "ccl_large": None,
            "ccl_hki": _to_float(hk_arr[idx]) if idx < len(hk_arr) else None,
            "ccl_kln": _to_float(kln_arr[idx]) if idx < len(kln_arr) else None,
            "ccl_nte": _to_float(nte_arr[idx]) if idx < len(nte_arr) else None,
            "ccl_ntw": _to_float(ntw_arr[idx]) if idx < len(ntw_arr) else None,
        }

    # Merge the latest week's complete 8 sub-indices from /api/Index/CCL
    latest_wow_map: dict[str, float | None] = {}
    ccl_obj = latest_payload.get("ccl") or {}
    ccl_chart_dates = (ccl_obj.get("chartData") or {}).get("date") or []
    latest_wk: date | None = None
    if ccl_chart_dates:
        latest_wk = _parse_date_str(ccl_chart_dates[-1])
    if latest_wk is None and by_week:
        latest_wk = max(by_week.keys())
    if latest_wk is None:
        latest_wk = _parse_date_str(ccl_obj.get("publishDate"))

    field_api_map = (
        ("ccl", "ccl"),
        ("ccl_mass", "estate"),
        ("ccl_small_mid", "normal"),
        ("ccl_large", "big"),
        ("ccl_hki", "hk"),
        ("ccl_kln", "kln"),
        ("ccl_nte", "nte"),
        ("ccl_ntw", "ntw"),
    )

    if latest_wk is not None:
        latest_row = by_week.setdefault(
            latest_wk,
            {
                "week_date": latest_wk,
                "ccl": _to_float(ccl_obj.get("index")) or 0.0,
                "ccl_mass": None,
                "ccl_small_mid": None,
                "ccl_large": None,
                "ccl_hki": None,
                "ccl_kln": None,
                "ccl_nte": None,
                "ccl_ntw": None,
            },
        )
        for db_field, api_key in field_api_map:
            obj = latest_payload.get(api_key)
            if not isinstance(obj, dict):
                continue
            val = _to_float(obj.get("index"))
            wow = _to_signed_float(obj.get("trendChangeWeek"))
            if val is not None:
                latest_row[db_field] = val
            latest_wow_map[db_field] = wow

        # Back-calculate the prior week's Mass / SmallMid / Large from WoW % so WoW deltas match exactly
        sorted_wks = sorted(by_week.keys())
        if len(sorted_wks) >= 2 and sorted_wks[-1] == latest_wk:
            prev_row = by_week[sorted_wks[-2]]
            for db_field in ("ccl_mass", "ccl_small_mid", "ccl_large"):
                if prev_row.get(db_field) is None:
                    prev_val = _back_calc_prev(
                        latest_row.get(db_field), latest_wow_map.get(db_field)
                    )
                    if prev_val is not None:
                        prev_row[db_field] = prev_val

    ordered = [by_week[k] for k in sorted(by_week.keys())]
    if len(ordered) > MAX_WEEKS_TO_STORE + 1:
        ordered = ordered[-(MAX_WEEKS_TO_STORE + 1) :]
    return ordered, latest_wow_map


def _compute_down_count(
    curr: dict[str, Any],
    prev: dict[str, Any] | None,
    explicit_wow: dict[str, float | None] | None = None,
) -> int:
    all_fields = (
        "ccl",
        "ccl_mass",
        "ccl_small_mid",
        "ccl_large",
        "ccl_hki",
        "ccl_kln",
        "ccl_nte",
        "ccl_ntw",
    )

    if explicit_wow and all(explicit_wow.get(f) is not None for f in all_fields):
        return sum(1 for f in all_fields if (explicit_wow.get(f) or 0.0) < 0)

    if prev is None:
        return 0

    full_comparable = [
        f for f in all_fields if curr.get(f) is not None and prev.get(f) is not None
    ]
    if len(full_comparable) == 8:
        return sum(1 for f in full_comparable if float(curr[f]) < float(prev[f]))

    # Historical weeks from CCLChart contain the 5 core series (CCL + 4 regional indices).
    core_fields = ("ccl", "ccl_hki", "ccl_kln", "ccl_nte", "ccl_ntw")
    core_comp = [
        f for f in core_fields if curr.get(f) is not None and prev.get(f) is not None
    ]
    if not core_comp:
        return 0
    core_down = sum(1 for f in core_comp if float(curr[f]) < float(prev[f]))
    if len(core_comp) == 5:
        if core_down == 5:
            return 8
        if core_down == 0:
            return 0
        return min(7, max(1, round((core_down / 5.0) * 8.0)))
    return core_down


def upsert_ccl_sub_indices(
    db: Session,
    rows: list[dict[str, Any]],
    latest_wow_map: dict[str, float | None],
) -> int:
    if not rows:
        return 0

    existing = {
        r.week_date: r for r in db.scalars(select(CclSubIndexHistory)).all()
    }
    ts = now_hkt()

    # Merge any existing stored mass/small_mid/large values before computing down_count
    merged_rows: list[dict[str, Any]] = []
    for item in rows:
        wk = item["week_date"]
        ex = existing.get(wk)
        merged = dict(item)
        if ex:
            for f in (
                "ccl_mass",
                "ccl_small_mid",
                "ccl_large",
                "ccl_hki",
                "ccl_kln",
                "ccl_nte",
                "ccl_ntw",
            ):
                if merged.get(f) is None and getattr(ex, f, None) is not None:
                    merged[f] = getattr(ex, f)
        merged_rows.append(merged)

    affected = 0
    latest_idx = len(merged_rows) - 1
    for i, item in enumerate(merged_rows):
        prev = merged_rows[i - 1] if i > 0 else None
        explicit = latest_wow_map if i == latest_idx else None
        down_count = _compute_down_count(item, prev, explicit_wow=explicit)

        # Keep only up to MAX_WEEKS_TO_STORE
        if len(merged_rows) > MAX_WEEKS_TO_STORE and i == 0:
            continue

        wk = item["week_date"]
        row = existing.get(wk)
        if row:
            changed = (
                row.ccl != item["ccl"]
                or row.ccl_mass != item["ccl_mass"]
                or row.ccl_small_mid != item["ccl_small_mid"]
                or row.ccl_large != item["ccl_large"]
                or row.ccl_hki != item["ccl_hki"]
                or row.ccl_kln != item["ccl_kln"]
                or row.ccl_nte != item["ccl_nte"]
                or row.ccl_ntw != item["ccl_ntw"]
                or row.down_count != down_count
            )
            if changed:
                row.ccl = item["ccl"]
                row.ccl_mass = item["ccl_mass"]
                row.ccl_small_mid = item["ccl_small_mid"]
                row.ccl_large = item["ccl_large"]
                row.ccl_hki = item["ccl_hki"]
                row.ccl_kln = item["ccl_kln"]
                row.ccl_nte = item["ccl_nte"]
                row.ccl_ntw = item["ccl_ntw"]
                row.down_count = down_count
                row.updated_at = ts
                affected += 1
        else:
            db.add(
                CclSubIndexHistory(
                    week_date=wk,
                    ccl=item["ccl"],
                    ccl_mass=item["ccl_mass"],
                    ccl_small_mid=item["ccl_small_mid"],
                    ccl_large=item["ccl_large"],
                    ccl_hki=item["ccl_hki"],
                    ccl_kln=item["ccl_kln"],
                    ccl_nte=item["ccl_nte"],
                    ccl_ntw=item["ccl_ntw"],
                    down_count=down_count,
                    updated_at=ts,
                )
            )
            affected += 1

    # Also keep ccl_index_history synced for the latest week's headline series
    if merged_rows:
        latest = merged_rows[-1]
        prev = merged_rows[-2] if len(merged_rows) >= 2 else None
        wk = latest["week_date"]
        ccl_hist_map = (
            ("CCL", "ccl"),
            ("CCL_MASS", "ccl_mass"),
            ("CCL_HK_ISLAND", "ccl_hki"),
            ("CCL_KOWLOON", "ccl_kln"),
            ("CCL_NT_EAST", "ccl_nte"),
            ("CCL_NT_WEST", "ccl_ntw"),
        )
        for idx_type, field in ccl_hist_map:
            val = latest.get(field)
            if val is None:
                continue
            wow = latest_wow_map.get(field)
            if wow is None and prev and prev.get(field):
                wow = round(((val - prev[field]) / prev[field]) * 100.0, 2)
            existing_ccl = db.scalars(
                select(CCLIndexHistory).where(
                    CCLIndexHistory.week_date == wk,
                    CCLIndexHistory.index_type == idx_type,
                )
            ).first()
            if existing_ccl:
                existing_ccl.index_value = val
                existing_ccl.wow_change_pct = wow
                existing_ccl.is_demo = False
                existing_ccl.scraped_at = ts
            else:
                db.add(
                    CCLIndexHistory(
                        week_date=wk,
                        index_type=idx_type,
                        index_value=val,
                        wow_change_pct=wow,
                        is_demo=False,
                        scraped_at=ts,
                    )
                )

    db.commit()
    return affected


async def scrape_ccl_sub_indices(db: Session | None = None) -> dict[str, Any]:
    """Scrape all 8 Centaline CCL sub-indices and upsert into ccl_sub_index_history."""
    owns_session = db is None
    if db is None:
        ensure_schema_migrations()
        db = SessionLocal()

    try:
        rows, latest_wow_map = await fetch_ccl_sub_indices()
        upserted = upsert_ccl_sub_indices(db, rows, latest_wow_map)
        all_rows = db.scalars(
            select(CclSubIndexHistory).order_by(CclSubIndexHistory.week_date.asc())
        ).all()
        latest = all_rows[-1] if all_rows else None
        return {
            "source": "ccl_sub_indices",
            "fetched": len(rows),
            "upserted": upserted,
            "total_in_db": len(all_rows),
            "latest_week": latest.week_date.isoformat() if latest else None,
            "latest_ccl": latest.ccl if latest else None,
            "latest_down_count": latest.down_count if latest else None,
        }
    finally:
        if owns_session:
            db.close()


if __name__ == "__main__":
    print(asyncio.run(scrape_ccl_sub_indices()))
