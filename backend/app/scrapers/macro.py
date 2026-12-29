from __future__ import annotations

import asyncio
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal, ensure_schema_migrations
from app.models import MacroRateHistory
from app.services.ingestion import now_hkt
from scrapers.browser import create_http_client

HKT = ZoneInfo(settings.tz)

# Official HKMA Daily Monetary Statistics API (updated every HK banking day with hibor_fixing_1m)
HKMA_DAILY_HIBOR_API_URL = (
    "https://api.hkma.gov.hk/public/market-data-and-statistics/"
    "daily-monetary-statistics/daily-figures-interbank-liquidity"
    "?pagesize=300"
)
# Official HKMA Monthly Statistical Bulletin (used only as historical backfill beyond daily API window)
HKMA_MONTHLY_HIBOR_API_URL = (
    "https://api.hkma.gov.hk/public/market-data-and-statistics/"
    "monthly-statistical-bulletin/er-ir/hk-interbank-ir-daily"
    "?segment=hibor.fixing&pagesize=300"
)
# Official HKAB JSON API (same-day 11:15 HKT fixing fallback)
HKAB_HIBOR_API_URL = "https://www.hkab.org.hk/api/hibor"

# Official HSBC Hong Kong Best Lending Rate (細P) live history page
HSBC_PRIME_RATE_URL = (
    "https://www.hsbc.com.hk/investments/market-information/hk/lending-rate/"
)

YAHOO_HSI_CHART_URL = (
    "https://query1.finance.yahoo.com/v8/finance/chart/%5EHSI?range=1y&interval=1d"
)

# Standard HK spread conventions when computing 大P & H-plan cap dynamically from HSBC 細P
PRIME_LARGE_SPREAD = 0.25    # 大P = 細P + 0.25% (e.g. 5.125% -> 5.375%)
H_PLAN_CAP_DISCOUNT = 1.375  # Common market H-plan cap = 細P - 1.375% (e.g. 5.125% -> 3.75%)

# Fallback seed only if both live HSBC fetch and DB have no Prime rate yet
DEFAULT_PRIME_SMALL = 5.125
DEFAULT_PRIME_LARGE = 5.375
DEFAULT_EFFECTIVE_H_CAP = 3.75
DEFAULT_LAST_PRIME_CHANGE_DATE = date(2026, 12, 11)
DEFAULT_LAST_PRIME_CHANGE_BPS = 13  # +0.125%


async def fetch_hkma_hibor_1m() -> dict[date, float]:
    """Fetch 365+ days of daily 1-Month HIBOR dynamically from HKMA Daily API + HKAB fallback."""
    out: dict[date, float] = {}
    async with create_http_client() as client:
        # 1. Historical base from monthly bulletin (covers older dates cleanly)
        try:
            resp_m = await client.get(HKMA_MONTHLY_HIBOR_API_URL)
            if resp_m.status_code == 200:
                records = (resp_m.json().get("result") or {}).get("records") or []
                for rec in records:
                    raw_dt = rec.get("end_of_day")
                    val = rec.get("ir_1m")
                    if not raw_dt or val is None:
                        continue
                    try:
                        dt = date.fromisoformat(str(raw_dt)[:10])
                        fval = round(float(val), 4)
                        if fval >= 0:
                            out[dt] = fval
                    except (TypeError, ValueError):
                        continue
        except Exception:
            pass

        # 2. Live daily series from HKMA Daily Monetary Statistics (overrides / extends through latest banking day)
        resp_d = await client.get(HKMA_DAILY_HIBOR_API_URL)
        resp_d.raise_for_status()
        daily_records = (resp_d.json().get("result") or {}).get("records") or []
        for rec in daily_records:
            raw_dt = rec.get("end_of_date")
            val = rec.get("hibor_fixing_1m")
            if not raw_dt or val is None:
                continue
            try:
                dt = date.fromisoformat(str(raw_dt)[:10])
                fval = round(float(val), 4)
                if fval >= 0:
                    out[dt] = fval
            except (TypeError, ValueError):
                continue

        # 3. Same-day HKAB official fixing check (for today / previous 2 days if HKMA hasn't posted yet)
        today_hkt = now_hkt().date()
        for delta in range(0, 3):
            probe_dt = today_hkt - timedelta(days=delta)
            if probe_dt in out:
                break
            try:
                r_hkab = await client.get(
                    HKAB_HIBOR_API_URL,
                    params={"year": probe_dt.year, "month": probe_dt.month, "day": probe_dt.day},
                )
                if r_hkab.status_code == 200:
                    payload = r_hkab.json()
                    val_1m = payload.get("1 Month")
                    if val_1m is not None:
                        fval = round(float(val_1m), 4)
                        if fval >= 0:
                            out[probe_dt] = fval
                            break
            except Exception:
                continue

    return out


