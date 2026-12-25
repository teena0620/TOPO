# TOPO — API Strategy & Provider Integration Architecture

## API Design Principles
- **Versioned REST API (`/api/v1`)** built on FastAPI with strict Pydantic v2 response contracts and automatic OpenAPI docs at `/docs`.
- **Explicit Provenance Envelope:** Every fare, schedule, line status, and comparison metric is wrapped in a typed status indicating whether it is `verified_official`, `verified_notification`, `derived_from_ingested_feed`, `geodesic_estimate`, `unavailable`, `feed_required`, or `api_required`.
- **Zero Fabrication Policy:** Missing API keys (Ola, Uber, Google/Mappls Routes) or un-imported GTFS feeds return structured `null` metric values with clear `reason` and `integration_hint` fields—never placeholder prices or invented travel times.
- **Currency Standardization:** Every monetary field ends with `_inr` (`NUMERIC` / float rounded to paise or nearest notified rupee slab).

## Endpoint Map (`/api/v1`)

| Domain | Method | Path | Purpose |
| :--- | :--- | :--- | :--- |
| Health | `GET` | `/api/v1/health` | Service status, DB engine, loaded feed counts, configured live adapters |
| Geography | `GET` | `/api/v1/zones` | All MMR zones, districts, auto-rickshaw permit rules, primary agencies |
| Providers | `GET` | `/api/v1/providers` | Extensible provider adapter registry & live integration readiness |
| Lines & Metro | `GET` | `/api/v1/lines` | Rail corridors & Metro lines filterable by mode/agency/status |
| Metro Verifier | `GET` | `/api/v1/metro/status` | Current Metro operational status registry with provenance timestamps |
| Metro Verifier | `POST` | `/api/v1/metro/verify` | Dynamically probe configured official sources & log status changes |
| Metro Admin | `PATCH` | `/api/v1/metro/{line_code}/status` | Record an officially notified phased opening/status change (audited) |
| Fare Rules | `GET` | `/api/v1/fares/rules` | All effective-dated MMR fare rules & BEST distance slabs |
| Fare Calc | `POST` | `/api/v1/fares/calculate` | Compute INR fare for Auto, Kaali-Peeli (Non-AC/AC), and BEST (Non-AC/AC) |
| Comparison | `POST` | `/api/v1/compare` | Multi-modal comparison matrix across all MMR modes for origin → destination |
| Stops Search | `GET` | `/api/v1/stops` | Search ingested rail/metro/bus stops across MMR |
| GTFS Ingestion | `POST` | `/api/v1/ingestion/gtfs` | Upload & validate a real agency GTFS `.zip` feed (BEST, NMMT, TMT, KDMT, MBMT, VVMT, UMT) |
| Rail Matrix | `POST` | `/api/v1/ingestion/rail-stops` | Upload verified suburban railway station CSV (WR, CR, Harbour, Trans-Harbour) |
| Ingestion Log | `GET` | `/api/v1/ingestion/history` | Audit history of imported feeds and validation reports |
| Alerts | `GET` | `/api/v1/alerts` | Official/verified service alerts (mega-blocks, waterlogging, disruptions) |
| Real-time WS | `WS` | `/api/v1/ws/alerts` | Live broadcast channel for newly verified status changes & alerts |

## Pluggable Provider Adapter Strategy

Every MMR transportation mode implements `TransitProviderAdapter` (`app/providers/base.py`):

```python
class TransitProviderAdapter(ABC):
    provider_code: str
    mode: str
    integration_type: str

    def capabilities(self) -> ProviderCapabilities: ...
    async def evaluate_journey(self, ctx: JourneyContext) -> ModeComparisonResult: ...
    async def health_check(self) -> ProviderHealth: ...
```

### How Each Mode Is Integrated

