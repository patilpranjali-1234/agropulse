"""Telemetry provider abstraction and Live Blynk provider for AGROPULSE."""

from __future__ import annotations

from typing import Any, Protocol

from database import get_all_zones, get_system_settings
from services.blynk_service import BlynkService
from services.simulation_service import SimulationTelemetryProvider


class TelemetryProvider(Protocol):
    """Protocol implemented by both Simulation and Blynk telemetry providers."""

    def get_system_state(self) -> dict[str, Any]: ...


class InvalidDataModeError(ValueError):
    """Raised when system_settings.data_mode contains an unsupported value."""

    def __init__(self, data_mode: Any) -> None:
        super().__init__(f"Unsupported data_mode '{data_mode}'. Expected 'simulation' or 'live'.")
        self.status_code = 500
        self.code = "invalid_data_mode"


class BlynkTelemetryProvider:
    """Provides standardized two-zone telemetry exclusively from Blynk HTTPS API and SQLite zones."""

    data_mode = "live"

    def __init__(self, blynk_service: BlynkService, db_path: str | None = None) -> None:
        self.blynk_service = blynk_service
        self.db_path = db_path

    def get_system_state(self) -> dict[str, Any]:
        """Fetch live ESP32 connectivity and mapped Blynk datastreams alongside DB zone configs."""
        blynk_data = self.blynk_service.read_logical_signals()
        connected = bool(blynk_data["connected"])
        signals = blynk_data["signals"]
        zones = get_all_zones(db_path=self.db_path)

        zone_payloads: list[dict[str, Any]] = []
        for zone in zones:
            z_num = zone["zone_number"]
            if z_num == 1:
                moisture = signals.get("zone1_soil_moisture")
                valve_status = signals.get("zone1_valve_status")
                irrigation_status = signals.get("zone1_irrigation_status")
            elif z_num == 2:
                moisture = signals.get("zone2_soil_moisture")
                valve_status = signals.get("zone2_valve_status")
                irrigation_status = signals.get("zone2_irrigation_status")
            else:
                moisture = None
                valve_status = None
                irrigation_status = None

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

        raw_mode = signals.get("irrigation_mode")
        normalized_mode = raw_mode.lower() if isinstance(raw_mode, str) else None

        device_info: dict[str, Any] = {
            "connected": connected,
            "device_name": blynk_data["device_name"],
            "template_id": blynk_data["template_id"],
            "telemetry_fresh": connected,
        }
        if not connected:
            device_info["warning"] = (
                "ESP32 device is disconnected. Non-null values reflect last cached Blynk Cloud "
                "datastreams, not fresh live telemetry."
            )

        return {
            "success": True,
            "data_mode": self.data_mode,
            "source": "blynk_live" if connected else "blynk_offline_cached",
            "device": device_info,
            "global": {
                "irrigation_mode": normalized_mode,
                "tank_level_pct": signals.get("tank_level"),
                "rain_detected": signals.get("rain_detected"),
                "pump_command": signals.get("pump_command"),
                "pump_status": signals.get("pump_status"),
            },
            "zones": zone_payloads,
        }


def get_telemetry_provider(
    blynk_service: BlynkService,
    db_path: str | None = None,
) -> TelemetryProvider:
    """Select SimulationTelemetryProvider or BlynkTelemetryProvider from SQLite data_mode."""
    settings = get_system_settings(db_path=db_path)
    data_mode = settings.get("data_mode")

    if data_mode == "simulation":
        return SimulationTelemetryProvider(db_path=db_path)
    if data_mode == "live":
        return BlynkTelemetryProvider(blynk_service=blynk_service, db_path=db_path)
    raise InvalidDataModeError(data_mode)
