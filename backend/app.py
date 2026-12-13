"""AGROPULSE Smart Irrigation Flask Application."""

import os
import sqlite3
from typing import Any

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

from api import (
    analytics_bp,
    crop_bp,
    irrigation_bp,
    report_bp,
    settings_bp,
    water_bp,
    zone_bp,
)
from database import (
    get_database_status,
    get_simulation_state,
    get_system_settings,
    initialize_database,
    update_simulation_state,
)
from services.blynk_service import BlynkService, BlynkServiceError
from services.telemetry_provider import InvalidDataModeError, get_telemetry_provider

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

_SIM_PERCENT_FIELDS = ("tank_level_pct", "zone1_moisture_pct", "zone2_moisture_pct")
_SIM_BOOL_FIELDS = ("rain_detected", "pump_on", "zone1_valve_open", "zone2_valve_open")
_SIM_ALLOWED_FIELDS = set(_SIM_PERCENT_FIELDS) | set(_SIM_BOOL_FIELDS)

app = Flask(
    __name__,
    template_folder="../frontend",
    static_folder="static",
)

initialize_database()

app.register_blueprint(crop_bp)
app.register_blueprint(zone_bp)
app.register_blueprint(settings_bp)
app.register_blueprint(irrigation_bp)
app.register_blueprint(water_bp)
app.register_blueprint(analytics_bp)
app.register_blueprint(report_bp)

blynk_service = BlynkService()


def _db_path_override() -> str | None:
    return app.config.get("DB_PATH")


@app.route("/")
def overview():
    """Render the Overview Dashboard page."""
    return render_template("agropulse_overview_dashboard.html")


@app.route("/crops")
def crops():
    """Render the Crop Management page."""
    return render_template("agropulse_crop_management.html")


@app.route("/irrigation")
def irrigation():
    """Render the Irrigation Control page."""
    return render_template("agropulse_irrigation_control.html")


@app.route("/water")
def water():
    """Render the Water Management page."""
    return render_template("agropulse_water_management.html")


@app.route("/analytics")
def analytics():
    """Render the Analytics & Reports page."""
    return render_template("agropulse_analytics_reports.html")


@app.route("/settings")
def settings():
    """Render the Settings page."""
    return render_template("agropulse_settings.html")


@app.route("/api/health")
def api_health():
    """Return backend health status."""
    return jsonify(
        {
            "status": "ok",
            "service": "agropulse-backend",
            "message": "AGROPULSE Flask backend is running.",
        }
    )


@app.route("/api/db/status")
def api_db_status():
    """Return database connectivity and initialization status without sensitive paths."""
    try:
        status = get_database_status(db_path=_db_path_override())
    except sqlite3.Error:
        return (
            jsonify(
                {
                    "success": False,
                    "connected": False,
                    "error": "Database status check failed.",
                }
            ),
            500,
        )

    return jsonify({"success": True, **status})


@app.route("/api/blynk/status")
def api_blynk_status():
    """Check ESP32 hardware connection status via read-only Blynk HTTPS API."""
    try:
        connected = blynk_service.is_hardware_connected()
    except BlynkServiceError as exc:
        return (
            jsonify(
                {
                    "success": False,
                    "device_name": blynk_service.device_name,
                    "template_id": blynk_service.template_id,
                    "error": exc.message,
                    "code": exc.code,
                }
            ),
            exc.status_code,
        )

    return jsonify(
        {
            "success": True,
            "device_name": blynk_service.device_name,
            "template_id": blynk_service.template_id,
            "connected": connected,
        }
    )


@app.route("/api/blynk/readings")
def api_blynk_readings():
    """Read configured Blynk Virtual Pins in read-only mode."""
    try:
        payload = blynk_service.read_all_readings()
    except BlynkServiceError as exc:
        return (
            jsonify(
                {
                    "success": False,
                    "device_name": blynk_service.device_name,
                    "template_id": blynk_service.template_id,
                    "error": exc.message,
                    "code": exc.code,
                }
            ),
            exc.status_code,
        )

    return jsonify(payload)


