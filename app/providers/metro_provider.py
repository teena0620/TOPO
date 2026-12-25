"""Mumbai Metro provider adapter with dynamic operational status awareness."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.entities import TransitAgency, TransitLine
from app.providers.base import JourneyContext, ProviderHealth, TransitProviderAdapter
from app.schemas.api import MetricValue, ModeComparisonOption, ProvenanceInfo


class MumbaiMetroAdapter(TransitProviderAdapter):
    provider_code = "MMMOCL"
    provider_name = "Mumbai Metro (MMMOCL / MMRDA / MMRC)"
    mode = "metro"
    integration_type = "dynamic_status"

    def health(self, db: Session) -> ProviderHealth:
        agency = db.query(TransitAgency).filter_by(code=self.provider_code).first()
        lines = db.query(TransitLine).filter_by(agency_id=agency.id).all() if agency else []
        missing = [
            "Import official Metro station coordinates, timetables, and fare matrices to enable full routing & INR comparisons."
        ]
        return ProviderHealth(runtime_ready=len(lines) > 0, missing_requirements=missing)

    async def evaluate(self, ctx: JourneyContext) -> list[ModeComparisonOption]:
        lines = ctx.db.query(TransitLine).filter_by(corridor_type="metro").all()
        op_lines = [l.line_code for l in lines if l.operational_status == "fully_operational"]
        partial_lines = [l.line_code for l in lines if l.operational_status == "partially_operational"]
        return [
            ModeComparisonOption(
                provider_code=self.provider_code,
                provider_name=self.provider_name,
                mode="metro",
                service_variant=f"{len(op_lines)} operational, {len(partial_lines)} phased (registry)",
                availability_status="feed_required",
                travel_time_min=MetricValue(
                    value=None, unit="min", status="feed_required",
                    note="Metro schedules not fabricated; import official station/timetable feed.",
                ),
                total_fare_inr=MetricValue(
                    value=None, unit="INR", status="feed_required",
                    note="Metro station-pair fare matrices vary by operator (Line 1, 2A/7, 3) and must be ingested.",
                ),
                distance_km=MetricValue(
                    value=ctx.distance_km, unit="km",
                    status="geodesic_estimate" if ctx.distance_basis == "geodesic_straight_line" else ("verified_official" if ctx.distance_km else "unavailable"),
                ),
                waiting_time_min=MetricValue(value=None, unit="min", status="feed_required"),
                walking_distance_m=MetricValue(value=None, unit="m", status="feed_required"),
                transfers=MetricValue(value=None, status="feed_required"),
                comfort=MetricValue(value="Air-conditioned rapid transit", status="heuristic_baseline"),
                reliability=MetricValue(value=None, status="api_required"),
                crowding=MetricValue(value=None, status="unavailable"),
                warnings=[
                    f"Registry tracks fully operational: {', '.join(op_lines) or 'none'}; partially operational: {', '.join(partial_lines) or 'none'}.",
                    "Run POST /api/v1/metro/verify to dynamically check official status portals before relying on phased lines.",
                ],
                integration_hint="Use /api/v1/metro/status & /api/v1/metro/verify for dynamic line status tracking.",
                provenance=ProvenanceInfo(
                    source_name="MMRDA / MMMOCL Dynamic Status Registry",
                    verification_status="pending_verification",
                    source_url="https://www.mmmocl.co.in",
                ),
            )
        ]
