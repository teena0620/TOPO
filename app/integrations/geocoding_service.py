"""Modular Geocoding Service.

Priority order:
1. Local verified Mumbai alias/landmark registry (+ ingested GTFS stops).
2. Optional external geocoding (when ENABLE_EXTERNAL_GEOCODING=true):
   - Mappls (MapmyIndia) if MAPPLS_API_KEY is set.
   - Google Geocoding API if GOOGLE_MAPS_API_KEY is set.
   - OpenStreetMap Nominatim (enforcing custom User-Agent & 1 req/sec policy notice).
"""

from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.integrations.base import IntegrationResult
from app.services.location_search import search_locations


class GeocodingService:
    async def geocode(self, db: Session, query: str, limit: int = 5) -> IntegrationResult[list[dict[str, Any]]]:
        settings = get_settings()

        # 1. Local Mumbai-specific alias database (fast, exact for CST/VT/Dadar East/etc.)
        local_hits = search_locations(db, query, limit=limit)
        if local_hits and local_hits[0].match_score >= 0.72:
            return IntegrationResult(
                service="geocoding",
                provider="topo_local_mmr_registry",
                data_status="verified_official",
                is_realtime=False,
                confidence="high" if local_hits[0].match_score >= 0.85 else "medium",
                data=[h.model_dump() for h in local_hits],
                disclaimer="Resolved via local MMR alias registry (CSMT/VT, Dadar E/W, CBD Belapur, colleges, hospitals, malls & ingested GTFS stops).",
            )

        # 2. Optional external geocoders (only when explicitly enabled)
        if settings.enable_external_geocoding:
            if settings.mappls_api_key:
                try:
                    async with httpx.AsyncClient(timeout=settings.status_probe_timeout_seconds) as client:
                        resp = await client.get(
                            "https://atlas.mappls.com/api/places/geocode",
                            params={"address": f"{query}, Mumbai Metropolitan Region"},
                            headers={"Authorization": f"bearer {settings.mappls_api_key}"},
                        )
                        if resp.status_code == 200:
                            payload = resp.json()
                            return IntegrationResult(
                                service="geocoding",
                                provider="mappls_geocode",
                                data_status="verified_live",
                                is_realtime=True,
                                confidence="high",
                                data=[payload] if isinstance(payload, dict) else payload,
                                disclaimer="Live result from Mappls (MapmyIndia) Geocoding API.",
                            )
                except Exception:  # noqa: BLE001
                    pass

            if settings.google_maps_api_key:
                try:
                    async with httpx.AsyncClient(timeout=settings.status_probe_timeout_seconds) as client:
                        resp = await client.get(
                            "https://maps.googleapis.com/maps/api/geocode/json",
                            params={
                                "address": f"{query}, Mumbai Metropolitan Region, India",
                                "key": settings.google_maps_api_key,
                            },
                        )
                        if resp.status_code == 200:
                            results = resp.json().get("results", [])[:limit]
                            mapped = [
                                {
                                    "name": r.get("formatted_address"),
                                    "lat": r.get("geometry", {}).get("location", {}).get("lat"),
                                    "lon": r.get("geometry", {}).get("location", {}).get("lng"),
                                    "source": "google_geocoding",
                                }
                                for r in results
                            ]
                            return IntegrationResult(
                                service="geocoding",
                                provider="google_geocoding",
                                data_status="verified_live",
                                is_realtime=True,
                                confidence="high",
                                data=mapped,
                                disclaimer="Live result from Google Maps Geocoding API.",
                            )
                except Exception:  # noqa: BLE001
                    pass

            try:
                async with httpx.AsyncClient(
                    timeout=settings.status_probe_timeout_seconds,
                    headers={"User-Agent": settings.nominatim_user_agent},
                ) as client:
                    resp = await client.get(
                        f"{settings.nominatim_base_url.rstrip('/')}/search",
                        params={
                            "q": f"{query}, Mumbai Metropolitan Region, India",
                            "format": "jsonv2",
                            "limit": limit,
                        },
                    )
                    if resp.status_code == 200:
                        rows = resp.json()
                        mapped = [
                            {
                                "name": r.get("display_name"),
                                "lat": float(r["lat"]),
                                "lon": float(r["lon"]),
                                "source": "osm_nominatim",
                            }
                            for r in rows
                        ]
                        return IntegrationResult(
                            service="geocoding",
                            provider="osm_nominatim",
                            data_status="verified_live",
                            is_realtime=True,
                            confidence="medium",
                            data=mapped,
                            disclaimer="Result from OpenStreetMap Nominatim (public policy: max 1 req/sec, custom User-Agent required).",
                        )
            except Exception:  # noqa: BLE001
                pass

        # Fallback: return any weaker local fuzzy matches honestly
        if local_hits:
            return IntegrationResult(
                service="geocoding",
                provider="topo_local_mmr_registry",
                data_status="estimated_baseline",
                is_realtime=False,
                confidence="low",
                data=[h.model_dump() for h in local_hits],
                disclaimer="Low-confidence fuzzy match from local MMR registry. Enable ENABLE_EXTERNAL_GEOCODING=true with Mappls/Google/OSM for full street-level addresses.",
            )

        return IntegrationResult(
            service="geocoding",
            provider="none",
            data_status="unavailable",
            is_realtime=False,
            confidence="low",
            data=[],
            disclaimer="No match in local MMR registry and external geocoding is disabled or unreachable.",
        )
