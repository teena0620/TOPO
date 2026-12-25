-- TOPO — Production PostgreSQL 16 + PostGIS 3.4 Schema
-- Currency: INR | Strict provenance: zero fabricated transit facts

CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- 1. Provenance & Feed Governance
CREATE TABLE data_sources (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_key          VARCHAR(80) UNIQUE NOT NULL,
    name                VARCHAR(200) NOT NULL,
    source_type         VARCHAR(40) NOT NULL, -- official_notification, gtfs_feed, live_api, agency_portal, community_gtfs
    authority           VARCHAR(120) NOT NULL,
    source_url          TEXT,
    license             VARCHAR(120),
    refresh_policy      VARCHAR(60),
    verification_status VARCHAR(40) NOT NULL, -- verified_official, verified_notification, feed_required, api_required, pending_verification
    last_verified_at    TIMESTAMPTZ,
    notes               TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. MMR Geography & Regulatory Boundaries
CREATE TABLE mmr_zones (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    code                VARCHAR(50) UNIQUE NOT NULL,
    name                VARCHAR(120) NOT NULL,
    region_group        VARCHAR(60) NOT NULL, -- island_city, suburbs, extended_mmr
    district            VARCHAR(60) NOT NULL, -- mumbai_city, mumbai_suburban, thane, palghar, raigad
    municipal_body      VARCHAR(120),
    center_lat          DOUBLE PRECISION NOT NULL,
    center_lon          DOUBLE PRECISION NOT NULL,
    boundary            GEOGRAPHY(POLYGON, 4326),
    auto_rickshaw_allowed BOOLEAN NOT NULL DEFAULT TRUE,
    primary_agencies    JSONB NOT NULL DEFAULT '[]'::JSONB,
    notes               TEXT
);
CREATE INDEX idx_mmr_zones_boundary ON mmr_zones USING GIST (boundary);

-- 3. Transit Agencies (Extensible Provider Registry)
CREATE TABLE transit_agencies (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    code                VARCHAR(30) UNIQUE NOT NULL, -- WR, CR, HR, TH, MMMOCL, BEST, NMMT, TMT, KDMT, MBMT, VVMT, UMT, MMRTA_AUTO, MMRTA_TAXI, OLA, UBER, WALK
    name                VARCHAR(180) NOT NULL,
    short_name          VARCHAR(60) NOT NULL,
    primary_mode        VARCHAR(30) NOT NULL, -- suburban_rail, metro, bus, auto_rickshaw, kaali_peeli, app_taxi, walk, monorail, ferry
    integration_type    VARCHAR(40) NOT NULL, -- gtfs_static, gtfs_rt, regulated_rule, provider_api, csv_matrix, dynamic_status
    adapter_key         VARCHAR(80) NOT NULL,
    official_url        TEXT,
    supports_live_eta   BOOLEAN NOT NULL DEFAULT FALSE,
    supports_live_fare  BOOLEAN NOT NULL DEFAULT FALSE,
    supports_crowding   BOOLEAN NOT NULL DEFAULT FALSE,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    data_status         VARCHAR(40) NOT NULL, -- verified_rules, status_verified_feed_pending, feed_required, api_required, heuristic_baseline
    metadata_json       JSONB NOT NULL DEFAULT '{}'::JSONB,
    data_source_id      UUID REFERENCES data_sources(id)
);

CREATE TABLE zone_restrictions (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    zone_id             UUID NOT NULL REFERENCES mmr_zones(id) ON DELETE CASCADE,
    agency_code         VARCHAR(30) NOT NULL REFERENCES transit_agencies(code),
    restriction_type    VARCHAR(40) NOT NULL, -- prohibited, boundary_limit, permit_required
    rule_summary        TEXT NOT NULL,
    legal_reference     TEXT,
    effective_from      DATE,
    data_source_id      UUID REFERENCES data_sources(id)
);

-- 4. Transit Lines / Corridors (Dynamic Metro Status)
CREATE TABLE transit_lines (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    agency_id           UUID NOT NULL REFERENCES transit_agencies(id),
    line_code           VARCHAR(40) UNIQUE NOT NULL,
    name                VARCHAR(180) NOT NULL,
    corridor_type       VARCHAR(30) NOT NULL, -- suburban_rail, metro, bus, monorail, ferry
    termini_summary     VARCHAR(220),
    color_hex           VARCHAR(12),
    operational_status  VARCHAR(40) NOT NULL, -- fully_operational, partially_operational, trial_runs, under_construction, pending_verification
    status_detail       TEXT,
    verification_status VARCHAR(40) NOT NULL,
    last_verified_at    TIMESTAMPTZ,
    source_url          TEXT,
    data_source_id      UUID REFERENCES data_sources(id),
    metadata_json       JSONB NOT NULL DEFAULT '{}'::JSONB
);

CREATE TABLE transit_line_status_log (
    id                  BIGSERIAL PRIMARY KEY,
    line_id             UUID NOT NULL REFERENCES transit_lines(id) ON DELETE CASCADE,
    previous_status     VARCHAR(40),
    new_status          VARCHAR(40) NOT NULL,
    status_detail       TEXT,
    probe_method        VARCHAR(40) NOT NULL, -- official_http_probe, admin_update, manual_verification, startup_registry
    source_url          TEXT,
    checked_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_line_status_log_line_time ON transit_line_status_log (line_id, checked_at DESC);

-- 5. Stops & Multimodal Interchanges
CREATE TABLE stops (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    agency_id           UUID NOT NULL REFERENCES transit_agencies(id),
    mmr_zone_id         UUID REFERENCES mmr_zones(id),
    external_stop_id    VARCHAR(100) NOT NULL,
    station_code        VARCHAR(30),
    name                VARCHAR(200) NOT NULL,
    stop_type           VARCHAR(40) NOT NULL, -- rail_station, metro_station, bus_stop, auto_stand, taxi_stand, ferry_terminal
    lat                 DOUBLE PRECISION NOT NULL,
    lon                 DOUBLE PRECISION NOT NULL,
    location            GEOGRAPHY(POINT, 4326) GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(lon, lat), 4326)::GEOGRAPHY) STORED,
    wheelchair_accessible BOOLEAN,
    accessibility_json  JSONB NOT NULL DEFAULT '{}'::JSONB,
    data_source_id      UUID REFERENCES data_sources(id),
    UNIQUE (agency_id, external_stop_id)
);
CREATE INDEX idx_stops_location ON stops USING GIST (location);
CREATE INDEX idx_stops_zone ON stops (mmr_zone_id);

