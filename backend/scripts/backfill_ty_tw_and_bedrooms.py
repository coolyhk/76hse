from __future__ import annotations

import asyncio
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import func, select

from app.config import ESTATES
from app.database import SessionLocal, ensure_schema_migrations
from app.models import RawListing, RawTransaction
from app.services.aggregator import rebuild_snapshots
from app.services.ingestion import (
    ensure_estates_seeded,
    ingest_listings,
    ingest_transactions,
)
from scrapers.base import infer_bedrooms
from scrapers.centanet import CentanetAdapter
from scrapers.hse28 import Hse28Adapter
from scrapers.midland import MidlandAdapter

NEW_ESTATE_CODES = {
    "grand_horizon",
    "rambler_crest",
    "greenview_villa",
    "ching_tai_court",
    "bayview_garden",
    "vision_city",
    "parc_city",
    "the_pavilia_bay",
}


async def main() -> None:
    added_cols = ensure_schema_migrations()
    print(f"[1/5] Schema migrations added columns: {added_cols}", flush=True)

    with SessionLocal() as db:
        ensure_estates_seeded(db)
        print(f"[2/5] Seeded/updated {len(ESTATES)} canonical estates.", flush=True)

        # Backfill bedrooms on existing raw_listings where NULL
        null_rows = db.scalars(
            select(RawListing).where(RawListing.bedrooms.is_(None))
        ).all()
        exact_cnt = 0
        est_cnt = 0
        for row in null_rows:
            b, is_est = infer_bedrooms(
                text=f"{row.title or ''} {row.block_or_phase or ''}",
                area_sqft=row.saleable_area_sqft,
            )
            row.bedrooms = b
            row.bedrooms_estimated = is_est
            if b is not None:
                if is_est:
                    est_cnt += 1
                else:
                    exact_cnt += 1
        db.commit()
        print(
            f"[3/5] Backfilled bedrooms on {len(null_rows)} existing listings "
            f"(explicit={exact_cnt}, estimated={est_cnt}).",
            flush=True,
        )

    # Pull 180D transactions + listings for Tsing Yi & Tsuen Wan
    target_districts = ["tsing_yi", "tsuen_wan"]
    new_estates = tuple(e for e in ESTATES if e.code in NEW_ESTATE_CODES)

    print("[4/5] Fetching 180D transactions & active listings for Tsing Yi & Tsuen Wan...", flush=True)
    centa = CentanetAdapter(
        tx_page_size=48,
        max_tx_pages=18,
        lookback_days=180,
        listing_pages_per_district=3,
        include_listings=True,
        include_ccl=False,
        district_codes=target_districts,
    )
    midland = MidlandAdapter(
        district_codes=target_districts,
        max_tx_pages=10,
        lookback_days=180,
        include_listings=True,
    )
    hse28 = Hse28Adapter(estates=new_estates, lookback_days=180)

    bundles = await asyncio.gather(
        centa.scrape_all(),
        midland.scrape_all(),
        hse28.scrape_all(),
        return_exceptions=True,
    )

    with SessionLocal() as db:
        for res in bundles:
            if isinstance(res, Exception):
                print(f"  Scraper exception: {repr(res)}", flush=True)
                continue
            tx_n = ingest_transactions(db, res.transactions, is_demo=False)
            ls_n = ingest_listings(db, res.listings, is_demo=False)
            print(
                f"  {res.source}: scraped tx={len(res.transactions)} (+{tx_n} new), "
                f"listings={len(res.listings)} (+{ls_n} new), warnings={len(res.warnings)}",
                flush=True,
            )
            for w in res.warnings[:5]:
                print(f"    warn: {w}", flush=True)

        snap_count = rebuild_snapshots(db, include_demo=False)
        print(f"[5/5] Rebuilt {snap_count} live daily snapshots.", flush=True)

        # Summary verification
        for dist_code in target_districts:
            print(f"\n=== {dist_code} Estate Coverage ===", flush=True)
            for est in [e for e in ESTATES if e.district_code == dist_code]:
                tx_c = db.scalar(
                    select(func.count(RawTransaction.id)).where(
                        RawTransaction.estate_code == est.code,
                        RawTransaction.is_demo.is_(False),
                    )
                )
                ls_c = db.scalar(
                    select(func.count(RawListing.id)).where(
                        RawListing.estate_code == est.code,
                        RawListing.is_demo.is_(False),
                    )
                )
                print(
                    f"  {est.name_zh} ({est.code}, {est.housing_type}): tx={tx_c}, listings={ls_c}",
                    flush=True,
                )

        # Bedroom breakdown on price-cut listings
        pc_rooms = db.scalars(
            select(RawListing.bedrooms).where(
                RawListing.is_price_cut.is_(True),
                RawListing.is_demo.is_(False),
            )
        ).all()
        print(f"\nPrice-cut bedroom counts: {dict(Counter(pc_rooms))}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
