"""CSV Report Export REST API Blueprint for AGROPULSE."""

from __future__ import annotations

import csv
import io
import sqlite3
from datetime import datetime, timezone
from typing import Any

from flask import Blueprint, Response, current_app, jsonify, request

from database import (
    _parse_iso_datetime,
    get_all_crops,
    get_all_zones,
    get_system_settings,
    query_irrigation_events,
    query_telemetry_readings,
)

report_bp = Blueprint("reports_api", __name__, url_prefix="/api/reports")

_ALLOWED_REPORT_TYPES = (
    "soil_moisture",
    "water_consumption",
    "irrigation_activity",
    "crop_performance",
    "complete",
)


def _db_path() -> str | None:
    return current_app.config.get("DB_PATH")


def _error_response(message: str, status_code: int, code: str) -> tuple[Any, int]:
    return jsonify({"success": False, "code": code, "error": message}), status_code


def _csv_cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "True" if value else "False"
    return value


def _is_completed(ev: dict[str, Any]) -> bool:
    return str(ev.get("status") or "").strip().upper() == "COMPLETED"


def _build_soil_moisture_csv(
    writer: csv.writer,
    *,
    readings: list[dict[str, Any]],
    zone_number: int | None,
) -> None:
    writer.writerow(
        [
            "Timestamp UTC",
            "Data Mode",
            "ESP32 Connected",
            "Zone 1 Moisture (%)",
            "Zone 2 Moisture (%)",
            "Tank Level (%)",
            "Rain Detected",
            "Pump Status",
            "Zone 1 Valve Status",
            "Zone 2 Valve Status",
        ]
    )
    for r in readings:
        z1_m = r.get("zone1_moisture_pct") if zone_number in (None, 1) else None
        z2_m = r.get("zone2_moisture_pct") if zone_number in (None, 2) else None
        z1_v = r.get("zone1_valve_status") if zone_number in (None, 1) else None
        z2_v = r.get("zone2_valve_status") if zone_number in (None, 2) else None
        writer.writerow(
            [
                _csv_cell(r.get("timestamp")),
                _csv_cell(r.get("data_mode")),
                _csv_cell(r.get("esp32_connected")),
                _csv_cell(z1_m),
                _csv_cell(z2_m),
                _csv_cell(r.get("tank_level_pct")),
                _csv_cell(r.get("rain_detected")),
                _csv_cell(r.get("pump_status")),
                _csv_cell(z1_v),
                _csv_cell(z2_v),
            ]
        )


def _build_water_consumption_csv(
    writer: csv.writer,
    *,
    events: list[dict[str, Any]],
) -> None:
    writer.writerow(
        [
            "Date",
            "Zone Number",
            "Zone Name",
            "Crop",
            "Irrigation Mode",
            "Data Mode",
            "Duration (Minutes)",
            "Estimated Water Consumption (Litres)",
            "Water Measurement Type",
            "Event Status",
        ]
    )
    for ev in events:
        if not _is_completed(ev):
            continue
        dt = _parse_iso_datetime(ev.get("start_time"))
        date_str = dt.strftime("%Y-%m-%d") if dt is not None else ev.get("start_time")
        writer.writerow(
            [
                _csv_cell(date_str),
                _csv_cell(ev.get("zone_number")),
                _csv_cell(ev.get("zone_name")),
                _csv_cell(ev.get("crop_name")),
                _csv_cell(ev.get("irrigation_mode")),
                _csv_cell(ev.get("data_mode")),
                _csv_cell(ev.get("duration_minutes")),
                _csv_cell(ev.get("estimated_water_litres")),
                "Estimated (no flow sensor)",
                _csv_cell(ev.get("status")),
            ]
        )


