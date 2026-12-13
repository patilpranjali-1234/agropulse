"""SQLite database setup, seeding, and helper functions for AGROPULSE."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
DB_PATH = os.path.join(INSTANCE_DIR, "agropulse.db")

_UNSET = object()

# Seeded verbatim from frontend/agropulse_crop_management.html
SEED_CROPS: list[dict[str, Any]] = [
    {
        "name": "Tomato",
        "category": "Vegetable",
        "growth_stage": "Growing",
        "default_min_moisture": 40,
        "default_max_moisture": 60,
        "description": "Warm-season fruiting crop requiring steady root moisture without waterlogging.",
        "irrigation_guidance": "Water at the root zone in early morning; keep foliage dry.",
        "image_key": "crop_tomato.jpg",
        "agronomic_info": {
            "badge": "Warm-Season Vegetable",
            "type": "Fruiting Vegetable (Solanaceae)",
            "conditions": "21\u201329\u00b0C daytime warmth with 6\u20138 hours of direct sunlight.",
            "water": "Moderate, steady moisture; avoid sudden wet-dry swings.",
            "soil": "Well-drained loamy soil rich in organic matter (pH 6.0\u20136.8).",
            "guidance": "Water at the root zone in early morning; keep foliage dry.",
            "stages": "Seedling \u2192 Vegetative (Growing) \u2192 Flowering \u2192 Fruiting.",
        },
    },
    {
        "name": "Rice",
        "category": "Grain",
        "growth_stage": "Tillering",
        "default_min_moisture": 70,
        "default_max_moisture": 85,
        "description": "High-moisture paddy cereal crop thriving in saturated or flooded soil beds.",
        "irrigation_guidance": "Maintain consistent shallow moisture; pause during heavy rain.",
        "image_key": "crop_rice.jpg",
        "agronomic_info": {
            "badge": "High-Moisture Cereal",
            "type": "Semi-Aquatic Grain (Poaceae)",
            "conditions": "24\u201335\u00b0C humid climate with abundant sunlight.",
            "water": "High water demand; maintains saturated root zones.",
            "soil": "Clayey or silty loam with strong water retention (pH 5.5\u20136.5).",
            "guidance": "Maintain consistent shallow moisture; pause during heavy rain.",
            "stages": "Germination \u2192 Tillering \u2192 Panicle Initiation \u2192 Ripening.",
        },
    },
    {
        "name": "Wheat",
        "category": "Grain",
        "growth_stage": "Heading",
        "default_min_moisture": 35,
        "default_max_moisture": 55,
        "description": "Cool-season staple grain needing moderate moisture during crown and grain fill.",
        "irrigation_guidance": "Prioritize irrigation at crown root and flowering stages.",
        "image_key": "crop_wheat.jpg",
        "agronomic_info": {
            "badge": "Cool-Season Cereal",
            "type": "Cereal Grain (Triticum)",
            "conditions": "15\u201324\u00b0C temperate conditions with moderate humidity.",
            "water": "Low to moderate; sensitive to prolonged standing water.",
            "soil": "Fertile clay-loam or silt-loam with good drainage (pH 6.0\u20137.0).",
            "guidance": "Prioritize irrigation at crown root and flowering stages.",
            "stages": "Emergence \u2192 Tillering \u2192 Heading \u2192 Grain Filling.",
        },
    },
    {
        "name": "Maize",
        "category": "Grain",
        "growth_stage": "Vegetative",
        "default_min_moisture": 45,
        "default_max_moisture": 65,
        "description": "Fast-growing tall cereal with peak water demand during tasseling and silking.",
        "irrigation_guidance": "Avoid moisture stress during pollination for full ear fill.",
        "image_key": "crop_maize.jpg",
        "agronomic_info": {
            "badge": "Warm-Season Cereal",
            "type": "Cereal Crop (Zea mays)",
            "conditions": "20\u201332\u00b0C sunny days with warm nights.",
            "water": "Moderate to high during rapid stem elongation and silking.",
            "soil": "Deep, well-aerated sandy loam to clay loam (pH 5.8\u20137.0).",
            "guidance": "Avoid moisture stress during pollination for full ear fill.",
            "stages": "Emergence \u2192 Vegetative \u2192 Tasseling & Silking \u2192 Maturity.",
        },
    },
    {
        "name": "Potato",
        "category": "Root Crop",
        "growth_stage": "Tuber Bulking",
        "default_min_moisture": 50,
        "default_max_moisture": 70,
        "description": "Shallow-rooted tuber crop needing even moisture for uniform tuber development.",
        "irrigation_guidance": "Keep soil evenly moist during tuber initiation and bulking.",
        "image_key": "crop_potato.jpg",
        "agronomic_info": {
            "badge": "Cool-Season Tuber",
            "type": "Root & Tuber Crop (Solanum)",
            "conditions": "15\u201322\u00b0C cool soil temperatures with full sun.",
            "water": "Consistent light-to-moderate irrigation; avoid soggy ridges.",
            "soil": "Loose, well-drained sandy loam (pH 5.2\u20136.4).",
            "guidance": "Keep soil evenly moist during tuber initiation and bulking.",
            "stages": "Sprouting \u2192 Vegetative \u2192 Tuber Initiation \u2192 Bulking.",
        },
    },
    {
        "name": "Cotton",
        "category": "Fiber Crop",
        "growth_stage": "Boll Development",
        "default_min_moisture": 30,
        "default_max_moisture": 50,
        "description": "Deep-rooted warm-climate fiber crop tolerant of drier intervals before boll opening.",
        "irrigation_guidance": "Deep, spaced irrigation cycles encourage strong taproots.",
        "image_key": "crop_cotton.jpg",
        "agronomic_info": {
            "badge": "Warm-Climate Fiber",
            "type": "Fiber Crop (Gossypium)",
            "conditions": "25\u201335\u00b0C long frost-free growing season.",
            "water": "Low to moderate; reduce irrigation once bolls begin opening.",
            "soil": "Deep, well-drained alluvial or black cotton soil (pH 6.0\u20137.5).",
            "guidance": "Deep, spaced irrigation cycles encourage strong taproots.",
            "stages": "Emergence \u2192 Squaring \u2192 Flowering \u2192 Boll Opening.",
        },
    },
]

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS system_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    farm_name TEXT NOT NULL,
    farm_location TEXT NOT NULL,
    farm_size TEXT NOT NULL,
    soil_type TEXT NOT NULL,
    tank_capacity_litres REAL CHECK (tank_capacity_litres IS NULL OR tank_capacity_litres > 0),
    low_tank_threshold_pct INTEGER NOT NULL DEFAULT 15 CHECK (low_tank_threshold_pct BETWEEN 0 AND 100),
    data_mode TEXT NOT NULL DEFAULT 'simulation' CHECK (data_mode IN ('simulation', 'live')),
    irrigation_mode TEXT NOT NULL DEFAULT 'automatic' CHECK (irrigation_mode IN ('automatic', 'manual')),
    rain_protection_enabled INTEGER NOT NULL DEFAULT 1 CHECK (rain_protection_enabled IN (0, 1)),
    low_tank_protection_enabled INTEGER NOT NULL DEFAULT 1 CHECK (low_tank_protection_enabled IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS crops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL,
    growth_stage TEXT NOT NULL,
    default_min_moisture INTEGER NOT NULL CHECK (default_min_moisture BETWEEN 0 AND 100),
    default_max_moisture INTEGER NOT NULL CHECK (
        default_max_moisture BETWEEN 0 AND 100
        AND default_max_moisture >= default_min_moisture
    ),
    description TEXT NOT NULL,
    irrigation_guidance TEXT NOT NULL,
    agronomic_info_json TEXT NOT NULL,
    image_key TEXT,
    is_custom INTEGER NOT NULL DEFAULT 0 CHECK (is_custom IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS zones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zone_number INTEGER NOT NULL UNIQUE CHECK (zone_number IN (1, 2)),
    zone_name TEXT NOT NULL,
    crop_id INTEGER REFERENCES crops(id) ON DELETE SET NULL,
    min_moisture INTEGER CHECK (min_moisture IS NULL OR (min_moisture BETWEEN 0 AND 100)),
    max_moisture INTEGER CHECK (max_moisture IS NULL OR (max_moisture BETWEEN 0 AND 100)),
    sensor_label TEXT NOT NULL,
    valve_label TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (min_moisture IS NULL OR max_moisture IS NULL OR max_moisture >= min_moisture)
);

CREATE TABLE IF NOT EXISTS telemetry_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    data_mode TEXT NOT NULL CHECK (data_mode IN ('simulation', 'live')),
    esp32_connected INTEGER CHECK (esp32_connected IS NULL OR esp32_connected IN (0, 1)),
    tank_level_pct INTEGER CHECK (tank_level_pct IS NULL OR (tank_level_pct BETWEEN 0 AND 100)),
    rain_detected INTEGER CHECK (rain_detected IS NULL OR rain_detected IN (0, 1)),
    pump_status TEXT CHECK (pump_status IS NULL OR pump_status IN ('ON', 'OFF')),
    zone1_moisture_pct INTEGER CHECK (zone1_moisture_pct IS NULL OR (zone1_moisture_pct BETWEEN 0 AND 100)),
    zone1_valve_status TEXT CHECK (zone1_valve_status IS NULL OR zone1_valve_status IN ('OPEN', 'CLOSED')),
    zone1_irrigation_status TEXT,
    zone2_moisture_pct INTEGER CHECK (zone2_moisture_pct IS NULL OR (zone2_moisture_pct BETWEEN 0 AND 100)),
    zone2_valve_status TEXT CHECK (zone2_valve_status IS NULL OR zone2_valve_status IN ('OPEN', 'CLOSED')),
    zone2_irrigation_status TEXT
);

CREATE TABLE IF NOT EXISTS irrigation_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zone_id INTEGER NOT NULL REFERENCES zones(id) ON DELETE RESTRICT,
    crop_name TEXT,
    data_mode TEXT NOT NULL CHECK (data_mode IN ('simulation', 'live')),
    irrigation_mode TEXT NOT NULL CHECK (irrigation_mode IN ('automatic', 'manual')),
    start_time TEXT NOT NULL,
    end_time TEXT,
    duration_minutes REAL CHECK (duration_minutes IS NULL OR duration_minutes >= 0),
    moisture_before_pct INTEGER CHECK (moisture_before_pct IS NULL OR (moisture_before_pct BETWEEN 0 AND 100)),
    moisture_after_pct INTEGER CHECK (moisture_after_pct IS NULL OR (moisture_after_pct BETWEEN 0 AND 100)),
    estimated_water_litres REAL CHECK (estimated_water_litres IS NULL OR estimated_water_litres >= 0),
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS simulation_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    tank_level_pct INTEGER NOT NULL DEFAULT 78 CHECK (tank_level_pct BETWEEN 0 AND 100),
    rain_detected INTEGER NOT NULL DEFAULT 0 CHECK (rain_detected IN (0, 1)),
    pump_on INTEGER NOT NULL DEFAULT 0 CHECK (pump_on IN (0, 1)),
    zone1_moisture_pct INTEGER NOT NULL DEFAULT 42 CHECK (zone1_moisture_pct BETWEEN 0 AND 100),
    zone1_valve_open INTEGER NOT NULL DEFAULT 0 CHECK (zone1_valve_open IN (0, 1)),
    zone2_moisture_pct INTEGER NOT NULL DEFAULT 42 CHECK (zone2_moisture_pct BETWEEN 0 AND 100),
    zone2_valve_open INTEGER NOT NULL DEFAULT 0 CHECK (zone2_valve_open IN (0, 1)),
    updated_at TEXT NOT NULL
);
"""


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    cleaned = str(value).strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resolve_db_path(db_path: str | None = None) -> str:
    return db_path if db_path is not None else DB_PATH