| Mode / Agency | Primary Data Strategy | Fallback When Feed/API Absent |
| :--- | :--- | :--- |
| **Suburban Rail** (`WR`, `CR`, `HR`, `TH`) | Official/community-verified station CSV + distance/fare matrix + schedule GTFS | Explicitly marked `feed_required`; never fabricates departure times or fares |
| **Mumbai Metro** (`MMMOCL`, `MMRDA`) | Dynamic operational status verifier + official fare matrix import + GTFS | Shows verified corridor status metadata; fares/ETAs marked `feed_required` until matrix/feed loaded |
| **BEST Buses** | Official/open GTFS zip ingestion + **verified MMRTA/BEST Non-AC & AC fare slabs** | Fares computed accurately from distance slabs once road/trip distance is provided; schedules marked `feed_required` |
| **NMMT / TMT / KDMT / MBMT / VVMT / UMT** | Agency-specific GTFS zip ingestion (same adapter base class, zero code duplication) | Marked `feed_required` with agency portal link until GTFS is uploaded |
| **Auto Rickshaw** (`MMRTA_AUTO`) | **Verified MMRTA tariff rule** (effective Sep 1, 2026) + **Island City restriction check** (Bandra–Sion boundary) | Live traffic ETA marked `api_required`; regulated INR fare works immediately |
| **Kaali-Peeli Taxi** (`MMRTA_TAXI`) | **Verified MMRTA tariff rule** (Non-AC & AC, effective Sep 1, 2026) | Live traffic ETA marked `api_required`; regulated INR fare works immediately |
| **App-Based Taxis** (`OLA`, `UBER`) | Official partner API credentials via env (`OLA_API_KEY`, `UBER_SERVER_TOKEN`) + optional deep-link launcher | Returns `api_required` with `total_fare_inr: null` — **zero fake surge estimates** |
| **Walking** (`WALK`) | Standard pedestrian distance/time estimate (configurable speed, default `4.8 km/h`) labeled as geometric baseline | Upgradeable to Mappls/OSRM/Valhalla pedestrian routing via `ROUTING_API_PROVIDER` |
| **Mixed-Mode Journeys** | Orchestrator combines verified rail/metro/bus legs + auto/taxi/walk first/last-mile legs when underlying feeds exist | Returns explicit `requires_ingested_feeds` blueprint showing valid MMR interchanges and auto-eligibility per leg |

## Dynamic Operational Status Verification Strategy
Mumbai Metro is expanding in phases (Lines 2B, 4/4A, 6, 9, etc.). Hardcoding static assumptions breaks quickly.
1. Each Metro line has a `source_url` pointing to an official authority portal (MMMOCL / MMRDA).
2. `POST /api/v1/metro/verify` executes non-blocking HTTP probes (strict timeout, optional opt-in via `ENABLE_LIVE_STATUS_PROBES=true` so air-gapped dev works cleanly) to verify reachability and detect notice updates.
3. Because official authority portals publish phased openings as PDF/HTML press releases rather than structured JSON APIs, **automatic status flips are never guessed**—probes log reachability/hash diffs to `transit_line_status_log`, flagging lines for verified confirmation via `PATCH /api/v1/metro/{line_code}/status` (or an operator webhook).

## Environment Configuration for Live Integrations
```env
DATABASE_URL=sqlite:///./topo.db          # Swap to postgresql+asyncpg://... in prod
REDIS_URL=redis://localhost:6379/0                  # Optional caching
ENABLE_LIVE_STATUS_PROBES=false                     # Set true to enable outbound HTTP checks
ROUTING_API_PROVIDER=none                           # none | google_routes | mappls | osrm
ROUTING_API_KEY=
OLA_API_KEY=
UBER_SERVER_TOKEN=
MAX_GTFS_UPLOAD_MB=50
```

## Security, Caching & Rate Limiting
- Strict MIME/zip-slip protection on GTFS uploads (rejects path traversal entries, caps decompressed size).
- Rate limiting via reverse proxy / Redis middleware in production.
- Parameterized SQLAlchemy queries everywhere (no raw string SQL interpolation).
- CORS origin allowlist configured via env variable.
