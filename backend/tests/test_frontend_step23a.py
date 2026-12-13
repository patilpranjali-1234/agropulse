import os
import tempfile
import unittest
from unittest.mock import patch

import sys

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import app as flask_app_module
import database


class FrontendStep23ATests(unittest.TestCase):
    """Verify Step 23A static assets, rendered templates, and Settings/Crop Management API flows."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_step23a.db")
        database.initialize_database(self.db_path)

        flask_app_module.app.config["TESTING"] = True
        flask_app_module.app.config["DB_PATH"] = self.db_path
        self.client = flask_app_module.app.test_client()

    def tearDown(self):
        flask_app_module.app.config.pop("DB_PATH", None)
        self.temp_dir.cleanup()

    def test_all_six_page_routes_render(self):
        for route in ["/", "/crops", "/irrigation", "/water", "/analytics", "/settings"]:
            resp = self.client.get(route)
            self.assertEqual(resp.status_code, 200, f"Route {route} failed to render")

    def test_static_js_files_served_and_safe(self):
        for js_path in [
            "/static/js/agropulse-api.js",
            "/static/js/settings.js",
            "/static/js/crop-management.js",
        ]:
            with self.client.get(js_path) as resp:
                self.assertEqual(resp.status_code, 200, f"Static JS {js_path} not served")
                body = resp.get_data(as_text=True)
                self.assertNotIn("BLYNK_AUTH_TOKEN=", body)
                self.assertNotIn("TMPL31jG9mpGJ", body)

    def test_settings_template_wiring_and_no_demo_placeholders(self):
        resp = self.client.get("/settings")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)

        self.assertIn("/static/js/agropulse-api.js", html)
        self.assertIn("/static/js/settings.js", html)
        self.assertIn('id="mode-btn-simulation"', html)
        self.assertIn('id="mode-btn-live"', html)
        self.assertIn('id="pref-low-tank-threshold"', html)
        self.assertIn('id="test-blynk-btn"', html)
        self.assertIn("AGROPULSE_ESP32_01", html)
        self.assertNotIn("ESP32-NODE-01", html)
        self.assertNotIn("Healthy (42ms)", html)
        self.assertNotIn("agropulse-demo-token-placeholder", html)
        self.assertNotIn("TMPL4xAgPulse01", html)

    def test_crop_management_template_wiring_and_no_hardcoded_demo_data(self):
        resp = self.client.get("/crops")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)

        self.assertIn("/static/js/agropulse-api.js", html)
        self.assertIn("/static/js/crop-management.js", html)
        self.assertIn('id="zone-tab-1"', html)
        self.assertIn('id="zone-tab-2"', html)
        self.assertIn('id="rec-current-moisture"', html)
        self.assertIn('id="add-crop-modal"', html)
        self.assertIn("AGROPULSE_ESP32_01", html)
        self.assertNotIn("ESP32-NODE-01", html)
        self.assertNotIn("Blynk Virtual Pins (Demo)", html)
        self.assertNotIn("const crops = [", html)

    def test_settings_api_persistence_and_mode_switching_flow(self):
        # Initial state: tank capacity null, data_mode simulation, connection_status not_verified
        initial = self.client.get("/api/system/settings")
        self.assertEqual(initial.status_code, 200)
        data = initial.get_json()
        self.assertTrue(data["success"])
        self.assertIsNone(data["settings"]["tank_capacity_litres"])
        self.assertEqual(data["settings"]["data_mode"], "simulation")
        self.assertNotIn("auth_token", data["blynk"])
        self.assertIn(data["blynk"]["connection_status"], ("not_verified", "not_configured"))

        # Update farm profile + tank capacity
        update_farm = self.client.put(
            "/api/system/settings",
            json={
                "farm_name": "Sunrise Plot",
                "farm_location": "Nashik",
                "farm_size": "8 Acres",
                "soil_type": "Clay Loam",
                "tank_capacity_litres": 2500,
            },
        )
        self.assertEqual(update_farm.status_code, 200)
        updated_settings = update_farm.get_json()["settings"]
        self.assertEqual(updated_settings["farm_name"], "Sunrise Plot")
        self.assertEqual(updated_settings["tank_capacity_litres"], 2500.0)
        self.assertEqual(updated_settings["data_mode"], "simulation")

        # Switch data_mode to live and verify simulation settings didn't alter tank capacity
        update_mode = self.client.put(
            "/api/system/settings",
            json={
                "data_mode": "live",
                "irrigation_mode": "manual",
                "low_tank_threshold_pct": 20,
                "rain_protection_enabled": False,
                "low_tank_protection_enabled": True,
            },
        )
        self.assertEqual(update_mode.status_code, 200)
        mode_settings = update_mode.get_json()["settings"]
        self.assertEqual(mode_settings["data_mode"], "live")
        self.assertEqual(mode_settings["irrigation_mode"], "manual")
        self.assertEqual(mode_settings["tank_capacity_litres"], 2500.0)
        self.assertEqual(mode_settings["low_tank_threshold_pct"], 20)
        self.assertFalse(mode_settings["rain_protection_enabled"])

    def test_crop_and_two_zone_independent_flow(self):
        # 6 seeded crops, Zone 1 Tomato, Zone 2 unassigned
        crops_resp = self.client.get("/api/crops").get_json()
        self.assertEqual(crops_resp["count"], 6)

        zones_resp = self.client.get("/api/zones").get_json()["zones"]
        self.assertEqual(zones_resp[0]["crop"]["name"], "Tomato")
        self.assertIsNone(zones_resp[1]["crop"])

        # Add custom crop
        create_resp = self.client.post(
            "/api/crops",
            json={
                "name": "Bell Pepper",
                "category": "Vegetable",
                "growth_stage": "Seedling",
                "default_min_moisture": 45,
                "default_max_moisture": 65,
                "description": "Warm-season vegetable requiring steady moisture.",
            },
        )
        self.assertEqual(create_resp.status_code, 201)
        pepper_id = create_resp.get_json()["crop"]["id"]

        # Assign Bell Pepper to Zone 2 -> defaults populate without altering Zone 1
        assign_z2 = self.client.put("/api/zones/2", json={"crop_id": pepper_id})
        self.assertEqual(assign_z2.status_code, 200)
        z2 = assign_z2.get_json()["zone"]
        self.assertEqual(z2["crop"]["name"], "Bell Pepper")
        self.assertEqual(z2["min_moisture"], 45)
        self.assertEqual(z2["max_moisture"], 65)

        # Cannot delete custom crop while assigned to Zone 2
        del_in_use = self.client.delete(f"/api/crops/{pepper_id}")
        self.assertEqual(del_in_use.status_code, 409)

        # Customize Zone 2 thresholds independently -> Zone 1 stays 40-60
        custom_z2 = self.client.put("/api/zones/2", json={"min_moisture": 50, "max_moisture": 70})
        self.assertEqual(custom_z2.status_code, 200)
        all_zones = self.client.get("/api/zones").get_json()["zones"]
        self.assertEqual(all_zones[0]["crop"]["name"], "Tomato")
        self.assertEqual(all_zones[0]["min_moisture"], 40)
        self.assertEqual(all_zones[0]["max_moisture"], 60)
        self.assertEqual(all_zones[1]["min_moisture"], 50)
        self.assertEqual(all_zones[1]["max_moisture"], 70)

        # Switch Zone 2 to Rice so Bell Pepper is unused, then delete custom crop
        rice = next(c for c in crops_resp["crops"] if c["name"] == "Rice")
        self.client.put("/api/zones/2", json={"crop_id": rice["id"]})
        del_ok = self.client.delete(f"/api/crops/{pepper_id}")
        self.assertEqual(del_ok.status_code, 200)


if __name__ == "__main__":
    unittest.main()
