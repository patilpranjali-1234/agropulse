"""Two-Zone Management REST API Blueprint for AGROPULSE."""

from __future__ import annotations

import sqlite3
from typing import Any

from flask import Blueprint, current_app, jsonify, request

from database import (
    get_all_zones,
    get_zone_by_number,
    update_zone_configuration,
)

zone_bp = Blueprint("zones_api", __name__, url_prefix="/api/zones")

_ALLOWED_ZONE_FIELDS = {"zone_name", "crop_id", "min_moisture", "max_moisture", "enabled"}


def _db_path() -> str | None:
    return current_app.config.get("DB_PATH")


def _error_response(message: str, status_code: int, code: str) -> tuple[Any, int]:
    return jsonify({"success": False, "code": code, "error": message}), status_code


def _serialize_zone(zone: dict[str, Any]) -> dict[str, Any]:
    crop_id = zone.get("crop_id")
    crop_details = (
        {
            "id": crop_id,
            "name": zone.get("crop_name"),
            "category": zone.get("crop_category"),
            "growth_stage": zone.get("crop_growth_stage"),
        }
        if crop_id is not None
        else None
    )

    return {
        "id": zone.get("id"),
        "zone_number": zone.get("zone_number"),
        "zone_name": zone.get("zone_name"),
        "enabled": bool(zone.get("enabled", True)),
        "crop_id": crop_id,
        "crop": crop_details,
        "min_moisture": zone.get("min_moisture"),
        "max_moisture": zone.get("max_moisture"),
        "sensor_label": zone.get("sensor_label"),
        "valve_label": zone.get("valve_label"),
        "created_at": zone.get("created_at"),
        "updated_at": zone.get("updated_at"),
    }


@zone_bp.route("", methods=["GET"])
def list_zones():
    """Return both irrigation zones and their independent configurations."""
    try:
        zones = get_all_zones(db_path=_db_path())
    except sqlite3.Error:
        return _error_response("Failed to retrieve irrigation zones.", 500, "database_error")

    return jsonify({"success": True, "zones": [_serialize_zone(z) for z in zones]})


@zone_bp.route("/<int:zone_number>", methods=["GET"])
def retrieve_zone(zone_number: int):
    """Return the configuration of Zone 1 or Zone 2."""
    try:
        zone = get_zone_by_number(zone_number, db_path=_db_path())
    except ValueError as exc:
        return _error_response(str(exc), 400, "invalid_zone")
    except LookupError as exc:
        return _error_response(str(exc), 404, "not_found")
    except sqlite3.Error:
        return _error_response("Failed to retrieve zone configuration.", 500, "database_error")

    return jsonify({"success": True, "zone": _serialize_zone(zone)})


@zone_bp.route("/<int:zone_number>", methods=["PUT"])
def modify_zone(zone_number: int):
    """Update crop assignment, thresholds, name, or enabled state for Zone 1 or Zone 2."""
    if zone_number not in (1, 2):
        return _error_response("zone_number must be 1 or 2.", 400, "invalid_zone")

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not payload:
        return _error_response("Request body must be a non-empty JSON object.", 400, "invalid_payload")

    unknown_fields = sorted(set(payload.keys()) - _ALLOWED_ZONE_FIELDS)
    if unknown_fields:
        return _error_response(
            f"Unsupported or restricted zone fields: {', '.join(unknown_fields)}.",
            400,
            "invalid_fields",
        )

    kwargs: dict[str, Any] = {}
    if "zone_name" in payload:
        if payload["zone_name"] is None:
            return _error_response("zone_name cannot be empty.", 400, "validation_error")
        kwargs["zone_name"] = payload["zone_name"]

    if "crop_id" in payload:
        kwargs["crop_id"] = payload["crop_id"]

    if "min_moisture" in payload:
        kwargs["min_moisture"] = payload["min_moisture"]

    if "max_moisture" in payload:
        kwargs["max_moisture"] = payload["max_moisture"]

    if "enabled" in payload:
        if not isinstance(payload["enabled"], bool):
            return _error_response("enabled must be a boolean (true or false).", 400, "validation_error")
        kwargs["enabled"] = payload["enabled"]

    try:
        updated = update_zone_configuration(zone_number, db_path=_db_path(), **kwargs)
    except ValueError as exc:
        return _error_response(str(exc), 400, "validation_error")
    except LookupError as exc:
        return _error_response(str(exc), 404, "not_found")
    except sqlite3.Error:
        return _error_response("Failed to update zone configuration.", 500, "database_error")

    return jsonify({"success": True, "zone": _serialize_zone(updated)})
