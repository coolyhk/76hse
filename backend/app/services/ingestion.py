from __future__ import annotations

import asyncio
import json
import sys
import time
import traceback
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import ESTATES, get_estate_due_diligence_defaults, settings
from app.models import CCLIndexHistory, Estate, RawListing, RawTransaction, ScraperRun
from scrapers.base import CCLRecordDTO, RawListingDTO, RawTransactionDTO, ScrapeBundle
from scrapers.registry import get_adapter

HKT = ZoneInfo(settings.tz)


def now_hkt() -> datetime:
    return datetime.now(HKT).replace(tzinfo=None)


def ensure_estates_seeded(db: Session) -> None:
    existing = {row.estate_code: row for row in db.scalars(select(Estate)).all()}
    for est in ESTATES:
        aliases_str = json.dumps(list(est.aliases), ensure_ascii=False)
        dd = get_estate_due_diligence_defaults(est)
        if est.code in existing:
            row = existing[est.code]
            prev_district = row.district_code
            row.district_code = est.district_code
            row.district_name_zh = est.district_name_zh
            if prev_district != est.district_code:
                db.execute(
                    update(RawTransaction)
                    .where(RawTransaction.estate_code == est.code)
                    .values(district_code=est.district_code)
                )
                db.execute(
                    update(RawListing)
                    .where(RawListing.estate_code == est.code)
                    .values(district_code=est.district_code)
                )
            row.sub_district_code = est.sub_district_code
            row.sub_district_name_zh = est.sub_district_name_zh
            row.estate_name_zh = est.name_zh
            row.estate_name_en = est.name_en
            row.housing_type = est.housing_type
            row.aliases_json = aliases_str
            row.completion_year = est.completion_year
            row.total_units = est.total_units
            row.developer = est.developer
            row.mtr_station = est.mtr_station
            row.school_net = est.school_net
            row.recommended_blocks = est.recommended_blocks
            row.recommended_orientation = est.recommended_orientation
            # Preserve any user-edited due-diligence notes; only seed if empty/NULL
            if not row.renovation_note:
                row.renovation_status = str(dd["renovation_status"])
                row.renovation_note = str(dd["renovation_note"])
            if row.avg_mgmt_fee_psf is None:
                row.avg_mgmt_fee_psf = float(dd["avg_mgmt_fee_psf"])
            if row.mgmt_fee_yoy_pct is None:
                row.mgmt_fee_yoy_pct = float(dd["mgmt_fee_yoy_pct"])
            if not row.mgmt_fee_note:
                row.mgmt_fee_note = str(dd["mgmt_fee_note"])
            if not row.haunted_note:
                row.haunted_alert_level = str(dd["haunted_alert_level"])
                row.haunted_note = str(dd["haunted_note"])
            # Update REF baselines cleanly while preserving any MANUAL user edits or LIVE scrapes
            if row.parking_data_source != "MANUAL":
                if row.parking_spaces is None or row.parking_data_source == "REF":
                    row.parking_spaces = dd["parking_spaces"]  # type: ignore[assignment]
                if row.parking_data_source == "REF":
                    row.avg_parking_rent_hkd = dd["avg_parking_rent_hkd"]  # type: ignore[assignment]
                    row.avg_parking_price_hkd = dd["avg_parking_price_hkd"]  # type: ignore[assignment]
                    row.parking_note = str(dd["parking_note"])
                elif not row.parking_note:
                    row.parking_note = str(dd["parking_note"])
        else:
            db.add(
                Estate(
                    estate_code=est.code,
                    district_code=est.district_code,
                    district_name_zh=est.district_name_zh,
                    sub_district_code=est.sub_district_code,
                    sub_district_name_zh=est.sub_district_name_zh,
                    estate_name_zh=est.name_zh,
                    estate_name_en=est.name_en,
                    housing_type=est.housing_type,
                    aliases_json=aliases_str,
                    completion_year=est.completion_year,
                    total_units=est.total_units,
                    developer=est.developer,
                    mtr_station=est.mtr_station,
                    school_net=est.school_net,
                    recommended_blocks=est.recommended_blocks,
                    recommended_orientation=est.recommended_orientation,
                    renovation_status=str(dd["renovation_status"]),
                    renovation_note=str(dd["renovation_note"]),
                    avg_mgmt_fee_psf=float(dd["avg_mgmt_fee_psf"]),
                    mgmt_fee_yoy_pct=float(dd["mgmt_fee_yoy_pct"]),
                    mgmt_fee_note=str(dd["mgmt_fee_note"]),
                    haunted_alert_level=str(dd["haunted_alert_level"]),
                    haunted_note=str(dd["haunted_note"]),
                    parking_spaces=dd["parking_spaces"],  # type: ignore[arg-type]
                    avg_parking_rent_hkd=dd["avg_parking_rent_hkd"],  # type: ignore[arg-type]
                    avg_parking_price_hkd=dd["avg_parking_price_hkd"],  # type: ignore[arg-type]
                    parking_note=str(dd["parking_note"]),
                    parking_data_source="REF",
                    parking_live_rent_count=0,
                    parking_live_sale_count=0,
                )
            )
    db.commit()


