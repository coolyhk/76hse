from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.analytics import get_overview_data

router = APIRouter(tags=["Overview"])


@router.get("/overview")
def read_overview(
    housing_type: str = Query("PRIVATE", pattern="^(?i)(PRIVATE|HOS|ALL)$"),
    smoothing: str = Query("30D", pattern="^(?i)(7D|30D)$"),
    include_demo: bool = Query(False),
    db: Session = Depends(get_db),
):
    return get_overview_data(
        db,
        housing_type=housing_type.upper(),
        include_demo=include_demo,
        smoothing=smoothing.upper(),
    )
