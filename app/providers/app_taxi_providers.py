"""App-based taxi adapters (Ola, Uber) — strict api_required when keys are absent."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.providers.base import JourneyContext, ProviderHealth, TransitProviderAdapter
from app.schemas.api import MetricValue, ModeComparisonOption


class AppTaxiAdapter(TransitProviderAdapter):
    def __init__(self, provider_code: str, provider_name: str, env_key_name: str) -> None:
        self.provider_code = provider_code
        self.provider_name = provider_name
        self.env_key_name = env_key_name
        self.mode = "app_taxi"
        self.integration_type = "provider_api"

    def _has_credentials(self) -> bool:
        settings = get_settings()
        return bool(getattr(settings, self.env_key_name, "").strip())

    def health(self, db: Session) -> ProviderHealth:
        if self._has_credentials():
            return ProviderHealth(runtime_ready=True, missing_requirements=[])
        return ProviderHealth(
            runtime_ready=False,
            missing_requirements=[f"Set {self.env_key_name.upper()} in .env for licensed live quotes."],
        )

    async def evaluate(self, ctx: JourneyContext) -> list[ModeComparisonOption]:
        ready = self._has_credentials()
        note = (
            "Credentials present; wire live HTTP quote client in production adapter."
            if ready
            else f"{self.provider_name} dynamic fares & surge pricing require licensed partner API credentials ({self.env_key_name.upper()}). No fake estimates are generated."
        )
        return [
            ModeComparisonOption(
                provider_code=self.provider_code,
                provider_name=self.provider_name,
                mode="app_taxi",
                service_variant="Dynamic Mini / Sedan / Prime / Auto",
                availability_status="api_required",
                travel_time_min=MetricValue(value=None, unit="min", status="api_required", note=note),
                total_fare_inr=MetricValue(value=None, unit="INR", status="api_required", note=note),
                distance_km=MetricValue(
                    value=ctx.distance_km, unit="km",
                    status="geodesic_estimate" if ctx.distance_basis == "geodesic_straight_line" else ("verified_official" if ctx.distance_km else "unavailable"),
                ),
                waiting_time_min=MetricValue(value=None, unit="min", status="api_required", note="Live pickup ETA unavailable without partner API."),
                walking_distance_m=MetricValue(value=0, unit="m", status="heuristic_baseline"),
                transfers=MetricValue(value=0, unit="transfers", status="heuristic_baseline"),
                comfort=MetricValue(value="AC app-booked cab", status="heuristic_baseline"),
                reliability=MetricValue(value=None, status="api_required"),
                crowding=MetricValue(value="Private cab", status="heuristic_baseline"),
                warnings=[note],
                integration_hint=f"Set {self.env_key_name.upper()} in environment configuration.",
            )
        ]
