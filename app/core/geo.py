"""Mumbai Metropolitan Region geospatial helpers.

All distance outputs explicitly indicate geodesic (straight-line) calculation
when a live road routing API is not configured.
"""

from __future__ import annotations

import math
from typing import Iterable, Optional

from app.models.entities import MMRZone

EARTH_RADIUS_KM = 6371.0088

# Approximate Bandra/Mahim (west) to Sion (east) boundary latitude reference
# used ONLY as a secondary coordinate warning fallback when zone code isn't provided.
ISLAND_CITY_LAT_REFERENCE = 19.0460


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return round(EARTH_RADIUS_KM * c, 3)


def nearest_zone(lat: float, lon: float, zones: Iterable[MMRZone]) -> Optional[MMRZone]:
    best_zone: Optional[MMRZone] = None
    best_dist = float("inf")
    for zone in zones:
        dist = haversine_km(lat, lon, zone.center_lat, zone.center_lon)
        if dist < best_dist:
            best_dist = dist
            best_zone = zone
    return best_zone


def is_south_mumbai_restriction(
    origin_zone: Optional[MMRZone],
    destination_zone: Optional[MMRZone],
) -> tuple[bool, Optional[str]]:
    """Checks MMRTA Island City auto-rickshaw restriction.

    Auto-rickshaws are legally prohibited south of the Bandra/Mahim (west)
    and Sion (east) boundary in Mumbai City District.
    """
    restricted_origin = origin_zone is not None and not origin_zone.auto_rickshaw_allowed
    restricted_dest = destination_zone is not None and not destination_zone.auto_rickshaw_allowed

    if restricted_origin and restricted_dest:
        return (
            True,
            "Auto-rickshaws are not permitted inside South Mumbai (Island City, south of Bandra/Mahim and Sion). Use Kaali-Peeli taxi, BEST bus, Metro, or Suburban Rail.",
        )
    if restricted_origin:
        return (
            True,
            "Origin lies in South Mumbai where auto-rickshaws are restricted. Switch to Kaali-Peeli taxi/BEST/Rail/Metro until Bandra or Sion, where autos become permitted.",
        )
    if restricted_dest:
        return (
            True,
            "Destination lies in South Mumbai where auto-rickshaws are restricted. An auto can only drop up to the Bandra/Mahim or Sion boundary; complete the final leg by Kaali-Peeli taxi, BEST bus, Metro, or Rail.",
        )
    return False, None


def is_cross_municipal_mumbai_trip(
    origin_zone: Optional[MMRZone],
    destination_zone: Optional[MMRZone],
) -> bool:
    """Detects trips crossing Greater Mumbai (BMC) municipal limits."""
    if origin_zone is None or destination_zone is None:
        return False
    bmc_codes = {"south_mumbai", "central_mumbai", "western_suburbs", "eastern_suburbs"}
    origin_in_bmc = origin_zone.code in bmc_codes
    dest_in_bmc = destination_zone.code in bmc_codes
    return origin_in_bmc != dest_in_bmc