def _validate_percentage(value: Any, field_name: str, *, allow_none: bool = False) -> int | None:
    if value is None:
        if allow_none:
            return None
        raise ValueError(f"{field_name} cannot be null.")
    if isinstance(value, (bool, float)):
        raise ValueError(f"{field_name} must be an integer between 0 and 100.")
    try:
        num = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be an integer between 0 and 100.") from exc
    if num < 0 or num > 100:
        raise ValueError(f"{field_name} must be between 0 and 100.")
    return num


def _validate_bool_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, int) and value in (0, 1):
        return value
    raise ValueError(f"{field_name} must be a boolean or 0/1.")


def get_db_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with Row factory and foreign key enforcement enabled."""
    target = _resolve_db_path(db_path)
    parent = os.path.dirname(os.path.abspath(target))
    if parent:
        os.makedirs(parent, exist_ok=True)
    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def initialize_database(db_path: str | None = None) -> None:
    """Create tables and seed initial records idempotently inside a transaction."""
    target = _resolve_db_path(db_path)
    parent = os.path.dirname(os.path.abspath(target))
    if parent:
        os.makedirs(parent, exist_ok=True)

    now = _utc_now_iso()
    conn = get_db_connection(target)
    try:
        with conn:
            conn.executescript(_SCHEMA_SQL)
            # Re-enable foreign_keys after executescript commits/resets state if needed.
            conn.execute("PRAGMA foreign_keys = ON;")

            # 1. Seed 6 crops if not present (by unique name).
            for crop in SEED_CROPS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO crops (
                        name, category, growth_stage,
                        default_min_moisture, default_max_moisture,
                        description, irrigation_guidance, agronomic_info_json,
                        image_key, is_custom, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        crop["name"],
                        crop["category"],
                        crop["growth_stage"],
                        crop["default_min_moisture"],
                        crop["default_max_moisture"],
                        crop["description"],
                        crop["irrigation_guidance"],
                        json.dumps(crop["agronomic_info"]),
                        crop["image_key"],
                        now,
                        now,
                    ),
                )

            # 2. Seed single system_settings row if missing.
            settings_exists = conn.execute("SELECT 1 FROM system_settings WHERE id = 1").fetchone()
            if settings_exists is None:
                conn.execute(
                    """
                    INSERT INTO system_settings (
                        id, farm_name, farm_location, farm_size, soil_type,
                        tank_capacity_litres, low_tank_threshold_pct,
                        data_mode, irrigation_mode,
                        rain_protection_enabled, low_tank_protection_enabled,
                        created_at, updated_at
                    ) VALUES (1, ?, ?, ?, ?, NULL, 15, 'simulation', 'automatic', 1, 1, ?, ?)
                    """,
                    ("GreenValley Farm", "Plot A, Pune Region", "12 Acres", "Loamy", now, now),
                )

            # 3. Seed Zone 1 (Tomato) and Zone 2 (unassigned) if missing.
            tomato_row = conn.execute(
                "SELECT id, default_min_moisture, default_max_moisture FROM crops WHERE name = ?",
                ("Tomato",),
            ).fetchone()
            tomato_id = tomato_row["id"] if tomato_row else None
            tomato_min = tomato_row["default_min_moisture"] if tomato_row else 40
            tomato_max = tomato_row["default_max_moisture"] if tomato_row else 60

            zone1_exists = conn.execute("SELECT 1 FROM zones WHERE zone_number = 1").fetchone()
            if zone1_exists is None:
                conn.execute(
                    """
                    INSERT INTO zones (
                        zone_number, zone_name, crop_id, min_moisture, max_moisture,
                        sensor_label, valve_label, enabled, created_at, updated_at
                    ) VALUES (1, 'Zone 1', ?, ?, ?, 'Soil Moisture Sensor 1', 'Valve 1', 1, ?, ?)
                    """,
                    (tomato_id, tomato_min, tomato_max, now, now),
                )

            zone2_exists = conn.execute("SELECT 1 FROM zones WHERE zone_number = 2").fetchone()
            if zone2_exists is None:
                conn.execute(
                    """
                    INSERT INTO zones (
                        zone_number, zone_name, crop_id, min_moisture, max_moisture,
                        sensor_label, valve_label, enabled, created_at, updated_at
                    ) VALUES (2, 'Zone 2', NULL, NULL, NULL, 'Soil Moisture Sensor 2', 'Valve 2', 1, ?, ?)
                    """,
                    (now, now),
                )

            # 4. Seed single simulation_state row if missing (using Stitch demo defaults).
            sim_exists = conn.execute("SELECT 1 FROM simulation_state WHERE id = 1").fetchone()
            if sim_exists is None:
                conn.execute(
                    """
                    INSERT INTO simulation_state (
                        id, tank_level_pct, rain_detected, pump_on,
                        zone1_moisture_pct, zone1_valve_open,
                        zone2_moisture_pct, zone2_valve_open,
                        updated_at
                    ) VALUES (1, 78, 0, 0, 42, 0, 42, 0, ?)
                    """,
                    (now,),
                )
    finally:
        conn.close()


def _format_settings_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["rain_protection_enabled"] = bool(data["rain_protection_enabled"])
    data["low_tank_protection_enabled"] = bool(data["low_tank_protection_enabled"])
    return data


def _format_crop_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["is_custom"] = bool(data["is_custom"])
    try:
        data["agronomic_info"] = json.loads(data["agronomic_info_json"])
    except (TypeError, ValueError):
        data["agronomic_info"] = {}
    return data


def _format_zone_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["enabled"] = bool(data["enabled"])
    return data


def _format_simulation_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["rain_detected"] = bool(data["rain_detected"])
    data["pump_on"] = bool(data["pump_on"])
    data["zone1_valve_open"] = bool(data["zone1_valve_open"])
    data["zone2_valve_open"] = bool(data["zone2_valve_open"])
    return data


def get_system_settings(db_path: str | None = None) -> dict[str, Any]:
    """Fetch the single system_settings configuration record."""
    conn = get_db_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM system_settings WHERE id = 1").fetchone()
        if row is None:
            raise LookupError("System settings record not initialized.")
        return _format_settings_row(row)
    finally:
        conn.close()


def update_system_settings(updates: dict[str, Any], db_path: str | None = None) -> dict[str, Any]:
    """Validate and update allowed fields in system_settings."""
    if not isinstance(updates, dict) or not updates:
        raise ValueError("Updates must be a non-empty dictionary.")

    allowed_text = ("farm_name", "farm_location", "farm_size", "soil_type")
    fields_to_set: dict[str, Any] = {}

    for key in allowed_text:
        if key in updates:
            val = str(updates[key]).strip()
            if not val:
                raise ValueError(f"{key} cannot be empty.")
            fields_to_set[key] = val

    if "tank_capacity_litres" in updates:
        cap = updates["tank_capacity_litres"]
        if cap is None:
            fields_to_set["tank_capacity_litres"] = None
        else:
            if isinstance(cap, bool):
                raise ValueError("tank_capacity_litres must be a positive number.")
            try:
                cap_val = float(cap)
            except (TypeError, ValueError) as exc:
                raise ValueError("tank_capacity_litres must be a positive number.") from exc
            if cap_val <= 0:
                raise ValueError("tank_capacity_litres must be greater than 0.")
            fields_to_set["tank_capacity_litres"] = cap_val

    if "low_tank_threshold_pct" in updates:
        fields_to_set["low_tank_threshold_pct"] = _validate_percentage(
            updates["low_tank_threshold_pct"], "low_tank_threshold_pct"
        )

    if "data_mode" in updates:
        dm = str(updates["data_mode"]).strip().lower()
        if dm not in ("simulation", "live"):
            raise ValueError("data_mode must be 'simulation' or 'live'.")
        fields_to_set["data_mode"] = dm

    if "irrigation_mode" in updates:
        im = str(updates["irrigation_mode"]).strip().lower()
        if im not in ("automatic", "manual"):
            raise ValueError("irrigation_mode must be 'automatic' or 'manual'.")
        fields_to_set["irrigation_mode"] = im

    for bool_key in ("rain_protection_enabled", "low_tank_protection_enabled"):
        if bool_key in updates:
            fields_to_set[bool_key] = _validate_bool_int(updates[bool_key], bool_key)

    if not fields_to_set:
        raise ValueError("No valid system_settings fields provided.")

    fields_to_set["updated_at"] = _utc_now_iso()
    assignments = ", ".join(f"{col} = ?" for col in fields_to_set)
    params = list(fields_to_set.values())

    conn = get_db_connection(db_path)
    try:
        with conn:
            cur = conn.execute(f"UPDATE system_settings SET {assignments} WHERE id = 1", params)
            if cur.rowcount == 0:
                raise LookupError("System settings record not found.")
        row = conn.execute("SELECT * FROM system_settings WHERE id = 1").fetchone()
        return _format_settings_row(row)
    finally:
        conn.close()


def get_all_crops(db_path: str | None = None) -> list[dict[str, Any]]:
    """Return all crop profiles ordered by id."""
    conn = get_db_connection(db_path)
    try:
        rows = conn.execute("SELECT * FROM crops ORDER BY id ASC").fetchall()
        return [_format_crop_row(r) for r in rows]
    finally:
        conn.close()


def get_crop_by_id(crop_id: int, db_path: str | None = None) -> dict[str, Any]:
    """Return one crop profile by id or raise LookupError."""
    conn = get_db_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM crops WHERE id = ?", (crop_id,)).fetchone()
        if row is None:
            raise LookupError(f"Crop with id {crop_id} not found.")
        return _format_crop_row(row)
    finally:
        conn.close()


def create_crop(data: dict[str, Any], db_path: str | None = None) -> dict[str, Any]:
    """Validate and insert a new custom crop profile."""
    if not isinstance(data, dict):
        raise ValueError("Crop payload must be a JSON object.")

    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError("Crop name is required.")

    category = str(data.get("category") or "").strip()
    if not category:
        raise ValueError("Crop category is required.")

    raw_min = data["default_min_moisture"] if data.get("default_min_moisture") is not None else data.get("min_moisture")
    raw_max = data["default_max_moisture"] if data.get("default_max_moisture") is not None else data.get("max_moisture")
    min_m = _validate_percentage(raw_min, "default_min_moisture")
    max_m = _validate_percentage(raw_max, "default_max_moisture")
    if max_m < min_m:
        raise ValueError("default_max_moisture must be greater than or equal to default_min_moisture.")

    growth_stage = str(data.get("growth_stage") or "Seedling").strip() or "Seedling"
    description = str(data.get("description") or "").strip()
    irrigation_guidance = str(data.get("irrigation_guidance") or "").strip()
    image_key = data.get("image_key")
    if image_key is not None:
        image_key = str(image_key).strip() or None

    agronomic_info = data.get("agronomic_info")
    if agronomic_info is None:
        agronomic_info = {}
    elif not isinstance(agronomic_info, dict):
        raise ValueError("agronomic_info must be a JSON object.")

    now = _utc_now_iso()
    conn = get_db_connection(db_path)
    try:
        dup = conn.execute(
            "SELECT 1 FROM crops WHERE LOWER(name) = LOWER(?)",
            (name,),
        ).fetchone()
        if dup is not None:
            raise FileExistsError(f"A crop named '{name}' already exists.")

        with conn:
            cur = conn.execute(
                """
                INSERT INTO crops (
                    name, category, growth_stage,
                    default_min_moisture, default_max_moisture,
                    description, irrigation_guidance, agronomic_info_json,
                    image_key, is_custom, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    name,
                    category,
                    growth_stage,
                    min_m,
                    max_m,
                    description,
                    irrigation_guidance,
                    json.dumps(agronomic_info),
                    image_key,
                    now,
                    now,
                ),
            )
            new_id = cur.lastrowid
        return get_crop_by_id(int(new_id), db_path=db_path)
    finally:
        conn.close()


