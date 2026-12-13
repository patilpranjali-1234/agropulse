"""Irrigation History REST API Blueprint for AGROPULSE."""

from __future__ import annotations

import sqlite3
from typing import Any

from flask import Blueprint, current_app, jsonify, request

from database import get_irrigation_history

irrigation_bp = Blueprint("irrigation_api", __name__, url_prefix="/api/irrigation")


def _db_path() -> str | None:
    return current_app.config.get("DB_PATH")


def _error_response(message: str, status_code: int, code: str) -> tuple[Any, int]:
    return jsonify({"success": False, "code": code, "error": message}), status_code


def _serialize_event(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row.get("id"),
        "zone_number": row.get("zone_number"),
        "zone_name": row.get("zone_name"),
        "crop_name": row.get("crop_name"),
        "data_mode": row.get("data_mode"),
        "irrigation_mode": row.get("irrigation_mode"),
        "start_time": row.get("start_time"),
        "end_time": row.get("end_time"),
        "duration_minutes": row.get("duration_minutes"),
        "moisture_before_pct": row.get("moisture_before_pct"),
        "moisture_after_pct": row.get("moisture_after_pct"),
        "estimated_water_litres": row.get("estimated_water_litres"),
        "water_measurement_type": "estimated",
        "water_measurement_label": "Estimated (no flow sensor)",
        "status": row.get("status"),
        "created_at": row.get("created_at"),
    }


def _parse_int_query(raw: str | None, *, default: int, name: str, min_val: int, max_val: int | None = None) -> int:
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer.") from exc
    if value < min_val:
        raise ValueError(f"{name} must be at least {min_val}.")
    if max_val is not None and value > max_val:
        raise ValueError(f"{name} must not exceed {max_val}.")
    return value


@irrigation_bp.route("/history", methods=["GET"])
def list_irrigation_history():
    """Return filtered, paginated historical irrigation events from irrigation_events."""
    raw_zone = (request.args.get("zone") or "all").strip().lower()
    if raw_zone == "all":
        zone_number = None
    elif raw_zone in ("1", "2"):
        zone_number = int(raw_zone)
    else:
        return _error_response("zone must be one of: all, 1, 2.", 400, "invalid_query_param")

    raw_crop = request.args.get("crop")
    crop_name = raw_crop.strip() if isinstance(raw_crop, str) and raw_crop.strip() else None

    raw_mode = (request.args.get("mode") or "all").strip().lower()
    if raw_mode == "all":
        irrigation_mode = None
    elif raw_mode in ("automatic", "manual"):
        irrigation_mode = raw_mode
    else:
        return _error_response("mode must be one of: automatic, manual, all.", 400, "invalid_query_param")

    raw_data_mode = (request.args.get("data_mode") or "active").strip().lower()
    if raw_data_mode not in ("active", "all", "simulation", "live"):
        return _error_response(
            "data_mode must be one of: active, all, simulation, live.",
            400,
            "invalid_query_param",
        )

    raw_range = (request.args.get("range") or "all").strip().lower()
    if raw_range not in ("today", "7d", "30d", "all"):
        return _error_response("range must be one of: today, 7d, 30d, all.", 400, "invalid_query_param")

    try:
        page = _parse_int_query(request.args.get("page"), default=1, name="page", min_val=1)
        per_page = _parse_int_query(
            request.args.get("per_page"), default=10, name="per_page", min_val=1, max_val=100
        )
        result = get_irrigation_history(
            data_mode=raw_data_mode,
            zone_number=zone_number,
            crop_name=crop_name,
            irrigation_mode=irrigation_mode,
            range_name=raw_range,
            page=page,
            per_page=per_page,
            db_path=_db_path(),
        )
    except ValueError as exc:
        return _error_response(str(exc), 400, "invalid_query_param")
    except (sqlite3.Error, LookupError):
        return _error_response("Failed to retrieve irrigation history.", 500, "database_error")

    return jsonify(
        {
            "success": True,
            "data_mode_filter": result["data_mode_filter"],
            "filters": {
                "zone": raw_zone,
                "crop": crop_name,
                "mode": raw_mode,
                "range": raw_range,
            },
            "pagination": result["pagination"],
            "events": [_serialize_event(ev) for ev in result["events"]],
        }
    )
