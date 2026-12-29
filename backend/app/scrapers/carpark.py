from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from statistics import median
from typing import Any
from urllib.parse import quote

from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import ESTATES, EstateDef
from app.models import Estate
from app.services.ingestion import now_hkt
from scrapers.browser import create_http_client
from scrapers.centanet import CENTANET_DISTRICT_TYPECODES, POST_SEARCH_URL

NON_PRIVATE_CAR_KEYWORDS = (
    "電單車",
    "單車",
    "貨車",
    "貨櫃",
    "工商",
    "商用",
    "MOTORCYCLE",
    "LORRY",
    "TRUCK",
    "VAN ONLY",
)

RENT_MIN_HKD = 1800
RENT_MAX_HKD = 12000
SALE_MIN_HKD = 450000
SALE_MAX_HKD = 5000000


def _is_non_private_car(text: str) -> bool:
    up = (text or "").upper()
    return any(tok in up for tok in NON_PRIVATE_CAR_KEYWORDS)


def _match_carpark_estate(raw_text: str | None, district_hint: str | None = None) -> EstateDef | None:
    """Match a carpark listing title/estate name to one of our 70 benchmark estates."""
    if not raw_text or _is_non_private_car(raw_text):
        return None
    up = raw_text.upper()
    candidates = [
        e for e in ESTATES if (district_hint is None or e.district_code == district_hint)
    ]
    best: EstateDef | None = None
    best_len = 0
    for est in candidates:
        for alias in est.aliases:
            au = alias.upper()
            if au in up and len(au) > best_len:
                best = est
                best_len = len(au)
    return best


def _parse_rent_hkd(text: str) -> int | None:
    if not text:
        return None
    cleaned = text.replace(",", "")
    m = re.search(r"\$\s*(\d{4,5})(?!\s*萬)", cleaned)
    if m:
        val = int(m.group(1))
        if RENT_MIN_HKD <= val <= RENT_MAX_HKD:
            return val
    m2 = re.search(r"(?:月租|租)\s*\$?\s*(\d{4,5})", cleaned)
    if m2:
        val = int(m2.group(1))
        if RENT_MIN_HKD <= val <= RENT_MAX_HKD:
            return val
    return None


def _parse_sale_hkd(text: str) -> int | None:
    if not text:
        return None
    cleaned = text.replace(",", "")
    m_wan = re.search(r"(\d+(?:\.\d+)?)\s*萬", cleaned)
    if m_wan:
        val = int(round(float(m_wan.group(1)) * 10_000))
        if SALE_MIN_HKD <= val <= SALE_MAX_HKD:
            return val
    m_raw = re.search(r"\$\s*(\d{6,7})", cleaned)
    if m_raw:
        val = int(m_raw.group(1))
        if SALE_MIN_HKD <= val <= SALE_MAX_HKD:
            return val
    return None


async def _scrape_centanet_carparks(
    rent_samples: dict[str, list[int]],
    sale_samples: dict[str, list[int]],
) -> tuple[int, int, list[str]]:
    """Fetch active carpark rent/sale listings from Centaline Post/Search API."""
    rents_found = 0
    sales_found = 0
    warnings: list[str] = []

    headers = {
        "Origin": "https://hk.centanet.com",
        "Referer": "https://hk.centanet.com/findproperty/list/car-park",
        "Content-Type": "application/json",
    }
    async with create_http_client(headers) as client:
        for district_code, type_codes in CENTANET_DISTRICT_TYPECODES.items():
            for post_type in ("Rent", "Sale"):
                try:
                    payload = {
                        "postType": post_type,
                        "typeCodes": type_codes,
                        "scope": "Carpark",
                        "propertyTypes": ["Carpark"],
                        "offset": 0,
                        "size": 48,
                    }
                    resp = await client.post(POST_SEARCH_URL, json=payload)
                    if resp.status_code != 200:
                        continue
                    items = resp.json().get("data") or []
                    for item in items:
                        # Ensure it is a carpark post
                        prop_type = str(item.get("propertyType") or item.get("usage") or "").upper()
                        addr = (item.get("displayText") or {}).get("addr") or {}
                        title = " ".join(
                            str(p)
                            for p in (
                                item.get("estateName"),
                                item.get("buildingName"),
                                addr.get("line1"),
                                addr.get("line2"),
                                item.get("title"),
                            )
                            if p
                        )
                        if "CARPARK" not in prop_type and "車位" not in title:
                            continue
                        est = _match_carpark_estate(title, district_hint=district_code)
                        if not est:
                            continue
                        if post_type == "Rent":
                            raw_p = item.get("rentPrice") or (item.get("priceInfo") or {}).get("price") or 0
                            val = int(round(float(raw_p))) if raw_p else 0
                            if RENT_MIN_HKD <= val <= RENT_MAX_HKD:
                                rent_samples[est.code].append(val)
                                rents_found += 1
                        else:
                            raw_p = item.get("salePrice") or (item.get("priceInfo") or {}).get("price") or 0
                            val = int(round(float(raw_p))) if raw_p else 0
                            if SALE_MIN_HKD <= val <= SALE_MAX_HKD:
                                sale_samples[est.code].append(val)
                                sales_found += 1
                except Exception as exc:
                    warnings.append(f"Centanet carpark [{district_code}/{post_type}]: {repr(exc)}")
                await asyncio.sleep(0.25)

    return rents_found, sales_found, warnings


