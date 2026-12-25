"""Modular Railway, Metro, Bus Routing & Fare Integration Facades."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.integrations.base import IntegrationResult
from app.models.entities import FareRule, Stop, TransitAgency, TransitLine
from app.services.fare_engine import calculate_fare
from app.services.route_engine import generate_routes
from app.schemas.api import RouteGenerateRequest


class RailwayRoutingService:
    def route(self, db: Session, origin: str, destination: str, departure_time: str = "09:00") -> IntegrationResult[list[dict[str, Any]]]:
        res = generate_routes(db, RouteGenerateRequest(origin=origin, destination=destination, departure_time=departure_time))
        rail_routes = [r.model_dump() for r in res.routes if "local_train" in r.modes_used]
        return IntegrationResult(
            service="railway_routing",
            provider="topo_mmr_rail_graph",
            data_status="derived_from_ingested_feed" if any(r["estimated_duration_min"]["status"] == "derived_from_ingested_feed" for r in rail_routes) else "estimated_baseline",
            is_realtime=False,
            confidence="medium",
            data=rail_routes,
            disclaimer="Uses real WR/CR/HR/TH corridor graph. Exact local train fares & non-imported timetables require UTS/GTFS feeds (Google Maps does not supply complete Mumbai UTS tier fares).",
        )


class MetroRoutingService:
    def route(self, db: Session, origin: str, destination: str, departure_time: str = "09:00") -> IntegrationResult[list[dict[str, Any]]]:
        res = generate_routes(db, RouteGenerateRequest(origin=origin, destination=destination, departure_time=departure_time))
        metro_routes = [r.model_dump() for r in res.routes if "metro" in r.modes_used]
        op_count = db.query(TransitLine).filter_by(corridor_type="metro", operational_status="fully_operational").count()
        return IntegrationResult(
            service="metro_routing",
            provider="topo_mmr_metro_graph",
            data_status="estimated_baseline",
            is_realtime=False,
            confidence="medium",
            data=metro_routes,
            disclaimer=f"Routes across {op_count} registry-listed operational Metro corridors. Run POST /api/v1/metro/verify to check official MMMOCL/MMRDA portals before relying on phased lines.",
        )


class BusRoutingService:
    def status_and_routes(self, db: Session, origin: str, destination: str, departure_time: str = "09:00") -> IntegrationResult[dict[str, Any]]:
        bus_agencies = db.query(TransitAgency).filter_by(primary_mode="bus").all()
        counts = {a.code: db.query(Stop).filter_by(agency_id=a.id).count() for a in bus_agencies}
        total_stops = sum(counts.values())
        res = generate_routes(db, RouteGenerateRequest(origin=origin, destination=destination, departure_time=departure_time))
        bus_routes = [r.model_dump() for r in res.routes if "bus" in r.modes_used]
        return IntegrationResult(
            service="bus_routing",
            provider="topo_mmr_bus_gtfs",
            data_status="derived_from_ingested_feed" if total_stops > 0 else "feed_required",
            is_realtime=False,
            confidence="medium" if total_stops > 0 else "low",
            data={"stop_counts_by_agency": counts, "routes": bus_routes},
            disclaimer=(
                f"{total_stops} real municipal bus stops loaded across MMR. BEST fares use verified slabs; "
                "NMMT/TMT/KDMT/MBMT/VVMT/UMT schedules and route paths require uploaded GTFS feeds."
            ),
        )


class FareIntegrationService:
    def calculate(
        self,
        db: Session,
        rule_key: str,
        distance_km: float,
        is_night: bool = False,
        crosses_bmc_limit: bool = False,
    ) -> IntegrationResult[dict[str, Any]]:
        rule = db.query(FareRule).filter_by(rule_key=rule_key).first()
        if not rule:
            return IntegrationResult(
                service="fare_calculation",
                provider="topo_tariff_engine",
                data_status="feed_required",
                is_realtime=False,
                confidence="low",
                data=None,
                disclaimer=f"Fare rule '{rule_key}' is not loaded. Rail/Metro/other bus fare matrices must be imported officially.",
            )
        calc = calculate_fare(rule, distance_km=distance_km, is_night=is_night, crosses_bmc_limit=crosses_bmc_limit)
        return IntegrationResult(
            service="fare_calculation",
            provider=rule.source_name,
            data_status="verified_notification",
            is_realtime=False,
            confidence="high",
            data=calc.model_dump(),
            disclaimer="Computed from verified official MMRTA/BEST notification (excludes tolls & signal waiting charges).",
        )
