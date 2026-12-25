"""Verified coverage catalog & integration readiness status (never leaks secret keys)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import FareRule, Stop, TransitAgency


def get_integrations_catalog(db: Session) -> dict:
    settings = get_settings()
    bus_counts = {}
    for agency in db.query(TransitAgency).filter_by(primary_mode="bus").all():
        bus_counts[agency.code] = db.query(Stop).filter_by(agency_id=agency.id).count()

    return {
        "security_note": "All API keys are read strictly from environment variables (.env). Secret values are never exposed.",
        "modular_services": [
            "geocoding",
            "railway_routing",
            "metro_routing",
            "bus_routing",
            "road_routing",
            "fare_calculation",
            "schedule_information",
            "traffic_information",
        ],
        "providers": [
            {
                "key": "google_maps_platform",
                "name": "Google Maps Platform (Routes / Geocoding)",
                "role": "Road/walk routing, geocoding, basic transit directions",
                "configured": bool(settings.google_maps_api_key),
                "enabled": settings.enable_external_routing or settings.enable_external_geocoding,
                "coverage_caveat": "Does NOT provide complete Mumbai suburban rail UTS fare tiers (1st/2nd/AC/passes) or intermediate transit waypoints.",
            },
            {
                "key": "mappls",
                "name": "Mappls (MapmyIndia)",
                "role": "India geocoding (eLoc), routing, live traffic ETA",
                "configured": bool(settings.mappls_api_key),
                "enabled": settings.enable_external_routing or settings.enable_external_geocoding,
                "coverage_caveat": "Strong Indian roads & addressing; does NOT provide Mumbai suburban train timetables/UTS fares.",
            },
            {
                "key": "osm_nominatim",
                "name": "OpenStreetMap / Nominatim",
                "role": "Open geocoding & basemap geography",
                "configured": True,
                "enabled": settings.enable_external_geocoding,
                "coverage_caveat": "Public server max 1 req/sec with custom User-Agent; no bulk geocoding.",
            },
            {
                "key": "openrouteservice",
                "name": "OpenRouteService (ORS)",
                "role": "Open driving & pedestrian routing",
                "configured": bool(settings.ors_api_key),
                "enabled": settings.enable_external_routing,
                "coverage_caveat": "No live traffic; pedestrian sidewalk safety tags are uneven in India.",
            },
            {
                "key": "tomtom_traffic",
                "name": "TomTom Traffic API",
                "role": "Real-time traffic flow & incidents (India)",
                "configured": bool(settings.tomtom_api_key),
                "enabled": settings.enable_live_traffic_api,
                "coverage_caveat": "Requires key; traffic is never simulated as real-time when disabled.",
            },
            {
                "key": "here_traffic",
                "name": "HERE Traffic API",
                "role": "Real-time probe traffic flow (India)",
                "configured": bool(settings.here_api_key),
                "enabled": settings.enable_live_traffic_api,
                "coverage_caveat": "Requires key; traffic is never simulated as real-time when disabled.",
            },
            {
                "key": "mmr_gtfs_feeds",
                "name": "BEST / NMMT / TMT / KDMT / MBMT / VVMT / UMT GTFS",
                "role": "Municipal bus stops, routes & static schedules",
                "configured": sum(bus_counts.values()) > 0,
                "enabled": True,
                "ingested_bus_stops": bus_counts,
                "coverage_caveat": "Upload validated GTFS .zip packages from Mobility Database / official agencies via /api/v1/ingestion/gtfs.",
            },
            {
                "key": "verified_mmr_fares",
                "name": "MMRTA & BEST Official Fare Notifications",
                "role": "Verified INR meter & distance-slab fare calculation",
                "configured": db.query(FareRule).count() > 0,
                "enabled": True,
                "rules_loaded": db.query(FareRule).count(),
                "coverage_caveat": "Auto & Kaali-Peeli effective Sep 1, 2026; BEST Non-AC/AC slabs verified. Rail/Metro matrices pending.",
            },
        ],
    }
