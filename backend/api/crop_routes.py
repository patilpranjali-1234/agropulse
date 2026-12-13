"""Crop Management REST API Blueprint for AGROPULSE."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from flask import Blueprint, current_app, jsonify, request

from database import (
    create_crop,
    delete_crop,
    get_all_crops,
    get_crop_by_id,
    update_crop,
)

crop_bp = Blueprint("crops_api", __name__, url_prefix="/api/crops")

_ALLOWED_CROP_FIELDS = {
    "name",
    "category",
    "growth_stage",
    "default_min_moisture",
    "default_max_moisture",
    "min_moisture",
    "max_moisture",
    "description",
    "irrigation_guidance",
    "agronomic_info",
    "agronomic_info_json",
    "image_key",
}


def _db_path() -> str | None:
    return current_app.config.get("DB_PATH")


def _error_response(message: str, status_code: int, code: str) -> tuple[Any, int]:
    return jsonify({"success": False, "code": code, "error": message}), status_code


def _normalize_crop_payload(payload: dict[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(payload.keys()) - _ALLOWED_CROP_FIELDS)
    if unknown:
        raise ValueError(f"Unsupported crop fields: {', '.join(unknown)}.")

    normalized = dict(payload)
    if "agronomic_info_json" in normalized:
        raw_info = normalized.pop("agronomic_info_json")
        if "agronomic_info" not in normalized:
            if raw_info is None:
                normalized["agronomic_info"] = {}
            elif isinstance(raw_info, dict):
                normalized["agronomic_info"] = raw_info
            elif isinstance(raw_info, str):
                try:
                    parsed = json.loads(raw_info) if raw_info.strip() else {}
                except ValueError as exc:
                    raise ValueError("agronomic_info_json must be valid JSON.") from exc
                if not isinstance(parsed, dict):
                    raise ValueError("agronomic_info_json must decode to a JSON object.")
                normalized["agronomic_info"] = parsed
            else:
                raise ValueError("agronomic_info_json must be a JSON object or JSON string.")

    return normalized


@crop_bp.route("", methods=["GET"])
def list_crops():
    """Return all seeded and custom crop profiles."""
    try:
        crops = get_all_crops(db_path=_db_path())
    except sqlite3.Error:
        return _error_response("Failed to retrieve crop profiles.", 500, "database_error")

    return jsonify({"success": True, "count": len(crops), "crops": crops})


@crop_bp.route("", methods=["POST"])
def add_crop():
    """Create a new custom crop profile."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not payload:
        return _error_response("Request body must be a non-empty JSON object.", 400, "invalid_payload")

    try:
        normalized = _normalize_crop_payload(payload)
        created = create_crop(normalized, db_path=_db_path())
    except ValueError as exc:
        return _error_response(str(exc), 400, "validation_error")
    except FileExistsError as exc:
        return _error_response(str(exc), 409, "duplicate_crop")
    except sqlite3.Error:
        return _error_response("Failed to create crop profile.", 500, "database_error")

    return jsonify({"success": True, "crop": created}), 201


@crop_bp.route("/<int:crop_id>", methods=["GET"])
def retrieve_crop(crop_id: int):
    """Return a single crop profile by ID."""
    try:
        crop = get_crop_by_id(crop_id, db_path=_db_path())
    except LookupError as exc:
        return _error_response(str(exc), 404, "not_found")
    except sqlite3.Error:
        return _error_response("Failed to retrieve crop profile.", 500, "database_error")

    return jsonify({"success": True, "crop": crop})


@crop_bp.route("/<int:crop_id>", methods=["PUT"])
def modify_crop(crop_id: int):
    """Update an existing crop profile."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not payload:
        return _error_response("Request body must be a non-empty JSON object.", 400, "invalid_payload")

    try:
        normalized = _normalize_crop_payload(payload)
        updated = update_crop(crop_id, normalized, db_path=_db_path())
    except LookupError as exc:
        return _error_response(str(exc), 404, "not_found")
    except FileExistsError as exc:
        return _error_response(str(exc), 409, "duplicate_crop")
    except ValueError as exc:
        return _error_response(str(exc), 400, "validation_error")
    except sqlite3.Error:
        return _error_response("Failed to update crop profile.", 500, "database_error")

    return jsonify({"success": True, "crop": updated})


@crop_bp.route("/<int:crop_id>", methods=["DELETE"])
def remove_crop(crop_id: int):
    """Delete a custom crop profile when not seeded and not assigned to any zone."""
    try:
        delete_crop(crop_id, db_path=_db_path())
    except LookupError as exc:
        return _error_response(str(exc), 404, "not_found")
    except PermissionError as exc:
        return _error_response(str(exc), 403, "seeded_crop_protected")
    except RuntimeError as exc:
        return _error_response(str(exc), 409, "crop_in_use")
    except sqlite3.Error:
        return _error_response("Failed to delete crop profile.", 500, "database_error")

    return jsonify(
        {
            "success": True,
            "deleted_crop_id": crop_id,
            "message": "Custom crop deleted successfully.",
        }
    )
