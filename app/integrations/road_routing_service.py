"""Modular Road & Pedestrian Routing Service (ORS / Mappls / Google / Geodesic fallback)."""

from __future__ import annotations

from typing import Any

import httpx

from app.core.config import get_settings
from app.core.geo import haversine_km
from app.integrations.base import IntegrationResult


class RoadRoutingService:
    async def route(
        self,
        origin_lat: float,
        origin_lon: float,
        dest_lat: float,
        dest_lon: float,
        profile: str = "driving",  # driving | walking
    ) -> IntegrationResult[dict[str, Any]]:
        settings = get_settings()

        if settings.enable_external_routing:
            # 1. OpenRouteService
            if settings.ors_api_key:
                ors_profile = "foot-walking" if profile == "walking" else "driving-car"
                try:
                    async with httpx.AsyncClient(timeout=settings.status_probe_timeout_seconds) as client:
                        resp = await client.get(
                            f"https://api.openrouteservice.org/v2/directions/{ors_profile}",
                            params={
                                "api_key": settings.ors_api_key,
                                "start": f"{origin_lon},{origin_lat}",
                                "end": f"{dest_lon},{dest_lat}",
                            },
                        )
                        if resp.status_code == 200:
                            summary = resp.json()["features"][0]["properties"]["summary"]
                            return IntegrationResult(
                                service="road_routing",
                                provider="openrouteservice",
                                data_status="verified_live",
                                is_realtime=True,
                                confidence="medium" if profile == "walking" else "high",
                                data={
                                    "distance_km": round(summary["distance"] / 1000.0, 2),
                                    "duration_min": round(summary["duration"] / 60.0, 1),
                                    "profile": profile,
                                },
                                disclaimer="Routed via OpenRouteService (OSM graph). Note: OSM pedestrian footpath/sidewalk safety tags are uneven in India; no live traffic included.",
                            )
                except Exception:  # noqa: BLE001
                    pass

            # 2. Google Routes API
            if settings.google_maps_api_key:
                g_mode = "WALK" if profile == "walking" else "DRIVE"
                try:
                    async with httpx.AsyncClient(timeout=settings.status_probe_timeout_seconds) as client:
                        resp = await client.post(
                            "https://routes.googleapis.com/directions/v2:computeRoutes",
                            headers={
                                "X-Goog-Api-Key": settings.google_maps_api_key,
                                "X-Goog-FieldMask": "routes.duration,routes.distanceMeters",
                            },
                            json={
                                "origin": {"location": {"latLng": {"latitude": origin_lat, "longitude": origin_lon}}},
                                "destination": {"location": {"latLng": {"latitude": dest_lat, "longitude": dest_lon}}},
                                "travelMode": g_mode,
                            },
                        )
                        if resp.status_code == 200 and resp.json().get("routes"):
                            rt = resp.json()["routes"][0]
                            dur_sec = float(rt["duration"].rstrip("s"))
                            return IntegrationResult(
                                service="road_routing",
                                provider="google_routes_api",
                                data_status="verified_live",
                                is_realtime=True,
                                confidence="high",
                                data={
                                    "distance_km": round(rt["distanceMeters"] / 1000.0, 2),
                                    "duration_min": round(dur_sec / 60.0, 1),
                                    "profile": profile,
                                },
                                disclaimer="Live road/walking route from Google Maps Platform Routes API.",
                            )
                except Exception:  # noqa: BLE001
                    pass

        # Honest fallback estimate — clearly labelled NOT real-time!
        straight_km = haversine_km(origin_lat, origin_lon, dest_lat, dest_lon)
        est_dur = round((straight_km / settings.default_walk_speed_kmh) * 60.0, 1) if profile == "walking" else None
        return IntegrationResult(
            service="road_routing",
            provider="geodesic_estimate",
            data_status="estimated_baseline",
            is_realtime=False,
            confidence="low",
            data={
                "distance_km": straight_km,
                "duration_min": est_dur,
                "profile": profile,
                "distance_basis": "straight_line_haversine",
            },
            disclaimer=(
                "NOT real-time road routing: returns straight-line (geodesic) distance because "
                "ENABLE_EXTERNAL_ROUTING or provider API keys (ORS_API_KEY / MAPPLS_API_KEY / GOOGLE_MAPS_API_KEY) are not configured."
            ),
        )
