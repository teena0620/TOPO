"""Mumbai multi-modal route generation engine using actual corridor connectivity.

STRICT NON-FABRICATION GUARANTEE:
- Uses ONLY real Mumbai Suburban Railway (WR, CR, HR, HR_BR, TH) and Metro
  (Lines 1, 2A, 3, 7) corridor station orderings and physical interchanges.
- Zero imaginary rail/metro connections.
- Zero random or fabricated fares:
  * Auto-rickshaw, Kaali-Peeli (Non-AC/AC), and BEST (Non-AC/AC) use verified
    MMRTA/BEST tariff rules from the database.
  * Suburban Rail & Metro leg fares remain explicitly `feed_required` (null)
    until UTS / operator fare matrices are ingested.
  * App Cab (Ola/Uber) remains explicitly `api_required` (null).
- Walking time uses transparent 4.8 km/h baseline; road/rail live travel times
  stay `feed_required` / `api_required` unless derived from ingested GTFS `stop_times`.
- Comfort and Reliability scores (1–10) are transparent mode-attribute baselines
  explicitly tagged `heuristic_baseline`.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.corridors import CORRIDOR_META, CORRIDOR_PRIORITY, CORRIDOR_SEQUENCES
from app.core.geo import haversine_km, is_cross_municipal_mumbai_trip, is_south_mumbai_restriction
from app.integrations.schedule_service import ScheduleService
from app.models.entities import FareRule, Location, MMRZone
from app.schemas.api import (
    GeneratedRouteOut,
    LocationResultOut,
    MetricValue,
    RouteGenerateRequest,
    RouteGenerateResponse,
    RouteLegOut,
)
from app.services.fare_engine import calculate_fare
from app.services.location_search import resolve_location

_schedule_service = ScheduleService()

# Transparent heuristic attribute baselines (NOT live telemetry)
MODE_COMFORT_BASELINE: dict[str, float] = {
    "app_cab": 8.8,
    "kaali_peeli": 7.6,
    "metro": 8.2,
    "auto_rickshaw": 5.8,
    "local_train": 5.4,
    "bus": 5.8,
    "walk": 4.2,
}
MODE_RELIABILITY_BASELINE: dict[str, float] = {
    "metro": 8.9,
    "local_train": 7.8,
    "walk": 9.2,
    "kaali_peeli": 6.4,
    "auto_rickshaw": 6.5,
    "app_cab": 6.2,
    "bus": 5.9,
}

WALK_SPEED_KMH = 4.8


@dataclass
class GraphEdge:
    to_slug: str
    corridor: str


def _build_graph(allowed_modes: set[str]) -> dict[str, list[GraphEdge]]:
    adj: dict[str, list[GraphEdge]] = {}
    for corridor, stations in CORRIDOR_SEQUENCES.items():
        if CORRIDOR_META[corridor]["mode"] not in allowed_modes:
            continue
        for i in range(len(stations) - 1):
            a, b = stations[i], stations[i + 1]
            adj.setdefault(a, []).append(GraphEdge(b, corridor))
            adj.setdefault(b, []).append(GraphEdge(a, corridor))
    return adj


def _find_shortest_transit_path(
    start_slug: str,
    end_slug: str,
    allowed_modes: set[str],
) -> list[tuple[str, str]] | None:
    """Dijkstra minimizing transfers, hops, and preferring mainline corridors over branch overlays.

    Returns list of (corridor, station_slug) segments.
    """
    if start_slug == end_slug:
        return None
    adj = _build_graph(allowed_modes)
    if start_slug not in adj or end_slug not in adj:
        return None

    counter = 0
    visited: dict[tuple[str, str | None], tuple[int, int]] = {(start_slug, None): (0, 0)}
    heap: list[tuple[int, int, int, str, str | None, list[tuple[str, str]]]] = [
        (0, 0, counter, start_slug, None, [])
    ]

    while heap:
        cost, prio, _, node, prev_corr, steps = heapq.heappop(heap)
        if node == end_slug:
            return steps
        if cost > 18:
            continue
        if visited.get((node, prev_corr), (9999, 9999)) < (cost, prio):
            continue

        for edge in adj.get(node, []):
            step_cost = 1 if (prev_corr is None or edge.corridor == prev_corr) else 3
            new_cost = cost + step_cost
            new_prio = prio + CORRIDOR_PRIORITY.get(edge.corridor, 2)
            key = (edge.to_slug, edge.corridor)
            if key in visited and visited[key] <= (new_cost, new_prio):
                continue
            visited[key] = (new_cost, new_prio)
            counter += 1
            heapq.heappush(
                heap,
                (new_cost, new_prio, counter, edge.to_slug, edge.corridor, steps + [(edge.corridor, edge.to_slug)]),
            )

    return None


def _lookup_ingested_schedule(
    db: Session,
    operator_code: str,
    from_name: str,
    to_name: str,
    dep_sec: int,
) -> tuple[float | None, float | None, str | None]:
    """Delegates to ScheduleService (single GTFS stop_times query implementation)."""
    h, rem = divmod(dep_sec, 3600)
    after_time = f"{h % 24:02d}:{rem // 60:02d}"
    res = _schedule_service.next_departures(db, operator_code, from_name, to_name, after_time=after_time, limit=1)
    if res.data_status != "derived_from_ingested_feed" or not res.data:
        return None, None, None
    first = res.data[0]
    dep_parts = first["departure_ist"].split(":")
    dep_found = int(dep_parts[0]) * 3600 + int(dep_parts[1]) * 60
    wait_min = round(max(0.0, (dep_found - dep_sec) / 60.0), 1)
    headsign = first.get("headsign")
    note = f"Next ingested {operator_code} departure at {first['departure_ist']} IST" + (
        f" ({headsign})." if headsign else "."
    )
    return float(first["duration_min"]), wait_min, note


def _compress_path_to_legs(
    db: Session,
    dep_sec: int,
    start_node: Location,
    steps: list[tuple[str, str]],
    locs_by_slug: dict[str, Location],
    leg_order_start: int,
) -> list[RouteLegOut]:
    legs: list[RouteLegOut] = []
    if not steps:
        return legs

    grouped: list[tuple[str, list[str]]] = []
    prev_slug = start_node.slug
    for corr, to_slug in steps:
        if grouped and grouped[-1][0] == corr:
            grouped[-1][1].append(to_slug)
        else:
            grouped.append((corr, [prev_slug, to_slug]))
        prev_slug = to_slug

    order = leg_order_start
    for corr, slug_chain in grouped:
        meta = CORRIDOR_META[corr]
        origin = locs_by_slug[slug_chain[0]]
        dest = locs_by_slug[slug_chain[-1]]
        dist = 0.0
        for i in range(len(slug_chain) - 1):
            a = locs_by_slug[slug_chain[i]]
            b = locs_by_slug[slug_chain[i + 1]]
            dist += haversine_km(a.lat, a.lon, b.lat, b.lon)
        dist = round(dist, 2)
        inter = [locs_by_slug[s].name for s in slug_chain[1:-1]]
        poly = [[locs_by_slug[s].lat, locs_by_slug[s].lon] for s in slug_chain]

        sched_dur, sched_wait, sched_note = _lookup_ingested_schedule(
            db, meta["operator"], origin.name, dest.name, dep_sec
        )
        notes = [f"Actual connected corridor: {meta['name']}"]
        if sched_note:
            notes.append(sched_note)

        legs.append(
            RouteLegOut(
                leg_order=order,
                mode=meta["mode"],
                operator_code=meta["operator"],
                corridor_name=meta["name"],
                from_name=origin.name,
                to_name=dest.name,
                stops_count=len(slug_chain) - 1,
                intermediate_stops=inter,
                distance_km=MetricValue(
                    value=dist, unit="km", status="geodesic_estimate",
                    note="Sum of real corridor hub-to-hub geodesic distances.",
                ),
                duration_min=MetricValue(
                    value=sched_dur,
                    unit="min",
                    status="derived_from_ingested_feed" if sched_dur is not None else "feed_required",
                    note=sched_note or "Timetable GTFS/CSV required for scheduled travel time.",
                ),
                waiting_time_min=MetricValue(
                    value=sched_wait,
                    unit="min",
                    status="derived_from_ingested_feed" if sched_wait is not None else "feed_required",
                    note=sched_note or "Frequency/headway requires ingested schedule feed.",
                ),
                fare_inr=MetricValue(
                    value=None, unit="INR", status="feed_required",
                    note="UTS / Metro operator station-pair fare matrix not yet imported.",
                ),
                from_lat=origin.lat,
                from_lon=origin.lon,
                to_lat=dest.lat,
                to_lon=dest.lon,
                polyline=poly,
                notes=notes,
            )
        )
        order += 1
    return legs


def _nearest_hubs(
    lat: float,
    lon: float,
    allowed_modes: set[str],
    locs_by_slug: dict[str, Location],
    top_k: int = 2,
) -> list[tuple[Location, float]]:
    hub_slugs: set[str] = set()
    for corr, seq in CORRIDOR_SEQUENCES.items():
        if CORRIDOR_META[corr]["mode"] in allowed_modes:
            hub_slugs.update(seq)
    ranked = []
    for slug in hub_slugs:
        loc = locs_by_slug.get(slug)
        if not loc:
            continue
        ranked.append((loc, haversine_km(lat, lon, loc.lat, loc.lon)))
    ranked.sort(key=lambda x: x[1])
    return ranked[:top_k]


def _attach_coords(
    leg: RouteLegOut | None,
    from_lat: float,
    from_lon: float,
    to_lat: float,
    to_lon: float,
) -> RouteLegOut | None:
    if leg is None:
        return None
    leg.from_lat = from_lat
    leg.from_lon = from_lon
    leg.to_lat = to_lat
    leg.to_lon = to_lon
    leg.polyline = [[from_lat, from_lon], [to_lat, to_lon]]
    return leg


def _make_access_leg(
    order: int,
    mode: str,
    from_name: str,
    to_name: str,
    dist_km: float,
    from_zone: MMRZone | None,
    to_zone: MMRZone | None,
    is_night: bool,
    crosses_bmc: bool,
    rules: dict[str, FareRule],
) -> tuple[RouteLegOut | None, str | None]:
    """Builds a real first/last-mile connector leg with verified MMRTA/BEST INR fare."""
    if dist_km <= 0.05:
        return None, None

    if mode == "walk":
        dur = round((dist_km / WALK_SPEED_KMH) * 60.0, 1)
        return (
            RouteLegOut(
                leg_order=order,
                mode="walk",
                operator_code="WALK",
                corridor_name="Pedestrian connector",
                from_name=from_name,
                to_name=to_name,
                distance_km=MetricValue(value=round(dist_km, 2), unit="km", status="geodesic_estimate"),
                duration_min=MetricValue(value=dur, unit="min", status="heuristic_baseline", note="At 4.8 km/h baseline."),
                waiting_time_min=MetricValue(value=0, unit="min", status="verified_official"),
                fare_inr=MetricValue(value=0.0, unit="INR", status="verified_official"),
            ),
            None,
        )

    if mode == "auto_rickshaw":
        restricted, notice = is_south_mumbai_restriction(from_zone, to_zone)
        if restricted:
            return None, notice
        rule = rules.get("mmrta_auto")
        if not rule:
            return None, "Auto fare rule unavailable."
        res = calculate_fare(rule, dist_km, is_night=is_night, crosses_bmc_limit=crosses_bmc, origin_zone=from_zone, destination_zone=to_zone)
        return (
            RouteLegOut(
                leg_order=order,
                mode="auto_rickshaw",
                operator_code="MMRTA_AUTO",
                corridor_name="Metered Auto-Rickshaw",
                from_name=from_name,
                to_name=to_name,
                distance_km=MetricValue(value=round(dist_km, 2), unit="km", status="geodesic_estimate"),
                duration_min=MetricValue(value=None, unit="min", status="api_required", note="Live traffic ETA needs routing API."),
                waiting_time_min=MetricValue(value=None, unit="min", status="unavailable"),
                fare_inr=MetricValue(value=res.total_fare_inr, unit="INR", status="geodesic_estimate", note="Verified MMRTA meter rate (straight-line distance)."),
            ),
            None,
        )

    if mode == "kaali_peeli":
        rule = rules.get("mmrta_taxi_non_ac")
        if not rule:
            return None, "Taxi fare rule unavailable."
        res = calculate_fare(rule, dist_km, is_night=is_night, crosses_bmc_limit=crosses_bmc, origin_zone=from_zone, destination_zone=to_zone)
        return (
            RouteLegOut(
                leg_order=order,
                mode="kaali_peeli",
                operator_code="MMRTA_TAXI",
                corridor_name="Kaali-Peeli Non-AC Meter",
                from_name=from_name,
                to_name=to_name,
                distance_km=MetricValue(value=round(dist_km, 2), unit="km", status="geodesic_estimate"),
                duration_min=MetricValue(value=None, unit="min", status="api_required"),
                waiting_time_min=MetricValue(value=None, unit="min", status="unavailable"),
                fare_inr=MetricValue(value=res.total_fare_inr, unit="INR", status="geodesic_estimate", note="Verified MMRTA Non-AC meter rate (straight-line distance)."),
            ),
            None,
        )

    if mode == "bus":
        rule = rules.get("best_non_ac")
        if not rule:
            return None, "BEST rule unavailable."
        res = calculate_fare(rule, dist_km, is_night=is_night, crosses_bmc_limit=crosses_bmc, origin_zone=from_zone, destination_zone=to_zone)
        return (
            RouteLegOut(
                leg_order=order,
                mode="bus",
                operator_code="BEST",
                corridor_name="BEST Bus (Non-AC slab)",
                from_name=from_name,
                to_name=to_name,
                distance_km=MetricValue(value=round(dist_km, 2), unit="km", status="geodesic_estimate"),
                duration_min=MetricValue(value=None, unit="min", status="feed_required", note="Import BEST GTFS for exact bus route & timing."),
                waiting_time_min=MetricValue(value=None, unit="min", status="feed_required"),
                fare_inr=MetricValue(value=res.total_fare_inr, unit="INR", status="geodesic_estimate", note="Verified BEST Non-AC slab (straight-line distance)."),
            ),
            None,
        )

    return None, None


def _assemble_route(
    route_id: str,
    route_type: str,
    title: str,
    legs: list[RouteLegOut],
    warnings: list[str] | None = None,
    force_status: str | None = None,
) -> GeneratedRouteOut:
    modes_used: list[str] = []
    for l in legs:
        if l.mode not in modes_used:
            modes_used.append(l.mode)

    total_dist = round(sum(float(l.distance_km.value) for l in legs if isinstance(l.distance_km.value, (int, float))), 2)
    walk_m = int(round(sum(float(l.distance_km.value) * 1000 for l in legs if l.mode == "walk" and isinstance(l.distance_km.value, (int, float)))))
    transfers = max(0, len(legs) - 1)

    verified_sum = 0.0
    unverified_legs: list[str] = []
    has_any_verified_fare = False
    for l in legs:
        if isinstance(l.fare_inr.value, (int, float)):
            verified_sum += float(l.fare_inr.value)
            has_any_verified_fare = True
        else:
            unverified_legs.append(f"{l.operator_code} ({l.from_name} → {l.to_name})")

    if force_status == "restricted":
        fare_comp = "unavailable"
        fare_metric = MetricValue(value=None, unit="INR", status="restricted_zone", note="Not legally permitted inside South/Central Mumbai.")
    elif not unverified_legs and has_any_verified_fare:
        fare_comp = "complete_verified"
        fare_metric = MetricValue(
            value=round(verified_sum, 2), unit="INR",
            status="geodesic_estimate" if any(l.fare_inr.status == "geodesic_estimate" for l in legs) else "verified_official",
            note="All legs priced from verified MMRTA/BEST tariffs.",
        )
    elif has_any_verified_fare:
        fare_comp = "partial_verified"
        fare_metric = MetricValue(
            value=None, unit="INR", status="feed_required",
            note=f"₹{verified_sum:.2f} verified for road/walk legs; missing matrix for: {', '.join(unverified_legs)}.",
        )
    else:
        fare_comp = "unavailable"
        fare_metric = MetricValue(
            value=None, unit="INR",
            status="api_required" if "app_cab" in modes_used else "feed_required",
            note="Operator fare matrix / partner API required.",
        )

    # Duration only populated when EVERY leg has a duration
    if all(isinstance(l.duration_min.value, (int, float)) for l in legs) and legs:
        dur_sum = round(sum(float(l.duration_min.value) for l in legs), 1)
        all_ingested = all(l.duration_min.status == "derived_from_ingested_feed" for l in legs)
        dur_status = "derived_from_ingested_feed" if all_ingested else "heuristic_baseline"
        dur_metric = MetricValue(value=dur_sum, unit="min", status=dur_status)
    else:
        dur_metric = MetricValue(
            value=None, unit="min",
            status="api_required" if any(m in ("app_cab", "auto_rickshaw", "kaali_peeli") for m in modes_used) else "feed_required",
            note="Full duration requires ingested schedules and/or live traffic API.",
        )

    if all(isinstance(l.waiting_time_min.value, (int, float)) for l in legs) and legs:
        all_wait_ingested = any(l.waiting_time_min.status == "derived_from_ingested_feed" for l in legs)
        wait_status = "derived_from_ingested_feed" if all_wait_ingested else "verified_official"
        wait_metric = MetricValue(value=round(sum(float(l.waiting_time_min.value) for l in legs), 1), unit="min", status=wait_status)
    else:
        wait_metric = MetricValue(value=None, unit="min", status="feed_required", note="Headway/dispatch data not connected.")

    # Transparent baseline comfort & reliability scores (penalize transfers gently)
    if legs:
        avg_comfort = sum(MODE_COMFORT_BASELINE.get(l.mode, 5.5) for l in legs) / len(legs)
        comfort_val = round(max(1.0, min(10.0, avg_comfort - 0.5 * transfers)), 1)
        avg_rel = sum(MODE_RELIABILITY_BASELINE.get(l.mode, 6.0) for l in legs) / len(legs)
        rel_val = round(max(1.0, min(10.0, avg_rel - 0.4 * transfers)), 1)
    else:
        comfort_val, rel_val = 0.0, 0.0

    # Status
    if force_status:
        status = force_status
    elif fare_comp == "complete_verified" and dur_metric.value is not None:
        status = "available"
    elif fare_comp in ("complete_verified", "partial_verified"):
        status = "partial"
    elif "app_cab" in modes_used:
        status = "api_required"
    else:
        status = "feed_required"

    # Normalized balanced score (uses verified partial signals + transfer penalty + baselines)
    fare_signal = verified_sum if fare_comp == "complete_verified" else (verified_sum + 20.0 if has_any_verified_fare else 45.0)
    fare_score = max(1.0, 10.0 - min(9.0, fare_signal / 45.0))
    transfer_score = max(1.0, 10.0 - transfers * 2.0)
    balanced = round(0.30 * comfort_val + 0.30 * rel_val + 0.25 * fare_score + 0.15 * transfer_score, 2)

    data_notes = [
        "Comfort & reliability scores are transparent mode-attribute baselines (1–10), not live crowding/delay readings."
    ]
    if total_dist > 0:
        data_notes.append("Distances use hub-to-hub geodesic (straight-line) sums; actual road/track distance is longer.")

    return GeneratedRouteOut(
        route_id=route_id,
        route_type=route_type,
        title=title,
        modes_used=modes_used,
        availability_status=status,
        estimated_duration_min=dur_metric,
        estimated_fare_inr=fare_metric,
        fare_completeness=fare_comp,
        verified_fare_subtotal_inr=round(verified_sum, 2) if has_any_verified_fare else None,
        unverified_fare_legs=unverified_legs,
        distance_km=MetricValue(value=total_dist, unit="km", status="geodesic_estimate"),
        waiting_time_min=wait_metric,
        walking_distance_m=MetricValue(value=walk_m, unit="m", status="geodesic_estimate"),
        transfers=transfers,
        comfort_score=MetricValue(value=comfort_val, unit="/10", status="heuristic_baseline"),
        reliability_score=MetricValue(value=rel_val, unit="/10", status="heuristic_baseline"),
        balanced_score=balanced,
        legs=legs,
        warnings=warnings or [],
        data_notes=data_notes,
    )


def _rank_routes(routes: list[GeneratedRouteOut], preference: str) -> list[GeneratedRouteOut]:
    if preference == "fastest":
        return sorted(
            routes,
            key=lambda r: (
                r.availability_status == "restricted",
                r.estimated_duration_min.value is None,
                float(r.estimated_duration_min.value) if isinstance(r.estimated_duration_min.value, (int, float)) else float("inf"),
                -(float(r.reliability_score.value) if isinstance(r.reliability_score.value, (int, float)) else 0),
                r.transfers,
            ),
        )
    if preference == "cheapest":
        return sorted(
            routes,
            key=lambda r: (
                r.availability_status == "restricted",
                r.fare_completeness != "complete_verified",
                float(r.estimated_fare_inr.value) if isinstance(r.estimated_fare_inr.value, (int, float)) else float("inf"),
                r.verified_fare_subtotal_inr is None,
                r.verified_fare_subtotal_inr if r.verified_fare_subtotal_inr is not None else float("inf"),
            ),
        )
    if preference == "most_comfortable":
        return sorted(
            routes,
            key=lambda r: (
                r.availability_status == "restricted",
                -(float(r.comfort_score.value) if isinstance(r.comfort_score.value, (int, float)) else 0),
                r.transfers,
            ),
        )
    if preference == "most_reliable":
        return sorted(
            routes,
            key=lambda r: (
                r.availability_status == "restricted",
                -(float(r.reliability_score.value) if isinstance(r.reliability_score.value, (int, float)) else 0),
                r.transfers,
            ),
        )
    return sorted(
        routes,
        key=lambda r: (
            r.availability_status == "restricted",
            -(r.balanced_score or 0.0),
        ),
    )


def generate_routes(db: Session, req: RouteGenerateRequest) -> RouteGenerateResponse:
    origin_res = resolve_location(db, req.origin)
    dest_res = resolve_location(db, req.destination)
    if not origin_res:
        raise ValueError(f"Could not find Mumbai location matching '{req.origin}'.")
    if not dest_res:
        raise ValueError(f"Could not find Mumbai location matching '{req.destination}'.")
    if origin_res.slug == dest_res.slug:
        raise ValueError("Origin and destination resolve to the same Mumbai location.")

    zones_by_code = {z.code: z for z in db.query(MMRZone).all()}
    zones_by_id = {z.id: z for z in zones_by_code.values()}
    origin_zone = zones_by_code.get(origin_res.zone_code) if origin_res.zone_code else None
    dest_zone = zones_by_code.get(dest_res.zone_code) if dest_res.zone_code else None

    locs_by_slug = {l.slug: l for l in db.query(Location).all()}
    rules = {r.rule_key: r for r in db.query(FareRule).all()}

    try:
        t_parts = (req.departure_time or "09:00").split(":")
        dep_hour = int(t_parts[0])
        dep_min = int(t_parts[1]) if len(t_parts) > 1 else 0
    except ValueError:
        dep_hour, dep_min = 9, 0
    dep_sec = dep_hour * 3600 + dep_min * 60
    is_night = 0 <= dep_hour < 5
    crosses_bmc = is_cross_municipal_mumbai_trip(origin_zone, dest_zone)
    auto_restricted, restriction_notice = is_south_mumbai_restriction(origin_zone, dest_zone)

    direct_dist = haversine_km(origin_res.lat, origin_res.lon, dest_res.lat, dest_res.lon)
    routes: list[GeneratedRouteOut] = []
    seen_signatures: set[str] = set()

    def add_route(route: GeneratedRouteOut) -> None:
        sig = f"{route.route_type}:" + "|".join(f"{l.operator_code}:{l.from_name}>{l.to_name}" for l in route.legs)
        if sig in seen_signatures:
            return
        seen_signatures.add(sig)
        routes.append(route)

    # 1. Direct Road / Single-Mode Options
    # 1a. Auto-Rickshaw
    if auto_restricted:
        add_route(
            _assemble_route(
                route_id="direct_auto_restricted",
                route_type="auto_or_taxi",
                title="Auto-Rickshaw (Restricted in Island City)",
                legs=[
                    RouteLegOut(
                        leg_order=1,
                        mode="auto_rickshaw",
                        operator_code="MMRTA_AUTO",
                        corridor_name="Auto-Rickshaw",
                        from_name=origin_res.name,
                        to_name=dest_res.name,
                        distance_km=MetricValue(value=direct_dist, unit="km", status="geodesic_estimate"),
                        duration_min=MetricValue(value=None, unit="min", status="restricted_zone"),
                        waiting_time_min=MetricValue(value=None, unit="min", status="restricted_zone"),
                        fare_inr=MetricValue(value=None, unit="INR", status="restricted_zone"),
                        from_lat=origin_res.lat,
                        from_lon=origin_res.lon,
                        to_lat=dest_res.lat,
                        to_lon=dest_res.lon,
                        polyline=[[origin_res.lat, origin_res.lon], [dest_res.lat, dest_res.lon]],
                    )
                ],
                warnings=[restriction_notice or "Auto-rickshaws prohibited in South/Central Mumbai."],
                force_status="restricted",
            )
        )
    else:
        auto_leg, warn = _make_access_leg(
            1, "auto_rickshaw", origin_res.name, dest_res.name, direct_dist,
            origin_zone, dest_zone, is_night, crosses_bmc, rules,
        )
        if auto_leg:
            _attach_coords(auto_leg, origin_res.lat, origin_res.lon, dest_res.lat, dest_res.lon)
            add_route(_assemble_route("direct_auto", "auto_or_taxi", "Auto-Rickshaw Direct", [auto_leg], [warn] if warn else []))

    # 1b. Kaali-Peeli Taxi (Non-AC & AC)
    for rule_key, label in (("mmrta_taxi_non_ac", "Kaali-Peeli Taxi (Non-AC)"), ("mmrta_taxi_ac", "Kaali-Peeli Taxi (AC)")):
        rule = rules.get(rule_key)
        if rule:
            res = calculate_fare(rule, direct_dist, is_night=is_night, crosses_bmc_limit=crosses_bmc, origin_zone=origin_zone, destination_zone=dest_zone)
            add_route(
                _assemble_route(
                    route_id=f"direct_{rule_key}",
                    route_type="auto_or_taxi",
                    title=label,
                    legs=[
                        RouteLegOut(
                            leg_order=1,
                            mode="kaali_peeli",
                            operator_code="MMRTA_TAXI",
                            corridor_name=label,
                            from_name=origin_res.name,
                            to_name=dest_res.name,
                            distance_km=MetricValue(value=direct_dist, unit="km", status="geodesic_estimate"),
                            duration_min=MetricValue(value=None, unit="min", status="api_required", note="Live traffic ETA requires routing API."),
                            waiting_time_min=MetricValue(value=None, unit="min", status="unavailable"),
                            fare_inr=MetricValue(value=res.total_fare_inr, unit="INR", status="geodesic_estimate", note="Verified MMRTA meter rate (straight-line distance)."),
                            from_lat=origin_res.lat,
                            from_lon=origin_res.lon,
                            to_lat=dest_res.lat,
                            to_lon=dest_res.lon,
                            polyline=[[origin_res.lat, origin_res.lon], [dest_res.lat, dest_res.lon]],
                        )
                    ],
                )
            )

    # 1c. App Cab (Ola / Uber — strict api_required)
    add_route(
        _assemble_route(
            route_id="direct_cab",
            route_type="cab",
            title="App Cab (Ola / Uber)",
            legs=[
                RouteLegOut(
                    leg_order=1,
                    mode="app_cab",
                    operator_code="OLA/UBER",
                    corridor_name="App-based taxi",
                    from_name=origin_res.name,
                    to_name=dest_res.name,
                    distance_km=MetricValue(value=direct_dist, unit="km", status="geodesic_estimate"),
                    duration_min=MetricValue(value=None, unit="min", status="api_required"),
                    waiting_time_min=MetricValue(value=None, unit="min", status="api_required"),
                    fare_inr=MetricValue(value=None, unit="INR", status="api_required", note="Dynamic surge fares require licensed Ola/Uber API credentials."),
                    from_lat=origin_res.lat,
                    from_lon=origin_res.lon,
                    to_lat=dest_res.lat,
                    to_lon=dest_res.lon,
                    polyline=[[origin_res.lat, origin_res.lon], [dest_res.lat, dest_res.lon]],
                )
            ],
            warnings=["No fabricated cab surge fares — configure OLA_API_KEY or UBER_SERVER_TOKEN."],
        )
    )

    # 1d. BEST Bus Only
    for rule_key, label in (("best_non_ac", "Bus Only — BEST Non-AC"), ("best_ac", "Bus Only — BEST AC")):
        rule = rules.get(rule_key)
        if rule:
            res = calculate_fare(rule, direct_dist, is_night=is_night, crosses_bmc_limit=crosses_bmc, origin_zone=origin_zone, destination_zone=dest_zone)
            add_route(
                _assemble_route(
                    route_id=f"direct_{rule_key}",
                    route_type="bus_only",
                    title=label,
                    legs=[
                        RouteLegOut(
                            leg_order=1,
                            mode="bus",
                            operator_code="BEST",
                            corridor_name=label,
                            from_name=origin_res.name,
                            to_name=dest_res.name,
                            distance_km=MetricValue(value=direct_dist, unit="km", status="geodesic_estimate"),
                            duration_min=MetricValue(value=None, unit="min", status="feed_required", note="Import BEST GTFS zip for real route stops & schedule."),
                            waiting_time_min=MetricValue(value=None, unit="min", status="feed_required"),
                            fare_inr=MetricValue(value=res.total_fare_inr, unit="INR", status="geodesic_estimate", note="Verified BEST distance-slab tariff (straight-line distance)."),
                            from_lat=origin_res.lat,
                            from_lon=origin_res.lon,
                            to_lat=dest_res.lat,
                            to_lon=dest_res.lon,
                            polyline=[[origin_res.lat, origin_res.lon], [dest_res.lat, dest_res.lon]],
                        )
                    ],
                )
            )

    # 1e. Walking Only (feasible <= 5.5 km)
    if direct_dist <= 5.5:
        w_leg, _ = _make_access_leg(1, "walk", origin_res.name, dest_res.name, direct_dist, origin_zone, dest_zone, is_night, crosses_bmc, rules)
        if w_leg:
            _attach_coords(w_leg, origin_res.lat, origin_res.lon, dest_res.lat, dest_res.lon)
            add_route(_assemble_route("direct_walk", "walk_only", "Walking Only", [w_leg]))

    # 2. Real Graph Transit & Multi-Modal Combinations
    def try_combo(
        route_id: str,
        route_type: str,
        title: str,
        allowed_modes: set[str],
        require_modes: set[str],
        access_mode: str | None = None,
        egress_mode: str | None = None,
    ) -> None:
        o_hubs = _nearest_hubs(origin_res.lat, origin_res.lon, allowed_modes, locs_by_slug, top_k=2)
        d_hubs = _nearest_hubs(dest_res.lat, dest_res.lon, allowed_modes, locs_by_slug, top_k=2)

        for o_hub, o_dist in o_hubs:
            for d_hub, d_dist in d_hubs:
                if o_hub.slug == d_hub.slug:
                    continue
                # If user wants pure transit without access/egress, hub must match closely (<= 0.6 km)
                if access_mode is None and o_dist > 0.6:
                    continue
                if egress_mode is None and d_dist > 0.6:
                    continue
                # Don't suggest nonsensical 15 km auto ride just to reach a hub if trip is short
                if o_dist > max(8.0, direct_dist * 0.75) or d_dist > max(8.0, direct_dist * 0.75):
                    continue

                steps = _find_shortest_transit_path(o_hub.slug, d_hub.slug, allowed_modes)
                if not steps:
                    continue
                core_legs = _compress_path_to_legs(db, dep_sec, o_hub, steps, locs_by_slug, 2 if access_mode and o_dist > 0.05 else 1)
                core_modes = {l.mode for l in core_legs}
                if not require_modes.issubset(core_modes):
                    continue

                full_legs: list[RouteLegOut] = []
                warns: list[str] = []
                o_hub_zone = zones_by_id.get(o_hub.zone_id) if o_hub.zone_id else None
                d_hub_zone = zones_by_id.get(d_hub.zone_id) if d_hub.zone_id else None

                if access_mode and o_dist > 0.05:
                    a_mode = access_mode
                    if a_mode == "auto_rickshaw" and is_south_mumbai_restriction(origin_zone, o_hub_zone)[0]:
                        a_mode = "kaali_peeli"
                        warns.append("First-mile auto switched to Kaali-Peeli taxi due to South/Central Mumbai permit rule.")
                    leg, w = _make_access_leg(
                        1, a_mode, origin_res.name, o_hub.name, o_dist,
                        origin_zone, o_hub_zone, is_night, is_cross_municipal_mumbai_trip(origin_zone, o_hub_zone), rules,
                    )
                    if not leg:
                        continue
                    _attach_coords(leg, origin_res.lat, origin_res.lon, o_hub.lat, o_hub.lon)
                    if w:
                        warns.append(w)
                    full_legs.append(leg)

                # Re-number core legs cleanly
                for idx, l in enumerate(core_legs, start=len(full_legs) + 1):
                    l.leg_order = idx
                    full_legs.append(l)

                if egress_mode and d_dist > 0.05:
                    e_mode = egress_mode
                    if e_mode == "auto_rickshaw" and is_south_mumbai_restriction(d_hub_zone, dest_zone)[0]:
                        e_mode = "kaali_peeli"
                        warns.append("Last-mile auto switched to Kaali-Peeli taxi due to South/Central Mumbai permit rule.")
                    leg, w = _make_access_leg(
                        len(full_legs) + 1, e_mode, d_hub.name, dest_res.name, d_dist,
                        d_hub_zone, dest_zone, is_night, is_cross_municipal_mumbai_trip(d_hub_zone, dest_zone), rules,
                    )
                    if not leg:
                        continue
                    _attach_coords(leg, d_hub.lat, d_hub.lon, dest_res.lat, dest_res.lon)
                    if w:
                        warns.append(w)
                    full_legs.append(leg)

                add_route(_assemble_route(route_id, route_type, title, full_legs, warns))
                return  # Keep cleanest valid match per combination blueprint

    # Pure corridor routes
    try_combo("rail_only", "local_train_only", "Local Train Only", {"local_train"}, {"local_train"})
    try_combo("metro_only", "metro_only", "Metro Only", {"metro"}, {"metro"})
    try_combo("train_metro", "train_plus_metro", "Train + Metro", {"local_train", "metro"}, {"local_train", "metro"})

    # Multi-modal combinations with first/last mile connectors
    try_combo("train_auto", "train_plus_auto", "Local Train + Auto / Taxi", {"local_train"}, {"local_train"}, "auto_rickshaw", "auto_rickshaw")
    try_combo("bus_train", "bus_plus_train", "BEST Bus + Local Train", {"local_train"}, {"local_train"}, "bus", "bus")
    try_combo("metro_walk", "metro_plus_walk", "Metro + Walking", {"metro"}, {"metro"}, "walk", "walk")
    try_combo("metro_auto", "metro_plus_auto", "Metro + Auto / Taxi", {"metro"}, {"metro"}, "auto_rickshaw", "auto_rickshaw")
    try_combo("train_walk", "train_plus_walk", "Local Train + Walking", {"local_train"}, {"local_train"}, "walk", "walk")
    try_combo("train_metro_auto", "train_plus_metro_plus_auto", "Train + Metro + Auto / Taxi", {"local_train", "metro"}, {"local_train", "metro"}, "auto_rickshaw", "auto_rickshaw")
    try_combo("bus_train_metro", "bus_plus_train_plus_metro", "BEST Bus + Train + Metro", {"local_train", "metro"}, {"local_train", "metro"}, "bus", "walk")

    ranked = _rank_routes(routes, req.preference)[: req.max_routes]

    return RouteGenerateResponse(
        origin=origin_res,
        destination=dest_res,
        departure_time_ist=req.departure_time,
        is_night_tariff=is_night,
        crosses_bmc_limit=crosses_bmc,
        auto_rickshaw_restricted=auto_restricted,
        restriction_notice=restriction_notice,
        preference=req.preference,
        total_routes_generated=len(ranked),
        data_integrity_notice=(
            "Routes use only real Mumbai corridor connectivity and verified MMRTA/BEST INR tariffs. "
            "No imaginary rail/metro connections, random fares, or fake live traffic ETAs are produced."
        ),
        routes=ranked,
        generated_at=datetime.now(timezone.utc),
    )
