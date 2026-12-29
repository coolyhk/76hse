from __future__ import annotations

import asyncio
import re
import time
from datetime import timedelta
from statistics import median
from typing import Any

import httpx
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.config import ESTATE_BY_CODE
from app.models import BankValuationCache, DailyDistrictSnapshot, RawTransaction
from app.services.ingestion import now_hkt

HSBC_PAGE_URL = "https://www.hsbc.com.hk/zh-hk/mortgages/tools/property-valuation/"
HSB_PAGE_URL = "https://www.hangseng.com/zh-hk/e-valuation/keyword-search/"
CITI_PAGE_URL = "https://www.citibank.com.hk/english/mortgages/tools/property-valuation.html"

HSBC_API_BASE = "https://rbwm-api.hsbc.com.hk/digital-pws-tools-mortgages-eapi-prod-proxy/v1/mortgages"
HSBC_CLIENT_ID = "5eca677638ab454086052a18da4e2cb0"
HSB_API_BASE = "https://rbwm-api.hsbc.com.hk/pws-hk-hase-mortgage-eapi-prod-proxy/v1/property"

BANK_LINKS = {
    "hsbc": HSBC_PAGE_URL,
    "hsb": HSB_PAGE_URL,
    "citi": CITI_PAGE_URL,
}

# Map our 12 district codes to HSBC zone IDs ("1"=HK Island, "2"=Kowloon, "3"=NT)
DISTRICT_TO_HSBC_ZONES: dict[str, tuple[str, ...]] = {
    "taikoo": ("1", "2", "3"),
    "west_kowloon": ("2", "3", "1"),
    "cheung_sha_wan": ("2", "3", "1"),
    "nam_cheong": ("2", "3", "1"),
    "olympic": ("2", "3", "1"),
    "to_kwa_wan": ("2", "3", "1"),
    "hung_hom": ("2", "3", "1"),
    "kowloon_bay": ("2", "3", "1"),
    "tko": ("3", "2", "1"),
    "tsing_yi": ("3", "2", "1"),
    "tsuen_wan": ("3", "2", "1"),
    "sha_tin": ("3", "2", "1"),
}

# In-memory cache for HSB area2blockfulllist (refreshed at most once per 24h)
_hsb_tree_cache: list[dict[str, Any]] | None = None
_hsb_tree_ts: float = 0.0
_hsb_tree_lock = asyncio.Lock()

CACHE_TTL_DAYS = 7
BANK_TIMEOUT_SEC = 12.0


def normalize_unit_key(block: str, floor: str, flat: str) -> tuple[str, str, str]:
    b = re.sub(r"\s+", " ", (block or "")).strip()[:32]
    f = re.sub(r"\s+", "", (floor or "")).upper().replace("/F", "").replace("樓", "")[:16]
    u = re.sub(r"\s+", "", (flat or "")).upper().replace("室", "").replace("UNIT", "").replace("FLAT", "")[:16]
    return b, f, u


def _extract_digits(s: str) -> str:
    m = re.search(r"\d+", s or "")
    return m.group(0) if m else ""


def _parse_int_hkd(raw: Any) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        v = int(round(float(raw)))
        return v if v >= 500_000 else None
    cleaned = re.sub(r"[^\d.]", "", str(raw))
    if not cleaned:
        return None
    try:
        v = int(round(float(cleaned)))
        return v if v >= 500_000 else None
    except ValueError:
        return None


