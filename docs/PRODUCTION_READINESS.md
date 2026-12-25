# TOPO — Production Readiness Report

**Date:** 2026-12-25  
**Automated Verification:** **20/20 tests passing** (`tests/test_topo_api.py` + `tests/test_production_journeys.py`)

---

## 1. Test Journey Verification Summary (8 MMR Scenarios)

All 8 requested journeys were tested programmatically via `POST /api/v1/routes/generate`, `POST /api/v1/recommendations`, and `GET /api/v1/map/layers` in [`tests/test_production_journeys.py`](file:///c:/Users/teena/OneDrive/Documents/TEENA/topo/tests/test_production_journeys.py):

| # | Journey | Alias / Hub Resolution | Auto-Rickshaw Rule | Key Corridor Checks | Polyline & Transfer Parity |
| :-: | :--- | :--- | :--- | :--- | :-: |
| 1 | `Thane → Andheri` | Thane → Andheri | Permitted (both outside Island City) | CR Main ↔ Ghatkopar ↔ Metro L1; road/cab/bus options | PASS |
| 2 | `Dadar → Churchgate` | Dadar → Churchgate | **Restricted** (Island City) | Direct **Western Line** rail + Metro/Taxi/BEST | PASS |
| 3 | `Vashi → CSMT` | Vashi → CSMT | **Restricted** (Island City) | Direct **Harbour Line** rail + Kaali-Peeli/BEST | PASS |
| 4 | `Kharghar → Belapur` | Kharghar → **CBD Belapur** (alias) | Permitted | Short **Harbour/Trans-Harbour** + **Walking** option (4.8 km/h verified) | PASS |
| 5 | `Borivali → Bandra` | Borivali → Bandra | Permitted | Direct **Western Line** + Metro/Bus/Auto/Taxi | PASS |
| 6 | `Ghatkopar → Andheri` | Ghatkopar → Andheri | Permitted | Direct **Metro Line 1 (Blue)** + Auto/Taxi/BEST | PASS |
| 7 | `Panvel → Thane` | Panvel → Thane | Permitted | Direct **Trans-Harbour Line** + Auto/Taxi/BEST | PASS |
| 8 | `Nerul → Vashi` | Nerul → Vashi | Permitted | Direct **Harbour/Trans-Harbour** + Auto/Taxi/BEST | PASS |

Every generated route was asserted for:
- Positive realistic MMR distances (`0 < km < 120`).
- Seamless transfer continuity (`legs[i-1].to_name == legs[i].from_name`).
- Exact corridor membership on real Mumbai tracks (`WR`, `CR`, `HR`, `HR_BR`, `TH`, `METRO_1`, `METRO_2A`, `METRO_3`, `METRO_7`).
- Exact match between polyline start/end coordinates and leg origin/destination coordinates.
- Zero fabricated rail/metro/cab fares (`feed_required` / `api_required`).
- Exact walking baseline duration math (`distance_km / 4.8 * 60`).
- Bounded recommendation scores (`Comfort 0–10`, `Reliability 0–10`, `Overall 0–100`) across all 5 categories.

---

## 2. Bugs Found & Fixed During Audit

1. **Cost-scoring bias on partial-verified routes** (`app/services/recommendation_engine.py`): Previously, a ₹0 walking leg + unpriced rail/metro leg had `verified_fare_subtotal_inr = 0.0`, causing `cost_weight = 1.0` to rank `Metro + Walking` above `BEST Non-AC`. Fixed so only `complete_verified` fares receive the low-fare bonus.
2. **0-1 BFS branch-overlay precedence** (`app/services/route_engine.py`): `Andheri → Bandra` selected `HR_BR` ahead of `WR` due to `appendleft` insertion order. Replaced with deterministic `heapq` Dijkstra prioritizing mainline corridors (`WR`, `CR`, `METRO_*`).
3. **CORS wildcard + `allow_credentials=True`** (`app/main.py`): Fixed so `allow_credentials` is disabled automatically when `CORS_ORIGINS="*"`.
4. **Missing security headers & favicon 404** (`app/main.py`): Added `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `/favicon.ico` (`204`), and startup warning when `APP_ENV=production` lacks `JWT_SECRET_KEY`.
5. **Deprecated SQLAlchemy `.query().get()`** (`app/api/v1/endpoints_map.py`): Upgraded to SQLAlchemy 2.0 `db.get()`.
6. **Unused `<datalist>` element** (`app/static/index.html`): Removed after replacing with custom accessible alias autocomplete.
7. **Incomplete `requirements.txt`**: Added `bcrypt`, `PyJWT`, and `email-validator`.
8. **Unclosed SQLite test pool warnings**: Added `engine.dispose()` in test `tearDownClass`.

---

## 3. Desktop & Mobile Responsive Layout Audit

Verified across CSS breakpoints in `app/static/styles.css`:
- **Desktop (`> 960px`):** Two-column hero with collage, 1.55fr/1fr side-by-side interactive MMR map & Journey Timeline, 5-column Smart Picks grid, 7-column monthly commute calculator row.
- **Tablet (`≤ 960px`):** Hero stacks cleanly, About card stacks, Map/Timeline stacks (`#mmr-map` adjusts to `360px` height; timeline expands without double scroll trapping).
- **Compact (`≤ 860px`):** Monthly calculator rows and issue report grid stack single-column with full-width tap targets.
- **Mobile (`≤ 720px`):** Hamburger drawer navigation (`aria-expanded`), single-column search inputs with centered swap button, single-column metric cells.
- **Accessibility:** Skip-to-content link, semantic landmarks (`<header>`, `<nav>`, `<main>`, `<aside>`, `<footer>`), `aria-live` dynamic result regions, keyboard-accessible modal (`Escape` + focus return), high-contrast `:focus-visible` outlines, descriptive `alt` text on all 4 generated images.

*Note:* Visual screenshot verification in a live headless browser was not run in this terminal-only session; perform one quick manual pass on Chrome DevTools mobile/desktop presets before public launch.

---

## 4. Known API Limitations & External Data Dependencies

To remain strictly honest before going live to real commuters:
- **Suburban Rail & Metro Timetables / Fares:** Not publicly available as an open live JSON API. Import verified GTFS zips / station CSVs via `/api/v1/ingestion/*` to unlock exact `duration_min`, `waiting_time_min`, and station-pair fares.
- **Live Road Traffic & ETAs:** Requires `ENABLE_LIVE_TRAFFIC_API=true` + `TOMTOM_API_KEY` or `HERE_API_KEY`, and `ENABLE_EXTERNAL_ROUTING=true` + `ORS_API_KEY` / `MAPPLS_API_KEY` / `GOOGLE_MAPS_API_KEY`.
- **App Cabs (Ola / Uber):** Require licensed partner API keys (`OLA_API_KEY` / `UBER_SERVER_TOKEN`).
- **Crowding & Monsoon Alerts:** Populate organically via verified `crowding_reports` and `service_alerts` feeds (never assumed empty or clear).
- **Production Auth Secret:** Always set a strong random `JWT_SECRET_KEY` and restrict `CORS_ORIGINS` before deploying publicly.
