import csv
import io
import json
import os
import sys
import tempfile
import unittest

import requests
from datetime import datetime, timedelta, timezone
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


class TestAnalyticsFrontend(unittest.TestCase):
    """Verify Analytics & Reports frontend integration, API filtering, mode separation, and CSV export."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_analytics_frontend.db")
        database.initialize_database(self.db_path)

        flask_app_module.app.config["TESTING"] = True
        flask_app_module.app.config["DB_PATH"] = self.db_path
        self.original_blynk = flask_app_module.blynk_service
        self.client = flask_app_module.app.test_client()

    def tearDown(self):
        flask_app_module.app.config.pop("DB_PATH", None)
        flask_app_module.blynk_service = self.original_blynk
        self.temp_dir.cleanup()

    def _insert_telemetry(self, *, ts: datetime, data_mode: str, z1: int | None, z2: int | None, esp32: int | None = None):
        conn = database.get_db_connection(self.db_path)
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO telemetry_readings (
                        timestamp, data_mode, esp32_connected, tank_level_pct,
                        rain_detected, pump_status, zone1_moisture_pct, zone2_moisture_pct
                    ) VALUES (?, ?, ?, 75, 0, 'OFF', ?, ?)
                    """,
                    (ts.isoformat(), data_mode, esp32, z1, z2),
                )
        finally:
            conn.close()

    def _insert_event(self, *, zone_number: int, crop_name: str, data_mode: str, mode: str, ts: datetime, duration: float, litres: float):
        conn = database.get_db_connection(self.db_path)
        try:
            zone_id = conn.execute("SELECT id FROM zones WHERE zone_number = ?", (zone_number,)).fetchone()["id"]
            with conn:
                conn.execute(
                    """
                    INSERT INTO irrigation_events (
                        zone_id, crop_name, data_mode, irrigation_mode,
                        start_time, end_time, duration_minutes,
                        moisture_before_pct, moisture_after_pct,
                        estimated_water_litres, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 38, 52, ?, 'COMPLETED', ?)
                    """,
                    (
                        zone_id,
                        crop_name,
                        data_mode,
                        mode,
                        ts.isoformat(),
                        (ts + timedelta(minutes=duration)).isoformat(),
                        duration,
                        litres,
                        ts.isoformat(),
                    ),
                )
        finally:
            conn.close()

    def test_analytics_template_wiring_and_js_loading(self):
        with self.client.get("/analytics") as resp:
            self.assertEqual(resp.status_code, 200)
            html = resp.get_data(as_text=True)

        api_idx = html.find("/static/js/agropulse-api.js")
        an_idx = html.find("/static/js/analytics.js")
        self.assertNotEqual(api_idx, -1)
        self.assertNotEqual(an_idx, -1)
        self.assertLess(api_idx, an_idx)

        required_ids = [
            'id="sidebar-device-name"',
            'id="sidebar-device-status"',
            'id="farm-header-name"',
            'id="topbar-mode-pill"',
            'id="analytics-alert-banner"',
            'id="filter-zone-select"',
            'id="filter-datamode-select"',
            'id="kpi-moisture-val"',
            'id="kpi-water-val"',
            'id="kpi-sessions-val"',
            'id="kpi-duration-val"',
            'id="soilTrendsChart"',
            'id="waterAnalyticsChart"',
            'id="modeDonutChart"',
            'id="frequencyBarChart"',
            'id="cropComparisonChart"',
            'id="crop-performance-tbody"',
            'id="z1-comp-crop"',
            'id="z2-comp-crop"',
            'id="records-tbody"',
            'id="records-empty-state"',
            'id="records-error-state"',
            'id="perf-esp32-status"',
            'id="report-type-select"',
            'id="report-range-select"',
            'id="download-csv-btn"',
            'id="analytics-insights-grid"',
        ]
        for marker in required_ids:
            self.assertIn(marker, html)

        self.assertIn("AGROPULSE_ESP32_01", html)
        self.assertIn("PDF Not Supported (CSV Only)", html)
        self.assertNotIn("ESP32-NODE-01", html)
        self.assertNotIn("Updated: 10:58 AM", html)
        self.assertNotIn("3h 36m", html)
        self.assertNotIn("CSV exported via Stitch canvas toolbar", html)

        with self.client.get("/static/js/analytics.js") as js_resp:
            self.assertEqual(js_resp.status_code, 200)
            js_code = js_resp.get_data(as_text=True)

        for snippet in [
            "/api/analytics/overview",
            "/api/irrigation/history",
            "/api/system/state",
            "/api/system/settings",
            "/api/reports/export",
            'format: "csv"',
            "Crop not assigned",
        ]:
            self.assertIn(snippet, js_code)

    def test_empty_analytics_and_separated_modes_with_real_records(self):
        # Empty initial database returns honest null/empty metrics
        with self.client.get("/api/analytics/overview?range=7d&zone=all&data_mode=active") as resp:
            self.assertEqual(resp.status_code, 200)
            payload = resp.get_json()
            self.assertIsNone(payload["kpis"]["average_soil_moisture_pct"])
            self.assertEqual(payload["kpis"]["total_sessions"], 0)
            self.assertFalse(payload["metadata"]["has_historical_records"])

        now = datetime.now(timezone.utc)
        self._insert_telemetry(ts=now - timedelta(hours=2), data_mode="simulation", z1=45, z2=55)
        self._insert_telemetry(ts=now - timedelta(hours=1), data_mode="live", z1=62, z2=None, esp32=1)
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", mode="automatic", ts=now - timedelta(hours=3), duration=12.0, litres=24.0)
        self._insert_event(zone_number=2, crop_name="Rice", data_mode="live", mode="manual", ts=now - timedelta(hours=1), duration=20.0, litres=50.0)

        # data_mode=all keeps simulation and live separated
        with self.client.get("/api/analytics/overview?range=7d&zone=all&data_mode=all") as resp:
            self.assertEqual(resp.status_code, 200)
            sep_data = resp.get_json()
            self.assertTrue(sep_data["kpis"]["separated"])
            self.assertEqual(sep_data["kpis"]["by_data_mode"]["simulation"]["estimated_water_litres"], 24.0)
            self.assertEqual(sep_data["kpis"]["by_data_mode"]["live"]["estimated_water_litres"], 50.0)

        # Zone 1 filter + automatic filter isolates Zone 1 simulation event
        with self.client.get("/api/irrigation/history?range=7d&zone=1&mode=automatic&data_mode=simulation") as hist_resp:
            self.assertEqual(hist_resp.status_code, 200)
            hist_data = hist_resp.get_json()
            self.assertEqual(hist_data["pagination"]["total_records"], 1)
            self.assertEqual(hist_data["events"][0]["crop_name"], "Tomato")

    def test_genuine_csv_exports_all_types_and_rejects_pdf(self):
        now = datetime.now(timezone.utc)
        self._insert_telemetry(ts=now - timedelta(hours=2), data_mode="simulation", z1=44, z2=None)
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", mode="automatic", ts=now - timedelta(hours=2), duration=10.0, litres=20.0)

        for rtype in ["soil_moisture", "water_consumption", "irrigation_activity", "crop_performance", "complete"]:
            with self.client.get(f"/api/reports/export?format=csv&type={rtype}&range=7d&zone=all&data_mode=simulation") as resp:
                self.assertEqual(resp.status_code, 200)
                self.assertIn("text/csv", resp.content_type)
                self.assertIn("attachment;", resp.headers.get("Content-Disposition", ""))
                rows = list(csv.reader(io.StringIO(resp.get_data(as_text=True))))
                self.assertGreaterEqual(len(rows), 1)

        with self.client.get("/api/reports/export?format=pdf&type=complete") as pdf_resp:
            self.assertEqual(pdf_resp.status_code, 400)
            self.assertFalse(pdf_resp.get_json()["success"])

    def test_all_six_frontend_routes_render_cleanly(self):
        for route in ["/", "/crops", "/irrigation", "/water", "/analytics", "/settings"]:
            with self.client.get(route) as resp:
                self.assertEqual(resp.status_code, 200, f"Route {route} failed to render")

    def test_live_analytics_blynk_unavailable_state(self):
        database.update_system_settings({"data_mode": "live"}, self.db_path)
        service = BlynkService(auth_token="test-token-do-not-leak", server_url="https://blr1.blynk.cloud")
        flask_app_module.blynk_service = service
        with patch("services.blynk_service.requests.get", side_effect=requests.exceptions.ConnectionError("network down")):
            with self.client.get("/api/system/state") as resp:
                self.assertEqual(resp.status_code, 503)
                data = resp.get_json()
                self.assertFalse(data["success"])
                self.assertEqual(data["data_mode"], "live")
                self.assertIn("error", data)


if __name__ == "__main__":
    unittest.main()