def update_crop(crop_id: int, data: dict[str, Any], db_path: str | None = None) -> dict[str, Any]:
    """Validate and update an existing crop profile."""
    if not isinstance(data, dict) or not data:
        raise ValueError("Update payload must be a non-empty JSON object.")

    conn = get_db_connection(db_path)
    try:
        existing = conn.execute("SELECT * FROM crops WHERE id = ?", (crop_id,)).fetchone()
        if existing is None:
            raise LookupError(f"Crop with id {crop_id} not found.")

        updates: dict[str, Any] = {}
        if "name" in data:
            name = str(data["name"] or "").strip()
            if not name:
                raise ValueError("Crop name cannot be empty.")
            dup = conn.execute(
                "SELECT 1 FROM crops WHERE LOWER(name) = LOWER(?) AND id != ?",
                (name, crop_id),
            ).fetchone()
            if dup is not None:
                raise FileExistsError(f"A crop named '{name}' already exists.")
            updates["name"] = name

        if "category" in data:
            category = str(data["category"] or "").strip()
            if not category:
                raise ValueError("Crop category cannot be empty.")
            updates["category"] = category

        for text_key in ("growth_stage", "description", "irrigation_guidance"):
            if text_key in data:
                val = str(data[text_key] if data[text_key] is not None else "").strip()
                if text_key == "growth_stage" and not val:
                    raise ValueError("growth_stage cannot be empty.")
                updates[text_key] = val

        if "image_key" in data:
            raw_img = data["image_key"]
            updates["image_key"] = str(raw_img).strip() or None if raw_img is not None else None

        if "agronomic_info" in data:
            info = data["agronomic_info"]
            if info is None:
                info = {}
            elif not isinstance(info, dict):
                raise ValueError("agronomic_info must be a JSON object.")
            updates["agronomic_info_json"] = json.dumps(info)

        new_min = existing["default_min_moisture"]
        if "default_min_moisture" in data or "min_moisture" in data:
            raw_min = data.get("default_min_moisture", data.get("min_moisture"))
            new_min = _validate_percentage(raw_min, "default_min_moisture")
            updates["default_min_moisture"] = new_min

        new_max = existing["default_max_moisture"]
        if "default_max_moisture" in data or "max_moisture" in data:
            raw_max = data.get("default_max_moisture", data.get("max_moisture"))
            new_max = _validate_percentage(raw_max, "default_max_moisture")
            updates["default_max_moisture"] = new_max

        if new_max < new_min:
            raise ValueError("default_max_moisture must be greater than or equal to default_min_moisture.")

        if not updates:
            raise ValueError("No valid crop fields provided to update.")

        updates["updated_at"] = _utc_now_iso()
        assignments = ", ".join(f"{col} = ?" for col in updates)
        params = list(updates.values()) + [crop_id]

        with conn:
            conn.execute(f"UPDATE crops SET {assignments} WHERE id = ?", params)

        return get_crop_by_id(crop_id, db_path=db_path)
    finally:
        conn.close()


