from __future__ import annotations

import asyncio
import json
import re
import sys
from datetime import date, timedelta
from typing import Any

from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal, ensure_schema_migrations
from app.models import EpiHistory
from app.services.ingestion import now_hkt
from scrapers.browser import check_for_antibot, create_playwright_context

EPI_PAGE_URL = "https://www.28hse.com/epi/"
MAX_WEEKS_TO_STORE = 156  # ~3 years of weekly history (well above 52+ weeks)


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


def _iso_week_to_friday(label: str, offset_days: int = 14) -> date | None:
    """Convert a 28Hse weekly label like '2026W48' to its weekly Friday publication date."""
    m = re.match(r"^(\d{4})W(\d{1,2})$", label.strip(), re.I)
    if not m:
        return _parse_date_str(label)
    yr, wk = int(m.group(1)), int(m.group(2))
    try:
        base_friday = date.fromisocalendar(yr, wk, 5)
    except ValueError:
        # Handle edge case where a source emits W53 in a 52-ISO-week year
        base_friday = date.fromisocalendar(yr, 52, 5) + timedelta(days=7 * (wk - 52))
    return base_friday + timedelta(days=offset_days)


def _extract_js_array(script_text: str, var_name: str) -> list[Any]:
    m = re.search(
        rf"(?:const|let|var)\s+{re.escape(var_name)}\s*=\s*(\[[^\]]*\])",
        script_text,
        re.S,
    )
    if not m:
        return []
    try:
        parsed = json.loads(m.group(1))
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def _extract_headline_meta(html: str) -> dict[str, Any]:
    """Extract latest published Friday date, EPI, ERI, and WoW % from the page DOM & JSON-LD."""
    meta: dict[str, Any] = {
        "pub_date": None,
        "epi_value": None,
        "eri_value": None,
        "wow_pct": None,
    }
    soup = BeautifulSoup(html, "lxml")

    # 1. Published Friday date from official subtitle: "最新一期為2026/12/11"
    full_text = soup.get_text(" ", strip=True)
    m_pub = re.search(r"最新一期為\s*(\d{4}[/-]\d{1,2}[/-]\d{1,2})", full_text)
    if m_pub:
        meta["pub_date"] = _parse_date_str(m_pub.group(1))

    # 2. JSON-LD Dataset variableMeasured (EPI & ERI)
    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or ""
        if "EPI" not in raw:
            continue
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            for vm in obj.get("variableMeasured") or []:
                if not isinstance(vm, dict):
                    continue
                name = str(vm.get("name") or "")
                val_raw = vm.get("value")
                try:
                    fval = round(float(val_raw), 2)
                except (TypeError, ValueError):
                    continue
                if "EPI" in name or "樓價指數" in name:
                    meta["epi_value"] = fval
                elif "ERI" in name or "租金指數" in name:
                    meta["eri_value"] = fval

    # 3. WoW % from headline commentary ("最新報118.12點，按周下跌0.96%")
    m_wow = re.search(r"按[周週](上升|下跌|升|跌|微升|微跌)\s*(\d+(?:\.\d+)?)\s*%", full_text)
    if m_wow:
        sign = -1.0 if "跌" in m_wow.group(1) else 1.0
        meta["wow_pct"] = round(sign * float(m_wow.group(2)), 2)

    return meta


