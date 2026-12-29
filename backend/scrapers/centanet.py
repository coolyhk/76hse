from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from app.config import EstateDef, match_estate, settings
from scrapers.base import (
    BaseScraperAdapter,
    CCLRecordDTO,
    RawListingDTO,
    RawTransactionDTO,
    ScrapeBundle,
    infer_bedrooms,
)
from scrapers.browser import check_for_antibot, create_http_client

HKT = ZoneInfo(settings.tz)

# Verified live Centaline HMA / WebScope codes for the 5 target districts
# Includes 19-HMA077 (長沙灣) to capture 凱樂苑 (HOS) alongside 四小龍 (19-HMA043)
CENTANET_DISTRICT_TYPECODES: dict[str, list[str]] = {
    "west_kowloon": ["19-HMA043", "19-HMA077"],  # 四小龍 + 長沙灣 (凱樂苑)
    "tko": ["23-WS036"],                         # 全將軍澳 (市中心 / 坑口 / 調景嶺 / 康城)
    "tsing_yi": ["23-WS052"],                    # 全青衣 (私樓 + 宏福花園 / 青宏苑)
    "to_kwa_wan": ["23-WS031"],                  # 全土瓜灣 (含冠山苑)
    "hung_hom": ["23-WS028", "23-WS029"],        # 全紅磡 + 黃埔 | 海逸
    "tsuen_wan": ["23-WS050", "23-WS051", "19-HMA104", "19-HMA016"],  # 荃灣/麗城/荃灣西/大窩口
    "kowloon_bay": ["19-HMA005"],                # 九龍灣
    "sha_tin": ["23-WS041", "23-WS042"],         # 沙田
    "taikoo": ["23-WS013", "19-HMA113"],         # 太古／鰂魚涌 / 康怡 / 太古城
    "cheung_sha_wan": ["19-HMA077", "23-WS024"], # 長沙灣 / 深水埗 (喜字系列 / 睿峰 / 映築 / 一號．西九龍 / 麗翠苑)
    "nam_cheong": ["23-WS023", "23-WS024"],      # 南昌站 (匯璽 / 維港匯 / 愛海頌 / 南昌一號 / 凱樂苑 / 凱德苑)
    "olympic": ["23-WS018", "23-WS017"],         # 奧運站 / 大角咀 (維港灣 / 柏景灣 / 帝柏海灣 / 浪澄灣 / 君匯港 / 一號銀海 / 富榮花園)
}

TX_SEARCH_URL = "https://hk.centanet.com/findproperty/api/Transaction/Search"
POST_SEARCH_URL = "https://hk.centanet.com/findproperty/api/Post/Search"
CCL_CHART_URL = "https://hk.centanet.com/CCI/api/Index/CCLChart"
CCL_INDEX_PAGE_URL = "https://hk.centanet.com/CCI/index"


def _parse_iso_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return datetime.fromisoformat(val.replace("Z", "+00:00")).date()
    except ValueError:
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", val)
        if m:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


