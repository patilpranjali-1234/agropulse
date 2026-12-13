"""Water Management REST API Blueprint for AGROPULSE."""

from __future__ import annotations

import sqlite3
import sys
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from flask import Blueprint, current_app, jsonify, request

from database import (
    _parse_iso_datetime,
    get_all_zones,
    get_irrigation_history,
    get_simulation_state,
    get_system_settings,
    query_irrigation_events,
    resolve_range_start,
)
from services.blynk_service import BlynkService, BlynkServiceError
from services.telemetry_provider import InvalidDataModeError, get_telemetry_provider

water_bp = Blueprint("water_api", __name__, url_prefix="/api/water")


def _db_path() -> str | None:
    return current_app.config.get("DB_PATH")


def _get_blynk_service() -> BlynkService:
    app_module = sys.modules.get("app")
    svc = getattr(app_module, "blynk_service", None) if app_module is not None else None
    if svc is None:
        svc = current_app.config.get("BLYNK_SERVICE")
    if svc is None:
        svc = BlynkService()
    return svc


def _error_response(message: str, status_code: int, code: str) -> tuple[Any, int]:
    return jsonify({"success": False, "code": code, "error": message}), status_code


def _parse_int_query(
    raw: str | None, *, default: int, name: str, min_val: int, max_val: int | None = None
) -> int:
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


def _classify_tank_status(level_pct: int | None, low_threshold_pct: int) -> str:
    if level_pct is None:
        return "unavailable"
    if level_pct == 0:
        return "empty"
    if level_pct <= low_threshold_pct:
        return "low"
    return "sufficient"


def _build_sensor_availability(
    *,
    active_data_mode: str,
    blynk_svc: BlynkService,
    telemetry_state: dict[str, Any] | None,
    telemetry_error: BlynkServiceError | None,
) -> dict[str, Any]:
    if active_data_mode == "simulation":
        if telemetry_state is None:
            return {
                "shared_water_level": "unavailable",
                "zone1_soil_moisture": "unavailable",
                "zone2_soil_moisture": "unavailable",
                "rain_detection": "unavailable",
                "flow_sensor": "not_installed",
            }
        g = telemetry_state.get("global", {})
        z_map = {z["zone_number"]: z for z in telemetry_state.get("zones", [])}
        return {
            "shared_water_level": "available" if g.get("tank_level_pct") is not None else "unavailable",
            "zone1_soil_moisture": (
                "available"
                if z_map.get(1, {}).get("soil_moisture_pct") is not None
                else "unavailable"
            ),
            "zone2_soil_moisture": (
                "available"
                if z_map.get(2, {}).get("soil_moisture_pct") is not None
                else "unavailable"
            ),
            "rain_detection": "available" if g.get("rain_detected") is not None else "unavailable",
            "flow_sensor": "not_installed",
        }

    # Live mode
    mappings = blynk_svc.pin_mappings

    def live_sensor_status(pin_key: str, value: Any) -> str:
        if not blynk_svc.is_configured:
            return "not_configured"
        if mappings.get(pin_key) is None:
            return "not_configured"
        if telemetry_error is not None or telemetry_state is None:
            return "unavailable"
        if not telemetry_state.get("device", {}).get("connected"):
            return "disconnected"
        return "available" if value is not None else "unavailable"

    if telemetry_state is not None:
        g = telemetry_state.get("global", {})
        z_map = {z["zone_number"]: z for z in telemetry_state.get("zones", [])}
        tank_val = g.get("tank_level_pct")
        z1_val = z_map.get(1, {}).get("soil_moisture_pct")
        z2_val = z_map.get(2, {}).get("soil_moisture_pct")
        rain_val = g.get("rain_detected")
    else:
        tank_val = z1_val = z2_val = rain_val = None

    return {
        "shared_water_level": live_sensor_status("tank_level", tank_val),
        "zone1_soil_moisture": live_sensor_status("zone1_soil_moisture", z1_val),
        "zone2_soil_moisture": live_sensor_status("zone2_soil_moisture", z2_val),
        "rain_detection": live_sensor_status("rain_detection", rain_val),
        "flow_sensor": "not_installed",
    }


