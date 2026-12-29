"""Backfill 180 days of REAL Hong Kong residential transactions, today's active listings,
and weekly Centa-City Leading Index (CCL) history across all 4 portal adapters.

Usage:
    python scripts/backfill_180d.py
    python scripts/backfill_180d.py --days 180
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import time
import traceback
from pathlib import Path

from sqlalchemy import delete, func, select

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.config import DISTRICTS, ESTATES
from app.database import Base, SessionLocal, engine
from app.models import (
    CCLIndexHistory,
    DailyDistrictSnapshot,
    RawListing,
    RawTransaction,
    ScraperRun,
)
from app.services.aggregator import rebuild_snapshots
from app.services.analytics import get_latest_ccl_summary
from app.services.ingestion import (
    ensure_estates_seeded,
    ingest_ccl_records,
    ingest_listings,
    ingest_transactions,
    now_hkt,
)
from scrapers.centanet import CentanetAdapter
from scrapers.hse28 import Hse28Adapter
from scrapers.midland import MidlandAdapter
from scrapers.ricacorp import RicacorpAdapter


async def run_adapter_with_log(db, adapter, trigger_type: str = "BACKFILL") -> ScraperRun:
    started = now_hkt()
    t0 = time.perf_counter()
    run_log = ScraperRun(
        started_at=started,
        trigger_type=trigger_type,
        source=adapter.source_name,
        status="RUNNING",
    )
    db.add(run_log)
    db.commit()
    db.refresh(run_log)

    try:
        bundle = await adapter.scrape_all()
        tx_added = ingest_transactions(db, bundle.transactions, is_demo=False)
        ls_added = ingest_listings(db, bundle.listings, is_demo=False)
        ccl_added = (
            ingest_ccl_records(db, bundle.ccl_records, is_demo=False)
            if bundle.ccl_records
            else 0
        )

        total_fetched = (
            len(bundle.transactions) + len(bundle.listings) + len(bundle.ccl_records)
        )
        if total_fetched == 0 and bundle.warnings:
            status = "FAILED"
        elif bundle.warnings:
            status = "PARTIAL"
        else:
            status = "SUCCESS"

        run_log.status = status
        run_log.tx_added = tx_added
        run_log.listings_added = ls_added
        run_log.error_trace = "\n".join(bundle.warnings) if bundle.warnings else None
        print(
            f"[{adapter.source_name}] status={status} fetched(tx={len(bundle.transactions)}, "
            f"ls={len(bundle.listings)}, ccl={len(bundle.ccl_records)}) "
            f"added(tx={tx_added}, ls={ls_added}, ccl={ccl_added}) warnings={len(bundle.warnings)}"
        )
    except Exception:
        run_log.status = "FAILED"
        run_log.error_trace = traceback.format_exc()[:4000]
        print(f"[{adapter.source_name}] FAILED:\n{run_log.error_trace[:400]}")
    finally:
        run_log.finished_at = now_hkt()
        run_log.duration_ms = int((time.perf_counter() - t0) * 1000)
        db.commit()
        db.refresh(run_log)

    return run_log


async def run_backfill(days: int, tx_only: bool = False) -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        ensure_estates_seeded(db)
        print(f"Canonical benchmark estates seeded: {len(ESTATES)}")

        # 1. Purge ALL demo records so live and demo data never mix
        tx_del = db.execute(delete(RawTransaction).where(RawTransaction.is_demo.is_(True))).rowcount
        ls_del = db.execute(delete(RawListing).where(RawListing.is_demo.is_(True))).rowcount
        ccl_del = db.execute(delete(CCLIndexHistory).where(CCLIndexHistory.is_demo.is_(True))).rowcount
        snap_del = db.execute(delete(DailyDistrictSnapshot).where(DailyDistrictSnapshot.is_demo.is_(True))).rowcount
        db.commit()
        print(
            f"Purged demo rows: tx={tx_del}, listings={ls_del}, ccl={ccl_del}, snapshots={snap_del}"
        )

        # 2. Run live adapters with paginated transaction lookback (default 365 days)
        adapters = [
            CentanetAdapter(
                tx_page_size=48,
                max_tx_pages=85,
                lookback_days=days,
                listing_pages_per_district=2,
                include_listings=not tx_only,
                include_ccl=not tx_only,
            ),
            MidlandAdapter(
                max_tx_pages=65,
                lookback_days=days,
                include_listings=not tx_only,
            ),
            Hse28Adapter(lookback_days=days),
        ]
        if not tx_only:
            adapters.append(RicacorpAdapter())

        for adapter in adapters:
            await run_adapter_with_log(db, adapter, trigger_type="CLI")

        # 3. Rebuild clean live-only daily_district_snapshots
        snap_count = rebuild_snapshots(db, include_demo=False)
        print(f"Rebuilt {snap_count} live daily_district_snapshots rows.")

        # 4. Verification Summary
        demo_tx = db.scalar(
            select(func.count()).select_from(RawTransaction).where(RawTransaction.is_demo.is_(True))
        )
        demo_ls = db.scalar(
            select(func.count()).select_from(RawListing).where(RawListing.is_demo.is_(True))
        )
        live_tx = db.scalar(
            select(func.count()).select_from(RawTransaction).where(RawTransaction.is_demo.is_(False))
        )
        live_ls = db.scalar(
            select(func.count()).select_from(RawListing).where(RawListing.is_demo.is_(False))
        )
        print(
            f"DB Totals -> demo_tx={demo_tx}, demo_ls={demo_ls}, "
            f"live_tx={live_tx}, live_ls={live_ls}"
        )
        for d in DISTRICTS:
            mn, mx, cnt = db.execute(
                select(
                    func.min(RawTransaction.tx_date),
                    func.max(RawTransaction.tx_date),
                    func.count(RawTransaction.id),
                ).where(
                    RawTransaction.district_code == d.code,
                    RawTransaction.is_demo.is_(False),
                )
            ).one()
            print(f"  District [{d.name_zh}]: tx={cnt}, span={mn} .. {mx}")

        print("Latest Live CCL Headline:", get_latest_ccl_summary(db, include_demo=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill 365 days of live HK property data")
    parser.add_argument("--days", type=int, default=365, help="Transaction lookback window in days")
    parser.add_argument(
        "--tx-only",
        action="store_true",
        help="Skip listings, CCL, and Ricacorp; backfill transactions only (Centaline, Midland, 28Hse)",
    )
    args = parser.parse_args()
    asyncio.run(run_backfill(days=args.days, tx_only=args.tx_only))


if __name__ == "__main__":
    main()
