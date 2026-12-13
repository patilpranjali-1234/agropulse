"""Automated tests for Irrigation History REST API."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import app as flask_app_module
import database as db


class TestIrrigationHistoryAPI(unittest.TestCase):
    """Covers all 21 verification points using isolated temporary SQLite databases."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_db = os.path.join(self.tmpdir.name, "test_agropulse.db")
        db.initialize_database(self.tmp_db)
        flask_app_module.app.config["DB_PATH"] = self.tmp_db
        self.client = flask_app_module.app.test_client()

    def tearDown(self) -> None:
        flask_app_module.app.config.pop("DB_PATH", None)
        self.tmpdir.cleanup()

    def _insert_event(
        self,
        *,
        zone_number: int,
        crop_name: str | None,
        data_mode: str,
        irrigation_mode: str,
        start_dt: datetime,
        duration_minutes: float | None = 15.0,
        moisture_before_pct: int | None = 38,
        moisture_after_pct: int | None = 52,
        estimated_water_litres: float | None = 35.0,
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
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        zone_id,
                        crop_name,
                        data_mode,
                        irrigation_mode,
                        start_dt.isoformat(),
                        end_dt.isoformat(),
                        duration_minutes,
                        moisture_before_pct,
                        moisture_after_pct,
                        estimated_water_litres,
                        status,
                        now_iso,
                    ),
                )
                return int(cur.lastrowid)
        finally:
            conn.close()

    def test_01_empty_irrigation_history(self) -> None:
        resp = self.client.get("/api/irrigation/history?range=7d")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["data_mode_filter"], "simulation")
        self.assertEqual(data["events"], [])
        self.assertEqual(
            data["pagination"],
            {
                "total_records": 0,
                "current_page": 1,
                "per_page": 10,
                "total_pages": 0,
                "has_next": False,
                "has_previous": False,
            },
        )

    def test_02_to_07_17_18_19_zones_crops_modes_missing_moisture_and_labels(self) -> None:
        now = datetime.now(timezone.utc)
        self._insert_event(
            zone_number=1,
            crop_name="Tomato",
            data_mode="simulation",
            irrigation_mode="automatic",
            start_dt=now - timedelta(hours=2),
            moisture_before_pct=37,
            moisture_after_pct=50,
            estimated_water_litres=42.0,
        )
        self._insert_event(
            zone_number=2,
            crop_name="Rice",
            data_mode="simulation",
            irrigation_mode="manual",
            start_dt=now - timedelta(hours=1),
            moisture_before_pct=None,
            moisture_after_pct=None,
            estimated_water_litres=68.0,
        )

        # Zone 1 & Zone 2 both returned with zone_name, zone_number, and estimated labels
        all_resp = self.client.get("/api/irrigation/history").get_json()
        self.assertEqual(all_resp["pagination"]["total_records"], 2)
        ev_z2 = all_resp["events"][0]  # newest first
        ev_z1 = all_resp["events"][1]

        self.assertEqual(ev_z1["zone_number"], 1)
        self.assertEqual(ev_z1["zone_name"], "Zone 1")
        self.assertEqual(ev_z1["crop_name"], "Tomato")
        self.assertEqual(ev_z1["water_measurement_type"], "estimated")
        self.assertIn("Estimated", ev_z1["water_measurement_label"])

        # Missing moisture readings remain NULL (not 0)
        self.assertEqual(ev_z2["zone_number"], 2)
        self.assertEqual(ev_z2["zone_name"], "Zone 2")
        self.assertIsNone(ev_z2["moisture_before_pct"])
        self.assertIsNone(ev_z2["moisture_after_pct"])

        # Filter by zone
        z1_only = self.client.get("/api/irrigation/history?zone=1").get_json()
        self.assertEqual(z1_only["pagination"]["total_records"], 1)
        self.assertEqual(z1_only["events"][0]["zone_number"], 1)

        z2_only = self.client.get("/api/irrigation/history?zone=2").get_json()
        self.assertEqual(z2_only["pagination"]["total_records"], 1)
        self.assertEqual(z2_only["events"][0]["zone_number"], 2)

        # Filter by crop (case-insensitive)
        rice_only = self.client.get("/api/irrigation/history?crop=rice").get_json()
        self.assertEqual(rice_only["pagination"]["total_records"], 1)
        self.assertEqual(rice_only["events"][0]["crop_name"], "Rice")

        # Filter by Automatic / Manual mode
        auto_only = self.client.get("/api/irrigation/history?mode=automatic").get_json()
        self.assertEqual(auto_only["pagination"]["total_records"], 1)
        self.assertEqual(auto_only["events"][0]["irrigation_mode"], "automatic")

        manual_only = self.client.get("/api/irrigation/history?mode=manual").get_json()
        self.assertEqual(manual_only["pagination"]["total_records"], 1)
        self.assertEqual(manual_only["events"][0]["irrigation_mode"], "manual")

    def test_08_to_11_data_mode_filtering_simulation_live_active_and_all(self) -> None:
        now = datetime.now(timezone.utc)
        self._insert_event(
            zone_number=1,
            crop_name="Tomato",
            data_mode="simulation",
            irrigation_mode="automatic",
            start_dt=now - timedelta(hours=2),
        )
        self._insert_event(
            zone_number=1,
            crop_name="Tomato",
            data_mode="live",
            irrigation_mode="manual",
            start_dt=now - timedelta(hours=1),
        )

        # Explicit simulation / live filters
        sim_only = self.client.get("/api/irrigation/history?data_mode=simulation").get_json()
        self.assertEqual(sim_only["data_mode_filter"], "simulation")
        self.assertEqual(sim_only["pagination"]["total_records"], 1)
        self.assertEqual(sim_only["events"][0]["data_mode"], "simulation")

        live_only = self.client.get("/api/irrigation/history?data_mode=live").get_json()
        self.assertEqual(live_only["data_mode_filter"], "live")
        self.assertEqual(live_only["pagination"]["total_records"], 1)
        self.assertEqual(live_only["events"][0]["data_mode"], "live")

        # Active data mode (currently simulation -> 1 record; switch to live -> 1 live record)
        active_sim = self.client.get("/api/irrigation/history?data_mode=active").get_json()
        self.assertEqual(active_sim["data_mode_filter"], "simulation")
        self.assertEqual(active_sim["events"][0]["data_mode"], "simulation")

        db.update_system_settings({"data_mode": "live"}, db_path=self.tmp_db)
        active_live = self.client.get("/api/irrigation/history?data_mode=active").get_json()
        self.assertEqual(active_live["data_mode_filter"], "live")
        self.assertEqual(active_live["events"][0]["data_mode"], "live")

        # Explicit all returns both with clear data_mode on every record
        both = self.client.get("/api/irrigation/history?data_mode=all").get_json()
        self.assertEqual(both["data_mode_filter"], "all")
        self.assertEqual(both["pagination"]["total_records"], 2)
        self.assertEqual({e["data_mode"] for e in both["events"]}, {"simulation", "live"})

    def test_12_13_14_date_range_filters(self) -> None:
        now = datetime.now(timezone.utc)
        # Ensure "today" stays after UTC midnight even near midnight UTC
        today_event_dt = max(now.replace(hour=0, minute=0, second=1, microsecond=0), now - timedelta(minutes=5))
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", irrigation_mode="automatic", start_dt=today_event_dt)
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", irrigation_mode="automatic", start_dt=now - timedelta(days=3))
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", irrigation_mode="automatic", start_dt=now - timedelta(days=15))
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", irrigation_mode="automatic", start_dt=now - timedelta(days=45))

        self.assertEqual(self.client.get("/api/irrigation/history?range=today").get_json()["pagination"]["total_records"], 1)
        self.assertEqual(self.client.get("/api/irrigation/history?range=7d").get_json()["pagination"]["total_records"], 2)
        self.assertEqual(self.client.get("/api/irrigation/history?range=30d").get_json()["pagination"]["total_records"], 3)
        self.assertEqual(self.client.get("/api/irrigation/history?range=all").get_json()["pagination"]["total_records"], 4)

    def test_15_pagination(self) -> None:
        now = datetime.now(timezone.utc)
        for i in range(15):
            self._insert_event(
                zone_number=(1 if i % 2 == 0 else 2),
                crop_name="Tomato",
                data_mode="simulation",
                irrigation_mode="automatic",
                start_dt=now - timedelta(minutes=i),
            )

        p1 = self.client.get("/api/irrigation/history?page=1&per_page=6").get_json()
        self.assertEqual(len(p1["events"]), 6)
        self.assertEqual(
            p1["pagination"],
            {
                "total_records": 15,
                "current_page": 1,
                "per_page": 6,
                "total_pages": 3,
                "has_next": True,
                "has_previous": False,
            },
        )

        p3 = self.client.get("/api/irrigation/history?page=3&per_page=6").get_json()
        self.assertEqual(len(p3["events"]), 3)
        self.assertFalse(p3["pagination"]["has_next"])
        self.assertTrue(p3["pagination"]["has_previous"])

    def test_16_invalid_query_parameters_return_400(self) -> None:
        bad_queries = (
            "zone=3",
            "zone=0",
            "zone=abc",
            "mode=scheduled",
            "data_mode=hybrid",
            "range=1y",
            "page=0",
            "page=-2",
            "page=abc",
            "per_page=0",
            "per_page=-1",
            "per_page=101",
            "per_page=xyz",
        )
        for q in bad_queries:
            resp = self.client.get(f"/api/irrigation/history?{q}")
            self.assertEqual(resp.status_code, 400, f"Expected 400 for ?{q}")
            self.assertFalse(resp.get_json()["success"])

    def test_20_21_real_db_preserved_and_existing_routes_work(self) -> None:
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
        ):
            self.assertEqual(self.client.get(route).status_code, 200, f"Route {route} failed")

        # Real DB remains intact with 0 fabricated irrigation_events
        real_events = db.query_irrigation_events(data_mode="all")
        self.assertEqual(real_events, [])
        self.assertEqual(len(db.get_all_crops()), 6)
        self.assertEqual(len(db.get_all_zones()), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