def _is_completed_event(ev: dict[str, Any]) -> bool:
    return str(ev.get("status") or "").strip().upper() == "COMPLETED"


@water_bp.route("/summary", methods=["GET"])
def water_summary():
    """Return shared tank telemetry, estimated consumption, daily series, and recent records."""
    raw_range = (request.args.get("range") or "7d").strip().lower()
    if raw_range not in ("today", "7d", "30d", "all"):
        return _error_response("range must be one of: today, 7d, 30d, all.", 400, "invalid_query_param")

    raw_zone = (request.args.get("zone") or "all").strip().lower()
    if raw_zone == "all":
        zone_number = None
    elif raw_zone in ("1", "2"):
        zone_number = int(raw_zone)
    else:
        return _error_response("zone must be one of: all, 1, 2.", 400, "invalid_query_param")

    raw_data_mode = (request.args.get("data_mode") or "active").strip().lower()
    if raw_data_mode not in ("active", "simulation", "live", "all"):
        return _error_response(
            "data_mode must be one of: active, simulation, live, all.",
            400,
            "invalid_query_param",
        )

    raw_crop = request.args.get("crop")
    crop_filter = raw_crop.strip() if isinstance(raw_crop, str) and raw_crop.strip() else None

    try:
        page = _parse_int_query(request.args.get("page"), default=1, name="page", min_val=1)
        per_page = _parse_int_query(
            request.args.get("per_page"), default=10, name="per_page", min_val=1, max_val=100
        )
    except ValueError as exc:
        return _error_response(str(exc), 400, "invalid_query_param")

    db_path = _db_path()
    try:
        settings = get_system_settings(db_path=db_path)
        zones_db = get_all_zones(db_path=db_path)
    except (sqlite3.Error, LookupError):
        return _error_response("Failed to retrieve system settings or zones.", 500, "database_error")

    active_data_mode = settings["data_mode"]
    if active_data_mode not in ("simulation", "live"):
        return _error_response(
            f"Unsupported system data_mode '{active_data_mode}'.", 500, "invalid_data_mode"
        )

    resolved_history_mode = active_data_mode if raw_data_mode == "active" else raw_data_mode

    # 1. Retrieve current shared tank state from the active telemetry provider (no mode fallback).
    blynk_svc = _get_blynk_service()
    telemetry_state: dict[str, Any] | None = None
    telemetry_error: BlynkServiceError | None = None
    last_updated: str | None = None

    try:
        provider = get_telemetry_provider(blynk_service=blynk_svc, db_path=db_path)
        telemetry_state = provider.get_system_state()
        if active_data_mode == "simulation":
            last_updated = get_simulation_state(db_path=db_path).get("updated_at")
    except InvalidDataModeError as exc:
        return _error_response(str(exc), exc.status_code, exc.code)
    except BlynkServiceError as exc:
        # Preserve historical DB retrieval while clearly reporting live telemetry failure.
        telemetry_error = exc
    except (sqlite3.Error, LookupError):
        return _error_response("Failed to retrieve telemetry state.", 500, "database_error")

    capacity_litres = settings.get("tank_capacity_litres")
    low_thresh_pct = int(settings.get("low_tank_threshold_pct", 15))
    level_pct = telemetry_state.get("global", {}).get("tank_level_pct") if telemetry_state else None

    available_water_litres = (
        round((level_pct / 100.0) * float(capacity_litres), 2)
        if (capacity_litres is not None and level_pct is not None)
        else None
    )

    sensor_availability = _build_sensor_availability(
        active_data_mode=active_data_mode,
        blynk_svc=blynk_svc,
        telemetry_state=telemetry_state,
        telemetry_error=telemetry_error,
    )

    tank_section: dict[str, Any] = {
        "capacity_litres": capacity_litres,
        "level_pct": level_pct,
        "available_water_litres": available_water_litres,
        "status": _classify_tank_status(level_pct, low_thresh_pct),
        "sensor_status": sensor_availability["shared_water_level"],
        "low_tank_threshold_pct": low_thresh_pct,
        "data_mode": active_data_mode,
        "last_updated": last_updated,
    }
    if telemetry_state is not None and active_data_mode == "live":
        tank_section["device_connected"] = telemetry_state.get("device", {}).get("connected")

    # 2. Query historical irrigation_events strictly filtered by resolved_history_mode & zone.
    try:
        all_events = query_irrigation_events(
            data_mode=resolved_history_mode,
            zone_number=zone_number,
            crop_name=crop_filter,
            range_name="all",
            db_path=db_path,
        )
        history_page = get_irrigation_history(
            data_mode=resolved_history_mode,
            zone_number=zone_number,
            crop_name=crop_filter,
            range_name=raw_range,
            page=page,
            per_page=per_page,
            db_path=db_path,
        )
    except ValueError as exc:
        return _error_response(str(exc), 400, "invalid_query_param")
    except (sqlite3.Error, LookupError):
        return _error_response("Failed to retrieve water usage history.", 500, "database_error")

    now_utc = datetime.now(timezone.utc)
    cutoff_today = resolve_range_start("today", now=now_utc)
    cutoff_7d = resolve_range_start("7d", now=now_utc)
    cutoff_30d = resolve_range_start("30d", now=now_utc)
    cutoff_selected = resolve_range_start(raw_range, now=now_utc)

    completed_events = [ev for ev in all_events if _is_completed_event(ev)]

    today_sum = 0.0
    weekly_sum = 0.0
    monthly_sum = 0.0

    selected_events: list[dict[str, Any]] = []
    for ev in completed_events:
        dt = _parse_iso_datetime(ev.get("start_time"))
        est = ev.get("estimated_water_litres")
        if dt is not None and est is not None:
            est_val = float(est)
            if cutoff_today is not None and dt >= cutoff_today:
                today_sum += est_val
            if cutoff_7d is not None and dt >= cutoff_7d:
                weekly_sum += est_val
            if cutoff_30d is not None and dt >= cutoff_30d:
                monthly_sum += est_val

        if cutoff_selected is None or (dt is not None and dt >= cutoff_selected):
            selected_events.append(ev)

    z1_sum = 0.0
    z2_sum = 0.0
    z1_sessions = 0
    z2_sessions = 0

    daily_buckets: dict[str, dict[str, Any]] = {}
    crop_buckets: dict[tuple[str, int], dict[str, Any]] = {}
    active_dates_with_estimates: set[str] = set()
    selected_estimate_total = 0.0

    for ev in selected_events:
        z_num = ev["zone_number"]
        est = ev.get("estimated_water_litres")
        est_val = float(est) if est is not None else None

        if z_num == 1:
            z1_sessions += 1
            if est_val is not None:
                z1_sum += est_val
        elif z_num == 2:
            z2_sessions += 1
            if est_val is not None:
                z2_sum += est_val

        dt = _parse_iso_datetime(ev.get("start_time"))
        if dt is not None:
            date_key = dt.strftime("%Y-%m-%d")
            bucket = daily_buckets.setdefault(
                date_key,
                {
                    "date": date_key,
                    "zone1_estimated_litres": 0.0,
                    "zone2_estimated_litres": 0.0,
                    "combined_estimated_litres": 0.0,
                    "event_count": 0,
                    "measurement_type": "estimated",
                },
            )
            bucket["event_count"] += 1
            if est_val is not None:
                selected_estimate_total += est_val
                active_dates_with_estimates.add(date_key)
                if z_num == 1:
                    bucket["zone1_estimated_litres"] = round(
                        bucket["zone1_estimated_litres"] + est_val, 2
                    )
                elif z_num == 2:
                    bucket["zone2_estimated_litres"] = round(
                        bucket["zone2_estimated_litres"] + est_val, 2
                    )
                bucket["combined_estimated_litres"] = round(
                    bucket["combined_estimated_litres"] + est_val, 2
                )

        c_name = ev.get("crop_name") or "Unassigned"
        c_key = (c_name, z_num)
        cb = crop_buckets.setdefault(
            c_key,
            {
                "crop_name": c_name,
                "zone_number": z_num,
                "zone_name": ev.get("zone_name"),
                "estimated_water_litres": None,
                "session_count": 0,
                "measurement_type": "estimated",
            },
        )
        cb["session_count"] += 1
        if est_val is not None:
            cb["estimated_water_litres"] = round(
                (cb["estimated_water_litres"] or 0.0) + est_val, 2
            )

    avg_daily_estimated = (
        round(selected_estimate_total / len(active_dates_with_estimates), 2)
        if active_dates_with_estimates
        else None
    )

    daily_usage = [daily_buckets[k] for k in sorted(daily_buckets.keys())]
    crop_consumption = sorted(
        crop_buckets.values(), key=lambda x: (x["zone_number"], x["crop_name"])
    )

    zones_summary = []
    for z in zones_db:
        z_num = z["zone_number"]
        if zone_number is not None and z_num != zone_number:
            continue
        zones_summary.append(
            {
                "zone_number": z_num,
                "zone_name": z["zone_name"],
                "crop": z.get("crop_name"),
                "estimated_litres": round(z1_sum if z_num == 1 else z2_sum, 2),
                "session_count": z1_sessions if z_num == 1 else z2_sessions,
                "measurement_type": "estimated",
            }
        )

    recent_records = [
        {
            "id": ev.get("id"),
            "timestamp": ev.get("start_time"),
            "end_time": ev.get("end_time"),
            "zone_number": ev.get("zone_number"),
            "zone_name": ev.get("zone_name"),
            "crop_name": ev.get("crop_name"),
            "duration_minutes": ev.get("duration_minutes"),
            "estimated_water_litres": ev.get("estimated_water_litres"),
            "water_measurement_type": "estimated",
            "water_measurement_label": "Estimated (no flow sensor)",
            "irrigation_mode": ev.get("irrigation_mode"),
            "data_mode": ev.get("data_mode"),
            "status": ev.get("status"),
        }
        for ev in history_page["events"]
    ]

    response_payload: dict[str, Any] = {
        "success": True,
        "data_mode": active_data_mode,
        "history_data_mode_filter": resolved_history_mode,
        "filters": {
            "range": raw_range,
            "zone": raw_zone,
            "data_mode": raw_data_mode,
            "crop": crop_filter,
        },
        "telemetry_status": (
            {"ok": True}
            if telemetry_error is None
            else {
                "ok": False,
                "error": telemetry_error.message,
                "code": telemetry_error.code,
            }
        ),
        "tank": tank_section,
        "consumption": {
            "today_estimated_litres": round(today_sum, 2),
            "weekly_estimated_litres": round(weekly_sum, 2),
            "monthly_estimated_litres": round(monthly_sum, 2),
            "average_daily_estimated_litres": avg_daily_estimated,
            "zone1_estimated_litres": round(z1_sum, 2) if zone_number in (None, 1) else None,
            "zone2_estimated_litres": round(z2_sum, 2) if zone_number in (None, 2) else None,
            "combined_estimated_litres": round(z1_sum + z2_sum, 2),
            "measurement_type": "estimated",
            "measurement_note": "Estimated from pump runtime (no flow sensor installed).",
        },
        "zones": zones_summary,
        "crop_consumption": crop_consumption,
        "daily_usage": daily_usage,
        "series_metadata": {
            "range": raw_range,
            "data_mode": resolved_history_mode,
            "timezone": "UTC",
            "has_records": len(daily_usage) > 0,
            "note": "Only UTC dates with recorded completed events are included; missing intervals are not zero-filled.",
        },
        "recent_records": recent_records,
        "recent_records_pagination": history_page["pagination"],
        "sensor_availability": sensor_availability,
    }

    return jsonify(response_payload)