class CentanetAdapter(BaseScraperAdapter):
    source_name = "centanet"

    def __init__(
        self,
        tx_page_size: int = 48,
        max_tx_pages: int = 2,
        lookback_days: int | None = None,
        listing_pages_per_district: int = 2,
        include_listings: bool = True,
        include_ccl: bool = True,
        district_codes: list[str] | None = None,
    ) -> None:
        self.tx_page_size = tx_page_size
        self.max_tx_pages = max_tx_pages
        self.lookback_days = lookback_days
        self.listing_pages_per_district = listing_pages_per_district
        self.include_listings = include_listings
        self.include_ccl = include_ccl
        self.district_codes = district_codes or list(CENTANET_DISTRICT_TYPECODES.keys())

    async def scrape_all(self) -> ScrapeBundle:
        bundle = ScrapeBundle(source=self.source_name)
        today = datetime.now(HKT).date()
        cutoff_date = (
            today - timedelta(days=self.lookback_days)
            if self.lookback_days is not None
            else None
        )

        extra_headers = {
            "Origin": "https://hk.centanet.com",
            "Referer": "https://hk.centanet.com/findproperty/list/transaction",
            "Content-Type": "application/json",
        }

        async with create_http_client(extra_headers) as client:
            for district_code in self.district_codes:
                type_codes = CENTANET_DISTRICT_TYPECODES.get(district_code)
                if not type_codes:
                    continue
                # 1. Paginated Actual Transactions
                try:
                    tx_items = await self._fetch_district_transactions(
                        client, type_codes, cutoff_date=cutoff_date
                    )
                    for item in tx_items:
                        dto = self._parse_transaction_item(item, district_code)
                        if dto:
                            if cutoff_date and dto.tx_date < cutoff_date:
                                continue
                            bundle.transactions.append(dto)
                except Exception as exc:
                    bundle.warnings.append(f"Centanet tx [{district_code}]: {repr(exc)}")

                await self.polite_delay(0.6, 1.4)

                # 2. Active Asking Listings
                if self.include_listings:
                    try:
                        post_items = await self._fetch_district_listings(client, type_codes)
                        for item in post_items:
                            dto = self._parse_listing_item(item, district_code, today)
                            if dto:
                                bundle.listings.append(dto)
                    except Exception as exc:
                        bundle.warnings.append(f"Centanet listings [{district_code}]: {repr(exc)}")

                    await self.polite_delay(0.6, 1.4)

            # 3. Macro Weekly CCL Benchmarks
            if self.include_ccl:
                try:
                    bundle.ccl_records = await self._fetch_ccl_records(client)
                except Exception as exc:
                    bundle.warnings.append(f"Centanet CCL: {repr(exc)}")

        return bundle

    async def _fetch_district_transactions(
        self,
        client,
        type_codes: list[str],
        cutoff_date: date | None = None,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        size = self.tx_page_size
        max_pages = self.max_tx_pages

        for page_idx in range(max_pages):
            payload = {
                "postType": "Sale",
                "typeCodes": type_codes,
                "offset": page_idx * size,
                "size": size,
            }
            resp = await client.post(TX_SEARCH_URL, json=payload)
            check_for_antibot(resp.text[:2000], resp.status_code)
            resp.raise_for_status()
            batch = resp.json().get("data") or []
            if not batch:
                break
            results.extend(batch)

            if len(batch) < size:
                break

            if cutoff_date is not None:
                batch_dates = [
                    d
                    for d in (
                        _parse_iso_date(it.get("insDate") or it.get("regDate"))
                        for it in batch
                    )
                    if d is not None
                ]
                # Stop once the entire page (or newest/median date on page) is older than cutoff
                if batch_dates and max(batch_dates) < cutoff_date:
                    break

            if page_idx + 1 < max_pages:
                await self.polite_delay(0.35, 0.85)

        return results

    async def _fetch_district_listings(self, client, type_codes: list[str]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        page_size = 48
        for page_idx in range(self.listing_pages_per_district):
            payload = {
                "postType": "Sale",
                "typeCodes": type_codes,
                "offset": page_idx * page_size,
                "size": page_size,
            }
            resp = await client.post(
                POST_SEARCH_URL,
                json=payload,
                headers={"Referer": "https://hk.centanet.com/findproperty/list/buy"},
            )
            check_for_antibot(resp.text[:2000], resp.status_code)
            resp.raise_for_status()
            batch = resp.json().get("data") or []
            results.extend(batch)
            if len(batch) < page_size:
                break
            if page_idx + 1 < self.listing_pages_per_district:
                await self.polite_delay(0.5, 1.1)
        return results

    def _resolve_estate(self, item: dict[str, Any], district_code: str) -> EstateDef | None:
        parts = [
            str(item.get("bigEstateName") or ""),
            str(item.get("estateName") or ""),
            str(item.get("buildingName") or ""),
            str(((item.get("displayText") or {}).get("addr") or {}).get("line1") or ""),
        ]
        combined = " ".join(p for p in parts if p).strip()
        return match_estate(combined, district_hint=district_code)

    def _parse_transaction_item(self, item: dict[str, Any], district_code: str) -> RawTransactionDTO | None:
        if str(item.get("postType") or "").upper() != "S":
            return None

        estate = self._resolve_estate(item, district_code)
        if not estate:
            return None

        area = float(item.get("nArea") or 0)
        price = int(round(float(item.get("transactionPrice") or 0)))
        if area <= 100 or price < 1_000_000:
            return None

        psf = float(item.get("nUnitPrice") or round(price / area, 1))
        tx_dt = _parse_iso_date(item.get("insDate") or item.get("regDate"))
        if not tx_dt:
            return None

        prev_price = float(item.get("prevTransactionPrice") or 0)
        gain_pct: float | None = None
        if prev_price > 100_000:
            gain_pct = round(((price - prev_price) / prev_price) * 100.0, 2)
        elif item.get("gainPercent") is not None:
            try:
                gain_pct = round(float(item["gainPercent"]), 2)
            except (TypeError, ValueError):
                gain_pct = None

        phase_part = str(item.get("estateName") or "").strip()
        bldg_part = str(item.get("buildingName") or "").strip()
        block_or_phase = " ".join(
            p for p in (phase_part, bldg_part) if p and p != estate.name_zh
        ).strip() or None

        raw_url = str(item.get("detailUrl") or item.get("url") or "").strip()
        if raw_url:
            if raw_url.startswith("/"):
                source_url: str | None = f"https://hk.centanet.com{raw_url}"
            elif raw_url.startswith("http"):
                source_url = raw_url
            else:
                source_url = f"https://hk.centanet.com/findproperty/{raw_url}"
        else:
            source_url = (
                f"https://hk.centanet.com/findproperty/list/transaction?q={quote(estate.name_zh)}"
            )

        return RawTransactionDTO(
            source=self.source_name,
            source_tx_id=str(item.get("id") or "") or None,
            source_url=source_url,
            district_code=estate.district_code,
            sub_district_code=estate.sub_district_code,
            estate_code=estate.code,
            housing_type=estate.housing_type,
            tx_date=tx_dt,
            block_or_phase=block_or_phase,
            floor_band=str(item.get("yAxis") or "").strip() or None,
            unit=str(item.get("xAxis") or "").strip() or None,
            saleable_area_sqft=area,
            price_hkd=price,
            price_per_sqft=psf,
            gain_loss_pct=gain_pct,
        )

    def _parse_listing_item(
        self, item: dict[str, Any], district_code: str, observed_date: date
    ) -> RawListingDTO | None:
        if str(item.get("postType") or "S").upper() != "S":
            return None

        estate = self._resolve_estate(item, district_code)
        if not estate:
            return None

        area = float(item.get("nSize") or (item.get("areaInfo") or {}).get("nSize") or 0)
        price = int(round(float(item.get("salePrice") or (item.get("priceInfo") or {}).get("price") or 0)))
        if area <= 100 or price < 1_000_000:
            return None

        psf = float(
            item.get("nUnitPrice")
            or (item.get("unitPriceInfo") or {}).get("nUnitPrice")
            or round(price / area, 1)
        )

        orig_raw = item.get("salePriceOriginal") or (item.get("priceHistoryInfo") or {}).get("price")
        prev_price = int(round(float(orig_raw))) if orig_raw else None
        cut_amt: int | None = None
        cut_pct: float | None = None
        is_cut = bool(item.get("isDiscountPost"))

        if prev_price and prev_price > price:
            cut_amt = prev_price - price
            cut_pct = round((cut_amt / prev_price) * 100.0, 2)
            is_cut = True

        addr_lines = (item.get("displayText") or {}).get("addr") or {}
        title = " ".join(
            str(addr_lines.get(k) or "").strip() for k in ("line1", "line2") if addr_lines.get(k)
        ).strip() or estate.name_zh

        phase_part = str(item.get("estateName") or "").strip()
        bldg_part = str(item.get("buildingName") or "").strip()
        block_or_phase = " ".join(
            p for p in (phase_part, bldg_part) if p and p != estate.name_zh
        ).strip() or None

        bedrooms, bedrooms_estimated = infer_bedrooms(
            explicit_count=item.get("bedroomCount") or item.get("roomCount") or item.get("bedroom"),
            text=title,
            area_sqft=area,
        )

        return RawListingDTO(
            observed_date=observed_date,
            source=self.source_name,
            source_listing_id=str(item.get("refNo") or item.get("id") or "") or None,
            listing_url=item.get("detailUrl"),
            district_code=estate.district_code,
            sub_district_code=estate.sub_district_code,
            estate_code=estate.code,
            housing_type=estate.housing_type,
            title=title,
            block_or_phase=block_or_phase,
            floor_band=str(item.get("yAxis") or "").strip() or None,
            saleable_area_sqft=area,
            asking_price_hkd=price,
            asking_psf=psf,
            previous_price_hkd=prev_price,
            price_cut_amount_hkd=cut_amt,
            price_cut_pct=cut_pct,
            is_price_cut=is_cut,
            bedrooms=bedrooms,
            bedrooms_estimated=bedrooms_estimated,
        )

    async def _fetch_ccl_records(self, client) -> list[CCLRecordDTO]:
        resp = await client.get(CCL_CHART_URL, headers={"Referer": CCL_INDEX_PAGE_URL})
        resp.raise_for_status()
        raw = resp.json().get("rawData") or {}

        dates = raw.get("realContractEndDate") or raw.get("times") or []
        series_map = {
            "CCL": raw.get("ccl") or [],
            "CCL_HK_ISLAND": raw.get("cclHK") or raw.get("cclHKI") or [],
            "CCL_KOWLOON": raw.get("cclKLN") or [],
            "CCL_NT_EAST": raw.get("cclNTE") or [],
            "CCL_NT_WEST": raw.get("cclNTW") or [],
        }

        records: list[CCLRecordDTO] = []
        latest_week: date | None = None

        for index_type, values in series_map.items():
            valid_pairs: list[tuple[date, float]] = []
            for idx, val in enumerate(values):
                if val is None or idx >= len(dates):
                    continue
                wk = _parse_iso_date(dates[idx])
                if wk:
                    valid_pairs.append((wk, float(val)))

            tail = valid_pairs[-104:]
            for i, (wk, val) in enumerate(tail):
                wow: float | None = None
                if i > 0 and tail[i - 1][1] > 0:
                    wow = round(((val - tail[i - 1][1]) / tail[i - 1][1]) * 100.0, 2)
                records.append(
                    CCLRecordDTO(
                        week_date=wk,
                        index_type=index_type,
                        index_value=round(val, 2),
                        wow_change_pct=wow,
                    )
                )
                if index_type == "CCL":
                    latest_week = wk

        try:
            html_resp = await client.get(
                CCL_INDEX_PAGE_URL,
                headers={"Accept": "text/html,application/xhtml+xml"},
            )
            if html_resp.status_code == 200 and latest_week:
                soup = BeautifulSoup(html_resp.text, "lxml")
                for tlt in soup.select(".tlt"):
                    if "大型屋苑領先指數" in tlt.get_text(strip=True):
                        parent = tlt.parent
                        cnt_el = parent.select_one(".count") if parent else None
                        if cnt_el:
                            mass_val = float(re.sub(r"[^\d.]", "", cnt_el.get_text(strip=True)))
                            diff_el = parent.select_one(".diff-count") if parent else None
                            wow_mass: float | None = None
                            if diff_el:
                                m = re.search(r"([\d.]+)\s*%", diff_el.get_text())
                                if m:
                                    sign = -1.0 if "down" in " ".join(diff_el.get("class") or []) else 1.0
                                    wow_mass = round(sign * float(m.group(1)), 2)
                            records.append(
                                CCLRecordDTO(
                                    week_date=latest_week,
                                    index_type="CCL_MASS",
                                    index_value=round(mass_val, 2),
                                    wow_change_pct=wow_mass,
                                )
                            )
                        break
        except Exception:
            pass

        return records
