# TOPO — Data Sources & Integration Coverage Matrix

*Researched and verified before integration. Every API key is stored strictly via environment variables (`.env`) — never committed to source control.*

> **Important Coverage Warning:** Do **not** assume Google Maps Platform, Mappls, or OpenRouteService provide complete Mumbai suburban railway timetables, AC/First/Second-class ticketing tiers, season pass pricing, or exact UTS fares. TOPO verifies coverage per provider and explicitly separates **live/verified data** from **estimates / feed-required gaps**.

---

## Verified Coverage Matrix

| Source / Provider | Role | Real Coverage in MMR | Verified Gaps & Limitations | Env Key(s) Required |
| :--- | :--- | :--- | :--- | :--- |
| **Google Maps Platform (Routes / Geocoding API)** | Road/walk routing, geocoding, basic transit | Strong road routing, traffic, and general transit step directions for WR/CR/Metro/BEST. | **No** intermediate waypoints in `TRANSIT` mode; local train `fare` is frequently `null`/omitted; **no** 1st/2nd/AC/season pass tiers; **no** `"avoid Dadar"` or `"AC local only"` filtering; inconsistent live suburban delays vs CRIS. | `GOOGLE_MAPS_API_KEY`, `ENABLE_EXTERNAL_ROUTING=true` |
| **Mappls (MapmyIndia)** | India geocoding (`eLoc`), road routing, live traffic | Deep Indian address hierarchy, `route_adv`, `route_eta` (live traffic), `route_traffic`, pedestrian routing, distance matrix. | Does **not** provide complete Mumbai suburban rail timetables or UTS fare matrices. | `MAPPLS_API_KEY` |
| **OpenStreetMap + Nominatim** | Open geocoding & base map geography | Free community-mapped roads, stations, landmarks, POIs across MMR. | Public Nominatim strictly enforces **1 req/sec**, requires custom `User-Agent`, bans bulk geocoding. Must cache or self-host via Geofabrik `.osm.pbf` at scale. | `NOMINATIM_USER_AGENT`, `ENABLE_EXTERNAL_GEOCODING=true` |
| **OpenRouteService (ORS)** | Open road & pedestrian routing | Free-tier driving/walking routing (up to 50 waypoints per route, walking up to 6,000 km). | Footpath/sidewalk/skywalk tags are uneven in India — does not guarantee sidewalk safety or monsoon flooding awareness. No public transit schedules. | `ORS_API_KEY` |
| **Mumbai Suburban Railway (WR, CR, Harbour, Trans-Harbour)** | Core rail spine | Official network geography & corridors; UTS operates distance-slab fares. | Indian Railways does **not** routinely publish official machine-readable GTFS feeds or open UTS fare APIs. Requires verified CSV/GTFS ingestion via `/api/v1/ingestion/`. | Local GTFS / CSV upload |
| **Mumbai Metro (MMMOCL / MMRDA / MMRC)** | Rapid AC transit | Official portals publish corridor statuses, phased openings (Lines 2B, 4/4A, 6, 9), Mumbai 1 NCMC & WhatsApp ticketing info. | Phased openings publish via press/CMRS notices rather than structured JSON APIs. Dynamic verifier probes reachability without guessing status flips. | `ENABLE_LIVE_STATUS_PROBES=true` |
| **BEST Bus** | Mumbai city buses | **Verified MMRTA/BEST Non-AC (₹10–₹60) & AC (₹12–₹65) distance slabs** (+₹5/5 km beyond 50 km, +₹2 beyond BMC). Open GTFS feeds exist via community/Mobility Database. | Live bus arrival telemetry (Chalo/BEST RT) requires licensed partner access. | GTFS zip upload |
| **NMMT Bus** | Navi Mumbai buses | Open/community GTFS feeds available on Mobility Database / GitHub (`mumbai-gtfs`). | Official real-time API & machine-readable fare matrix require municipal feed/verification. | GTFS zip upload |
| **TMT, KDMT, MBMT, VVMT, UMT** | Thane, Kalyan-Dombivli, Mira-Bhayandar, Vasai-Virar, Ulhasnagar | TMT & KDMT appear in consolidated community GTFS packages; official municipal apps exist (MBMT Smart Bus, Aapli Bus VVMT, UMT dashboard). | No unified public MMR bus GTFS-RT API. | GTFS zip upload |
| **Mobility Database GTFS Feeds** | Consolidated static transit schedules | Standardized `stops.txt`, `routes.txt`, `trips.txt`, `stop_times.txt` across BEST/NMMT/TMT/KDMT via `mobilitydatabase.org`. | Community-maintained snapshots can lag route changes — always track `checksum_sha256` & `imported_at`. | Upload via `/api/v1/ingestion/gtfs` |
| **TomTom Traffic API** | Real-time traffic flow & incidents | Live segment speeds (`flowSegmentData`), travel times, and incident feeds covering India including Mumbai. | Requires paid/quota API key; never simulated as real-time when absent. | `TOMTOM_API_KEY`, `ENABLE_LIVE_TRAFFIC_API=true` |
| **HERE Traffic API** | Real-time traffic & incidents | Probe-based live traffic speeds and incidents across Indian metros. | Requires API key and quota management. | `HERE_API_KEY`, `ENABLE_LIVE_TRAFFIC_API=true` |
| **Official Regulated Fares (MMRTA / BEST)** | INR fares | **Implemented & verified:** Auto (₹27 / 1.5 km + ₹18.22/km), Kaali-Peeli Non-AC (₹33 + ₹21.90/km), AC (~10% higher), +25% night (00:00–05:00), BEST Non-AC/AC slabs. | Excludes tolls (Sea Link, Atal Setu) and signal waiting charges. | Built-in seeded rules |

---

## Modular Integration Architecture (`app/integrations/`)

All 8 modular services return a typed `IntegrationResult` envelope containing:
- `provider`: active provider name (e.g., `local_alias_db`, `nominatim_osm`, `tomtom_traffic`, `geodesic_estimate`)
- `data_status`: `verified_live` | `derived_from_ingested_feed` | `verified_notification` | `estimated_baseline` | `unavailable`
- `is_realtime`: **`true` ONLY when returned from an actual live external API call** (never `true` for estimates or static data!)
- `confidence`: `high` | `medium` | `low`
- `disclaimer`: explicit human-readable coverage/limitation note
- `fetched_at`: UTC ISO timestamp

### Service Modules
1. `geocoding_service.py` — Local Mumbai alias DB → optional Nominatim (OSM) / Mappls / Google Geocoding
2. `railway_routing_service.py` — Real WR/CR/HR/TH graph + ingested GTFS `stop_times`
3. `metro_routing_service.py` — Operational Metro graph + dynamic registry status check
4. `bus_routing_service.py` — Real ingested BEST/NMMT/TMT/KDMT/MBMT/VVMT/UMT GTFS stops/routes + BEST fare slabs
5. `road_routing_service.py` — Optional OpenRouteService / Mappls / Google Routes → transparent geodesic estimate fallback
6. `fare_service.py` — Verified MMRTA & BEST calculator + honest missing-matrix disclosures for Rail/Metro/other buses
7. `schedule_service.py` — Real imported GTFS `stop_times` lookup (next departures & headway)
8. `traffic_service.py` — Optional TomTom / HERE / Mappls live traffic flow → honest `unavailable` fallback

## Security Guarantee
- All credentials are read strictly via `app/core/config.py` (`pydantic-settings` + `.env`).
- `GET /api/v1/integrations/status` reports only boolean `configured: true/false` — **never** exposing key strings or tokens.
