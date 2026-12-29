from __future__ import annotations

import asyncio
import re
from typing import Any

from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal, ensure_schema_migrations
from app.models import LandRegistryMonthly
from app.services.ingestion import now_hkt
from scrapers.browser import create_http_client

LANDREG_BASE = "https://www.landreg.gov.hk"
LANDREG_MONTHLY_HTML = f"{LANDREG_BASE}/en/monthly/monthly.htm"
LANDREG_T2_URL = f"{LANDREG_BASE}/json/monthly_stat/monthly/t2.json"
LANDREG_T3_URL = f"{LANDREG_BASE}/json/monthly_stat/monthly/t3.json"


def _parse_int(val: Any) -> int | None:
    if val is None:
        return None
    cleaned = re.sub(r"[^0-9\-]", "", str(val))
    if not cleaned or cleaned == "-":
        return None
    try:
        return int(cleaned)
    except ValueError:
        return None


def _parse_float(val: Any) -> float | None:
    if val is None:
        return None
    cleaned = re.sub(r"[^0-9.\-+]", "", str(val))
    if not cleaned or cleaned in ("-", "+", "."):
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _prev_month(year: int, month: int) -> tuple[int, int]:
    if month == 1:
        return year - 1, 12
    return year, month - 1


def _extract_asp_from_t2(t2_rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Parse monthly ASP Building Units count, consideration ($M), and official MoM % from t2.json."""
    months: dict[str, dict[str, Any]] = {}
    mom_row: dict[str, Any] | None = None

    for row in t2_rows:
        desc = str(row.get("Description") or "")
        if "ASP Building Units" not in desc:
            continue
        yr = _parse_int(row.get("Year"))
        mo = _parse_int(row.get("Month"))
        if not yr or not mo:
            continue
        is_cmp = str(row.get("Increase (+) or Decrease (-) as compared with") or "").lower() == "true"
        if is_cmp:
            # Keep the most recent comparison row (comparing latest month vs previous month)
            if mom_row is None or (yr, mo) > (mom_row["year"], mom_row["month"]):
                mom_row = {
                    "year": yr,
                    "month": mo,
                    "mom_count_pct": _parse_float(row.get("Percentage of Unit")),
                    "mom_value_pct": _parse_float(row.get("Percentage of Consideration")),
                }
            continue

        cnt = _parse_int(row.get("Units"))
        val_m = _parse_float(row.get("Consideration (nearest $ million)"))
        if cnt is None or val_m is None or cnt <= 0:
            continue
        key = f"{yr:04d}-{mo:02d}"
        months[key] = {
            "month": key,
            "year": yr,
            "month_num": mo,
            "total_asp_count": cnt,
            "total_asp_value_hkd_m": round(val_m, 2),
            "avg_deal_hkd_m": round(val_m / cnt, 3),
            "mom_count_pct": None,
            "mom_value_pct": None,
        }

    # Attach official MoM % to the latest month in this t2 snapshot
    if months and mom_row:
        latest_key = max(months.keys())
        latest = months[latest_key]
        prev_y, prev_m = _prev_month(latest["year"], latest["month_num"])
        if mom_row["year"] == prev_y and mom_row["month"] == prev_m:
            latest["mom_count_pct"] = mom_row["mom_count_pct"]
            latest["mom_value_pct"] = mom_row["mom_value_pct"]

    return months


def _parse_html_fallback(html: str) -> dict[str, dict[str, Any]]:
    """Fallback static HTML parser if Land Registry ever renders tables inline."""
    soup = BeautifulSoup(html, "lxml")
    results: dict[str, dict[str, Any]] = {}
    text = soup.get_text(" ", strip=True)
    m = re.search(
        r"(\d{4})\s*[/\-]\s*(\d{1,2}).*?Building Units.*?([\d,]+).*?([\d,]+)",
        text,
        re.IGNORECASE,
    )
    if m:
        yr, mo = int(m.group(1)), int(m.group(2))
        cnt = _parse_int(m.group(3))
        val_m = _parse_float(m.group(4))
        if cnt and val_m and cnt > 0:
            key = f"{yr:04d}-{mo:02d}"
            results[key] = {
                "month": key,
                "year": yr,
                "month_num": mo,
                "total_asp_count": cnt,
                "total_asp_value_hkd_m": round(val_m, 2),
                "avg_deal_hkd_m": round(val_m / cnt, 3),
                "mom_count_pct": None,
                "mom_value_pct": None,
            }
    return results


async def fetch_land_registry_monthly(lookback_months: int = 12) -> list[dict[str, Any]]:
    """Fetch official Land Registry monthly ASP statistics via httpx (no Playwright)."""
    records: dict[str, dict[str, Any]] = {}
    res_counts_by_month: dict[str, int] = {}

    async with create_http_client({"Referer": LANDREG_MONTHLY_HTML}) as client:
        # 1. Latest month + comparison t2.json
        try:
            r_t2 = await client.get(LANDREG_T2_URL)
            r_t2.raise_for_status()
            parsed = _extract_asp_from_t2(r_t2.json())
            records.update(parsed)
        except Exception:
            # Fallback to static HTML page
            r_html = await client.get(LANDREG_MONTHLY_HTML)
            if r_html.status_code == 200:
                records.update(_parse_html_fallback(r_html.text))

        # 2. Residential building units monthly count from t3.json (13 months)
        try:
            r_t3 = await client.get(LANDREG_T3_URL)
            if r_t3.status_code == 200:
                for row in r_t3.json():
                    yr = _parse_int(row.get("Year"))
                    mo = _parse_int(row.get("Month"))
                    res_cnt = _parse_int(
                        row.get("Number of ASP for Residential Building Units")
                    )
                    if yr and mo and res_cnt is not None:
                        res_counts_by_month[f"{yr:04d}-{mo:02d}"] = res_cnt
        except Exception:
            pass

        # 3. Optionally backfill up to lookback_months of prior monthly t2.json files
        if records:
            latest_key = max(records.keys())
            cur_y = int(latest_key[:4])
            cur_m = int(latest_key[5:7])
            for _ in range(max(0, lookback_months - 1)):
                cur_y, cur_m = _prev_month(cur_y, cur_m)
                key = f"{cur_y:04d}-{cur_m:02d}"
                if key in records and records[key].get("mom_count_pct") is not None:
                    continue
                slug = f"{cur_m:02d}{cur_y % 100:02d}"
                try:
                    rr = await client.get(f"{LANDREG_BASE}/json/monthly_stat/{slug}/t2.json")
                    if rr.status_code == 200:
                        hist_parsed = _extract_asp_from_t2(rr.json())
                        for mk, mv in hist_parsed.items():
                            if mk not in records:
                                records[mk] = mv
                            elif records[mk].get("mom_count_pct") is None and mv.get("mom_count_pct") is not None:
                                records[mk]["mom_count_pct"] = mv["mom_count_pct"]
                                records[mk]["mom_value_pct"] = mv["mom_value_pct"]
                except Exception:
                    continue

    ordered_keys = sorted(records.keys())
    out: list[dict[str, Any]] = []
    for idx, mk in enumerate(ordered_keys):
        item = dict(records[mk])
        item["res_asp_count"] = res_counts_by_month.get(mk)
        item["res_asp_value_hkd_m"] = None

        # Compute MoM % from adjacent month if not directly provided
        if idx > 0:
            prev_mk = ordered_keys[idx - 1]
            py, pm = int(prev_mk[:4]), int(prev_mk[5:7])
            cy, cm = int(mk[:4]), int(mk[5:7])
            expected_py, expected_pm = _prev_month(cy, cm)
            if (py, pm) == (expected_py, expected_pm):
                prev_item = records[prev_mk]
                if item.get("mom_count_pct") is None and prev_item["total_asp_count"] > 0:
                    item["mom_count_pct"] = round(
                        ((item["total_asp_count"] - prev_item["total_asp_count"]) / prev_item["total_asp_count"])
                        * 100.0,
                        1,
                    )
                if item.get("mom_value_pct") is None and prev_item["total_asp_value_hkd_m"] > 0:
                    item["mom_value_pct"] = round(
                        ((item["total_asp_value_hkd_m"] - prev_item["total_asp_value_hkd_m"]) / prev_item["total_asp_value_hkd_m"])
                        * 100.0,
                        1,
                    )
        out.append(item)

    return out


def upsert_land_registry_rows(db: Session, rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    existing = {
        r.month: r for r in db.scalars(select(LandRegistryMonthly)).all()
    }
    ts = now_hkt()
    affected = 0
    for item in rows:
        mo = item["month"]
        row = existing.get(mo)
        if row:
            changed = (
                row.total_asp_count != item["total_asp_count"]
                or row.total_asp_value_hkd_m != item["total_asp_value_hkd_m"]
                or row.res_asp_count != item.get("res_asp_count")
                or row.avg_deal_hkd_m != item["avg_deal_hkd_m"]
                or row.mom_count_pct != item.get("mom_count_pct")
                or row.mom_value_pct != item.get("mom_value_pct")
            )
            if changed:
                row.total_asp_count = item["total_asp_count"]
                row.total_asp_value_hkd_m = item["total_asp_value_hkd_m"]
                row.res_asp_count = item.get("res_asp_count")
                row.res_asp_value_hkd_m = item.get("res_asp_value_hkd_m")
                row.avg_deal_hkd_m = item["avg_deal_hkd_m"]
                row.mom_count_pct = item.get("mom_count_pct")
                row.mom_value_pct = item.get("mom_value_pct")
                row.updated_at = ts
                affected += 1
        else:
            db.add(
                LandRegistryMonthly(
                    month=mo,
                    total_asp_count=item["total_asp_count"],
                    total_asp_value_hkd_m=item["total_asp_value_hkd_m"],
                    res_asp_count=item.get("res_asp_count"),
                    res_asp_value_hkd_m=item.get("res_asp_value_hkd_m"),
                    avg_deal_hkd_m=item["avg_deal_hkd_m"],
                    mom_count_pct=item.get("mom_count_pct"),
                    mom_value_pct=item.get("mom_value_pct"),
                    updated_at=ts,
                )
            )
            affected += 1
    db.commit()
    return affected


async def scrape_land_registry(db: Session | None = None) -> dict[str, Any]:
    """Scrape Hong Kong Land Registry monthly ASP volume & consideration."""
    owns_session = db is None
    if db is None:
        ensure_schema_migrations()
        db = SessionLocal()

    try:
        rows = await fetch_land_registry_monthly(lookback_months=12)
        upserted = upsert_land_registry_rows(db, rows)
        all_rows = db.scalars(
            select(LandRegistryMonthly).order_by(LandRegistryMonthly.month.asc())
        ).all()
        latest = all_rows[-1] if all_rows else None
        return {
            "source": "land_registry",
            "fetched": len(rows),
            "upserted": upserted,
            "total_in_db": len(all_rows),
            "latest_month": latest.month if latest else None,
            "total_asp_count": latest.total_asp_count if latest else None,
            "total_asp_value_hkd_m": latest.total_asp_value_hkd_m if latest else None,
            "avg_deal_hkd_m": latest.avg_deal_hkd_m if latest else None,
            "mom_count_pct": latest.mom_count_pct if latest else None,
            "mom_value_pct": latest.mom_value_pct if latest else None,
        }
    finally:
        if owns_session:
            db.close()


if __name__ == "__main__":
    print(asyncio.run(scrape_land_registry()))
