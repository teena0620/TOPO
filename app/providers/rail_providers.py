"""Suburban railway adapters (WR, CR, Harbour, Trans-Harbour)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.entities import Stop, TransitAgency
from app.providers.base import JourneyContext, ProviderHealth, TransitProviderAdapter
from app.schemas.api import MetricValue, ModeComparisonOption


class SuburbanRailAdapter(TransitProviderAdapter):
    def __init__(self, provider_code: str, provider_name: str) -> None:
        self.provider_code = provider_code
        self.provider_name = provider_name
        self.mode = "suburban_rail"
        self.integration_type = "csv_matrix"

    def _stops_count(self, db: Session) -> int:
        agency = db.query(TransitAgency).filter_by(code=self.provider_code).first()
        if not agency:
            return 0
        return db.query(Stop).filter_by(agency_id=agency.id).count()

    def health(self, db: Session) -> ProviderHealth:
        stops = self._stops_count(db)
        missing = []
        if stops == 0:
            missing.append(
                f"Import verified {self.provider_code} station CSV via POST /api/v1/ingestion/rail-stops and official UTS fare matrix."
            )
        return ProviderHealth(runtime_ready=stops > 0, missing_requirements=missing)

    async def evaluate(self, ctx: JourneyContext) -> list[ModeComparisonOption]:
        stops = self._stops_count(ctx.db)
        return [
            ModeComparisonOption(
                provider_code=self.provider_code,
                provider_name=self.provider_name,
                mode="suburban_rail",
                service_variant="2nd / 1st / AC Local (feed required)",
                availability_status="feed_required",
                travel_time_min=MetricValue(
                    value=None, unit="min", status="feed_required",
                    note="Train schedules are never fabricated. Import verified timetable GTFS/CSV.",
                ),
                total_fare_inr=MetricValue(
                    value=None, unit="INR", status="feed_required",
                    note="UTS station-to-station distance/fare matrix must be imported for exact INR fare.",
                ),
                distance_km=MetricValue(
                    value=ctx.distance_km, unit="km",
                    status="geodesic_estimate" if ctx.distance_basis == "geodesic_straight_line" else ("verified_official" if ctx.distance_km else "unavailable"),
                ),
                waiting_time_min=MetricValue(value=None, unit="min", status="feed_required"),
                walking_distance_m=MetricValue(value=None, unit="m", status="feed_required"),
                transfers=MetricValue(value=None, status="feed_required"),
                comfort=MetricValue(value="High capacity (AC / 1st / 2nd class)", status="heuristic_baseline"),
                reliability=MetricValue(value=None, status="api_required", note="Requires live WR/CR delay & mega-block feed."),
                crowding=MetricValue(value=None, status="unavailable", note="Peak crowding data requires verified telemetry or minimum crowdsourced samples."),
                warnings=[
                    f"{stops} stations currently loaded for {self.provider_code}.",
                    "Western/Central/Harbour/Trans-Harbour schedules and UTS fares are intentionally withheld until verified data is ingested.",
                ],
                integration_hint=f"POST /api/v1/ingestion/rail-stops with agency_code={self.provider_code}.",
            )
        ]
