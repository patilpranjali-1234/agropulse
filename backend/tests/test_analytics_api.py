"""Automated tests for Analytics & Reports Data REST API."""

from __future__ import annotations

import inspect
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import app as flask_app_module
import database as db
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


class TestAnalyticsAPI(unittest.TestCase):
    """Covers all 30 verification points using isolated temporary SQLite databases."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_db = os.path.join(self.tmpdir.name, "test_agropulse.db")
        db.initialize_database(self.tmp_db)
        flask_app_module.app.config["DB_PATH"] = self.tmp_db
        self.client = flask_app_module.app.test_client()
        self.original_blynk = flask_app_module.blynk_service

    def tearDown(self) -> None:
        flask_app_module.app.config.pop("DB_PATH", None)
        flask_app_module.blynk_service = self.original_blynk
        self.tmpdir.cleanup()

    def _insert_telemetry(
        self,
        *,
        timestamp: datetime,
        data_mode: str,
        esp32_connected: int | None,
        zone1_moisture_pct: int | None,
        zone2_moisture_pct: int | None,
        tank_level_pct: int | None = 75,
        rain_detected: int | None = 0,
    ) -> None:
        conn = db.get_db_connection(self.tmp_db)
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO telemetry_readings (
                        timestamp, data_mode, esp32_connected, tank_level_pct,
                        rain_detected, pump_status, zone1_moisture_pct, zone2_moisture_pct
                    ) VALUES (?, ?, ?, ?, ?, 'OFF', ?, ?)
                    """,
                    (
                        timestamp.isoformat(),
                        data_mode,
                        esp32_connected,
                        tank_level_pct,
                        rain_detected,
                        zone1_moisture_pct,
                        zone2_moisture_pct,
                    ),
                )
        finally:
            conn.close()

    def _insert_event(
        self,
        *,
        zone_number: int,
        crop_name: str | None,
        data_mode: str,
        irrigation_mode: str,
        start_dt: datetime,
        duration_minutes: float | None = 15.0,
        estimated_water_litres: float | None = 40.0,
        status: str = "COMPLETED",
    ) -> None:
        conn = db.get_db_connection(self.tmp_db)
        try:
            zone_id = conn.execute(
                "SELECT id FROM zones WHERE zone_number = ?", (zone_number,)
            ).fetchone()["id"]
            end_dt = start_dt + timedelta(minutes=duration_minutes or 0)
            now_iso = datetime.now(timezone.utc).isoformat()
            with conn:
                conn.execute(
                    """
                    INSERT INTO irrigation_events (
                        zone_id, crop_name, data_mode, irrigation_mode,
                        start_time, end_time, duration_minutes,
                        moisture_before_pct, moisture_after_pct,
                        estimated_water_litres, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 38, 52, ?, ?, ?)
                    """,
                    (
                        zone_id,
                        crop_name,
                        data_mode,
                        irrigation_mode,
                        start_dt.isoformat(),
                        end_dt.isoformat(),
                        duration_minutes,
                        estimated_water_litres,
                        status,
                        now_iso,
                    ),
                )
        finally:
            conn.close()

    def test_01_22_23_empty_analytics_response_and_no_fabricated_points(self) -> None:
        resp = self.client.get("/api/analytics/overview")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["filters"]["data_mode"], "simulation")
        self.assertIsNone(data["kpis"]["average_soil_moisture_pct"])
        self.assertEqual(data["kpis"]["estimated_water_litres"], 0.0)
        self.assertEqual(data["kpis"]["total_sessions"], 0)
        self.assertIsNone(data["kpis"]["average_duration_minutes"])
        self.assertEqual(data["soil_moisture_trends"], [])
        self.assertEqual(data["water_consumption_trends"], [])
        self.assertEqual(data["irrigation_frequency"], [])
        self.assertFalse(data["metadata"]["has_historical_records"])
        self.assertEqual(data["metadata"]["temperature_sensor"], "not_installed")
        self.assertEqual(data["metadata"]["flow_sensor"], "not_installed")
        # Only assigned Zone 1 Tomato appears with zero sessions & null averages (no fabricated values)
        self.assertEqual(len(data["crop_performance"]), 1)
        self.assertEqual(data["crop_performance"][0]["crop_name"], "Tomato")
        self.assertEqual(data["crop_performance"][0]["total_sessions"], 0)
        self.assertIsNone(data["crop_performance"][0]["estimated_water_litres"])
        self.assertIsNone(data["crop_performance"][0]["average_duration_minutes"])

    def test_02_to_05_24_soil_moisture_averages_missing_values_and_system_performance(self) -> None:
        now = datetime.now(timezone.utc)
        self._insert_telemetry(timestamp=now - timedelta(hours=3), data_mode="simulation", esp32_connected=1, zone1_moisture_pct=40, zone2_moisture_pct=60)
        self._insert_telemetry(timestamp=now - timedelta(hours=2), data_mode="simulation", esp32_connected=1, zone1_moisture_pct=50, zone2_moisture_pct=None)
        self._insert_telemetry(timestamp=now - timedelta(hours=1), data_mode="simulation", esp32_connected=0, zone1_moisture_pct=None, zone2_moisture_pct=80)

        data = self.client.get("/api/analytics/overview").get_json()
        k = data["kpis"]
        # Valid Z1: [40, 50] -> 45.0; Valid Z2: [60, 80] -> 70.0; Overall: [40, 50, 60, 80] -> 57.5
        self.assertEqual(k["zone1_avg_soil_moisture_pct"], 45.0)
        self.assertEqual(k["zone2_avg_soil_moisture_pct"], 70.0)
        self.assertEqual(k["average_soil_moisture_pct"], 57.5)
        self.assertEqual(k["valid_soil_readings_count"], 4)

        # Missing sensor values preserved as null in trend points
        trends = data["soil_moisture_trends"]
        self.assertEqual(len(trends), 3)
        self.assertIsNone(trends[1]["zone2_moisture_pct"])
        self.assertIsNone(trends[2]["zone1_moisture_pct"])

        # System performance metrics
        sp = data["system_performance"]
        self.assertEqual(sp["total_telemetry_entries"], 3)
        self.assertEqual(sp["esp32_connected_readings"], 2)
        self.assertEqual(sp["esp32_disconnected_readings"], 1)
        self.assertEqual(sp["zone1_available_soil_readings"], 2)
        self.assertEqual(sp["zone1_missing_soil_readings"], 1)
        self.assertEqual(sp["zone2_available_soil_readings"], 2)
        self.assertEqual(sp["zone2_missing_soil_readings"], 1)
        self.assertIsNone(sp["uptime_percentage"])

    def test_06_to_15_events_trends_frequency_crop_performance_and_zone_comparison(self) -> None:
        now = datetime.now(timezone.utc)
        d1 = max(now.replace(hour=1, minute=0, second=0, microsecond=0), now - timedelta(hours=3))
        d2 = now - timedelta(days=2)

        # Zone 1 Tomato (currently assigned)
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", irrigation_mode="automatic", start_dt=d1, duration_minutes=20.0, estimated_water_litres=40.0)
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", irrigation_mode="manual", start_dt=d2, duration_minutes=10.0, estimated_water_litres=20.0)
        # Zone 2 Rice (historical activity while Zone 2 is currently unassigned)
        self._insert_event(zone_number=2, crop_name="Rice", data_mode="simulation", irrigation_mode="automatic", start_dt=d1, duration_minutes=30.0, estimated_water_litres=60.0)
        # Non-completed event excluded from completed-session metrics
        self._insert_event(zone_number=2, crop_name="Rice", data_mode="simulation", irrigation_mode="manual", start_dt=d1, duration_minutes=99.0, estimated_water_litres=999.0, status="CANCELLED")

        data = self.client.get("/api/analytics/overview?range=7d").get_json()
        k = data["kpis"]
        self.assertEqual(k["estimated_water_litres"], 120.0)
        self.assertEqual(k["zone1_estimated_water_litres"], 60.0)
        self.assertEqual(k["zone2_estimated_water_litres"], 60.0)
        self.assertEqual(k["total_sessions"], 3)
        self.assertEqual(k["zone1_sessions"], 2)
        self.assertEqual(k["zone2_sessions"], 1)
        self.assertEqual(k["automatic_sessions"], 2)
        self.assertEqual(k["manual_sessions"], 1)
        self.assertEqual(k["non_completed_sessions"], 1)
        self.assertEqual(k["average_duration_minutes"], 20.0)
        self.assertEqual(k["zone1_avg_duration_minutes"], 15.0)
        self.assertEqual(k["zone2_avg_duration_minutes"], 30.0)

        # Mode distribution
        md = data["irrigation_mode_distribution"]
        self.assertEqual(md["automatic_sessions"], 2)
        self.assertEqual(md["manual_sessions"], 1)
        self.assertEqual(md["zone1"], {"automatic": 1, "manual": 1})
        self.assertEqual(md["zone2"], {"automatic": 1, "manual": 0})
        self.assertEqual(md["non_completed_sessions"], 1)

        # Daily water trends & frequency
        self.assertGreaterEqual(len(data["water_consumption_trends"]), 1)
        self.assertEqual(sum(x["combined_estimated_litres"] for x in data["water_consumption_trends"]), 120.0)
        self.assertEqual(sum(x["combined_sessions"] for x in data["irrigation_frequency"]), 3)

        # Crop-wise performance distinguishes current assignment vs historical activity
        cp_map = {(c["crop_name"], c["zone_number"]): c for c in data["crop_performance"]}
        self.assertTrue(cp_map[("Tomato", 1)]["is_currently_assigned"])
        self.assertTrue(cp_map[("Tomato", 1)]["has_historical_activity"])
        self.assertEqual(cp_map[("Tomato", 1)]["estimated_water_litres"], 60.0)

        self.assertFalse(cp_map[("Rice", 2)]["is_currently_assigned"])
        self.assertTrue(cp_map[("Rice", 2)]["has_historical_activity"])
        self.assertEqual(cp_map[("Rice", 2)]["estimated_water_litres"], 60.0)

        # Zone comparison
        zc = data["zone_comparison"]
        self.assertEqual(zc["zone1"]["currently_assigned_crop"], "Tomato")
        self.assertEqual(zc["zone1"]["configured_moisture_range"], {"min": 40, "max": 60})
        self.assertEqual(zc["zone1"]["estimated_water_litres"], 60.0)
        self.assertEqual(zc["zone2"]["currently_assigned_crop"], None)
        self.assertEqual(zc["zone2"]["irrigation_sessions"], 1)
        self.assertEqual(zc["zone2"]["average_duration_minutes"], 30.0)

    def test_16_17_20_21_filters_range_zone_irrigation_mode_and_crop(self) -> None:
        now = datetime.now(timezone.utc)
        today_dt = max(now.replace(hour=0, minute=0, second=5, microsecond=0), now - timedelta(minutes=5))
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", irrigation_mode="automatic", start_dt=today_dt, estimated_water_litres=25.0)
        self._insert_event(zone_number=2, crop_name="Wheat", data_mode="simulation", irrigation_mode="manual", start_dt=now - timedelta(days=12), estimated_water_litres=50.0)

        # Range filters
        self.assertEqual(self.client.get("/api/analytics/overview?range=today").get_json()["kpis"]["total_sessions"], 1)
        self.assertEqual(self.client.get("/api/analytics/overview?range=30d").get_json()["kpis"]["total_sessions"], 2)

        # Zone filter
        z2 = self.client.get("/api/analytics/overview?range=30d&zone=2").get_json()
        self.assertEqual(z2["kpis"]["total_sessions"], 1)
        self.assertIsNone(z2["kpis"]["zone1_estimated_water_litres"])
        self.assertEqual(z2["kpis"]["zone2_estimated_water_litres"], 50.0)
        self.assertIsNone(z2["zone_comparison"]["zone1"])

        # Irrigation mode filter
        manual = self.client.get("/api/analytics/overview?range=30d&irrigation_mode=manual").get_json()
        self.assertEqual(manual["kpis"]["total_sessions"], 1)
        self.assertEqual(manual["kpis"]["manual_sessions"], 1)

        # Crop filter
        wheat = self.client.get("/api/analytics/overview?range=30d&crop=wheat").get_json()
        self.assertEqual(wheat["kpis"]["total_sessions"], 1)
        self.assertEqual(wheat["crop_performance"][0]["crop_name"], "Wheat")

    def test_18_19_live_simulation_and_all_mode_separation(self) -> None:
        now = datetime.now(timezone.utc)
        self._insert_telemetry(timestamp=now - timedelta(minutes=20), data_mode="simulation", esp32_connected=1, zone1_moisture_pct=42, zone2_moisture_pct=42)
        self._insert_telemetry(timestamp=now - timedelta(minutes=10), data_mode="live", esp32_connected=1, zone1_moisture_pct=61, zone2_moisture_pct=None)
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", irrigation_mode="automatic", start_dt=now - timedelta(minutes=15), estimated_water_litres=30.0)
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="live", irrigation_mode="manual", start_dt=now - timedelta(minutes=5), estimated_water_litres=75.0)

        sim = self.client.get("/api/analytics/overview?data_mode=simulation").get_json()
        self.assertEqual(sim["kpis"]["estimated_water_litres"], 30.0)
        self.assertEqual(sim["kpis"]["average_soil_moisture_pct"], 42.0)

        live = self.client.get("/api/analytics/overview?data_mode=live").get_json()
        self.assertEqual(live["kpis"]["estimated_water_litres"], 75.0)
        self.assertEqual(live["kpis"]["average_soil_moisture_pct"], 61.0)

        # All-mode keeps Simulation and Live separated
        both = self.client.get("/api/analytics/overview?data_mode=all").get_json()
        self.assertTrue(both["kpis"]["separated"])
        self.assertEqual(both["kpis"]["by_data_mode"]["simulation"]["estimated_water_litres"], 30.0)
        self.assertEqual(both["kpis"]["by_data_mode"]["live"]["estimated_water_litres"], 75.0)
        self.assertTrue(both["zone_comparison"]["separated"])
        self.assertTrue(both["system_performance"]["separated"])
        self.assertEqual({p["data_mode"] for p in both["soil_moisture_trends"]}, {"simulation", "live"})
        self.assertEqual({w["data_mode"] for w in both["water_consumption_trends"]}, {"simulation", "live"})

    def test_25_invalid_query_parameters_return_400(self) -> None:
        for q in ("range=1y", "zone=3", "data_mode=hybrid", "irrigation_mode=timed"):
            resp = self.client.get(f"/api/analytics/overview?{q}")
            self.assertEqual(resp.status_code, 400, f"Expected 400 for ?{q}")
            self.assertFalse(resp.get_json()["success"])

    @patch("services.blynk_service.requests.get")
    def test_26_to_30_real_db_preserved_existing_apis_and_blynk_readonly(self, mock_get) -> None:
        blynk_src = inspect.getsource(sys.modules["services.blynk_service"])
        for forbidden in ("requests.post", "requests.put", "requests.patch", "requests.delete", "/external/api/update"):
            self.assertNotIn(forbidden, blynk_src)

        for route in (
            "/",
            "/crops",
            "/irrigation",
            "/water",
            "/analytics",
            "/settings",
            "/api/health",
            "/api/db/status",
            "/api/crops",
            "/api/zones",
            "/api/system/settings",
            "/api/system/state",
            "/api/simulation/state",
            "/api/irrigation/history",
            "/api/water/summary",
            "/api/analytics/overview",
        ):
            self.assertEqual(self.client.get(route).status_code, 200, f"Route {route} failed")

        flask_app_module.blynk_service = BlynkService(auth_token="valid-token", server_url="https://blr1.blynk.cloud")
        mock_get.return_value = _mock_response(200, json_data=True)
        self.assertEqual(self.client.get("/api/blynk/status").status_code, 200)

        # Real DB remains intact
        self.assertEqual(db.query_irrigation_events(data_mode="all"), [])
        self.assertEqual(db.query_telemetry_readings(data_mode="all"), [])
        self.assertEqual(len(db.get_all_crops()), 6)
        self.assertEqual(len(db.get_all_zones()), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
