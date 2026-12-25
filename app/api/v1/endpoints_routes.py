"""Mumbai location search (with aliases) and multi-modal route generation API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_optional_user
from app.models.entities import RecentSearch, UserAccount
from app.schemas.api import (
    LocationResultOut,
    RouteGenerateRequest,
    RouteGenerateResponse,
)
from app.services.location_search import get_popular_locations, search_locations
from app.services.route_engine import generate_routes

router = APIRouter(tags=["locations_and_routes"])


@router.get("/locations/popular", response_model=list[LocationResultOut])
def popular_locations(db: Session = Depends(get_db)) -> list[LocationResultOut]:
    return get_popular_locations(db)


@router.get("/locations/search", response_model=list[LocationResultOut])
def search_mumbai_locations(
    q: str = Query(default="", description="Location name, alias, abbreviation, or locality (e.g. 'VT', 'Bombay Central', 'Dadar East', 'CBD Belapur')"),
    category: str | None = Query(default=None),
    limit: int = Query(default=12, ge=1, le=30),
    db: Session = Depends(get_db),
) -> list[LocationResultOut]:
    return search_locations(db=db, query=q, category=category, limit=limit)


@router.post("/routes/generate", response_model=RouteGenerateResponse)
def generate_multimodal_routes(
    payload: RouteGenerateRequest,
    user: UserAccount | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> RouteGenerateResponse:
    try:
        res = generate_routes(db=db, req=payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Log search history ONLY when authenticated AND user opted in
    if user and user.save_search_history:
        db.add(
            RecentSearch(
                user_id=user.id,
                origin_query=res.origin.name,
                destination_query=res.destination.name,
                departure_time=payload.departure_time,
            )
        )
        db.commit()
    return res
