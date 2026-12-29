from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import DISTRICTS, ESTATES
from app.models import DailyDistrictSnapshot, RawListing, RawTransaction
from app.services.ingestion import now_hkt

SOURCE_PRIORITY = {"centanet": 0, "midland": 1, "28hse": 2, "ricacorp": 3}


def _median(vals: list[float]) -> float | None:
    return round(float(statistics.median(vals)), 1) if vals else None


def _mean(vals: list[float]) -> float | None:
    return round(float(statistics.mean(vals)), 1) if vals else None


def rebuild_snapshots(
    db: Session,
    start_date: date | None = None,
    end_date: date | None = None,
    include_demo: bool = False,
) -> int:
    """Recompute daily_district_snapshots across [start_date, end_date].

    Strict live/demo separation:
    - When include_demo=False (default), ONLY is_demo=False rows are aggregated,
      and any stale is_demo=True snapshots are purged so live and demo never mix.
    - When include_demo=True, ONLY is_demo=True rows are aggregated when no live
      rows exist, or demo snapshots are written with is_demo=True strictly separated.
    """
    tx_stmt = select(RawTransaction).order_by(RawTransaction.tx_date.asc())
    ls_stmt = select(RawListing).order_by(RawListing.observed_date.asc())

    if not include_demo:
        tx_stmt = tx_stmt.where(RawTransaction.is_demo.is_(False))
        ls_stmt = ls_stmt.where(RawListing.is_demo.is_(False))
    else:
        tx_stmt = tx_stmt.where(RawTransaction.is_demo.is_(True))
        ls_stmt = ls_stmt.where(RawListing.is_demo.is_(True))

    tx_rows = db.scalars(tx_stmt).all()
    ls_rows = db.scalars(ls_stmt).all()

    all_dates: list[date] = []
    if tx_rows:
        all_dates.extend(r.tx_date for r in tx_rows)
    if ls_rows:
        all_dates.extend(r.observed_date for r in ls_rows)

    if not all_dates:
        if not include_demo and start_date is None and end_date is None:
            db.execute(delete(DailyDistrictSnapshot).where(DailyDistrictSnapshot.is_demo.is_(False)))
            db.commit()
        return 0

    min_dt = start_date or min(all_dates)
    max_dt = end_date or max(all_dates)
    if min_dt > max_dt:
        return 0

    # If doing a full live rebuild, remove any stale snapshot rows outside current mode
    if not include_demo and start_date is None and end_date is None:
        db.execute(delete(DailyDistrictSnapshot))
        db.commit()

    # Lookback buffer for trailing 30-day rolling window & 7D MA
    lookback_dt = min_dt - timedelta(days=35)

    # Index canonical transactions by date, preferring higher-priority agency source
    tx_by_date_canonical: dict[tuple[date, str], RawTransaction] = {}
    for tx in tx_rows:
        if tx.tx_date < lookback_dt or tx.tx_date > max_dt:
            continue
        key = (tx.tx_date, tx.canonical_tx_hash)
        cur_prio = SOURCE_PRIORITY.get(tx.source, 99)
        if key not in tx_by_date_canonical:
            tx_by_date_canonical[key] = tx
        else:
            existing_prio = SOURCE_PRIORITY.get(tx_by_date_canonical[key].source, 99)
            if cur_prio < existing_prio:
                tx_by_date_canonical[key] = tx

    txs_by_date: dict[date, list[RawTransaction]] = defaultdict(list)
    for (dt, _), tx in tx_by_date_canonical.items():
        txs_by_date[dt].append(tx)

    listings_by_date: dict[date, list[RawListing]] = defaultdict(list)
    for ls in ls_rows:
        if lookback_dt <= ls.observed_date <= max_dt:
            listings_by_date[ls.observed_date].append(ls)

    existing_snaps = db.scalars(
        select(DailyDistrictSnapshot).where(
            DailyDistrictSnapshot.snapshot_date >= lookback_dt,
            DailyDistrictSnapshot.snapshot_date <= max_dt,
        )
    ).all()
    snap_map: dict[tuple[date, str, str, str, str], DailyDistrictSnapshot] = {
        (s.snapshot_date, s.district_code, s.sub_district_code, s.estate_code, s.housing_type): s
        for s in existing_snaps
    }

    # Rollup dimensions: district-level, sub-district-level, and estate-level
    dimensions: list[tuple[str, str, str, str]] = []
    for d in DISTRICTS:
        has_hos = any(e.district_code == d.code and e.housing_type == "HOS" for e in ESTATES)
        dimensions.append((d.code, "__ALL__", "__ALL__", "PRIVATE"))
        dimensions.append((d.code, "__ALL__", "__ALL__", "ALL"))
        if has_hos:
            dimensions.append((d.code, "__ALL__", "__ALL__", "HOS"))
        for sub_code, _ in d.sub_districts:
            sub_has_hos = any(
                e.district_code == d.code
                and e.sub_district_code == sub_code
                and e.housing_type == "HOS"
                for e in ESTATES
            )
            dimensions.append((d.code, sub_code, "__ALL__", "PRIVATE"))
            dimensions.append((d.code, sub_code, "__ALL__", "ALL"))
            if sub_has_hos:
                dimensions.append((d.code, sub_code, "__ALL__", "HOS"))

    for est in ESTATES:
        dimensions.append(
            (est.district_code, est.sub_district_code or "__ALL__", est.code, est.housing_type)
        )

    def matches_dim(
        rec_dist: str,
        rec_sub: str | None,
        rec_est: str,
        rec_ht: str,
        dim: tuple[str, str, str, str],
    ) -> bool:
        d_code, s_code, e_code, h_type = dim
        if rec_dist != d_code:
            return False
        if s_code != "__ALL__" and (rec_sub or "__ALL__") != s_code:
            return False
        if e_code != "__ALL__" and rec_est != e_code:
            return False
        if h_type != "ALL" and rec_ht != h_type:
            return False
        return True

    updated_ts = now_hkt()
    upserted = 0

    history_tx: dict[tuple[str, str, str, str], list[tuple[date, float | None]]] = defaultdict(list)
    history_ask: dict[tuple[str, str, str, str], list[tuple[date, float | None]]] = defaultdict(list)
    last_known_tx: dict[tuple[str, str, str, str], float] = {}
    last_known_r30_tx: dict[tuple[str, str, str, str], float] = {}
    last_known_ask: dict[tuple[str, str, str, str], tuple[float, float, int, int, float]] = {}

    total_days = (max_dt - lookback_dt).days + 1
    for offset in range(total_days):
        cur_dt = lookback_dt + timedelta(days=offset)
        day_txs = txs_by_date.get(cur_dt, [])
        day_listings = listings_by_date.get(cur_dt, [])

        # Trailing 7-day, 14-day, and 30-day canonical transaction windows
        win7_txs: list[RawTransaction] = []
        win14_txs: list[RawTransaction] = []
        win30_txs: list[RawTransaction] = []
        for w in range(30):
            bucket = txs_by_date.get(cur_dt - timedelta(days=w), [])
            win30_txs.extend(bucket)
            if w < 14:
                win14_txs.extend(bucket)
            if w < 7:
                win7_txs.extend(bucket)

        for dim in dimensions:
            d_code, s_code, e_code, h_type = dim

            matched_same_day_tx = [
                t for t in day_txs
                if matches_dim(t.district_code, t.sub_district_code, t.estate_code, t.housing_type, dim)
            ]
            matched_win7 = [
                t for t in win7_txs
                if matches_dim(t.district_code, t.sub_district_code, t.estate_code, t.housing_type, dim)
            ]
            matched_win_tx = (
                matched_win7
                if len(matched_win7) >= 2
                else [
                    t for t in win14_txs
                    if matches_dim(t.district_code, t.sub_district_code, t.estate_code, t.housing_type, dim)
                ]
            )
            matched_win30 = [
                t for t in win30_txs
                if matches_dim(t.district_code, t.sub_district_code, t.estate_code, t.housing_type, dim)
            ]
            matched_ls = [
                l for l in day_listings
                if matches_dim(l.district_code, l.sub_district_code, l.estate_code, l.housing_type, dim)
            ]

            tx_count = len(matched_same_day_tx)
            tx_psf_vals = [t.price_per_sqft for t in matched_win_tx]
            med_tx = _median(tx_psf_vals)
            avg_tx = _mean(tx_psf_vals)
            if med_tx is not None:
                last_known_tx[dim] = med_tx
            elif dim in last_known_tx:
                med_tx = last_known_tx[dim]
                avg_tx = last_known_tx[dim]

            r30_tx = _median([t.price_per_sqft for t in matched_win30])
            if r30_tx is not None:
                last_known_r30_tx[dim] = r30_tx
            elif dim in last_known_r30_tx:
                r30_tx = last_known_r30_tx[dim]

            if matched_ls:
                ask_vals = [l.asking_psf for l in matched_ls]
                med_ask = _median(ask_vals) or 0.0
                avg_ask = _mean(ask_vals) or 0.0
                ls_cnt = len(matched_ls)
                cut_cnt = sum(1 for l in matched_ls if l.is_price_cut)
                cut_ratio = round((cut_cnt / ls_cnt) * 100.0, 2) if ls_cnt > 0 else 0.0
                last_known_ask[dim] = (med_ask, avg_ask, ls_cnt, cut_cnt, cut_ratio)
            elif dim in last_known_ask:
                med_ask, avg_ask, ls_cnt, cut_cnt, cut_ratio = last_known_ask[dim]
            else:
                med_ask, avg_ask, ls_cnt, cut_cnt, cut_ratio = (None, None, 0, 0, 0.0)

            if med_tx is None and r30_tx is None and med_ask is None:
                continue

            history_tx[dim].append((cur_dt, med_tx))
            history_ask[dim].append((cur_dt, med_ask))

            recent_7_tx = [v for dt_v, v in history_tx[dim][-7:] if v is not None and (cur_dt - dt_v).days < 7]
            recent_7_ask = [v for dt_v, v in history_ask[dim][-7:] if v is not None and (cur_dt - dt_v).days < 7]
            recent_30_ask = [v for dt_v, v in history_ask[dim][-30:] if v is not None and (cur_dt - dt_v).days < 30]
            ma7_tx = _mean(recent_7_tx) if recent_7_tx else med_tx
            ma7_ask = _mean(recent_7_ask) if recent_7_ask else med_ask
            r30_ask = _median(recent_30_ask) if recent_30_ask else med_ask

            if cur_dt < min_dt:
                continue

            key = (cur_dt, d_code, s_code, e_code, h_type)
            if key in snap_map:
                snap = snap_map[key]
                snap.median_tx_psf = med_tx
                snap.avg_tx_psf = avg_tx
                snap.tx_count = tx_count
                snap.median_asking_psf = med_ask
                snap.avg_asking_psf = avg_ask
                snap.active_listing_count = ls_cnt
                snap.price_cut_count = cut_cnt
                snap.price_cut_ratio = cut_ratio
                snap.ma7_tx_psf = ma7_tx
                snap.ma7_asking_psf = ma7_ask
                snap.rolling30_tx_psf = r30_tx
                snap.rolling30_asking_psf = r30_ask
                snap.is_demo = include_demo
                snap.updated_at = updated_ts
            else:
                snap = DailyDistrictSnapshot(
                    snapshot_date=cur_dt,
                    district_code=d_code,
                    sub_district_code=s_code,
                    estate_code=e_code,
                    housing_type=h_type,
                    median_tx_psf=med_tx,
                    avg_tx_psf=avg_tx,
                    tx_count=tx_count,
                    median_asking_psf=med_ask,
                    avg_asking_psf=avg_ask,
                    active_listing_count=ls_cnt,
                    price_cut_count=cut_cnt,
                    price_cut_ratio=cut_ratio,
                    ma7_tx_psf=ma7_tx,
                    ma7_asking_psf=ma7_ask,
                    rolling30_tx_psf=r30_tx,
                    rolling30_asking_psf=r30_ask,
                    is_demo=include_demo,
                    updated_at=updated_ts,
                )
                db.add(snap)
                snap_map[key] = snap
            upserted += 1

    db.commit()
    return upserted
