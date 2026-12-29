from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.config import EstateDef, match_estate, settings
from scrapers.base import (
    BaseScraperAdapter,
    RawListingDTO,
    RawTransactionDTO,
    ScrapeBundle,
    infer_bedrooms,
)
from scrapers.browser import check_for_antibot, create_http_client, create_playwright_context

HKT = ZoneInfo(settings.tz)

MIDLAND_MEGAMENU_API = "https://data.midland.com.hk/widget/v1/megamenu?lang=zh-hk&unit=feet&currency=HKD"
MIDLAND_TX_API = "https://data.midland.com.hk/search/v2/transactions"
MIDLAND_BUY_API = "https://data.midland.com.hk/search/v2/properties"

MIDLAND_DISTRICT_FILTERS: dict[str, dict[str, str]] = {
    "west_kowloon": {"intdist_ids": "53ND20013,53ND20014"},
    "tko": {"intdist_ids": "53ND20020"},
    "tsing_yi": {"intdist_ids": "53ND30002,53ND30001"},
    "to_kwa_wan": {"intdist_ids": "53ND20002"},
    "hung_hom": {"intdist_ids": "53ND20007"},
    "tsuen_wan": {"intdist_ids": "53ND30001"},
    "kowloon_bay": {"intdist_ids": "53ND20003"},
    "sha_tin": {"intdist_ids": "53ND30003"},
    "taikoo": {"intdist_ids": "53ND10004"},
    "cheung_sha_wan": {"intdist_ids": "53ND20013"},
    "nam_cheong": {"intdist_ids": "53ND20011,53ND20013"},
    "olympic": {"intdist_ids": "53ND20010,130ND20019"},
}


def _parse_iso_dt(val: str | None) -> date | None:
    if not val:
        return None
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", val)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


