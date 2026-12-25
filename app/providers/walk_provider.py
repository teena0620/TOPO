"""Walking baseline adapter (clearly labeled geometric estimate)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.providers.base import JourneyContext, ProviderHealth, TransitProviderAdapter
from app.schemas.api import MetricValue, ModeComparisonOption


class WalkProviderAdapter(TransitProviderAdapter):
    provider_code = "WALK"
    provider_name = "Walking"
    mode = "walk"
    integration_type = "heuristic_baseline"

    def health(self, db: Session) -> ProviderHealth:
        return ProviderHealth(runtime_ready=True, missing_requirements=[])

    async def evaluate(self, ctx: JourneyContext) -> list[ModeComparisonOption]:
        settings = get_settings()
        est_min = None
        walk_m = None
        warnings: list[str] = []
        if ctx.distance_km is not None:
            walk_m = int(round(ctx.distance_km * 1000))
            est_min = round((ctx.distance_km / settings.default_walk_speed_kmh) * 60.0, 1)
            if ctx.distance_km > 6.0:
                warnings.append("Long distance for walking alone; recommended primarily for first/last-mile connectors to stations/stops.")
            if ctx.distance_basis == "geodesic_straight_line":
                warnings.append("Uses straight-line distance at 4.8 km/h baseline; connect pedestrian routing (OSRM/Mappls) for actual footpaths & skywalks.")

        return [
            ModeComparisonOption(
                provider_code=self.provider_code,
                provider_name=self.provider_name,
                mode="walk",
                service_variant="Pedestrian baseline (4.8 km/h)",
                availability_status="available" if ctx.distance_km is not None else "partial",
                travel_time_min=MetricValue(
                    value=est_min, unit="min", status="heuristic_baseline" if est_min is not None else "unavailable",
                    note=f"Computed at {settings.default_walk_speed_kmh} km/h baseline.",
                ),
                total_fare_inr=MetricValue(value=0.0, unit="INR", status="verified_official", note="Zero monetary fare."),
                distance_km=MetricValue(
                    value=ctx.distance_km, unit="km",
                    status="geodesic_estimate" if ctx.distance_basis == "geodesic_straight_line" else ("verified_official" if ctx.distance_km else "unavailable"),
                ),
                waiting_time_min=MetricValue(value=0, unit="min", status="verified_official"),
                walking_distance_m=MetricValue(value=walk_m, unit="m", status="geodesic_estimate" if ctx.distance_basis == "geodesic_straight_line" else "heuristic_baseline"),
                transfers=MetricValue(value=0, unit="transfers", status="verified_official"),
                comfort=MetricValue(value="Weather/monsoon & footpath dependent", status="heuristic_baseline"),
                reliability=MetricValue(value="High for short connectors", status="heuristic_baseline"),
                crowding=MetricValue(value=None, status="unavailable"),
                warnings=warnings,
            )
        ]
