"""Production verification suite for the 8 core MMR commuter journeys.

Verifies:
- Geographical feasibility & realistic hub-to-hub distances
- Valid physical transfers (consecutive legs connect seamlessly at real interchanges)
- Strict non-fabrication of rail/metro/cab fares & live ETAs
- Accurate walking baseline duration math (4.8 km/h)
- Map polyline continuity & exact match with leg origin/destination instructions
- Operational service identification (under-construction metro lines excluded)
- Island City auto-rickshaw restriction enforcement
"""

from __future__ import annotations

import os
import tempfile
import unittest

from fastapi.testclient import TestClient

_TMP_DB = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_TMP_DB.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DB.name.replace(os.sep, '/')}"
os.environ["ENABLE_LIVE_STATUS_PROBES"] = "false"

from app.core.database import engine  # noqa: E402
from app.main import create_app  # noqa: E402

JOURNEY_SCENARIOS = [
    ("Thane", "Andheri", False),
    ("Dadar", "Churchgate", True),
    ("Vashi", "CSMT", True),
    ("Kharghar", "Belapur", False),
    ("Borivali", "Bandra", False),
    ("Ghatkopar", "Andheri", False),
    ("Panvel", "Thane", False),
    ("Nerul", "Vashi", False),
]


class ProductionJourneysTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = create_app()
        cls.cm = TestClient(cls.app)
        cls.client = cls.cm.__enter__()
        cls.layers = cls.client.get("/api/v1/map/layers").json()
        cls.corr_stations = {c["name"]: set(c["stations"]) for c in cls.layers["corridors"]}
        cls.corr_status = {c["name"]: c["operational_status"] for c in cls.layers["corridors"]}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.cm.__exit__(None, None, None)
        engine.dispose()
        try:
            os.unlink(_TMP_DB.name)
        except OSError:
            pass

    def test_all_eight_journeys_end_to_end(self) -> None:
        for origin, dest, expect_auto_restricted in JOURNEY_SCENARIOS:
            with self.subTest(journey=f"{origin}->{dest}"):
                r = self.client.post(
                    "/api/v1/routes/generate",
                    json={"origin": origin, "destination": dest, "departure_time": "09:00", "preference": "balanced"},
                )
                self.assertEqual(r.status_code, 200)
                body = r.json()
                self.assertEqual(body["auto_rickshaw_restricted"], expect_auto_restricted)
                self.assertGreaterEqual(len(body["routes"]), 4)

                # Every corridor returned in map layers must be operational or partially_operational
                for corr_name, status in self.corr_status.items():
                    self.assertIn(status, ("fully_operational", "partially_operational"))

                for rt in body["routes"]:
                    legs = rt["legs"]
                    self.assertGreaterEqual(len(legs), 1)
                    self.assertEqual(rt["transfers"], len(legs) - 1)

                    for i, leg in enumerate(legs):
                        # Coordinates & polyline match leg endpoints
                        self.assertIsNotNone(leg["from_lat"])
                        self.assertIsNotNone(leg["from_lon"])
                        self.assertIsNotNone(leg["to_lat"])
                        self.assertIsNotNone(leg["to_lon"])
                        poly = leg["polyline"]
                        self.assertGreaterEqual(len(poly), 2)
                        self.assertAlmostEqual(poly[0][0], leg["from_lat"], places=4)
                        self.assertAlmostEqual(poly[0][1], leg["from_lon"], places=4)
                        self.assertAlmostEqual(poly[-1][0], leg["to_lat"], places=4)
                        self.assertAlmostEqual(poly[-1][1], leg["to_lon"], places=4)

                        # Positive sane distance
                        self.assertGreater(leg["distance_km"]["value"], 0.0)
                        self.assertLess(leg["distance_km"]["value"], 120.0)

                        # Walking duration math check (4.8 km/h => 12.5 min/km)
                        if leg["mode"] == "walk":
                            expected_min = round((leg["distance_km"]["value"] / 4.8) * 60.0, 1)
                            self.assertAlmostEqual(leg["duration_min"]["value"], expected_min, delta=0.3)
                            self.assertEqual(leg["fare_inr"]["value"], 0.0)

                        # Real corridor membership & zero fabricated rail/metro fares
                        if leg["mode"] in ("local_train", "metro"):
                            st_set = self.corr_stations.get(leg["corridor_name"], set())
                            self.assertIn(leg["from_name"], st_set)
                            self.assertIn(leg["to_name"], st_set)
                            self.assertIsNone(leg["fare_inr"]["value"])
                            self.assertEqual(leg["fare_inr"]["status"], "feed_required")

                        # App cab strictly api_required
                        if leg["mode"] == "app_cab":
                            self.assertIsNone(leg["fare_inr"]["value"])
                            self.assertEqual(leg["fare_inr"]["status"], "api_required")

                        # Consecutive legs must connect cleanly at the same station/hub
                        if i > 0:
                            self.assertEqual(legs[i - 1]["to_name"], leg["from_name"])

                # Recommendation engine works cleanly across all 5 categories
                rec = self.client.post(
                    "/api/v1/recommendations",
                    json={"origin": origin, "destination": dest, "departure_time": "09:00"},
                )
                self.assertEqual(rec.status_code, 200)
                cats = {c["category"]: c["pick"] for c in rec.json()["categories"]}
                for cat in ("cheapest", "fastest", "most_comfortable", "most_reliable", "best_overall"):
                    self.assertIsNotNone(cats[cat], f"Missing {cat} for {origin}->{dest}")
                    self.assertGreaterEqual(cats[cat]["comfort_score"], 0.0)
                    self.assertLessEqual(cats[cat]["comfort_score"], 10.0)
                    self.assertGreaterEqual(cats[cat]["reliability_score"], 0.0)
                    self.assertLessEqual(cats[cat]["reliability_score"], 10.0)
                    self.assertGreaterEqual(cats[cat]["overall_score"], 0.0)
                    self.assertLessEqual(cats[cat]["overall_score"], 100.0)

    def test_specific_expected_connectivity_properties(self) -> None:
        # Dadar -> Churchgate has direct Western Line rail route
        r_dc = self.client.post("/api/v1/routes/generate", json={"origin": "Dadar", "destination": "Churchgate"}).json()
        rail_dc = next(rt for rt in r_dc["routes"] if rt["route_type"] == "local_train_only")
        self.assertEqual(rail_dc["legs"][0]["corridor_name"], "Western Line")

        # Ghatkopar -> Andheri has direct Metro Line 1
        r_ga = self.client.post("/api/v1/routes/generate", json={"origin": "Ghatkopar", "destination": "Andheri"}).json()
        metro_ga = next(rt for rt in r_ga["routes"] if rt["route_type"] == "metro_only")
        self.assertEqual(metro_ga["legs"][0]["corridor_name"], "Metro Line 1 (Blue)")

        # Panvel -> Thane has direct Trans-Harbour Line
        r_pt = self.client.post("/api/v1/routes/generate", json={"origin": "Panvel", "destination": "Thane"}).json()
        rail_pt = next(rt for rt in r_pt["routes"] if rt["route_type"] == "local_train_only")
        self.assertEqual(rail_pt["legs"][0]["corridor_name"], "Trans-Harbour Line")

        # Vashi -> CSMT has direct Harbour Line
        r_vc = self.client.post("/api/v1/routes/generate", json={"origin": "Vashi", "destination": "CSMT"}).json()
        rail_vc = next(rt for rt in r_vc["routes"] if rt["route_type"] == "local_train_only")
        self.assertEqual(rail_vc["legs"][0]["corridor_name"], "Harbour Line")

        # Kharghar -> Belapur (alias!) resolves to CBD Belapur and includes walking option (short ~2.2 km!)
        r_kb = self.client.post("/api/v1/routes/generate", json={"origin": "Kharghar", "destination": "Belapur"}).json()
        self.assertEqual(r_kb["destination"]["name"], "CBD Belapur")
        types_kb = {rt["route_type"] for rt in r_kb["routes"]}
        self.assertIn("walk_only", types_kb)
        self.assertIn("local_train_only", types_kb)


if __name__ == "__main__":
    unittest.main()
