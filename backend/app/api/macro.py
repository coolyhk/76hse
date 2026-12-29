from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import MacroRateHistory
from app.services.analytics import get_macro_pulse
from app.services.ingestion import now_hkt

router = APIRouter(tags=["Macro"])


class MacroRatesPatchRequest(BaseModel):
    hibor_1m: float | None = Field(default=None, ge=0.0, le=20.0)
    prime_small: float | None = Field(default=None, ge=0.0, le=20.0)
    prime_large: float | None = Field(default=None, ge=0.0, le=20.0)
    effective_h_cap: float | None = Field(default=None, ge=0.0, le=20.0)
    last_prime_change_date: date | None = None
    last_prime_change_bps: int | None = Field(default=None, ge=-500, le=500)


@router.patch("/macro/rates")
def patch_macro_rates(
    payload: MacroRatesPatchRequest,
    db: Session = Depends(get_db),
):
    """Update HK Prime Rate / effective H-plan cap (protected by Caddy Basic Auth)."""
    latest_row = db.scalars(
        select(MacroRateHistory).order_by(desc(MacroRateHistory.record_date)).limit(1)
    ).first()
    ts = now_hkt()

    if latest_row is None:
        latest_row = MacroRateHistory(
            record_date=ts.date(),
            updated_at=ts,
        )
        db.add(latest_row)

    data = payload.model_dump(exclude_unset=True)
    for field, val in data.items():
        if val is not None:
            setattr(latest_row, field, val)
    latest_row.updated_at = ts
    db.commit()

    return {
        "updated": True,
        "record_date": latest_row.record_date.isoformat(),
        "rates": get_macro_pulse(db).get("rates"),
    }
