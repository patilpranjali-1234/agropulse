"""Simulation telemetry provider backed strictly by SQLite simulation_state."""

from __future__ import annotations

from typing import Any

from database import get_all_zones, get_simulation_state, get_system_settings


class SimulationTelemetryProvider:
    """Provides standardized two-zone telemetry exclusively from SQLite simulation tables."""

    data_mode = "simulation"
    source = "simulation_database"

    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = db_path

    @staticmethod
    def _derive_zone_irrigation_status(zone_enabled: bool, pump_on: bool, valve_open: bool) -> str:
        if not zone_enabled:
            return "disabled"
        if pump_on and valve_open:
            return "irrigating"
        if valve_open and not pump_on:
            return "valve_open_pump_off"
        return "idle"

    def get_system_state(self) -> dict[str, Any]:
        """Fetch current simulated state, system settings, and zone configurations from SQLite."""
        settings = get_system_settings(db_path=self.db_path)
        sim = get_simulation_state(db_path=self.db_path)
        zones = get_all_zones(db_path=self.db_path)

        zone_payloads: list[dict[str, Any]] = []
        for zone in zones:
            z_num = zone["zone_number"]
            if z_num == 1:
                moisture = sim.get("zone1_moisture_pct")
                valve_open = sim.get("zone1_valve_open")
            elif z_num == 2:
                moisture = sim.get("zone2_moisture_pct")
                valve_open = sim.get("zone2_valve_open")
            else:
                moisture = None
                valve_open = None

            if valve_open is None:
                valve_status = None
                irrigation_status = None
            else:
                valve_status = "OPEN" if valve_open else "CLOSED"
                irrigation_status = self._derive_zone_irrigation_status(
                    bool(zone.get("enabled", True)),
                    bool(sim.get("pump_on")),
                    bool(valve_open),
                )

            zone_payloads.append(
                {
                    "zone_number": z_num,
                    "zone_name": zone.get("zone_name"),
                    "crop": zone.get("crop_name"),
                    "min_moisture": zone.get("min_moisture"),
                    "max_moisture": zone.get("max_moisture"),
                    "soil_moisture_pct": moisture,
                    "valve_status": valve_status,
                    "irrigation_status": irrigation_status,
                    "enabled": bool(zone.get("enabled", True)),
                }
            )

        pump_on = sim.get("pump_on")
        pump_status = ("ON" if pump_on else "OFF") if pump_on is not None else None

        return {
            "success": True,
            "data_mode": self.data_mode,
            "source": self.source,
            "device": {
                "connected": None,
                "status_note": "not_applicable",
            },
            "global": {
                "irrigation_mode": settings.get("irrigation_mode"),
                "tank_level_pct": sim.get("tank_level_pct"),
                "rain_detected": sim.get("rain_detected"),
                "pump_command": None,
                "pump_status": pump_status,
            },
            "zones": zone_payloads,
        }