async def fetch_live_prime_rate() -> dict[str, Any] | None:
    """Dynamically fetch HSBC HK Best Lending Rate (細P) & last change date/bps from HSBC's official table."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    }
    async with create_http_client(headers) as client:
        resp = await client.get(HSBC_PRIME_RATE_URL)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

    parsed_rows: list[tuple[date, float]] = []
    seen_dates: set[date] = set()
    for tr in soup.select("table tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.select("th, td")]
        if len(cells) < 2:
            continue
        raw_dt, raw_rate = cells[0], cells[1]
        m_rate = re.search(r"(\d+(?:\.\d+)?)\s*%", raw_rate)
        if not m_rate:
            continue
        dt: date | None = None
        for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%d/%m/%Y"):
            try:
                dt = datetime.strptime(raw_dt.strip(), fmt).date()
                break
            except ValueError:
                continue
        if dt is None or dt in seen_dates:
            continue
        try:
            rate_val = round(float(m_rate.group(1)), 3)
        except ValueError:
            continue
        if 2.0 <= rate_val <= 15.0:
            seen_dates.add(dt)
            parsed_rows.append((dt, rate_val))

    if not parsed_rows:
        return None

    parsed_rows.sort(key=lambda x: x[0], reverse=True)
    latest_dt, latest_prime = parsed_rows[0]
    bps_change: int | None = None
    if len(parsed_rows) >= 2:
        prev_prime = parsed_rows[1][1]
        bps_change = int(round((latest_prime - prev_prime) * 100))

    return {
        "prime_small": latest_prime,
        "prime_large": round(latest_prime + PRIME_LARGE_SPREAD, 3),
        "effective_h_cap": round(latest_prime - H_PLAN_CAP_DISCOUNT, 3),
        "last_prime_change_date": latest_dt,
        "last_prime_change_bps": bps_change,
    }


async def fetch_hsi_daily_close() -> dict[date, float]:
    """Fetch last 1Y daily Hang Seng Index (^HSI) closes from Yahoo Finance chart API."""
    out: dict[date, float] = {}
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json,text/plain,*/*",
    }
    async with create_http_client(headers) as client:
        resp = await client.get(YAHOO_HSI_CHART_URL)
        resp.raise_for_status()
        payload = resp.json()
        results = (payload.get("chart") or {}).get("result") or []
        if not results:
            return out
        series = results[0]
        timestamps = series.get("timestamp") or []
        quotes = (series.get("indicators") or {}).get("quote") or []
        closes = quotes[0].get("close") or [] if quotes else []
        for ts, cl in zip(timestamps, closes):
            if ts is None or cl is None:
                continue
            try:
                dt = datetime.fromtimestamp(int(ts), tz=timezone.utc).astimezone(HKT).date()
                fval = round(float(cl), 2)
                if fval > 1000:
                    out[dt] = fval
            except (TypeError, ValueError, OSError):
                continue
    return out


def _resolve_prime_meta(db: Session, live_prime: dict[str, Any] | None) -> dict[str, Any]:
    """Merge live HSBC Prime Rate with persisted DB overrides (auto-updates whenever Prime changes)."""
    latest_prime_row = db.scalars(
        select(MacroRateHistory)
        .where(
            (MacroRateHistory.prime_small.is_not(None))
            | (MacroRateHistory.effective_h_cap.is_not(None))
        )
        .order_by(desc(MacroRateHistory.record_date))
        .limit(1)
    ).first()

    if live_prime:
        # If HSBC's live Prime rate matches DB, preserve any manual prime_large / effective_h_cap override
        if (
            latest_prime_row
            and latest_prime_row.prime_small is not None
            and abs(latest_prime_row.prime_small - live_prime["prime_small"]) < 1e-4
        ):
            return {
                "prime_small": live_prime["prime_small"],
                "prime_large": latest_prime_row.prime_large
                if latest_prime_row.prime_large is not None
                else live_prime["prime_large"],
                "effective_h_cap": latest_prime_row.effective_h_cap
                if latest_prime_row.effective_h_cap is not None
                else live_prime["effective_h_cap"],
                "last_prime_change_date": live_prime["last_prime_change_date"],
                "last_prime_change_bps": live_prime["last_prime_change_bps"],
            }
        # Prime rate changed (or first run) — use freshly scraped live values
        return live_prime

    if latest_prime_row:
        return {
            "prime_small": latest_prime_row.prime_small
            if latest_prime_row.prime_small is not None
            else DEFAULT_PRIME_SMALL,
            "prime_large": latest_prime_row.prime_large
            if latest_prime_row.prime_large is not None
            else DEFAULT_PRIME_LARGE,
            "effective_h_cap": latest_prime_row.effective_h_cap
            if latest_prime_row.effective_h_cap is not None
            else DEFAULT_EFFECTIVE_H_CAP,
            "last_prime_change_date": latest_prime_row.last_prime_change_date
            or DEFAULT_LAST_PRIME_CHANGE_DATE,
            "last_prime_change_bps": latest_prime_row.last_prime_change_bps
            if latest_prime_row.last_prime_change_bps is not None
            else DEFAULT_LAST_PRIME_CHANGE_BPS,
        }

    return {
        "prime_small": DEFAULT_PRIME_SMALL,
        "prime_large": DEFAULT_PRIME_LARGE,
        "effective_h_cap": DEFAULT_EFFECTIVE_H_CAP,
        "last_prime_change_date": DEFAULT_LAST_PRIME_CHANGE_DATE,
        "last_prime_change_bps": DEFAULT_LAST_PRIME_CHANGE_BPS,
    }


def upsert_macro_rates(
    db: Session,
    hibor_map: dict[date, float],
    hsi_map: dict[date, float],
    live_prime: dict[str, Any] | None = None,
) -> int:
    prime_meta = _resolve_prime_meta(db, live_prime)
    all_dates = sorted(set(hibor_map.keys()) | set(hsi_map.keys()))
    if not all_dates:
        all_dates = [now_hkt().date()]

    latest_dt = all_dates[-1]
    existing = {
        r.record_date: r for r in db.scalars(select(MacroRateHistory)).all()
    }
    ts = now_hkt()
    affected = 0

    for dt in all_dates:
        hibor = hibor_map.get(dt)
        hsi = hsi_map.get(dt)
        is_latest = dt == latest_dt
        row = existing.get(dt)

        if row:
            changed = False
            if hibor is not None and row.hibor_1m != hibor:
                row.hibor_1m = hibor
                changed = True
            if hsi is not None and row.hsi_close != hsi:
                row.hsi_close = hsi
                changed = True
            if is_latest:
                if row.prime_small != prime_meta["prime_small"]:
                    row.prime_small = prime_meta["prime_small"]
                    changed = True
                if row.prime_large != prime_meta["prime_large"]:
                    row.prime_large = prime_meta["prime_large"]
                    changed = True
                if row.effective_h_cap != prime_meta["effective_h_cap"]:
                    row.effective_h_cap = prime_meta["effective_h_cap"]
                    changed = True
                if row.last_prime_change_date != prime_meta["last_prime_change_date"]:
                    row.last_prime_change_date = prime_meta["last_prime_change_date"]
                    changed = True
                if row.last_prime_change_bps != prime_meta["last_prime_change_bps"]:
                    row.last_prime_change_bps = prime_meta["last_prime_change_bps"]
                    changed = True
            if changed:
                row.updated_at = ts
                affected += 1
        else:
            db.add(
                MacroRateHistory(
                    record_date=dt,
                    hibor_1m=hibor,
                    prime_small=prime_meta["prime_small"] if is_latest else None,
                    prime_large=prime_meta["prime_large"] if is_latest else None,
                    effective_h_cap=prime_meta["effective_h_cap"] if is_latest else None,
                    last_prime_change_date=prime_meta["last_prime_change_date"] if is_latest else None,
                    last_prime_change_bps=prime_meta["last_prime_change_bps"] if is_latest else None,
                    hsi_close=hsi,
                    updated_at=ts,
                )
            )
            affected += 1

    db.commit()
    return affected


async def scrape_macro_rates(db: Session | None = None) -> dict[str, Any]:
    """Fetch dynamic daily HKMA/HKAB 1M HIBOR, live HSBC Prime Rate, and daily HSI closes."""
    owns_session = db is None
    if db is None:
        ensure_schema_migrations()
        db = SessionLocal()

    hibor_map: dict[date, float] = {}
    hsi_map: dict[date, float] = {}
    live_prime: dict[str, Any] | None = None
    warnings: list[str] = []

    try:
        try:
            hibor_map = await fetch_hkma_hibor_1m()
        except Exception as exc:
            warnings.append(f"hkma_hibor: {repr(exc)}")

        try:
            live_prime = await fetch_live_prime_rate()
        except Exception as exc:
            warnings.append(f"hsbc_prime: {repr(exc)}")

        try:
            hsi_map = await fetch_hsi_daily_close()
        except Exception as exc:
            warnings.append(f"yahoo_hsi: {repr(exc)}")

        upserted = upsert_macro_rates(db, hibor_map, hsi_map, live_prime=live_prime)
        all_rows = db.scalars(
            select(MacroRateHistory).order_by(MacroRateHistory.record_date.asc())
        ).all()
        latest_hibor = next(
            (r for r in reversed(all_rows) if r.hibor_1m is not None), None
        )
        latest_hsi = next(
            (r for r in reversed(all_rows) if r.hsi_close is not None), None
        )
        latest_prime = next(
            (r for r in reversed(all_rows) if r.effective_h_cap is not None), None
        )
        return {
            "source": "macro_rates",
            "hibor_fetched": len(hibor_map),
            "hsi_fetched": len(hsi_map),
            "prime_source": "hsbc_live" if live_prime else "db_fallback",
            "upserted": upserted,
            "total_in_db": len(all_rows),
            "latest_hibor_1m": latest_hibor.hibor_1m if latest_hibor else None,
            "latest_hibor_date": latest_hibor.record_date.isoformat() if latest_hibor else None,
            "latest_hsi_close": latest_hsi.hsi_close if latest_hsi else None,
            "latest_hsi_date": latest_hsi.record_date.isoformat() if latest_hsi else None,
            "prime_small": latest_prime.prime_small if latest_prime else None,
            "prime_large": latest_prime.prime_large if latest_prime else None,
            "effective_h_cap": latest_prime.effective_h_cap if latest_prime else None,
            "warnings": warnings,
        }
    finally:
        if owns_session:
            db.close()


if __name__ == "__main__":
    print(asyncio.run(scrape_macro_rates()))
