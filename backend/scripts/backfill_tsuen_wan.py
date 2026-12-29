"""Targeted 180-day live backfill for Tsuen Wan District (tsuen_wan) across all 4 portals.

Seeds the 7 Tsuen Wan benchmark estates without modifying existing data for the other 5 districts.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from sqlalchemy import func, select

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.config import ESTATES
from app.database import Base, SessionLocal, engine, ensure_schema_migrations
from app.models import RawListing, RawTransaction
from app.services.aggregator import rebuild_snapshots
from app.services.ingestion import ensure_estates_seeded
from scripts.backfill_180d import run_adapter_with_log
from scrapers.centanet import CentanetAdapter
from scrapers.hse28 import Hse28Adapter
from scrapers.midland import MidlandAdapter
from scrapers.ricacorp import RicacorpAdapter


async def main() -> None:
    Base.metadata.create_all(bind=engine)
    ensure_schema_migrations()
    tsuen_wan_estates = tuple(e for e in ESTATES if e.district_code == "tsuen_wan")

    with SessionLocal() as db:
        ensure_estates_seeded(db)
        print(f"Total benchmark estates seeded: {len(ESTATES)} (Tsuen Wan: {len(tsuen_wan_estates)})")

        adapters = [
            CentanetAdapter(
                tx_page_size=48,
                max_tx_pages=35,
                lookback_days=180,
                listing_pages_per_district=2,
                include_listings=True,
                include_ccl=False,
                district_codes=["tsuen_wan"],
            ),
            MidlandAdapter(
                district_codes=["tsuen_wan"],
                max_tx_pages=25,
                lookback_days=180,
                include_listings=True,
            ),
            Hse28Adapter(estates=tsuen_wan_estates, lookback_days=180),
            RicacorpAdapter(district_codes=["tsuen_wan"]),
        ]

        for adapter in adapters:
            await run_adapter_with_log(db, adapter, trigger_type="CLI")

        snap_count = rebuild_snapshots(db, include_demo=False)
        print(f"Rebuilt {snap_count} live daily_district_snapshots rows.")

        for est in tsuen_wan_estates:
            tx_cnt, mn, mx = db.execute(
                select(
                    func.count(RawTransaction.id),
                    func.min(RawTransaction.tx_date),
                    func.max(RawTransaction.tx_date),
                ).where(
                    RawTransaction.estate_code == est.code,
                    RawTransaction.is_demo.is_(False),
                )
            ).one()
            ls_cnt = db.scalar(
                select(func.count(RawListing.id)).where(
                    RawListing.estate_code == est.code,
                    RawListing.is_demo.is_(False),
                )
            )
            print(f"  [{est.name_zh} ({est.housing_type})]: tx={tx_cnt} ({mn}..{mx}), ls={ls_cnt}")


if __name__ == "__main__":
    asyncio.run(main())