def _build_irrigation_activity_csv(
    writer: csv.writer,
    *,
    events: list[dict[str, Any]],
) -> None:
    writer.writerow(
        [
            "Event ID",
            "Zone Number",
            "Zone Name",
            "Crop Name",
            "Data Mode",
            "Irrigation Mode",
            "Start Time UTC",
            "End Time UTC",
            "Duration (Minutes)",
            "Soil Moisture Before (%)",
            "Soil Moisture After (%)",
            "Estimated Water Consumption (Litres)",
            "Event Status",
        ]
    )
    for ev in events:
        writer.writerow(
            [
                _csv_cell(ev.get("id")),
                _csv_cell(ev.get("zone_number")),
                _csv_cell(ev.get("zone_name")),
                _csv_cell(ev.get("crop_name")),
                _csv_cell(ev.get("data_mode")),
                _csv_cell(ev.get("irrigation_mode")),
                _csv_cell(ev.get("start_time")),
                _csv_cell(ev.get("end_time")),
                _csv_cell(ev.get("duration_minutes")),
                _csv_cell(ev.get("moisture_before_pct")),
                _csv_cell(ev.get("moisture_after_pct")),
                _csv_cell(ev.get("estimated_water_litres")),
                _csv_cell(ev.get("status")),
            ]
        )


def _compute_crop_performance_rows(
    *,
    crops_db: list[dict[str, Any]],
    zones_db: list[dict[str, Any]],
    events: list[dict[str, Any]],
    zone_number: int | None,
    crop_filter: str | None,
    resolved_data_mode: str,
) -> list[dict[str, Any]]:
    crop_by_name = {c["name"].lower(): c for c in crops_db}
    assigned_by_zone = {
        z["zone_number"]: (z.get("crop_name") or "").lower()
        for z in zones_db
        if z.get("crop_name")
    }

    grouped: dict[tuple[str, int, str], dict[str, Any]] = {}
    for ev in events:
        if not _is_completed(ev):
            continue
        c_name = ev.get("crop_name") or "Unassigned"
        z_num = ev["zone_number"]
        dm = ev["data_mode"]
        crop_meta = crop_by_name.get(c_name.lower(), {})
        key = (c_name, z_num, dm)
        entry = grouped.setdefault(
            key,
            {
                "crop_id": crop_meta.get("id"),
                "crop_name": c_name,
                "category": crop_meta.get("category"),
                "zone_number": z_num,
                "currently_assigned": assigned_by_zone.get(z_num) == c_name.lower(),
                "data_mode": dm,
                "sessions": 0,
                "_water_vals": [],
                "_dur_vals": [],
            },
        )
        entry["sessions"] += 1
        if ev.get("estimated_water_litres") is not None:
            entry["_water_vals"].append(float(ev["estimated_water_litres"]))
        if ev.get("duration_minutes") is not None:
            entry["_dur_vals"].append(float(ev["duration_minutes"]))

    rows: list[dict[str, Any]] = []
    seen_zone_crops: set[tuple[str, int]] = set()
    for entry in grouped.values():
        w_vals = entry.pop("_water_vals")
        d_vals = entry.pop("_dur_vals")
        entry["estimated_water_litres"] = round(sum(w_vals), 2) if w_vals else None
        entry["average_duration_minutes"] = round(sum(d_vals) / len(d_vals), 2) if d_vals else None
        rows.append(entry)
        seen_zone_crops.add((entry["crop_name"].lower(), entry["zone_number"]))

    # Include currently assigned crops without historical events (without fabricating metrics)
    for z in zones_db:
        z_num = z["zone_number"]
        c_name = z.get("crop_name")
        if not c_name:
            continue
        if zone_number is not None and z_num != zone_number:
            continue
        if crop_filter and c_name.lower() != crop_filter.lower():
            continue
        if (c_name.lower(), z_num) in seen_zone_crops:
            continue
        crop_meta = crop_by_name.get(c_name.lower(), {})
        rows.append(
            {
                "crop_id": z.get("crop_id"),
                "crop_name": c_name,
                "category": crop_meta.get("category"),
                "zone_number": z_num,
                "currently_assigned": True,
                "data_mode": resolved_data_mode,
                "sessions": 0,
                "estimated_water_litres": None,
                "average_duration_minutes": None,
            }
        )

    rows.sort(key=lambda r: (r["zone_number"], r["crop_name"], r["data_mode"]))
    return rows


