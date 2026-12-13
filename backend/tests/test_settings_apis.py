"""Automated tests for System Settings REST APIs."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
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


class TestSystemSettingsAPIs(unittest.TestCase):
    """Covers all 23 verification points using isolated temporary SQLite databases."""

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

    def test_01_19_get_system_settings_and_no_token_exposed(self) -> None:
        secret_token = "SECRET_BLYNK_TOKEN_DO_NOT_LEAK"
        flask_app_module.blynk_service = BlynkService(
            auth_token=secret_token,
            server_url="https://blr1.blynk.cloud",
        )
        with patch("services.blynk_service.requests.get") as mock_get:
            resp = self.client.get("/api/system/settings")
            # Must not trigger unnecessary Blynk HTTP requests
            mock_get.assert_not_called()

        self.assertEqual(resp.status_code, 200)
        raw_text = resp.get_data(as_text=True)
        self.assertNotIn(secret_token, raw_text)
        self.assertNotIn("blr1.blynk.cloud", raw_text)

        data = resp.get_json()
        self.assertTrue(data["success"])
        s = data["settings"]
        self.assertEqual(s["farm_name"], "GreenValley Farm")
        self.assertIsNone(s["tank_capacity_litres"])
        self.assertEqual(s["low_tank_threshold_pct"], 15)
        self.assertEqual(s["data_mode"], "simulation")
        self.assertEqual(s["irrigation_mode"], "automatic")
        self.assertTrue(s["rain_protection_enabled"])
        self.assertTrue(s["low_tank_protection_enabled"])

        b = data["blynk"]
        self.assertEqual(b["template_id"], "TMPL31jG9mpGJ")
        self.assertEqual(b["device_name"], "AGROPULSE_ESP32_01")
        self.assertTrue(b["configured"])
        self.assertEqual(b["connection_status"], "not_verified")

        # Unconfigured Blynk reports not_configured
        flask_app_module.blynk_service = BlynkService(auth_token="", server_url="")
        unconf = self.client.get("/api/system/settings").get_json()["blynk"]
        self.assertFalse(unconf["configured"])
        self.assertEqual(unconf["connection_status"], "not_configured")

    def test_02_to_04_18_update_farm_fields_and_partial_preservation(self) -> None:
        r1 = self.client.put("/api/system/settings", json={"farm_name": "Sunrise Acres"})
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.get_json()["settings"]["farm_name"], "Sunrise Acres")
        self.assertEqual(r1.get_json()["settings"]["farm_location"], "Plot A, Pune Region")

        r2 = self.client.put("/api/system/settings", json={"farm_location": "North Sector B"})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.get_json()["settings"]["farm_location"], "North Sector B")
        self.assertEqual(r2.get_json()["settings"]["farm_name"], "Sunrise Acres")

        r3 = self.client.put("/api/system/settings", json={"farm_size": "25 Acres", "soil_type": "Clay Loam"})
        self.assertEqual(r3.status_code, 200)
        s = r3.get_json()["settings"]
        self.assertEqual(s["farm_size"], "25 Acres")
        self.assertEqual(s["soil_type"], "Clay Loam")
        self.assertEqual(s["farm_name"], "Sunrise Acres")

        # Empty farm_name rejected
        self.assertEqual(self.client.put("/api/system/settings", json={"farm_name": "   "}).status_code, 400)
        self.assertEqual(self.client.put("/api/system/settings", json={"farm_name": None}).status_code, 400)

    def test_05_06_07_tank_capacity_set_reset_null_and_validation(self) -> None:
        r_set = self.client.put("/api/system/settings", json={"tank_capacity_litres": 2000})
        self.assertEqual(r_set.status_code, 200)
        self.assertEqual(r_set.get_json()["settings"]["tank_capacity_litres"], 2000.0)

        r_null = self.client.put("/api/system/settings", json={"tank_capacity_litres": None})
        self.assertEqual(r_null.status_code, 200)
        self.assertIsNone(r_null.get_json()["settings"]["tank_capacity_litres"])

        for bad_cap in (0, -50, -0.5, True, "1000"):
            r_bad = self.client.put("/api/system/settings", json={"tank_capacity_litres": bad_cap})
            self.assertEqual(r_bad.status_code, 400, f"Expected 400 for tank_capacity_litres={bad_cap!r}")

    def test_08_to_11_17_thresholds_modes_booleans_and_unknown_fields(self) -> None:
        r_thresh = self.client.put("/api/system/settings", json={"low_tank_threshold_pct": 20})
        self.assertEqual(r_thresh.status_code, 200)
        self.assertEqual(r_thresh.get_json()["settings"]["low_tank_threshold_pct"], 20)

        for bad_pct in (-1, 101, 15.5, True, "20"):
            self.assertEqual(
                self.client.put("/api/system/settings", json={"low_tank_threshold_pct": bad_pct}).status_code,
                400,
            )

        r_mode = self.client.put("/api/system/settings", json={"irrigation_mode": "manual"})
        self.assertEqual(r_mode.status_code, 200)
        self.assertEqual(r_mode.get_json()["settings"]["irrigation_mode"], "manual")

        self.assertEqual(self.client.put("/api/system/settings", json={"irrigation_mode": "scheduled"}).status_code, 400)
        self.assertEqual(self.client.put("/api/system/settings", json={"data_mode": "hybrid"}).status_code, 400)
        self.assertEqual(self.client.put("/api/system/settings", json={"rain_protection_enabled": "yes"}).status_code, 400)
        self.assertEqual(self.client.put("/api/system/settings", json={"rain_protection_enabled": 1}).status_code, 400)
        self.assertEqual(self.client.put("/api/system/settings", json={"unknown_setting": True}).status_code, 400)
        self.assertEqual(self.client.put("/api/system/settings", data="not-json", content_type="application/json").status_code, 400)

    @patch("services.blynk_service.requests.get")
    def test_12_to_16_20_mode_switching_persistence_and_provider_selection(self, mock_get) -> None:
        sim_before = db.get_simulation_state(db_path=self.tmp_db)
        flask_app_module.blynk_service = BlynkService(
            auth_token="valid-token",
            server_url="https://blr1.blynk.cloud",
        )

        # 12. Switch Simulation -> Live (must NOT call Blynk during switch!)
        r_live = self.client.put("/api/system/settings", json={"data_mode": "live"})
        self.assertEqual(r_live.status_code, 200)
        self.assertEqual(r_live.get_json()["settings"]["data_mode"], "live")
        mock_get.assert_not_called()

        # 15. simulation_state untouched
        self.assertEqual(db.get_simulation_state(db_path=self.tmp_db), sim_before)

        # 14. Persists across restart (re-running initialize_database)
        db.initialize_database(self.tmp_db)
        self.assertEqual(self.client.get("/api/system/settings").get_json()["settings"]["data_mode"], "live")

        # 20. GET /api/system/state selects BlynkTelemetryProvider in Live Mode
        mock_get.side_effect = [
            _mock_response(200, json_data=True),
            _mock_response(200, json_data=51),  # V0
            _mock_response(200, json_data=0),   # V1
            _mock_response(200, json_data=66),  # V2
            _mock_response(200, json_data=0),   # V3
            _mock_response(200, json_data=0),   # V4
            _mock_response(200, json_data=0),   # V5
        ]
        live_state = self.client.get("/api/system/state").get_json()
        self.assertEqual(live_state["data_mode"], "live")
        self.assertEqual(live_state["source"], "blynk_live")
        self.assertEqual(live_state["zones"][0]["soil_moisture_pct"], 51)
        self.assertEqual(live_state["global"]["tank_level_pct"], 66)

        # 13. Switch Live -> Simulation (must NOT copy live readings into simulation_state!)
        r_sim = self.client.put("/api/system/settings", json={"data_mode": "simulation"})
        self.assertEqual(r_sim.status_code, 200)
        self.assertEqual(r_sim.get_json()["settings"]["data_mode"], "simulation")
        self.assertEqual(db.get_simulation_state(db_path=self.tmp_db), sim_before)

        # 20. GET /api/system/state selects SimulationTelemetryProvider again
        sim_state = self.client.get("/api/system/state").get_json()
        self.assertEqual(sim_state["data_mode"], "simulation")
        self.assertEqual(sim_state["source"], "simulation_database")
        self.assertEqual(sim_state["zones"][0]["soil_moisture_pct"], 42)
        self.assertEqual(sim_state["global"]["tank_level_pct"], 78)

    @patch("services.blynk_service.requests.get")
    def test_21_22_23_existing_routes_endpoints_and_real_db_preserved(self, mock_get) -> None:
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
            "/api/system/state",
            "/api/simulation/state",
            "/api/system/settings",
        ):
            self.assertEqual(self.client.get(route).status_code, 200, f"Route {route} failed")

        flask_app_module.blynk_service = BlynkService(auth_token="valid-token", server_url="https://blr1.blynk.cloud")
        mock_get.return_value = _mock_response(200, json_data=True)
        self.assertEqual(self.client.get("/api/blynk/status").status_code, 200)

        # Real DB remains untouched
        real_settings = db.get_system_settings()
        self.assertEqual(real_settings["farm_name"], "GreenValley Farm")
        self.assertIsNone(real_settings["tank_capacity_litres"])
        self.assertEqual(real_settings["data_mode"], "simulation")
        self.assertEqual(real_settings["irrigation_mode"], "automatic")


if __name__ == "__main__":
    unittest.main(verbosity=2)