def ingest_transactions(
    db: Session, dtos: list[RawTransactionDTO], is_demo: bool = False
) -> int:
    if not dtos:
        return 0
    scraped_ts = now_hkt()

    # Deduplicate within incoming batch first
    by_hash: dict[str, RawTransactionDTO] = {}
    for d in dtos:
        by_hash[d.dedup_hash] = d

    hashes = list(by_hash.keys())
    existing_map: dict[str, RawTransaction] = {}
    chunk_size = 400
    for i in range(0, len(hashes), chunk_size):
        chunk = hashes[i : i + chunk_size]
        rows = db.scalars(
            select(RawTransaction).where(RawTransaction.dedup_hash.in_(chunk))
        ).all()
        for r in rows:
            existing_map[r.dedup_hash] = r

    added = 0
    for h, dto in by_hash.items():
        if h in existing_map:
            existing_row = existing_map[h]
            if dto.source_url and not existing_row.source_url:
                existing_row.source_url = dto.source_url
            continue
        db.add(
            RawTransaction(
                dedup_hash=h,
                canonical_tx_hash=dto.canonical_tx_hash,
                source=dto.source,
                source_tx_id=dto.source_tx_id,
                source_url=dto.source_url,
                district_code=dto.district_code,
                sub_district_code=dto.sub_district_code,
                estate_code=dto.estate_code,
                housing_type=dto.housing_type,
                tx_date=dto.tx_date,
                block_or_phase=dto.block_or_phase,
                floor_band=dto.floor_band,
                unit=dto.unit,
                saleable_area_sqft=dto.saleable_area_sqft,
                price_hkd=dto.price_hkd,
                price_per_sqft=dto.price_per_sqft,
                gain_loss_pct=dto.gain_loss_pct,
                is_demo=is_demo,
                scraped_at=scraped_ts,
            )
        )
        added += 1

    db.commit()
    return added


