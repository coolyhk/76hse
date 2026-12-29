from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import BASE_DIR, settings


def _resolve_database_url(db_url: str) -> str:
    if db_url.startswith("sqlite:///./") or db_url.startswith("sqlite:///data/"):
        rel = db_url.replace("sqlite:///./", "", 1).replace("sqlite:///", "", 1)
        abs_path = (BASE_DIR / rel).resolve()
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{abs_path.as_posix()}"
    if db_url.startswith("sqlite:///"):
        raw_path = db_url.replace("sqlite:///", "", 1)
        Path(raw_path).resolve().parent.mkdir(parents=True, exist_ok=True)
    return db_url


RESOLVED_DATABASE_URL = _resolve_database_url(settings.database_url)

engine = create_engine(
    RESOLVED_DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 15}
    if RESOLVED_DATABASE_URL.startswith("sqlite")
    else {},
    pool_pre_ping=True,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    if settings.database_url.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def verify_wal_mode(db: Session) -> str:
    row = db.execute(text("PRAGMA journal_mode;")).scalar()
    return str(row or "unknown")


def ensure_schema_migrations() -> list[str]:
    """Safely apply additive table/column migrations without touching existing live data."""
    from app.models import (
        BankValuationCache,
        CclSubIndexHistory,
        CviHistory,
        EpiHistory,
        LandRegistryMonthly,
        MacroRateHistory,
    )

    Base.metadata.create_all(
        bind=engine,
        tables=[
            CviHistory.__table__,
            EpiHistory.__table__,
            BankValuationCache.__table__,
            CclSubIndexHistory.__table__,
            LandRegistryMonthly.__table__,
            MacroRateHistory.__table__,
        ],
        checkfirst=True,
    )
    added_columns: list[str] = []
    if not RESOLVED_DATABASE_URL.startswith("sqlite"):
        return added_columns

    with engine.begin() as conn:
        migrations: dict[str, tuple[tuple[str, str], ...]] = {
            "daily_district_snapshots": (
                ("rolling30_tx_psf", "FLOAT"),
                ("rolling30_asking_psf", "FLOAT"),
            ),
            "estates": (
                ("completion_year", "INTEGER"),
                ("total_units", "INTEGER"),
                ("developer", "VARCHAR(128)"),
                ("mtr_station", "VARCHAR(128)"),
                ("school_net", "VARCHAR(32)"),
                ("recommended_blocks", "VARCHAR(160)"),
                ("recommended_orientation", "TEXT"),
                ("renovation_status", "VARCHAR(32) NOT NULL DEFAULT 'NOT_DUE'"),
                ("renovation_note", "TEXT"),
                ("avg_mgmt_fee_psf", "FLOAT"),
                ("mgmt_fee_yoy_pct", "FLOAT"),
                ("mgmt_fee_note", "TEXT"),
                ("haunted_alert_level", "VARCHAR(16) NOT NULL DEFAULT 'LOW'"),
                ("haunted_note", "TEXT"),
                ("parking_spaces", "INTEGER"),
                ("avg_parking_rent_hkd", "INTEGER"),
                ("avg_parking_price_hkd", "INTEGER"),
                ("parking_note", "TEXT"),
                ("parking_data_source", "VARCHAR(16) NOT NULL DEFAULT 'REF'"),
                ("parking_live_rent_count", "INTEGER NOT NULL DEFAULT 0"),
                ("parking_live_sale_count", "INTEGER NOT NULL DEFAULT 0"),
                ("parking_updated_at", "DATETIME"),
            ),
            "raw_listings": (
                ("bedrooms", "INTEGER"),
                ("bedrooms_estimated", "BOOLEAN NOT NULL DEFAULT 0"),
            ),
            "raw_transactions": (
                ("source_url", "TEXT"),
            ),
        }
        for table_name, col_defs in migrations.items():
            cols = {
                row[1]
                for row in conn.execute(text(f"PRAGMA table_info({table_name});")).fetchall()
            }
            if not cols:
                continue
            for col_name, col_type in col_defs:
                if col_name not in cols:
                    conn.execute(
                        text(
                            f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type};"
                        )
                    )
                    added_columns.append(f"{table_name}.{col_name}")
        # Normalize any persisted '凶宅' wording in estates.haunted_note to 'X宅'
        est_cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(estates);")).fetchall()
        }
        if "haunted_note" in est_cols:
            conn.execute(
                text(
                    "UPDATE estates SET haunted_note = REPLACE(haunted_note, '凶宅', 'X宅') "
                    "WHERE haunted_note LIKE '%凶宅%';"
                )
            )
    return added_columns
