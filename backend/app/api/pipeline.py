from __future__ import annotations

import asyncio
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CCLIndexHistory, DailyDistrictSnapshot, RawListing, RawTransaction, ScraperRun
from app.scheduler import get_sync_state, run_scrape_pipeline
from app.schemas import SyncTriggerRequest, SyncTriggerResponse
from app.services.analytics import export_snapshots_csv
from scrapers.registry import ALL_SOURCES

router = APIRouter(prefix="/pipeline", tags=["Pipeline"])

SOURCE_LABELS: dict[str, dict[str, str]] = {
    "centanet": {
        "name_zh": "中原地產 + CCL 指數",
        "domain": "hk.centanet.com",
        "mode": "httpx JSON API",
    },
    "28hse": {
        "name_zh": "28Hse 香港屋網",
        "domain": "www.28hse.com",
        "mode": "httpx AJAX + SSR",
    },
    "midland": {
        "name_zh": "美聯物業",
        "domain": "www.midland.com.hk",
        "mode": "Playwright Token + httpx JSON",
    },
    "ricacorp": {
        "name_zh": "利嘉閣地產",
        "domain": "www.ricacorp.com",
        "mode": "Playwright Chromium",
    },
}


@router.get("/status")
def read_pipeline_status(
    limit: int = Query(25, ge=5, le=100),
    db: Session = Depends(get_db),
):
    sources_health = []
    for src in ALL_SOURCES:
        last_run = db.scalars(
            select(ScraperRun)
            .where(ScraperRun.source == src)
            .order_by(desc(ScraperRun.started_at))
            .limit(1)
        ).first()

        live_tx_cnt = db.scalar(
            select(func.count()).select_from(RawTransaction).where(
                RawTransaction.source == src,
                RawTransaction.is_demo.is_(False),
            )
        ) or 0
        live_ls_cnt = db.scalar(
            select(func.count()).select_from(RawListing).where(
                RawListing.source == src,
                RawListing.is_demo.is_(False),
            )
        ) or 0

        meta = SOURCE_LABELS.get(src, {"name_zh": src, "domain": src, "mode": "Adapter"})
        sources_health.append(
            {
                "source": src,
                "name_zh": meta["name_zh"],
                "domain": meta["domain"],
                "mode": meta["mode"],
                "last_status": last_run.status if last_run else "NEVER_RUN",
                "last_run_at": last_run.started_at.isoformat() if last_run else None,
                "last_duration_ms": last_run.duration_ms if last_run else None,
                "last_tx_added": last_run.tx_added if last_run else 0,
                "last_listings_added": last_run.listings_added if last_run else 0,
                "last_error": last_run.error_trace if last_run else None,
                "total_live_transactions": live_tx_cnt,
                "total_live_listings": live_ls_cnt,
            }
        )

    runs = db.scalars(
        select(ScraperRun).order_by(desc(ScraperRun.started_at)).limit(limit)
    ).all()

    db_totals = {
        "total_transactions": db.scalar(select(func.count()).select_from(RawTransaction)) or 0,
        "live_transactions": db.scalar(
            select(func.count()).select_from(RawTransaction).where(RawTransaction.is_demo.is_(False))
        )
        or 0,
        "total_listings": db.scalar(select(func.count()).select_from(RawListing)) or 0,
        "live_listings": db.scalar(
            select(func.count()).select_from(RawListing).where(RawListing.is_demo.is_(False))
        )
        or 0,
        "total_snapshots": db.scalar(select(func.count()).select_from(DailyDistrictSnapshot)) or 0,
        "total_ccl_rows": db.scalar(select(func.count()).select_from(CCLIndexHistory)) or 0,
    }

    return {
        "sync_state": get_sync_state(),
        "db_totals": db_totals,
        "sources": sources_health,
        "recent_runs": [
            {
                "id": r.id,
                "started_at": r.started_at.isoformat(),
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                "trigger_type": r.trigger_type,
                "source": r.source,
                "status": r.status,
                "tx_added": r.tx_added,
                "listings_added": r.listings_added,
                "duration_ms": r.duration_ms,
                "error_trace": r.error_trace,
            }
            for r in runs
        ],
    }


@router.post("/sync", response_model=SyncTriggerResponse)
async def trigger_manual_sync(payload: SyncTriggerRequest):
    state = get_sync_state()
    if state["is_running"]:
        return SyncTriggerResponse(
            accepted=False,
            message=f"爬蟲任務執行中 (正在處理: {state['active_source']})，請稍候。",
            queued_sources=state["queued_sources"],
        )

    req_sources = payload.sources or ["all"]
    resolved = (
        list(ALL_SOURCES)
        if "all" in [s.lower() for s in req_sources]
        else [s.lower() for s in req_sources if s.lower() in ALL_SOURCES]
    )
    if not resolved:
        return SyncTriggerResponse(
            accepted=False,
            message="未指定有效的資料來源。",
            queued_sources=[],
        )

    asyncio.create_task(run_scrape_pipeline(resolved, trigger_type="MANUAL"))
    return SyncTriggerResponse(
        accepted=True,
        message=f"已啟動手動同步任務：{', '.join(resolved)}",
        queued_sources=resolved,
    )


@router.get("/export/snapshots.csv")
def download_snapshots_csv(
    district_code: str | None = Query(None),
    housing_type: str | None = Query(None),
    include_demo: bool = Query(False),
    db: Session = Depends(get_db),
):
    csv_content = export_snapshots_csv(
        db,
        district_code=district_code,
        housing_type=housing_type,
        include_demo=include_demo,
    )
    return Response(
        content=csv_content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="hk_property_daily_snapshots.csv"'
        },
    )