def _build_crop_performance_csv(
    writer: csv.writer,
    *,
    crops_db: list[dict[str, Any]],
    zones_db: list[dict[str, Any]],
    events: list[dict[str, Any]],
    zone_number: int | None,
    crop_filter: str | None,
    resolved_data_mode: str,
) -> None:
    writer.writerow(
        [
            "Crop ID",
            "Crop Name",
            "Category",
            "Zone Number",
            "Currently Assigned",
            "Data Mode",
            "Irrigation Sessions",
            "Estimated Water Consumption (Litres)",
            "Average Irrigation Duration (Minutes)",
        ]
    )
    rows = _compute_crop_performance_rows(
        crops_db=crops_db,
        zones_db=zones_db,
        events=events,
        zone_number=zone_number,
        crop_filter=crop_filter,
        resolved_data_mode=resolved_data_mode,
    )
    for r in rows:
        writer.writerow(
            [
                _csv_cell(r.get("crop_id")),
                _csv_cell(r.get("crop_name")),
                _csv_cell(r.get("category")),
                _csv_cell(r.get("zone_number")),
                "Yes" if r.get("currently_assigned") else "No",
                _csv_cell(r.get("data_mode")),
                _csv_cell(r.get("sessions")),
                _csv_cell(r.get("estimated_water_litres")),
                _csv_cell(r.get("average_duration_minutes")),
            ]
        )


