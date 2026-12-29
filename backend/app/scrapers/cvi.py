from __future__ import annotations

import asyncio
import re
import sys
from datetime import date, datetime, timedelta
from typing import Any

from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal, ensure_schema_migrations
from app.models import CviHistory
from app.services.ingestion import now_hkt
from scrapers.browser import check_for_antibot, create_http_client, create_playwright_context

CVI_PAGE_URL = "https://hk.centanet.com/CCI/CVI"
CVI_API_URL = "https://hk.centanet.com/CCI/api/Index/CVI"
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


def _parse_cvi_api_payload(payload: dict[str, Any]) -> list[tuple[date, float, float | None]]:
    """Extract (week_date, cvi_value, weekly_change) tuples from Centaline CVI JSON."""
    chart_data = payload.get("chartData") or {}
    dates = chart_data.get("date") or []
    values = chart_data.get("index") or chart_data.get("value") or []

    # Calibrate publication Thursday offset from voteDate -> publishDate (normally +4 days: Sun -> Thu)
    offset_days = 4
    vote_dt = _parse_date_str(payload.get("voteDate"))
    pub_dt = _parse_date_str(payload.get("publishDate"))
    if vote_dt and pub_dt and 0 <= (pub_dt - vote_dt).days <= 7:
        offset_days = (pub_dt - vote_dt).days

    raw_pairs: list[tuple[date, float]] = []
    for idx, raw_val in enumerate(values):
        if raw_val is None or idx >= len(dates):
            continue
        dt = _parse_date_str(dates[idx])
        if not dt:
            continue
        try:
            fval = round(float(raw_val), 2)
        except (TypeError, ValueError):
            continue
        if not (0.0 <= fval <= 100.0):
            continue
        pub_week_dt = dt + timedelta(days=offset_days)
        raw_pairs.append((pub_week_dt, fval))

    # Deduplicate by date keeping latest value and sort ascending
    dedup: dict[date, float] = {}
    for dt, val in raw_pairs:
        dedup[dt] = val
    sorted_pairs = sorted(dedup.items(), key=lambda x: x[0])

    # Keep enough extra point (+1) to compute weekly_change for the first kept record
    if len(sorted_pairs) > MAX_WEEKS_TO_STORE + 1:
        sorted_pairs = sorted_pairs[-(MAX_WEEKS_TO_STORE + 1) :]

    rows: list[tuple[date, float, float | None]] = []
    for i, (dt, val) in enumerate(sorted_pairs):
        chg: float | None = None
        if i > 0:
            chg = round(val - sorted_pairs[i - 1][1], 2)
        rows.append((dt, val, chg))

    if len(rows) > MAX_WEEKS_TO_STORE:
        rows = rows[-MAX_WEEKS_TO_STORE:]

    # Ensure latest headline matches official payload if newer than chartData
    latest_idx = payload.get("index")
    if latest_idx is not None and pub_dt:
        try:
            latest_val = round(float(latest_idx), 2)
            trend_chg = (
                round(float(payload["trendChangeWeek"]), 2)
                if payload.get("trendChangeWeek") is not None
                else None
            )
            if not rows or pub_dt > rows[-1][0]:
                if trend_chg is None and rows:
                    trend_chg = round(latest_val - rows[-1][1], 2)
                rows.append((pub_dt, latest_val, trend_chg))
        except (TypeError, ValueError):
            pass

    return rows


