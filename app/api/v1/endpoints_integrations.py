"""Modular data integrations REST endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.integrations.catalog import get_integrations_catalog
from app.integrations.geocoding_service import GeocodingService
from app.integrations.road_routing_service import RoadRoutingService
from app.integrations.schedule_service import ScheduleService
from app.integrations.traffic_service import TrafficService
from app.integrations.transit_services import (
    BusRoutingService,
    FareIntegrationService,
    MetroRoutingService,
    RailwayRoutingService,
)

router = APIRouter(prefix="/integrations", tags=["integrations"])

geocoder = GeocodingService()
road_router = RoadRoutingService()
traffic_svc = TrafficService()
schedule_svc = ScheduleService()
rail_svc = RailwayRoutingService()
metro_svc = MetroRoutingService()
bus_svc = BusRoutingService()
fare_svc = FareIntegrationService()


class RoadRouteQuery(BaseModel):
    origin_lat: float = Field(..., ge=18.5, le=19.8)
    origin_lon: float = Field(..., ge=72.6, le=73.6)
    dest_lat: float = Field(..., ge=18.5, le=19.8)
    dest_lon: float = Field(..., ge=72.6, le=73.6)
    profile: str = Field(default="driving", pattern="^(driving|walking)$")


@router.get("/status")
def integrations_status(db: Session = Depends(get_db)) -> dict:
    return get_integrations_catalog(db)


@router.get("/geocode")
async def geocode(
    q: str = Query(..., min_length=1),
    limit: int = Query(default=5, ge=1, le=15),
    db: Session = Depends(get_db),
):
    return await geocoder.geocode(db, q, limit=limit)


@router.post("/road-route")
async def road_route(payload: RoadRouteQuery):
    return await road_router.route(
        origin_lat=payload.origin_lat,
        origin_lon=payload.origin_lon,
        dest_lat=payload.dest_lat,
        dest_lon=payload.dest_lon,
        profile=payload.profile,
    )


@router.get("/traffic")
async def traffic_flow(
    lat: float = Query(default=19.076, ge=18.5, le=19.8),
    lon: float = Query(default=72.877, ge=72.6, le=73.6),
):
    return await traffic_svc.flow_at_point(lat, lon)


@router.get("/schedule")
def schedule_lookup(
    operator_code: str = Query(..., description="WR, CR, HR, TH, BEST, NMMT, TMT, KDMT, MBMT, VVMT, UMT, MMMOCL"),
    from_stop: str = Query(..., min_length=1),
    to_stop: str = Query(..., min_length=1),
    after_time: str = Query(default="09:00"),
    limit: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
):
    return schedule_svc.next_departures(db, operator_code, from_stop, to_stop, after_time, limit)


@router.get("/transit/rail")
def rail_routes(
    origin: str = Query(...),
    destination: str = Query(...),
    departure_time: str = Query(default="09:00"),
    db: Session = Depends(get_db),
):
    return rail_svc.route(db, origin, destination, departure_time)


@router.get("/transit/metro")
def metro_routes(
    origin: str = Query(...),
    destination: str = Query(...),
    departure_time: str = Query(default="09:00"),
    db: Session = Depends(get_db),
):
    return metro_svc.route(db, origin, destination, departure_time)


@router.get("/transit/bus")
def bus_routes(
    origin: str = Query(...),
    destination: str = Query(...),
    departure_time: str = Query(default="09:00"),
    db: Session = Depends(get_db),
):
    return bus_svc.status_and_routes(db, origin, destination, departure_time)


@router.get("/fare")
def integrated_fare(
    rule_key: str = Query(...),
    distance_km: float = Query(..., gt=0, le=200),
    is_night: bool = Query(default=False),
    crosses_bmc_limit: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    return fare_svc.calculate(db, rule_key, distance_km, is_night, crosses_bmc_limit)
