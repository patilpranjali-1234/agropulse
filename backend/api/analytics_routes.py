"""Analytics & Reports Data REST API Blueprint for AGROPULSE."""

from __future__ import annotations

import sqlite3
from typing import Any

from flask import Blueprint, current_app, jsonify, request

from database import (
    _parse_iso_datetime,
    get_all_crops,
    get_all_zones,
    get_system_settings,
    query_irrigation_events,
    query_telemetry_readings,
)

analytics_bp = Blueprint("analytics_api", __name__, url_prefix="/api/analytics")


def _db_path() -> str | None:
    return current_app.config.get("DB_PATH")


def _error_response(message: str, status_code: int, code: str) -> tuple[Any, int]:
    return jsonify({"success": False, "code": code, "error": message}), status_code


def _avg(values: list[float | int]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def _is_completed(ev: dict[str, Any]) -> bool:
    return str(ev.get("status") or "").strip().upper() == "COMPLETED"


def _compute_kpis(
    readings: list[dict[str, Any]],
    completed_events: list[dict[str, Any]],
    all_events: list[dict[str, Any]],
    zone_number: int | None,
    data_mode_label: str,
) -> dict[str, Any]:
    z1_moist = [
        r["zone1_moisture_pct"]
        for r in readings
        if zone_number in (None, 1) and r.get("zone1_moisture_pct") is not None
    ]
    z2_moist = [
        r["zone2_moisture_pct"]
        for r in readings
        if zone_number in (None, 2) and r.get("zone2_moisture_pct") is not None
    ]
    all_moist = z1_moist + z2_moist

    z1_water = [
        float(e["estimated_water_litres"])
        for e in completed_events
        if e["zone_number"] == 1 and e.get("estimated_water_litres") is not None
    ]
    z2_water = [
        float(e["estimated_water_litres"])
        for e in completed_events
        if e["zone_number"] == 2 and e.get("estimated_water_litres") is not None
    ]

    z1_dur = [
        float(e["duration_minutes"])
        for e in completed_events
        if e["zone_number"] == 1 and e.get("duration_minutes") is not None
    ]
    z2_dur = [
        float(e["duration_minutes"])
        for e in completed_events
        if e["zone_number"] == 2 and e.get("duration_minutes") is not None
    ]
    all_dur = z1_dur + z2_dur

    z1_sessions = sum(1 for e in completed_events if e["zone_number"] == 1)
    z2_sessions = sum(1 for e in completed_events if e["zone_number"] == 2)
    auto_sessions = sum(
        1 for e in completed_events if str(e.get("irrigation_mode") or "").lower() == "automatic"
    )
    manual_sessions = sum(
        1 for e in completed_events if str(e.get("irrigation_mode") or "").lower() == "manual"
    )
    non_completed = sum(1 for e in all_events if not _is_completed(e))

    return {
        "data_mode": data_mode_label,
        "average_soil_moisture_pct": _avg(all_moist),
        "zone1_avg_soil_moisture_pct": _avg(z1_moist) if zone_number in (None, 1) else None,
        "zone2_avg_soil_moisture_pct": _avg(z2_moist) if zone_number in (None, 2) else None,
        "valid_soil_readings_count": len(all_moist),
        "zone1_valid_readings_count": len(z1_moist) if zone_number in (None, 1) else 0,
        "zone2_valid_readings_count": len(z2_moist) if zone_number in (None, 2) else 0,
        "estimated_water_litres": round(sum(z1_water) + sum(z2_water), 2),
        "zone1_estimated_water_litres": round(sum(z1_water), 2) if zone_number in (None, 1) else None,
        "zone2_estimated_water_litres": round(sum(z2_water), 2) if zone_number in (None, 2) else None,
        "water_measurement_type": "estimated",
        "water_measurement_note": "Estimated from pump runtime (no flow sensor installed).",
        "total_sessions": len(completed_events),
        "zone1_sessions": z1_sessions if zone_number in (None, 1) else 0,
        "zone2_sessions": z2_sessions if zone_number in (None, 2) else 0,
        "automatic_sessions": auto_sessions,
        "manual_sessions": manual_sessions,
        "non_completed_sessions": non_completed,
        "average_duration_minutes": _avg(all_dur),
        "zone1_avg_duration_minutes": _avg(z1_dur) if zone_number in (None, 1) else None,
        "zone2_avg_duration_minutes": _avg(z2_dur) if zone_number in (None, 2) else None,
    }


def _compute_mode_distribution(
    completed_events: list[dict[str, Any]],
    all_events: list[dict[str, Any]],
    data_mode_label: str,
) -> dict[str, Any]:
    def counts_for(events: list[dict[str, Any]]) -> dict[str, int]:
        return {
            "automatic": sum(
                1 for e in events if str(e.get("irrigation_mode") or "").lower() == "automatic"
            ),
            "manual": sum(
                1 for e in events if str(e.get("irrigation_mode") or "").lower() == "manual"
            ),
        }

    overall = counts_for(completed_events)
    z1 = counts_for([e for e in completed_events if e["zone_number"] == 1])
    z2 = counts_for([e for e in completed_events if e["zone_number"] == 2])
    non_completed = sum(1 for e in all_events if not _is_completed(e))

    return {
        "data_mode": data_mode_label,
        "automatic_sessions": overall["automatic"],
        "manual_sessions": overall["manual"],
        "zone1": z1,
        "zone2": z2,
        "non_completed_sessions": non_completed,
    }


def _compute_zone_comparison(
    zones_db: list[dict[str, Any]],
    readings: list[dict[str, Any]],
    completed_events: list[dict[str, Any]],
    zone_number: int | None,
    data_mode_label: str,
) -> dict[str, Any]:
    comparison: dict[str, Any] = {"data_mode": data_mode_label}
    for z in zones_db:
        z_num = z["zone_number"]
        key = f"zone{z_num}"
        if zone_number is not None and zone_number != z_num:
            comparison[key] = None
            continue

        moist_col = "zone1_moisture_pct" if z_num == 1 else "zone2_moisture_pct"
        moist_vals = [r[moist_col] for r in readings if r.get(moist_col) is not None]
        z_events = [e for e in completed_events if e["zone_number"] == z_num]
        water_vals = [
            float(e["estimated_water_litres"])
            for e in z_events
            if e.get("estimated_water_litres") is not None
        ]
        dur_vals = [
            float(e["duration_minutes"])
            for e in z_events
            if e.get("duration_minutes") is not None
        ]

        comparison[key] = {
            "zone_number": z_num,
            "zone_name": z["zone_name"],
            "currently_assigned_crop": z.get("crop_name"),
            "configured_moisture_range": {
                "min": z.get("min_moisture"),
                "max": z.get("max_moisture"),
            },
            "average_soil_moisture_pct": _avg(moist_vals),
            "estimated_water_litres": round(sum(water_vals), 2),
            "water_measurement_type": "estimated",
            "irrigation_sessions": len(z_events),
            "average_duration_minutes": _avg(dur_vals),
        }

    return comparison


def _compute_system_performance(
    readings: list[dict[str, Any]],
    zone_number: int | None,
    data_mode_label: str,
) -> dict[str, Any]:
    z1_avail = (
        sum(1 for r in readings if r.get("zone1_moisture_pct") is not None)
        if zone_number in (None, 1)
        else 0
    )
    z1_miss = (
        sum(1 for r in readings if r.get("zone1_moisture_pct") is None)
        if zone_number in (None, 1)
        else 0
    )
    z2_avail = (
        sum(1 for r in readings if r.get("zone2_moisture_pct") is not None)
        if zone_number in (None, 2)
        else 0
    )
    z2_miss = (
        sum(1 for r in readings if r.get("zone2_moisture_pct") is None)
        if zone_number in (None, 2)
        else 0
    )

    return {
        "data_mode": data_mode_label,
        "total_telemetry_entries": len(readings),
        "esp32_connected_readings": sum(1 for r in readings if r.get("esp32_connected") is True),
        "esp32_disconnected_readings": sum(1 for r in readings if r.get("esp32_connected") is False),
        "esp32_unknown_readings": sum(1 for r in readings if r.get("esp32_connected") is None),
        "zone1_available_soil_readings": z1_avail,
        "zone1_missing_soil_readings": z1_miss,
        "zone2_available_soil_readings": z2_avail,
        "zone2_missing_soil_readings": z2_miss,
        "total_missing_soil_readings": z1_miss + z2_miss,
        "uptime_percentage": None,
        "uptime_note": "Continuous connection-drop logging is required before calculating uptime percentage.",
    }


def _build_soil_moisture_trends(
    readings: list[dict[str, Any]], zone_number: int | None
) -> list[dict[str, Any]]:
    points: list[dict[str, Any]] = []
    for r in readings:
        points.append(
            {
                "timestamp": r.get("timestamp"),
                "zone1_moisture_pct": r.get("zone1_moisture_pct") if zone_number in (None, 1) else None,
                "zone2_moisture_pct": r.get("zone2_moisture_pct") if zone_number in (None, 2) else None,
                "data_mode": r.get("data_mode"),
            }
        )
    return points


def _build_water_consumption_trends(
    completed_events: list[dict[str, Any]], zone_number: int | None
) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, str], dict[str, Any]] = {}
    for ev in completed_events:
        dt = _parse_iso_datetime(ev.get("start_time"))
        if dt is None:
            continue
        date_key = dt.strftime("%Y-%m-%d")
        dm = ev["data_mode"]
        key = (date_key, dm)
        bucket = buckets.setdefault(
            key,
            {
                "date": date_key,
                "data_mode": dm,
                "zone1_estimated_litres": 0.0 if zone_number in (None, 1) else None,
                "zone2_estimated_litres": 0.0 if zone_number in (None, 2) else None,
                "combined_estimated_litres": 0.0,
                "measurement_type": "estimated",
            },
        )
        est = ev.get("estimated_water_litres")
        if est is None:
            continue
        val = float(est)
        if ev["zone_number"] == 1 and bucket["zone1_estimated_litres"] is not None:
            bucket["zone1_estimated_litres"] = round(bucket["zone1_estimated_litres"] + val, 2)
        elif ev["zone_number"] == 2 and bucket["zone2_estimated_litres"] is not None:
            bucket["zone2_estimated_litres"] = round(bucket["zone2_estimated_litres"] + val, 2)
        bucket["combined_estimated_litres"] = round(bucket["combined_estimated_litres"] + val, 2)

    return [buckets[k] for k in sorted(buckets.keys())]