class MidlandAdapter(BaseScraperAdapter):
    source_name = "midland"

    def __init__(
        self,
        district_codes: list[str] | None = None,
        estates: Any = None,
        max_tx_pages: int = 2,
        lookback_days: int | None = None,
        include_listings: bool = True,
    ) -> None:
        self.district_codes = district_codes or list(MIDLAND_DISTRICT_FILTERS.keys())
        self.max_tx_pages = max_tx_pages
        self.lookback_days = lookback_days
        self.include_listings = include_listings

    async def _acquire_bearer_token(self) -> str | None:
        token: str | None = None
        async with create_playwright_context() as ctx:
            page = await ctx.new_page()

            def on_request(req):
                nonlocal token
                auth = req.headers.get("authorization", "")
                if auth.lower().startswith("bearer ") and not token:
                    token = auth

            page.on("request", on_request)
            try:
                resp = await page.goto(
                    "https://www.midland.com.hk/zh-hk/list/transaction",
                    wait_until="domcontentloaded",
                    timeout=25000,
                )
                await page.wait_for_timeout(3500)
                html = await page.content()
                check_for_antibot(html[:6000], resp.status if resp else None)
            finally:
                await page.close()
        return token

    async def _discover_dynamic_district_ids(self, client) -> dict[str, str]:
        found: dict[str, set[str]] = {
            k: set(v["intdist_ids"].split(","))
            for k, v in MIDLAND_DISTRICT_FILTERS.items()
        }
        try:
            resp = await client.get(MIDLAND_MEGAMENU_API)
            if resp.status_code == 200:
                text = resp.text
                for name_kw, d_code in (
                    ("荔枝角", "west_kowloon"),
                    ("四小龍", "west_kowloon"),
                    ("長沙灣", "cheung_sha_wan"),
                    ("深水埗", "cheung_sha_wan"),
                    ("南昌", "nam_cheong"),
                    ("將軍澳", "tko"),
                    ("青衣", "tsing_yi"),
                    ("土瓜灣", "to_kwa_wan"),
                    ("紅磡", "hung_hom"),
                    ("黃埔", "hung_hom"),
                    ("荃灣", "tsuen_wan"),
                    ("荃灣西", "tsuen_wan"),
                    ("麗城", "tsuen_wan"),
                    ("大窩口", "tsuen_wan"),
                    ("九龍灣", "kowloon_bay"),
                    ("沙田", "sha_tin"),
                    ("太古", "taikoo"),
                    ("鰂魚涌", "taikoo"),
                    ("康怡", "taikoo"),
                    ("奧運", "olympic"),
                ):
                    for m in re.finditer(
                        rf'"{name_kw}[^"]*"[^{{}}]*?"intdist_ids"\s*:\s*"([^"]+)"',
                        text,
                    ):
                        found[d_code].add(m.group(1))
        except Exception:
            pass
        return {k: ",".join(sorted(v)) for k, v in found.items()}

    async def scrape_all(self) -> ScrapeBundle:
        bundle = ScrapeBundle(source=self.source_name)
        today = datetime.now(HKT).date()
        cutoff_date = (
            today - timedelta(days=self.lookback_days)
            if self.lookback_days is not None
            else None
        )

        token = await self._acquire_bearer_token()
        if not token:
            bundle.warnings.append("Midland: unable to acquire anonymous API bearer token")
            return bundle

        headers = {
            "Authorization": token,
            "Origin": "https://www.midland.com.hk",
            "Referer": "https://www.midland.com.hk/",
        }

        async with create_http_client(headers) as client:
            dist_id_map = await self._discover_dynamic_district_ids(client)

            for idx, d_code in enumerate(self.district_codes):
                intdist = dist_id_map.get(d_code, "")
                if not intdist:
                    continue
                try:
                    # 1. Paginated Sale Transactions
                    limit = 48
                    for page_num in range(1, self.max_tx_pages + 1):
                        tx_resp = await client.get(
                            MIDLAND_TX_API,
                            params={
                                "lang": "zh-hk",
                                "currency": "HKD",
                                "unit": "feet",
                                "tx_type": "S",
                                "tx_date": "3year",
                                "intdist_ids": intdist,
                                "page": page_num,
                                "limit": limit,
                            },
                        )
                        if tx_resp.status_code != 200:
                            break
                        batch = tx_resp.json().get("result") or []
                        if not batch:
                            break

                        batch_dates: list[date] = []
                        for item in batch:
                            dt = _parse_iso_dt(item.get("tx_date"))
                            if dt:
                                batch_dates.append(dt)
                            dto = self._parse_tx(item, d_code)
                            if dto:
                                if cutoff_date and dto.tx_date < cutoff_date:
                                    continue
                                bundle.transactions.append(dto)

                        if len(batch) < limit:
                            break
                        if cutoff_date and batch_dates and max(batch_dates) < cutoff_date:
                            break
                        if page_num < self.max_tx_pages:
                            await self.polite_delay(0.35, 0.85)

                    # 2. Active Sale Listings
                    if self.include_listings:
                        await self.polite_delay(0.5, 1.1)
                        buy_resp = await client.get(
                            MIDLAND_BUY_API,
                            params={
                                "lang": "zh-hk",
                                "currency": "HKD",
                                "unit": "feet",
                                "tx_type": "S",
                                "intdist_ids": intdist,
                                "page": 1,
                                "limit": 48,
                            },
                        )
                        if buy_resp.status_code == 200:
                            for item in buy_resp.json().get("result") or []:
                                dto = self._parse_listing(item, d_code, today)
                                if dto:
                                    bundle.listings.append(dto)
                except Exception as exc:
                    bundle.warnings.append(f"Midland [{d_code}]: {repr(exc)}")

                if idx + 1 < len(self.district_codes):
                    await self.polite_delay(0.6, 1.3)

        return bundle

    def _resolve_estate(self, item: dict[str, Any], district_code: str) -> EstateDef | None:
        est_name = ((item.get("estate") or {}).get("name") or "").strip()
        phase_name = ((item.get("phase") or {}).get("name") or "").strip()
        bldg_name = ((item.get("building") or {}).get("name") or "").strip()
        combined = " ".join(p for p in (est_name, phase_name, bldg_name) if p)
        return match_estate(combined, district_hint=district_code)

    def _parse_tx(self, item: dict[str, Any], district_code: str) -> RawTransactionDTO | None:
        if str(item.get("tx_type") or "").upper() != "S":
            return None
        estate = self._resolve_estate(item, district_code)
        if not estate:
            return None

        area = float(item.get("net_area") or 0)
        price = int(round(float(item.get("price") or 0)))
        if area <= 100 or price < 1_000_000:
            return None

        tx_dt = _parse_iso_dt(item.get("tx_date"))
        if not tx_dt:
            return None

        psf = float(item.get("net_ft_price") or round(price / area, 1))
        gain = item.get("gain") or item.get("gain_percent")
        gain_pct: float | None = None
        if gain is not None:
            try:
                gain_pct = round(float(gain), 2)
            except (TypeError, ValueError):
                gain_pct = None

        phase_name = ((item.get("phase") or {}).get("name") or "").strip()
        bldg_name = ((item.get("building") or {}).get("name") or "").strip()
        block_or_phase = " ".join(p for p in (phase_name, bldg_name) if p).strip() or None
        floor_band = ((item.get("floor_level") or {}).get("name") or "").strip() or None
        unit = str(item.get("flat") or "").strip() or None

        raw_url = str(item.get("detail_url") or item.get("url") or "").strip()
        if raw_url:
            source_url: str | None = (
                f"https://www.midland.com.hk{raw_url}"
                if raw_url.startswith("/")
                else raw_url
                if raw_url.startswith("http")
                else f"https://www.midland.com.hk/zh-hk/{raw_url}"
            )
        else:
            est_code = str((item.get("estate") or {}).get("code") or "").strip()
            tx_id_str = str(item.get("id") or "").strip()
            if est_code:
                source_url = f"https://www.midland.com.hk/zh-hk/estate/{est_code}"
            elif tx_id_str:
                source_url = f"https://www.midland.com.hk/zh-hk/transaction/{tx_id_str}"
            else:
                source_url = None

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
            floor_band=floor_band,
            unit=unit,
            saleable_area_sqft=area,
            price_hkd=price,
            price_per_sqft=psf,
            gain_loss_pct=gain_pct,
        )

    def _parse_listing(
        self, item: dict[str, Any], district_code: str, observed_date: date
    ) -> RawListingDTO | None:
        estate = self._resolve_estate(item, district_code)
        if not estate:
            return None

        area = float(item.get("net_area") or 0)
        price = int(round(float(item.get("price_hkd") or item.get("price") or 0)))
        if area <= 100 or price < 1_000_000:
            return None

        psf = float(item.get("price_over_net_area") or round(price / area, 1))
        adjust = item.get("adjust") or {}
        is_cut = bool(adjust.get("sell")) or ("discount" in str(item.get("tags") or "").lower())
        prev_price_raw = item.get("prev_price") or adjust.get("prev_price")
        prev_price = int(round(float(prev_price_raw))) if prev_price_raw else None
        cut_amt: int | None = None
        cut_pct: float | None = None
        if prev_price and prev_price > price:
            cut_amt = prev_price - price
            cut_pct = round((cut_amt / prev_price) * 100.0, 2)
            is_cut = True

        serial_no = str(item.get("serial_no") or item.get("id") or "") or None
        floor_band = ((item.get("floor_level") or {}).get("name") or "").strip() or None
        phase_name = ((item.get("phase") or {}).get("name") or "").strip()
        bldg_name = ((item.get("building") or {}).get("name") or "").strip()
        block_or_phase = " ".join(p for p in (phase_name, bldg_name) if p).strip() or None
        title = f"{estate.name_zh} {block_or_phase or ''} {floor_band or ''}".strip()
        bedrooms, bedrooms_estimated = infer_bedrooms(
            explicit_count=item.get("bedroom") or item.get("bedroom_count") or item.get("room"),
            text=f"{title} {item.get('title') or ''}",
            area_sqft=area,
        )

        return RawListingDTO(
            observed_date=observed_date,
            source=self.source_name,
            source_listing_id=serial_no,
            listing_url=item.get("url_desc")
            or (f"https://www.midland.com.hk/zh-hk/property/{serial_no}" if serial_no else None),
            district_code=estate.district_code,
            sub_district_code=estate.sub_district_code,
            estate_code=estate.code,
            housing_type=estate.housing_type,
            title=title,
            block_or_phase=block_or_phase,
            floor_band=floor_band,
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