def delete_crop(crop_id: int, db_path: str | None = None) -> None:
    """Safely delete a custom crop if it is not seeded and not assigned to any zone."""
    conn = get_db_connection(db_path)
    try:
        existing = conn.execute("SELECT id, name, is_custom FROM crops WHERE id = ?", (crop_id,)).fetchone()
        if existing is None:
            raise LookupError(f"Crop with id {crop_id} not found.")
        if not bool(existing["is_custom"]):
            raise PermissionError("Original seeded crop profiles cannot be deleted.")

        assigned_zones = conn.execute(
            "SELECT zone_number FROM zones WHERE crop_id = ? ORDER BY zone_number ASC",
            (crop_id,),
        ).fetchall()
        if assigned_zones:
            zone_list = ", ".join(f"Zone {r['zone_number']}" for r in assigned_zones)
            raise RuntimeError(
                f"Cannot delete '{existing['name']}' while it is assigned to {zone_list}."
            )

        with conn:
            conn.execute("DELETE FROM crops WHERE id = ?", (crop_id,))
    finally:
        conn.close()


def get_all_zones(db_path: str | None = None) -> list[dict[str, Any]]:
    """Return all configured zones joined with their assigned crop details."""
    conn = get_db_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT z.*,
                   c.name AS crop_name,
                   c.category AS crop_category,
                   c.growth_stage AS crop_growth_stage
            FROM zones z
            LEFT JOIN crops c ON z.crop_id = c.id
            ORDER BY z.zone_number ASC
            """
        ).fetchall()
        return [_format_zone_row(r) for r in rows]
    finally:
        conn.close()


def get_zone_by_number(zone_number: int, db_path: str | None = None) -> dict[str, Any]:
    """Return a single zone (1 or 2) with its assigned crop details."""
    if zone_number not in (1, 2):
        raise ValueError("zone_number must be 1 or 2.")
    conn = get_db_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT z.*,
                   c.name AS crop_name,
                   c.category AS crop_category,
                   c.growth_stage AS crop_growth_stage
            FROM zones z
            LEFT JOIN crops c ON z.crop_id = c.id
            WHERE z.zone_number = ?
            """,
            (zone_number,),
        ).fetchone()
        if row is None:
            raise LookupError(f"Zone {zone_number} not found.")
        return _format_zone_row(row)
    finally:
        conn.close()


