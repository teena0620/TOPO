"""Verified MMRTA & BEST fare rules and INR calculator endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.entities import FareRule, MMRZone
from app.schemas.api import (
    FareCalculateRequest,
    FareCalculateResponse,
    FareRuleOut,
    FareSlabOut,
)
from app.services.fare_engine import calculate_fare

router = APIRouter(prefix="/fares", tags=["fares"])


@router.get("/rules", response_model=list[FareRuleOut])
def list_fare_rules(db: Session = Depends(get_db)) -> list[FareRuleOut]:
    rules = db.query(FareRule).order_by(FareRule.id).all()
    return [
        FareRuleOut(
            rule_key=r.rule_key,
            agency_code=r.agency.code,
            service_class=r.service_class,
            pricing_model=r.pricing_model,
            currency=r.currency,
            base_distance_km=r.base_distance_km,
            base_fare_inr=r.base_fare_inr,
            per_km_rate_inr=r.per_km_rate_inr,
            extra_slab_km=r.extra_slab_km,
            extra_slab_fare_inr=r.extra_slab_fare_inr,
            inter_municipal_surcharge_inr=r.inter_municipal_surcharge_inr,
            night_surcharge_pct=r.night_surcharge_pct,
            night_start_hour=r.night_start_hour,
            night_end_hour=r.night_end_hour,
            effective_from=r.effective_from,
            verification_status=r.verification_status,
            source_name=r.source_name,
            source_url=r.source_url,
            notes=r.notes,
            slabs=[
                FareSlabOut(min_km=s.min_km, max_km=s.max_km, fare_inr=s.fare_inr)
                for s in sorted(r.slabs, key=lambda x: x.min_km)
            ],
        )
        for r in rules
    ]


@router.post("/calculate", response_model=FareCalculateResponse)
def compute_fare(payload: FareCalculateRequest, db: Session = Depends(get_db)) -> FareCalculateResponse:
    rule = db.query(FareRule).filter_by(rule_key=payload.rule_key).first()
    if not rule:
        raise HTTPException(status_code=404, detail=f"Fare rule '{payload.rule_key}' not found.")

    origin_zone = (
        db.query(MMRZone).filter_by(code=payload.origin_zone_code).first()
        if payload.origin_zone_code
        else None
    )
    dest_zone = (
        db.query(MMRZone).filter_by(code=payload.destination_zone_code).first()
        if payload.destination_zone_code
        else None
    )

    try:
        return calculate_fare(
            rule=rule,
            distance_km=payload.distance_km,
            is_night=payload.is_night,
            crosses_bmc_limit=payload.crosses_bmc_limit,
            origin_zone=origin_zone,
            destination_zone=dest_zone,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
