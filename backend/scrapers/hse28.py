from __future__ import annotations

import asyncio
import re
from datetime import date, datetime, timedelta
from urllib.parse import quote, unquote, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from app.config import ESTATES, EstateDef, settings
from scrapers.base import (
    BaseScraperAdapter,
    RawListingDTO,
    RawTransactionDTO,
    ScrapeBundle,
    infer_bedrooms,
)
from scrapers.browser import check_for_antibot, create_http_client

HKT = ZoneInfo(settings.tz)

DOSEARCH_URL = "https://www.28hse.com/property/dosearch"
RETRY_BACKOFFS_SEC = (2.0, 4.0, 8.0)


def _parse_hkd_millions(text: str) -> int | None:
    if not text:
        return None
    cleaned = text.replace(",", "")
    m_wan = re.search(r"(\d+(?:\.\d+)?)\s*萬", cleaned)
    if m_wan:
        return int(round(float(m_wan.group(1)) * 10_000))
    m_raw = re.search(r"\$\s*(\d{7,10})", cleaned)
    if m_raw:
        return int(m_raw.group(1))
    return None


def _matches_estate_alias(text_or_path: str, estate: EstateDef) -> bool:
    decoded = unquote(text_or_path or "").upper()
    return any(alias.upper() in decoded for alias in estate.aliases)


