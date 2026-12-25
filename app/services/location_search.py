"""Mumbai-specific location search with aliases, fuzzy matching & ingested GTFS stops."""

from __future__ import annotations

from difflib import SequenceMatcher

from sqlalchemy.orm import Session, joinedload

from app.models.entities import Location, MMRZone, Stop, TransitAgency
from app.schemas.api import LocationResultOut
from app.seed.locations_seed import normalize_query

POPULAR_SLUGS = [
    "csmt",
    "churchgate",
    "dadar",
    "bandra",
    "andheri",
    "ghatkopar",
    "borivali",
    "thane",
    "vashi",
    "nerul",
    "cbd_belapur",
    "kharghar",
    "panvel",
]


def _score_candidate(query_norm: str, name_norm: str, alias_norms: list[tuple[str, str]]) -> tuple[float, str | None]:
    if not query_norm:
        return 0.5, None
    if name_norm == query_norm:
        return 1.0, None
    for raw_alias, norm_alias in alias_norms:
        if norm_alias == query_norm:
            return 0.98, raw_alias

    if name_norm.startswith(query_norm):
        return 0.9, None
    for raw_alias, norm_alias in alias_norms:
        if norm_alias.startswith(query_norm):
            return 0.87, raw_alias

    if query_norm in name_norm.split():
        return 0.82, None
    for raw_alias, norm_alias in alias_norms:
        if query_norm in norm_alias.split():
            return 0.79, raw_alias

    if query_norm in name_norm:
        return 0.72, None
    for raw_alias, norm_alias in alias_norms:
        if query_norm in norm_alias:
            return 0.69, raw_alias

    best_ratio = SequenceMatcher(None, query_norm, name_norm).ratio()
    matched_alias = None
    for raw_alias, norm_alias in alias_norms:
        ratio = SequenceMatcher(None, query_norm, norm_alias).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            matched_alias = raw_alias
    if best_ratio >= 0.58:
        return round(best_ratio * 0.65, 3), matched_alias
    return 0.0, None


def _location_to_out(
    loc: Location,
    zones_by_id: dict[int, MMRZone],
    score: float = 1.0,
    matched_alias: str | None = None,
) -> LocationResultOut:
    zone = zones_by_id.get(loc.zone_id) if loc.zone_id else None
    return LocationResultOut(
        slug=loc.slug,
        name=loc.name,
        category=loc.category,
        zone_code=zone.code if zone else None,
        zone_name=zone.name if zone else None,
        auto_rickshaw_allowed=zone.auto_rickshaw_allowed if zone else True,
        lat=loc.lat,
        lon=loc.lon,
        station_code=loc.station_code,
        corridors=loc.corridors_json or [],
        aliases=[a.alias for a in loc.aliases],
        matched_alias=matched_alias,
        match_score=round(score, 3),
        source="registry",
        verification_status=loc.verification_status,
    )


def get_popular_locations(db: Session) -> list[LocationResultOut]:
    zones_by_id = {z.id: z for z in db.query(MMRZone).all()}
    locs = (
        db.query(Location)
        .options(joinedload(Location.aliases))
        .filter(Location.slug.in_(POPULAR_SLUGS))
        .all()
    )
    by_slug = {l.slug: l for l in locs}
    return [
        _location_to_out(by_slug[s], zones_by_id, score=1.0)
        for s in POPULAR_SLUGS
        if s in by_slug
    ]


def search_locations(
    db: Session,
    query: str,
    category: str | None = None,
    limit: int = 12,
) -> list[LocationResultOut]:
    q_norm = normalize_query(query)
    if not q_norm:
        return get_popular_locations(db)[:limit]

    zones_by_id = {z.id: z for z in db.query(MMRZone).all()}
    loc_query = db.query(Location).options(joinedload(Location.aliases))
    if category:
        loc_query = loc_query.filter(Location.category == category)
    all_locs = loc_query.all()

    scored: list[LocationResultOut] = []
    for loc in all_locs:
        alias_pairs = [(a.alias, a.alias_normalized) for a in loc.aliases]
        if loc.slug.replace("_", " ") == q_norm:
            score, matched = 1.0, None
        else:
            score, matched = _score_candidate(q_norm, normalize_query(loc.name), alias_pairs)
        if score > 0:
            scored.append(_location_to_out(loc, zones_by_id, score=score, matched_alias=matched))

    # Merge real ingested BEST/NMMT/other GTFS bus stops and rail stops
    if category in (None, "bus_stop_best", "bus_stop_nmmt", "bus_stop_other", "rail_station", "metro_station"):
        stops = (
            db.query(Stop, TransitAgency)
            .join(TransitAgency, Stop.agency_id == TransitAgency.id)
            .filter(Stop.name.ilike(f"%{q_norm}%"))
            .limit(limit)
            .all()
        )
        for stop, agency in stops:
            cat = (
                "bus_stop_best"
                if agency.code == "BEST"
                else "bus_stop_nmmt"
                if agency.code == "NMMT"
                else "bus_stop_other"
                if agency.primary_mode == "bus"
                else "metro_station"
                if agency.primary_mode == "metro"
                else "rail_station"
            )
            if category and cat != category:
                continue
            zone = zones_by_id.get(stop.mmr_zone_id) if stop.mmr_zone_id else None
            score, _ = _score_candidate(q_norm, normalize_query(stop.name), [])
            if score == 0:
                score = 0.65
            scored.append(
                LocationResultOut(
                    slug=f"stop:{agency.code.lower()}:{stop.external_stop_id}",
                    name=f"{stop.name} ({agency.code})",
                    category=cat,
                    zone_code=zone.code if zone else None,
                    zone_name=zone.name if zone else None,
                    auto_rickshaw_allowed=zone.auto_rickshaw_allowed if zone else True,
                    lat=stop.lat,
                    lon=stop.lon,
                    station_code=stop.station_code,
                    corridors=[agency.code],
                    aliases=[],
                    matched_alias=None,
                    match_score=round(score, 3),
                    source="ingested_stop",
                    verification_status="derived_from_ingested_feed",
                )
            )

    scored.sort(key=lambda x: (-x.match_score, x.name))
    return scored[:limit]


def resolve_location(db: Session, query: str) -> LocationResultOut | None:
    results = search_locations(db, query, limit=1)
    if not results:
        return None
    if results[0].match_score < 0.55:
        return None
    return results[0]
