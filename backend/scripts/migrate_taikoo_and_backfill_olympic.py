from __future__ import annotations

import argparse
import asyncio
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import delete, func, select, update

from app.config import ESTATE_BY_CODE, EstateDef, settings
from app.database import RESOLVED_DATABASE_URL, SessionLocal, ensure_schema_migrations
from app.models import DailyDistrictSnapshot, Estate, RawListing, RawTransaction
from app.scrapers.carpark import scrape_and_update_carparks
from app.services.aggregator import rebuild_snapshots
from app.services.ingestion import ensure_estates_seeded, ingest_listings, ingest_transactions
from scrapers.browser import create_http_client
from scrapers.centanet import CentanetAdapter
from scrapers.hse28 import Hse28Adapter

HKT = ZoneInfo(settings.tz)

LEGACY_TAIKOO_CODES = ("quarry_bay", "kornhill")

# Verified exact Centaline estate typeCodes for the 7 Olympic benchmark estates
OLYMPIC_ESTATE_CENTANET_CODES: dict[str, list[str]] = {
    "island_harbourview": ["2-EEPPWPPJPW"],
    "park_avenue": ["3-EEPPWPPEPW", "2-EEPPWPPESW"],
    # Centaline groups 帝柏海灣 under 柏景灣 Phase 2 (2-EEPPWPPEEW)
    "central_park": ["2-EEPPWPPEEW"],
    "the_long_beach": ["2-EGPPWPPJPW"],
    "harbour_green": ["2-EEPPWPPYPW"],
    "one_silversea": ["2-EEPPWPPAPW"],
    "charming_garden": ["2-EEPEWPSXPW"],
}


async def scrape_centanet_olympic(lookback_days: int = 365):
    adapter = CentanetAdapter(
        tx_page_size=48,
        max_tx_pages=10,
        lookback_days=lookback_days,
        listing_pages_per_district=2,
    )
    today = datetime.now(HKT).date()
    cutoff_date = today - timedelta(days=lookback_days)
    extra_headers = {
        "Origin": "https://hk.centanet.com",
        "Referer": "https://hk.centanet.com/findproperty/list/transaction",
        "Content-Type": "application/json",
    }

    tx_dtos = []
    ls_dtos = []

    async with create_http_client(extra_headers) as client:
        for est_code, type_codes in OLYMPIC_ESTATE_CENTANET_CODES.items():
            est = ESTATE_BY_CODE[est_code]
            d_code = est.district_code
            est_tx_cnt = 0
            est_ls_cnt = 0

            # 1. Transactions up to 365 days
            try:
                raw_txs = await adapter._fetch_district_transactions(
                    client, type_codes, cutoff_date=cutoff_date
                )
                for item in raw_txs:
                    dto = adapter._parse_transaction_item(item, d_code)
                    if not dto:
                        continue
                    # Centaline returns estateName="柏景灣" for 帝柏海灣 (Phase 2 typeCode 2-EEPPWPPEEW)
                    if est_code == "central_park" and dto.estate_code in ("park_avenue", "central_park"):
                        dto.estate_code = "central_park"
                        dto.estate_name = est.name_zh
                    if dto.estate_code == est_code and dto.tx_date >= cutoff_date:
                        tx_dtos.append(dto)
                        est_tx_cnt += 1
            except Exception as exc:
                print(f"  [WARN] Centanet tx {est_code}: {exc}")

            # 2. Active listings
            try:
                raw_posts = await adapter._fetch_district_listings(client, type_codes)
                for item in raw_posts:
                    dto = adapter._parse_listing_item(item, d_code, today)
                    if not dto:
                        continue
                    if est_code == "central_park" and dto.estate_code in ("park_avenue", "central_park"):
                        dto.estate_code = "central_park"
                        dto.estate_name = est.name_zh
                    if dto.estate_code == est_code:
                        ls_dtos.append(dto)
                        est_ls_cnt += 1
            except Exception as exc:
                print(f"  [WARN] Centanet listings {est_code}: {exc}")

            print(f"  Centanet [{d_code}/{est.name_zh}]: tx={est_tx_cnt}, listings={est_ls_cnt}")
            await asyncio.sleep(0.35)

    return tx_dtos, ls_dtos


def backup_sqlite_db(db_file: str) -> Path:
    """Create a consistent timestamped SQLite online backup before running migrations."""
    src_path = Path(db_file)
    ts = datetime.now(HKT).strftime("%Y%m%d_%H%M%S")
    bak_path = src_path.with_name(f"{src_path.name}.bak.{ts}")
    src_con = sqlite3.connect(str(src_path))
    dst_con = sqlite3.connect(str(bak_path))
    try:
        src_con.backup(dst_con)
    finally:
        dst_con.close()
        src_con.close()
    return bak_path


