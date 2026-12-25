"""BEST, NMMT, TMT, KDMT, MBMT, VVMT, and UMT bus provider adapters."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.entities import FareRule, Stop, TransitAgency, TransitLine
from app.providers.base import JourneyContext, ProviderHealth, TransitProviderAdapter
from app.schemas.api import MetricValue, ModeComparisonOption, ProvenanceInfo
from app.services.fare_engine import calculate_fare


class MunicipalBusAdapter(TransitProviderAdapter):
    def __init__(self, provider_code: str, provider_name: str, supports_verified_slabs: bool = False) -> None:
        self.provider_code = provider_code
        self.provider_name = provider_name
        self.mode = "bus"
        self.integration_type = "gtfs_static"
        self.supports_verified_slabs = supports_verified_slabs

    def _loaded_stops_count(self, db: Session) -> int:
        agency = db.query(TransitAgency).filter_by(code=self.provider_code).first()
        if not agency:
            return 0
        return db.query(Stop).filter_by(agency_id=agency.id).count()

    def _loaded_routes_count(self, db: Session) -> int:
        agency = db.query(TransitAgency).filter_by(code=self.provider_code).first()
        if not agency:
            return 0
        return db.query(TransitLine).filter_by(agency_id=agency.id).count()

    def health(self, db: Session) -> ProviderHealth:
        stops = self._loaded_stops_count(db)
        missing: list[str] = []
        if stops == 0:
            missing.append(f"Upload {self.provider_code} GTFS .zip via POST /api/v1/ingestion/gtfs")
        if self.supports_verified_slabs:
            has_rule = db.query(FareRule).filter_by(rule_key="best_non_ac").first() is not None
            return ProviderHealth(runtime_ready=has_rule, missing_requirements=missing)
        return ProviderHealth(runtime_ready=stops > 0, missing_requirements=missing)

    async def evaluate(self, ctx: JourneyContext) -> list[ModeComparisonOption]:
        stops = self._loaded_stops_count(ctx.db)
        routes = self._loaded_routes_count(ctx.db)
        has_feed = stops > 0 and routes > 0

        if self.supports_verified_slabs:
            return self._evaluate_best(ctx, has_feed, stops, routes)

        return [
            ModeComparisonOption(
                provider_code=self.provider_code,
                provider_name=self.provider_name,
                mode="bus",
                service_variant="Ordinary / AC (awaiting GTFS)" if not has_feed else f"{routes} routes ingested",
                availability_status="partial" if has_feed else "feed_required",
                travel_time_min=MetricValue(
                    value=None, unit="min", status="feed_required" if not has_feed else "api_required",
                    note="Schedule GTFS feed required." if not has_feed else "Feed loaded; live traffic ETA requires routing API.",
                ),
                total_fare_inr=MetricValue(
                    value=None, unit="INR", status="feed_required",
                    note=f"Verified {self.provider_code} official fare table has not been imported yet.",
                ),
                distance_km=MetricValue(
                    value=ctx.distance_km, unit="km",
                    status="geodesic_estimate" if ctx.distance_basis == "geodesic_straight_line" else ("verified_official" if ctx.distance_km else "unavailable"),
                ),
                waiting_time_min=MetricValue(value=None, unit="min", status="feed_required"),
                walking_distance_m=MetricValue(value=None, unit="m", status="feed_required"),
                transfers=MetricValue(value=None, status="feed_required"),
                comfort=MetricValue(value="Standard municipal bus", status="heuristic_baseline"),
                reliability=MetricValue(value=None, status="api_required"),
                crowding=MetricValue(value=None, status="unavailable", note="No live/crowdsourced occupancy feed connected."),
                warnings=[f"{self.provider_code} timetables and fares are not fabricated. Import official GTFS feed to enable full comparison."],
                integration_hint=f"POST /api/v1/ingestion/gtfs with agency_code={self.provider_code}.",
            )
        ]

    def _evaluate_best(
        self, ctx: JourneyContext, has_feed: bool, stops: int, routes: int
    ) -> list[ModeComparisonOption]:
        options: list[ModeComparisonOption] = []
        for rule_key, label, comfort_label in (
            ("best_non_ac", "BEST Non-AC", "Non-AC city bus"),
            ("best_ac", "BEST AC", "AC city bus"),
        ):
            rule = ctx.db.query(FareRule).filter_by(rule_key=rule_key).first()
            if not rule:
                continue

            warnings: list[str] = []
            fare_metric = MetricValue(value=None, unit="INR", status="unavailable")
            if ctx.distance_km is not None:
                res = calculate_fare(
                    rule=rule,
                    distance_km=ctx.distance_km,
                    is_night=ctx.is_night,
                    crosses_bmc_limit=ctx.crosses_bmc_limit,
                    origin_zone=ctx.origin_zone,
                    destination_zone=ctx.destination_zone,
                )
                warnings.extend(res.warnings)
                fare_metric = MetricValue(
                    value=res.total_fare_inr,
                    unit="INR",
                    status="verified_notification" if ctx.distance_basis == "user_supplied_route_distance" else "geodesic_estimate",
                    note="Calculated from verified BEST distance-slab tariff.",
                )

            if not has_feed:
                warnings.append("BEST schedule/stop GTFS feed not yet imported — timings, waiting time, walking distance, and transfers remain unavailable.")
            if ctx.distance_basis == "geodesic_straight_line":
                warnings.append("Fare slab uses straight-line distance; supply actual bus route km for exact slab lookup.")

            options.append(
                ModeComparisonOption(
                    provider_code=self.provider_code,
                    provider_name=self.provider_name,
                    mode="bus",
                    service_variant=label,
                    availability_status="partial",
                    travel_time_min=MetricValue(
                        value=None, unit="min",
                        status="feed_required" if not has_feed else "api_required",
                        note="Import BEST GTFS for scheduled time; connect traffic API for live ETA.",
                    ),
                    total_fare_inr=fare_metric,
                    distance_km=MetricValue(
                        value=ctx.distance_km, unit="km",
                        status="geodesic_estimate" if ctx.distance_basis == "geodesic_straight_line" else ("verified_official" if ctx.distance_km else "unavailable"),
                    ),
                    waiting_time_min=MetricValue(
                        value=None, unit="min", status="feed_required",
                        note=f"{stops} stops / {routes} routes loaded." if has_feed else "Requires BEST GTFS / Chalo RT feed.",
                    ),
                    walking_distance_m=MetricValue(value=None, unit="m", status="feed_required"),
                    transfers=MetricValue(value=None, status="feed_required"),
                    comfort=MetricValue(value=comfort_label, status="heuristic_baseline"),
                    reliability=MetricValue(value=None, status="api_required"),
                    crowding=MetricValue(value=None, status="unavailable", note="No live crowding telemetry connected."),
                    warnings=warnings,
                    integration_hint="Upload BEST GTFS zip via POST /api/v1/ingestion/gtfs with agency_code=BEST.",
                    provenance=ProvenanceInfo(
                        source_name=rule.source_name,
                        verification_status=rule.verification_status,
                        source_url=rule.source_url,
                        effective_from=rule.effective_from,
                    ),
                )
            )
        return options