def _parse_cvi_dom_fallback(html: str) -> list[tuple[date, float, float | None]]:
    """Fallback DOM parser for headline CVI value and any visible historical table rows."""
    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text(" ", strip=True)
    rows: list[tuple[date, float, float | None]] = []

    # Try any HTML table rows containing dates and 0-100 values
    for tr in soup.select("table tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.select("td")]
        if len(cells) < 2:
            continue
        dt = _parse_date_str(cells[0])
        if not dt:
            continue
        m_val = re.search(r"(\d{1,2}(?:\.\d+)?|100(?:\.0+)?)", cells[1])
        if not m_val:
            continue
        val = round(float(m_val.group(1)), 2)
        if 0.0 <= val <= 100.0:
            chg: float | None = None
            if len(cells) >= 3:
                m_chg = re.search(r"([+-]?\d+(?:\.\d+)?)", cells[2])
                if m_chg:
                    chg = round(float(m_chg.group(1)), 2)
            rows.append((dt, val, chg))

    if rows:
        rows.sort(key=lambda x: x[0])
        computed: list[tuple[date, float, float | None]] = []
        for i, (dt, val, chg) in enumerate(rows):
            if chg is None and i > 0:
                chg = round(val - rows[i - 1][1], 2)
            computed.append((dt, val, chg))
        return computed

    # Headline fallback from text (e.g. "CVI最新報29.33點，較上周39.17點大跌9.84點")
    m_head = re.search(r"CVI[^\d]{0,12}(\d{1,2}(?:\.\d+)?)\s*點", text)
    if m_head:
        val = round(float(m_head.group(1)), 2)
        dt = _parse_date_str(text) or now_hkt().date()
        chg = None
        m_chg = re.search(r"(升|跌|大跌|大升|上升|下跌)\s*(\d+(?:\.\d+)?)\s*點", text)
        if m_chg:
            sign = -1.0 if "跌" in m_chg.group(1) else 1.0
            chg = round(sign * float(m_chg.group(2)), 2)
        rows.append((dt, val, chg))

    return rows


async def _fetch_cvi_via_playwright() -> tuple[list[tuple[date, float, float | None]], str]:
    """Primary scraper: load CVI page in Playwright and intercept /CCI/api/Index/CVI JSON."""
    captured_payload: dict[str, Any] | None = None
    html = ""

    async with create_playwright_context() as ctx:
        page = await ctx.new_page()

        async def on_response(resp):
            nonlocal captured_payload
            try:
                if "/api/index/cvi" in resp.url.lower() and resp.status == 200:
                    data = await resp.json()
                    if isinstance(data, dict) and ("chartData" in data or "index" in data):
                        captured_payload = data
            except Exception:
                pass

        page.on("response", on_response)
        try:
            resp = await page.goto(CVI_PAGE_URL, wait_until="domcontentloaded", timeout=30000)
            status = resp.status if resp else None
            await page.wait_for_timeout(3500)
            html = await page.content()
            check_for_antibot(html[:8000], status_code=status)
        finally:
            await page.close()

    if captured_payload:
        rows = _parse_cvi_api_payload(captured_payload)
        if rows:
            return rows, "playwright_xhr"

    if html:
        rows = _parse_cvi_dom_fallback(html)
        if rows:
            return rows, "playwright_dom"

    return [], "empty"


def _run_playwright_in_proactor() -> tuple[list[tuple[date, float, float | None]], str]:
    loop = asyncio.ProactorEventLoop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(_fetch_cvi_via_playwright())
    finally:
        loop.close()


async def _fetch_cvi_via_httpx() -> tuple[list[tuple[date, float, float | None]], str]:
    """Secondary fallback: direct JSON fetch from Centaline CVI endpoint."""
    async with create_http_client({"Referer": CVI_PAGE_URL}) as client:
        resp = await client.get(CVI_API_URL)
        resp.raise_for_status()
        payload = resp.json()
        if isinstance(payload, dict):
            rows = _parse_cvi_api_payload(payload)
            if rows:
                return rows, "httpx_json"
    return [], "empty"


def upsert_cvi_rows(
    db: Session, rows: list[tuple[date, float, float | None]]
) -> int:
    if not rows:
        return 0
    existing = {
        r.week_date: r for r in db.scalars(select(CviHistory)).all()
    }
    ts = now_hkt()
    affected = 0
    for wk, val, chg in rows:
        row = existing.get(wk)
        if row:
            if row.cvi_value != val or row.weekly_change != chg:
                row.cvi_value = val
                row.weekly_change = chg
                row.updated_at = ts
                affected += 1
        else:
            db.add(
                CviHistory(
                    week_date=wk,
                    cvi_value=val,
                    weekly_change=chg,
                    updated_at=ts,
                )
            )
            affected += 1
    db.commit()
    return affected


async def scrape_cvi(db: Session | None = None) -> dict[str, Any]:
    """Scrape Centaline Valuation Index (CVI) weekly history and upsert into cvi_history."""
    owns_session = db is None
    if db is None:
        ensure_schema_migrations()
        db = SessionLocal()

    rows: list[tuple[date, float, float | None]] = []
    method = "empty"
    error: str | None = None

    try:
        try:
            if sys.platform == "win32" and isinstance(
                asyncio.get_running_loop(), asyncio.SelectorEventLoop
            ):
                rows, method = await asyncio.to_thread(_run_playwright_in_proactor)
            else:
                rows, method = await _fetch_cvi_via_playwright()
        except Exception as exc:
            error = f"playwright: {repr(exc)}"

        if len(rows) < 50:
            try:
                http_rows, http_method = await _fetch_cvi_via_httpx()
                if len(http_rows) > len(rows):
                    rows, method = http_rows, http_method
                    error = None
            except Exception as exc:
                error = f"{error}; httpx: {repr(exc)}" if error else f"httpx: {repr(exc)}"

        upserted = upsert_cvi_rows(db, rows)
        all_rows = db.scalars(
            select(CviHistory).order_by(CviHistory.week_date.asc())
        ).all()
        latest = all_rows[-1] if all_rows else None
        return {
            "source": "cvi",
            "method": method,
            "fetched": len(rows),
            "upserted": upserted,
            "total_in_db": len(all_rows),
            "latest_date": latest.week_date.isoformat() if latest else None,
            "latest_value": latest.cvi_value if latest else None,
            "latest_change": latest.weekly_change if latest else None,
            "error": error,
        }
    finally:
        if owns_session:
            db.close()


if __name__ == "__main__":
    result = asyncio.run(scrape_cvi())
    print(result)
