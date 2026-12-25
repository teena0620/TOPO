"""Multi-modal journey comparison endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.api import CompareRequest, CompareResponse
from app.services.comparison_engine import run_comparison

router = APIRouter(tags=["comparison"])


@router.post("/compare", response_model=CompareResponse)
async def compare_modes(
    payload: CompareRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> CompareResponse:
    registry = request.app.state.provider_registry
    return await run_comparison(db=db, registry=registry, req=payload)