CREATE TABLE route_stop_sequences (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    line_id             UUID NOT NULL REFERENCES transit_lines(id) ON DELETE CASCADE,
    stop_id             UUID NOT NULL REFERENCES stops(id) ON DELETE CASCADE,
    direction_id        SMALLINT NOT NULL DEFAULT 0,
    stop_sequence       INTEGER NOT NULL,
    distance_from_origin_km NUMERIC(8, 3),
    UNIQUE (line_id, direction_id, stop_sequence)
);

CREATE TABLE interchanges (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    from_stop_id        UUID NOT NULL REFERENCES stops(id) ON DELETE CASCADE,
    to_stop_id          UUID NOT NULL REFERENCES stops(id) ON DELETE CASCADE,
    transfer_type       VARCHAR(40) NOT NULL, -- fob, skywalk, subway, concourse, street_walk
    walk_distance_m     INTEGER,
    transfer_time_sec   INTEGER,
    has_elevator        BOOLEAN,
    has_escalator       BOOLEAN,
    monsoon_covered     BOOLEAN,
    verification_status VARCHAR(40) NOT NULL DEFAULT 'pending_verification',
    data_source_id      UUID REFERENCES data_sources(id),
    UNIQUE (from_stop_id, to_stop_id)
);

-- 6. GTFS Schedule Tables (Populated Strictly From Verified Feeds)
CREATE TABLE transit_trips (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    line_id             UUID NOT NULL REFERENCES transit_lines(id) ON DELETE CASCADE,
    external_trip_id    VARCHAR(100) NOT NULL,
    service_id          VARCHAR(80) NOT NULL,
    direction_id        SMALLINT NOT NULL DEFAULT 0,
    headsign            VARCHAR(180),
    service_pattern     VARCHAR(40), -- slow, fast, semi_fast, ac_local, ordinary, ac_bus, express
    ladies_special      BOOLEAN NOT NULL DEFAULT FALSE,
    coach_count         SMALLINT,
    UNIQUE (line_id, external_trip_id)
);

