# TOPO — Database Architecture

## Design Principles
1. **Mumbai-Native Domain Schema:** First-class modeling of MMR zones, district permit boundaries (Mumbai City vs. Mumbai Suburban for the Bandra–Sion auto-rickshaw restriction), suburban railway corridors (WR, CR, Harbour, Trans-Harbour), fast vs. slow track patterns, AC vs. Non-AC classes, FOB/skywalk interchanges, and municipal bus undertakings.
2. **Strict Data Provenance:** Every mutable transit fact (fare rule, metro line status, stop, route, timetable trip, crowding reading) references `data_sources` and carries `verification_status`, `effective_from`, `effective_to`, and `last_verified_at`.
3. **Production-First with Local Parity:**
   - **Production DDL:** [`docs/database_schema.sql`](file:///c:/Users/teena/OneDrive/Documents/TEENA/topo/docs/database_schema.sql) targets **PostgreSQL 16 + PostGIS 3.4** (`GEOGRAPHY(POINT, 4326)`, `GEOGRAPHY(POLYGON, 4326)`, GiST spatial indexes, JSONB metadata, range partitioning for telemetry).
   - **Local Runtime:** SQLAlchemy 2.0 ORM (`app/models/entities.py`) runs seamlessly on **SQLite** (zero external services required) and switches to **PostgreSQL/asyncpg** via `DATABASE_URL` in `.env`.

## Entity-Relationship Diagram

```mermaid
erDiagram
    DATA_SOURCES ||--o{ FARE_RULES : documents
    DATA_SOURCES ||--o{ TRANSIT_LINES : verifies
    DATA_SOURCES ||--o{ GTFS_FEED_IMPORTS : ingests
    DATA_SOURCES ||--o{ SERVICE_ALERTS : publishes

    MMR_ZONES ||--o{ STOPS : contains
    TRANSIT_AGENCIES ||--o{ TRANSIT_LINES : operates
    TRANSIT_AGENCIES ||--o{ FARE_RULES : prices
    TRANSIT_AGENCIES ||--o{ GTFS_FEED_IMPORTS : provides
    TRANSIT_AGENCIES ||--o{ STOPS : manages

    TRANSIT_LINES ||--o{ TRANSIT_LINE_STATUS_LOG : tracks
    TRANSIT_LINES ||--o{ ROUTE_STOP_SEQUENCES : orders
    TRANSIT_LINES ||--o{ TRANSIT_TRIPS : schedules

    STOPS ||--o{ ROUTE_STOP_SEQUENCES : hosts
    STOPS ||--o{ INTERCHANGES : from_stop
    STOPS ||--o{ INTERCHANGES : to_stop
    STOPS ||--o{ STOP_TIMES : visited_at

    TRANSIT_TRIPS ||--o{ STOP_TIMES : contains
    FARE_RULES ||--o{ FARE_SLABS : defines

    MMR_ZONES ||--o{ ZONE_RESTRICTIONS : enforces
    TRANSIT_AGENCIES ||--o{ ZONE_RESTRICTIONS : applies_to

    SAVED_COMPARISONS ||--o{ COMPARISON_LEGS : breaks_into
    TRANSIT_LINES ||--o{ CROWDING_REPORTS : receives
    STOPS ||--o{ CROWDING_REPORTS : at_stop
```

## Core Table Groups

### 1. Governance & Provenance
- `data_sources`: Registry of official notifications, GTFS feeds, licensed APIs, and verification endpoints (e.g., MMRTA tariff notification, MMMOCL status feed, BEST GTFS feed).
- `gtfs_feed_imports`: Immutable audit log of every uploaded/synced GTFS zip or CSV matrix (SHA-256 checksum, row counts, errors, status, agency).

### 2. MMR Geography & Permit Rules
- `mmr_zones`: All MMR sub-regions (`south_mumbai`, `central_mumbai`, `western_suburbs`, `eastern_suburbs`, `navi_mumbai`, `thane`, `kalyan_dombivli`, `mira_bhayandar`, `vasai_virar`, `ulhasnagar`, `ambernath_badlapur`, `bhiwandi`, `panvel`), district (`mumbai_city`, `mumbai_suburban`, `thane`, `palghar`, `raigad`), municipal corporation, polygon boundary (PostGIS), and reference centroid.
- `zone_restrictions`: Regulatory constraints unique to MMR — notably the **Island City auto-rickshaw restriction** prohibiting auto-rickshaws in `south_mumbai` (south of Bandra/Mahim and Sion checkpoints).

### 3. Providers, Lines & Stops
- `transit_agencies`: Pluggable registry of every MMR operator (`WR`, `CR`, `HR`, `TH`, `MMMOCL`, `MMRDA`, `BEST`, `NMMT`, `TMT`, `KDMT`, `MBMT`, `VVMT`, `UMT`, `MMRTA_AUTO`, `MMRTA_TAXI`, `OLA`, `UBER`, `WALK`). Stores `mode`, `integration_type`, `status`, `adapter_key`, and official URL.
- `transit_lines`: Rail corridors, metro lines, and imported bus routes. Stores `line_code`, `corridor_type` (`suburban_rail`, `metro`, `bus`, `monorail`), `operational_status` (`fully_operational`, `partially_operational`, `trial_runs`, `under_construction`, `pending_verification`), `color_hex`, and dynamic verification metadata.
- `transit_line_status_log`: Append-only history of every dynamic status check/change for Metro lines and rail corridors (supports auditability and CMRS/MMMOCL phased openings).
- `stops`: Multimodal stations/stops/interchange nodes with lat/lon, `mmr_zone_id`, `agency_id`, `station_code`, `stop_type` (`rail_station`, `metro_station`, `bus_stop`, `ferry_terminal`, `auto_stand`, `taxi_stand`), `accessibility_json`, and GTFS `external_stop_id`.
- `interchanges`: Directed pedestrian/FOB/skywalk/subway transfer edges between two stops (e.g., Dadar WR ↔ CR, Ghatkopar CR ↔ Metro Line 1, DN Nagar Line 2A ↔ Line 1) with `walk_distance_m`, `transfer_time_sec`, `has_elevator`, `has_escalator`, `monsoon_covered`, and provenance status.

### 4. Schedules (Populated Exclusively via Ingestion)
- `transit_trips` & `stop_times`: Standard GTFS-compatible schedule tables with Mumbai-specific attributes (`direction`, `service_pattern` e.g. `fast`/`slow`/`semi_fast`/`ac_local`, `coach_count`, `ladies_special`). **Left empty until a verified GTFS zip or official CSV timetable is imported.**

### 5. Modular Fare Rules Engine
- `fare_rules`: Effective-dated rules per agency/class (`meter`, `distance_slab`, `zone_matrix`, `dynamic_api`). Tracks `base_distance_km`, `base_fare_inr`, `per_km_rate_inr`, `night_surcharge_pct`, `night_start_hour`, `night_end_hour`, `inter_municipal_surcharge_inr`, `effective_from`, `effective_to`, `source_name`, `source_url`, and `verification_status`.
- `fare_slabs`: Ordered distance slabs for slab-based agencies (e.g., BEST Non-AC and AC slabs, and imported WR/CR/Metro fare matrices).

### 6. Telemetry, Alerts & Commuter Feedback
- `service_alerts`: Rail mega-blocks, metro disruptions, BEST diversions, and monsoon waterlogging alerts linked to agencies/lines/zones.
- `crowding_reports`: Future crowdsourced/sensor crowding readings (coach type, comfort score, crowding level `1..5`). API never fabricates averages — returns `unavailable` until minimum verified sample size is met.
- `saved_comparisons`: Optional persisted comparison snapshots for analytics and commuter history.

## Indexing & Partitioning Strategy (PostgreSQL Production)
- Spatial GiST indexes on `stops.location` and `mmr_zones.boundary`.
- Composite B-tree indexes: `(line_id, stop_sequence)` on `route_stop_sequences`, `(trip_id, stop_sequence)` on `stop_times`, `(stop_id, departure_sec)` on `stop_times` for fast RAPTOR scans.
- Partial index on active fare rules (`WHERE effective_to IS NULL OR effective_to >= CURRENT_DATE`).
- Monthly range partitioning on `transit_line_status_log` and `crowding_reports` once traffic scales.