def _build_complete_csv(
    writer: csv.writer,
    *,
    settings: dict[str, Any],
    zones_db: list[dict[str, Any]],
    readings: list[dict[str, Any]],
    events: list[dict[str, Any]],
    zone_number: int | None,
) -> None:
    writer.writerow(
        [
            "Section Type",
            "Record ID / Key",
            "Data Mode",
            "Zone Number",
            "Zone / Item Name",
            "Crop Name",
            "Timestamp / Start Time UTC",
            "End Time UTC",
            "Status / Value",
            "Soil Moisture 1 / Before (%)",
            "Soil Moisture 2 / After (%)",
            "Tank Level (%)",
            "Duration (Minutes)",
            "Estimated Water Consumption (Litres)",
            "Notes / Metadata",
        ]
    )

    # 1. System settings summary (strictly non-sensitive fields only)
    safe_settings_rows = [
        ("farm_name", settings.get("farm_name"), ""),
        ("farm_location", settings.get("farm_location"), ""),
        ("farm_size", settings.get("farm_size"), ""),
        ("soil_type", settings.get("soil_type"), ""),
        ("tank_capacity_litres", settings.get("tank_capacity_litres"), "Litres (shared reservoir)"),
        ("low_tank_threshold_pct", settings.get("low_tank_threshold_pct"), "Percent"),
        ("data_mode", settings.get("data_mode"), "Active telemetry source"),
        ("irrigation_mode", settings.get("irrigation_mode"), "Global irrigation mode"),
        ("rain_protection_enabled", settings.get("rain_protection_enabled"), ""),
        ("low_tank_protection_enabled", settings.get("low_tank_protection_enabled"), ""),
    ]
    for key, val, note in safe_settings_rows:
        writer.writerow(
            [
                "system_settings",
                key,
                _csv_cell(settings.get("data_mode")),
                "",
                key,
                "",
                _csv_cell(settings.get("updated_at")),
                "",
                _csv_cell(val),
                "",
                "",
                "",
                "",
                "",
                note,
            ]
        )

    # 2. Zone configuration & 3. Crop assignments
    for z in zones_db:
        if zone_number is not None and z["zone_number"] != zone_number:
            continue
        writer.writerow(
            [
                "zone_configuration",
                f"zone_{z['zone_number']}",
                "",
                z["zone_number"],
                _csv_cell(z.get("zone_name")),
                _csv_cell(z.get("crop_name")),
                _csv_cell(z.get("updated_at")),
                "",
                "enabled" if z.get("enabled") else "disabled",
                _csv_cell(z.get("min_moisture")),
                _csv_cell(z.get("max_moisture")),
                "",
                "",
                "",
                f"Sensor: {z.get('sensor_label')}; Valve: {z.get('valve_label')}; Thresholds are configured min/max",
            ]
        )
        writer.writerow(
            [
                "crop_assignment",
                _csv_cell(z.get("crop_id")),
                "",
                z["zone_number"],
                _csv_cell(z.get("zone_name")),
                _csv_cell(z.get("crop_name")),
                _csv_cell(z.get("updated_at")),
                "",
                "assigned" if z.get("crop_id") is not None else "unassigned",
                _csv_cell(z.get("min_moisture")),
                _csv_cell(z.get("max_moisture")),
                "",
                "",
                "",
                (
                    f"Category: {z.get('crop_category')}; Stage: {z.get('crop_growth_stage')}"
                    if z.get("crop_id") is not None
                    else "No crop currently assigned"
                ),
            ]
        )

    # 4. Historical soil moisture readings (telemetry_readings only)
    for r in readings:
        z1_m = r.get("zone1_moisture_pct") if zone_number in (None, 1) else None
        z2_m = r.get("zone2_moisture_pct") if zone_number in (None, 2) else None
        writer.writerow(
            [
                "soil_moisture_reading",
                _csv_cell(r.get("id")),
                _csv_cell(r.get("data_mode")),
                zone_number if zone_number is not None else "all",
                "Telemetry Reading",
                "",
                _csv_cell(r.get("timestamp")),
                "",
                f"ESP32 Connected: {_csv_cell(r.get('esp32_connected'))}; Pump: {_csv_cell(r.get('pump_status'))}",
                _csv_cell(z1_m),
                _csv_cell(z2_m),
                _csv_cell(r.get("tank_level_pct")),
                "",
                "",
                f"Rain Detected: {_csv_cell(r.get('rain_detected'))}",
            ]
        )

    # 5. Irrigation activity
    for ev in events:
        writer.writerow(
            [
                "irrigation_activity",
                _csv_cell(ev.get("id")),
                _csv_cell(ev.get("data_mode")),
                _csv_cell(ev.get("zone_number")),
                _csv_cell(ev.get("zone_name")),
                _csv_cell(ev.get("crop_name")),
                _csv_cell(ev.get("start_time")),
                _csv_cell(ev.get("end_time")),
                _csv_cell(ev.get("status")),
                _csv_cell(ev.get("moisture_before_pct")),
                _csv_cell(ev.get("moisture_after_pct")),
                "",
                _csv_cell(ev.get("duration_minutes")),
                _csv_cell(ev.get("estimated_water_litres")),
                f"Mode: {_csv_cell(ev.get('irrigation_mode'))}; Water: Estimated (no flow sensor)",
            ]
        )

    # 6. Estimated water consumption (completed events)
    for ev in events:
        if not _is_completed(ev):
            continue
        writer.writerow(
            [
                "estimated_water_consumption",
                _csv_cell(ev.get("id")),
                _csv_cell(ev.get("data_mode")),
                _csv_cell(ev.get("zone_number")),
                _csv_cell(ev.get("zone_name")),
                _csv_cell(ev.get("crop_name")),
                _csv_cell(ev.get("start_time")),
                _csv_cell(ev.get("end_time")),
                _csv_cell(ev.get("status")),
                "",
                "",
                "",
                _csv_cell(ev.get("duration_minutes")),
                _csv_cell(ev.get("estimated_water_litres")),
                "Water Measurement Type: Estimated (no flow sensor)",
            ]
        )