def ingest_listings(
    db: Session, dtos: list[RawListingDTO], is_demo: bool = False
) -> int:
    if not dtos:
        return 0
    scraped_ts = now_hkt()

    by_hash: dict[str, RawListingDTO] = {}
    for d in dtos:
        by_hash[d.dedup_hash] = d

    hashes = list(by_hash.keys())
    existing_map: dict[str, RawListing] = {}
    chunk_size = 400
    for i in range(0, len(hashes), chunk_size):
        chunk = hashes[i : i + chunk_size]
        rows = db.scalars(select(RawListing).where(RawListing.dedup_hash.in_(chunk))).all()
        for r in rows:
            existing_map[r.dedup_hash] = r

    added = 0
    for h, dto in by_hash.items():
        # Cross-day price-cut detection if portal did not supply original price
        prev_price = dto.previous_price_hkd
        cut_amt = dto.price_cut_amount_hkd
        cut_pct = dto.price_cut_pct
        is_cut = dto.is_price_cut

        if not prev_price and dto.source_listing_id and not is_demo:
            prior = db.scalars(
                select(RawListing)
                .where(
                    RawListing.source == dto.source,
                    RawListing.source_listing_id == dto.source_listing_id,
                    RawListing.observed_date < dto.observed_date,
                )
                .order_by(RawListing.observed_date.desc())
                .limit(1)
            ).first()
            if prior and prior.asking_price_hkd > dto.asking_price_hkd:
                prev_price = prior.asking_price_hkd
                cut_amt = prev_price - dto.asking_price_hkd
                cut_pct = round((cut_amt / prev_price) * 100.0, 2)
                is_cut = True

        if h in existing_map:
            existing = existing_map[h]
            existing.asking_price_hkd = dto.asking_price_hkd
            existing.asking_psf = dto.asking_psf
            existing.previous_price_hkd = prev_price
            existing.price_cut_amount_hkd = cut_amt
            existing.price_cut_pct = cut_pct
            existing.is_price_cut = is_cut
            if dto.bedrooms is not None:
                existing.bedrooms = dto.bedrooms
                existing.bedrooms_estimated = dto.bedrooms_estimated
            existing.scraped_at = scraped_ts
        else:
            db.add(
                RawListing(
                    dedup_hash=h,
                    observed_date=dto.observed_date,
                    source=dto.source,
                    source_listing_id=dto.source_listing_id,
                    listing_url=dto.listing_url,
                    district_code=dto.district_code,
                    sub_district_code=dto.sub_district_code,
                    estate_code=dto.estate_code,
                    housing_type=dto.housing_type,
                    title=dto.title,
                    block_or_phase=dto.block_or_phase,
                    floor_band=dto.floor_band,
                    saleable_area_sqft=dto.saleable_area_sqft,
                    bedrooms=dto.bedrooms,
                    bedrooms_estimated=dto.bedrooms_estimated,
                    asking_price_hkd=dto.asking_price_hkd,
                    asking_psf=dto.asking_psf,
                    previous_price_hkd=prev_price,
                    price_cut_amount_hkd=cut_amt,
                    price_cut_pct=cut_pct,
                    is_price_cut=is_cut,
                    is_demo=is_demo,
                    scraped_at=scraped_ts,
                )
            )
            added += 1

    db.commit()
    return added


def ingest_ccl_records(
    db: Session, records: list[CCLRecordDTO], is_demo: bool = False
) -> int:
    if not records:
        return 0
    scraped_ts = now_hkt()
    existing = {
        (r.week_date, r.index_type): r
        for r in db.scalars(select(CCLIndexHistory)).all()
    }
    added = 0
    for rec in records:
        key = (rec.week_date, rec.index_type)
        if key in existing:
            row = existing[key]
            # Prefer real scraped CCL over demo seed
            if row.is_demo or not is_demo:
                row.index_value = rec.index_value
                row.wow_change_pct = rec.wow_change_pct
                row.is_demo = is_demo
                row.scraped_at = scraped_ts
        else:
            db.add(
                CCLIndexHistory(
                    week_date=rec.week_date,
                    index_type=rec.index_type,
                    index_value=rec.index_value,
                    wow_change_pct=rec.wow_change_pct,
                    is_demo=is_demo,
                    scraped_at=scraped_ts,
                )
            )
            added += 1
    db.commit()
    return added


def _run_in_proactor_loop(coro_factory) -> ScrapeBundle:
    loop = asyncio.ProactorEventLoop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro_factory())
    finally:
        loop.close()


async def execute_source_scrape(
    db: Session, source: str, trigger_type: str = "MANUAL"
) -> ScraperRun:
    ensure_estates_seeded(db)
    started = now_hkt()
    t0 = time.perf_counter()

    run_log = ScraperRun(
        started_at=started,
        trigger_type=trigger_type,
        source=source,
        status="RUNNING",
    )
    db.add(run_log)
    db.commit()
    db.refresh(run_log)

    try:
        adapter = get_adapter(source)
        if sys.platform == "win32" and isinstance(
            asyncio.get_running_loop(), asyncio.SelectorEventLoop
        ):
            bundle: ScrapeBundle = await asyncio.to_thread(
                _run_in_proactor_loop, adapter.scrape_all
            )
        else:
            bundle = await adapter.scrape_all()

        tx_added = ingest_transactions(db, bundle.transactions, is_demo=False)
        ls_added = ingest_listings(db, bundle.listings, is_demo=False)
        if bundle.ccl_records:
            ingest_ccl_records(db, bundle.ccl_records, is_demo=False)

        total_fetched = len(bundle.transactions) + len(bundle.listings) + len(bundle.ccl_records)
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
    except Exception:
        run_log.status = "FAILED"
        run_log.error_trace = traceback.format_exc()[:4000]
    finally:
        run_log.finished_at = now_hkt()
        run_log.duration_ms = int((time.perf_counter() - t0) * 1000)
        db.commit()
        db.refresh(run_log)

    return run_log