def _match_option(
    options: list[dict[str, Any]],
    target: str,
    name_keys: tuple[str, ...] = ("name", "blockName", "blockChinesename", "floorName", "flatName", "label", "value"),
    id_keys: tuple[str, ...] = ("id", "blockCode", "floorCode", "flatCode", "code", "value"),
    is_numeric_floor: bool = False,
) -> dict[str, Any] | None:
    """Fuzzy match a block, floor, or flat option from a bank dropdown list."""
    if not options:
        return None
    tgt = (target or "").strip()
    if not tgt:
        return options[0]

    tgt_up = tgt.upper()
    tgt_clean = re.sub(r"[\s()（）\-·第座樓層室F/]", "", tgt_up)
    tgt_digits = _extract_digits(tgt_up)

    def get_names(opt: dict[str, Any]) -> list[str]:
        out = []
        for k in name_keys:
            v = opt.get(k)
            if v is not None and str(v).strip():
                out.append(str(v).strip())
        for k in id_keys:
            v = opt.get(k)
            if v is not None and str(v).strip():
                out.append(str(v).strip())
        return out

    # 1. Exact or normalized exact match
    for opt in options:
        for nm in get_names(opt):
            nu = nm.upper()
            nc = re.sub(r"[\s()（）\-·第座樓層室F/]", "", nu)
            if nu == tgt_up or (tgt_clean and nc == tgt_clean):
                return opt

    # 2. Substring match (e.g., "華奐閣" in "華奐閣 (A座)" or "3座" in "第3座")
    for opt in options:
        for nm in get_names(opt):
            nu = nm.upper()
            nc = re.sub(r"[\s()（）\-·第座樓層室F/]", "", nu)
            if tgt_clean and len(tgt_clean) >= 2 and (tgt_clean in nc or nc in tgt_clean):
                return opt

    # 3. Numeric match for floors / numbered blocks / numbered flats
    if tgt_digits:
        tgt_num = int(tgt_digits)
        for opt in options:
            for nm in get_names(opt):
                d = _extract_digits(nm)
                if d and int(d) == tgt_num:
                    return opt
        # For floors only: pick closest available floor (e.g. if 14/F is skipped, pick 15/F)
        if is_numeric_floor:
            best_opt = None
            best_diff = 999
            for opt in options:
                for nm in get_names(opt):
                    d = _extract_digits(nm)
                    if d:
                        diff = abs(int(d) - tgt_num)
                        if diff < best_diff:
                            best_diff = diff
                            best_opt = opt
            if best_opt is not None and best_diff <= 5:
                return best_opt

    # 4. Single-letter flat match (e.g. "F" matches "Flat F" / "F室" / "F")
    if len(tgt_clean) == 1 and tgt_clean.isalpha():
        for opt in options:
            for nm in get_names(opt):
                tokens = re.findall(r"[A-Z]+", nm.upper())
                if tgt_clean in tokens:
                    return opt

    return None


def compute_internal_comp_estimate(
    db: Session,
    estate_code: str,
    usable_area_sqft: float | None,
) -> tuple[int | None, float | None, int]:
    """Compute instant transaction-backed benchmark valuation from local raw_transactions."""
    today = now_hkt().date()
    cutoff_90 = today - timedelta(days=90)

    rows = db.scalars(
        select(RawTransaction).where(
            RawTransaction.estate_code == estate_code,
            RawTransaction.is_demo.is_(False),
            RawTransaction.tx_date >= cutoff_90,
        )
    ).all()

    area = float(usable_area_sqft) if (usable_area_sqft and usable_area_sqft > 0) else None
    psfs: list[float] = []
    if rows:
        if area:
            similar = [
                float(r.price_per_sqft)
                for r in rows
                if r.price_per_sqft > 0
                and abs(float(r.saleable_area_sqft) - area) / area <= 0.12
            ]
            psfs = similar if similar else [float(r.price_per_sqft) for r in rows if r.price_per_sqft > 0]
        else:
            psfs = [float(r.price_per_sqft) for r in rows if r.price_per_sqft > 0]

    sample_count = len(psfs)
    med_psf: float | None = round(float(median(psfs)), 1) if psfs else None

    # Fallback to estate 30D snapshot median PSF if no 90D raw transactions
    if med_psf is None:
        snap = db.scalars(
            select(DailyDistrictSnapshot)
            .where(
                DailyDistrictSnapshot.estate_code == estate_code,
                DailyDistrictSnapshot.is_demo.is_(False),
            )
            .order_by(desc(DailyDistrictSnapshot.snapshot_date))
            .limit(1)
        ).first()
        if snap:
            raw_psf = snap.rolling30_tx_psf or snap.ma7_tx_psf or snap.median_tx_psf
            if raw_psf and raw_psf > 0:
                med_psf = round(float(raw_psf), 1)

    est_hkd = int(round(med_psf * area, -3)) if (med_psf and area) else None
    return est_hkd, med_psf, sample_count


