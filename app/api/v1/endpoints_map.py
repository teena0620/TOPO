"""Interactive MMR Transportation Map GeoJSON / layers endpoint.

Serves verified corridor geometry, railway & operational metro stations,
interchange hubs, and REAL ingested bus stops/routes (empty until GTFS uploaded).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.corridors import CORRIDOR_COLORS, CORRIDOR_META, CORRIDOR_SEQUENCES, CORRIDOR_TO_LINE_CODE
from app.core.database import get_db
from app.models.entities import Location, Stop, StopTime, TransitAgency, TransitLine, TransitTrip

router = APIRouter(prefix="/map", tags=["map"])


@router.get("/layers")
def get_mmr_map_layers(db: Session = Depends(get_db)) -> dict:
    locs_by_slug = {l.slug: l for l in db.query(Location).all()}
    lines_by_code = {l.line_code: l for l in db.query(TransitLine).all()}

    # 1. Corridor polylines (real sequences only)
    corridors: list[dict] = []
    station_corridors: dict[str, set[str]] = {}
    for corr_key, slug_seq in CORRIDOR_SEQUENCES.items():
        coords: list[list[float]] = []
        station_names: list[str] = []
        for slug in slug_seq:
            loc = locs_by_slug.get(slug)
            if not loc:
                continue
            coords.append([loc.lat, loc.lon])
            station_names.append(loc.name)
            station_corridors.setdefault(slug, set()).add(corr_key)

        if len(coords) < 2:
            continue

        line_obj = lines_by_code.get(CORRIDOR_TO_LINE_CODE.get(corr_key, ""))
        meta = CORRIDOR_META[corr_key]
        corridors.append(
            {
                "corridor_key": corr_key,
                "name": meta["name"],
                "mode": meta["mode"],
                "operator_code": meta["operator"],
                "color": CORRIDOR_COLORS.get(corr_key, "#17213B"),
                "operational_status": line_obj.operational_status if line_obj else "fully_operational",
                "verification_status": line_obj.verification_status if line_obj else "pending_verification",
                "coordinates": coords,
                "stations": station_names,
            }
        )

    # 2. Stations & Interchanges
    stations: list[dict] = []
    interchanges: list[dict] = []
    for slug, corr_set in sorted(station_corridors.items()):
        loc = locs_by_slug.get(slug)
        if not loc:
            continue
        corr_list = sorted(corr_set)
        is_interchange = len(corr_list) >= 2
        entry = {
            "slug": loc.slug,
            "name": loc.name,
            "category": loc.category,
            "station_code": loc.station_code,
            "lat": loc.lat,
            "lon": loc.lon,
            "corridors": corr_list,
            "is_interchange": is_interchange,
        }
        stations.append(entry)
        if is_interchange:
            interchanges.append(entry)

    # 3. REAL Ingested Bus Stops & Routes (empty cleanly until GTFS uploaded)
    bus_stop_rows = (
        db.query(Stop, TransitAgency)
        .join(TransitAgency, Stop.agency_id == TransitAgency.id)
        .filter(TransitAgency.primary_mode == "bus")
        .limit(400)
        .all()
    )
    bus_stops = [
        {
            "id": s.id,
            "name": s.name,
            "agency_code": a.code,
            "lat": s.lat,
            "lon": s.lon,
        }
        for s, a in bus_stop_rows
    ]

    bus_routes: list[dict] = []
    bus_trips = (
        db.query(TransitTrip, TransitLine, TransitAgency)
        .join(TransitLine, TransitTrip.line_id == TransitLine.id)
        .join(TransitAgency, TransitLine.agency_id == TransitAgency.id)
        .filter(TransitAgency.primary_mode == "bus")
        .limit(40)
        .all()
    )
    stops_by_id = {s.id: s for s, _ in bus_stop_rows}
    seen_bus_lines: set[int] = set()
    for trip, line, agency in bus_trips:
        if line.id in seen_bus_lines:
            continue
        st_rows = (
            db.query(StopTime)
            .filter_by(trip_id=trip.id)
            .order_by(StopTime.stop_sequence.asc())
            .all()
        )
        coords = []
        for st in st_rows:
            stop_obj = stops_by_id.get(st.stop_id) or db.get(Stop, st.stop_id)
            if stop_obj:
                coords.append([stop_obj.lat, stop_obj.lon])
        if len(coords) >= 2:
            seen_bus_lines.add(line.id)
            bus_routes.append(
                {
                    "line_code": line.line_code,
                    "name": line.name,
                    "agency_code": agency.code,
                    "color": line.color_hex or "#F45CA5",
                    "coordinates": coords,
                }
            )

    return {
        "bounds": {
            "mmr": [[18.88, 72.76], [19.48, 73.22]],
            "mumbai": [[18.89, 72.77], [19.27, 72.96]],
            "navi_mumbai": [[18.96, 72.96], [19.16, 73.15]],
            "thane": [[19.14, 72.92], [19.29, 73.15]],
        },
        "corridors": corridors,
        "stations": stations,
        "interchanges": interchanges,
        "bus_stops": bus_stops,
        "bus_routes": bus_routes,
        "data_integrity": {
            "bus_data_loaded": len(bus_stops) > 0,
            "note": (
                "Corridors and stations use verified MMR hub coordinates. "
                "Bus stops and routes appear automatically once official GTFS feeds are imported."
            ),
        },
    }