CREATE TABLE stop_times (
    id                  BIGSERIAL PRIMARY KEY,
    trip_id             UUID NOT NULL REFERENCES transit_trips(id) ON DELETE CASCADE,
    stop_id             UUID NOT NULL REFERENCES stops(id) ON DELETE CASCADE,
    stop_sequence       INTEGER NOT NULL,
    arrival_sec         INTEGER NOT NULL, -- seconds after midnight IST (supports > 86400 for post-midnight runs)
    departure_sec       INTEGER NOT NULL,
    platform_hint       VARCHAR(20),
    shape_dist_traveled NUMERIC(8, 3)
);
CREATE INDEX idx_stop_times_trip ON stop_times (trip_id, stop_sequence);
CREATE INDEX idx_stop_times_stop_dep ON stop_times (stop_id, departure_sec);

-- 7. Fare Rules & Slabs (INR)
CREATE TABLE fare_rules (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    agency_id           UUID NOT NULL REFERENCES transit_agencies(id),
    rule_key            VARCHAR(80) UNIQUE NOT NULL,
    service_class       VARCHAR(50) NOT NULL, -- standard, non_ac, ac, second_class, first_class
    pricing_model       VARCHAR(30) NOT NULL, -- meter, distance_slab, zone_matrix, dynamic_api
    currency            CHAR(3) NOT NULL DEFAULT 'INR',
    base_distance_km    NUMERIC(6, 2),
    base_fare_inr       NUMERIC(8, 2),
    per_km_rate_inr     NUMERIC(8, 2),
    extra_slab_km       NUMERIC(6, 2),
    extra_slab_fare_inr NUMERIC(8, 2),
    inter_municipal_surcharge_inr NUMERIC(8, 2) DEFAULT 0,
    night_surcharge_pct NUMERIC(5, 2) DEFAULT 0,
    night_start_hour    SMALLINT,
    night_end_hour      SMALLINT,
    effective_from      DATE NOT NULL,
    effective_to        DATE,
    verification_status VARCHAR(40) NOT NULL,
    source_name         VARCHAR(200) NOT NULL,
    source_url          TEXT,
    notes               TEXT,
    data_source_id      UUID REFERENCES data_sources(id)
);

CREATE TABLE fare_slabs (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    fare_rule_id        UUID NOT NULL REFERENCES fare_rules(id) ON DELETE CASCADE,
    min_km              NUMERIC(6, 2) NOT NULL,
    max_km              NUMERIC(6, 2) NOT NULL,
    fare_inr            NUMERIC(8, 2) NOT NULL
);
CREATE INDEX idx_fare_slabs_rule ON fare_slabs (fare_rule_id, min_km, max_km);

