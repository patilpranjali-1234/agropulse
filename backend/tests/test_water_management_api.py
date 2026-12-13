"""Automated tests for Water Management REST API."""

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


def _mock_response(status_code: int = 200, json_data=None, text: str | None = None) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    if text is not None:
        resp.text = text
    elif json_data is not None:
        resp.text = json.dumps(json_data)
    else:
        resp.text = ""
    if json_data is not None:
        resp.json.return_value = json_data
    else:
        resp.json.side_effect = ValueError("No JSON")
    return resp


class TestWaterManagementAPI(unittest.TestCase):
    """Covers all 29 verification points using isolated temporary SQLite databases."""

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

    def _insert_event(
        self,
        *,
        zone_number: int,
        crop_name: str | None,
        data_mode: str,
        irrigation_mode: str = "automatic",
        start_dt: datetime,
        duration_minutes: float | None = 15.0,
        estimated_water_litres: float | None = 40.0,
        status: str = "COMPLETED",
    ) -> int:
        conn = db.get_db_connection(self.tmp_db)
        try:
            zone_id = conn.execute(
                "SELECT id FROM zones WHERE zone_number = ?", (zone_number,)
            ).fetchone()["id"]
            end_dt = start_dt + timedelta(minutes=duration_minutes or 0)
            now_iso = datetime.now(timezone.utc).isoformat()
            with conn:
                cur = conn.execute(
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
                return int(cur.lastrowid)
        finally:
            conn.close()

    def test_01_02_05_09_21_default_summary_null_capacity_and_empty_history(self) -> None:
        resp = self.client.get("/api/water/summary")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["data_mode"], "simulation")
        self.assertEqual(data["tank"]["level_pct"], 78)
        self.assertIsNone(data["tank"]["capacity_litres"])
        self.assertIsNone(data["tank"]["available_water_litres"])
        self.assertEqual(data["tank"]["status"], "sufficient")
        self.assertEqual(data["tank"]["sensor_status"], "available")

        # Empty history & no flow sensor assumption
        self.assertEqual(data["consumption"]["today_estimated_litres"], 0.0)
        self.assertEqual(data["consumption"]["weekly_estimated_litres"], 0.0)
        self.assertEqual(data["consumption"]["monthly_estimated_litres"], 0.0)
        self.assertIsNone(data["consumption"]["average_daily_estimated_litres"])
        self.assertEqual(data["consumption"]["measurement_type"], "estimated")
        self.assertEqual(data["daily_usage"], [])
        self.assertEqual(data["recent_records"], [])
        self.assertEqual(data["sensor_availability"]["flow_sensor"], "not_installed")
        self.assertNotIn("temperature", data["sensor_availability"])

    def test_03_04_07_08_configured_capacity_available_water_and_tank_statuses(self) -> None:
        self.client.put("/api/system/settings", json={"tank_capacity_litres": 2000, "low_tank_threshold_pct": 15})
        self.client.put("/api/simulation/state", json={"tank_level_pct": 75})

        ok = self.client.get("/api/water/summary").get_json()
        self.assertEqual(ok["tank"]["capacity_litres"], 2000.0)
        self.assertEqual(ok["tank"]["level_pct"], 75)
        self.assertEqual(ok["tank"]["available_water_litres"], 1500.0)
        self.assertEqual(ok["tank"]["status"], "sufficient")

        # Low tank status (<= 15%)
        self.client.put("/api/simulation/state", json={"tank_level_pct": 12})
        low = self.client.get("/api/water/summary").get_json()
        self.assertEqual(low["tank"]["available_water_litres"], 240.0)
        self.assertEqual(low["tank"]["status"], "low")

        # Empty tank status (0%)
        self.client.put("/api/simulation/state", json={"tank_level_pct": 0})
        empty = self.client.get("/api/water/summary").get_json()
        self.assertEqual(empty["tank"]["available_water_litres"], 0.0)
        self.assertEqual(empty["tank"]["status"], "empty")

    @patch("services.blynk_service.requests.get")
    def test_06_22_23_live_missing_tank_sensor_and_missing_zone2_pin(self, mock_get) -> None:
        db.update_system_settings({"data_mode": "live", "tank_capacity_litres": 1000}, db_path=self.tmp_db)
        flask_app_module.blynk_service = BlynkService(
            auth_token="valid-token",
            server_url="https://blr1.blynk.cloud",
        )
        # V0=45, V1=0, V2 (tank) missing, V3=0, V4=0, V5=0
        mock_get.side_effect = [
            _mock_response(200, json_data=True),  # connected
            _mock_response(200, json_data=45),    # V0
            _mock_response(200, json_data=0),     # V1
            _mock_response(200, text=""),         # V2 missing
            _mock_response(200, json_data=0),     # V3
            _mock_response(200, json_data=0),     # V4
            _mock_response(200, json_data=0),     # V5
        ]

        data = self.client.get("/api/water/summary").get_json()
        self.assertEqual(data["data_mode"], "live")
        self.assertIsNone(data["tank"]["level_pct"])
        self.assertIsNone(data["tank"]["available_water_litres"])
        self.assertEqual(data["tank"]["status"], "unavailable")
        self.assertEqual(data["sensor_availability"]["shared_water_level"], "unavailable")
        self.assertEqual(data["sensor_availability"]["zone1_soil_moisture"], "available")
        self.assertEqual(data["sensor_availability"]["zone2_soil_moisture"], "not_configured")
        self.assertEqual(data["sensor_availability"]["rain_detection"], "available")

    def test_10_to_17_consumption_summaries_zones_crops_and_daily_series(self) -> None:
        now = datetime.now(timezone.utc)
        today_dt = max(now.replace(hour=0, minute=0, second=1, microsecond=0), now - timedelta(minutes=10))
        three_days_ago = now - timedelta(days=3)
        fifteen_days_ago = now - timedelta(days=15)

        # Completed events
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", start_dt=today_dt, estimated_water_litres=40.0)
        self._insert_event(zone_number=2, crop_name="Rice", data_mode="simulation", start_dt=three_days_ago, estimated_water_litres=60.0)
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", start_dt=fifteen_days_ago, estimated_water_litres=50.0)
        # Non-completed or missing estimate should not inflate consumption totals
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", start_dt=today_dt, estimated_water_litres=999.0, status="CANCELLED")
        self._insert_event(zone_number=2, crop_name="Rice", data_mode="simulation", start_dt=today_dt, estimated_water_litres=None, status="COMPLETED")

        s7 = self.client.get("/api/water/summary?range=7d").get_json()
        self.assertEqual(s7["consumption"]["today_estimated_litres"], 40.0)
        self.assertEqual(s7["consumption"]["weekly_estimated_litres"], 100.0)
        self.assertEqual(s7["consumption"]["monthly_estimated_litres"], 150.0)
        self.assertEqual(s7["consumption"]["zone1_estimated_litres"], 40.0)
        self.assertEqual(s7["consumption"]["zone2_estimated_litres"], 60.0)
        self.assertEqual(s7["consumption"]["combined_estimated_litres"], 100.0)
        self.assertEqual(s7["consumption"]["average_daily_estimated_litres"], 50.0)

        # Crop-wise consumption
        crops_map = {(c["crop_name"], c["zone_number"]): c for c in s7["crop_consumption"]}
        self.assertEqual(crops_map[("Tomato", 1)]["estimated_water_litres"], 40.0)
        self.assertEqual(crops_map[("Tomato", 1)]["session_count"], 1)
        self.assertEqual(crops_map[("Rice", 2)]["estimated_water_litres"], 60.0)

        # Daily usage sorted ascending
        self.assertEqual(len(s7["daily_usage"]), 2)
        self.assertEqual(s7["daily_usage"][0]["zone2_estimated_litres"], 60.0)
        self.assertEqual(s7["daily_usage"][1]["zone1_estimated_litres"], 40.0)

        # 30d range includes all 3 completed events
        s30 = self.client.get("/api/water/summary?range=30d").get_json()
        self.assertEqual(s30["consumption"]["zone1_estimated_litres"], 90.0)
        self.assertEqual(s30["consumption"]["combined_estimated_litres"], 150.0)

    @patch("services.blynk_service.requests.get")
    def test_18_to_20_data_mode_filtering_simulation_live_all(self, mock_get) -> None:
        now = datetime.now(timezone.utc)
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", start_dt=now - timedelta(hours=2), estimated_water_litres=30.0)
        self._insert_event(zone_number=2, crop_name="Rice", data_mode="live", start_dt=now - timedelta(hours=1), estimated_water_litres=75.0)

        sim = self.client.get("/api/water/summary?data_mode=simulation").get_json()
        self.assertEqual(sim["history_data_mode_filter"], "simulation")
        self.assertEqual(sim["consumption"]["combined_estimated_litres"], 30.0)

        live_hist = self.client.get("/api/water/summary?data_mode=live").get_json()
        self.assertEqual(live_hist["history_data_mode_filter"], "live")
        self.assertEqual(live_hist["consumption"]["combined_estimated_litres"], 75.0)

        both = self.client.get("/api/water/summary?data_mode=all").get_json()
        self.assertEqual(both["history_data_mode_filter"], "all")
        self.assertEqual(both["consumption"]["combined_estimated_litres"], 105.0)
        self.assertEqual({r["data_mode"] for r in both["recent_records"]}, {"simulation", "live"})

    def test_24_25_invalid_params_and_pagination(self) -> None:
        now = datetime.now(timezone.utc)
        for i in range(5):
            self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", start_dt=now - timedelta(minutes=i), estimated_water_litres=10.0)

        p1 = self.client.get("/api/water/summary?page=1&per_page=2").get_json()
        self.assertEqual(len(p1["recent_records"]), 2)
        self.assertEqual(p1["recent_records_pagination"]["total_records"], 5)
        self.assertEqual(p1["recent_records_pagination"]["total_pages"], 3)
        self.assertTrue(p1["recent_records_pagination"]["has_next"])

        for q in ("range=1y", "zone=3", "data_mode=hybrid", "page=0", "per_page=101", "per_page=abc"):
            resp = self.client.get(f"/api/water/summary?{q}")
            self.assertEqual(resp.status_code, 400, f"Expected 400 for ?{q}")

    def test_26_live_telemetry_failure_preserves_history_without_simulation_fallback(self) -> None:
        now = datetime.now(timezone.utc)
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="live", start_dt=now - timedelta(minutes=10), estimated_water_litres=55.0)
        db.update_system_settings({"data_mode": "live", "tank_capacity_litres": 1000}, db_path=self.tmp_db)
        flask_app_module.blynk_service = BlynkService(auth_token="", server_url="")

        resp = self.client.get("/api/water/summary")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["data_mode"], "live")
        self.assertFalse(data["telemetry_status"]["ok"])
        self.assertEqual(data["telemetry_status"]["code"], "config_error")
        # Must NOT fall back to simulation's 78% tank level
        self.assertIsNone(data["tank"]["level_pct"])
        self.assertIsNone(data["tank"]["available_water_litres"])
        self.assertEqual(data["tank"]["status"], "unavailable")
        self.assertEqual(data["sensor_availability"]["shared_water_level"], "not_configured")
        # Historical live DB records still retrieved cleanly
        self.assertEqual(data["consumption"]["combined_estimated_litres"], 55.0)
        self.assertEqual(len(data["recent_records"]), 1)

    def test_27_28_29_real_db_preserved_readonly_blynk_and_all_routes(self) -> None:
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
        ):
            self.assertEqual(self.client.get(route).status_code, 200, f"Route {route} failed")

        # Real project DB remains untouched
        self.assertEqual(db.query_irrigation_events(data_mode="all"), [])
        self.assertIsNone(db.get_system_settings()["tank_capacity_litres"])
        self.assertEqual(len(db.get_all_crops()), 6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
