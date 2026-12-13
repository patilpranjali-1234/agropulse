import json
import os
import sys
import tempfile
import unittest

import requests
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


class TestWaterFrontend(unittest.TestCase):
    """Verify Step 23D Water Management integration, tank capacity, zones, sensors, and CSV export."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_water_frontend.db")
        database.initialize_database(self.db_path)

        flask_app_module.app.config["TESTING"] = True
        flask_app_module.app.config["DB_PATH"] = self.db_path
        self.original_blynk = flask_app_module.blynk_service
        self.client = flask_app_module.app.test_client()

    def tearDown(self):
        flask_app_module.app.config.pop("DB_PATH", None)
        flask_app_module.blynk_service = self.original_blynk
        self.temp_dir.cleanup()

    def test_01_to_04_13_to_16_template_wiring_and_static_js(self):
        with self.client.get("/water") as resp:
            self.assertEqual(resp.status_code, 200)
            html = resp.get_data(as_text=True)

        # Script load order: agropulse-api.js before water-management.js
        api_idx = html.find("/static/js/agropulse-api.js")
        wm_idx = html.find("/static/js/water-management.js")
        self.assertNotEqual(api_idx, -1)
        self.assertNotEqual(wm_idx, -1)
        self.assertLess(api_idx, wm_idx)

        # Required UI hooks & no Stitch demo numbers/temperature/fake savings
        self.assertIn('id="tank-water-fill"', html)
        self.assertIn('id="tank-graphic-unavailable"', html)
        self.assertIn('id="tank-cap-val"', html)
        self.assertIn('id="tank-avail-val"', html)
        self.assertIn('id="waterTrendsChart"', html)
        self.assertIn('id="cropWaterChart"', html)
        self.assertIn('id="sensor-avail-flow"', html)
        self.assertIn("Not Installed – Consumption is Estimated.", html)
        self.assertIn('id="zone1-est-litres"', html)
        self.assertIn('id="zone2-est-litres"', html)
        self.assertIn('id="history-empty-state"', html)
        self.assertIn('id="export-csv-btn"', html)
        self.assertNotIn("Demo capacity: 100 Litres", html)
        self.assertNotIn("1,560 / 2,000 L", html)
        self.assertNotIn("~210 Litres / week", html)
        self.assertNotIn("ESP32-NODE-01", html)
        self.assertNotIn("Temperature", html)
        self.assertNotIn("28°C", html)

        with self.client.get("/static/js/water-management.js") as js_resp:
            self.assertEqual(js_resp.status_code, 200)
            js_code = js_resp.get_data(as_text=True)

        for snippet in [
            "/api/water/summary",
            "/api/system/state",
            "/api/system/settings",
            "/api/crops",
            "/api/reports/export",
            "type: \"water_consumption\"",
            "Capacity not configured",
            "Available water: Not available",
            "Not Installed – Consumption is Estimated.",
            "Crop not assigned",
        ]:
            self.assertIn(snippet, js_code)

        # Verify no PDF claim or write mutations in water-management.js
        self.assertNotIn("Download PDF", js_code)
        self.assertNotIn("postJSON", js_code)
        self.assertNotIn("putJSON", js_code)
        self.assertNotIn("deleteJSON", js_code)

    def test_05_to_18_tank_capacity_null_vs_configured_live_isolation_and_csv_export(self):
        # Default simulation: tank_capacity_litres is NULL -> available water is NULL
        res = self.client.get("/api/water/summary?range=7d&zone=all&data_mode=active")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["data_mode"], "simulation")
        self.assertIsNone(data["tank"]["capacity_litres"])
        self.assertEqual(data["tank"]["level_pct"], 78)
        self.assertIsNone(data["tank"]["available_water_litres"])
        self.assertEqual(data["sensor_availability"]["flow_sensor"], "not_installed")
        self.assertEqual(len(data["zones"]), 2)
        self.assertEqual(data["zones"][0]["crop"], "Tomato")
        self.assertIsNone(data["zones"][1]["crop"])
        self.assertEqual(data["recent_records"], [])
        self.assertEqual(data["daily_usage"], [])
        self.assertIsNone(data["consumption"]["average_daily_estimated_litres"])

        # Configure tank capacity = 2000 -> available_water_litres = 1560.0 (78% of 2000)
        self.assertEqual(
            self.client.put("/api/system/settings", json={"tank_capacity_litres": 2000}).status_code,
            200,
        )
        res2 = self.client.get("/api/water/summary?range=7d&zone=all&data_mode=active").get_json()
        self.assertEqual(res2["tank"]["capacity_litres"], 2000.0)
        self.assertEqual(res2["tank"]["available_water_litres"], 1560.0)

        # Switch to Live Mode and simulate unreachable Blynk -> NO fallback to simulation values
        self.assertEqual(
            self.client.put("/api/system/settings", json={"data_mode": "live"}).status_code,
            200,
        )
        flask_app_module.blynk_service = BlynkService(
            auth_token="test-token", server_url="https://blynk.example"
        )
        with patch("requests.get", side_effect=requests.exceptions.Timeout("Timed out")):
            live_err_res = self.client.get("/api/water/summary?range=7d&zone=all&data_mode=active")
            self.assertEqual(live_err_res.status_code, 200)
            live_data = live_err_res.get_json()
            self.assertEqual(live_data["data_mode"], "live")
            self.assertFalse(live_data["telemetry_status"]["ok"])
            self.assertIsNone(live_data["tank"]["level_pct"])
            self.assertIsNone(live_data["tank"]["available_water_litres"])
            self.assertEqual(live_data["tank"]["status"], "unavailable")

        # Genuine CSV report export for water_consumption
        with self.client.get(
            "/api/reports/export?format=csv&type=water_consumption&zone=all&range=7d&data_mode=active"
        ) as csv_resp:
            self.assertEqual(csv_resp.status_code, 200)
            self.assertIn("text/csv", csv_resp.content_type)
            csv_body = csv_resp.get_data(as_text=True)
            self.assertIn("Estimated Water Consumption (Litres)", csv_body)

    def test_20_all_other_five_pages_functional(self):
        for route in ["/", "/crops", "/irrigation", "/analytics", "/settings"]:
            with self.client.get(route) as resp:
                self.assertEqual(resp.status_code, 200, f"Route {route} failed")


if __name__ == "__main__":
    unittest.main()
