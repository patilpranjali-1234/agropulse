"""Automated tests for Crop Management and Two-Zone REST APIs."""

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


class TestCropAndZoneAPIs(unittest.TestCase):
    """Covers all 20 verification points using isolated temporary SQLite databases."""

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

    def test_01_get_all_crops(self) -> None:
        resp = self.client.get("/api/crops")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["count"], 6)
        self.assertEqual([c["name"] for c in data["crops"]], ["Tomato", "Rice", "Wheat", "Maize", "Potato", "Cotton"])

    def test_02_get_individual_crop(self) -> None:
        resp = self.client.get("/api/crops/1")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(data["crop"]["name"], "Tomato")
        self.assertEqual(data["crop"]["default_min_moisture"], 40)
        self.assertEqual(data["crop"]["default_max_moisture"], 60)
        self.assertFalse(data["crop"]["is_custom"])

        missing = self.client.get("/api/crops/999")
        self.assertEqual(missing.status_code, 404)
        self.assertFalse(missing.get_json()["success"])

    def test_03_04_add_custom_crop_and_reject_duplicate(self) -> None:
        payload = {
            "name": "Bell Pepper",
            "category": "Vegetable",
            "growth_stage": "Vegetative",
            "default_min_moisture": 45,
            "default_max_moisture": 65,
            "description": "Sweet pepper needing consistent moisture.",
            "irrigation_guidance": "Drip irrigate in morning.",
            "agronomic_info_json": json.dumps({"badge": "Warm-Season Pepper"}),
            "image_key": "crop_bell_pepper.jpg",
        }
        resp = self.client.post("/api/crops", json=payload)
        self.assertEqual(resp.status_code, 201)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertTrue(data["crop"]["is_custom"])
        self.assertEqual(data["crop"]["name"], "Bell Pepper")
        self.assertEqual(data["crop"]["agronomic_info"]["badge"], "Warm-Season Pepper")

        dup = self.client.post("/api/crops", json={"name": "bell pepper", "category": "Vegetable", "default_min_moisture": 40, "default_max_moisture": 60})
        self.assertEqual(dup.status_code, 409)
        self.assertFalse(dup.get_json()["success"])
        self.assertEqual(dup.get_json()["code"], "duplicate_crop")

    def test_05_06_update_crop_and_reject_invalid_thresholds(self) -> None:
        created = self.client.post(
            "/api/crops",
            json={
                "name": "Spinach",
                "category": "Vegetable",
                "default_min_moisture": 50,
                "default_max_moisture": 70,
            },
        ).get_json()["crop"]

        upd = self.client.put(
            f"/api/crops/{created['id']}",
            json={"default_min_moisture": 55, "default_max_moisture": 75, "growth_stage": "Harvest Ready"},
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.get_json()["crop"]["default_min_moisture"], 55)
        self.assertEqual(upd.get_json()["crop"]["growth_stage"], "Harvest Ready")

        # Invalid moisture thresholds rejected
        for bad in (
            {"default_min_moisture": -5, "default_max_moisture": 50},
            {"default_min_moisture": 40, "default_max_moisture": 110},
            {"default_min_moisture": 70, "default_max_moisture": 50},
            {"default_min_moisture": 45.5, "default_max_moisture": 60},
        ):
            r = self.client.put(f"/api/crops/{created['id']}", json=bad)
            self.assertEqual(r.status_code, 400, f"Expected 400 for {bad}")
            self.assertFalse(r.get_json()["success"])

    def test_07_08_09_delete_custom_crop_and_protect_seeded_and_assigned(self) -> None:
        # 8. Seeded crop deletion prevented
        seeded_del = self.client.delete("/api/crops/1")
        self.assertEqual(seeded_del.status_code, 403)
        self.assertEqual(seeded_del.get_json()["code"], "seeded_crop_protected")

        # Create custom crop & assign to Zone 2
        custom = self.client.post(
            "/api/crops",
            json={"name": "Strawberry", "category": "Fruit", "default_min_moisture": 55, "default_max_moisture": 75},
        ).get_json()["crop"]
        self.client.put("/api/zones/2", json={"crop_id": custom["id"]})

        # 9. Zone-assigned crop deletion prevented
        assigned_del = self.client.delete(f"/api/crops/{custom['id']}")
        self.assertEqual(assigned_del.status_code, 409)
        self.assertEqual(assigned_del.get_json()["code"], "crop_in_use")

        # Unassign Zone 2, then 7. delete custom crop succeeds
        self.client.put("/api/zones/2", json={"crop_id": None})
        ok_del = self.client.delete(f"/api/crops/{custom['id']}")
        self.assertEqual(ok_del.status_code, 200)
        self.assertTrue(ok_del.get_json()["success"])
        self.assertEqual(self.client.get(f"/api/crops/{custom['id']}").status_code, 404)

    def test_10_11_get_both_and_individual_zones(self) -> None:
        resp = self.client.get("/api/zones")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["success"])
        self.assertEqual(len(data["zones"]), 2)

        z1 = self.client.get("/api/zones/1").get_json()["zone"]
        self.assertEqual(z1["zone_number"], 1)
        self.assertEqual(z1["crop"]["name"], "Tomato")
        self.assertEqual(z1["min_moisture"], 40)
        self.assertEqual(z1["max_moisture"], 60)
        self.assertEqual(z1["sensor_label"], "Soil Moisture Sensor 1")
        self.assertEqual(z1["valve_label"], "Valve 1")

        z2 = self.client.get("/api/zones/2").get_json()["zone"]
        self.assertEqual(z2["zone_number"], 2)
        self.assertIsNone(z2["crop"])
        self.assertIsNone(z2["min_moisture"])
        self.assertIsNone(z2["max_moisture"])

    def test_12_to_16_independent_zone_updates_defaults_and_custom_thresholds(self) -> None:
        # 12 & 15. Assign Rice (id=2, 70-85%) to Zone 2 -> populates Rice defaults
        z2_rice = self.client.put("/api/zones/2", json={"crop_id": 2})
        self.assertEqual(z2_rice.status_code, 200)
        z2_data = z2_rice.get_json()["zone"]
        self.assertEqual(z2_data["crop"]["name"], "Rice")
        self.assertEqual(z2_data["min_moisture"], 70)
        self.assertEqual(z2_data["max_moisture"], 85)

        # 13. Update Zone 1 without affecting Zone 2
        z1_upd = self.client.put("/api/zones/1", json={"min_moisture": 44, "max_moisture": 62, "zone_name": "North Tomato Plot"})
        self.assertEqual(z1_upd.status_code, 200)
        z1_after = self.client.get("/api/zones/1").get_json()["zone"]
        z2_after = self.client.get("/api/zones/2").get_json()["zone"]
        self.assertEqual(z1_after["zone_name"], "North Tomato Plot")
        self.assertEqual(z1_after["min_moisture"], 44)
        self.assertEqual(z1_after["max_moisture"], 62)
        self.assertEqual(z2_after["crop"]["name"], "Rice")
        self.assertEqual(z2_after["min_moisture"], 70)

        # 14 & 16. Customize Zone 2 thresholds without affecting Zone 1, and verify persistence
        z2_custom = self.client.put("/api/zones/2", json={"min_moisture": 68, "max_moisture": 82, "enabled": False})
        self.assertEqual(z2_custom.status_code, 200)
        z2_final = self.client.get("/api/zones/2").get_json()["zone"]
        z1_final = self.client.get("/api/zones/1").get_json()["zone"]
        self.assertEqual(z2_final["min_moisture"], 68)
        self.assertEqual(z2_final["max_moisture"], 82)
        self.assertFalse(z2_final["enabled"])
        self.assertEqual(z1_final["min_moisture"], 44)
        self.assertTrue(z1_final["enabled"])

    def test_17_18_reject_invalid_zone_crop_id_and_pin_fields(self) -> None:
        self.assertEqual(self.client.get("/api/zones/3").status_code, 400)
        self.assertEqual(self.client.put("/api/zones/0", json={"enabled": True}).status_code, 400)
        self.assertEqual(self.client.put("/api/zones/3", json={"enabled": True}).status_code, 400)

        bad_crop = self.client.put("/api/zones/2", json={"crop_id": 9999})
        self.assertEqual(bad_crop.status_code, 400)
        self.assertFalse(bad_crop.get_json()["success"])

        bad_thresh = self.client.put("/api/zones/1", json={"min_moisture": 80, "max_moisture": 40})
        self.assertEqual(bad_thresh.status_code, 400)

        pin_reject = self.client.put("/api/zones/1", json={"gpio_pin": 26})
        self.assertEqual(pin_reject.status_code, 400)
        self.assertEqual(pin_reject.get_json()["code"], "invalid_fields")

    @patch("services.blynk_service.requests.get")
    def test_19_20_existing_routes_blynk_simulation_and_real_db_preserved(self, mock_get) -> None:
        for route in ("/", "/crops", "/irrigation", "/water", "/analytics", "/settings", "/api/health", "/api/db/status", "/api/system/state", "/api/simulation/state"):
            self.assertEqual(self.client.get(route).status_code, 200, f"Route {route} failed")

        flask_app_module.blynk_service = BlynkService(auth_token="valid-token", server_url="https://blr1.blynk.cloud")
        mock_get.return_value = _mock_response(200, json_data=True)
        blynk_resp = self.client.get("/api/blynk/status")
        self.assertEqual(blynk_resp.status_code, 200)
        self.assertTrue(blynk_resp.get_json()["connected"])

        # Real DB remains untouched
        real_zones = db.get_all_zones()
        self.assertEqual(len(real_zones), 2)
        self.assertEqual(real_zones[0]["crop_name"], "Tomato")
        self.assertIsNone(real_zones[1]["crop_id"])
        self.assertEqual(len(db.get_all_crops()), 6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
