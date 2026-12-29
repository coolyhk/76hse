from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import ESTATE_BY_CODE
from app.database import get_db
from app.services.valuation import check_valuation, save_manual_valuation

router = APIRouter(prefix="/valuation", tags=["Valuation"])


class ValuationCheckRequest(BaseModel):
    estate_code: str = Field(..., min_length=1, max_length=64)
    estate_name_zh: str = Field("", max_length=64)
    block: str = Field("", max_length=64)
    floor: str = Field("", max_length=32)
    flat: str = Field("", max_length=32)
    usable_area_sqft: float | None = Field(None, ge=0, le=20000)
    asking_price_hkd: int = Field(..., ge=0, le=500_000_000)
    force_refresh: bool = False


class ManualValuationRequest(BaseModel):
    estate_code: str = Field(..., min_length=1, max_length=64)
    estate_name_zh: str = Field("", max_length=64)
    block: str = Field("", max_length=64)
    floor: str = Field("", max_length=32)
    flat: str = Field("", max_length=32)
    usable_area_sqft: float | None = Field(None, ge=0, le=20000)
    asking_price_hkd: int = Field(0, ge=0, le=500_000_000)
    hsbc_val_hkd: int | None = Field(None, ge=0, le=500_000_000)
    hsb_val_hkd: int | None = Field(None, ge=0, le=500_000_000)
    citi_val_hkd: int | None = Field(None, ge=0, le=500_000_000)


@router.post("/check")
async def post_valuation_check(
    payload: ValuationCheckRequest,
    db: Session = Depends(get_db),
):
    est_def = ESTATE_BY_CODE.get(payload.estate_code)
    name_zh = payload.estate_name_zh.strip() or (est_def.name_zh if est_def else payload.estate_code)
    return await check_valuation(
        db=db,
        estate_code=payload.estate_code,
        estate_name_zh=name_zh,
        block=payload.block,
        floor=payload.floor,
        flat=payload.flat,
        usable_area_sqft=payload.usable_area_sqft,
        asking_price_hkd=payload.asking_price_hkd,
        force_refresh=payload.force_refresh,
    )


@router.patch("/manual")
def patch_manual_valuation(
    payload: ManualValuationRequest,
    db: Session = Depends(get_db),
):
    est_def = ESTATE_BY_CODE.get(payload.estate_code)
    name_zh = payload.estate_name_zh.strip() or (est_def.name_zh if est_def else payload.estate_code)
    return save_manual_valuation(
        db=db,
        estate_code=payload.estate_code,
        estate_name_zh=name_zh,
        block=payload.block,
        floor=payload.floor,
        flat=payload.flat,
        usable_area_sqft=payload.usable_area_sqft,
        asking_price_hkd=payload.asking_price_hkd,
        hsbc_val_hkd=payload.hsbc_val_hkd,
        hsb_val_hkd=payload.hsb_val_hkd,
        citi_val_hkd=payload.citi_val_hkd,
    )
