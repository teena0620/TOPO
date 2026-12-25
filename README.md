# TOPO

Multi-modal transportation comparison, mapping, recommendation, and commuter dashboard platform exclusively designed for the **Mumbai Metropolitan Region (MMR)**. All monetary values are in **INR (`₹`)**.

> **Strict Data Integrity:** TOPO never fabricates train schedules, bus timetables, station-pair rail/metro fares, Ola/Uber dynamic prices, crowding readings, or live traffic ETAs. Missing feeds and API keys return explicit `feed_required`, `api_required`, or `unavailable` provenance markers.

---

## Features
- **Editorial Brand UI:** Warm `#F7F5F0` palette with Navy/Pink/Purple/Green/Blue accents, bespoke Mumbai metro/street photography & hand-drawn commuter illustration banner, fully responsive with accessible navigation and keyboard modal controls.
- **Mumbai-Specific Location Search & Aliases:** Railway stations, operational Metro stations, localities, colleges, offices, hospitals, malls, landmarks, and ingested BEST/NMMT/other GTFS bus stops — supporting `CSMT`/`CST`/`VT`, `Mumbai Central`/`Bombay Central`, `Dadar East`/`Dadar West`, `Vashi Railway Station`, `CBD Belapur`/`Belapur`, `IIT-B`, `KEM Parel`, `High Street Phoenix`, `CSMIA`, and fuzzy typo tolerance.
- **Multi-Modal Route Generation (`POST /api/v1/routes/generate`):** Generates feasible journeys over the real MMR corridor graph (`WR`, `CR`, `HR`, `HR_BR`, `TH`, `METRO_1`, `METRO_2A`, `METRO_3`, `METRO_7`) including direct, `Train + Auto`, `Train + Metro`, `Metro + Walk`, `Bus + Train`, and `Train + Metro + Auto`, with automatic GTFS `stop_times` schedule lookup when imported.
- **Interactive MMR Map & Journey Timeline (`GET /api/v1/map/layers`):** Leaflet map covering Mumbai, Navi Mumbai, Thane, and wider MMR with layer toggles, region jumps, origin/destination pins, interchange markers, alternative routes in distinct colors, and clickable leg-by-leg instructions.
- **Intelligent Recommendation Engine (`POST /api/v1/recommendations`):** Five categories (**Cheapest**, **Fastest**, **Most Comfortable**, **Most Reliable**, **Best Overall**) with **Comfort (0–10)**, **Reliability (0–10)**, **Overall (0–100)**, custom preference sliders, Mumbai-specific peak/interchange/alert checks, explanations, data sources, update times, and confidence levels.
- **Verified INR Fare Engine (`POST /api/v1/fares/calculate`):** MMRTA Auto-Rickshaw & Kaali-Peeli Non-AC/AC notifications (effective `2026-09-01`, +25% night `00:00–05:00`), Island City auto-rickshaw restriction south of Bandra/Mahim and Sion, and BEST Non-AC/AC distance slabs (+₹5/5 km beyond 50 km, +₹2 cross-BMC surcharge).
- **Modular Data Integrations (`app/integrations/`):** Separate services for Geocoding, Railway, Metro, Bus, Road/Walk Routing, Fare, Schedule, and Traffic — all reporting honest `is_realtime` flags.
- **Personalized Commuter Dashboard & Monthly Calculator:** Anonymous-friendly route search, commute shortcuts, monthly expenditure calculator, shareable URLs, and issue reporting — plus optional bcrypt + JWT accounts for saved Home/Office/College/Stations, frequent journeys, opt-in recent searches, JSON data export, and permanent account deletion.

---

## Architecture & Docs
- [Project Roadmap](docs/ROADMAP.md)
- [Database Architecture & ERD](docs/DATABASE_ARCHITECTURE.md)
- [Production PostgreSQL + PostGIS DDL](docs/database_schema.sql)
- [API Strategy & Provider Adapters](docs/API_STRATEGY.md)
- [Data Sources & Integration Coverage Matrix](docs/DATA_INTEGRATIONS.md)
- [Production Readiness Audit Report](docs/PRODUCTION_READINESS.md)
- [Folder Structure](docs/FOLDER_STRUCTURE.md)

---

## Local Setup (Zero External Services Needed)

```powershell
# 1. Install dependencies
python -m pip install -r requirements.txt

# 2. (Optional) Create local environment config
Copy-Item .env.example .env

# 3. Start the server (auto-creates SQLite DB & seeds verified MMR data)
python -m uvicorn app.main:app --reload --port 8000
```

