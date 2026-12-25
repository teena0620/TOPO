"""Strict Pydantic v2 schemas enforcing provenance and non-fabrication."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

DataStatus = Literal[
    "verified_official",
    "verified_notification",
    "derived_from_ingested_feed",
    "geodesic_estimate",
    "heuristic_baseline",
    "unavailable",
    "feed_required",
    "api_required",
    "pending_verification",
    "restricted_zone",
]


class MetricValue(BaseModel):
    """Typed metric container so missing data is never silently replaced with fake numbers."""

    value: Optional[float | int | str] = None
    unit: Optional[str] = None
    status: DataStatus = "unavailable"
    note: Optional[str] = None


class ProvenanceInfo(BaseModel):
    source_name: str
    verification_status: str
    source_url: Optional[str] = None
    effective_from: Optional[date] = None
    last_verified_at: Optional[datetime] = None


class MMRZoneOut(BaseModel):
    code: str
    name: str
    region_group: str
    district: str
    municipal_body: Optional[str] = None
    center_lat: float
    center_lon: float
    auto_rickshaw_allowed: bool
    primary_agencies: list[str]
    notes: Optional[str] = None


class ProviderOut(BaseModel):
    code: str
    name: str
    short_name: str
    primary_mode: str
    integration_type: str
    adapter_key: str
    official_url: Optional[str] = None
    supports_live_eta: bool
    supports_live_fare: bool
    supports_crowding: bool
    is_active: bool
    data_status: str
    runtime_ready: bool
    missing_requirements: list[str] = Field(default_factory=list)


class TransitLineOut(BaseModel):
    line_code: str
    agency_code: str
    name: str
    corridor_type: str
    termini_summary: Optional[str] = None
    color_hex: Optional[str] = None
    operational_status: str
    status_detail: Optional[str] = None
    verification_status: str
    last_verified_at: Optional[datetime] = None
    source_url: Optional[str] = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class MetroStatusUpdateRequest(BaseModel):
    operational_status: Literal[
        "fully_operational",
        "partially_operational",
        "trial_runs",
        "under_construction",
        "suspended",
        "pending_verification",
    ]
    status_detail: str = Field(..., min_length=5, max_length=500)
    source_url: Optional[str] = None
    verified_by: str = Field(default="operator", min_length=2, max_length=120)


class MetroVerifyResult(BaseModel):
    line_code: str
    name: str
    previous_status: str
    current_status: str
    probe_performed: bool
    probe_outcome: str
    http_status: Optional[int] = None
    source_url: Optional[str] = None
    checked_at: datetime


class FareSlabOut(BaseModel):
    min_km: float
    max_km: float
    fare_inr: float


class FareRuleOut(BaseModel):
    rule_key: str
    agency_code: str
    service_class: str
    pricing_model: str
    currency: str = "INR"
    base_distance_km: Optional[float] = None
    base_fare_inr: Optional[float] = None
    per_km_rate_inr: Optional[float] = None
    extra_slab_km: Optional[float] = None
    extra_slab_fare_inr: Optional[float] = None
    inter_municipal_surcharge_inr: float = 0.0
    night_surcharge_pct: float = 0.0
    night_start_hour: Optional[int] = None
    night_end_hour: Optional[int] = None
    effective_from: date
    verification_status: str
    source_name: str
    source_url: Optional[str] = None
    notes: Optional[str] = None
    slabs: list[FareSlabOut] = Field(default_factory=list)


class FareCalculateRequest(BaseModel):
    rule_key: str = Field(..., description="e.g. mmrta_auto, mmrta_taxi_non_ac, mmrta_taxi_ac, best_non_ac, best_ac")
    distance_km: float = Field(..., gt=0, le=200)
    is_night: bool = Field(default=False, description="True for 00:00–05:00 IST regulated night surcharge")
    crosses_bmc_limit: bool = Field(default=False, description="Applies inter-municipal surcharge where notified (e.g. BEST +₹2)")
    origin_zone_code: Optional[str] = None
    destination_zone_code: Optional[str] = None


class FareBreakdownItem(BaseModel):
    label: str
    amount_inr: float


class FareCalculateResponse(BaseModel):
    rule_key: str
    agency_code: str
    service_class: str
    distance_km: float
    currency: str = "INR"
    total_fare_inr: float
    breakdown: list[FareBreakdownItem]
    warnings: list[str] = Field(default_factory=list)
    permit_restricted: bool = False
    provenance: ProvenanceInfo


class CompareRequest(BaseModel):
    origin_zone_code: Optional[str] = Field(default="western_suburbs")
    destination_zone_code: Optional[str] = Field(default="south_mumbai")
    origin_lat: Optional[float] = Field(default=None, ge=18.5, le=19.8)
    origin_lon: Optional[float] = Field(default=None, ge=72.6, le=73.6)
    destination_lat: Optional[float] = Field(default=None, ge=18.5, le=19.8)
    destination_lon: Optional[float] = Field(default=None, ge=72.6, le=73.6)
    distance_km_override: Optional[float] = Field(
        default=None,
        gt=0,
        le=150,
        description="Optional user-supplied actual road/route distance in km for accurate fare slab calculations.",
    )
    departure_hour_ist: int = Field(default=9, ge=0, le=23)
    modes: Optional[list[str]] = Field(
        default=None,
        description="Optional filter list of provider codes or modes.",
    )
    sort_by: Literal["fare", "travel_time", "distance", "reliability", "comfort", "mode"] = "mode"


class ModeComparisonOption(BaseModel):
    provider_code: str
    provider_name: str
    mode: str
    service_variant: Optional[str] = None
    availability_status: Literal["available", "partial", "restricted", "feed_required", "api_required", "mixed_mode_blueprint"]
    travel_time_min: MetricValue
    total_fare_inr: MetricValue
    distance_km: MetricValue
    waiting_time_min: MetricValue
    walking_distance_m: MetricValue
    transfers: MetricValue
    comfort: MetricValue
    reliability: MetricValue
    crowding: MetricValue
    warnings: list[str] = Field(default_factory=list)
    integration_hint: Optional[str] = None
    provenance: Optional[ProvenanceInfo] = None


class CompareResponse(BaseModel):
    origin_zone: Optional[MMRZoneOut] = None
    destination_zone: Optional[MMRZoneOut] = None
    distance_basis: str
    distance_km_used: Optional[float] = None
    is_night_tariff: bool
    crosses_bmc_limit: bool
    auto_rickshaw_restricted: bool
    restriction_notice: Optional[str] = None
    data_integrity_notice: str
    options: list[ModeComparisonOption]
    generated_at: datetime


class StopOut(BaseModel):
    id: int
    agency_code: str
    zone_code: Optional[str] = None
    external_stop_id: str
    station_code: Optional[str] = None
    name: str
    stop_type: str
    lat: float
    lon: float


class ServiceAlertOut(BaseModel):
    id: int
    agency_code: Optional[str] = None
    line_code: Optional[str] = None
    zone_code: Optional[str] = None
    alert_type: str
    severity: str
    title: str
    description: str
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    source_url: Optional[str] = None
    verification_status: str
    created_at: datetime


class FeedImportOut(BaseModel):
    id: int
    agency_code: Optional[str] = None
    feed_type: str
    filename: str
    checksum_sha256: str
    status: str
    stops_imported: int
    routes_imported: int
    trips_imported: int
    stop_times_imported: int
    validation_report: dict[str, Any]
    imported_by: Optional[str] = None
    imported_at: datetime


class HealthOut(BaseModel):
    app: str
    version: str
    database_dialect: str
    counts: dict[str, int]
    live_integrations: dict[str, bool]
    non_fabrication_mode: bool = True


# ---------------------------------------------------------------------------
# Mumbai Location Search & Multi-Modal Route Generation Schemas
# ---------------------------------------------------------------------------

LocationCategory = Literal[
    "rail_station",
    "metro_station",
    "bus_stop_best",
    "bus_stop_nmmt",
    "bus_stop_other",
    "locality",
    "college",
    "office",
    "hospital",
    "shopping_centre",
    "landmark",
]

RouteRanking = Literal[
    "balanced",
    "fastest",
    "cheapest",
    "most_comfortable",
    "most_reliable",
]


class LocationResultOut(BaseModel):
    slug: str
    name: str
    category: str
    zone_code: Optional[str] = None
    zone_name: Optional[str] = None
    auto_rickshaw_allowed: bool = True
    lat: float
    lon: float
    station_code: Optional[str] = None
    corridors: list[str] = Field(default_factory=list)
    aliases: list[str] = Field(default_factory=list)
    matched_alias: Optional[str] = None
    match_score: float = 0.0
    source: str = "registry"  # registry | ingested_stop
    verification_status: str = "verified_official"


class RouteLegOut(BaseModel):
    leg_order: int
    mode: str  # local_train | metro | bus | auto_rickshaw | kaali_peeli | app_cab | walk
    operator_code: str
    corridor_name: Optional[str] = None
    from_name: str
    to_name: str
    stops_count: Optional[int] = None
    intermediate_stops: list[str] = Field(default_factory=list)
    distance_km: MetricValue
    duration_min: MetricValue
    waiting_time_min: MetricValue
    fare_inr: MetricValue
    from_lat: Optional[float] = None
    from_lon: Optional[float] = None
    to_lat: Optional[float] = None
    to_lon: Optional[float] = None
    polyline: list[list[float]] = Field(default_factory=list, description="Ordered [[lat, lon], ...] coordinates for map rendering")
    notes: list[str] = Field(default_factory=list)


class GeneratedRouteOut(BaseModel):
    route_id: str
    route_type: str  # e.g. local_train_only, metro_only, train_plus_metro, train_plus_auto, ...
    title: str
    modes_used: list[str]
    availability_status: Literal["available", "partial", "restricted", "feed_required", "api_required"]
    estimated_duration_min: MetricValue
    estimated_fare_inr: MetricValue
    fare_completeness: Literal["complete_verified", "partial_verified", "unavailable"]
    verified_fare_subtotal_inr: Optional[float] = None
    unverified_fare_legs: list[str] = Field(default_factory=list)
    distance_km: MetricValue
    waiting_time_min: MetricValue
    walking_distance_m: MetricValue
    transfers: int
    comfort_score: MetricValue
    reliability_score: MetricValue
    balanced_score: Optional[float] = None
    legs: list[RouteLegOut]
    warnings: list[str] = Field(default_factory=list)
    data_notes: list[str] = Field(default_factory=list)


class RouteGenerateRequest(BaseModel):
    origin: str = Field(..., min_length=1, max_length=200, description="Name, alias, or slug (e.g. 'VT', 'Dadar East', 'IIT Bombay')")
    destination: str = Field(..., min_length=1, max_length=200, description="Name, alias, or slug (e.g. 'CBD Belapur', 'Andheri')")
    date: Optional[str] = Field(default=None, description="ISO date YYYY-MM-DD")
    departure_time: str = Field(default="09:00", description="HH:MM in IST (24-hour)")
    preference: RouteRanking = "balanced"
    max_routes: int = Field(default=15, ge=1, le=30)


class RouteGenerateResponse(BaseModel):
    origin: LocationResultOut
    destination: LocationResultOut
    departure_time_ist: str
    is_night_tariff: bool
    crosses_bmc_limit: bool
    auto_rickshaw_restricted: bool
    restriction_notice: Optional[str] = None
    preference: RouteRanking
    total_routes_generated: int
    data_integrity_notice: str
    routes: list[GeneratedRouteOut]
    generated_at: datetime


# ---------------------------------------------------------------------------
# Intelligent Recommendation Engine Schemas
# ---------------------------------------------------------------------------


class RecommendationPreferences(BaseModel):
    cost_weight: float = Field(default=0.25, ge=0.0, le=1.0)
    speed_weight: float = Field(default=0.25, ge=0.0, le=1.0)
    comfort_weight: float = Field(default=0.25, ge=0.0, le=1.0)
    reliability_weight: float = Field(default=0.25, ge=0.0, le=1.0)
    avoid_transfers: bool = False
    prefer_ac: bool = False
    max_walk_m: Optional[int] = Field(default=None, ge=100, le=10000)


class RecommendationRequest(BaseModel):
    origin: str = Field(..., min_length=1, max_length=200)
    destination: str = Field(..., min_length=1, max_length=200)
    date: Optional[str] = None
    departure_time: str = Field(default="09:00", description="HH:MM IST")
    preferences: RecommendationPreferences = Field(default_factory=RecommendationPreferences)


class FactorAssessment(BaseModel):
    factor: str
    status: str  # verified | peak_caution | alert_active | feed_required | api_required | unavailable | heuristic_baseline
    summary: str


class ScoredRouteOut(BaseModel):
    route_id: str
    route_type: str
    title: str
    modes_used: list[str]
    availability_status: str
    comfort_score: float = Field(..., ge=0.0, le=10.0)
    reliability_score: float = Field(..., ge=0.0, le=10.0)
    overall_score: float = Field(..., ge=0.0, le=100.0)
    confidence_level: Literal["high", "medium", "low"]
    confidence_score_pct: int = Field(..., ge=0, le=100)
    fare_summary: str
    verified_fare_inr: Optional[float] = None
    distance_km: Optional[float] = None
    walking_distance_m: Optional[int] = None
    transfers: int
    interchange_complexity: str  # none | low | medium | high
    why_recommended: list[str]
    caveats: list[str]
    factors: list[FactorAssessment]
    data_sources: list[str]
    updated_at: datetime
    route: GeneratedRouteOut


class RecommendationCategoryOut(BaseModel):
    category: Literal["cheapest", "fastest", "most_comfortable", "most_reliable", "best_overall"]
    label: str
    rationale: str
    pick: Optional[ScoredRouteOut] = None


class RecommendationResponse(BaseModel):
    origin: LocationResultOut
    destination: LocationResultOut
    departure_time_ist: str
    travel_period: str  # morning_peak | evening_peak | late_night | off_peak
    is_peak: bool
    is_night_tariff: bool
    auto_rickshaw_restricted: bool
    active_monsoon_alerts: int
    preferences_applied: RecommendationPreferences
    categories: list[RecommendationCategoryOut]
    all_scored_routes: list[ScoredRouteOut]
    data_integrity_notice: str
    generated_at: datetime
