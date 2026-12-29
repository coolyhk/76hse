from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.analytics import get_compare_data, get_historical_trends

router = APIRouter(tags=["Trends"])


@router.get("/trends")
def read_trends(
    timeframe: str = Query("90D", pattern="^(?i)(30D|90D|6M|1Y|ALL)$"),
    housing_type: str = Query("PRIVATE", pattern="^(?i)(PRIVATE|HOS|ALL)$"),
    ccl_type: str = Query(
        "CCL",
        pattern="^(?i)(CCL|CCL_MASS|CCL_HK_ISLAND|CCL_KOWLOON|CCL_NT_WEST|CCL_NT_EAST)$",
    ),
    include_demo: bool = Query(False),
    db: Session = Depends(get_db),
):
    return get_historical_trends(
        db,
        timeframe=timeframe.upper(),
        housing_type=housing_type.upper(),
        ccl_type=ccl_type.upper(),
        include_demo=include_demo,
    )


@router.get("/compare")
def read_compare(
    items: str = Query(
        "district:tsuen_wan,estate:belvedere_garden,estate:the_rise,district:sha_tin",
        description="Comma-separated items in format district:<code> or estate:<code> (max 6)",
    ),
    timeframe: str = Query("90D", pattern="^(?i)(30D|90D|6M|1Y|ALL)$"),
    smoothing: str = Query("30D", pattern="^(?i)(7D|30D)$"),
    housing_type: str = Query("PRIVATE", pattern="^(?i)(PRIVATE|HOS|ALL)$"),
    include_demo: bool = Query(False),
    db: Session = Depends(get_db),
):
    items_list = [s.strip() for s in items.split(",") if s.strip()]
    return get_compare_data(
        db,
        items_spec=items_list,
        timeframe=timeframe.upper(),
        smoothing=smoothing.upper(),
        housing_type=housing_type.upper(),
        include_demo=include_demo,
    )
