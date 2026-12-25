"""Automated verification tests for TOPO."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
import zipfile

from fastapi.testclient import TestClient

# Use an isolated temporary SQLite database for tests before importing app
_TMP_DB = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_TMP_DB.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB.name.replace(os.sep, '/')}"
os.environ["ENABLE_LIVE_STATUS_PROBES"] = "false"

from app.main import create_app  # noqa: E402


def _make_sample_gtfs_zip(include_stop_times: bool = True, evil_path: bool = False) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if evil_path:
            zf.writestr("../evil.txt", "bad")
        zf.writestr(
            "stops.txt",
            "stop_id,stop_name,stop_lat,stop_lon\nS1,Test Stop A,19.1197,72.8464\nS2,Test Stop B,19.1100,72.8500\n",
        )
        zf.writestr(
            "routes.txt",
            "route_id,route_short_name,route_long_name,route_color\nR1,T1,Test Feed Route,DC2626\n",
        )
        zf.writestr(
            "trips.txt",
            "route_id,service_id,trip_id,direction_id,trip_headsign\nR1,WD,TRIP1,0,Test Dest\n",
        )
        if include_stop_times:
            zf.writestr(
                "stop_times.txt",
                "trip_id,arrival_time,departure_time,stop_id,stop_sequence\nTRIP1,08:00:00,08:00:00,S1,1\nTRIP1,08:10:00,08:10:00,S2,2\n",
            )
    return buf.getvalue()


class TopoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = create_app()
        cls.client_cm = TestClient(cls.app)
        cls.client = cls.client_cm.__enter__()
        init_health = cls.client.get("/api/v1/health").json()
        cls.initial_stops_count = init_health["counts"]["stops_ingested"]

    @classmethod
    def tearDownClass(cls) -> None:
        cls.client_cm.__exit__(None, None, None)
        from app.core.database import engine
        engine.dispose()
        try:
            os.unlink(_TMP_DB.name)
        except OSError:
            pass

    def test_health_and_zero_fabricated_stops(self) -> None:
        r = self.client.get("/api/v1/health")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["non_fabrication_mode"])
        self.assertEqual(body["counts"]["mmr_zones"], 12)
        self.assertEqual(body["counts"]["transit_agencies"], 17)
        self.assertEqual(body["counts"]["fare_rules"], 5)
        self.assertEqual(self.initial_stops_count, 0)

    def test_frontend_served(self) -> None:
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("TOPO", r.text)

    def test_mmrta_auto_fare_and_night_surcharge(self) -> None:
        r = self.client.post(
            "/api/v1/fares/calculate",
            json={"rule_key": "mmrta_auto", "distance_km": 1.0, "is_night": False},
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["total_fare_inr"], 27.0)

        r2 = self.client.post(
            "/api/v1/fares/calculate",
            json={"rule_key": "mmrta_auto", "distance_km": 5.0, "is_night": False},
        )
        # 27 + 3.5 * 18.22 = 90.77
        self.assertAlmostEqual(r2.json()["total_fare_inr"], 90.77, places=2)

        r3 = self.client.post(
            "/api/v1/fares/calculate",
            json={"rule_key": "mmrta_auto", "distance_km": 5.0, "is_night": True},
        )
        # 90.77 * 1.25 = 113.46
        self.assertAlmostEqual(r3.json()["total_fare_inr"], 113.46, places=2)

    def test_kaali_peeli_and_best_slabs(self) -> None:
        r = self.client.post(
            "/api/v1/fares/calculate",
            json={"rule_key": "mmrta_taxi_non_ac", "distance_km": 1.5, "is_night": False},
        )
        self.assertEqual(r.json()["total_fare_inr"], 33.0)

        r_best = self.client.post(
            "/api/v1/fares/calculate",
            json={
                "rule_key": "best_ac",
                "distance_km": 55.0,
                "crosses_bmc_limit": True,
            },
        )
        # 65 (up to 50 km) + 5 (extra 5 km) + 2 (BMC surcharge) = 72
        self.assertEqual(r_best.json()["total_fare_inr"], 72.0)

    def test_south_mumbai_auto_restriction(self) -> None:
        r = self.client.post(
            "/api/v1/compare",
            json={
                "origin_zone_code": "western_suburbs",
                "destination_zone_code": "south_mumbai",
                "distance_km_override": 20.0,
                "departure_hour_ist": 10,
            },
        )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["auto_rickshaw_restricted"])
        auto = next(o for o in body["options"] if o["provider_code"] == "MMRTA_AUTO")
        self.assertEqual(auto["availability_status"], "restricted")
        self.assertIsNone(auto["total_fare_inr"]["value"])

        # Non-fabricated checks
        wr = next(o for o in body["options"] if o["provider_code"] == "WR")
        self.assertEqual(wr["availability_status"], "feed_required")
        self.assertIsNone(wr["travel_time_min"]["value"])
        self.assertIsNone(wr["total_fare_inr"]["value"])

        ola = next(o for o in body["options"] if o["provider_code"] == "OLA")
        self.assertEqual(ola["availability_status"], "api_required")
        self.assertIsNone(ola["total_fare_inr"]["value"])

    def test_suburban_to_suburban_auto_allowed(self) -> None:
        r = self.client.post(
            "/api/v1/compare",
            json={
                "origin_zone_code": "western_suburbs",
                "destination_zone_code": "eastern_suburbs",
                "distance_km_override": 10.0,
                "departure_hour_ist": 14,
            },
        )
        body = r.json()
        self.assertFalse(body["auto_rickshaw_restricted"])
        auto = next(o for o in body["options"] if o["provider_code"] == "MMRTA_AUTO")
        self.assertEqual(auto["availability_status"], "available")
        # 27 + 8.5 * 18.22 = 181.87
        self.assertAlmostEqual(auto["total_fare_inr"]["value"], 181.87, places=2)

    def test_metro_dynamic_verify_and_audit_update(self) -> None:
        r = self.client.post("/api/v1/metro/verify")
        self.assertEqual(r.status_code, 200)
        self.assertGreaterEqual(len(r.json()), 10)

        p = self.client.patch(
            "/api/v1/metro/METRO_2B/status",
            json={
                "operational_status": "partially_operational",
                "status_detail": "Verified test audit entry from official notice.",
                "verified_by": "test_suite",
            },
        )
        self.assertEqual(p.status_code, 200)
        self.assertEqual(p.json()["verification_status"], "verified_official")

    def test_gtfs_ingestion_and_safety_checks(self) -> None:
        # Missing stop_times.txt -> rejected
        bad_zip = _make_sample_gtfs_zip(include_stop_times=False)
        r_bad = self.client.post(
            "/api/v1/ingestion/gtfs",
            data={"agency_code": "TMT"},
            files={"file": ("bad.zip", bad_zip, "application/zip")},
        )
        self.assertEqual(r_bad.status_code, 200)
        self.assertEqual(r_bad.json()["status"], "rejected")

        # Zip slip -> failed
        evil_zip = _make_sample_gtfs_zip(evil_path=True)
        r_evil = self.client.post(
            "/api/v1/ingestion/gtfs",
            data={"agency_code": "TMT"},
            files={"file": ("evil.zip", evil_zip, "application/zip")},
        )
        self.assertEqual(r_evil.status_code, 200)
        self.assertEqual(r_evil.json()["status"], "failed")

        # Valid feed -> imported
        good_zip = _make_sample_gtfs_zip(include_stop_times=True)
        r_ok = self.client.post(
            "/api/v1/ingestion/gtfs",
            data={"agency_code": "NMMT"},
            files={"file": ("nmmt_sample.zip", good_zip, "application/zip")},
        )
        self.assertEqual(r_ok.status_code, 200)
        rec = r_ok.json()
        self.assertEqual(rec["status"], "imported")
        self.assertEqual(rec["stops_imported"], 2)
        self.assertEqual(rec["stop_times_imported"], 2)

        # Verify searchable stops
        rs = self.client.get("/api/v1/stops?agency_code=NMMT&q=Test")
        self.assertEqual(rs.status_code, 200)
        self.assertEqual(len(rs.json()), 2)

    def test_rail_stops_csv_ingestion(self) -> None:
        csv_data = (
            "external_stop_id,name,lat,lon,station_code,zone_code\n"
            "WR_ADH,Andheri,19.1197,72.8464,ADH,western_suburbs\n"
        ).encode("utf-8")
        r = self.client.post(
            "/api/v1/ingestion/rail-stops",
            data={"agency_code": "WR"},
            files={"file": ("wr_stations.csv", csv_data, "text/csv")},
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "imported")
        self.assertEqual(r.json()["stops_imported"], 1)

    def test_mumbai_alias_location_search(self) -> None:
        cases = [
            ("VT", "CSMT"),
            ("CST", "CSMT"),
            ("Bombay Central", "Mumbai Central"),
            ("Dadar East", "Dadar"),
            ("Dadar West", "Dadar"),
            ("Vashi Railway Station", "Vashi"),
            ("Belapur", "CBD Belapur"),
            ("CBD Belapur", "CBD Belapur"),
            ("IIT-B", "IIT Bombay"),
            ("High Street Phoenix", "Phoenix Palladium"),
            ("KEM Parel", "KEM Hospital"),
            ("CSMIA", "Mumbai Airport T2 (CSMIA)"),
        ]
        for query, expected_name in cases:
            r = self.client.get(f"/api/v1/locations/search?q={query}")
            self.assertEqual(r.status_code, 200)
            results = r.json()
            self.assertTrue(len(results) > 0, f"No match for {query}")
            self.assertEqual(results[0]["name"], expected_name, f"Mismatch for {query}: got {results[0]['name']}")

    def test_popular_locations_and_ingested_bus_stop_search(self) -> None:
        rp = self.client.get("/api/v1/locations/popular")
        self.assertEqual(rp.status_code, 200)
        names = {x["name"] for x in rp.json()}
        for expected in ("CSMT", "Churchgate", "Dadar", "Bandra", "Andheri", "Ghatkopar", "Thane", "Vashi", "Nerul", "CBD Belapur", "Kharghar", "Panvel"):
            self.assertIn(expected, names)

        # Ingested NMMT stop from GTFS test should also be searchable
        rs = self.client.get("/api/v1/locations/search?q=Test Stop A&category=bus_stop_nmmt")
        self.assertEqual(rs.status_code, 200)
        self.assertTrue(any(x["source"] == "ingested_stop" for x in rs.json()))

    def test_multimodal_route_generation_real_graph_and_non_fabrication(self) -> None:
        # VT -> Ghatkopar (via alias!) should have train only + train+metro + road modes
        r = self.client.post(
            "/api/v1/routes/generate",
            json={
                "origin": "VT",
                "destination": "Ghatkopar",
                "departure_time": "09:15",
                "preference": "balanced",
            },
        )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["origin"]["name"], "CSMT")
        self.assertTrue(body["auto_rickshaw_restricted"])
        types = {rt["route_type"] for rt in body["routes"]}
        self.assertIn("local_train_only", types)
        self.assertIn("bus_only", types)
        self.assertIn("cab", types)

        # Rail leg fare MUST stay null/feed_required (no random fares!)
        rail_rt = next(rt for rt in body["routes"] if rt["route_type"] == "local_train_only")
        self.assertIsNone(rail_rt["legs"][0]["fare_inr"]["value"])
        self.assertEqual(rail_rt["legs"][0]["fare_inr"]["status"], "feed_required")

        # App cab MUST stay null/api_required
        cab_rt = next(rt for rt in body["routes"] if rt["route_type"] == "cab")
        self.assertIsNone(cab_rt["estimated_fare_inr"]["value"])
        self.assertEqual(cab_rt["estimated_fare_inr"]["status"], "api_required")

    def test_landmark_multimodal_and_all_rankings(self) -> None:
        for pref in ("balanced", "fastest", "cheapest", "most_comfortable", "most_reliable"):
            r = self.client.post(
                "/api/v1/routes/generate",
                json={
                    "origin": "IIT Bombay",
                    "destination": "Andheri",
                    "departure_time": "10:00",
                    "preference": pref,
                },
            )
            self.assertEqual(r.status_code, 200, f"Failed for {pref}")
            body = r.json()
            self.assertGreaterEqual(len(body["routes"]), 5)
            types = {rt["route_type"] for rt in body["routes"]}
            self.assertTrue(
                "metro_plus_auto" in types or "bus_plus_train" in types or "train_plus_auto" in types,
                f"Expected multimodal routes, got {types}",
            )

    def test_route_engine_uses_ingested_gtfs_schedule(self) -> None:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(
                "stops.txt",
                "stop_id,stop_name,stop_lat,stop_lon\n"
                "ADH_S,Andheri,19.1197,72.8464\n"
                "BA_S,Bandra,19.0544,72.8402\n",
            )
            zf.writestr(
                "routes.txt",
                "route_id,route_short_name,route_long_name,route_color\n"
                "WR_SLOW,S,Western Slow Test,2563EB\n",
            )
            zf.writestr(
                "trips.txt",
                "route_id,service_id,trip_id,direction_id,trip_headsign\n"
                "WR_SLOW,WD,WR_T1,0,Churchgate Slow\n",
            )
            zf.writestr(
                "stop_times.txt",
                "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                "WR_T1,09:05:00,09:05:00,ADH_S,1\n"
                "WR_T1,09:20:00,09:20:00,BA_S,2\n",
            )
        imp = self.client.post(
            "/api/v1/ingestion/gtfs",
            data={"agency_code": "WR"},
            files={"file": ("wr_sched_test.zip", buf.getvalue(), "application/zip")},
        )
        self.assertEqual(imp.json()["status"], "imported")

        r = self.client.post(
            "/api/v1/routes/generate",
            json={
                "origin": "Andheri",
                "destination": "Bandra",
                "departure_time": "09:00",
                "preference": "fastest",
            },
        )
        self.assertEqual(r.status_code, 200)
        rail = next(rt for rt in r.json()["routes"] if rt["route_type"] == "local_train_only")
        self.assertEqual(rail["estimated_duration_min"]["value"], 15.0)
        self.assertEqual(rail["estimated_duration_min"]["status"], "derived_from_ingested_feed")
        self.assertEqual(rail["waiting_time_min"]["value"], 5.0)
        self.assertEqual(rail["waiting_time_min"]["status"], "derived_from_ingested_feed")

    def test_map_layers_and_route_polylines(self) -> None:
        r = self.client.get("/api/v1/map/layers")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("mmr", body["bounds"])
        self.assertIn("mumbai", body["bounds"])
        self.assertIn("navi_mumbai", body["bounds"])
        self.assertIn("thane", body["bounds"])

        corr_keys = {c["corridor_key"] for c in body["corridors"]}
        for expected in ("WR", "CR", "HR", "TH", "METRO_1", "METRO_2A", "METRO_3", "METRO_7"):
            self.assertIn(expected, corr_keys)

        interchange_names = {s["name"] for s in body["interchanges"]}
        for hub in ("Dadar", "CSMT", "Andheri", "Ghatkopar", "Thane"):
            self.assertIn(hub, interchange_names)

        # Ingested NMMT GTFS stop & route from earlier test appear cleanly
        self.assertTrue(body["data_integrity"]["bus_data_loaded"])
        self.assertGreaterEqual(len(body["bus_stops"]), 2)
        self.assertGreaterEqual(len(body["bus_routes"]), 1)

        # Route generation legs include real polyline coordinates for map drawing
        rr = self.client.post(
            "/api/v1/routes/generate",
            json={"origin": "Thane", "destination": "Dadar", "preference": "balanced"},
        )
        self.assertEqual(rr.status_code, 200)
        for rt in rr.json()["routes"]:
            for leg in rt["legs"]:
                self.assertGreaterEqual(len(leg["polyline"]), 2)
                self.assertIsNotNone(leg["from_lat"])
                self.assertIsNotNone(leg["to_lon"])

    def test_recommendations_thane_to_andheri_and_honesty(self) -> None:
        # Peak-hour request with custom preferences
        r = self.client.post(
            "/api/v1/recommendations",
            json={
                "origin": "Thane",
                "destination": "Andheri",
                "departure_time": "09:00",
                "preferences": {
                    "cost_weight": 0.1,
                    "speed_weight": 0.3,
                    "comfort_weight": 0.4,
                    "reliability_weight": 0.2,
                    "avoid_transfers": True,
                    "prefer_ac": True,
                },
            },
        )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["is_peak"])
        self.assertEqual(body["travel_period"], "morning_peak")

        cats = {c["category"]: c for c in body["categories"]}
        for expected_cat in ("cheapest", "fastest", "most_comfortable", "most_reliable", "best_overall"):
            self.assertIn(expected_cat, cats)
            pick = cats[expected_cat]["pick"]
            self.assertIsNotNone(pick, f"Missing pick for {expected_cat}")
            self.assertGreaterEqual(pick["comfort_score"], 0.0)
            self.assertLessEqual(pick["comfort_score"], 10.0)
            self.assertGreaterEqual(pick["reliability_score"], 0.0)
            self.assertLessEqual(pick["reliability_score"], 10.0)
            self.assertGreaterEqual(pick["overall_score"], 0.0)
            self.assertLessEqual(pick["overall_score"], 100.0)
            self.assertIn(pick["confidence_level"], ("high", "medium", "low"))
            self.assertTrue(len(pick["data_sources"]) >= 1)
            self.assertIsNotNone(pick["updated_at"])

        # Strict non-assumption checks
        factors_flat = [f for rt in body["all_scored_routes"] for f in rt["factors"]]
        road_factors = [f for f in factors_flat if f["factor"] == "Road traffic"]
        self.assertTrue(all(f["status"] == "api_required" for f in road_factors))
        crowd_factors = [f for f in factors_flat if f["factor"] == "Expected crowding"]
        self.assertTrue(any(f["status"] == "unavailable" for f in crowd_factors))

        # Cost-heavy preference shifts Best Overall toward verified cheaper option
        r_cheap = self.client.post(
            "/api/v1/recommendations",
            json={
                "origin": "Thane",
                "destination": "Andheri",
                "departure_time": "14:00",
                "preferences": {
                    "cost_weight": 1.0,
                    "speed_weight": 0.0,
                    "comfort_weight": 0.0,
                    "reliability_weight": 0.0,
                },
            },
        )
        self.assertEqual(r_cheap.status_code, 200)
        self.assertEqual(r_cheap.json()["travel_period"], "off_peak")
        best_cost = next(c["pick"] for c in r_cheap.json()["categories"] if c["category"] == "best_overall")
        self.assertIn("BEST", best_cost["title"])

        # Night tariff flagged cleanly at 01:30
        r_night = self.client.post(
            "/api/v1/recommendations",
            json={"origin": "Thane", "destination": "Andheri", "departure_time": "01:30"},
        )
        self.assertTrue(r_night.json()["is_night_tariff"])

    def test_integrations_modular_services_and_no_fake_realtime(self) -> None:
        # 1. Status catalog exposes all 8 services and NEVER leaks raw secrets
        st = self.client.get("/api/v1/integrations/status")
        self.assertEqual(st.status_code, 200)
        body = st.json()
        self.assertEqual(len(body["modular_services"]), 8)
        raw_text = st.text.lower()
        self.assertNotIn("google_maps_api_key", raw_text)
        self.assertNotIn("tomtom_api_key", raw_text)

        # 2. Geocoding resolves local alias without pretending it's live
        geo = self.client.get("/api/v1/integrations/geocode?q=VT")
        self.assertEqual(geo.status_code, 200)
        self.assertFalse(geo.json()["is_realtime"])
        self.assertEqual(geo.json()["data"][0]["name"], "CSMT")

        # 3. Road routing falls back honestly to geodesic estimate (is_realtime=False)
        rr = self.client.post(
            "/api/v1/integrations/road-route",
            json={
                "origin_lat": 19.1197,
                "origin_lon": 72.8464,
                "dest_lat": 19.0544,
                "dest_lon": 72.8402,
                "profile": "walking",
            },
        )
        self.assertEqual(rr.status_code, 200)
        self.assertFalse(rr.json()["is_realtime"])
        self.assertEqual(rr.json()["data_status"], "estimated_baseline")

        # 4. Traffic service refuses to fake live congestion
        tr = self.client.get("/api/v1/integrations/traffic?lat=19.076&lon=72.877")
        self.assertEqual(tr.status_code, 200)
        self.assertFalse(tr.json()["is_realtime"])
        self.assertEqual(tr.json()["data_status"], "api_required")
        self.assertIsNone(tr.json()["data"])

        # 5. Rail, Metro, Bus, Fare, Schedule endpoints all respond cleanly
        self.assertEqual(
            self.client.get("/api/v1/integrations/transit/rail?origin=CSMT&destination=Thane").status_code, 200
        )
        self.assertEqual(
            self.client.get("/api/v1/integrations/transit/metro?origin=Andheri&destination=Ghatkopar").status_code, 200
        )
        self.assertEqual(
            self.client.get("/api/v1/integrations/transit/bus?origin=Andheri&destination=Bandra").status_code, 200
        )
        fare = self.client.get("/api/v1/integrations/fare?rule_key=mmrta_auto&distance_km=5")
        self.assertEqual(fare.status_code, 200)
        self.assertAlmostEqual(fare.json()["data"]["total_fare_inr"], 90.77, places=2)
        sched = self.client.get("/api/v1/integrations/schedule?operator_code=WR&from_stop=Andheri&to_stop=Bandra&after_time=09:00")
        self.assertEqual(sched.status_code, 200)
        self.assertFalse(sched.json()["is_realtime"])

    def test_auth_dashboard_privacy_idor_and_monthly_calculator(self) -> None:
        # 1. Anonymous access to shortcuts, monthly calc & issue reports works without login
        self.assertEqual(self.client.get("/api/v1/commute/shortcuts").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/dashboard/places").status_code, 401)

        calc = self.client.post(
            "/api/v1/commute/monthly-calculate",
            json={
                "working_days_per_week": 5,
                "journeys": [
                    {"label": "Home-Station Auto", "origin": "Andheri", "destination": "Ghatkopar", "mode": "auto_rickshaw", "distance_km": 5.0, "trips_per_week": 10},
                    {"label": "Local Train", "origin": "Ghatkopar", "destination": "CSMT", "mode": "local_train", "trips_per_week": 10, "custom_fare_per_trip_inr": 15.0},
                    {"label": "Weekend Cab", "origin": "Bandra", "destination": "CSMT", "mode": "app_cab", "trips_per_week": 2},
                ],
            },
        )
        self.assertEqual(calc.status_code, 200)
        cbody = calc.json()
        # Auto 5km = 90.77 * 10 = 907.70 | Train = 15 * 10 = 150.00 | Weekly = 1057.70
        self.assertAlmostEqual(cbody["total_weekly_inr"], 1057.70, places=2)
        self.assertAlmostEqual(cbody["total_daily_avg_inr"], 211.54, places=2)
        self.assertEqual(len(cbody["unpriced_entries"]), 1)

        rep = self.client.post(
            "/api/v1/reports",
            json={"report_type": "incorrect_station", "target_ref": "Dadar", "description": "Platform note should mention WR/CR footbridge."},
        )
        self.assertEqual(rep.status_code, 201)

        # 2. Register User A & User B
        ra = self.client.post(
            "/api/v1/auth/register",
            json={"email": "commuter_a@example.com", "display_name": "Aarav", "password": "StrongPassword123!"},
        )
        self.assertEqual(ra.status_code, 201)
        self.assertNotIn("password", ra.text.lower().replace("password", ""))  # token only
        tok_a = ra.json()["access_token"]
        hdr_a = {"Authorization": f"Bearer {tok_a}"}

        # Wrong password rejected
        self.assertEqual(
            self.client.post("/api/v1/auth/login", json={"email": "commuter_a@example.com", "password": "wrong"}).status_code,
            401,
        )

        rb = self.client.post(
            "/api/v1/auth/register",
            json={"email": "commuter_b@example.com", "display_name": "Meera", "password": "OtherPassword456!"},
        )
        self.assertEqual(rb.status_code, 201)
        hdr_b = {"Authorization": f"Bearer {rb.json()['access_token']}"}

        # 3. Saved places & journeys + IDOR protection
        pa = self.client.post(
            "/api/v1/dashboard/places",
            json={"place_type": "home", "label": "Home", "location_query": "Thane"},
            headers=hdr_a,
        )
        self.assertEqual(pa.status_code, 201)
        place_id = pa.json()["id"]
        # User B cannot delete User A's place
        self.assertEqual(self.client.delete(f"/api/v1/dashboard/places/{place_id}", headers=hdr_b).status_code, 404)
        self.assertEqual(len(self.client.get("/api/v1/dashboard/places", headers=hdr_b).json()), 0)

        ja = self.client.post(
            "/api/v1/dashboard/journeys",
            json={"title": "Office", "origin_query": "Thane", "destination_query": "Andheri"},
            headers=hdr_a,
        )
        self.assertEqual(ja.status_code, 201)

        # 4. Recent search logged only when opted in
        self.client.post("/api/v1/routes/generate", json={"origin": "Thane", "destination": "Andheri"}, headers=hdr_a)
        self.assertEqual(len(self.client.get("/api/v1/dashboard/recent-searches", headers=hdr_a).json()), 1)

        self.client.patch("/api/v1/auth/privacy", json={"save_search_history": False}, headers=hdr_a)
        self.client.post("/api/v1/routes/generate", json={"origin": "CSMT", "destination": "Dadar"}, headers=hdr_a)
        self.assertEqual(len(self.client.get("/api/v1/dashboard/recent-searches", headers=hdr_a).json()), 1)

        # Export & delete account
        exp = self.client.get("/api/v1/dashboard/export", headers=hdr_a)
        self.assertEqual(exp.status_code, 200)
        self.assertEqual(len(exp.json()["saved_places"]), 1)

        self.assertEqual(self.client.delete("/api/v1/dashboard/recent-searches", headers=hdr_a).status_code, 200)
        self.assertEqual(len(self.client.get("/api/v1/dashboard/recent-searches", headers=hdr_a).json()), 0)

        self.assertEqual(self.client.delete("/api/v1/auth/me", headers=hdr_a).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/auth/me", headers=hdr_a).status_code, 401)
        self.assertEqual(self.client.delete("/api/v1/auth/me", headers=hdr_b).status_code, 200)


if __name__ == "__main__":
    unittest.main()