@app.route("/api/system/state")
def api_system_state():
    """Return unified two-zone telemetry using the active SQLite data_mode provider."""
    db_path = _db_path_override()
    try:
        provider = get_telemetry_provider(blynk_service=blynk_service, db_path=db_path)
        state = provider.get_system_state()
    except InvalidDataModeError as exc:
        return (
            jsonify(
                {
                    "success": False,
                    "data_mode": None,
                    "error": str(exc),
                    "code": exc.code,
                }
            ),
            exc.status_code,
        )
    except BlynkServiceError as exc:
        return (
            jsonify(
                {
                    "success": False,
                    "data_mode": "live",
                    "device_name": blynk_service.device_name,
                    "template_id": blynk_service.template_id,
                    "error": exc.message,
                    "code": exc.code,
                }
            ),
            exc.status_code,
        )
    except (sqlite3.Error, LookupError):
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Failed to retrieve system state from database.",
                    "code": "database_error",
                }
            ),
            500,
        )

    return jsonify(state)


@app.route("/api/simulation/state", methods=["GET", "PUT"])
def api_simulation_state():
    """Get or update SQLite simulation_state (updates allowed only in simulation mode)."""
    db_path = _db_path_override()

    if request.method == "GET":
        try:
            sys_settings = get_system_settings(db_path=db_path)
            sim_state = get_simulation_state(db_path=db_path)
        except (sqlite3.Error, LookupError):
            return (
                jsonify(
                    {
                        "success": False,
                        "error": "Failed to retrieve simulation state.",
                        "code": "database_error",
                    }
                ),
                500,
            )
        return jsonify(
            {
                "success": True,
                "data_mode": sys_settings["data_mode"],
                "simulation_state": sim_state,
            }
        )

    # PUT: enforce simulation mode before allowing updates
    try:
        sys_settings = get_system_settings(db_path=db_path)
    except (sqlite3.Error, LookupError):
        return (
            jsonify(
                {
                    "success": False,
                    "error": "Failed to verify current system data_mode.",
                    "code": "database_error",
                }
            ),
            500,
        )

    if sys_settings["data_mode"] != "simulation":
        return (
            jsonify(
                {
                    "success": False,
                    "data_mode": sys_settings["data_mode"],
                    "code": "mode_conflict",
                    "error": "Simulation state can only be updated when data_mode is 'simulation'.",
                }
            ),
            409,
        )

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not payload:
        return (
            jsonify(
                {
                    "success": False,
                    "code": "invalid_payload",
                    "error": "Request body must be a non-empty JSON object.",
                }
            ),
            400,
        )

    unknown_fields = sorted(set(payload.keys()) - _SIM_ALLOWED_FIELDS)
    if unknown_fields:
        return (
            jsonify(
                {
                    "success": False,
                    "code": "invalid_fields",
                    "error": f"Unsupported simulation fields: {', '.join(unknown_fields)}.",
                }
            ),
            400,
        )

    validated: dict[str, Any] = {}
    for field in _SIM_PERCENT_FIELDS:
        if field in payload:
            val = payload[field]
            if isinstance(val, bool) or not isinstance(val, int) or val < 0 or val > 100:
                return (
                    jsonify(
                        {
                            "success": False,
                            "code": "validation_error",
                            "error": f"{field} must be an integer between 0 and 100.",
                        }
                    ),
                    400,
                )
            validated[field] = val

    for field in _SIM_BOOL_FIELDS:
        if field in payload:
            val = payload[field]
            if not isinstance(val, bool):
                return (
                    jsonify(
                        {
                            "success": False,
                            "code": "validation_error",
                            "error": f"{field} must be a boolean (true or false).",
                        }
                    ),
                    400,
                )
            validated[field] = val

    try:
        updated = update_simulation_state(validated, db_path=db_path)
    except ValueError as exc:
        return (
            jsonify({"success": False, "code": "validation_error", "error": str(exc)}),
            400,
        )
    except (sqlite3.Error, LookupError):
        return (
            jsonify(
                {
                    "success": False,
                    "code": "database_error",
                    "error": "Failed to update simulation state.",
                }
            ),
            500,
        )

    return jsonify(
        {
            "success": True,
            "data_mode": "simulation",
            "simulation_state": updated,
        }
    )


if __name__ == "__main__":
    app.run(debug=True)
