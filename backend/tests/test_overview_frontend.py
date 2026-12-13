import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import app as flask_app_module
import database
from services.blynk_service import BlynkService


def _mock_response(status_code: int = 200, json_data=None) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    if json_data is not None:
        resp.text = json.dumps(json_data)
        resp.json.return_value = json_data
    else:
        resp.text = ""
        resp.json.side_effect = ValueError("No JSON")
    return resp


class TestOverviewFrontend(unittest.TestCase):
    """Verify Step 23B Overview Dashboard integration, scripts, APIs, and read-only safety."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_overview.db")
        database.initialize_database(self.db_path)

        flask_app_module.app.config["TESTING"] = True
        flask_app_module.app.config["DB_PATH"] = self.db_path
        self.original_blynk = flask_app_module.blynk_service
        self.client = flask_app_module.app.test_client()

    def tearDown(self):
        flask_app_module.app.config.pop("DB_PATH", None)
        flask_app_module.blynk_service = self.original_blynk
        self.temp_dir.cleanup()

    def test_01_to_09_overview_html_script_order_and_static_js(self):
        # 1. Overview route renders HTTP 200
        with self.client.get("/") as resp:
            self.assertEqual(resp.status_code, 200)
            html = resp.get_data(as_text=True)

        # 3. Shared API utility loads BEFORE overview.js
        api_idx = html.find("/static/js/agropulse-api.js")
        ov_idx = html.find("/static/js/overview.js")
        self.assertNotEqual(api_idx, -1)
        self.assertNotEqual(ov_idx, -1)
        self.assertLess(api_idx, ov_idx)

        # 5. Two zone cards & two-zone status cards present
        self.assertIn('id="sensor-card-zone1"', html)
        self.assertIn('id="sensor-card-zone2"', html)
        self.assertIn('id="zone1-status-card"', html)
        self.assertIn('id="zone2-status-card"', html)
        self.assertIn('href="/irrigation"', html)
        self.assertIn('href="/analytics"', html)

        # 6. Old temperature demo card removed
        self.assertNotIn("28°C", html)
        self.assertNotIn("Ambient field sensor", html)

        # 7 & 8 & 9. Hardcoded demo data/charts/table rows removed & empty states present
        self.assertNotIn("1,560 / 2,000 L", html)
        self.assertNotIn("Dec 13, 10:30 AM", html)
        self.assertNotIn("Restore Demo Records", html)
        self.assertNotIn("const moistureDatasets", html)
        self.assertIn('id="moisture-chart-empty"', html)
        self.assertIn('id="water-chart-empty"', html)
        self.assertIn('id="activity-empty-state"', html)
        self.assertIn("Estimated Water Consumption (Litres)", html)
        self.assertNotIn("ESP32-NODE-01", html)

        # 2, 4, 15. overview.js loads HTTP 200, references all 5 APIs, makes zero write calls
        with self.client.get("/static/js/overview.js") as js_resp:
            self.assertEqual(js_resp.status_code, 200)
            js_code = js_resp.get_data(as_text=True)

        for endpoint in [
            "/api/system/state",
            "/api/system/settings",
            "/api/analytics/overview",
            "/api/water/summary",
            "/api/irrigation/history",
        ]:
            self.assertIn(endpoint, js_code)

        self.assertIn("Capacity not configured", js_code)
        self.assertIn("Crop not assigned", js_code)
        self.assertIn("Simulation Mode", js_code)
        self.assertIn("Live Mode", js_code)
        self.assertIn("15000", js_code)
        self.assertNotIn("postJSON", js_code)
        self.assertNotIn("putJSON", js_code)
        self.assertNotIn("deleteJSON", js_code)

    def test_10_to_14_backend_apis_simulation_live_and_chart_filters(self):
        # Empty history & null tank capacity in default simulation mode
        settings_json = self.client.get("/api/system/settings").get_json()
        self.assertEqual(settings_json["settings"]["data_mode"], "simulation")
        self.assertIsNone(settings_json["settings"]["tank_capacity_litres"])

        sim_state = self.client.get("/api/system/state").get_json()
        self.assertEqual(sim_state["data_mode"], "simulation")
        self.assertIsNone(sim_state["device"]["connected"])
        self.assertEqual(sim_state["device"]["status_note"], "not_applicable")
        self.assertEqual(sim_state["zones"][0]["crop"], "Tomato")
        self.assertIsNone(sim_state["zones"][1]["crop"])

        # Chart filters & empty responses
        for rng in ("today", "7d", "30d"):
            an_res = self.client.get(f"/api/analytics/overview?range={rng}&zone=all&data_mode=active")
            self.assertEqual(an_res.status_code, 200)
            an_data = an_res.get_json()
            self.assertEqual(an_data["soil_moisture_trends"], [])

            wat_res = self.client.get(f"/api/water/summary?range={rng}&zone=all&data_mode=active")
            self.assertEqual(wat_res.status_code, 200)
            wat_data = wat_res.get_json()
            self.assertIsNone(wat_data["tank"]["capacity_litres"])
            self.assertIsNone(wat_data["tank"]["available_water_litres"])
            self.assertEqual(wat_data["daily_usage"], [])

        hist_res = self.client.get(
            "/api/irrigation/history?range=7d&zone=all&data_mode=active&page=1&per_page=5"
        )
        self.assertEqual(hist_res.status_code, 200)
        self.assertEqual(hist_res.get_json()["events"], [])

        # Switch to Live Mode and verify offline device does NOT fall back to simulation or infer pump/valve status
        put_live = self.client.put("/api/system/settings", json={"data_mode": "live"})
        self.assertEqual(put_live.status_code, 200)

        mock_blynk = BlynkService(auth_token="test-token", server_url="https://blynk.example")
        flask_app_module.blynk_service = mock_blynk

        def fake_get(url, params=None, timeout=None):
            if "isHardwareConnected" in url:
                return _mock_response(200, False)
            if "V0" in url or (params and "V0" in params):
                return _mock_response(200, 31)
            if "V1" in url or (params and "V1" in params):
                # Pump command = 1, while Pump status V5 missing -> must NOT infer pump_status!
                return _mock_response(200, 1)
            return _mock_response(200, None)

        with patch("requests.get", side_effect=fake_get):
            live_state = self.client.get("/api/system/state")
            self.assertEqual(live_state.status_code, 200)
            payload = live_state.get_json()
            self.assertEqual(payload["data_mode"], "live")
            self.assertFalse(payload["device"]["connected"])
            self.assertEqual(payload["global"]["pump_command"], "ON")
            self.assertIsNone(payload["global"]["pump_status"])
            self.assertIsNone(payload["zones"][0]["valve_status"])
            self.assertIsNone(payload["zones"][1]["soil_moisture_pct"])

    def test_16_all_other_five_routes_remain_functional(self):
        for route in ["/crops", "/irrigation", "/water", "/analytics", "/settings"]:
            with self.client.get(route) as resp:
                self.assertEqual(resp.status_code, 200, f"Route {route} failed")


if __name__ == "__main__":
    unittest.main()