def _build_epi_rows_from_arrays(
    labels: list[Any],
    epi_vals: list[Any],
    eri_vals: list[Any],
    headline_pub_date: date | None = None,
) -> list[tuple[date, float, float | None, float | None]]:
    """Build (week_date, epi_value, epi_wow_pct, eri_value) from Chart.js arrays."""
    if not labels or not epi_vals:
        return []

    # Calibrate weekly ISO offset against headline published Friday date (default +14 days)
    offset_days = 14
    if headline_pub_date and isinstance(labels[-1], str) and re.match(r"^\d{4}W\d{1,2}$", labels[-1], re.I):
        raw_fri = _iso_week_to_friday(labels[-1], offset_days=0)
        if raw_fri:
            diff = (headline_pub_date - raw_fri).days
            if 0 <= diff <= 21:
                offset_days = diff

    dedup: dict[date, tuple[float, float | None]] = {}
    for idx, raw_lbl in enumerate(labels):
        if idx >= len(epi_vals) or epi_vals[idx] is None:
            continue
        dt = _iso_week_to_friday(str(raw_lbl), offset_days=offset_days)
        if not dt:
            continue
        try:
            epi_f = round(float(epi_vals[idx]), 2)
        except (TypeError, ValueError):
            continue
        if epi_f <= 0:
            continue
        eri_f: float | None = None
        if idx < len(eri_vals) and eri_vals[idx] is not None:
            try:
                v = round(float(eri_vals[idx]), 2)
                if v > 0:
                    eri_f = v
            except (TypeError, ValueError):
                pass
        dedup[dt] = (epi_f, eri_f)

    sorted_items = sorted(dedup.items(), key=lambda x: x[0])
    if len(sorted_items) > MAX_WEEKS_TO_STORE + 1:
        sorted_items = sorted_items[-(MAX_WEEKS_TO_STORE + 1) :]

    rows: list[tuple[date, float, float | None, float | None]] = []
    for i, (dt, (epi_f, eri_f)) in enumerate(sorted_items):
        wow: float | None = None
        if i > 0 and sorted_items[i - 1][1][0] > 0:
            prev_epi = sorted_items[i - 1][1][0]
            wow = round(((epi_f - prev_epi) / prev_epi) * 100.0, 2)
        rows.append((dt, epi_f, wow, eri_f))

    if len(rows) > MAX_WEEKS_TO_STORE:
        rows = rows[-MAX_WEEKS_TO_STORE:]

    return rows


async def _fetch_epi_via_playwright() -> tuple[list[tuple[date, float, float | None, float | None]], str]:
    """Primary scraper: load 28Hse EPI page, click WEEKLY to capture /epi/doaction XHR series."""
    weekly_html_fragments: list[str] = []
    initial_html = ""

    async with create_playwright_context() as ctx:
        page = await ctx.new_page()

        async def on_response(resp):
            try:
                if "/epi/doaction" in resp.url.lower() and resp.status == 200:
                    data = await resp.json()
                    frag = (
                        ((data.get("data") or {}).get("results") or {}).get("html")
                        or ((data.get("results") or {}).get("html"))
                        or ""
                    )
                    if frag and "allLabels" in frag:
                        weekly_html_fragments.append(frag)
            except Exception:
                pass

        page.on("response", on_response)
        try:
            resp = await page.goto(EPI_PAGE_URL, wait_until="domcontentloaded", timeout=30000)
            status = resp.status if resp else None
            await page.wait_for_timeout(2000)
            initial_html = await page.content()
            check_for_antibot(initial_html[:8000], status_code=status)

            # Click the "按週" (WEEKLY) button to trigger /epi/doaction with weekly EPI + ERI series
            weekly_btn = page.locator('.chart_period_btn a[attr="WEEKLY"]').first
            if await weekly_btn.count() > 0:
                await weekly_btn.click()
                await page.wait_for_timeout(3000)
        finally:
            await page.close()

    meta = _extract_headline_meta(initial_html) if initial_html else {}
    pub_date: date | None = meta.get("pub_date")

    # 1. Primary: weekly XHR payload from /epi/doaction
    for frag in reversed(weekly_html_fragments):
        labels = _extract_js_array(frag, "allLabels")
        epi_vals = _extract_js_array(frag, "allData")
        eri_vals = _extract_js_array(frag, "allDataRent")
        rows = _build_epi_rows_from_arrays(labels, epi_vals, eri_vals, headline_pub_date=pub_date)
        if len(rows) >= 50:
            return rows, "playwright_weekly_xhr"

    # 2. Fallback A: embedded chart script in initial page HTML (monthly series + headline)
    if initial_html:
        labels = _extract_js_array(initial_html, "allLabels")
        epi_vals = _extract_js_array(initial_html, "allData")
        eri_vals = _extract_js_array(initial_html, "allDataRent")
        rows = _build_epi_rows_from_arrays(labels, epi_vals, eri_vals, headline_pub_date=pub_date)
        if meta.get("epi_value") and pub_date:
            if not rows or pub_date > rows[-1][0]:
                wow = meta.get("wow_pct")
                if wow is None and rows and rows[-1][1] > 0:
                    wow = round(((meta["epi_value"] - rows[-1][1]) / rows[-1][1]) * 100.0, 2)
                rows.append((pub_date, meta["epi_value"], wow, meta.get("eri_value")))
        if rows:
            return rows, "playwright_embedded_script"

    # 3. Fallback B: headline DOM only
    if meta.get("epi_value"):
        dt = pub_date or now_hkt().date()
        return [(dt, meta["epi_value"], meta.get("wow_pct"), meta.get("eri_value"))], "playwright_dom_headline"

    return [], "empty"


