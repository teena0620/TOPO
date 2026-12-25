"""Core read endpoints: health, MMR zones, provider registry, stops, alerts."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app import __version__
from app.core.config import get_settings
from app.core.database import engine, get_db
from app.models.entities import (
    FareRule,
    GTFSFeedImport,
    Location,
    MMRZone,
    ServiceAlert,
    Stop,
    TransitAgency,
    TransitLine,
)
from app.schemas.api import HealthOut, MMRZoneOut, ProviderOut, ServiceAlertOut, StopOut

router = APIRouter(tags=["core"])


@router.get("/health", response_model=HealthOut)
def health(db: Session = Depends(get_db)) -> HealthOut:
    settings = get_settings()
    return HealthOut(
        app=settings.app_name,
        version=__version__,
        database_dialect=engine.dialect.name,
        counts={
            "mmr_zones": db.query(MMRZone).count(),
            "transit_agencies": db.query(TransitAgency).count(),
            "transit_lines": db.query(TransitLine).count(),
            "fare_rules": db.query(FareRule).count(),
            "stops_ingested": db.query(Stop).count(),
            "searchable_locations": db.query(Location).count(),
            "feed_imports": db.query(GTFSFeedImport).count(),
            "service_alerts": db.query(ServiceAlert).count(),
        },
        live_integrations={
            "metro_http_probes": settings.enable_live_status_probes,
            "routing_api": settings.routing_api_provider != "none" and bool(settings.routing_api_key),
            "ola_api": bool(settings.ola_api_key),
            "uber_api": bool(settings.uber_server_token),
        },
    )


@router.get("/zones", response_model=list[MMRZoneOut])
def list_zones(db: Session = Depends(get_db)) -> list[MMRZoneOut]:
    zones = db.query(MMRZone).order_by(MMRZone.id).all()
    return [
        MMRZoneOut(
            code=z.code,
            name=z.name,
            region_group=z.region_group,
            district=z.district,
            municipal_body=z.municipal_body,
            center_lat=z.center_lat,
            center_lon=z.center_lon,
            auto_rickshaw_allowed=z.auto_rickshaw_allowed,
            primary_agencies=z.primary_agencies,
            notes=z.notes,
        )
        for z in zones
    ]


@router.get("/providers", response_model=list[ProviderOut])
def list_providers(request: Request, db: Session = Depends(get_db)) -> list[ProviderOut]:
    registry = request.app.state.provider_registry
    agencies = db.query(TransitAgency).order_by(TransitAgency.id).all()
    out: list[ProviderOut] = []
    for a in agencies:
        adapter = registry.get(a.code)
        if adapter:
            h = adapter.health(db)
            ready = h.runtime_ready
            missing = h.missing_requirements
        else:
            ready = False
            missing = ["Adapter not registered in ProviderRegistry"]
        out.append(
            ProviderOut(
                code=a.code,
                name=a.name,
                short_name=a.short_name,
                primary_mode=a.primary_mode,
                integration_type=a.integration_type,
                adapter_key=a.adapter_key,
                official_url=a.official_url,
                supports_live_eta=a.supports_live_eta,
                supports_live_fare=a.supports_live_fare,
                supports_crowding=a.supports_crowding,
                is_active=a.is_active,
                data_status=a.data_status,
                runtime_ready=ready,
                missing_requirements=missing,
            )
        )
    return out


@router.get("/stops", response_model=list[StopOut])
def search_stops(
    q: str | None = Query(default=None, min_length=1),
    agency_code: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[StopOut]:
    query = db.query(Stop, TransitAgency, MMRZone).join(
        TransitAgency, Stop.agency_id == TransitAgency.id
    ).outerjoin(MMRZone, Stop.mmr_zone_id == MMRZone.id)
    if agency_code:
        query = query.filter(TransitAgency.code == agency_code.upper())
    if q:
        query = query.filter(Stop.name.ilike(f"%{q.strip()}%"))
    rows = query.order_by(Stop.name).limit(limit).all()
    return [
        StopOut(
            id=s.id,
            agency_code=a.code,
            zone_code=z.code if z else None,
            external_stop_id=s.external_stop_id,
            station_code=s.station_code,
            name=s.name,
            stop_type=s.stop_type,
            lat=s.lat,
            lon=s.lon,
        )
        for s, a, z in rows
    ]


@router.get("/alerts", response_model=list[ServiceAlertOut])
def list_alerts(db: Session = Depends(get_db)) -> list[ServiceAlertOut]:
    alerts = db.query(ServiceAlert).order_by(ServiceAlert.created_at.desc()).limit(50).all()
    agencies = {a.id: a.code for a in db.query(TransitAgency).all()}
    lines = {l.id: l.line_code for l in db.query(TransitLine).all()}
    zones = {z.id: z.code for z in db.query(MMRZone).all()}
    return [
        ServiceAlertOut(
            id=al.id,
            agency_code=agencies.get(al.agency_id) if al.agency_id else None,
            line_code=lines.get(al.line_id) if al.line_id else None,
            zone_code=zones.get(al.zone_id) if al.zone_id else None,
            alert_type=al.alert_type,
            severity=al.severity,
            title=al.title,
            description=al.description,
            starts_at=al.starts_at,
            ends_at=al.ends_at,
            source_url=al.source_url,
            verification_status=al.verification_status,
            created_at=al.created_at,
        )
        for al in alerts
    ]