def update_zone_configuration(
    zone_number: int,
    *,
    crop_id: Any = _UNSET,
    min_moisture: Any = _UNSET,
    max_moisture: Any = _UNSET,
    zone_name: Any = _UNSET,
    sensor_label: Any = _UNSET,
    valve_label: Any = _UNSET,
    enabled: Any = _UNSET,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Update crop assignment and/or moisture thresholds for Zone 1 or Zone 2."""
    if zone_number not in (1, 2):
        raise ValueError("zone_number must be 1 or 2.")

    conn = get_db_connection(db_path)
    try:
        existing = conn.execute("SELECT * FROM zones WHERE zone_number = ?", (zone_number,)).fetchone()
        if existing is None:
            raise LookupError(f"Zone {zone_number} not found.")

        updates: dict[str, Any] = {}

        if crop_id is not _UNSET:
            if crop_id is None:
                updates["crop_id"] = None
                if min_moisture is _UNSET:
                    new_min = None
                    updates["min_moisture"] = None
                if max_moisture is _UNSET:
                    new_max = None
                    updates["max_moisture"] = None
            else:
                if isinstance(crop_id, (bool, float)):
                    raise ValueError("crop_id must be an integer or null.")
                try:
                    cid = int(crop_id)
                except (TypeError, ValueError) as exc:
                    raise ValueError("crop_id must be an integer or null.") from exc
                crop_row = conn.execute(
                    "SELECT id, default_min_moisture, default_max_moisture FROM crops WHERE id = ?",
                    (cid,),
                ).fetchone()
                if crop_row is None:
                    raise ValueError(f"Crop with id {cid} does not exist.")
                updates["crop_id"] = cid
                if min_moisture is _UNSET:
                    new_min = crop_row["default_min_moisture"]
                    updates["min_moisture"] = new_min
                if max_moisture is _UNSET:
                    new_max = crop_row["default_max_moisture"]
                    updates["max_moisture"] = new_max

        if "min_moisture" not in updates:
            new_min = existing["min_moisture"]
        if min_moisture is not _UNSET:
            new_min = _validate_percentage(min_moisture, "min_moisture", allow_none=True)
            updates["min_moisture"] = new_min

        if "max_moisture" not in updates:
            new_max = existing["max_moisture"]
        if max_moisture is not _UNSET:
            new_max = _validate_percentage(max_moisture, "max_moisture", allow_none=True)
            updates["max_moisture"] = new_max

        if new_min is not None and new_max is not None and new_max < new_min:
            raise ValueError("max_moisture must be greater than or equal to min_moisture.")

        for label_key, label_val in (
            ("zone_name", zone_name),
            ("sensor_label", sensor_label),
            ("valve_label", valve_label),
        ):
            if label_val is not _UNSET:
                cleaned = str(label_val).strip()
                if not cleaned:
                    raise ValueError(f"{label_key} cannot be empty.")
                updates[label_key] = cleaned

        if enabled is not _UNSET:
            updates["enabled"] = _validate_bool_int(enabled, "enabled")

        if not updates:
            raise ValueError("No zone fields provided to update.")

        updates["updated_at"] = _utc_now_iso()
        assignments = ", ".join(f"{col} = ?" for col in updates)
        params = list(updates.values()) + [zone_number]

        with conn:
            conn.execute(f"UPDATE zones SET {assignments} WHERE zone_number = ?", params)

        return get_zone_by_number(zone_number, db_path=db_path)
    finally:
        conn.close()


def get_simulation_state(db_path: str | None = None) -> dict[str, Any]:
    """Return the isolated simulation_state record."""
    conn = get_db_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM simulation_state WHERE id = 1").fetchone()
        if row is None:
            raise LookupError("Simulation state record not initialized.")
        return _format_simulation_row(row)
    finally:
        conn.close()


def update_simulation_state(updates: dict[str, Any], db_path: str | None = None) -> dict[str, Any]:
    """Validate and update the isolated simulation_state record."""
    if not isinstance(updates, dict) or not updates:
        raise ValueError("Updates must be a non-empty dictionary.")

    fields_to_set: dict[str, Any] = {}
    for pct_key in ("tank_level_pct", "zone1_moisture_pct", "zone2_moisture_pct"):
        if pct_key in updates:
            fields_to_set[pct_key] = _validate_percentage(updates[pct_key], pct_key)

    for bool_key in ("rain_detected", "pump_on", "zone1_valve_open", "zone2_valve_open"):
        if bool_key in updates:
            fields_to_set[bool_key] = _validate_bool_int(updates[bool_key], bool_key)

    if not fields_to_set:
        raise ValueError("No valid simulation_state fields provided.")

    fields_to_set["updated_at"] = _utc_now_iso()
    assignments = ", ".join(f"{col} = ?" for col in fields_to_set)
    params = list(fields_to_set.values())

    conn = get_db_connection(db_path)
    try:
        with conn:
            cur = conn.execute(f"UPDATE simulation_state SET {assignments} WHERE id = 1", params)
            if cur.rowcount == 0:
                raise LookupError("Simulation state record not found.")
        row = conn.execute("SELECT * FROM simulation_state WHERE id = 1").fetchone()
        return _format_simulation_row(row)
    finally:
        conn.close()


def get_database_status(db_path: str | None = None) -> dict[str, Any]:
    """Return safe database health metrics without exposing filesystem paths."""
    target = _resolve_db_path(db_path)
    db_exists = os.path.isfile(target)
    if not db_exists:
        return {
            "connected": False,
            "database_exists": False,
            "crop_count": 0,
            "zone_count": 0,
            "assigned_zone_count": 0,
            "data_mode": None,
        }

    conn = get_db_connection(target)
    try:
        conn.execute("SELECT 1").fetchone()
        crop_count = conn.execute("SELECT COUNT(*) FROM crops").fetchone()[0]
        zone_count = conn.execute("SELECT COUNT(*) FROM zones").fetchone()[0]
        assigned_zone_count = conn.execute(
            "SELECT COUNT(*) FROM zones WHERE crop_id IS NOT NULL"
        ).fetchone()[0]
        settings_row = conn.execute("SELECT data_mode FROM system_settings WHERE id = 1").fetchone()
        data_mode = settings_row["data_mode"] if settings_row else None

        return {
            "connected": True,
            "database_exists": True,
            "crop_count": int(crop_count),
            "zone_count": int(zone_count),
            "assigned_zone_count": int(assigned_zone_count),
            "data_mode": data_mode,
        }
    finally:
        conn.close()


def resolve_range_start(range_name: str, *, now: datetime | None = None) -> datetime | None:
    """Return UTC start datetime for 'today', '7d', '30d', or None for 'all'."""
    cleaned = (range_name or "all").strip().lower()
    current = now or datetime.now(timezone.utc)
    if cleaned == "today":
        return current.replace(hour=0, minute=0, second=0, microsecond=0)
    if cleaned == "7d":
        return current - timedelta(days=7)
    if cleaned == "30d":
        return current - timedelta(days=30)
    if cleaned == "all":
        return None
    raise ValueError("range must be one of: today, 7d, 30d, all.")


def query_irrigation_events(
    *,
    data_mode: str = "all",
    zone_number: int | None = None,
    crop_name: str | None = None,
    irrigation_mode: str | None = None,
    range_name: str = "all",
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    """Query irrigation_events filtered by data_mode ('simulation', 'live', or 'all') and optional filters."""
    cleaned_data_mode = (data_mode or "all").strip().lower()
    if cleaned_data_mode not in ("simulation", "live", "all"):
        raise ValueError("data_mode must be one of: simulation, live, all.")
    if zone_number is not None and zone_number not in (1, 2):
        raise ValueError("zone_number must be 1 or 2.")
    if irrigation_mode is not None and irrigation_mode.strip().lower() not in ("automatic", "manual"):
        raise ValueError("irrigation_mode must be 'automatic' or 'manual'.")
    cutoff = resolve_range_start(range_name)

    sql = """
        SELECT e.*, z.zone_number, z.zone_name
        FROM irrigation_events e
        JOIN zones z ON e.zone_id = z.id
        WHERE 1 = 1
    """
    params: list[Any] = []

    if cleaned_data_mode != "all":
        sql += " AND e.data_mode = ?"
        params.append(cleaned_data_mode)

    if zone_number is not None:
        sql += " AND z.zone_number = ?"
        params.append(zone_number)

    if crop_name:
        sql += " AND LOWER(e.crop_name) = LOWER(?)"
        params.append(crop_name.strip())

    if irrigation_mode:
        sql += " AND LOWER(e.irrigation_mode) = LOWER(?)"
        params.append(irrigation_mode.strip())

    sql += " ORDER BY e.start_time DESC, e.id DESC"

    conn = get_db_connection(db_path)
    try:
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    results: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        if cutoff is not None:
            dt = _parse_iso_datetime(item.get("start_time"))
            if dt is None or dt < cutoff:
                continue
        results.append(item)
    return results


def get_irrigation_history(
    *,
    data_mode: str = "active",
    zone_number: int | None = None,
    crop_name: str | None = None,
    irrigation_mode: str | None = None,
    range_name: str = "all",
    page: int = 1,
    per_page: int = 10,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Return paginated irrigation_events and metadata respecting active or explicit data_mode."""
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise ValueError("page must be an integer >= 1.")
    if isinstance(per_page, bool) or not isinstance(per_page, int) or per_page < 1 or per_page > 100:
        raise ValueError("per_page must be an integer between 1 and 100.")

    mode_filter = (data_mode or "active").strip().lower()
    if mode_filter == "active":
        resolved_data_mode = get_system_settings(db_path=db_path)["data_mode"]
    elif mode_filter in ("simulation", "live", "all"):
        resolved_data_mode = mode_filter
    else:
        raise ValueError("data_mode must be one of: active, all, simulation, live.")

    all_events = query_irrigation_events(
        data_mode=resolved_data_mode,
        zone_number=zone_number,
        crop_name=crop_name,
        irrigation_mode=irrigation_mode,
        range_name=range_name,
        db_path=db_path,
    )

    total_records = len(all_events)
    total_pages = (total_records + per_page - 1) // per_page if total_records > 0 else 0
    start_idx = (page - 1) * per_page
    paged_events = all_events[start_idx : start_idx + per_page]

    return {
        "data_mode_filter": resolved_data_mode,
        "pagination": {
            "total_records": total_records,
            "current_page": page,
            "per_page": per_page,
            "total_pages": total_pages,
            "has_next": page < total_pages,
            "has_previous": page > 1 and total_pages > 0,
        },
        "events": paged_events,
    }


def query_telemetry_readings(
    *,
    data_mode: str = "all",
    range_name: str = "all",
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    """Query telemetry_readings filtered by data_mode ('simulation', 'live', or 'all') and date range."""
    cleaned_data_mode = (data_mode or "all").strip().lower()
    if cleaned_data_mode not in ("simulation", "live", "all"):
        raise ValueError("data_mode must be one of: simulation, live, all.")
    cutoff = resolve_range_start(range_name)

    conn = get_db_connection(db_path)
    try:
        if cleaned_data_mode == "all":
            rows = conn.execute(
                "SELECT * FROM telemetry_readings ORDER BY timestamp ASC, id ASC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM telemetry_readings WHERE data_mode = ? ORDER BY timestamp ASC, id ASC",
                (cleaned_data_mode,),
            ).fetchall()
    finally:
        conn.close()

    results: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["esp32_connected"] = (
            bool(item["esp32_connected"]) if item["esp32_connected"] is not None else None
        )
        item["rain_detected"] = (
            bool(item["rain_detected"]) if item["rain_detected"] is not None else None
        )
        if cutoff is not None:
            dt = _parse_iso_datetime(item.get("timestamp"))
            if dt is None or dt < cutoff:
                continue
        results.append(item)
    return results