async def main(skip_scrape: bool = False):
    db_file = RESOLVED_DATABASE_URL.replace("sqlite:///", "")
    bak_path = backup_sqlite_db(db_file)
    print(f"0. Created SQLite online backup: {bak_path}")

    ensure_schema_migrations()
    today = datetime.now(HKT).date()

    # 1. Seed canonical estates & safely consolidate quarry_bay / kornhill -> taikoo
    with SessionLocal() as db:
        ensure_estates_seeded(db)

        est_migrated = db.execute(
            update(Estate)
            .where(Estate.district_code.in_(LEGACY_TAIKOO_CODES))
            .values(district_code="taikoo")
        ).rowcount
        tx_migrated = db.execute(
            update(RawTransaction)
            .where(RawTransaction.district_code.in_(LEGACY_TAIKOO_CODES))
            .values(district_code="taikoo")
        ).rowcount
        ls_migrated = db.execute(
            update(RawListing)
            .where(RawListing.district_code.in_(LEGACY_TAIKOO_CODES))
            .values(district_code="taikoo")
        ).rowcount
        snap_deleted = db.execute(
            delete(DailyDistrictSnapshot).where(
                DailyDistrictSnapshot.district_code.in_(LEGACY_TAIKOO_CODES)
            )
        ).rowcount
        db.commit()
        print(
            f"1. Consolidated legacy Taikoo codes -> 'taikoo': "
            f"estates={est_migrated}, tx={tx_migrated}, listings={ls_migrated}, old_snaps_removed={snap_deleted}"
        )

    if not skip_scrape:
        # 2. Targeted Centaline 365-day transactions + active listings for Olympic
        print("2. Running targeted Centaline 365D backfill for Olympic...")
        cn_txs, cn_ls = await scrape_centanet_olympic(lookback_days=365)
        with SessionLocal() as db:
            cn_tx_added = ingest_transactions(db, cn_txs, is_demo=False)
            cn_ls_added = ingest_listings(db, cn_ls, is_demo=False)
            print(f"   Centanet ingested: tx_added={cn_tx_added}, ls_added={cn_ls_added}")

        # 3. Targeted 28Hse scrape for only the 7 Olympic estates
        print("3. Running targeted 28Hse backfill for Olympic...")
        target_estates: tuple[EstateDef, ...] = tuple(
            ESTATE_BY_CODE[c] for c in OLYMPIC_ESTATE_CENTANET_CODES.keys()
        )
        hse_adapter = Hse28Adapter(estates=target_estates, lookback_days=365)
        hse_bundle = await hse_adapter.scrape_all()
        with SessionLocal() as db:
            hse_tx_added = ingest_transactions(db, hse_bundle.transactions, is_demo=False)
            hse_ls_added = ingest_listings(db, hse_bundle.listings, is_demo=False)
            print(
                f"   28Hse ingested: tx_added={hse_tx_added} (fetched {len(hse_bundle.transactions)}), "
                f"ls_added={hse_ls_added} (fetched {len(hse_bundle.listings)}), warnings={len(hse_bundle.warnings)}"
            )

        # 4. Refresh live carpark listings
        print("4. Updating live carpark samples...")
        with SessionLocal() as db:
            cp_res = await scrape_and_update_carparks(db)
            print("   Carpark result:", cp_res)
    else:
        print("2-4. Skipped scraping (--skip-scrape); testing idempotent migration + snapshot rebuild only.")

    # 5. Rebuild 375D daily district snapshots
    print("5. Rebuilding daily district snapshots (last 375 days)...")
    with SessionLocal() as db:
        snaps_written = rebuild_snapshots(
            db, start_date=today - timedelta(days=375), include_demo=False
        )
        print(f"   Snapshots rebuilt: {snaps_written} rows")

        # Verify Taikoo consolidated counts
        taikoo_est = db.scalar(
            select(func.count(Estate.estate_code)).where(Estate.district_code == "taikoo")
        )
        taikoo_tx = db.scalar(
            select(func.count(RawTransaction.id)).where(
                RawTransaction.district_code == "taikoo",
                RawTransaction.is_demo.is_(False),
            )
        )
        taikoo_ls = db.scalar(
            select(func.count(RawListing.id)).where(
                RawListing.district_code == "taikoo",
                RawListing.is_demo.is_(False),
            )
        )
        print(f"\n=== TAIKOO CONSOLIDATED COUNTS ===")
        print(f"  taikoo | estates={taikoo_est} | tx={taikoo_tx} | listings={taikoo_ls}")

        # Verify Olympic per-estate counts
        print("\n=== OLYMPIC ESTATE DB COUNTS ===")
        for code in OLYMPIC_ESTATE_CENTANET_CODES:
            est = ESTATE_BY_CODE[code]
            tx_c = db.scalar(
                select(func.count(RawTransaction.id)).where(
                    RawTransaction.estate_code == code,
                    RawTransaction.is_demo.is_(False),
                )
            )
            ls_c = db.scalar(
                select(func.count(RawListing.id)).where(
                    RawListing.estate_code == code,
                    RawListing.is_demo.is_(False),
                )
            )
            print(f"  {est.district_code:10s} | {est.name_zh:8s} ({est.housing_type:7s}) | tx={tx_c:4d} | listings={ls_c:4d}")

    # 6. SQLite integrity check using RESOLVED_DATABASE_URL (works both locally and in Docker)
    con = sqlite3.connect(db_file)
    integrity = con.execute("PRAGMA integrity_check;").fetchall()
    tot_tx = con.execute("SELECT COUNT(*) FROM raw_transactions").fetchone()[0]
    tot_ls = con.execute("SELECT COUNT(*) FROM raw_listings").fetchone()[0]
    con.close()
    print(f"\nPRAGMA integrity_check ({db_file}): {integrity} | total_tx={tot_tx} | total_ls={tot_ls}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-scrape", action="store_true", help="Run backup + migration + snapshot rebuild without scraping")
    args = parser.parse_args()
    asyncio.run(main(skip_scrape=args.skip_scrape))
