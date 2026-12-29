from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Estate
from app.services.analytics import (
    get_district_drilldown,
    get_district_price_cuts,
    get_district_transactions,
    get_estate_active_listings,
)
from app.services.ingestion import now_hkt

router = APIRouter(prefix="/districts", tags=["Districts"])
estates_router = APIRouter(prefix="/estates", tags=["Estates"])


class EstateNotesPatch(BaseModel):
    renovation_status: str | None = Field(
        None, pattern="^(COMPLETED|IN_PROGRESS|UPCOMING_MBIS|NOT_DUE)$"
    )
    renovation_note: str | None = None
    avg_mgmt_fee_psf: float | None = Field(None, ge=0, le=30)
    mgmt_fee_yoy_pct: float | None = Field(None, ge=-50, le=100)
    mgmt_fee_note: str | None = None
    haunted_alert_level: str | None = Field(None, pattern="^(HIGH|MODERATE|LOW)$")
    haunted_note: str | None = None
    parking_spaces: int | None = Field(None, ge=0, le=50000)
    avg_parking_rent_hkd: int | None = Field(None, ge=0, le=50000)
    avg_parking_price_hkd: int | None = Field(None, ge=0, le=20000000)
    parking_note: str | None = None


@estates_router.patch("/{estate_code}/notes")
def update_estate_notes(
    estate_code: str,
    payload: EstateNotesPatch,
    db: Session = Depends(get_db),
):
    est = db.scalar(select(Estate).where(Estate.estate_code == estate_code))
    if not est:
        raise HTTPException(status_code=404, detail=f"Estate not found: {estate_code}")

    updates = payload.model_dump(exclude_unset=True)
    parking_fields = {
        "parking_spaces",
        "avg_parking_rent_hkd",
        "avg_parking_price_hkd",
        "parking_note",
    }
    for field, val in updates.items():
        setattr(est, field, val)
    if parking_fields.intersection(updates.keys()):
        est.parking_data_source = "MANUAL"
        est.parking_updated_at = now_hkt()
    db.commit()
    db.refresh(est)
    return {
        "estate_code": est.estate_code,
        "renovation_status": est.renovation_status,
        "renovation_note": est.renovation_note,
        "avg_mgmt_fee_psf": est.avg_mgmt_fee_psf,
        "mgmt_fee_yoy_pct": est.mgmt_fee_yoy_pct,
        "mgmt_fee_note": est.mgmt_fee_note,
        "haunted_alert_level": est.haunted_alert_level,
        "haunted_note": est.haunted_note,
        "parking_spaces": est.parking_spaces,
        "avg_parking_rent_hkd": est.avg_parking_rent_hkd,
        "avg_parking_price_hkd": est.avg_parking_price_hkd,
        "parking_note": est.parking_note,
        "parking_data_source": est.parking_data_source,
        "parking_live_rent_count": est.parking_live_rent_count,
        "parking_live_sale_count": est.parking_live_sale_count,
        "parking_updated_at": est.parking_updated_at.isoformat() if est.parking_updated_at else None,
    }


@estates_router.get("/{estate_code}/listings")
def read_estate_listings(
    estate_code: str,
    bedrooms: str | None = Query(None, pattern="^(?i)(ALL|1|2|3|4\\+)$"),
    min_area: float | None = Query(None, ge=0),
    max_area: float | None = Query(None, ge=0),
    price_cut_only: bool = Query(False),
    market_type: str | None = Query(
        None, pattern="^(?i)(all|HOS_SECOND|OPEN_MARKET)$"
    ),
    sort_by: str = Query(
        "price_asc",
        pattern="^(?i)(price_asc|price_desc|psf_asc|psf_desc|cut_desc|newest)$",
    ),
    limit: int = Query(100, ge=1, le=300),
    include_demo: bool = Query(False),
    db: Session = Depends(get_db),
):
    try:
        return get_estate_active_listings(
            db,
            estate_code=estate_code,
            bedrooms=bedrooms,
            min_area=min_area,
            max_area=max_area,
            price_cut_only=price_cut_only,
            market_type=market_type,
            sort_by=sort_by.lower(),
            limit=limit,
            include_demo=include_demo,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{district_code}")
def read_district_detail(
    district_code: str,
    timeframe: str = Query("90D", pattern="^(?i)(30D|90D|6M|1Y|ALL)$"),
    housing_type: str = Query("ALL", pattern="^(?i)(PRIVATE|HOS|ALL)$"),
    sub_district: str | None = Query(None),
    ccl_type: str | None = Query(
        None,
        pattern="^(?i)(CCL|CCL_MASS|CCL_HK_ISLAND|CCL_KOWLOON|CCL_NT_WEST|CCL_NT_EAST)$",
    ),
    include_demo: bool = Query(False),
    db: Session = Depends(get_db),
):
    try:
        return get_district_drilldown(
            db,
            district_code=district_code,
            timeframe=timeframe.upper(),
            housing_type=housing_type.upper(),
            sub_district=sub_district,
            ccl_type=ccl_type.upper() if ccl_type else None,
            include_demo=include_demo,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{district_code}/transactions")
def read_district_transactions(
    district_code: str,
    estate_code: str | None = Query(None),
    housing_type: str | None = Query(None),
    sub_district: str | None = Query(None),
    min_area: float | None = Query(None, ge=0),
    max_area: float | None = Query(None, ge=0),
    bedrooms: str | None = Query(None, pattern="^(?i)(ALL|1|2|3|4\\+|OTHER)$"),
    sort_by: str = Query(
        "tx_date",
        pattern="^(?i)(tx_date|saleable_area_sqft|price_hkd|price_per_sqft|gain_loss_pct)$",
    ),
    sort_order: str = Query("desc", pattern="^(?i)(asc|desc)$"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    include_demo: bool = Query(False),
    db: Session = Depends(get_db),
):
    return {
        "district_code": district_code,
        "items": get_district_transactions(
            db,
            district_code=district_code,
            estate_code=estate_code,
            housing_type=housing_type,
            sub_district=sub_district,
            min_area=min_area,
            max_area=max_area,
            bedrooms=bedrooms,
            sort_by=sort_by.lower(),
            sort_order=sort_order.lower(),
            limit=limit,
            offset=offset,
            include_demo=include_demo,
        ),
    }


@router.get("/{district_code}/price-cuts")
def read_district_price_cuts(
    district_code: str,
    estate_code: str | None = Query(None),
    housing_type: str | None = Query(None),
    sub_district: str | None = Query(None),
    bedrooms: str | None = Query(None, pattern="^(?i)(ALL|1|2|3|4\\+|OTHER)$"),
    sort_by: str = Query(
        "cut_pct_desc",
        pattern="^(?i)(cut_pct_desc|price_asc|psf_asc)$",
    ),
    limit: int = Query(30, ge=1, le=100),
    include_demo: bool = Query(False),
    db: Session = Depends(get_db),
):
    return {
        "district_code": district_code,
        "items": get_district_price_cuts(
            db,
            district_code=district_code,
            estate_code=estate_code,
            housing_type=housing_type,
            sub_district=sub_district,
            bedrooms=bedrooms,
            sort_by=sort_by.lower(),
            limit=limit,
            include_demo=include_demo,
        ),
    }
