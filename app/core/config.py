from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "TOPO"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"

    database_url: str = "sqlite:///./topo.db"
    redis_url: str = ""

    enable_live_status_probes: bool = False
    enable_external_geocoding: bool = False
    enable_external_routing: bool = False
    enable_live_traffic_api: bool = False
    status_probe_timeout_seconds: float = 8.0

    # External provider credentials (STRICTLY from environment variables / .env)
    routing_api_provider: str = "none"  # none | google_routes | mappls | openrouteservice | osrm
    routing_api_key: str = ""
    google_maps_api_key: str = ""
    mappls_api_key: str = ""
    ors_api_key: str = ""
    tomtom_api_key: str = ""
    here_api_key: str = ""
    nominatim_base_url: str = "https://nominatim.openstreetmap.org"
    nominatim_user_agent: str = "Topo/0.1 (contact: set-in-env)"
    ola_api_key: str = ""
    uber_server_token: str = ""

    # Authentication & privacy (ALWAYS override JWT_SECRET_KEY in production!)
    jwt_secret_key: str = ""
    jwt_expire_hours: int = 72

    max_gtfs_upload_mb: int = 50
    max_gtfs_uncompressed_mb: int = 200

    cors_origins: str = "*"

    # Walking baseline speed in km/h (configurable, explicitly labeled as estimate)
    default_walk_speed_kmh: float = 4.8

    # Minimum verified reports required before exposing crowdsourced crowding level
    min_crowding_samples: int = 5

    @property
    def cors_origin_list(self) -> List[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
