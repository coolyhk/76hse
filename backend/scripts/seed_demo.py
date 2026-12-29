"""Generate realistic 90+ day HK property historical mock data (--seed-demo)
and optionally layer live verified portal data on top.

Usage:
    python scripts/seed_demo.py --seed-demo
    python scripts/seed_demo.py --seed-demo --days 120 --with-live
    python scripts/seed_demo.py --clear-demo
"""
from __future__ import annotations

import argparse
import asyncio
import math
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import delete

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.config import ESTATES, EstateDef, settings
from app.database import Base, SessionLocal, engine
from app.models import CCLIndexHistory, DailyDistrictSnapshot, RawListing, RawTransaction
from app.services.aggregator import rebuild_snapshots
from app.services.ingestion import (
    ensure_estates_seeded,
    execute_source_scrape,
    ingest_ccl_records,
    ingest_listings,
    ingest_transactions,
)
from scrapers.base import CCLRecordDTO, RawListingDTO, RawTransactionDTO

HKT = ZoneInfo(settings.tz)

# Calibrated to real Dec 2026 HK market $/sq.ft levels per benchmark estate
ESTATE_BASE_PSF: dict[str, float] = {
    # 四小龍 (trending UP +2.3% over 30D)
    "liberte": 16650.0,
    "the_pacifica": 16950.0,
    "banyan_garden": 16200.0,
    "aqua_marine": 17150.0,
    "hoi_lok_court": 11200.0,  # HOS
    # 將軍澳 (trending FLAT +0.4% over 30D)
    "the_wings": 18400.0,
    "tko_plaza": 14950.0,
    "the_grandiose": 15250.0,
    "park_central": 15600.0,
    "bauhinia_garden": 10600.0,  # HOS
    "residence_oasis": 14550.0,
    "east_point_city": 13700.0,
    "la_cite_noble": 13350.0,
    "metro_town": 14600.0,
    "ocean_shores": 14250.0,
    "lohas_park": 13150.0,
    # 青衣 (Private trending DOWN -2.1%, HOS 宏福花園 separated at ~$11,200)
    "tierra_verde": 15750.0,
    "villa_esplanada": 15100.0,
    "greenfield_garden": 12250.0,
    "tsing_yi_garden": 11900.0,
    "mayfair_gardens": 11400.0,
    "tivoli_garden": 11250.0,  # HOS / 夾屋
    "ching_wang_court": 10450.0,  # HOS
    # 土瓜灣 (trending UP +2.0% over 30D)
    "grand_waterfront": 14650.0,
    "sky_tower": 15150.0,
    "farm_road_18": 15800.0,
    "jubilant_place": 12350.0,
    "vantage": 17100.0,
    "city_hub": 15900.0,
    "kwun_shan_court": 11400.0,  # HOS
    # 紅磡 (trending DOWN -1.9% over 30D)
    "whampoa_garden": 13450.0,
    "laguna_verde": 15550.0,
    "harbour_place": 14600.0,
    "royal_peninsula": 15950.0,
    "metropolis_residence": 14200.0,
}

# Daily drift multipliers (90-day arc + recent 30-day slope) per district
DISTRICT_DRIFT_PROFILE: dict[str, tuple[float, float, float]] = {
    # (start_offset_pct_90d_ago, mid_offset_pct_30d_ago, end_offset_pct_today)
    "west_kowloon": (-1.4, -2.3, 0.0),   # Dip then strong 30D rebound -> UP (升)
    "tko": (0.8, -0.3, 0.0),             # Sideways consolidation -> FLAT (橫行)
    "tsing_yi": (3.4, 2.2, 0.0),         # Gradual softening -> DOWN (跌)
    "to_kwa_wan": (-2.8, -2.0, 0.0),     # Steady MTR-driven climb -> UP (升)
    "hung_hom": (2.9, 1.9, 0.0),         # Softening pressure -> DOWN (跌)
}


def _interp_factor(day_idx: int, total_days: int, district_code: str, is_hos: bool) -> float:
    p_start, p_mid, p_end = DISTRICT_DRIFT_PROFILE[district_code]
    if is_hos:
        # HOS moves with lower beta
        p_start *= 0.65
        p_mid *= 0.65
    split = max(1, total_days - 30)
    if day_idx <= split:
        t = day_idx / split
        pct = p_start + (p_mid - p_start) * t
    else:
        t = (day_idx - split) / max(1, total_days - split)
        pct = p_mid + (p_end - p_mid) * t
    wave = 0.35 * math.sin(day_idx / 6.5)
    return 1.0 + (pct + wave) / 100.0


