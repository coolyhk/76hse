from __future__ import annotations

import asyncio
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import delete, func, select

from app.config import DEFAULT_DB_PATH, ESTATE_BY_CODE, EstateDef, settings
from app.database import SessionLocal, ensure_schema_migrations
from app.models import DailyDistrictSnapshot, RawListing, RawTransaction
from app.scrapers.carpark import scrape_and_update_carparks
from app.services.aggregator import rebuild_snapshots
from app.services.ingestion import ensure_estates_seeded, ingest_listings, ingest_transactions
from scrapers.browser import create_http_client
from scrapers.centanet import CentanetAdapter, POST_SEARCH_URL, TX_SEARCH_URL
from scrapers.hse28 import Hse28Adapter

HKT = ZoneInfo(settings.tz)

# Verified exact Centaline estate typeCodes for the 15 target estates across hung_hom (+2), cheung_sha_wan (7), nam_cheong (6)
TARGET_ESTATE_CENTANET_CODES: dict[str, list[str]] = {
    # hung_hom (2 newly added estates)
    "hung_hom_bay_centre": ["2-USVRUROXRV"],
    "stars_by_the_harbour": ["2-ESPPWWPAWA"],
    # cheung_sha_wan (6 newly added + 1 reassigned HOS)
    "heya_green": ["2-EGPPWWPEWE"],
    "heya_aqua": ["2-EGSPWWPAWS"],
    "heya_delight": ["2-EGSPWWPVWK"],
    "the_vertex": ["2-EGEPWWPRWK"],
    "the_harmonie": ["2-EGEPWWPVWK"],
    "one_west_kowloon": ["2-EBPPWWPEWB"],
    "lai_tsui_court": ["2-EGEPWPPYPK"],
    # nam_cheong (5 newly added + 1 reassigned HOS)
    "cullinan_west": ["3-EESPWPPYPS", "2-EESPWPPYES"],
    "grand_victoria": ["3-EGPPWPPYPW", "2-EGPPWPPYSW"],
    "seaside_sonata": ["2-EGPPWPPOPB"],
    "park_one": ["2-EGSPWWPAWG"],
    "hoi_lok_court": ["2-EGPPWPPAPW"],
    "hoi_tak_court": ["2-EGPPWWPHWE"],
}


async def scrape_centanet_targeted(lookback_days: int = 365):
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
        for est_code, type_codes in TARGET_ESTATE_CENTANET_CODES.items():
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
                    if dto and dto.estate_code == est_code and dto.tx_date >= cutoff_date:
                        tx_dtos.append(dto)
                        est_tx_cnt += 1
            except Exception as exc:
                print(f"  [WARN] Centanet tx {est_code}: {exc}")

            # 2. Active listings
            try:
                raw_posts = await adapter._fetch_district_listings(client, type_codes)
                for item in raw_posts:
                    dto = adapter._parse_listing_item(item, d_code, today)
                    if dto and dto.estate_code == est_code:
                        ls_dtos.append(dto)
                        est_ls_cnt += 1
            except Exception as exc:
                print(f"  [WARN] Centanet listings {est_code}: {exc}")

            print(f"  Centanet [{d_code}/{est.name_zh}]: tx={est_tx_cnt}, listings={est_ls_cnt}")
            await asyncio.sleep(0.35)

    return tx_dtos, ls_dtos


async def main():
    ensure_schema_migrations()
    today = datetime.now(HKT).date()

    with SessionLocal() as db:
        ensure_estates_seeded(db)
        print("1. Seeded/reassigned canonical estates in DB.")

    # 2. Targeted Centaline 365-day transactions + active listings
    print("2. Running targeted Centaline 365D backfill...")
    cn_txs, cn_ls = await scrape_centanet_targeted(lookback_days=365)
    with SessionLocal() as db:
        cn_tx_added = ingest_transactions(db, cn_txs, is_demo=False)
        cn_ls_added = ingest_listings(db, cn_ls, is_demo=False)
        print(f"   Centanet ingested: tx_added={cn_tx_added}, ls_added={cn_ls_added}")

    # 3. Targeted 28Hse scrape for only the 15 target estates
    print("3. Running targeted 28Hse backfill...")
    target_estates: tuple[EstateDef, ...] = tuple(
        ESTATE_BY_CODE[c] for c in TARGET_ESTATE_CENTANET_CODES.keys()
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

    # 5. Purge stale snapshots for reassigned estates under old west_kowloon district & rebuild 375D snapshots
    print("5. Rebuilding daily district snapshots (last 375 days)...")
    with SessionLocal() as db:
        db.execute(
            delete(DailyDistrictSnapshot).where(
                DailyDistrictSnapshot.estate_code.in_(["lai_tsui_court", "hoi_lok_court"]),
                DailyDistrictSnapshot.district_code == "west_kowloon",
            )
        )
        db.commit()
        snaps_written = rebuild_snapshots(
            db, start_date=today - timedelta(days=375), include_demo=False
        )
        print(f"   Snapshots rebuilt: {snaps_written} rows")

        # Summary by target estate
        print("\n=== TARGET ESTATE DB COUNTS ===")
        for code in TARGET_ESTATE_CENTANET_CODES:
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
            print(f"  {est.district_code:15s} | {est.name_zh:8s} ({est.housing_type:7s}) | tx={tx_c:4d} | listings={ls_c:4d}")

    # 6. SQLite integrity check
    con = sqlite3.connect(str(DEFAULT_DB_PATH))
    integrity = con.execute("PRAGMA integrity_check;").fetchall()
    tot_tx = con.execute("SELECT COUNT(*) FROM raw_transactions").fetchone()[0]
    tot_ls = con.execute("SELECT COUNT(*) FROM raw_listings").fetchone()[0]
    con.close()
    print(f"\nPRAGMA integrity_check: {integrity} | total_tx={tot_tx} | total_ls={tot_ls}")


if __name__ == "__main__":
    asyncio.run(main())