async def _lookup_hsbc(
    estate_code: str,
    estate_name_zh: str,
    block: str,
    floor: str,
    flat: str,
) -> tuple[int | None, str]:
    """Best-effort live HSBC property valuation lookup via HSBC public REST API."""
    est_def = ESTATE_BY_CODE.get(estate_code)
    dist_code = est_def.district_code if est_def else ""
    zones = DISTRICT_TO_HSBC_ZONES.get(dist_code, ("2", "3", "1"))
    keywords = [estate_name_zh]
    if est_def and est_def.name_en:
        keywords.append(est_def.name_en.split("/")[0].strip())

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Origin": "https://www.hsbc.com.hk",
        "Referer": HSBC_PAGE_URL,
        "Content-Type": "application/json",
        "client_id": HSBC_CLIENT_ID,
        "client_secret": "UNUSED",
    }

    try:
        async with httpx.AsyncClient(headers=headers, timeout=BANK_TIMEOUT_SEC, follow_redirects=True) as client:
            matched_estate: dict[str, Any] | None = None
            for kw in keywords:
                if not kw:
                    continue
                for z in zones:
                    r = await client.post(
                        f"{HSBC_API_BASE}/property-valuation-address",
                        json={"locale": "zh_HK", "zoneId": z, "estateKeyword": kw},
                    )
                    if r.status_code in (403, 429):
                        return None, "BLOCKED"
                    if r.status_code != 200:
                        continue
                    data = r.json()
                    addr_list = data.get("estateAddressList") or []
                    if addr_list:
                        # Prefer exact Chinese name match
                        for item in addr_list:
                            est_obj = item.get("estate") if isinstance(item.get("estate"), dict) else {}
                            nm = str(est_obj.get("name") or item.get("estateName") or item.get("name") or "")
                            if estate_name_zh in nm or kw.lower() in nm.lower():
                                matched_estate = item
                                break
                        if matched_estate is None:
                            matched_estate = addr_list[0]
                        break
                if matched_estate:
                    break

            if not matched_estate:
                return None, "NOT_FOUND"

            z_obj = matched_estate.get("zone") if isinstance(matched_estate.get("zone"), dict) else {}
            d_obj = matched_estate.get("district") if isinstance(matched_estate.get("district"), dict) else {}
            e_obj = matched_estate.get("estate") if isinstance(matched_estate.get("estate"), dict) else {}
            zone_id = str(z_obj.get("id") or matched_estate.get("zoneId") or matched_estate.get("zone") or "")
            district_id = str(d_obj.get("id") or matched_estate.get("districtId") or matched_estate.get("district") or "")
            estate_id = str(e_obj.get("id") or matched_estate.get("estateId") or matched_estate.get("id") or "")
            if not (zone_id and district_id and estate_id):
                return None, "NOT_FOUND"

            # Fetch block list
            r_blk = await client.post(
                f"{HSBC_API_BASE}/property-valuation-tool",
                json={
                    "locale": "zh_HK",
                    "locate": "estate",
                    "zoneId": zone_id,
                    "districtId": district_id,
                    "estateId": estate_id,
                    "blockId": None,
                    "floor": None,
                },
            )
            if r_blk.status_code in (403, 429):
                return None, "BLOCKED"
            blk_list = r_blk.json().get("blockList") or []
            blk_opt = _match_option(blk_list, block)
            if not blk_opt:
                return None, "NOT_FOUND"
            block_id = str(blk_opt.get("id") or "")

            # Fetch floor list
            r_fl = await client.post(
                f"{HSBC_API_BASE}/property-valuation-tool",
                json={
                    "locale": "zh_HK",
                    "locate": "block",
                    "zoneId": zone_id,
                    "districtId": district_id,
                    "estateId": estate_id,
                    "blockId": block_id,
                    "floor": None,
                },
            )
            fl_list = r_fl.json().get("floorList") or []
            fl_opt = _match_option(fl_list, floor or "18", is_numeric_floor=True)
            if not fl_opt:
                return None, "NOT_FOUND"
            floor_id = str(fl_opt.get("id") or "")

            # Fetch flat list
            r_ft = await client.post(
                f"{HSBC_API_BASE}/property-valuation-tool",
                json={
                    "locale": "zh_HK",
                    "locate": "floor",
                    "zoneId": zone_id,
                    "districtId": district_id,
                    "estateId": estate_id,
                    "blockId": block_id,
                    "floor": floor_id,
                },
            )
            ft_list = r_ft.json().get("flatList") or []
            ft_opt = _match_option(ft_list, flat)
            if not ft_opt:
                return None, "NOT_FOUND"
            flat_id = str(ft_opt.get("id") or "")

            # Submit valuation
            r_val = await client.post(
                f"{HSBC_API_BASE}/property-valuation",
                json={
                    "locale": "zh_HK",
                    "zoneId": zone_id,
                    "districtId": district_id,
                    "estateId": estate_id,
                    "blockId": block_id,
                    "floor": floor_id,
                    "flat": flat_id,
                },
            )
            if r_val.status_code in (403, 429):
                return None, "BLOCKED"
            val_json = r_val.json()
            val_hkd = _parse_int_hkd(val_json.get("valn") or val_json.get("valuation"))
            if val_hkd:
                return val_hkd, "LIVE"
            return None, "NOT_FOUND"
    except httpx.TimeoutException:
        return None, "UNAVAILABLE"
    except Exception:
        return None, "UNAVAILABLE"


