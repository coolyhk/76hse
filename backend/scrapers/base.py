from __future__ import annotations

import asyncio
import hashlib
import random
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date

from app.config import settings


def normalize_floor_band(raw: str | None) -> str:
    if not raw:
        return ""
    txt = raw.strip()
    if "高" in txt or "HIGH" in txt.upper() or "UPPER" in txt.upper():
        return "高層"
    if "中" in txt or "MID" in txt.upper():
        return "中層"
    if "低" in txt or "LOW" in txt.upper():
        return "低層"
    return txt[:24]


_ZH_ROOM_MAP: dict[str, int] = {
    "一": 1,
    "兩": 2,
    "两": 2,
    "二": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
}


def infer_bedrooms(
    explicit_count: int | float | str | None = None,
    text: str | None = None,
    area_sqft: float | None = None,
) -> tuple[int | None, bool]:
    """Extract bedroom count strictly from explicit bedroom patterns (never unit/flat '室')."""
    max_sane = 10 if (area_sqft is not None and area_sqft >= 1200) else 5

    if explicit_count is not None and str(explicit_count).strip() != "":
        try:
            n = int(round(float(explicit_count)))
            if 0 <= n <= max_sane:
                return n, False
        except (TypeError, ValueError):
            pass

    if text:
        if "開放式" in text or "STUDIO" in text.upper():
            return 0, False
        # Strictly match explicit bedroom tokens ONLY (never 室 / 座 / 樓 / 層)
        m_num = re.search(
            r"(?<!\d)([1-5])\s*(?:房|睡房|套房|BR\b|BED(?:ROOM)?S?\b)",
            text,
            flags=re.IGNORECASE,
        )
        if m_num:
            n = int(m_num.group(1))
            if 0 <= n <= max_sane:
                return n, False
        m_zh = re.search(r"([一兩两二三四五])\s*(?:房|睡房)", text)
        if m_zh:
            n = _ZH_ROOM_MAP[m_zh.group(1)]
            if 0 <= n <= max_sane:
                return n, False

    return None, False


@dataclass
class RawTransactionDTO:
    source: str
    estate_code: str
    district_code: str
    sub_district_code: str | None
    housing_type: str
    tx_date: date
    saleable_area_sqft: float
    price_hkd: int
    price_per_sqft: float
    source_tx_id: str | None = None
    source_url: str | None = None
    block_or_phase: str | None = None
    floor_band: str | None = None
    unit: str | None = None
    gain_loss_pct: float | None = None

    @property
    def dedup_hash(self) -> str:
        sig = (
            f"{self.source}|{self.estate_code}|{self.tx_date.isoformat()}|"
            f"{(self.block_or_phase or '').strip().upper()}|"
            f"{normalize_floor_band(self.floor_band)}|"
            f"{(self.unit or '').strip().upper()}|"
            f"{round(self.saleable_area_sqft)}|{round(self.price_hkd, -3)}"
        )
        return hashlib.sha256(sig.encode("utf-8")).hexdigest()

    @property
    def canonical_tx_hash(self) -> str:
        """Cross-agency fingerprint so identical deals across portals aren't double-counted."""
        sig = (
            f"{self.estate_code}|{self.tx_date.isoformat()}|"
            f"{normalize_floor_band(self.floor_band)}|"
            f"{round(self.saleable_area_sqft)}|{round(self.price_hkd, -4)}"
        )
        return hashlib.sha256(sig.encode("utf-8")).hexdigest()


@dataclass
class RawListingDTO:
    observed_date: date
    source: str
    estate_code: str
    district_code: str
    sub_district_code: str | None
    housing_type: str
    saleable_area_sqft: float
    asking_price_hkd: int
    asking_psf: float
    source_listing_id: str | None = None
    listing_url: str | None = None
    title: str | None = None
    block_or_phase: str | None = None
    floor_band: str | None = None
    previous_price_hkd: int | None = None
    price_cut_amount_hkd: int | None = None
    price_cut_pct: float | None = None
    is_price_cut: bool = False
    bedrooms: int | None = None
    bedrooms_estimated: bool = False

    @property
    def dedup_hash(self) -> str:
        id_part = (
            self.source_listing_id.strip()
            if self.source_listing_id
            else (
                f"{self.estate_code}|{(self.block_or_phase or '').strip()}|"
                f"{normalize_floor_band(self.floor_band)}|"
                f"{round(self.saleable_area_sqft)}|{round(self.asking_price_hkd, -3)}"
            )
        )
        sig = f"{self.observed_date.isoformat()}|{self.source}|{id_part}"
        return hashlib.sha256(sig.encode("utf-8")).hexdigest()


@dataclass
class CCLRecordDTO:
    week_date: date
    index_type: str
    index_value: float
    wow_change_pct: float | None = None


@dataclass
class ScrapeBundle:
    source: str
    transactions: list[RawTransactionDTO] = field(default_factory=list)
    listings: list[RawListingDTO] = field(default_factory=list)
    ccl_records: list[CCLRecordDTO] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-HK,zh-TW;q=0.9,zh;q=0.8,en-US;q=0.7,en;q=0.6",
    "Accept": "application/json, text/plain, */*",
}


class BaseScraperAdapter(ABC):
    source_name: str

    async def polite_delay(self, min_s: float | None = None, max_s: float | None = None) -> None:
        lo = min_s if min_s is not None else settings.scraper_min_delay_sec
        hi = max_s if max_s is not None else settings.scraper_max_delay_sec
        await asyncio.sleep(random.uniform(lo, hi))

    @abstractmethod
    async def scrape_all(self) -> ScrapeBundle:
        """Fetch recent actual transactions and active asking listings for benchmark estates."""
        raise NotImplementedError
