"""Central registry for pluggable MMR transportation provider adapters."""

from __future__ import annotations

from app.providers.app_taxi_providers import AppTaxiAdapter
from app.providers.base import TransitProviderAdapter
from app.providers.bus_providers import MunicipalBusAdapter
from app.providers.metro_provider import MumbaiMetroAdapter
from app.providers.rail_providers import SuburbanRailAdapter
from app.providers.road_fare import MMRTAStreetHailAdapter
from app.providers.walk_provider import WalkProviderAdapter


class ProviderRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, TransitProviderAdapter] = {}

    def register(self, adapter: TransitProviderAdapter) -> None:
        self._adapters[adapter.provider_code] = adapter

    def get(self, code: str) -> TransitProviderAdapter | None:
        return self._adapters.get(code.upper())

    def all(self) -> list[TransitProviderAdapter]:
        return list(self._adapters.values())


def build_default_registry() -> ProviderRegistry:
    reg = ProviderRegistry()
    # 1. Mumbai Suburban Railway corridors
    reg.register(SuburbanRailAdapter("WR", "Western Railway Suburban Corridor"))
    reg.register(SuburbanRailAdapter("CR", "Central Railway Main Line"))
    reg.register(SuburbanRailAdapter("HR", "Harbour Line Suburban"))
    reg.register(SuburbanRailAdapter("TH", "Trans-Harbour Line Suburban"))

    # 2. Mumbai Metro
    reg.register(MumbaiMetroAdapter())

    # 3–6. Municipal Bus Undertakings
    reg.register(MunicipalBusAdapter("BEST", "BEST Bus (Brihanmumbai)", supports_verified_slabs=True))
    reg.register(MunicipalBusAdapter("NMMT", "NMMT Bus (Navi Mumbai)"))
    reg.register(MunicipalBusAdapter("TMT", "TMT Bus (Thane)"))
    reg.register(MunicipalBusAdapter("KDMT", "KDMT Bus (Kalyan-Dombivli)"))
    reg.register(MunicipalBusAdapter("MBMT", "MBMT Bus (Mira-Bhayandar)"))
    reg.register(MunicipalBusAdapter("VVMT", "VVMT Bus (Vasai-Virar)"))
    reg.register(MunicipalBusAdapter("UMT", "UMT Bus (Ulhasnagar)"))

    # 7. Auto-Rickshaw (MMRTA)
    reg.register(
        MMRTAStreetHailAdapter(
            provider_code="MMRTA_AUTO",
            provider_name="Auto-Rickshaw (MMRTA Meter)",
            mode="auto_rickshaw",
            variants=[("mmrta_auto", "Metered Auto", "Open-air 3-wheeler")],
            is_auto=True,
        )
    )

    # 8. Kaali-Peeli Taxi (MMRTA)
    reg.register(
        MMRTAStreetHailAdapter(
            provider_code="MMRTA_TAXI",
            provider_name="Kaali-Peeli Taxi (MMRTA Meter)",
            mode="kaali_peeli",
            variants=[
                ("mmrta_taxi_non_ac", "Kaali-Peeli Non-AC", "Standard Non-AC cab"),
                ("mmrta_taxi_ac", "Kaali-Peeli AC", "AC Cool Cab"),
            ],
            is_auto=False,
        )
    )

    # 9. App-based taxis
    reg.register(AppTaxiAdapter("OLA", "Ola Cabs / Auto", "ola_api_key"))
    reg.register(AppTaxiAdapter("UBER", "Uber India", "uber_server_token"))

    # 10. Walking
    reg.register(WalkProviderAdapter())
    return reg
