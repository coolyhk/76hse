from __future__ import annotations

import re
from datetime import date, datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from app.config import match_estate, settings
from scrapers.base import (
    BaseScraperAdapter,
    RawListingDTO,
    RawTransactionDTO,
    ScrapeBundle,
    infer_bedrooms,
)
from scrapers.browser import create_playwright_context, fetch_html_with_playwright

HKT = ZoneInfo(settings.tz)

# Verified live Ricacorp estate slugs per target district (each page yields 10-20 real cards)
RICACORP_ESTATE_SLUGS: dict[str, list[str]] = {
    "west_kowloon": [
        "昇悅居-estate-四小龍-hma-hk",
        "碧海藍天-estate-四小龍-hma-hk",
        "宇晴軒-bigest-四小龍-hma-hk",
        "泓景臺-bigest-四小龍-hma-hk",
    ],
    "tko": [
        "將軍澳中心-bigest-將軍澳-hma-hk",
        "維景灣畔-bigest-調景嶺-hma-hk",
        "東港城-estate-坑口-hma-hk",
        "日出康城-bigest-康城-hma-hk",
    ],
    "tsing_yi": [
        "盈翠半島-bigest-青衣-hma-hk",
        "海欣花園-estate-青衣-hma-hk",
        "藍澄灣-bigest-青衣-hma-hk",
        "翠怡花園-bigest-青衣-hma-hk",
        "綠悠雅苑-estate-青衣-hma-hk",
        "宏福花園-estate-青衣-hma-hk",
    ],
    "to_kwa_wan": [
        "翔龍灣-estate-土瓜灣-hma-hk",
        "傲雲峰-estate-土瓜灣-hma-hk",
    ],
    "hung_hom": [
        "黃埔花園-bigest-紅磡-hma-hk",
        "海逸豪園-bigest-黃埔-hma-hk",
        "海濱南岸-estate-紅磡-hma-hk",
        "紅磡灣中心-estate-紅磡-hma-hk",
        "維港．星岸-estate-黃埔-hma-hk",
    ],
    "tsuen_wan": [
        "麗城花園-bigest-麗城-hma-hk",
        "昇柏山-single-大窩口-hma-hk",
        "灣景花園-estate-麗城-hma-hk",
        "萬景峯-estate-荃灣市中心-hma-hk",
        "海之戀-bigest-荃灣西-hma-hk",
        "全．城滙-estate-荃灣西-hma-hk",
        "柏傲灣-estate-荃灣西-hma-hk",
        "環宇海灣-estate-荃灣西-hma-hk",
        "爵悅庭-estate-荃灣西-hma-hk",
        "荃景花園-bigest-荃景圍-hma-hk",
        "荃灣中心-bigest-荃景圍-hma-hk",
        "綠楊新邨-estate-綠楊-hma-hk",
    ],
    "kowloon_bay": [
        "德福花園-bigest-九龍灣-hma-hk",
        "淘大花園-bigest-九龍灣-hma-hk",
    ],
    "sha_tin": [
        "沙田第一城-bigest-第一城-hma-hk",
        "希爾頓中心-estate-沙田市中心-hma-hk",
    ],
    "taikoo": [
        "康怡花園-bigest-康怡-hma-hk",
        "太古城-bigest-太古城-hma-hk",
        "南豐新邨-estate-鰂魚涌-hma-hk",
    ],
    "cheung_sha_wan": [
        "喜雅-estate-長沙灣-hma-hk",
        "喜薈-estate-長沙灣-hma-hk",
        "喜漾-estate-長沙灣-hma-hk",
        "睿峰-single-長沙灣-hma-hk",
        "映築-single-長沙灣-hma-hk",
        "一號．西九龍-estate-長沙灣-hma-hk",
        "麗翠苑-estate-長沙灣-hma-hk",
    ],
    "nam_cheong": [
        "匯璽-bigest-南昌-hma-hk",
        "維港匯-bigest-南昌-hma-hk",
        "愛海頌-estate-長沙灣-hma-hk",
        "南昌一號-single-長沙灣-hma-hk",
        "凱樂苑-estate-南昌-hma-hk",
        "凱德苑-single-長沙灣-hma-hk",
    ],
    "olympic": [
        "維港灣-bigest-奧運-hma-hk",
        "柏景灣-bigest-奧運-hma-hk",
        "帝柏海灣-estate-奧運-hma-hk",
        "浪澄灣-bigest-奧運-hma-hk",
        "君匯港-bigest-奧運-hma-hk",
        "一號銀海-estate-奧運-hma-hk",
        "富榮花園-bigest-大角咀-hma-hk",
    ],
}


