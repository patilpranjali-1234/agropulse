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


class TestIrrigationFrontend(unittest.TestCase):
    """Verify Step 23C Irrigation Control template, JS controller, simulation/live isolation, and APIs."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_irrigation_frontend.db")
        database.initialize_database(self.db_path)

        flask_app_module.app.config["TESTING"] = True
        flask_app_module.app.config["DB_PATH"] = self.db_path
        self.original_blynk = flask_app_module.blynk_service
        self.client = flask_app_module.app.test_client()

    def tearDown(self):
        flask_app_module.app.config.pop("DB_PATH", None)
        flask_app_module.blynk_service = self.original_blynk
        self.temp_dir.cleanup()

    def test_01_to_04_15_to_23_template_scripts_and_safety_hooks(self):
        with self.client.get("/irrigation") as resp:
            self.assertEqual(resp.status_code, 200)
            html = resp.get_data(as_text=True)

        # Script order: agropulse-api.js before irrigation-control.js
        api_idx = html.find("/static/js/agropulse-api.js")
        irr_idx = html.find("/static/js/irrigation-control.js")
        self.assertNotEqual(api_idx, -1)
        self.assertNotEqual(irr_idx, -1)
        self.assertLess(api_idx, irr_idx)

        # Navigation links preserved
        for nav in ['href="/"', 'href="/crops"', 'href="/irrigation"', 'href="/water"', 'href="/analytics"', 'href="/settings"']:
            self.assertIn(nav, html)

        # Two-zone valve cards, shared pump card, mode display, empty history, confirmation modal
        self.assertIn('id="main-pump-btn"', html)
        self.assertIn('id="zone1-control-card"', html)
        self.assertIn('id="zone2-control-card"', html)
        self.assertIn('id="z1-valve-btn"', html)
        self.assertIn('id="z2-valve-btn"', html)
        self.assertIn('id="live-hardware-notice"', html)
        self.assertIn('id="activity-empty-state"', html)
        self.assertIn('id="confirm-modal"', html)
        self.assertIn('id="irrigation-refresh-btn"', html)
        self.assertNotIn("28°C", html)
        self.assertNotIn("ESP32-NODE-01", html)
        self.assertNotIn("GPIO-26", html)
        self.assertNotIn("btn-select-manual", html)

        with self.client.get("/static/js/irrigation-control.js") as js_resp:
            self.assertEqual(js_resp.status_code, 200)
            js_code = js_resp.get_data(as_text=True)

        for endpoint in [
            "/api/system/state",
            "/api/system/settings",
            "/api/zones",
            "/api/water/summary",
            "/api/irrigation/history",
            "/api/simulation/state",
        ]:
            self.assertIn(endpoint, js_code)

        # Verify read-only Live Mode protections, missing valve message, refresh/stale handling, no Blynk writes
        self.assertIn("Valve status unavailable – hardware feedback not configured.", js_code)
        self.assertIn("Hardware Control Disabled (Live)", js_code)
        self.assertIn("Crop not assigned", js_code)
        self.assertIn("15000", js_code)
        self.assertIn("Retaining last known telemetry values", js_code)
        self.assertNotIn("postJSON", js_code)
        self.assertNotIn("deleteJSON", js_code)
        self.assertNotIn("/api/blynk/write", js_code)
        self.assertNotIn("external/api/update", js_code)

    def test_05_to_14_simulation_pump_valves_and_live_non_inference(self):
        # Global settings & initial two-zone state
        settings = self.client.get("/api/system/settings").get_json()["settings"]
        self.assertEqual(settings["data_mode"], "simulation")
        self.assertEqual(settings["irrigation_mode"], "automatic")

        zones = self.client.get("/api/zones").get_json()["zones"]
        self.assertEqual(zones[0]["crop"]["name"], "Tomato")
        self.assertIsNone(zones[1]["crop"])

        # Simulate Pump ON (without touching valves)
        pump_on_res = self.client.put("/api/simulation/state", json={"pump_on": True})
        self.assertEqual(pump_on_res.status_code, 200)
        st1 = self.client.get("/api/system/state").get_json()
        self.assertEqual(st1["global"]["pump_status"], "ON")
        self.assertEqual(st1["zones"][0]["valve_status"], "CLOSED")
        self.assertEqual(st1["zones"][1]["valve_status"], "CLOSED")

        # Simulate Zone 1 & Zone 2 Valve updates independently
        v1_res = self.client.put("/api/simulation/state", json={"zone1_valve_open": True})
        self.assertEqual(v1_res.status_code, 200)
        v2_res = self.client.put("/api/simulation/state", json={"zone2_valve_open": True})
        self.assertEqual(v2_res.status_code, 200)
        st2 = self.client.get("/api/system/state").get_json()
        self.assertEqual(st2["zones"][0]["valve_status"], "OPEN")
        self.assertEqual(st2["zones"][0]["irrigation_status"], "irrigating")
        self.assertEqual(st2["zones"][1]["valve_status"], "OPEN")
        self.assertIsNone(st2["zones"][1]["crop"])

        # Simulate Pump OFF + low water + rain warnings reflected cleanly
        self.client.put(
            "/api/simulation/state",
            json={"pump_on": False, "tank_level_pct": 10, "rain_detected": True},
        )
        st3 = self.client.get("/api/system/state").get_json()
        self.assertEqual(st3["global"]["pump_status"], "OFF")
        self.assertEqual(st3["global"]["tank_level_pct"], 10)
        self.assertTrue(st3["global"]["rain_detected"])

        # Switch to Live Mode -> PUT /api/simulation/state MUST fail (409) without false success
        self.assertEqual(self.client.put("/api/system/settings", json={"data_mode": "live"}).status_code, 200)
        sim_rejected = self.client.put("/api/simulation/state", json={"pump_on": True})
        self.assertEqual(sim_rejected.status_code, 409)
        self.assertFalse(sim_rejected.get_json()["success"])

        # Mock Blynk with pump_command=ON (V1=1) and unmapped pump/valve status pins -> NEVER infer status
        mock_blynk = BlynkService(auth_token="tok", server_url="https://blynk.example")
        flask_app_module.blynk_service = mock_blynk

        def fake_get(url, params=None, timeout=None):
            if "isHardwareConnected" in url:
                return _mock_response(200, True)
            if "V1" in url or (params and "V1" in params):
                return _mock_response(200, 1)
            return _mock_response(200, None)

        with patch("requests.get", side_effect=fake_get):
            live_st = self.client.get("/api/system/state").get_json()
            self.assertEqual(live_st["data_mode"], "live")
            self.assertEqual(live_st["global"]["pump_command"], "ON")
            self.assertIsNone(live_st["global"]["pump_status"])
            self.assertIsNone(live_st["zones"][0]["valve_status"])
            self.assertIsNone(live_st["zones"][1]["valve_status"])

        # History endpoint empty by default
        hist = self.client.get(
            "/api/irrigation/history?range=7d&zone=all&data_mode=active&page=1&per_page=10"
        ).get_json()
        self.assertEqual(hist["events"], [])

    def test_24_all_other_five_pages_render(self):
        for route in ["/", "/crops", "/water", "/analytics", "/settings"]:
            with self.client.get(route) as resp:
                self.assertEqual(resp.status_code, 200, f"Route {route} failed")


if __name__ == "__main__":
    unittest.main()
