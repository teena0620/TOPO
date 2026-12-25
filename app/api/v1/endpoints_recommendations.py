"""Intelligent recommendation engine REST endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.api import RecommendationRequest, RecommendationResponse
from app.services.recommendation_engine import recommend_routes

router = APIRouter(tags=["recommendations"])


@router.post("/recommendations", response_model=RecommendationResponse)
def get_route_recommendations(
    payload: RecommendationRequest,
    db: Session = Depends(get_db),
) -> RecommendationResponse:
    try:
        return recommend_routes(db=db, req=payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
