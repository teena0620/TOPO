# TOPO — Folder Structure

The repository uses a clean, modular **clean-architecture layout** centered on Mumbai-specific transit domains. Because the current local environment runs Python 3.13 without Node.js, the live web frontend is implemented as a crisp, **zero-build ES-module SPA** served by FastAPI (`app/static/`), while documenting the exact drop-in path for a production Next.js + MapLibre GL client.

```text
topo/
├── docs/
│   ├── ROADMAP.md                 # Phased build, data onboarding & verification roadmap
│   ├── DATABASE_ARCHITECTURE.md   # PostGIS ERD, provenance model, indexing strategy
│   ├── database_schema.sql        # Production PostgreSQL 16 + PostGIS 3.4 DDL
│   ├── API_STRATEGY.md            # Versioned REST/WS endpoints, provider adapters, live keys
│   └── FOLDER_STRUCTURE.md        # This document
├── app/
│   ├── __init__.py
│   ├── main.py                    # FastAPI application entrypoint, lifespan, static mounting
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py              # Pydantic Settings (env-driven, zero secrets in code)
│   │   ├── database.py            # SQLAlchemy 2.0 engine/session (SQLite dev / Postgres prod)
│   │   └── geo.py                 # Haversine distance, MMR zone lookup, Bandra–Sion check
│   ├── models/
│   │   ├── __init__.py
│   │   └── entities.py            # ORM models matching docs/database_schema.sql
│   ├── schemas/
│   │   ├── __init__.py
│   │   └── api.py                 # Strict Pydantic v2 request/response envelopes & provenance
│   ├── seed/
│   │   ├── __init__.py
│   │   └── mmr_seed.py            # ONLY verified MMR zones, agencies, MMRTA/BEST rules, Metro registry
│   ├── providers/                 # Pluggable MMR transit provider architecture
│   │   ├── __init__.py
│   │   ├── base.py                # Abstract TransitProviderAdapter contract
│   │   ├── registry.py            # ProviderRegistry (add KDMT/Monorail/Water Taxi cleanly)
│   │   ├── road_fare.py           # Auto-rickshaw & Kaali-Peeli regulated MMRTA adapters
│   │   ├── bus_providers.py       # BEST (verified slabs) + NMMT/TMT/KDMT/MBMT/VVMT/UMT
│   │   ├── rail_providers.py      # WR, CR, Harbour, Trans-Harbour adapters
│   │   ├── metro_provider.py      # Mumbai Metro (MMMOCL/MMRDA) adapter
│   │   ├── app_taxi_providers.py  # Ola & Uber adapters (strict api_required when no keys)
│   │   └── walk_provider.py       # Pedestrian baseline adapter
│   ├── services/
│   │   ├── __init__.py
│   │   ├── fare_engine.py         # Modular INR fare calculator (meter, slab, night, inter-municipal)
│   │   ├── comparison_engine.py   # Multi-modal journey & metric comparison orchestrator
│   │   ├── metro_verifier.py      # Dynamic Metro status probe & audited status updates
│   │   └── gtfs_ingestor.py       # Safe GTFS zip & rail CSV ingestion + validation pipeline
│   ├── api/
│   │   ├── __init__.py
│   │   └── v1/
│   │       ├── __init__.py
│   │       ├── router.py          # Aggregated /api/v1 router
│   │       ├── endpoints_core.py  # Health, zones, providers, stops, alerts
│   │       ├── endpoints_fares.py # Fare rules & INR calculator
│   │       ├── endpoints_compare.py # Multi-modal comparison endpoint
│   │       ├── endpoints_metro.py # Lines, dynamic Metro verifier & audited updates
│   │       ├── endpoints_ingest.py # GTFS zip upload, rail CSV upload & history
│   │       └── ws_alerts.py       # WebSocket real-time alert/status stream
│   └── static/                    # Zero-build responsive TOPO web app
│       ├── index.html
│       ├── styles.css
│       └── app.js
├── tests/
│   ├── __init__.py
│   └── test_topo_api.py           # Automated tests for fares, Bandra-Sion rule, non-fabrication, GTFS
├── data/                          # Drop-in directory for operator-supplied GTFS zips & rail CSVs
│   └── .gitkeep
├── requirements.txt
├── .env.example
└── README.md
```

## Extending With a New MMR Provider (e.g., Navi Mumbai Metro or Water Taxi)
1. Add agency metadata in `app/seed/mmr_seed.py` (with official `data_source` provenance).
2. Create a subclass of `TransitProviderAdapter` in `app/providers/`.
3. Register it in `build_default_registry()` inside `app/providers/registry.py`.
4. The comparison engine, `/api/v1/providers`, and frontend provider cards pick it up automatically.

## Future Production Frontend Upgrade (`web/` — Optional When Node.js Is Installed)
```text
web/
├── next.config.ts
├── src/
│   ├── app/                       # Next.js App Router consuming /api/v1
│   ├── components/
│   │   ├── ComparisonMatrix.tsx
│   │   ├── CorridorMap.tsx        # MapLibre GL + verified GeoJSON layers
│   │   ├── MetroStatusPanel.tsx
│   │   └── FareCalculator.tsx
│   └── lib/api-client.ts          # Generated from FastAPI /openapi.json
```