async def _scrape_28hse_carparks(
    rent_samples: dict[str, list[int]],
    sale_samples: dict[str, list[int]],
) -> tuple[int, int, list[str]]:
    """Fetch active private carpark listings from 28Hse rent/buy carpark pages."""
    rents_found = 0
    sales_found = 0
    warnings: list[str] = []

    async with create_http_client({"Referer": "https://www.28hse.com/rent/carpark"}) as client:
        for mode, base_url in (
            ("rent", "https://www.28hse.com/rent/carpark"),
            ("buy", "https://www.28hse.com/buy/carpark"),
        ):
            for page_num in range(1, 5):
                url = base_url if page_num == 1 else f"{base_url}/page-{page_num}"
                try:
                    resp = await client.get(url)
                    if resp.status_code != 200:
                        break
                    soup = BeautifulSoup(resp.text, "lxml")
                    cards = soup.select(".item.property_item")
                    if not cards:
                        break
                    for card in cards:
                        text = re.sub(r"\s+", " ", card.get_text(" ", strip=True))
                        if _is_non_private_car(text):
                            continue
                        est = _match_carpark_estate(text)
                        if not est:
                            continue
                        if mode == "rent":
                            val = _parse_rent_hkd(text)
                            if val is not None:
                                rent_samples[est.code].append(val)
                                rents_found += 1
                        else:
                            val = _parse_sale_hkd(text)
                            if val is not None:
                                sale_samples[est.code].append(val)
                                sales_found += 1
                except Exception as exc:
                    warnings.append(f"28Hse carpark [{mode}/p{page_num}]: {repr(exc)}")
                    break
                await asyncio.sleep(0.35)

    return rents_found, sales_found, warnings


async def _scrape_midland_carparks(
    rent_samples: dict[str, list[int]],
    sale_samples: dict[str, list[int]],
) -> tuple[int, int, list[str]]:
    """Lightweight fetch of Midland carpark listing page (graceful fallback if JS-gated)."""
    rents_found = 0
    sales_found = 0
    warnings: list[str] = []

    async with create_http_client({"Referer": "https://www.midland.com.hk/"}) as client:
        try:
            resp = await client.get("https://www.midland.com.hk/zh-hk/list/carpark")
            if resp.status_code == 200 and len(resp.text) > 1000:
                soup = BeautifulSoup(resp.text, "lxml")
                for card in soup.select("article, .property-item, .listing-card, [class*='carpark']"):
                    text = re.sub(r"\s+", " ", card.get_text(" ", strip=True))
                    if len(text) < 12 or _is_non_private_car(text):
                        continue
                    est = _match_carpark_estate(text)
                    if not est:
                        continue
                    if "租" in text:
                        val = _parse_rent_hkd(text)
                        if val is not None:
                            rent_samples[est.code].append(val)
                            rents_found += 1
                    else:
                        val = _parse_sale_hkd(text)
                        if val is not None:
                            sale_samples[est.code].append(val)
                            sales_found += 1
        except Exception as exc:
            warnings.append(f"Midland carpark: {repr(exc)}")

    return rents_found, sales_found, warnings


async def scrape_and_update_carparks(db: Session) -> dict[str, Any]:
    """Run all 3 lightweight private-carpark scrapers and update non-MANUAL estates."""
    rent_samples: dict[str, list[int]] = defaultdict(list)
    sale_samples: dict[str, list[int]] = defaultdict(list)

    c_r, c_s, c_w = await _scrape_centanet_carparks(rent_samples, sale_samples)
    h_r, h_s, h_w = await _scrape_28hse_carparks(rent_samples, sale_samples)
    m_r, m_s, m_w = await _scrape_midland_carparks(rent_samples, sale_samples)

    ts = now_hkt()
    live_estates_updated = 0
    estates_rows = db.scalars(select(Estate)).all()
    for row in estates_rows:
        if row.parking_data_source == "MANUAL":
            continue
        r_list = rent_samples.get(row.estate_code, [])
        s_list = sale_samples.get(row.estate_code, [])
        if r_list or s_list:
            if r_list:
                row.avg_parking_rent_hkd = int(round(median(r_list)))
            if s_list and row.housing_type != "HOS":
                row.avg_parking_price_hkd = int(round(median(s_list)))
            row.parking_live_rent_count = len(r_list)
            row.parking_live_sale_count = len(s_list)
            row.parking_data_source = "LIVE"
            row.parking_updated_at = ts
            live_estates_updated += 1

    db.commit()
    return {
        "live_estates_updated": live_estates_updated,
        "total_estates": len(estates_rows),
        "sources": {
            "centanet": {"rent": c_r, "sale": c_s, "warnings": len(c_w)},
            "28hse": {"rent": h_r, "sale": h_s, "warnings": len(h_w)},
            "midland": {"rent": m_r, "sale": m_s, "warnings": len(m_w)},
        },
        "warnings": c_w + h_w + m_w,
    }