def generate_demo_dataset(days: int = 120) -> tuple[list[RawTransactionDTO], list[RawListingDTO], list[CCLRecordDTO]]:
    rng = random.Random(20261206)
    today = datetime.now(HKT).date()
    start_dt = today - timedelta(days=days - 1)

    tx_dtos: list[RawTransactionDTO] = []
    ls_dtos: list[RawListingDTO] = []
    ccl_dtos: list[CCLRecordDTO] = []

    floors = ("低層", "中層", "高層")
    units = ("A室", "B室", "C室", "D室", "E室", "F室", "G室", "H室")
    blocks = ("1座", "2座", "3座", "5座", "6座", "7座", "8座")
    sources = ("centanet", "28hse", "midland", "ricacorp")
    typical_areas = (388.0, 441.0, 468.0, 497.0, 522.0, 609.0, 685.0, 748.0)

    for day_idx in range(days):
        cur_dt = start_dt + timedelta(days=day_idx)
        for est in ESTATES:
            base_psf = ESTATE_BASE_PSF.get(est.code, 14500.0)
            factor = _interp_factor(day_idx, days - 1, est.district_code, est.housing_type == "HOS")
            fair_tx_psf = base_psf * factor
            # Asking prices typically carry a 3.5% - 5.5% premium over achieved tx $/sq.ft
            asking_premium = 1.045 if est.district_code in ("west_kowloon", "to_kwa_wan") else 1.036
            fair_ask_psf = fair_tx_psf * asking_premium

            # Transactions (probabilistic 0-2 deals per estate per day)
            deal_prob = 0.55 if est.code in ("lohas_park", "whampoa_garden", "the_pacifica", "tierra_verde") else 0.32
            if rng.random() < deal_prob:
                num_deals = 2 if rng.random() < 0.22 else 1
                for d_i in range(num_deals):
                    area = rng.choice(typical_areas)
                    fl = rng.choice(floors)
                    fl_adj = 1.03 if fl == "高層" else (0.97 if fl == "低層" else 1.0)
                    psf = round(fair_tx_psf * fl_adj * rng.uniform(0.978, 1.022), 0)
                    price = int(round((psf * area) / 10_000) * 10_000)
                    psf_exact = round(price / area, 1)
                    gain = round(rng.uniform(-16.5, 68.0), 1)

                    tx_dtos.append(
                        RawTransactionDTO(
                            source=rng.choice(sources),
                            source_tx_id=f"DEMO-TX-{est.code}-{cur_dt.isoformat()}-{d_i}",
                            district_code=est.district_code,
                            sub_district_code=est.sub_district_code,
                            estate_code=est.code,
                            housing_type=est.housing_type,
                            tx_date=cur_dt,
                            block_or_phase=rng.choice(blocks),
                            floor_band=fl,
                            unit=rng.choice(units),
                            saleable_area_sqft=area,
                            price_hkd=price,
                            price_per_sqft=psf_exact,
                            gain_loss_pct=gain,
                        )
                    )

            # Active listings snapshot per estate per day (8-16 active listings)
            n_listings = 14 if est.code in ("lohas_park", "whampoa_garden") else 8
            cut_prob_base = (
                0.26
                if est.district_code in ("tsing_yi", "hung_hom")
                else (0.18 if est.district_code == "tko" else 0.13)
            )
            for l_i in range(n_listings):
                area = typical_areas[(l_i + day_idx) % len(typical_areas)]
                fl = floors[l_i % len(floors)]
                fl_adj = 1.025 if fl == "高層" else (0.975 if fl == "低層" else 1.0)
                ask_psf = round(fair_ask_psf * fl_adj * rng.uniform(0.975, 1.03), 0)
                ask_hkd = int(round((ask_psf * area) / 10_000) * 10_000)
                ask_psf_exact = round(ask_hkd / area, 1)

                is_cut = rng.random() < cut_prob_base
                prev_hkd = None
                cut_amt = None
                cut_pct = None
                if is_cut:
                    cut_pct = round(rng.uniform(2.1, 7.8), 2)
                    prev_hkd = int(round(ask_hkd / (1.0 - cut_pct / 100.0), -4))
                    cut_amt = prev_hkd - ask_hkd
                    cut_pct = round((cut_amt / prev_hkd) * 100.0, 2)

                blk = blocks[l_i % len(blocks)]
                ls_dtos.append(
                    RawListingDTO(
                        observed_date=cur_dt,
                        source=sources[l_i % len(sources)],
                        source_listing_id=f"DEMO-LS-{est.code}-{l_i:02d}",
                        listing_url=None,
                        district_code=est.district_code,
                        sub_district_code=est.sub_district_code,
                        estate_code=est.code,
                        housing_type=est.housing_type,
                        title=f"{est.name_zh} {blk} {fl} 實{int(area)}呎",
                        block_or_phase=blk,
                        floor_band=fl,
                        saleable_area_sqft=area,
                        asking_price_hkd=ask_hkd,
                        asking_psf=ask_psf_exact,
                        previous_price_hkd=prev_hkd,
                        price_cut_amount_hkd=cut_amt,
                        price_cut_pct=cut_pct,
                        is_price_cut=is_cut,
                    )
                )

    # Weekly CCL mock baseline (overwritten automatically when live Centanet CCL runs)
    num_weeks = max(20, days // 7 + 4)
    ccl_bases = {
        "CCL": 157.86,
        "CCL_MASS": 159.03,
        "CCL_KOWLOON": 156.08,
        "CCL_NT_EAST": 172.92,
        "CCL_NT_WEST": 143.81,
    }
    latest_sunday = today - timedelta(days=(today.weekday() + 1) % 7)
    for idx_type, end_val in ccl_bases.items():
        prev_v = None
        for w in range(num_weeks - 1, -1, -1):
            wk_dt = latest_sunday - timedelta(weeks=w)
            drift = 1.0 + (0.015 * (w / num_weeks)) + 0.004 * math.sin(w / 2.5)
            val = round(end_val * drift, 2)
            wow = round(((val - prev_v) / prev_v) * 100.0, 2) if prev_v else 0.0
            prev_v = val
            ccl_dtos.append(
                CCLRecordDTO(
                    week_date=wk_dt,
                    index_type=idx_type,
                    index_value=val,
                    wow_change_pct=wow,
                )
            )

    return tx_dtos, ls_dtos, ccl_dtos


async def seed_and_optionally_sync(days: int, with_live: bool, clear_demo: bool) -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        ensure_estates_seeded(db)

        if clear_demo:
            db.execute(delete(RawTransaction).where(RawTransaction.is_demo.is_(True)))
            db.execute(delete(RawListing).where(RawListing.is_demo.is_(True)))
            db.execute(delete(CCLIndexHistory).where(CCLIndexHistory.is_demo.is_(True)))
            db.execute(delete(DailyDistrictSnapshot))
            db.commit()
            snap_count = rebuild_snapshots(db, include_demo=False)
            print(f"Cleared all demo records and rebuilt {snap_count} live snapshots.")
            return

        print(f"Generating {days} days of realistic HK historical data...")
        tx_dtos, ls_dtos, ccl_dtos = generate_demo_dataset(days=days)
        tx_added = ingest_transactions(db, tx_dtos, is_demo=True)
        ls_added = ingest_listings(db, ls_dtos, is_demo=True)
        ccl_added = ingest_ccl_records(db, ccl_dtos, is_demo=True)
        print(
            f"Demo seed inserted: tx={tx_added}, listings={ls_added}, ccl={ccl_added}"
        )

        if with_live:
            for src in ("centanet", "28hse"):
                print(f"Running live scraper [{src}] to layer real market data...")
                run_log = await execute_source_scrape(db, src, trigger_type="CLI")
                print(
                    f"  [{src}] status={run_log.status} tx_added={run_log.tx_added} "
                    f"listings_added={run_log.listings_added} ({run_log.duration_ms}ms)"
                )

        snap_count = rebuild_snapshots(db, include_demo=not with_live)
        print(f"Rebuilt {snap_count} daily_district_snapshots rows.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed HK Property Pulse historical demo data")
    parser.add_argument("--seed-demo", action="store_true", help="Seed realistic historical data")
    parser.add_argument("--days", type=int, default=120, help="Number of historical days to generate")
    parser.add_argument(
        "--with-live",
        action="store_true",
        help="Also execute live Centaline & 28Hse scrapers after seeding",
    )
    parser.add_argument("--clear-demo", action="store_true", help="Remove demo rows from DB")
    args = parser.parse_args()

    if not args.seed_demo and not args.clear_demo:
        parser.print_help()
        return

    asyncio.run(
        seed_and_optionally_sync(
            days=args.days, with_live=args.with_live, clear_demo=args.clear_demo
        )
    )


if __name__ == "__main__":
    main()
