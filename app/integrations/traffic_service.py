"""Modular Live Traffic Service (TomTom / HERE / Mappls).

Never claims simulated congestion is real-time.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.core.config import get_settings
from app.integrations.base import IntegrationResult


class TrafficService:
    async def flow_at_point(self, lat: float, lon: float) -> IntegrationResult[dict[str, Any]]:
        settings = get_settings()

        if settings.enable_live_traffic_api:
            # 1. TomTom Traffic Flow API (strong India/Mumbai coverage)
            if settings.tomtom_api_key:
                try:
                    async with httpx.AsyncClient(timeout=settings.status_probe_timeout_seconds) as client:
                        resp = await client.get(
                            "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json",
                            params={"point": f"{lat},{lon}", "key": settings.tomtom_api_key},
                        )
                        if resp.status_code == 200:
                            seg = resp.json().get("flowSegmentData", {})
                            cur = seg.get("currentSpeed")
                            free = seg.get("freeFlowSpeed")
                            return IntegrationResult(
                                service="traffic",
                                provider="tomtom_traffic_flow",
                                data_status="verified_live",
                                is_realtime=True,
                                confidence="high",
                                data={
                                    "current_speed_kmh": cur,
                                    "free_flow_speed_kmh": free,
                                    "congestion_ratio": round(cur / free, 2) if cur and free else None,
                                    "road_closure": seg.get("roadClosure", False),
                                },
                                disclaimer="Real-time segment traffic speed from TomTom Traffic API.",
                            )
                except Exception:  # noqa: BLE001
                    pass

            # 2. HERE Traffic Flow API
            if settings.here_api_key:
                try:
                    async with httpx.AsyncClient(timeout=settings.status_probe_timeout_seconds) as client:
                        resp = await client.get(
                            "https://data.traffic.hereapi.com/v7/flow",
                            params={
                                "in": f"circle:{lat},{lon};r=500",
                                "locationReferencing": "none",
                                "apiKey": settings.here_api_key,
                            },
                        )
                        if resp.status_code == 200:
                            results = resp.json().get("results", [])
                            if results:
                                cf = results[0].get("currentFlow", {})
                                return IntegrationResult(
                                    service="traffic",
                                    provider="here_traffic_flow",
                                    data_status="verified_live",
                                    is_realtime=True,
                                    confidence="high",
                                    data={
                                        "current_speed_mps": cf.get("speed"),
                                        "jam_factor": cf.get("jamFactor"),
                                    },
                                    disclaimer="Real-time probe traffic flow from HERE Traffic API.",
                                )
                except Exception:  # noqa: BLE001
                    pass

        return IntegrationResult(
            service="traffic",
            provider="none",
            data_status="api_required",
            is_realtime=False,
            confidence="low",
            data=None,
            disclaimer=(
                "Live traffic data is unavailable (not simulated as real-time). "
                "Set ENABLE_LIVE_TRAFFIC_API=true and configure TOMTOM_API_KEY or HERE_API_KEY in .env."
            ),
        )