Open:
- **Web App:** `http://localhost:8000/`
- **Interactive OpenAPI Docs:** `http://localhost:8000/docs`
- **Health Check:** `http://localhost:8000/api/v1/health`

---

## Environment Configuration (`.env`)

All secrets are loaded strictly from environment variables (never hardcoded):

| Variable | Purpose | Default |
| :--- | :--- | :--- |
| `APP_ENV` | `development` or `production` | `development` |
| `DATABASE_URL` | SQLite (dev) or PostgreSQL/PostGIS URL (prod) | `sqlite:///./topo.db` |
| `JWT_SECRET_KEY` | Strong random 32+ char secret for JWT tokens (required in prod) | ephemeral dev secret |
| `CORS_ORIGINS` | Comma-separated allowed origins (avoid `*` in prod) | `*` |
| `ENABLE_LIVE_STATUS_PROBES` | Enable outbound HTTP checks on official Metro portals | `false` |
| `ENABLE_EXTERNAL_GEOCODING` | Enable Mappls / Google / OSM Nominatim geocoding | `false` |
| `ENABLE_EXTERNAL_ROUTING` | Enable OpenRouteService / Google Routes API | `false` |
| `ENABLE_LIVE_TRAFFIC_API` | Enable TomTom / HERE live traffic flow | `false` |
| `GOOGLE_MAPS_API_KEY` | Google Maps Platform key | `""` |
| `MAPPLS_API_KEY` | Mappls (MapmyIndia) REST access token | `""` |
| `ORS_API_KEY` | OpenRouteService key | `""` |
| `TOMTOM_API_KEY` | TomTom Traffic API key | `""` |
| `HERE_API_KEY` | HERE Traffic API key | `""` |
| `NOMINATIM_USER_AGENT` | Custom User-Agent identifying your app (required by OSM) | placeholder |
| `OLA_API_KEY` / `UBER_SERVER_TOKEN` | Licensed ride-hail partner APIs | `""` |

---

## Production Database Setup (PostgreSQL 16 + PostGIS 3.4)

1. Provision PostgreSQL 16 with PostGIS 3.4.
2. Apply [`docs/database_schema.sql`](docs/database_schema.sql):
   ```bash
   psql "$DATABASE_URL" -f docs/database_schema.sql
   ```
3. Set `DATABASE_URL=postgresql://user:pass@host:5432/topo` in `.env` and start the app (reference MMR zones, agencies, lines, locations, aliases, and verified fare rules seed idempotently on startup).

---

## Docker Production Deployment

```bash
cp .env.example .env
# Edit .env: set strong POSTGRES_PASSWORD, JWT_SECRET_KEY, and explicit CORS_ORIGINS
docker compose up -d --build
```

Verify health:
```bash
curl http://localhost:8000/api/v1/health
```

---

## Ingesting Real GTFS & Rail Data
- **Municipal Bus GTFS (BEST, NMMT, TMT, KDMT, MBMT, VVMT, UMT):** Upload `.zip` packages from Mobility Database or official agencies via `POST /api/v1/ingestion/gtfs` (or the **Providers & GTFS** UI tab).
- **Suburban Rail Stations CSV:** Upload `external_stop_id,name,lat,lon,station_code,zone_code` via `POST /api/v1/ingestion/rail-stops`.

---

## Testing

```powershell
python -m unittest discover -s tests -v
```
Runs **20 automated tests** covering:
- All **8 MMR journey scenarios** (`Thane → Andheri`, `Dadar → Churchgate`, `Vashi → CSMT`, `Kharghar → Belapur`, `Borivali → Bandra`, `Ghatkopar → Andheri`, `Panvel → Thane`, `Nerul → Vashi`).
- Alias search, GTFS ingestion & zip-slip security, real schedule lookup, map polylines, MMRTA/BEST fare math, Island City auto restrictions, intelligent recommendations, auth/bcrypt/JWT, cross-user IDOR isolation, privacy controls, and monthly expenditure calculator.

---

## Known API Limitations
- Google Maps Platform, Mappls, and OpenRouteService do **not** provide complete Mumbai suburban rail UTS fare tiers (1st/2nd/AC/passes).
- Live rail/metro/bus timetables and crowding require real GTFS feeds and verified `crowding_reports`.
- Road traffic & cab quotes require licensed external API keys (`TOMTOM_API_KEY`, `HERE_API_KEY`, `OLA_API_KEY`, `UBER_SERVER_TOKEN`).
