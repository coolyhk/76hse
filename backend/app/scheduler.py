from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import settings
from app.database import SessionLocal
from app.scrapers.carpark import scrape_and_update_carparks
from app.scrapers.ccl import scrape_ccl_sub_indices
from app.scrapers.cvi import scrape_cvi
from app.scrapers.epi import scrape_epi
from app.scrapers.land_registry import scrape_land_registry
from app.scrapers.macro import scrape_macro_rates
from app.services.aggregator import rebuild_snapshots
from app.services.ingestion import execute_source_scrape, now_hkt
from scrapers.registry import ALL_SOURCES

HKT = ZoneInfo(settings.tz)

scheduler = AsyncIOScheduler(timezone=HKT)
_sync_lock = asyncio.Lock()
_sync_state: dict[str, Any] = {
    "is_running": False,
    "active_source": None,
    "queued_sources": [],
    "started_at": None,
}


def get_sync_state() -> dict[str, Any]:
    job = scheduler.get_job("daily_property_scrape")
    next_run = job.next_run_time.isoformat() if (job and job.next_run_time) else None
    return {
        **_sync_state,
        "scheduler_running": scheduler.running,
        "next_scheduled_run_hkt": next_run,
        "schedule_cron": f"{settings.schedule_cron_hour:02d}:{settings.schedule_cron_minute:02d} HKT",
    }


async def run_scrape_pipeline(sources: list[str], trigger_type: str = "MANUAL") -> None:
    if _sync_lock.locked():
        return

    resolved: list[str] = []
    if not sources or "all" in [s.lower() for s in sources]:
        resolved = list(ALL_SOURCES)
    else:
        for s in sources:
            sl = s.strip().lower()
            if sl in ALL_SOURCES and sl not in resolved:
                resolved.append(sl)

    if not resolved:
        return

    async with _sync_lock:
        _sync_state["is_running"] = True
        _sync_state["queued_sources"] = resolved
        _sync_state["started_at"] = now_hkt().isoformat()
        try:
            for src in resolved:
                _sync_state["active_source"] = src
                with SessionLocal() as db:
                    await execute_source_scrape(db, src, trigger_type=trigger_type)

            _sync_state["active_source"] = "aggregating_snapshots"
            with SessionLocal() as db:
                cutoff = datetime.now(HKT).date() - timedelta(days=45)
                rebuild_snapshots(db, start_date=cutoff, include_demo=False)

            _sync_state["active_source"] = "carpark_scrape"
            with SessionLocal() as db:
                await scrape_and_update_carparks(db)

            _sync_state["active_source"] = "cvi_index"
            with SessionLocal() as db:
                try:
                    await scrape_cvi(db)
                except Exception:
                    pass

            _sync_state["active_source"] = "epi_index"
            with SessionLocal() as db:
                try:
                    await scrape_epi(db)
                except Exception:
                    pass

            _sync_state["active_source"] = "ccl_sub_indices"
            with SessionLocal() as db:
                try:
                    await scrape_ccl_sub_indices(db)
                except Exception:
                    pass

            _sync_state["active_source"] = "land_registry"
            with SessionLocal() as db:
                try:
                    await scrape_land_registry(db)
                except Exception:
                    pass

            _sync_state["active_source"] = "macro_rates"
            with SessionLocal() as db:
                try:
                    await scrape_macro_rates(db)
                except Exception:
                    pass
        finally:
            _sync_state["is_running"] = False
            _sync_state["active_source"] = None
            _sync_state["queued_sources"] = []


async def _scheduled_daily_job() -> None:
    await run_scrape_pipeline(["all"], trigger_type="SCHEDULED")


def start_scheduler() -> None:
    if not settings.scheduler_enabled or scheduler.running:
        return
    scheduler.add_job(
        _scheduled_daily_job,
        trigger=CronTrigger(
            hour=settings.schedule_cron_hour,
            minute=settings.schedule_cron_minute,
            timezone=HKT,
        ),
        id="daily_property_scrape",
        replace_existing=True,
        misfire_grace_time=3600,
    )
    scheduler.start()


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
