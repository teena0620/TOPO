"""Regulated MMRTA Auto-Rickshaw and Kaali-Peeli Taxi provider adapters."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.entities import FareRule
from app.providers.base import JourneyContext, ProviderHealth, TransitProviderAdapter
from app.schemas.api import MetricValue, ModeComparisonOption, ProvenanceInfo
from app.services.fare_engine import calculate_fare


class MMRTAStreetHailAdapter(TransitProviderAdapter):
    def __init__(
        self,
        provider_code: str,
        provider_name: str,
        mode: str,
        variants: list[tuple[str, str, str]],
        is_auto: bool = False,
    ) -> None:
        self.provider_code = provider_code
        self.provider_name = provider_name
        self.mode = mode
        self.integration_type = "regulated_rule"
        self.variants = variants  # list of (rule_key, label, comfort_label)
        self.is_auto = is_auto

    def health(self, db: Session) -> ProviderHealth:
        missing = []
        for rule_key, _, _ in self.variants:
            if not db.query(FareRule).filter_by(rule_key=rule_key).first():
                missing.append(f"Fare rule '{rule_key}' missing")
        return ProviderHealth(runtime_ready=len(missing) == 0, missing_requirements=missing)

    async def evaluate(self, ctx: JourneyContext) -> list[ModeComparisonOption]:
        results: list[ModeComparisonOption] = []
        for rule_key, label, comfort_label in self.variants:
            rule = ctx.db.query(FareRule).filter_by(rule_key=rule_key).first()
            if not rule:
                continue

            warnings: list[str] = []
            if ctx.distance_basis == "geodesic_straight_line":
                warnings.append(
                    "Fare uses straight-line (geodesic) distance as a lower bound because no live road routing API is configured. Enter actual route km for exact meter estimate."
                )

            if self.is_auto and ctx.auto_restricted:
                warnings.append(ctx.auto_restriction_notice or "Auto-rickshaws restricted in South/Central Mumbai.")
                results.append(
                    ModeComparisonOption(
                        provider_code=self.provider_code,
                        provider_name=self.provider_name,
                        mode=self.mode,
                        service_variant=label,
                        availability_status="restricted",
                        travel_time_min=MetricValue(
                            value=None, unit="min", status="restricted_zone",
                            note="Permits prohibited south of Bandra/Mahim and Sion boundary.",
                        ),
                        total_fare_inr=MetricValue(
                            value=None, unit="INR", status="restricted_zone",
                            note="Direct trip not legally permitted inside Island City.",
                        ),
                        distance_km=MetricValue(
                            value=ctx.distance_km, unit="km",
                            status="geodesic_estimate" if ctx.distance_basis == "geodesic_straight_line" else "verified_official",
                        ),
                        waiting_time_min=MetricValue(value=None, unit="min", status="restricted_zone"),
                        walking_distance_m=MetricValue(value=None, unit="m", status="unavailable"),
                        transfers=MetricValue(value=None, status="restricted_zone"),
                        comfort=MetricValue(value=comfort_label, status="heuristic_baseline"),
                        reliability=MetricValue(value=None, status="api_required", note="Live traffic & dispatch data not connected."),
                        crowding=MetricValue(value="Private / Up to 3 pax", status="heuristic_baseline"),
                        warnings=warnings,
                        integration_hint="Consider Kaali-Peeli taxi, BEST bus, Metro Line 3, or Suburban Rail inside South/Central Mumbai.",
                        provenance=ProvenanceInfo(
                            source_name=rule.source_name,
                            verification_status=rule.verification_status,
                            source_url=rule.source_url,
                            effective_from=rule.effective_from,
                        ),
                    )
                )
                continue

            if ctx.distance_km is None:
                results.append(
                    ModeComparisonOption(
                        provider_code=self.provider_code,
                        provider_name=self.provider_name,
                        mode=self.mode,
                        service_variant=label,
                        availability_status="partial",
                        travel_time_min=MetricValue(value=None, unit="min", status="api_required"),
                        total_fare_inr=MetricValue(value=None, unit="INR", status="unavailable", note="Provide origin/destination or distance_km."),
                        distance_km=MetricValue(value=None, unit="km", status="unavailable"),
                        waiting_time_min=MetricValue(value=None, unit="min", status="api_required"),
                        walking_distance_m=MetricValue(value=None, unit="m", status="unavailable"),
                        transfers=MetricValue(value=0, unit="transfers", status="heuristic_baseline"),
                        comfort=MetricValue(value=comfort_label, status="heuristic_baseline"),
                        reliability=MetricValue(value=None, status="api_required"),
                        crowding=MetricValue(value="Private vehicle", status="heuristic_baseline"),
                        warnings=warnings,
                    )
                )
                continue

            fare_res = calculate_fare(
                rule=rule,
                distance_km=ctx.distance_km,
                is_night=ctx.is_night,
                crosses_bmc_limit=ctx.crosses_bmc_limit,
                origin_zone=ctx.origin_zone,
                destination_zone=ctx.destination_zone,
            )
            warnings.extend(fare_res.warnings)

            dist_status = (
                "verified_official"
                if ctx.distance_basis == "user_supplied_route_distance"
                else "geodesic_estimate"
            )
            fare_status = (
                "verified_notification"
                if ctx.distance_basis == "user_supplied_route_distance"
                else "geodesic_estimate"
            )

            results.append(
                ModeComparisonOption(
                    provider_code=self.provider_code,
                    provider_name=self.provider_name,
                    mode=self.mode,
                    service_variant=label,
                    availability_status="available" if ctx.distance_basis == "user_supplied_route_distance" else "partial",
                    travel_time_min=MetricValue(
                        value=None, unit="min", status="api_required",
                        note="Live road ETA requires ROUTING_API_KEY (Mappls / Google Routes / TomTom).",
                    ),
                    total_fare_inr=MetricValue(
                        value=fare_res.total_fare_inr,
                        unit="INR",
                        status=fare_status,
                        note="Regulated MMRTA meter rate (excludes tolls & signal waiting charges).",
                    ),
                    distance_km=MetricValue(
                        value=ctx.distance_km, unit="km", status=dist_status,
                        note="User-supplied route distance." if ctx.distance_basis == "user_supplied_route_distance" else "Straight-line distance (road distance is longer).",
                    ),
                    waiting_time_min=MetricValue(
                        value=None, unit="min", status="unavailable",
                        note="Street-hail availability depends on real-time demand/location.",
                    ),
                    walking_distance_m=MetricValue(value=0, unit="m", status="heuristic_baseline", note="Door-to-door service."),
                    transfers=MetricValue(value=0, unit="transfers", status="heuristic_baseline"),
                    comfort=MetricValue(value=comfort_label, status="heuristic_baseline"),
                    reliability=MetricValue(
                        value=None, unit="score", status="api_required",
                        note="Requires live traffic & monsoon disruption feed.",
                    ),
                    crowding=MetricValue(
                        value="Private (no shared crowding)" if self.is_auto else "Private cab",
                        status="heuristic_baseline",
                    ),
                    warnings=warnings,
                    integration_hint="Configure ROUTING_API_PROVIDER + ROUTING_API_KEY for live road distance and traffic-adjusted ETA.",
                    provenance=fare_res.provenance,
                )
            )
        return results