class RicacorpAdapter(BaseScraperAdapter):
    source_name = "ricacorp"

    def __init__(self, district_codes: list[str] | None = None) -> None:
        self.district_codes = district_codes or list(RICACORP_ESTATE_SLUGS.keys())

    async def scrape_all(self) -> ScrapeBundle:
        bundle = ScrapeBundle(source=self.source_name)
        today = datetime.now(HKT).date()

        async with create_playwright_context() as ctx:
            for district_code in self.district_codes:
                slugs = RICACORP_ESTATE_SLUGS.get(district_code, [])
                for slug in slugs:
                    encoded_slug = quote(slug, safe="-")
                    # 1. Active Asking Listings (div.post-container)
                    buy_url = f"https://www.ricacorp.com/zh-hk/property/list/buy/{encoded_slug}"
                    try:
                        html_buy, _ = await fetch_html_with_playwright(
                            ctx, buy_url, wait_selector=".post-container", extra_wait_ms=2500
                        )
                        bundle.listings.extend(
                            self._parse_buy_html(html_buy, district_code, today)
                        )
                    except Exception as exc:
                        bundle.warnings.append(f"Ricacorp buy [{slug}]: {repr(exc)}")

                    # 2. Estate Transaction Page (/zh-hk/property/transaction/estate/<slug>)
                    tx_url = f"https://www.ricacorp.com/zh-hk/property/transaction/estate/{encoded_slug}"
                    try:
                        html_tx, _ = await fetch_html_with_playwright(
                            ctx, tx_url, extra_wait_ms=2500
                        )
                        bundle.transactions.extend(
                            self._parse_tx_html(html_tx, district_code, slug, today)
                        )
                    except Exception as exc:
                        bundle.warnings.append(f"Ricacorp tx [{slug}]: {repr(exc)}")

        return bundle

    def _parse_buy_html(
        self, html: str, district_code: str, observed_date: date
    ) -> list[RawListingDTO]:
        soup = BeautifulSoup(html, "lxml")
        listings: list[RawListingDTO] = []

        for card in soup.select("div.post-container"):
            text = re.sub(r"\s+", " ", card.get_text(" ", strip=True))
            estate = match_estate(text, district_hint=district_code)
            if not estate:
                continue

            m_area = re.search(r"實用\s*([\d,]+)\s*呎", text)
            if not m_area:
                continue
            area = float(m_area.group(1).replace(",", ""))
            if area <= 100:
                continue

            wan_matches = [
                float(x.replace(",", ""))
                for x in re.findall(r"\$\s*([\d,]+(?:\.\d+)?)\s*萬", text)
            ]
            if not wan_matches:
                continue

            prev_hkd: int | None = None
            cut_amt: int | None = None
            cut_pct: float | None = None
            is_cut = "減價盤" in text

            if len(wan_matches) >= 2 and wan_matches[0] > wan_matches[-1]:
                prev_hkd = int(round(wan_matches[0] * 10_000))
                asking_hkd = int(round(wan_matches[-1] * 10_000))
                cut_amt = prev_hkd - asking_hkd
                cut_pct = round((cut_amt / prev_hkd) * 100.0, 2)
                is_cut = True
            else:
                asking_hkd = int(round(wan_matches[-1] * 10_000))

            if asking_hkd < 1_000_000:
                continue

            m_psf = re.search(r"@\s*\$\s*([\d,]+)", text)
            asking_psf = (
                float(m_psf.group(1).replace(",", ""))
                if m_psf
                else round(asking_hkd / area, 1)
            )

            m_ref = re.search(r"物業編號\s*([A-Z0-9]+)", text)
            ref_id = m_ref.group(1) if m_ref else None

            floor_band: str | None = None
            for fb in ("極高層", "高層", "中層", "低層"):
                if fb in text:
                    floor_band = fb
                    break

            detail_a = card.select_one("a[href*='detail']") or card.select_one("a[href]")
            href = detail_a.get("href") if detail_a else None
            if href:
                if href.startswith("/"):
                    href = f"https://www.ricacorp.com{href}"
                elif not href.startswith("http"):
                    href = f"https://www.ricacorp.com/zh-hk/property/{href}"

            bedrooms, bedrooms_estimated = infer_bedrooms(
                text=text,
                area_sqft=area,
            )

            listings.append(
                RawListingDTO(
                    observed_date=observed_date,
                    source=self.source_name,
                    source_listing_id=ref_id,
                    listing_url=href,
                    district_code=estate.district_code,
                    sub_district_code=estate.sub_district_code,
                    estate_code=estate.code,
                    housing_type=estate.housing_type,
                    title=text[:120],
                    block_or_phase=None,
                    floor_band=floor_band,
                    saleable_area_sqft=area,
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

        return listings

    def _parse_tx_html(
        self, html: str, district_code: str, slug: str, fallback_date: date
    ) -> list[RawTransactionDTO]:
        soup = BeautifulSoup(html, "lxml")
        txs: list[RawTransactionDTO] = []
        slug_estate = match_estate(slug.split("-")[0], district_hint=district_code)

        for row in soup.select("tr, div.transaction-row, div.post-container"):
            text = re.sub(r"\s+", " ", row.get_text(" ", strip=True))
            if "萬" not in text or "呎" not in text:
                continue
            estate = match_estate(text, district_hint=district_code) or slug_estate
            if not estate:
                continue

            m_area = re.search(r"(?:實(?:用)?\s*)?([\d,]+)\s*呎", text)
            m_price = re.search(r"\$\s*([\d,]+(?:\.\d+)?)\s*萬", text)
            if not m_area or not m_price:
                continue

            area = float(m_area.group(1).replace(",", ""))
            price_hkd = int(round(float(m_price.group(1).replace(",", "")) * 10_000))
            if area <= 100 or price_hkd < 1_000_000:
                continue

            m_date = re.search(r"(\d{2})/(\d{2})/(\d{4})", text)
            if m_date:
                tx_dt = date(int(m_date.group(3)), int(m_date.group(2)), int(m_date.group(1)))
            else:
                m_iso = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
                if not m_iso:
                    continue
                tx_dt = date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))

            m_psf = re.search(r"@\s*\$\s*([\d,]+)", text)
            psf = float(m_psf.group(1).replace(",", "")) if m_psf else round(price_hkd / area, 1)

            floor_band: str | None = None
            for fb in ("極高層", "高層", "中層", "低層"):
                if fb in text:
                    floor_band = fb
                    break

            row_a = row.select_one("a[href]")
            raw_href = str(row_a.get("href") or "").strip() if row_a else ""
            if raw_href:
                if raw_href.startswith("/"):
                    source_url: str | None = f"https://www.ricacorp.com{raw_href}"
                elif raw_href.startswith("http"):
                    source_url = raw_href
                else:
                    source_url = f"https://www.ricacorp.com/zh-hk/{raw_href}"
            else:
                source_url = f"https://www.ricacorp.com/zh-hk/estate/{slug}"

            txs.append(
                RawTransactionDTO(
                    source=self.source_name,
                    source_url=source_url,
                    district_code=estate.district_code,
                    sub_district_code=estate.sub_district_code,
                    estate_code=estate.code,
                    housing_type=estate.housing_type,
                    tx_date=tx_dt,
                    saleable_area_sqft=area,
                    price_hkd=price_hkd,
                    price_per_sqft=psf,
                    floor_band=floor_band,
                )
            )

        return txs
