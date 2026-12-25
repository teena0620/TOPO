# TOPO — Project Roadmap

**Platform:** Multi-modal transportation comparison platform exclusively designed for the Mumbai Metropolitan Region (MMR).  
**Currency:** Indian Rupee (`INR`, `₹`).  
**Core Integrity Rule:** *Never fabricate train schedules, fares, operational metro lines, crowding readings, or live traffic data.* Every value carries provenance metadata (`data_source`, `verification_status`, `source_url`, `effective_from`, `last_verified_at`), and unavailable live metrics are returned explicitly as `unavailable` / `feed_required` / `api_required`.

---

## Phase 1 — Foundation & Architecture (Delivered in This Repo)
- Modular **FastAPI + SQLAlchemy 2.0** backend with PostGIS-ready production DDL (`docs/database_schema.sql`) and zero-setup SQLite runtime database for local execution.
- Complete MMR geographical zone model (South Mumbai, Central Mumbai, Western Suburbs, Eastern Suburbs, Navi Mumbai, Thane, Kalyan-Dombivli, Mira-Bhayandar, Vasai-Virar, and extended MMR municipal nodes: Ulhasnagar, Ambernath-Badlapur, Bhiwandi, Panvel).
- Extensible **Transit Provider Adapter Registry** (`ProviderRegistry`) so any MMR agency (WR, CR, Harbour, Trans-Harbour, MMMOCL, MMRDA, BEST, NMMT, TMT, KDMT, MBMT, VVMT, UMT, Auto, Kaali-Peeli, Ola, Uber, Walk, or future providers such as Mumbai Water Taxi / Monorail / Navi Mumbai Metro) plugs in without rewriting the routing/comparison core.
- **Verified Regulatory Fare Engine** powered by MMRTA-notified rules:
  - Auto-rickshaw regulated meter slabs (effective Sep 1, 2026) with night surcharge (00:00–05:00, +25%) and **Island City permit restriction** (prohibiting autos south of the Bandra–Sion boundary).
  - Kaali-Peeli Non-AC & AC regulated meter slabs (effective Sep 1, 2026) with night surcharge.
  - BEST Non-AC & AC distance-slab fare lookup (with +₹5 per 5 km beyond 50 km and +₹2 inter-municipal surcharge).
- **Dynamic Metro Operational Status Verifier** with live probe adapter hooks (MMMOCL / MMRDA official notices) and provenance tracking — distinguishing `fully_operational`, `partially_operational`, `trial_runs`, `under_construction`, and `pending_verification`.
- **GTFS & CSV Data Ingestion Pipeline** supporting real zip/CSV uploads for bus agencies (BEST, NMMT, TMT, KDMT, MBMT, VVMT, UMT) and suburban rail station/distance/fare matrices.
- **Honest Multi-Modal Comparison Engine** comparing Travel Time, Total Fare (INR), Distance, Waiting Time, Walking Distance, Transfers, Comfort, Reliability, and Crowding — populating *only* verified/ingested metrics and surfacing explicit data-gap indicators for unconnected live feeds.
- **Zero-Build Responsive Web UI** served directly by FastAPI (so no Node.js toolchain is required locally), plus documented upgrade path for Next.js + MapLibre/Leaflet in production.

## Phase 2 — Official & Community Feed Ingestion
- Automated scheduled ingestion jobs for open GTFS feeds (BEST, NMMT, TMT, KDMT, MBMT, VVMT) from Mobility Database / verified civic repositories with schema validation and versioned feed snapshots.
- Ingestion adapter for Indian Railways / suburban station coordinates, WR/CR/Harbour/Trans-Harbour corridor edges, junction footbridge transfer times (e.g., Dadar, Kurla, Bandra, Ghatkopar, Andheri, Wadala, Thane), and verified UTS distance-slab matrices.
- Official Mumbai Metro fare table and station-opening verifier (webhook/admin review workflow so status flips only after CMRS/MMMOCL notification).
- Navi Mumbai Metro (CIDCO Line 1) and Mumbai Monorail (Line 1) provider modules plugged into `ProviderRegistry`.

## Phase 3 — Live Telemetry, Road Routing & Aggregators
- PostGIS + **pgRouting / OSRM / Valhalla** road graph for true MMR road distances, walking paths, and FOB/skywalk pedestrian connectors.
- **RAPTOR / OpenTripPlanner** schedule-based multi-modal journey planner operating over ingested GTFS feeds + suburban rail matrices.
- Live road traffic integration (Google Routes API / Mappls / TomTom / HERE — configurable via env credentials) to replace distance-only fallback disclaimers.
- Licensed **Ola / Uber / Rapido** fare-estimate API or deep-link handoff adapters (never scraping or fabricating surge multipliers).
- Real-time GTFS-RT ingestion (e.g., Chalo/BEST, MBMT Smart Bus, Aapli Bus VVMT, when licensed access is granted) + WebSocket commuter alert broadcasting.

## Phase 4 — Commuter Intelligence & Reliability
- Verified **Crowding & Reliability Engine**: aggregate historical delay feeds + opt-in crowdsourced Mumbai-specific reports (e.g., WR/CR Fast vs. Slow, Ladies/General/AC coach crowding, monsoon waterlogging alerts at Hindmata/King's Circle/Milan Subway/Sion/Andheri Subway) with confidence scores and minimum sample thresholds before displaying any metric.
- **Monsoon & Mega-Block Advisory Layer**: ingest official WR/CR Sunday mega-block notices, IMD alerts, and BMC flood advisories.
- **Season Pass / Smart Card Optimizer**: compare single-journey vs. MST/QST (rail), BEST daily/monthly pass, and Mumbai 1 NCMC card savings using verified official pass tables.
- Multi-language UI (English, Marathi, Hindi) and accessibility-first transfer routing (elevators, escalators, tactile paths at metro/rail interchanges).

## Phase 5 — Production Scale & Observability
- Migrate runtime DB to **PostgreSQL 16 + PostGIS + TimescaleDB** (for historical crowding/delay time-series).
- Redis caching for route comparison responses, fare lookups, and Metro status snapshots with explicit TTLs.
- Containerized deployment (Docker Compose / Kubernetes), Prometheus + OpenTelemetry metrics, rate limiting, and audit logs for every data-source update.
