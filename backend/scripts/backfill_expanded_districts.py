"""Targeted 180-day live backfill for Tsuen Wan (expanded) + Kowloon Bay, Sha Tin, and Quarry Bay.

Also fetches live CCL_HK_ISLAND alongside existing CCL series and rebuilds live snapshots.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from sqlalchemy import func, select

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.config import DISTRICTS, ESTATES
from app.database import Base, SessionLocal, engine, ensure_schema_migrations
from app.models import CCLIndexHistory, RawListing, RawTransaction
from app.services.aggregator import rebuild_snapshots
from app.services.ingestion import ensure_estates_seeded
from scripts.backfill_180d import run_adapter_with_log
from scrapers.centanet import CentanetAdapter
from scrapers.hse28 import Hse28Adapter
from scrapers.midland import MidlandAdapter
from scrapers.ricacorp import RicacorpAdapter

TARGET_DISTRICTS = ["tsuen_wan", "kowloon_bay", "sha_tin", "quarry_bay"]


async def main() -> None:
    Base.metadata.create_all(bind=engine)
    ensure_schema_migrations()
    target_estates = tuple(e for e in ESTATES if e.district_code in TARGET_DISTRICTS)

    with SessionLocal() as db:
        ensure_estates_seeded(db)
        print(
            f"Total benchmark estates seeded: {len(ESTATES)} across {len(DISTRICTS)} districts "
            f"(target backfill estates: {len(target_estates)})"
        )

        adapters = [
            CentanetAdapter(
                tx_page_size=48,
                max_tx_pages=30,
                lookback_days=180,
                listing_pages_per_district=2,
                include_listings=True,
                include_ccl=True,
                district_codes=TARGET_DISTRICTS,
            ),
            MidlandAdapter(
                district_codes=TARGET_DISTRICTS,
                max_tx_pages=22,
                lookback_days=180,
                include_listings=True,
            ),
            Hse28Adapter(estates=target_estates, lookback_days=180),
            RicacorpAdapter(district_codes=TARGET_DISTRICTS),
        ]

        for adapter in adapters:
            await run_adapter_with_log(db, adapter, trigger_type="CLI")

        snap_count = rebuild_snapshots(db, include_demo=False)
        print(f"Rebuilt {snap_count} live daily_district_snapshots rows.")

        for d in DISTRICTS:
            tx_cnt, mn, mx = db.execute(
                select(
                    func.count(RawTransaction.id),
                    func.min(RawTransaction.tx_date),
                    func.max(RawTransaction.tx_date),
                ).where(
                    RawTransaction.district_code == d.code,
                    RawTransaction.is_demo.is_(False),
                )
            ).one()
            ls_cnt = db.scalar(
                select(func.count(RawListing.id)).where(
                    RawListing.district_code == d.code,
                    RawListing.is_demo.is_(False),
                )
            )
            print(f"  District [{d.name_zh}]: tx={tx_cnt} ({mn}..{mx}), ls={ls_cnt}")

        ccl_hki = db.scalar(
            select(func.count(CCLIndexHistory.id)).where(
                CCLIndexHistory.index_type == "CCL_HK_ISLAND",
                CCLIndexHistory.is_demo.is_(False),
            )
        )
        print(f"CCL_HK_ISLAND live rows: {ccl_hki}")


if __name__ == "__main__":
    asyncio.run(main())