async def _get_hsb_area_tree(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    global _hsb_tree_cache, _hsb_tree_ts
    if _hsb_tree_cache and (time.time() - _hsb_tree_ts) < 86400:
        return _hsb_tree_cache
    async with _hsb_tree_lock:
        if _hsb_tree_cache and (time.time() - _hsb_tree_ts) < 86400:
            return _hsb_tree_cache
        r = await client.get(f"{HSB_API_BASE}/area2blockfulllist", params={"timestamp": int(time.time() * 1000)})
        if r.status_code == 200:
            data = r.json()
            areas = data.get("areas") if isinstance(data, dict) else data
            if isinstance(areas, list):
                _hsb_tree_cache = areas
                _hsb_tree_ts = time.time()
                return areas
    return _hsb_tree_cache or []


async def _lookup_hsb(
    estate_code: str,
    estate_name_zh: str,
    block: str,
    floor: str,
    flat: str,
) -> tuple[int | None, str]:
    """Best-effort live Hang Seng Bank (HSB) valuation lookup via HSB public REST API."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Origin": "https://www.hangseng.com",
        "Referer": HSB_PAGE_URL,
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(headers=headers, timeout=BANK_TIMEOUT_SEC, follow_redirects=True) as client:
            r_kw = await client.get(
                f"{HSB_API_BASE}/keywordsearch",
                params={"keyword": estate_name_zh, "timestamp": int(time.time() * 1000)},
            )
            if r_kw.status_code in (403, 429):
                return None, "BLOCKED"
            if r_kw.status_code != 200:
                return None, "UNAVAILABLE"
            hits = r_kw.json()
            if not isinstance(hits, list) or not hits:
                return None, "NOT_FOUND"

            # Prefer exact Chinese name hit
            hit = next(
                (h for h in hits if estate_name_zh in str(h.get("estateChinesename") or "")),
                hits[0],
            )
            area_code = str(hit.get("areaCode") or "")
            dist_code = str(hit.get("districtCode") or "")
            est_code = str(hit.get("estateCode") or "")
            if not (area_code and dist_code and est_code):
                return None, "NOT_FOUND"

            # Find block list from cached area2blockfulllist
            tree = await _get_hsb_area_tree(client)
            blocks: list[dict[str, Any]] = []
            for a_node in tree:
                if str(a_node.get("areaCode") or "") != area_code:
                    continue
                for d_node in a_node.get("districts") or []:
                    if str(d_node.get("districtCode") or "") != dist_code:
                        continue
                    for e_node in d_node.get("estates") or []:
                        if str(e_node.get("estateCode") or "") == est_code:
                            blocks = e_node.get("blocks") or []
                            break
            if not blocks:
                return None, "NOT_FOUND"

            blk_opt = _match_option(
                blocks,
                block,
                name_keys=("blockChinesename", "blockName", "name"),
                id_keys=("blockCode", "code", "id"),
            )
            if not blk_opt:
                return None, "NOT_FOUND"
            block_code = str(blk_opt.get("blockCode") or blk_opt.get("code") or "")

            # Fetch floors
            r_fl = await client.get(f"{HSB_API_BASE}/floor", params={"blockcode": block_code})
            if r_fl.status_code in (403, 429):
                return None, "BLOCKED"
            fl_raw = r_fl.json()
            fl_list = fl_raw if isinstance(fl_raw, list) else (fl_raw.get("floors") or fl_raw.get("floorList") or [])
            fl_opt = _match_option(
                fl_list,
                floor or "18",
                name_keys=("floorChinesename", "floorName", "floor", "name", "label"),
                id_keys=("floorCode", "floor", "code", "id"),
                is_numeric_floor=True,
            )
            if not fl_opt:
                return None, "NOT_FOUND"
            floor_code = str(fl_opt.get("floorCode") or fl_opt.get("floor") or fl_opt.get("code") or "")

            # Fetch flats
            r_ft = await client.get(
                f"{HSB_API_BASE}/flat",
                params={"blockcode": block_code, "floorcode": floor_code},
            )
            ft_raw = r_ft.json()
            ft_list = ft_raw if isinstance(ft_raw, list) else (ft_raw.get("flats") or ft_raw.get("flatList") or [])
            ft_opt = _match_option(
                ft_list,
                flat,
                name_keys=("flatChinesename", "flatName", "flat", "name", "label"),
                id_keys=("flatCode", "flat", "code", "id"),
            )
            if not ft_opt:
                return None, "NOT_FOUND"
            flat_code = str(ft_opt.get("flatCode") or ft_opt.get("flat") or ft_opt.get("code") or "")

            # Submit valuation
            r_val = await client.post(
                f"{HSB_API_BASE}/valuation",
                json={
                    "area": area_code,
                    "district": dist_code,
                    "estate": est_code,
                    "block": block_code,
                    "floor": floor_code,
                    "flat": flat_code,
                    "carpark": "0",
                    "openCarpark": "0",
                    "tcKnowledge": "on",
                },
            )
            if r_val.status_code in (403, 429):
                return None, "BLOCKED"
            vj_raw = r_val.json()
            vj = vj_raw[0] if isinstance(vj_raw, list) and vj_raw and isinstance(vj_raw[0], dict) else (vj_raw if isinstance(vj_raw, dict) else {})
            val_hkd = _parse_int_hkd(
                vj.get("price")
                or vj.get("valuation")
                or vj.get("valn")
                or vj.get("propertyValuation")
                or (vj.get("data") or {}).get("valuation")
            )
            if val_hkd:
                return val_hkd, "LIVE"
            return None, "NOT_FOUND"
    except httpx.TimeoutException:
        return None, "UNAVAILABLE"
    except Exception:
        return None, "UNAVAILABLE"


async def _lookup_citi() -> tuple[int | None, str]:
    """Respectful check of Citibank HK valuation page; cleanly reports BLOCKED when WAF-gated."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    }
    try:
        async with httpx.AsyncClient(headers=headers, timeout=8.0, follow_redirects=True) as client:
            r = await client.get(CITI_PAGE_URL)
            low = r.text[:4000].lower()
            if r.status_code in (403, 429, 503) or any(
                m in low for m in ("akamai", "captcha", "access denied", "incapsula", "cloudflare", "verify")
            ) or len(r.text) < 10000:
                return None, "BLOCKED"
            return None, "UNAVAILABLE"
    except Exception:
        return None, "BLOCKED"


def _build_verdict_payload(
    estate_code: str,
    estate_name_zh: str,
    block: str,
    floor: str,
    flat: str,
    usable_area_sqft: float | None,
    asking_price_hkd: int,
    comp_estimated_hkd: int | None,
    comp_median_psf: float | None,
    comp_sample_count: int,
    cache_row: BankValuationCache | None,
    from_cache: bool,
) -> dict[str, Any]:
    hsbc_v = cache_row.hsbc_val_hkd if cache_row else None
    hsb_v = cache_row.hsb_val_hkd if cache_row else None
    citi_v = cache_row.citi_val_hkd if cache_row else None

    hsbc_st = cache_row.hsbc_status if cache_row else "UNAVAILABLE"
    hsb_st = cache_row.hsb_status if cache_row else "UNAVAILABLE"
    citi_st = cache_row.citi_status if cache_row else "UNAVAILABLE"

    bank_vals = [v for v in (hsbc_v, hsb_v, citi_v) if v is not None and v > 0]
    bank_avg_hkd = int(round(sum(bank_vals) / len(bank_vals))) if bank_vals else None
    bank_min_hkd = min(bank_vals) if bank_vals else None

    if bank_avg_hkd is not None:
        reference_val_hkd = bank_avg_hkd
        reference_source = "BANK_AVG"
        reference_label_zh = f"銀行平均估價 ({len(bank_vals)} 行)"
    elif comp_estimated_hkd is not None:
        reference_val_hkd = comp_estimated_hkd
        reference_source = "COMP_ESTIMATE"
        reference_label_zh = "成交推算"
    else:
        reference_val_hkd = None
        reference_source = "NONE"
        reference_label_zh = "暫無參考估價"

    diff_vs_asking_pct: float | None = None
    verdict = "UNKNOWN"
    verdict_label_zh = "暫無估價對比"
    if reference_val_hkd and reference_val_hkd > 0 and asking_price_hkd > 0:
        diff_vs_asking_pct = round(
            ((asking_price_hkd - reference_val_hkd) / reference_val_hkd) * 100.0, 2
        )
        if diff_vs_asking_pct <= 0.0:
            verdict = "UNDER_OR_FAIR"
            verdict_label_zh = "估足價 / 低水合理"
        elif diff_vs_asking_pct <= 5.0:
            verdict = "SLIGHTLY_HIGH"
            verdict_label_zh = "略高於估價，有議價空間"
        else:
            verdict = "OVERPRICED"
            verdict_label_zh = "明顯高於估價 / 抬錢風險"

    return {
        "estate_code": estate_code,
        "estate_name_zh": estate_name_zh,
        "block": block,
        "floor": floor,
        "flat": flat,
        "usable_area_sqft": usable_area_sqft,
        "asking_price_hkd": asking_price_hkd,
        "comp_estimated_hkd": comp_estimated_hkd,
        "comp_median_psf": comp_median_psf,
        "comp_sample_count": comp_sample_count,
        "banks": {
            "hsbc": {"val_hkd": hsbc_v, "status": hsbc_st, "url": HSBC_PAGE_URL},
            "hsb": {"val_hkd": hsb_v, "status": hsb_st, "url": HSB_PAGE_URL},
            "citi": {"val_hkd": citi_v, "status": citi_st, "url": CITI_PAGE_URL},
        },
        "bank_avg_hkd": bank_avg_hkd,
        "bank_min_hkd": bank_min_hkd,
        "reference_val_hkd": reference_val_hkd,
        "reference_source": reference_source,
        "reference_label_zh": reference_label_zh,
        "diff_vs_asking_pct": diff_vs_asking_pct,
        "verdict": verdict,
        "verdict_label_zh": verdict_label_zh,
        "bank_links": BANK_LINKS,
        "from_cache": from_cache,
        "updated_at": cache_row.updated_at.isoformat() if cache_row else None,
    }


async def check_valuation(
    db: Session,
    estate_code: str,
    estate_name_zh: str,
    block: str,
    floor: str,
    flat: str,
    usable_area_sqft: float | None,
    asking_price_hkd: int,
    force_refresh: bool = False,
) -> dict[str, Any]:
    blk, fl, ft = normalize_unit_key(block, floor, flat)
    comp_hkd, comp_psf, comp_cnt = compute_internal_comp_estimate(
        db, estate_code, usable_area_sqft
    )

    existing = db.scalar(
        select(BankValuationCache).where(
            BankValuationCache.estate_code == estate_code,
            BankValuationCache.block == blk,
            BankValuationCache.floor == fl,
            BankValuationCache.flat == ft,
        )
    )
    now = now_hkt()
    if (
        existing
        and not force_refresh
        and (now - existing.updated_at) <= timedelta(days=CACHE_TTL_DAYS)
    ):
        return _build_verdict_payload(
            estate_code,
            estate_name_zh,
            blk,
            fl,
            ft,
            usable_area_sqft,
            asking_price_hkd,
            comp_hkd,
            comp_psf,
            comp_cnt,
            existing,
            from_cache=True,
        )

    # Concurrent best-effort 3-bank lookup (strict 12s timeout per bank)
    results = await asyncio.gather(
        asyncio.wait_for(
            _lookup_hsbc(estate_code, estate_name_zh, blk, fl, ft),
            timeout=BANK_TIMEOUT_SEC + 1,
        ),
        asyncio.wait_for(
            _lookup_hsb(estate_code, estate_name_zh, blk, fl, ft),
            timeout=BANK_TIMEOUT_SEC + 1,
        ),
        asyncio.wait_for(_lookup_citi(), timeout=BANK_TIMEOUT_SEC + 1),
        return_exceptions=True,
    )

    def unpack(res: Any) -> tuple[int | None, str]:
        if isinstance(res, tuple) and len(res) == 2:
            return res[0], str(res[1])
        return None, "UNAVAILABLE"

    hsbc_val, hsbc_st = unpack(results[0])
    hsb_val, hsb_st = unpack(results[1])
    citi_val, citi_st = unpack(results[2])

    # Preserve manually entered values unless force_refresh returned a live value
    if existing:
        if existing.hsbc_status == "MANUAL" and hsbc_val is None:
            hsbc_val, hsbc_st = existing.hsbc_val_hkd, "MANUAL"
        if existing.hsb_status == "MANUAL" and hsb_val is None:
            hsb_val, hsb_st = existing.hsb_val_hkd, "MANUAL"
        if existing.citi_status == "MANUAL" and citi_val is None:
            citi_val, citi_st = existing.citi_val_hkd, "MANUAL"

        existing.hsbc_val_hkd = hsbc_val
        existing.hsbc_status = hsbc_st
        existing.hsb_val_hkd = hsb_val
        existing.hsb_status = hsb_st
        existing.citi_val_hkd = citi_val
        existing.citi_status = citi_st
        existing.updated_at = now
        row = existing
    else:
        row = BankValuationCache(
            estate_code=estate_code,
            block=blk,
            floor=fl,
            flat=ft,
            hsbc_val_hkd=hsbc_val,
            hsb_val_hkd=hsb_val,
            citi_val_hkd=citi_val,
            hsbc_status=hsbc_st,
            hsb_status=hsb_st,
            citi_status=citi_st,
            updated_at=now,
        )
        db.add(row)

    db.commit()
    db.refresh(row)

    return _build_verdict_payload(
        estate_code,
        estate_name_zh,
        blk,
        fl,
        ft,
        usable_area_sqft,
        asking_price_hkd,
        comp_hkd,
        comp_psf,
        comp_cnt,
        row,
        from_cache=False,
    )


def save_manual_valuation(
    db: Session,
    estate_code: str,
    estate_name_zh: str,
    block: str,
    floor: str,
    flat: str,
    usable_area_sqft: float | None,
    asking_price_hkd: int,
    hsbc_val_hkd: int | None = None,
    hsb_val_hkd: int | None = None,
    citi_val_hkd: int | None = None,
) -> dict[str, Any]:
    blk, fl, ft = normalize_unit_key(block, floor, flat)
    now = now_hkt()

    row = db.scalar(
        select(BankValuationCache).where(
            BankValuationCache.estate_code == estate_code,
            BankValuationCache.block == blk,
            BankValuationCache.floor == fl,
            BankValuationCache.flat == ft,
        )
    )
    if not row:
        row = BankValuationCache(
            estate_code=estate_code,
            block=blk,
            floor=fl,
            flat=ft,
            hsbc_status="UNAVAILABLE",
            hsb_status="UNAVAILABLE",
            citi_status="UNAVAILABLE",
            updated_at=now,
        )
        db.add(row)

    if hsbc_val_hkd is not None:
        row.hsbc_val_hkd = hsbc_val_hkd if hsbc_val_hkd > 0 else None
        row.hsbc_status = "MANUAL" if hsbc_val_hkd > 0 else "UNAVAILABLE"
    if hsb_val_hkd is not None:
        row.hsb_val_hkd = hsb_val_hkd if hsb_val_hkd > 0 else None
        row.hsb_status = "MANUAL" if hsb_val_hkd > 0 else "UNAVAILABLE"
    if citi_val_hkd is not None:
        row.citi_val_hkd = citi_val_hkd if citi_val_hkd > 0 else None
        row.citi_status = "MANUAL" if citi_val_hkd > 0 else "UNAVAILABLE"
    row.updated_at = now
    db.commit()
    db.refresh(row)

    comp_hkd, comp_psf, comp_cnt = compute_internal_comp_estimate(
        db, estate_code, usable_area_sqft
    )
    return _build_verdict_payload(
        estate_code,
        estate_name_zh,
        blk,
        fl,
        ft,
        usable_area_sqft,
        asking_price_hkd,
        comp_hkd,
        comp_psf,
        comp_cnt,
        row,
        from_cache=False,
    )
