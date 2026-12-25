"""SQLAlchemy 2.0 ORM models matching docs/database_schema.sql.

Designed to run locally on SQLite with zero setup and seamlessly target
PostgreSQL 16 + PostGIS in production via DATABASE_URL.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DataSource(Base):
    __tablename__ = "data_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    authority: Mapped[str] = mapped_column(String(120), nullable=False)
    source_url: Mapped[Optional[str]] = mapped_column(Text)
    license: Mapped[Optional[str]] = mapped_column(String(120))
    refresh_policy: Mapped[Optional[str]] = mapped_column(String(60))
    verification_status: Mapped[str] = mapped_column(String(40), nullable=False)
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MMRZone(Base):
    __tablename__ = "mmr_zones"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    region_group: Mapped[str] = mapped_column(String(60), nullable=False)
    district: Mapped[str] = mapped_column(String(60), nullable=False)
    municipal_body: Mapped[Optional[str]] = mapped_column(String(120))
    center_lat: Mapped[float] = mapped_column(Float, nullable=False)
    center_lon: Mapped[float] = mapped_column(Float, nullable=False)
    auto_rickshaw_allowed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    primary_agencies: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text)


class TransitAgency(Base):
    __tablename__ = "transit_agencies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    short_name: Mapped[str] = mapped_column(String(60), nullable=False)
    primary_mode: Mapped[str] = mapped_column(String(30), nullable=False)
    integration_type: Mapped[str] = mapped_column(String(40), nullable=False)
    adapter_key: Mapped[str] = mapped_column(String(80), nullable=False)
    official_url: Mapped[Optional[str]] = mapped_column(Text)
    supports_live_eta: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    supports_live_fare: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    supports_crowding: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    data_status: Mapped[str] = mapped_column(String(40), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    data_source_id: Mapped[Optional[int]] = mapped_column(ForeignKey("data_sources.id"))

    data_source: Mapped[Optional[DataSource]] = relationship()
    lines: Mapped[list[TransitLine]] = relationship(back_populates="agency")
    fare_rules: Mapped[list[FareRule]] = relationship(back_populates="agency")


class ZoneRestriction(Base):
    __tablename__ = "zone_restrictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("mmr_zones.id", ondelete="CASCADE"), nullable=False)
    agency_code: Mapped[str] = mapped_column(ForeignKey("transit_agencies.code"), nullable=False)
    restriction_type: Mapped[str] = mapped_column(String(40), nullable=False)
    rule_summary: Mapped[str] = mapped_column(Text, nullable=False)
    legal_reference: Mapped[Optional[str]] = mapped_column(Text)
    effective_from: Mapped[Optional[date]] = mapped_column(Date)
    data_source_id: Mapped[Optional[int]] = mapped_column(ForeignKey("data_sources.id"))


class TransitLine(Base):
    __tablename__ = "transit_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agency_id: Mapped[int] = mapped_column(ForeignKey("transit_agencies.id"), nullable=False)
    line_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    corridor_type: Mapped[str] = mapped_column(String(30), nullable=False)
    termini_summary: Mapped[Optional[str]] = mapped_column(String(220))
    color_hex: Mapped[Optional[str]] = mapped_column(String(12))
    operational_status: Mapped[str] = mapped_column(String(40), nullable=False)
    status_detail: Mapped[Optional[str]] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(String(40), nullable=False)
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    source_url: Mapped[Optional[str]] = mapped_column(Text)
    data_source_id: Mapped[Optional[int]] = mapped_column(ForeignKey("data_sources.id"))
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    agency: Mapped[TransitAgency] = relationship(back_populates="lines")
    status_logs: Mapped[list[TransitLineStatusLog]] = relationship(
        back_populates="line", order_by="desc(TransitLineStatusLog.checked_at)"
    )


class TransitLineStatusLog(Base):
    __tablename__ = "transit_line_status_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    line_id: Mapped[int] = mapped_column(
        ForeignKey("transit_lines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    previous_status: Mapped[Optional[str]] = mapped_column(String(40))
    new_status: Mapped[str] = mapped_column(String(40), nullable=False)
    status_detail: Mapped[Optional[str]] = mapped_column(Text)
    probe_method: Mapped[str] = mapped_column(String(40), nullable=False)
    source_url: Mapped[Optional[str]] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    line: Mapped[TransitLine] = relationship(back_populates="status_logs")


class Stop(Base):
    __tablename__ = "stops"
    __table_args__ = (UniqueConstraint("agency_id", "external_stop_id", name="uq_agency_ext_stop"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agency_id: Mapped[int] = mapped_column(ForeignKey("transit_agencies.id"), nullable=False)
    mmr_zone_id: Mapped[Optional[int]] = mapped_column(ForeignKey("mmr_zones.id"))
    external_stop_id: Mapped[str] = mapped_column(String(100), nullable=False)
    station_code: Mapped[Optional[str]] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    stop_type: Mapped[str] = mapped_column(String(40), nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    wheelchair_accessible: Mapped[Optional[bool]] = mapped_column(Boolean)
    accessibility_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    data_source_id: Mapped[Optional[int]] = mapped_column(ForeignKey("data_sources.id"))


class RouteStopSequence(Base):
    __tablename__ = "route_stop_sequences"
    __table_args__ = (
        UniqueConstraint("line_id", "direction_id", "stop_sequence", name="uq_line_dir_seq"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("transit_lines.id", ondelete="CASCADE"), nullable=False)
    stop_id: Mapped[int] = mapped_column(ForeignKey("stops.id", ondelete="CASCADE"), nullable=False)
    direction_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stop_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    distance_from_origin_km: Mapped[Optional[float]] = mapped_column(Float)


class Interchange(Base):
    __tablename__ = "interchanges"
    __table_args__ = (UniqueConstraint("from_stop_id", "to_stop_id", name="uq_interchange_pair"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    from_stop_id: Mapped[int] = mapped_column(ForeignKey("stops.id", ondelete="CASCADE"), nullable=False)
    to_stop_id: Mapped[int] = mapped_column(ForeignKey("stops.id", ondelete="CASCADE"), nullable=False)
    transfer_type: Mapped[str] = mapped_column(String(40), nullable=False)
    walk_distance_m: Mapped[Optional[int]] = mapped_column(Integer)
    transfer_time_sec: Mapped[Optional[int]] = mapped_column(Integer)
    has_elevator: Mapped[Optional[bool]] = mapped_column(Boolean)
    has_escalator: Mapped[Optional[bool]] = mapped_column(Boolean)
    monsoon_covered: Mapped[Optional[bool]] = mapped_column(Boolean)
    verification_status: Mapped[str] = mapped_column(String(40), default="pending_verification", nullable=False)
    data_source_id: Mapped[Optional[int]] = mapped_column(ForeignKey("data_sources.id"))


class TransitTrip(Base):
    __tablename__ = "transit_trips"
    __table_args__ = (UniqueConstraint("line_id", "external_trip_id", name="uq_line_ext_trip"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    line_id: Mapped[int] = mapped_column(ForeignKey("transit_lines.id", ondelete="CASCADE"), nullable=False)
    external_trip_id: Mapped[str] = mapped_column(String(100), nullable=False)
    service_id: Mapped[str] = mapped_column(String(80), nullable=False)
    direction_id: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    headsign: Mapped[Optional[str]] = mapped_column(String(180))
    service_pattern: Mapped[Optional[str]] = mapped_column(String(40))
    ladies_special: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    coach_count: Mapped[Optional[int]] = mapped_column(Integer)


class StopTime(Base):
    __tablename__ = "stop_times"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trip_id: Mapped[int] = mapped_column(
        ForeignKey("transit_trips.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stop_id: Mapped[int] = mapped_column(
        ForeignKey("stops.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stop_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    arrival_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    departure_sec: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    platform_hint: Mapped[Optional[str]] = mapped_column(String(20))
    shape_dist_traveled: Mapped[Optional[float]] = mapped_column(Float)


class FareRule(Base):
    __tablename__ = "fare_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agency_id: Mapped[int] = mapped_column(ForeignKey("transit_agencies.id"), nullable=False)
    rule_key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    service_class: Mapped[str] = mapped_column(String(50), nullable=False)
    pricing_model: Mapped[str] = mapped_column(String(30), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="INR", nullable=False)
    base_distance_km: Mapped[Optional[float]] = mapped_column(Float)
    base_fare_inr: Mapped[Optional[float]] = mapped_column(Float)
    per_km_rate_inr: Mapped[Optional[float]] = mapped_column(Float)
    extra_slab_km: Mapped[Optional[float]] = mapped_column(Float)
    extra_slab_fare_inr: Mapped[Optional[float]] = mapped_column(Float)
    inter_municipal_surcharge_inr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    night_surcharge_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    night_start_hour: Mapped[Optional[int]] = mapped_column(Integer)
    night_end_hour: Mapped[Optional[int]] = mapped_column(Integer)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date)
    verification_status: Mapped[str] = mapped_column(String(40), nullable=False)
    source_name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_url: Mapped[Optional[str]] = mapped_column(Text)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    data_source_id: Mapped[Optional[int]] = mapped_column(ForeignKey("data_sources.id"))

    agency: Mapped[TransitAgency] = relationship(back_populates="fare_rules")
    slabs: Mapped[list[FareSlab]] = relationship(
        back_populates="fare_rule", order_by="FareSlab.min_km", cascade="all, delete-orphan"
    )


class FareSlab(Base):
    __tablename__ = "fare_slabs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fare_rule_id: Mapped[int] = mapped_column(
        ForeignKey("fare_rules.id", ondelete="CASCADE"), nullable=False, index=True
    )
    min_km: Mapped[float] = mapped_column(Float, nullable=False)
    max_km: Mapped[float] = mapped_column(Float, nullable=False)
    fare_inr: Mapped[float] = mapped_column(Float, nullable=False)

    fare_rule: Mapped[FareRule] = relationship(back_populates="slabs")


class GTFSFeedImport(Base):
    __tablename__ = "gtfs_feed_imports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agency_id: Mapped[Optional[int]] = mapped_column(ForeignKey("transit_agencies.id"))
    feed_type: Mapped[str] = mapped_column(String(30), nullable=False)
    filename: Mapped[str] = mapped_column(String(260), nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    stops_imported: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    routes_imported: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    trips_imported: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    stop_times_imported: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    validation_report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    imported_by: Mapped[Optional[str]] = mapped_column(String(120))
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ServiceAlert(Base):
    __tablename__ = "service_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    agency_id: Mapped[Optional[int]] = mapped_column(ForeignKey("transit_agencies.id"))
    line_id: Mapped[Optional[int]] = mapped_column(ForeignKey("transit_lines.id"))
    zone_id: Mapped[Optional[int]] = mapped_column(ForeignKey("mmr_zones.id"))
    alert_type: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    starts_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    source_url: Mapped[Optional[str]] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CrowdingReport(Base):
    __tablename__ = "crowding_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    line_id: Mapped[int] = mapped_column(
        ForeignKey("transit_lines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    stop_id: Mapped[Optional[int]] = mapped_column(ForeignKey("stops.id", ondelete="SET NULL"))
    direction_id: Mapped[Optional[int]] = mapped_column(Integer)
    coach_type: Mapped[Optional[str]] = mapped_column(String(30))
    crowding_level: Mapped[int] = mapped_column(Integer, nullable=False)
    comfort_score: Mapped[Optional[int]] = mapped_column(Integer)
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    reporter_hash: Mapped[Optional[str]] = mapped_column(String(64))


class Location(Base):
    """Searchable Mumbai-specific locations: stations, localities, colleges, offices, hospitals, malls, landmarks."""

    __tablename__ = "locations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    zone_id: Mapped[Optional[int]] = mapped_column(ForeignKey("mmr_zones.id"))
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lon: Mapped[float] = mapped_column(Float, nullable=False)
    corridors_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    parent_slug: Mapped[Optional[str]] = mapped_column(String(100))
    station_code: Mapped[Optional[str]] = mapped_column(String(20))
    verification_status: Mapped[str] = mapped_column(String(40), default="verified_official", nullable=False)
    source_name: Mapped[str] = mapped_column(String(200), default="MMR Reference Registry", nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    aliases: Mapped[list[LocationAlias]] = relationship(
        back_populates="location", cascade="all, delete-orphan"
    )


class LocationAlias(Base):
    """Common Mumbai local names, historical names, abbreviations & directional aliases."""

    __tablename__ = "location_aliases"
    __table_args__ = (UniqueConstraint("location_id", "alias_normalized", name="uq_loc_alias_norm"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    location_id: Mapped[int] = mapped_column(
        ForeignKey("locations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    alias: Mapped[str] = mapped_column(String(200), nullable=False)
    alias_normalized: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    alias_type: Mapped[str] = mapped_column(String(40), default="colloquial", nullable=False)

    location: Mapped[Location] = relationship(back_populates="aliases")


class UserAccount(Base):
    """Registered commuter account (optional — route search works without login)."""

    __tablename__ = "user_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(200), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(200), nullable=False)
    save_search_history: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    saved_places: Mapped[list[SavedPlace]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    saved_journeys: Mapped[list[SavedJourney]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    recent_searches: Mapped[list[RecentSearch]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class SavedPlace(Base):
    __tablename__ = "saved_places"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    place_type: Mapped[str] = mapped_column(String(30), nullable=False)  # home | office | college | favourite_station
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    location_query: Mapped[str] = mapped_column(String(200), nullable=False)
    location_slug: Mapped[Optional[str]] = mapped_column(String(100))
    zone_code: Mapped[Optional[str]] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped[UserAccount] = relationship(back_populates="saved_places")


class SavedJourney(Base):
    __tablename__ = "saved_journeys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    origin_query: Mapped[str] = mapped_column(String(200), nullable=False)
    destination_query: Mapped[str] = mapped_column(String(200), nullable=False)
    preferred_mode: Mapped[Optional[str]] = mapped_column(String(40))
    departure_time: Mapped[str] = mapped_column(String(10), default="09:00", nullable=False)
    trips_per_week: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped[UserAccount] = relationship(back_populates="saved_journeys")


class RecentSearch(Base):
    __tablename__ = "recent_searches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    origin_query: Mapped[str] = mapped_column(String(200), nullable=False)
    destination_query: Mapped[str] = mapped_column(String(200), nullable=False)
    departure_time: Mapped[str] = mapped_column(String(10), default="09:00", nullable=False)
    searched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    user: Mapped[UserAccount] = relationship(back_populates="recent_searches")


class DataIssueReport(Base):
    """Commuter-submitted reports for incorrect stations, fares, routes, or Metro status."""

    __tablename__ = "data_issue_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("user_accounts.id", ondelete="SET NULL"))
    report_type: Mapped[str] = mapped_column(String(40), nullable=False)
    target_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="open", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