def _build_irrigation_frequency(
    completed_events: list[dict[str, Any]], zone_number: int | None
) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, str], dict[str, Any]] = {}
    for ev in completed_events:
        dt = _parse_iso_datetime(ev.get("start_time"))
        if dt is None:
            continue
        date_key = dt.strftime("%Y-%m-%d")
        dm = ev["data_mode"]
        key = (date_key, dm)
        bucket = buckets.setdefault(
            key,
            {
                "date": date_key,
                "data_mode": dm,
                "zone1_sessions": 0 if zone_number in (None, 1) else 0,
                "zone2_sessions": 0 if zone_number in (None, 2) else 0,
                "combined_sessions": 0,
            },
        )
        if ev["zone_number"] == 1:
            bucket["zone1_sessions"] += 1
        elif ev["zone_number"] == 2:
            bucket["zone2_sessions"] += 1
        bucket["combined_sessions"] += 1

    return [buckets[k] for k in sorted(buckets.keys())]


def _build_crop_performance(
    crops_db: list[dict[str, Any]],
    zones_db: list[dict[str, Any]],
    completed_events: list[dict[str, Any]],
    zone_number: int | None,
    crop_filter: str | None,
    resolved_data_mode: str,
) -> list[dict[str, Any]]:
    crop_id_by_name = {c["name"].lower(): c["id"] for c in crops_db}
    assigned_by_crop: dict[str, set[int]] = {}
    for z in zones_db:
        if z.get("crop_name"):
            assigned_by_crop.setdefault(z["crop_name"].lower(), set()).add(z["zone_number"])

    grouped: dict[tuple[str, int, str], dict[str, Any]] = {}
    for ev in completed_events:
        c_name = ev.get("crop_name") or "Unassigned"
        z_num = ev["zone_number"]
        dm = ev["data_mode"]
        key = (c_name, z_num, dm)
        entry = grouped.setdefault(
            key,
            {
                "crop_id": crop_id_by_name.get(c_name.lower()),
                "crop_name": c_name,
                "zone_number": z_num,
                "zone_name": ev.get("zone_name"),
                "data_mode": dm,
                "total_sessions": 0,
                "_water_vals": [],
                "_dur_vals": [],
                "assigned_to_zone_1": 1 in assigned_by_crop.get(c_name.lower(), set()),
                "assigned_to_zone_2": 2 in assigned_by_crop.get(c_name.lower(), set()),
                "is_currently_assigned": z_num in assigned_by_crop.get(c_name.lower(), set()),
                "has_historical_activity": True,
            },
        )
        entry["total_sessions"] += 1
        if ev.get("estimated_water_litres") is not None:
            entry["_water_vals"].append(float(ev["estimated_water_litres"]))
        if ev.get("duration_minutes") is not None:
            entry["_dur_vals"].append(float(ev["duration_minutes"]))

    results: list[dict[str, Any]] = []
    seen_zone_crops: set[tuple[str, int]] = set()
    for entry in grouped.values():
        water_vals = entry.pop("_water_vals")
        dur_vals = entry.pop("_dur_vals")
        entry["estimated_water_litres"] = round(sum(water_vals), 2) if water_vals else None
        entry["measurement_type"] = "estimated"
        entry["average_duration_minutes"] = _avg(dur_vals)
        results.append(entry)
        seen_zone_crops.add((entry["crop_name"].lower(), entry["zone_number"]))

    # Include currently assigned crops with no historical records (without fabricating values)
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

        results.append(
            {
                "crop_id": z.get("crop_id"),
                "crop_name": c_name,
                "zone_number": z_num,
                "zone_name": z["zone_name"],
                "data_mode": resolved_data_mode,
                "total_sessions": 0,
                "estimated_water_litres": None,
                "measurement_type": "estimated",
                "average_duration_minutes": None,
                "assigned_to_zone_1": 1 in assigned_by_crop.get(c_name.lower(), set()),
                "assigned_to_zone_2": 2 in assigned_by_crop.get(c_name.lower(), set()),
                "is_currently_assigned": True,
                "has_historical_activity": False,
            }
        )

    results.sort(key=lambda r: (r["zone_number"], r["crop_name"], r["data_mode"]))
    return results


