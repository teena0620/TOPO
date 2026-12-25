"""Transit corridor listing and dynamic Mumbai Metro operational status verification."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.v1.ws_alerts import broadcaster
from app.core.database import get_db
from app.models.entities import TransitAgency, TransitLine
from app.schemas.api import (
    MetroStatusUpdateRequest,
    MetroVerifyResult,
    TransitLineOut,
)
from app.services.metro_verifier import update_metro_line_status, verify_metro_lines

router = APIRouter(tags=["lines_and_metro"])


def _line_out(line: TransitLine) -> TransitLineOut:
    return TransitLineOut(
        line_code=line.line_code,
        agency_code=line.agency.code,
        name=line.name,
        corridor_type=line.corridor_type,
        termini_summary=line.termini_summary,
        color_hex=line.color_hex,
        operational_status=line.operational_status,
        status_detail=line.status_detail,
        verification_status=line.verification_status,
        last_verified_at=line.last_verified_at,
        source_url=line.source_url,
        metadata_json=line.metadata_json or {},
    )


@router.get("/lines", response_model=list[TransitLineOut])
def list_lines(
    corridor_type: str | None = Query(default=None),
    agency_code: str | None = Query(default=None),
    operational_status: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[TransitLineOut]:
    query = db.query(TransitLine).join(TransitAgency)
    if corridor_type:
        query = query.filter(TransitLine.corridor_type == corridor_type)
    if agency_code:
        query = query.filter(TransitAgency.code == agency_code.upper())
    if operational_status:
        query = query.filter(TransitLine.operational_status == operational_status)
    lines = query.order_by(TransitLine.corridor_type, TransitLine.line_code).all()
    return [_line_out(l) for l in lines]


@router.get("/metro/status", response_model=list[TransitLineOut])
def get_metro_status(db: Session = Depends(get_db)) -> list[TransitLineOut]:
    lines = (
        db.query(TransitLine)
        .filter_by(corridor_type="metro")
        .order_by(TransitLine.line_code)
        .all()
    )
    return [_line_out(l) for l in lines]


@router.post("/metro/verify", response_model=list[MetroVerifyResult])
async def trigger_metro_verification(
    line_code: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[MetroVerifyResult]:
    results = await verify_metro_lines(db=db, line_code=line_code)
    await broadcaster.broadcast(
        "metro_verification_run",
        {"checked": len(results), "line_code": line_code},
    )
    return results


@router.patch("/metro/{line_code}/status", response_model=TransitLineOut)
async def patch_metro_status(
    line_code: str,
    payload: MetroStatusUpdateRequest,
    db: Session = Depends(get_db),
) -> TransitLineOut:
    updated = update_metro_line_status(db=db, line_code=line_code, payload=payload)
    if not updated:
        raise HTTPException(status_code=404, detail=f"Metro line '{line_code}' not found.")
    out = _line_out(updated)
    await broadcaster.broadcast(
        "metro_status_updated",
        {
            "line_code": out.line_code,
            "operational_status": out.operational_status,
            "status_detail": out.status_detail,
        },
    )
    return out