class Hse28Adapter(BaseScraperAdapter):
    source_name = "28hse"

    def __init__(
        self,
        estates: tuple[EstateDef, ...] | None = None,
        lookback_days: int | None = None,
    ) -> None:
        self.estates = estates or ESTATES
        self.lookback_days = lookback_days

    async def _request_with_retry(
        self, client: httpx.AsyncClient, method: str, url: str, **kwargs
    ) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt, delay_s in enumerate(RETRY_BACKOFFS_SEC, start=1):
            try:
                resp = await client.request(method, url, **kwargs)
                check_for_antibot(resp.text[:3000], resp.status_code)
                if resp.status_code in (500, 502, 503, 504, 429) and attempt < len(RETRY_BACKOFFS_SEC):
                    await asyncio.sleep(delay_s)
                    continue
                return resp
            except (httpx.TransportError, httpx.TimeoutException, OSError) as exc:
                last_exc = exc
                if attempt < len(RETRY_BACKOFFS_SEC):
                    await asyncio.sleep(delay_s)
                    continue
                raise
        if last_exc:
            raise last_exc
        raise RuntimeError(f"28Hse request exhausted retries: {url}")

    async def scrape_all(self) -> ScrapeBundle:
        bundle = ScrapeBundle(source=self.source_name)
        today = datetime.now(HKT).date()
        cutoff_date = (
            today - timedelta(days=self.lookback_days)
            if self.lookback_days is not None
            else None
        )

        async with create_http_client({"Referer": "https://www.28hse.com/buy"}) as client:
            for idx, estate in enumerate(self.estates):
                try:
                    listings, estate_detail_url = await self._scrape_estate_listings(
                        client, estate, today
                    )
                    bundle.listings.extend(listings)

                    if estate_detail_url:
                        await self.polite_delay(0.5, 1.2)
                        txs = await self._scrape_estate_transactions(
                            client, estate, estate_detail_url, cutoff_date=cutoff_date
                        )
                        bundle.transactions.extend(txs)
                except Exception as exc:
                    bundle.warnings.append(f"28Hse [{estate.name_zh}]: {repr(exc)}")

                if idx + 1 < len(self.estates):
                    await self.polite_delay(0.6, 1.4)

        return bundle

    async def _scrape_estate_listings(
        self, client: httpx.AsyncClient, estate: EstateDef, observed_date: date
    ) -> tuple[list[RawListingDTO], str | None]:
        encoded_kw = quote(estate.name_zh)
        form_data = (
            f"page=1&searchText={encoded_kw}&buyRent=buy&propertyDoSearchVersion=2.0"
        )
        resp = await self._request_with_retry(
            client,
            "POST",
            DOSEARCH_URL,
            data={"form_data": form_data},
            headers={
                "Referer": "https://www.28hse.com/buy",
                "X-Requested-With": "XMLHttpRequest",
            },
        )
        resp.raise_for_status()

        payload = resp.json()
        html = (((payload.get("data") or {}).get("results")) or {}).get("resultContentHtml") or ""
        if not html:
            return [], None

        soup = BeautifulSoup(html, "lxml")

        # Strict estate_detail_url discovery: verify anchor text OR URL path matches estate.aliases
        estate_detail_url: str | None = None
        for a_tag in soup.select("a[href*='/estate/detail/']"):
            href = (a_tag.get("href") or "").split("?")[0].rstrip("/")
            anchor_text = a_tag.get_text(" ", strip=True)
            if "/estate/detail/" not in href:
                continue
            # Avoid district-level detail links like /estate/detail/將軍澳-27319 unless estate alias matches
            path_slug = urlsplit(href).path
            if _matches_estate_alias(path_slug, estate) or _matches_estate_alias(anchor_text, estate):
                # Strip trailing /transaction or /history if link already points to subpage
                m_base = re.match(r"^(https?://[^/]+/estate/detail/[^/]+)", href)
                estate_detail_url = m_base.group(1) if m_base else href
                break

        listings: list[RawListingDTO] = []
        for card in soup.select(".item.property_item"):
            card_text = card.get_text(" ", strip=True)
            district_area_el = card.select_one(".district_area")
            area_label = district_area_el.get_text(" ", strip=True) if district_area_el else card_text
            if not any(alias.upper() in area_label.upper() for alias in estate.aliases):
                continue

            if any(tok in card_text for tok in ("車位", "停車場", "商舖")):
                continue

            img_link_el = card.select_one("a.detail_page")
            hdr_link_el = card.select_one(".header a.detail_page") or img_link_el
            listing_id = (hdr_link_el.get("attr1") if hdr_link_el else None) or (
                img_link_el.get("attr1") if img_link_el else None
            )
            listing_url = hdr_link_el.get("href") if hdr_link_el else None
            title = hdr_link_el.get_text(" ", strip=True) if hdr_link_el else estate.name_zh

            unit_desc_el = card.select_one(".unit_desc")
            unit_desc = unit_desc_el.get_text(" ", strip=True) if unit_desc_el else ""
            floor_band: str | None = None
            for fb in ("極高層", "高層", "中層", "低層", "地下", "連天台"):
                if fb in unit_desc or fb in title:
                    floor_band = fb
                    break

            area_price_el = card.select_one(".areaUnitPrice")
            area_price_txt = area_price_el.get_text(" ", strip=True) if area_price_el else card_text
            m_area = re.search(r"實用(?:面積)?\s*[:：]?\s*([\d,]+)\s*呎", area_price_txt)
            if not m_area:
                continue
            area_sqft = float(m_area.group(1).replace(",", ""))
            if area_sqft <= 100:
                continue

            price_el = card.select_one(".extra .red.large.label, .extra .price")
            price_txt = price_el.get_text(" ", strip=True) if price_el else card_text
            asking_hkd = _parse_hkd_millions(price_txt)
            if not asking_hkd or asking_hkd < 1_000_000:
                continue

            m_psf = re.search(r"@\s*([\d,]+)", area_price_txt)
            asking_psf = (
                float(m_psf.group(1).replace(",", ""))
                if m_psf
                else round(asking_hkd / area_sqft, 1)
            )

            is_cut = any(
                kw in card_text
                for kw in ("減價", "劈價", "降價", "急讓減", "累減", "再減")
            )
            prev_hkd: int | None = None
            cut_amt: int | None = None
            cut_pct: float | None = None
            m_cut_pct = re.search(r"減(?:價)?\s*(\d+(?:\.\d+)?)\s*%", card_text)
            if m_cut_pct:
                cut_pct = round(float(m_cut_pct.group(1)), 2)
                is_cut = True
                if 0 < cut_pct < 60:
                    prev_hkd = int(round(asking_hkd / (1.0 - cut_pct / 100.0), -4))
                    cut_amt = prev_hkd - asking_hkd

            bedrooms, bedrooms_estimated = infer_bedrooms(
                text=f"{unit_desc} {title} {card_text}",
                area_sqft=area_sqft,
            )

            listings.append(
                RawListingDTO(
                    observed_date=observed_date,
                    source=self.source_name,
                    source_listing_id=str(listing_id) if listing_id else None,
                    listing_url=listing_url,
                    district_code=estate.district_code,
                    sub_district_code=estate.sub_district_code,
                    estate_code=estate.code,
                    housing_type=estate.housing_type,
                    title=title[:240],
                    block_or_phase=unit_desc[:60] if unit_desc else None,
                    floor_band=floor_band,
                    saleable_area_sqft=area_sqft,
                    asking_price_hkd=asking_hkd,
                    asking_psf=asking_psf,
                    previous_price_hkd=prev_hkd,
                    price_cut_amount_hkd=cut_amt,
                    price_cut_pct=cut_pct,
                    is_price_cut=is_cut,
                    bedrooms=bedrooms,
                    bedrooms_estimated=bedrooms_estimated,
                )
            )

        return listings, estate_detail_url

    async def _scrape_estate_transactions(
        self,
        client: httpx.AsyncClient,
        estate: EstateDef,
        estate_detail_url: str,
        cutoff_date: date | None = None,
    ) -> list[RawTransactionDTO]:
        parts = urlsplit(estate_detail_url)
        safe_detail_url = urlunsplit(
            (parts.scheme, parts.netloc, quote(parts.path, safe="/-"), parts.query, parts.fragment)
        )
        tx_url = f"{safe_detail_url}/transaction"
        resp = await self._request_with_retry(
            client, "GET", tx_url, headers={"Referer": safe_detail_url}
        )
        if resp.status_code != 200:
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        transactions: list[RawTransactionDTO] = []

        for tr in soup.select("table tr"):
            row_txt = re.sub(r"\s+", " ", tr.get_text(" | ", strip=True))
            m_date = re.search(r"(\d{4})-(\d{2})-(\d{2})", row_txt)
            if not m_date:
                continue
            tx_dt = date(int(m_date.group(1)), int(m_date.group(2)), int(m_date.group(3)))
            if cutoff_date and tx_dt < cutoff_date:
                continue

            if "租" in row_txt and "萬元" not in row_txt:
                continue

            m_area = re.search(r"實\s*([\d,]+)\s*呎", row_txt)
            price_hkd = _parse_hkd_millions(row_txt)
            if not m_area or not price_hkd or price_hkd < 1_000_000:
                continue
            area_sqft = float(m_area.group(1).replace(",", ""))
            if area_sqft <= 100:
                continue

            m_psf = re.search(r"@\s*\|\s*\$\s*([\d,]+)|@\s*\$?\s*([\d,]+)", row_txt)
            psf_str = (m_psf.group(1) or m_psf.group(2)) if m_psf else None
            psf = float(psf_str.replace(",", "")) if psf_str else round(price_hkd / area_sqft, 1)

            gain_pct: float | None = None
            m_gain = re.search(r"([+-])\s*(\d+(?:\.\d+)?)\s*%", row_txt)
            if m_gain:
                sign = -1.0 if m_gain.group(1) == "-" else 1.0
                gain_pct = round(sign * float(m_gain.group(2)), 2)

            deal_a = tr.select_one("a[href*='deal-']")
            deal_id: str | None = None
            source_url: str | None = tx_url
            if deal_a:
                href = str(deal_a.get("href") or "").strip()
                if href:
                    if href.startswith("/"):
                        source_url = f"https://www.28hse.com{href}"
                    elif href.startswith("http"):
                        source_url = href
                m_deal = re.search(r"deal-(\d+)", href)
                if m_deal:
                    deal_id = m_deal.group(1)

            prefix = row_txt[: m_date.start()].replace("|", " ").strip()
            prefix_clean = prefix.replace(estate.name_zh, "").strip()
            floor_band: str | None = None
            m_fl = re.search(r"(\d+\s*樓|[高中低]層|極高層)", prefix_clean)
            if m_fl:
                floor_band = m_fl.group(1).replace(" ", "")
            m_unit = re.search(r"([A-Z0-9]{1,3}\s*室)", prefix_clean)
            unit = m_unit.group(1).replace(" ", "") if m_unit else None
            m_blk = re.search(r"(\d+\s*座|第?[一二三四五六七八九十\d]+期)", prefix_clean)
            blk = m_blk.group(1).replace(" ", "") if m_blk else None

            transactions.append(
                RawTransactionDTO(
                    source=self.source_name,
                    source_tx_id=deal_id,
                    source_url=source_url,
                    district_code=estate.district_code,
                    sub_district_code=estate.sub_district_code,
                    estate_code=estate.code,
                    housing_type=estate.housing_type,
                    tx_date=tx_dt,
                    block_or_phase=blk,
                    floor_band=floor_band,
                    unit=unit,
                    saleable_area_sqft=area_sqft,
                    price_hkd=price_hkd,
                    price_per_sqft=psf,
                    gain_loss_pct=gain_pct,
                )
            )

        return transactions
