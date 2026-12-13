"""System Settings REST API Blueprint for AGROPULSE."""

from __future__ import annotations

import math
import sqlite3
import sys
from typing import Any

from flask import Blueprint, current_app, jsonify, request

from database import get_system_settings, update_system_settings
from services.blynk_service import BlynkService

settings_bp = Blueprint("settings_api", __name__, url_prefix="/api/system/settings")

_ALLOWED_TEXT_FIELDS = ("farm_name", "farm_location", "farm_size", "soil_type")
_ALLOWED_BOOL_FIELDS = ("rain_protection_enabled", "low_tank_protection_enabled")
_ALLOWED_SETTINGS_FIELDS = (
    set(_ALLOWED_TEXT_FIELDS)
    | set(_ALLOWED_BOOL_FIELDS)
    | {"tank_capacity_litres", "low_tank_threshold_pct", "data_mode", "irrigation_mode"}
)


def _db_path() -> str | None:
    return current_app.config.get("DB_PATH")


def _get_blynk_summary() -> dict[str, Any]:
    app_module = sys.modules.get("app")
    blynk_svc = getattr(app_module, "blynk_service", None) if app_module is not None else None
    if blynk_svc is None:
        blynk_svc = current_app.config.get("BLYNK_SERVICE")
    if blynk_svc is None:
        blynk_svc = BlynkService()

    configured = bool(blynk_svc.is_configured)
    return {
        "template_id": blynk_svc.template_id,
        "device_name": blynk_svc.device_name,
        "configured": configured,
        "connection_status": "not_verified" if configured else "not_configured",
    }


def _serialize_settings(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "farm_name": row.get("farm_name"),
        "farm_location": row.get("farm_location"),
        "farm_size": row.get("farm_size"),
        "soil_type": row.get("soil_type"),
        "tank_capacity_litres": row.get("tank_capacity_litres"),
        "low_tank_threshold_pct": row.get("low_tank_threshold_pct"),
        "data_mode": row.get("data_mode"),
        "irrigation_mode": row.get("irrigation_mode"),
        "rain_protection_enabled": bool(row.get("rain_protection_enabled")),
        "low_tank_protection_enabled": bool(row.get("low_tank_protection_enabled")),
        "updated_at": row.get("updated_at"),
    }


def _error_response(message: str, status_code: int, code: str) -> tuple[Any, int]:
    return jsonify({"success": False, "code": code, "error": message}), status_code


@settings_bp.route("", methods=["GET"])
def retrieve_settings():
    """Return persistent system settings and safe Blynk configuration metadata."""
    try:
        row = get_system_settings(db_path=_db_path())
    except (sqlite3.Error, LookupError):
        return _error_response("Failed to retrieve system settings.", 500, "database_error")

    return jsonify(
        {
            "success": True,
            "settings": _serialize_settings(row),
            "blynk": _get_blynk_summary(),
        }
    )


@settings_bp.route("", methods=["PUT"])
def modify_settings():
    """Validate and apply partial updates to system_settings."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not payload:
        return _error_response("Request body must be a non-empty JSON object.", 400, "invalid_payload")

    unknown_fields = sorted(set(payload.keys()) - _ALLOWED_SETTINGS_FIELDS)
    if unknown_fields:
        return _error_response(
            f"Unsupported settings fields: {', '.join(unknown_fields)}.",
            400,
            "invalid_fields",
        )

    validated: dict[str, Any] = {}

    for text_field in _ALLOWED_TEXT_FIELDS:
        if text_field in payload:
            val = payload[text_field]
            if not isinstance(val, str) or not val.strip():
                return _error_response(
                    f"{text_field} must be a non-empty string.",
                    400,
                    "validation_error",
                )
            validated[text_field] = val.strip()

    if "tank_capacity_litres" in payload:
        cap = payload["tank_capacity_litres"]
        if cap is None:
            validated["tank_capacity_litres"] = None
        else:
            if isinstance(cap, bool) or not isinstance(cap, (int, float)):
                return _error_response(
                    "tank_capacity_litres must be a positive number or null.",
                    400,
                    "validation_error",
                )
            cap_val = float(cap)
            if not math.isfinite(cap_val) or cap_val <= 0:
                return _error_response(
                    "tank_capacity_litres must be greater than 0.",
                    400,
                    "validation_error",
                )
            validated["tank_capacity_litres"] = cap_val

    if "low_tank_threshold_pct" in payload:
        thresh = payload["low_tank_threshold_pct"]
        if isinstance(thresh, bool) or not isinstance(thresh, int) or thresh < 0 or thresh > 100:
            return _error_response(
                "low_tank_threshold_pct must be an integer between 0 and 100.",
                400,
                "validation_error",
            )
        validated["low_tank_threshold_pct"] = thresh

    if "data_mode" in payload:
        dm = payload["data_mode"]
        if not isinstance(dm, str) or dm.strip().lower() not in ("simulation", "live"):
            return _error_response(
                "data_mode must be 'simulation' or 'live'.",
                400,
                "validation_error",
            )
        validated["data_mode"] = dm.strip().lower()

    if "irrigation_mode" in payload:
        im = payload["irrigation_mode"]
        if not isinstance(im, str) or im.strip().lower() not in ("automatic", "manual"):
            return _error_response(
                "irrigation_mode must be 'automatic' or 'manual'.",
                400,
                "validation_error",
            )
        validated["irrigation_mode"] = im.strip().lower()

    for bool_field in _ALLOWED_BOOL_FIELDS:
        if bool_field in payload:
            bval = payload[bool_field]
            if not isinstance(bval, bool):
                return _error_response(
                    f"{bool_field} must be a boolean (true or false).",
                    400,
                    "validation_error",
                )
            validated[bool_field] = bval

    try:
        updated = update_system_settings(validated, db_path=_db_path())
    except ValueError as exc:
        return _error_response(str(exc), 400, "validation_error")
    except (sqlite3.Error, LookupError):
        return _error_response("Failed to update system settings.", 500, "database_error")

    return jsonify(
        {
            "success": True,
            "settings": _serialize_settings(updated),
            "blynk": _get_blynk_summary(),
        }
    )
