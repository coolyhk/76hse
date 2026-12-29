from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.api import districts, macro, overview, pipeline, trends, valuation
from app.config import settings
from app.database import Base, SessionLocal, engine, ensure_schema_migrations, get_db, verify_wal_mode
from app.scheduler import get_sync_state, start_scheduler, stop_scheduler
from app.services.ingestion import ensure_estates_seeded


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema_migrations()
    with SessionLocal() as db:
        ensure_estates_seeded(db)
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(
    title="HK Property Pulse API (香港樓市每日走勢追蹤系統)",
    version="1.0.0",
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(overview.router, prefix="/api/v1")
app.include_router(trends.router, prefix="/api/v1")
app.include_router(districts.router, prefix="/api/v1")
app.include_router(districts.estates_router, prefix="/api/v1")
app.include_router(pipeline.router, prefix="/api/v1")
app.include_router(valuation.router, prefix="/api/v1")
app.include_router(macro.router, prefix="/api/v1")


@app.get("/api/v1/health", tags=["Health"])
def health_check(db: Session = Depends(get_db)):
    return {
        "status": "ok",
        "sqlite_journal_mode": verify_wal_mode(db),
        "scheduler": get_sync_state(),
    }
