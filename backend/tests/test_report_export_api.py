"""Automated tests for CSV Report Export REST API."""

from __future__ import annotations

import csv
import io
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import app as flask_app_module
import database as db
from services.blynk_service import BlynkService


def _parse_csv_bytes(raw: bytes) -> list[list[str]]:
    assert raw.startswith(b"\xef\xbb\xbf"), "Missing UTF-8 BOM"
    text = raw.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text)))


class TestReportExportAPI(unittest.TestCase):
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
                        rain_detected, pump_status, zone1_moisture_pct, zone2_moisture_pct,
                        zone1_valve_status, zone2_valve_status
                    ) VALUES (?, ?, ?, ?, ?, 'OFF', ?, ?, 'CLOSED', 'CLOSED')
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
        moisture_before_pct: int | None = 38,
        moisture_after_pct: int | None = 52,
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
        finally:
            conn.close()

    def test_01_16_17_soil_moisture_csv_and_empty_headers(self) -> None:
        # 16. Empty dataset still returns valid CSV with headers
        empty_resp = self.client.get("/api/reports/export?type=soil_moisture")
        self.assertEqual(empty_resp.status_code, 200)
        self.assertEqual(empty_resp.headers["Content-Type"], "text/csv; charset=utf-8")
        rows = _parse_csv_bytes(empty_resp.data)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "Timestamp UTC")

        # 1 & 17. Real records with missing values preserved as blank ''
        now = datetime.now(timezone.utc)
        self._insert_telemetry(timestamp=now - timedelta(minutes=10), data_mode="simulation", esp32_connected=1, zone1_moisture_pct=44, zone2_moisture_pct=None)
        resp = self.client.get("/api/reports/export?type=soil_moisture")
        rows = _parse_csv_bytes(resp.data)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][1], "simulation")
        self.assertEqual(rows[1][3], "44")
        self.assertEqual(rows[1][4], "")  # blank, not 0

    def test_02_18_19_water_consumption_csv_missing_estimates_and_labels(self) -> None:
        now = datetime.now(timezone.utc)
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", irrigation_mode="automatic", start_dt=now - timedelta(hours=2), estimated_water_litres=42.5)
        self._insert_event(zone_number=2, crop_name="Rice", data_mode="simulation", irrigation_mode="manual", start_dt=now - timedelta(hours=1), estimated_water_litres=None)
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", irrigation_mode="automatic", start_dt=now, estimated_water_litres=99.0, status="CANCELLED")

        resp = self.client.get("/api/reports/export?type=water_consumption")
        self.assertEqual(resp.status_code, 200)
        rows = _parse_csv_bytes(resp.data)
        # Only 2 COMPLETED events (CANCELLED excluded)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1][8], "Estimated (no flow sensor)")
        self.assertEqual(rows[1][7], "")  # Rice missing estimate stays blank, not 0
        self.assertEqual(rows[2][7], "42.5")

    def test_03_04_irrigation_activity_and_crop_performance_csv(self) -> None:
        now = datetime.now(timezone.utc)
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", irrigation_mode="automatic", start_dt=now - timedelta(hours=2), duration_minutes=20.0, moisture_before_pct=36, moisture_after_pct=50, estimated_water_litres=40.0)
        self._insert_event(zone_number=2, crop_name="Wheat", data_mode="simulation", irrigation_mode="manual", start_dt=now - timedelta(hours=1), duration_minutes=10.0, moisture_before_pct=None, moisture_after_pct=None, estimated_water_litres=25.0)

        act_rows = _parse_csv_bytes(self.client.get("/api/reports/export?type=irrigation_activity").data)
        self.assertEqual(len(act_rows), 3)
        self.assertEqual(act_rows[1][3], "Wheat")
        self.assertEqual(act_rows[1][9], "")  # missing moisture_before_pct blank

        cp_rows = _parse_csv_bytes(self.client.get("/api/reports/export?type=crop_performance").data)
        self.assertEqual(len(cp_rows), 3)
        # Tomato (Zone 1) currently assigned = Yes; Wheat (Zone 2 historical) currently assigned = No
        cp_by_crop = {r[1]: r for r in cp_rows[1:]}
        self.assertEqual(cp_by_crop["Tomato"][4], "Yes")
        self.assertEqual(cp_by_crop["Tomato"][7], "40.0")
        self.assertEqual(cp_by_crop["Wheat"][4], "No")
        self.assertEqual(cp_by_crop["Wheat"][7], "25.0")

    def test_05_23_24_complete_farm_csv_and_no_secrets_or_paths(self) -> None:
        secret_token = "SUPER_SECRET_EXPORT_TOKEN_123"
        flask_app_module.blynk_service = BlynkService(auth_token=secret_token, server_url="https://blr1.blynk.cloud")
        now = datetime.now(timezone.utc)
        self._insert_telemetry(timestamp=now - timedelta(minutes=15), data_mode="simulation", esp32_connected=1, zone1_moisture_pct=42, zone2_moisture_pct=48)
        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", irrigation_mode="automatic", start_dt=now - timedelta(minutes=10), estimated_water_litres=30.0)

        with patch("services.blynk_service.requests.get") as mock_get:
            resp = self.client.get("/api/reports/export?type=complete")
            mock_get.assert_not_called()

        self.assertEqual(resp.status_code, 200)
        raw_text = resp.data.decode("utf-8-sig")
        self.assertNotIn(secret_token, raw_text)
        self.assertNotIn("blr1.blynk.cloud", raw_text)
        self.assertNotIn("test_agropulse.db", raw_text)
        self.assertNotIn(self.tmpdir.name, raw_text)

        rows = _parse_csv_bytes(resp.data)
        section_types = {r[0] for r in rows[1:]}
        self.assertEqual(
            section_types,
            {
                "system_settings",
                "zone_configuration",
                "crop_assignment",
                "soil_moisture_reading",
                "irrigation_activity",
                "estimated_water_consumption",
            },
        )

    def test_06_to_15_filters_zone_mode_range_and_crop(self) -> None:
        now = datetime.now(timezone.utc)
        today_dt = max(now.replace(hour=0, minute=0, second=5, microsecond=0), now - timedelta(minutes=5))
        self._insert_telemetry(timestamp=today_dt, data_mode="simulation", esp32_connected=1, zone1_moisture_pct=45, zone2_moisture_pct=55)
        self._insert_telemetry(timestamp=now - timedelta(days=10), data_mode="live", esp32_connected=1, zone1_moisture_pct=62, zone2_moisture_pct=None)

        self._insert_event(zone_number=1, crop_name="Tomato", data_mode="simulation", irrigation_mode="automatic", start_dt=today_dt, estimated_water_litres=30.0)
        self._insert_event(zone_number=2, crop_name="Rice", data_mode="live", irrigation_mode="manual", start_dt=now - timedelta(days=10), estimated_water_litres=70.0)

        # Zone 1 vs Zone 2 filter on soil_moisture
        z1_sm = _parse_csv_bytes(self.client.get("/api/reports/export?type=soil_moisture&zone=1&data_mode=all").data)
        self.assertEqual(z1_sm[1][4], "")  # Zone 2 blanked when zone=1
        z2_sm = _parse_csv_bytes(self.client.get("/api/reports/export?type=soil_moisture&zone=2&data_mode=all").data)
        self.assertEqual(z2_sm[1][3], "")  # Zone 1 blanked when zone=2

        # Simulation vs Live vs All vs Active on irrigation_activity
        self.assertEqual(len(_parse_csv_bytes(self.client.get("/api/reports/export?type=irrigation_activity&data_mode=simulation").data)), 2)
        self.assertEqual(len(_parse_csv_bytes(self.client.get("/api/reports/export?type=irrigation_activity&data_mode=live").data)), 2)
        all_rows = _parse_csv_bytes(self.client.get("/api/reports/export?type=irrigation_activity&data_mode=all").data)
        self.assertEqual(len(all_rows), 3)
        self.assertEqual({r[4] for r in all_rows[1:]}, {"simulation", "live"})

        # Active resolves to live after switching settings
        db.update_system_settings({"data_mode": "live"}, db_path=self.tmp_db)
        active_rows = _parse_csv_bytes(self.client.get("/api/reports/export?type=irrigation_activity&data_mode=active").data)
        self.assertEqual(active_rows[1][4], "live")

        # Range, irrigation_mode, and crop filters
        self.assertEqual(len(_parse_csv_bytes(self.client.get("/api/reports/export?type=irrigation_activity&data_mode=all&range=today").data)), 2)
        self.assertEqual(len(_parse_csv_bytes(self.client.get("/api/reports/export?type=irrigation_activity&data_mode=all&irrigation_mode=manual").data)), 2)
        self.assertEqual(len(_parse_csv_bytes(self.client.get("/api/reports/export?type=irrigation_activity&data_mode=all&crop=rice").data)), 2)

    def test_20_21_22_csv_escaping_utf8_safe_filenames_and_invalid_params(self) -> None:
        # 20. Escaping quotes, commas, and Unicode in farm_name
        db.update_system_settings({"farm_name": 'GreenValley, "North" Farm — Plot α'}, db_path=self.tmp_db)
        # 21. User-supplied crop text must NOT appear in filename
        resp = self.client.get('/api/reports/export?type=complete&crop=../evil"name.csv')
        self.assertEqual(resp.status_code, 200)
        cd = resp.headers["Content-Disposition"]
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self.assertEqual(cd, f'attachment; filename="agropulse_complete_{today_str}.csv"')
        rows = _parse_csv_bytes(resp.data)
        farm_row = next(r for r in rows[1:] if r[1] == "farm_name")
        self.assertEqual(farm_row[8], 'GreenValley, "North" Farm — Plot α')

        # 22. Reject invalid parameters including format=pdf
        for q in (
            "format=pdf",
            "format=xlsx",
            "type=unknown",
            "zone=3",
            "range=1y",
            "data_mode=hybrid",
            "irrigation_mode=timed",
        ):
            bad = self.client.get(f"/api/reports/export?{q}")
            self.assertEqual(bad.status_code, 400, f"Expected 400 for ?{q}")
            self.assertFalse(bad.get_json()["success"])

    def test_25_to_29_existing_endpoints_routes_and_real_db_preserved(self) -> None:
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
            "/api/reports/export",
        ):
            self.assertEqual(self.client.get(route).status_code, 200, f"Route {route} failed")

        # Real project DB remains intact
        self.assertEqual(db.query_irrigation_events(data_mode="all"), [])
        self.assertEqual(db.query_telemetry_readings(data_mode="all"), [])
        self.assertEqual(len(db.get_all_crops()), 6)
        self.assertEqual(len(db.get_all_zones()), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