-- 8. Feed Ingestion Audit Log
CREATE TABLE gtfs_feed_imports (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    agency_id           UUID REFERENCES transit_agencies(id),
    feed_type           VARCHAR(30) NOT NULL, -- gtfs_zip, rail_stops_csv, rail_fares_csv
    filename            VARCHAR(260) NOT NULL,
    checksum_sha256     CHAR(64) NOT NULL,
    status              VARCHAR(30) NOT NULL, -- validated, imported, rejected, failed
    stops_imported      INTEGER NOT NULL DEFAULT 0,
    routes_imported     INTEGER NOT NULL DEFAULT 0,
    trips_imported      INTEGER NOT NULL DEFAULT 0,
    stop_times_imported INTEGER NOT NULL DEFAULT 0,
    validation_report   JSONB NOT NULL DEFAULT '{}'::JSONB,
    imported_by         VARCHAR(120),
    imported_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 9. Alerts & Commuter Crowding Telemetry
CREATE TABLE service_alerts (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    agency_id           UUID REFERENCES transit_agencies(id),
    line_id             UUID REFERENCES transit_lines(id),
    zone_id             UUID REFERENCES mmr_zones(id),
    alert_type          VARCHAR(40) NOT NULL, -- mega_block, delay, diversion, waterlogging, metro_status
    severity            VARCHAR(20) NOT NULL, -- info, warning, critical
    title               VARCHAR(220) NOT NULL,
    description         TEXT NOT NULL,
    starts_at           TIMESTAMPTZ,
    ends_at             TIMESTAMPTZ,
    source_url          TEXT,
    verification_status VARCHAR(40) NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE crowding_reports (
    id                  BIGSERIAL PRIMARY KEY,
    line_id             UUID NOT NULL REFERENCES transit_lines(id) ON DELETE CASCADE,
    stop_id             UUID REFERENCES stops(id) ON DELETE SET NULL,
    direction_id        SMALLINT,
    coach_type          VARCHAR(30), -- general, ladies, first_class, ac, bus
    crowding_level      SMALLINT NOT NULL CHECK (crowding_level BETWEEN 1 AND 5),
    comfort_score       SMALLINT CHECK (comfort_score BETWEEN 1 AND 5),
    reported_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reporter_hash       VARCHAR(64)
);
CREATE INDEX idx_crowding_line_time ON crowding_reports (line_id, reported_at DESC);

-- 10. Mumbai-Specific Searchable Locations & Aliases
CREATE TABLE locations (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    slug                VARCHAR(100) UNIQUE NOT NULL,
    name                VARCHAR(200) NOT NULL,
    category            VARCHAR(40) NOT NULL, -- rail_station, metro_station, bus_stop_best, bus_stop_nmmt, locality, college, office, hospital, shopping_centre, landmark
    zone_id             UUID REFERENCES mmr_zones(id),
    lat                 DOUBLE PRECISION NOT NULL,
    lon                 DOUBLE PRECISION NOT NULL,
    location            GEOGRAPHY(POINT, 4326) GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(lon, lat), 4326)::GEOGRAPHY) STORED,
    corridors_json      JSONB NOT NULL DEFAULT '[]'::JSONB,
    parent_slug         VARCHAR(100),
    station_code        VARCHAR(20),
    verification_status VARCHAR(40) NOT NULL DEFAULT 'verified_official',
    source_name         VARCHAR(200) NOT NULL DEFAULT 'MMR Reference Registry',
    metadata_json       JSONB NOT NULL DEFAULT '{}'::JSONB
);
CREATE INDEX idx_locations_geo ON locations USING GIST (location);
CREATE INDEX idx_locations_cat ON locations (category);

CREATE TABLE location_aliases (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    location_id         UUID NOT NULL REFERENCES locations(id) ON DELETE CASCADE,
    alias               VARCHAR(200) NOT NULL,
    alias_normalized    VARCHAR(200) NOT NULL,
    alias_type          VARCHAR(40) NOT NULL DEFAULT 'colloquial',
    UNIQUE (location_id, alias_normalized)
);
CREATE INDEX idx_location_aliases_norm ON location_aliases (alias_normalized);

-- 11. Optional Commuter Accounts, Personal Dashboard & Data Issue Reports
CREATE TABLE user_accounts (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    email               VARCHAR(200) UNIQUE NOT NULL,
    display_name        VARCHAR(120) NOT NULL,
    password_hash       VARCHAR(200) NOT NULL,
    save_search_history BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE saved_places (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id             UUID NOT NULL REFERENCES user_accounts(id) ON DELETE CASCADE,
    place_type          VARCHAR(30) NOT NULL, -- home, office, college, favourite_station
    label               VARCHAR(120) NOT NULL,
    location_query      VARCHAR(200) NOT NULL,
    location_slug       VARCHAR(100),
    zone_code           VARCHAR(50),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE saved_journeys (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id             UUID NOT NULL REFERENCES user_accounts(id) ON DELETE CASCADE,
    title               VARCHAR(140) NOT NULL,
    origin_query        VARCHAR(200) NOT NULL,
    destination_query   VARCHAR(200) NOT NULL,
    preferred_mode      VARCHAR(40),
    departure_time      VARCHAR(10) NOT NULL DEFAULT '09:00',
    trips_per_week      INTEGER NOT NULL DEFAULT 10,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE recent_searches (
    id                  BIGSERIAL PRIMARY KEY,
    user_id             UUID NOT NULL REFERENCES user_accounts(id) ON DELETE CASCADE,
    origin_query        VARCHAR(200) NOT NULL,
    destination_query   VARCHAR(200) NOT NULL,
    departure_time      VARCHAR(10) NOT NULL DEFAULT '09:00',
    searched_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE data_issue_reports (
    id                  BIGSERIAL PRIMARY KEY,
    user_id             UUID REFERENCES user_accounts(id) ON DELETE SET NULL,
    report_type         VARCHAR(40) NOT NULL,
    target_ref          VARCHAR(200) NOT NULL,
    description         TEXT NOT NULL,
    status              VARCHAR(30) NOT NULL DEFAULT 'open',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
