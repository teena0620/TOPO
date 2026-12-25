"""Personalized Mumbai commuter dashboard, monthly calculator, shortcuts & issue reports."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, get_optional_user
from app.models.entities import (
    DataIssueReport,
    RecentSearch,
    SavedJourney,
    SavedPlace,
    UserAccount,
)
from app.services.commute_calculator import (
    MonthlyCalculateRequest,
    MonthlyCalculateResponse,
    calculate_monthly_commute,
)
from app.services.location_search import resolve_location

router = APIRouter(tags=["commuter_dashboard"])


# --- Schemas ---

class SavedPlaceCreate(BaseModel):
    place_type: Literal["home", "office", "college", "favourite_station"]
    label: str = Field(..., min_length=1, max_length=120)
    location_query: str = Field(..., min_length=1, max_length=200)


class SavedPlaceOut(BaseModel):
    id: int
    place_type: str
    label: str
    location_query: str
    location_slug: Optional[str] = None
    zone_code: Optional[str] = None
    created_at: datetime


class SavedJourneyCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=140)
    origin_query: str = Field(..., min_length=1, max_length=200)
    destination_query: str = Field(..., min_length=1, max_length=200)
    preferred_mode: Optional[str] = Field(default=None, max_length=40)
    departure_time: str = Field(default="09:00", max_length=10)
    trips_per_week: int = Field(default=10, ge=1, le=40)


class SavedJourneyOut(BaseModel):
    id: int
    title: str
    origin_query: str
    destination_query: str
    preferred_mode: Optional[str] = None
    departure_time: str
    trips_per_week: int
    created_at: datetime


class RecentSearchOut(BaseModel):
    id: int
    origin_query: str
    destination_query: str
    departure_time: str
    searched_at: datetime


class IssueReportCreate(BaseModel):
    report_type: Literal["incorrect_station", "incorrect_fare", "incorrect_route", "metro_status", "other"]
    target_ref: str = Field(..., min_length=2, max_length=200)
    description: str = Field(..., min_length=8, max_length=1000)


class IssueReportOut(BaseModel):
    id: int
    report_type: str
    target_ref: str
    description: str
    status: str
    created_at: datetime


# --- Public / Anonymous-Friendly Endpoints ---

@router.get("/commute/shortcuts")
def popular_commute_shortcuts() -> list[dict]:
    return [
        {"title": "Thane → Andheri", "origin": "Thane", "destination": "Andheri", "time": "09:00", "tag": "Central + Metro L1"},
        {"title": "Andheri → CSMT", "origin": "Andheri", "destination": "CSMT", "time": "09:00", "tag": "Western / Metro L3"},
        {"title": "Dadar → BKC", "origin": "Dadar", "destination": "BKC", "time": "09:30", "tag": "Metro L3 / Taxi"},
        {"title": "Vashi → Churchgate", "origin": "Vashi", "destination": "Churchgate", "time": "08:45", "tag": "Harbour → WR/CR"},
        {"title": "Borivali → Lower Parel", "origin": "Borivali", "destination": "Lower Parel", "time": "08:30", "tag": "Western Line Spine"},
        {"title": "IIT Bombay → Ghatkopar", "origin": "IIT Bombay", "destination": "Ghatkopar", "time": "17:30", "tag": "Auto / BEST + CR"},
    ]


@router.post("/commute/monthly-calculate", response_model=MonthlyCalculateResponse)
def monthly_commute_calc(
    payload: MonthlyCalculateRequest,
    db: Session = Depends(get_db),
) -> MonthlyCalculateResponse:
    """Works anonymously without logging in."""
    return calculate_monthly_commute(db, payload)


@router.post("/reports", response_model=IssueReportOut, status_code=status.HTTP_201_CREATED)
def submit_issue_report(
    payload: IssueReportCreate,
    user: UserAccount | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> IssueReportOut:
    """Submit incorrect station/route/fare report (logged-in OR anonymous)."""
    rec = DataIssueReport(
        user_id=user.id if user else None,
        report_type=payload.report_type,
        target_ref=payload.target_ref.strip(),
        description=payload.description.strip(),
        status="open",
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return IssueReportOut(
        id=rec.id,
        report_type=rec.report_type,
        target_ref=rec.target_ref,
        description=rec.description,
        status=rec.status,
        created_at=rec.created_at,
    )


# --- Authenticated Personal Dashboard Endpoints (strictly scoped to current_user.id) ---

@router.get("/dashboard/places", response_model=list[SavedPlaceOut])
def list_places(
    current_user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SavedPlaceOut]:
    rows = db.query(SavedPlace).filter_by(user_id=current_user.id).order_by(SavedPlace.created_at.desc()).all()
    return [
        SavedPlaceOut(
            id=p.id, place_type=p.place_type, label=p.label,
            location_query=p.location_query, location_slug=p.location_slug,
            zone_code=p.zone_code, created_at=p.created_at,
        )
        for p in rows
    ]


@router.post("/dashboard/places", response_model=SavedPlaceOut, status_code=status.HTTP_201_CREATED)
def create_place(
    payload: SavedPlaceCreate,
    current_user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SavedPlaceOut:
    resolved = resolve_location(db, payload.location_query)
    place = SavedPlace(
        user_id=current_user.id,
        place_type=payload.place_type,
        label=payload.label.strip(),
        location_query=resolved.name if resolved else payload.location_query.strip(),
        location_slug=resolved.slug if resolved else None,
        zone_code=resolved.zone_code if resolved else None,
    )
    db.add(place)
    db.commit()
    db.refresh(place)
    return SavedPlaceOut(
        id=place.id, place_type=place.place_type, label=place.label,
        location_query=place.location_query, location_slug=place.location_slug,
        zone_code=place.zone_code, created_at=place.created_at,
    )


@router.delete("/dashboard/places/{place_id}")
def delete_place(
    place_id: int,
    current_user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    place = db.query(SavedPlace).filter_by(id=place_id, user_id=current_user.id).first()
    if not place:
        raise HTTPException(status_code=404, detail="Saved place not found.")
    db.delete(place)
    db.commit()
    return {"deleted": True}


@router.get("/dashboard/journeys", response_model=list[SavedJourneyOut])
def list_journeys(
    current_user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SavedJourneyOut]:
    rows = db.query(SavedJourney).filter_by(user_id=current_user.id).order_by(SavedJourney.created_at.desc()).all()
    return [
        SavedJourneyOut(
            id=j.id, title=j.title, origin_query=j.origin_query,
            destination_query=j.destination_query, preferred_mode=j.preferred_mode,
            departure_time=j.departure_time, trips_per_week=j.trips_per_week,
            created_at=j.created_at,
        )
        for j in rows
    ]


@router.post("/dashboard/journeys", response_model=SavedJourneyOut, status_code=status.HTTP_201_CREATED)
def create_journey(
    payload: SavedJourneyCreate,
    current_user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SavedJourneyOut:
    journey = SavedJourney(
        user_id=current_user.id,
        title=payload.title.strip(),
        origin_query=payload.origin_query.strip(),
        destination_query=payload.destination_query.strip(),
        preferred_mode=payload.preferred_mode,
        departure_time=payload.departure_time,
        trips_per_week=payload.trips_per_week,
    )
    db.add(journey)
    db.commit()
    db.refresh(journey)
    return SavedJourneyOut(
        id=journey.id, title=journey.title, origin_query=journey.origin_query,
        destination_query=journey.destination_query, preferred_mode=journey.preferred_mode,
        departure_time=journey.departure_time, trips_per_week=journey.trips_per_week,
        created_at=journey.created_at,
    )


@router.delete("/dashboard/journeys/{journey_id}")
def delete_journey(
    journey_id: int,
    current_user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    journey = db.query(SavedJourney).filter_by(id=journey_id, user_id=current_user.id).first()
    if not journey:
        raise HTTPException(status_code=404, detail="Saved journey not found.")
    db.delete(journey)
    db.commit()
    return {"deleted": True}


@router.get("/dashboard/recent-searches", response_model=list[RecentSearchOut])
def list_recent_searches(
    current_user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RecentSearchOut]:
    rows = (
        db.query(RecentSearch)
        .filter_by(user_id=current_user.id)
        .order_by(RecentSearch.searched_at.desc())
        .limit(20)
        .all()
    )
    return [
        RecentSearchOut(
            id=r.id, origin_query=r.origin_query, destination_query=r.destination_query,
            departure_time=r.departure_time, searched_at=r.searched_at,
        )
        for r in rows
    ]


@router.delete("/dashboard/recent-searches")
def clear_recent_searches(
    current_user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    deleted = db.query(RecentSearch).filter_by(user_id=current_user.id).delete()
    db.commit()
    return {"cleared": deleted}


@router.get("/dashboard/export")
def export_my_data(
    current_user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """GDPR/DPDP-aligned personal data export."""
    places = db.query(SavedPlace).filter_by(user_id=current_user.id).all()
    journeys = db.query(SavedJourney).filter_by(user_id=current_user.id).all()
    searches = db.query(RecentSearch).filter_by(user_id=current_user.id).all()
    reports = db.query(DataIssueReport).filter_by(user_id=current_user.id).all()
    return {
        "profile": {
            "email": current_user.email,
            "display_name": current_user.display_name,
            "save_search_history": current_user.save_search_history,
            "created_at": current_user.created_at.isoformat(),
        },
        "saved_places": [
            {"type": p.place_type, "label": p.label, "location": p.location_query}
            for p in places
        ],
        "saved_journeys": [
            {"title": j.title, "origin": j.origin_query, "destination": j.destination_query, "trips_per_week": j.trips_per_week}
            for j in journeys
        ],
        "recent_searches": [
            {"origin": r.origin_query, "destination": r.destination_query, "time": r.departure_time, "at": r.searched_at.isoformat()}
            for r in searches
        ],
        "issue_reports": [
            {"type": rep.report_type, "target": rep.target_ref, "description": rep.description, "status": rep.status}
            for rep in reports
        ],
    }