def _run_playwright_in_proactor() -> tuple[list[tuple[date, float, float | None, float | None]], str]:
    loop = asyncio.ProactorEventLoop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(_fetch_epi_via_playwright())
    finally:
        loop.close()


def upsert_epi_rows(
    db: Session, rows: list[tuple[date, float, float | None, float | None]]
) -> int:
    if not rows:
        return 0
    existing = {
        r.week_date: r for r in db.scalars(select(EpiHistory)).all()
    }
    ts = now_hkt()
    affected = 0
    for wk, epi_v, wow_pct, eri_v in rows:
        row = existing.get(wk)
        if row:
            if (
                row.epi_value != epi_v
                or row.epi_wow_pct != wow_pct
                or (eri_v is not None and row.eri_value != eri_v)
            ):
                row.epi_value = epi_v
                row.epi_wow_pct = wow_pct
                if eri_v is not None:
                    row.eri_value = eri_v
                row.updated_at = ts
                affected += 1
        else:
            db.add(
                EpiHistory(
                    week_date=wk,
                    epi_value=epi_v,
                    epi_wow_pct=wow_pct,
                    eri_value=eri_v,
                    updated_at=ts,
                )
            )
            affected += 1
    db.commit()
    return affected


async def scrape_epi(db: Session | None = None) -> dict[str, Any]:
    """Scrape 28Hse EPI (+ ERI) weekly history and upsert into epi_history."""
    owns_session = db is None
    if db is None:
        ensure_schema_migrations()
        db = SessionLocal()

    rows: list[tuple[date, float, float | None, float | None]] = []
    method = "empty"
    error: str | None = None

    try:
        try:
            if sys.platform == "win32" and isinstance(
                asyncio.get_running_loop(), asyncio.SelectorEventLoop
            ):
                rows, method = await asyncio.to_thread(_run_playwright_in_proactor)
            else:
                rows, method = await _fetch_epi_via_playwright()
        except Exception as exc:
            error = f"playwright: {repr(exc)}"

        upserted = upsert_epi_rows(db, rows)
        all_rows = db.scalars(
            select(EpiHistory).order_by(EpiHistory.week_date.asc())
        ).all()
        latest = all_rows[-1] if all_rows else None
        return {
            "source": "epi",
            "method": method,
            "fetched": len(rows),
            "upserted": upserted,
            "total_in_db": len(all_rows),
            "latest_date": latest.week_date.isoformat() if latest else None,
            "latest_epi": latest.epi_value if latest else None,
            "latest_wow_pct": latest.epi_wow_pct if latest else None,
            "latest_eri": latest.eri_value if latest else None,
            "error": error,
        }
    finally:
        if owns_session:
            db.close()


if __name__ == "__main__":
    result = asyncio.run(scrape_epi())
    print(result)