@analytics_bp.route("/overview", methods=["GET"])
def analytics_overview():
    """Return historical two-zone analytics derived strictly from recorded SQLite data."""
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
                f"Unsupported system data_mode '{active_data_mode}'.", 500, "invalid_data_mode"
            )

        resolved_data_mode = active_data_mode if raw_data_mode == "active" else raw_data_mode

        zones_db = get_all_zones(db_path=db_path)
        crops_db = get_all_crops(db_path=db_path)
        readings = query_telemetry_readings(
            data_mode=resolved_data_mode, range_name=raw_range, db_path=db_path
        )
        all_events = query_irrigation_events(
            data_mode=resolved_data_mode,
            zone_number=zone_number,
            crop_name=crop_filter,
            irrigation_mode=irr_mode_filter,
            range_name=raw_range,
            db_path=db_path,
        )
    except ValueError as exc:
        return _error_response(str(exc), 400, "invalid_query_param")
    except (sqlite3.Error, LookupError):
        return _error_response("Failed to retrieve analytics records.", 500, "database_error")

    completed_events = [e for e in all_events if _is_completed(e)]

    # Reference thresholds from zones table
    thresholds = {
        f"zone{z['zone_number']}": {
            "crop": z.get("crop_name"),
            "min_moisture": z.get("min_moisture"),
            "max_moisture": z.get("max_moisture"),
            "is_reference_only": True,
        }
        for z in zones_db
    }

    if resolved_data_mode == "all":
        sim_readings = [r for r in readings if r["data_mode"] == "simulation"]
        live_readings = [r for r in readings if r["data_mode"] == "live"]
        sim_all_events = [e for e in all_events if e["data_mode"] == "simulation"]
        live_all_events = [e for e in all_events if e["data_mode"] == "live"]
        sim_comp = [e for e in completed_events if e["data_mode"] == "simulation"]
        live_comp = [e for e in completed_events if e["data_mode"] == "live"]

        kpis = {
            "data_mode": "all",
            "separated": True,
            "note": "Simulation and Live KPIs are separated under by_data_mode and never combined.",
            "by_data_mode": {
                "simulation": _compute_kpis(sim_readings, sim_comp, sim_all_events, zone_number, "simulation"),
                "live": _compute_kpis(live_readings, live_comp, live_all_events, zone_number, "live"),
            },
        }
        mode_dist = {
            "data_mode": "all",
            "separated": True,
            "by_data_mode": {
                "simulation": _compute_mode_distribution(sim_comp, sim_all_events, "simulation"),
                "live": _compute_mode_distribution(live_comp, live_all_events, "live"),
            },
        }
        zone_comp = {
            "data_mode": "all",
            "separated": True,
            "by_data_mode": {
                "simulation": _compute_zone_comparison(zones_db, sim_readings, sim_comp, zone_number, "simulation"),
                "live": _compute_zone_comparison(zones_db, live_readings, live_comp, zone_number, "live"),
            },
        }
        sys_perf = {
            "data_mode": "all",
            "separated": True,
            "by_data_mode": {
                "simulation": _compute_system_performance(sim_readings, zone_number, "simulation"),
                "live": _compute_system_performance(live_readings, zone_number, "live"),
            },
        }
    else:
        kpis = _compute_kpis(readings, completed_events, all_events, zone_number, resolved_data_mode)
        mode_dist = _compute_mode_distribution(completed_events, all_events, resolved_data_mode)
        zone_comp = _compute_zone_comparison(zones_db, readings, completed_events, zone_number, resolved_data_mode)
        sys_perf = _compute_system_performance(readings, zone_number, resolved_data_mode)

    return jsonify(
        {
            "success": True,
            "filters": {
                "range": raw_range,
                "zone": raw_zone,
                "data_mode": resolved_data_mode,
                "requested_data_mode": raw_data_mode,
                "irrigation_mode": raw_irr_mode,
                "crop": crop_filter,
            },
            "kpis": kpis,
            "soil_moisture_trends": _build_soil_moisture_trends(readings, zone_number),
            "moisture_thresholds": thresholds,
            "water_consumption_trends": _build_water_consumption_trends(completed_events, zone_number),
            "irrigation_mode_distribution": mode_dist,
            "irrigation_frequency": _build_irrigation_frequency(completed_events, zone_number),
            "crop_performance": _build_crop_performance(
                crops_db, zones_db, completed_events, zone_number, crop_filter, resolved_data_mode
            ),
            "zone_comparison": zone_comp,
            "system_performance": sys_perf,
            "metadata": {
                "data_mode": resolved_data_mode,
                "timezone": "UTC",
                "has_historical_records": bool(readings or all_events),
                "flow_sensor": "not_installed",
                "temperature_sensor": "not_installed",
            },
        }
    )
