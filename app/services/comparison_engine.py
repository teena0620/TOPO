"""Multi-modal journey comparison orchestrator for TOPO."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.geo import (
    haversine_km,
    is_cross_municipal_mumbai_trip,
    is_south_mumbai_restriction,
    nearest_zone,
)
from app.models.entities import MMRZone
from app.providers.base import JourneyContext
from app.providers.registry import ProviderRegistry
from app.schemas.api import (
    CompareRequest,
    CompareResponse,
    MetricValue,
    MMRZoneOut,
    ModeComparisonOption,
)


def _zone_out(zone: MMRZone | None) -> MMRZoneOut | None:
    if not zone:
        return None
    return MMRZoneOut(
        code=zone.code,
        name=zone.name,
        region_group=zone.region_group,
        district=zone.district,
        municipal_body=zone.municipal_body,
        center_lat=zone.center_lat,
        center_lon=zone.center_lon,
        auto_rickshaw_allowed=zone.auto_rickshaw_allowed,
        primary_agencies=zone.primary_agencies,
        notes=zone.notes,
    )


async def run_comparison(
    db: Session,
    registry: ProviderRegistry,
    req: CompareRequest,
) -> CompareResponse:
    all_zones = db.query(MMRZone).all()
    zones_by_code = {z.code: z for z in all_zones}

    origin_zone = zones_by_code.get(req.origin_zone_code) if req.origin_zone_code else None
    dest_zone = zones_by_code.get(req.destination_zone_code) if req.destination_zone_code else None

    if origin_zone is None and req.origin_lat is not None and req.origin_lon is not None:
        origin_zone = nearest_zone(req.origin_lat, req.origin_lon, all_zones)
    if dest_zone is None and req.destination_lat is not None and req.destination_lon is not None:
        dest_zone = nearest_zone(req.destination_lat, req.destination_lon, all_zones)

    # Determine distance honestly
    distance_km: float | None = None
    distance_basis = "unavailable"
    if req.distance_km_override is not None:
        distance_km = round(req.distance_km_override, 3)
        distance_basis = "user_supplied_route_distance"
    elif (
        req.origin_lat is not None
        and req.origin_lon is not None
        and req.destination_lat is not None
        and req.destination_lon is not None
    ):
        distance_km = haversine_km(
            req.origin_lat, req.origin_lon, req.destination_lat, req.destination_lon
        )
        distance_basis = "geodesic_straight_line"
    elif origin_zone and dest_zone:
        if origin_zone.code == dest_zone.code:
            distance_km = None
            distance_basis = "unavailable"
        else:
            distance_km = haversine_km(
                origin_zone.center_lat,
                origin_zone.center_lon,
                dest_zone.center_lat,
                dest_zone.center_lon,
            )
            distance_basis = "geodesic_straight_line"

    is_night = 0 <= req.departure_hour_ist < 5
    crosses_bmc = is_cross_municipal_mumbai_trip(origin_zone, dest_zone)
    auto_restricted, restriction_notice = is_south_mumbai_restriction(origin_zone, dest_zone)

    ctx = JourneyContext(
        db=db,
        origin_zone=origin_zone,
        destination_zone=dest_zone,
        distance_km=distance_km,
        distance_basis=distance_basis,
        is_night=is_night,
        crosses_bmc_limit=crosses_bmc,
        auto_restricted=auto_restricted,
        auto_restriction_notice=restriction_notice,
    )

    filter_set = {m.lower() for m in req.modes} if req.modes else None
    options: list[ModeComparisonOption] = []

    for adapter in registry.all():
        if filter_set and (
            adapter.provider_code.lower() not in filter_set
            and adapter.mode.lower() not in filter_set
        ):
            continue
        evaluated = await adapter.evaluate(ctx)
        options.extend(evaluated)

    # Honest mixed-mode blueprint card (never fabricates combined travel times or fares)
    if not filter_set or "mixed_mode" in filter_set:
        first_last_mile = (
            "Kaali-Peeli Taxi / BEST / Walk (Auto restricted in South/Central Mumbai)"
            if auto_restricted
            else "Auto-Rickshaw / BEST / Walk"
        )
        options.append(
            ModeComparisonOption(
                provider_code="MIXED_MODE",
                provider_name="Mixed-Mode Journey Blueprint",
                mode="mixed_mode",
                service_variant="First/Last-Mile + Rail/Metro Spine",
                availability_status="mixed_mode_blueprint",
                travel_time_min=MetricValue(
                    value=None, unit="min", status="feed_required",
                    note="End-to-end mixed-mode ETA unlocks after importing rail/metro/bus GTFS feeds & routing API.",
                ),
                total_fare_inr=MetricValue(
                    value=None, unit="INR", status="feed_required",
                    note="Sum of verified leg fares computed once rail/metro/bus fare matrices are loaded.",
                ),
                distance_km=MetricValue(
                    value=distance_km, unit="km",
                    status="geodesic_estimate" if distance_basis == "geodesic_straight_line" else ("verified_official" if distance_km else "unavailable"),
                ),
                waiting_time_min=MetricValue(value=None, unit="min", status="feed_required"),
                walking_distance_m=MetricValue(value=None, unit="m", status="feed_required"),
                transfers=MetricValue(
                    value=None, unit="transfers", status="feed_required",
                    note="Recommended interchange hubs: Dadar (WR↔CR), Ghatkopar (CR↔L1), Andheri (WR↔L1), DN Nagar (L1↔L2A), Gundavali (L1↔L7), Thane (CR↔TH).",
                ),
                comfort=MetricValue(value="Balances speed & cost", status="heuristic_baseline"),
                reliability=MetricValue(value=None, status="api_required"),
                crowding=MetricValue(value=None, status="unavailable"),
                warnings=[
                    f"Suggested first/last-mile mode for this O–D pair: {first_last_mile}.",
                    "Import verified GTFS + rail station matrices to unlock exact leg-by-leg RAPTOR journeys.",
                ],
                integration_hint="Phase 2/3 RAPTOR engine plugs directly into ingested stops, interchanges, and stop_times.",
            )
        )

    options = _sort_options(options, req.sort_by)

    return CompareResponse(
        origin_zone=_zone_out(origin_zone),
        destination_zone=_zone_out(dest_zone),
        distance_basis=distance_basis,
        distance_km_used=distance_km,
        is_night_tariff=is_night,
        crosses_bmc_limit=crosses_bmc,
        auto_rickshaw_restricted=auto_restricted,
        restriction_notice=restriction_notice,
        data_integrity_notice=(
            "TOPO strict integrity mode: Only verified MMRTA/BEST regulatory rules and user-supplied or ingested feed values are computed. "
            "Train/bus/metro timetables, Ola/Uber prices, crowding, and live traffic ETAs are never fabricated."
        ),
        options=options,
        generated_at=datetime.now(timezone.utc),
    )


def _sort_options(
    options: list[ModeComparisonOption], sort_by: str
) -> list[ModeComparisonOption]:
    if sort_by == "fare":
        return sorted(
            options,
            key=lambda o: (
                o.total_fare_inr.value is None,
                float(o.total_fare_inr.value) if isinstance(o.total_fare_inr.value, (int, float)) else float("inf"),
            ),
        )
    if sort_by == "travel_time":
        return sorted(
            options,
            key=lambda o: (
                o.travel_time_min.value is None,
                float(o.travel_time_min.value) if isinstance(o.travel_time_min.value, (int, float)) else float("inf"),
            ),
        )
    if sort_by == "distance":
        return sorted(
            options,
            key=lambda o: (
                o.distance_km.value is None,
                float(o.distance_km.value) if isinstance(o.distance_km.value, (int, float)) else float("inf"),
            ),
        )
    return options