@report_bp.route("/export", methods=["GET"])
def export_report():
    """Generate and return a genuine downloadable UTF-8 BOM CSV report from SQLite."""
    raw_format = (request.args.get("format") or "csv").strip().lower()
    if raw_format != "csv":
        return _error_response(
            "Only format=csv is supported; PDF export is not implemented.",
            400,
            "unsupported_format",
        )

    raw_type = (request.args.get("type") or "complete").strip().lower()
    if raw_type not in _ALLOWED_REPORT_TYPES:
        return _error_response(
            f"type must be one of: {', '.join(_ALLOWED_REPORT_TYPES)}.",
            400,
            "invalid_query_param",
        )

    raw_zone = (request.args.get("zone") or "all").strip().lower()
    if raw_zone == "all":
        zone_number = None
    elif raw_zone in ("1", "2"):
        zone_number = int(raw_zone)
    else:
        return _error_response("zone must be one of: all, 1, 2.", 400, "invalid_query_param")

    raw_range = (request.args.get("range") or "all").strip().lower()
    if raw_range not in ("today", "7d", "30d", "all"):
        return _error_response("range must be one of: today, 7d, 30d, all.", 400, "invalid_query_param")

    raw_data_mode = (request.args.get("data_mode") or "active").strip().lower()
    if raw_data_mode not in ("active", "simulation", "live", "all"):
        return _error_response(
            "data_mode must be one of: active, simulation, live, all.",
            400,
            "invalid_query_param",
        )

    raw_irr_mode = (request.args.get("irrigation_mode") or "all").strip().lower()
    if raw_irr_mode == "all":
        irr_mode_filter = None
    elif raw_irr_mode in ("automatic", "manual"):
        irr_mode_filter = raw_irr_mode
    else:
        return _error_response(
            "irrigation_mode must be one of: all, automatic, manual.",
            400,
            "invalid_query_param",
        )

    raw_crop = request.args.get("crop")
    crop_filter = raw_crop.strip() if isinstance(raw_crop, str) and raw_crop.strip() else None

    db_path = _db_path()
    try:
        settings = get_system_settings(db_path=db_path)
        active_data_mode = settings["data_mode"]
        if active_data_mode not in ("simulation", "live"):
            return _error_response(
                f"Unsupported system data_mode '{active_data_mode}'.",
                500,
                "invalid_data_mode",
            )

        resolved_data_mode = active_data_mode if raw_data_mode == "active" else raw_data_mode

        readings = (
            query_telemetry_readings(
                data_mode=resolved_data_mode, range_name=raw_range, db_path=db_path
            )
            if raw_type in ("soil_moisture", "complete")
            else []
        )
        events = (
            query_irrigation_events(
                data_mode=resolved_data_mode,
                zone_number=zone_number,
                crop_name=crop_filter,
                irrigation_mode=irr_mode_filter,
                range_name=raw_range,
                db_path=db_path,
            )
            if raw_type in ("water_consumption", "irrigation_activity", "crop_performance", "complete")
            else []
        )
        zones_db = (
            get_all_zones(db_path=db_path)
            if raw_type in ("crop_performance", "complete")
            else []
        )
        crops_db = get_all_crops(db_path=db_path) if raw_type == "crop_performance" else []
    except ValueError as exc:
        return _error_response(str(exc), 400, "invalid_query_param")
    except (sqlite3.Error, LookupError):
        return _error_response("Failed to generate CSV report from database.", 500, "database_error")

    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")

    if raw_type == "soil_moisture":
        _build_soil_moisture_csv(writer, readings=readings, zone_number=zone_number)
    elif raw_type == "water_consumption":
        _build_water_consumption_csv(writer, events=events)
    elif raw_type == "irrigation_activity":
        _build_irrigation_activity_csv(writer, events=events)
    elif raw_type == "crop_performance":
        _build_crop_performance_csv(
            writer,
            crops_db=crops_db,
            zones_db=zones_db,
            events=events,
            zone_number=zone_number,
            crop_filter=crop_filter,
            resolved_data_mode=resolved_data_mode,
        )
    else:
        _build_complete_csv(
            writer,
            settings=settings,
            zones_db=zones_db,
            readings=readings,
            events=events,
            zone_number=zone_number,
        )

    csv_bytes = ("\ufeff" + output.getvalue()).encode("utf-8")
    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    safe_filename = f"agropulse_{raw_type}_{today_str}.csv"

    return Response(
        csv_bytes,
        status=200,
        mimetype="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_filename}"',
        },
    )
