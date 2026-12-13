# AGROPULSE – Smart Two-Zone Irrigation & Water Management System

AGROPULSE is an IoT-oriented two-zone crop-specific irrigation and water management web application built with **Python Flask**, **SQLite**, **Tailwind CSS**, **Chart.js**, and read-only **Blynk IoT** HTTPS telemetry integration for **ESP32**.

---

## Architecture & Hardware Scope

### Planned Hardware Components
- **Microcontroller**: 1 ESP32 development board (`AGROPULSE_ESP32_01`)
- **Soil Sensors**: 2 capacitive soil moisture sensors (Zone 1 & Zone 2)
- **Actuators**: 1 shared DC water pump and 2 electrically controlled irrigation valves (Zone 1 & Zone 2)
- **Relay Channels**: 2 relay channels currently planned *(Note: two relay channels are not assumed to be sufficient for independent hardware control of the shared pump and both valves; relay topology and final ESP32 GPIO wiring are managed separately by the hardware team.)*
- **Reservoir & Weather**: 1 shared water tank, 1 water level sensor, and 1 rain detection sensor
- **Flow Sensor**: Not installed — all water usage figures are clearly labelled as **estimated** from recorded session data rather than flow-meter measurements

### Simulation Mode vs Live Mode Isolation
AGROPULSE supports two strictly separated data modes controlled via SQLite (`system_settings.data_mode`):
- **Simulation Mode** (`data_mode = "simulation"`): Uses `SimulationTelemetryProvider` backed by the `simulation_state` SQLite table. Users can adjust simulated tank level, rain status, shared pump state, Zone 1/Zone 2 soil moisture, and Zone 1/Zone 2 valve states via `/irrigation`.
- **Live Mode** (`data_mode = "live"`): Uses `BlynkTelemetryProvider` (read-only HTTPS `GET` calls to Blynk Cloud). If Blynk or the ESP32 is unavailable, or optional Zone 2 / valve Virtual Pins remain unassigned, affected metrics explicitly report `Unavailable` / `Not configured` and **never** fall back to simulated readings or zero-fill missing data.

---

## Project Structure

```text
agropulse/
├── .gitignore
├── README.md
├── frontend/
│   ├── agropulse_overview_dashboard.html
│   ├── agropulse_crop_management.html
│   ├── agropulse_irrigation_control.html
│   ├── agropulse_water_management.html
│   ├── agropulse_analytics_reports.html
│   └── agropulse_settings.html
└── backend/
    ├── .env.example
    ├── .gitignore
    ├── app.py
    ├── database.py
    ├── requirements.txt
    ├── api/
    │   ├── __init__.py
    │   ├── analytics_routes.py
    │   ├── crop_routes.py
    │   ├── irrigation_routes.py
    │   ├── report_routes.py
    │   ├── settings_routes.py
    │   ├── water_routes.py
    │   └── zone_routes.py
    ├── services/
    │   ├── __init__.py
    │   ├── blynk_service.py
    │   ├── simulation_service.py
    │   └── telemetry_provider.py
    ├── static/
    │   └── js/
    │       ├── agropulse-api.js
    │       ├── analytics.js
    │       ├── crop-management.js
    │       ├── irrigation-control.js
    │       ├── overview.js
    │       ├── settings.js
    │       └── water-management.js
    └── tests/
        └── (unittest API & frontend integration suites)
```

---

## Setup & Installation

### 1. Create and Activate Virtual Environment
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Dependencies (`backend/requirements.txt`):
- `Flask>=3.0.0`
- `python-dotenv>=1.0.0`
- `requests>=2.31.0`

### 2. Configure Blynk Environment Variables
Copy `backend/.env.example` to `backend/.env` and fill in your Blynk region server and private device authentication token:

```ini
BLYNK_TEMPLATE_ID=TMPL31jG9mpGJ
BLYNK_DEVICE_NAME=AGROPULSE_ESP32_01
BLYNK_AUTH_TOKEN=YOUR_DEVICE_AUTH_TOKEN
BLYNK_SERVER_URL=https://YOUR_BLYNK_REGION_SERVER

# Default configured datastream pins (V0–V5)
BLYNK_PIN_ZONE1_SOIL_MOISTURE=V0
BLYNK_PIN_PUMP_COMMAND=V1
BLYNK_PIN_TANK_LEVEL=V2
BLYNK_PIN_RAIN_DETECTION=V3
BLYNK_PIN_IRRIGATION_MODE=V4
BLYNK_PIN_PUMP_STATUS=V5

# Optional two-zone pins (unassigned until hardware finalizes datastreams)
BLYNK_PIN_ZONE1_VALVE_STATUS=
BLYNK_PIN_ZONE2_SOIL_MOISTURE=
BLYNK_PIN_ZONE2_VALVE_STATUS=
BLYNK_PIN_ZONE1_IRRIGATION_STATUS=
BLYNK_PIN_ZONE2_IRRIGATION_STATUS=
```

> **Security Note:** Never commit `backend/.env` or expose `BLYNK_AUTH_TOKEN` in client-side JavaScript or API responses.

### 3. Run the Flask Application
SQLite (`backend/instance/agropulse.db`) initializes automatically on startup with default system settings, six seeded crop profiles (Tomato, Rice, Wheat, Maize, Potato, Cotton), two irrigation zones (Zone 1 assigned Tomato 40–60%, Zone 2 unassigned), and initial simulation state.

```powershell
cd backend
.\venv\Scripts\python.exe app.py
```

Open `http://127.0.0.1:5000/` in your browser.

---

## Application Routes & REST API Reference

### Frontend Pages
- `GET /` — Overview Dashboard
- `GET /crops` — Crop Management & Two-Zone Assignment
- `GET /irrigation` — Irrigation Control (Shared Pump, Zone 1 & Zone 2 Valves, Simulation Sandbox)
- `GET /water` — Water Management & Reservoir Analytics
- `GET /analytics` — Analytics & Reports (KPIs, Charts, History, CSV Export)
- `GET /settings` — Farm Settings, Data Mode & Read-Only Blynk Diagnostics

### REST API Endpoints
- `GET /api/health` — Backend health check
- `GET /api/db/status` — SQLite schema & record diagnostics
- `GET /api/system/state` — Unified two-zone system state from active provider (`simulation` or `live`)
- `GET /api/simulation/state`, `PUT /api/simulation/state` — Inspect/update simulated telemetry (blocked in `live` mode)
- `GET /api/blynk/status`, `GET /api/blynk/readings` — Safe read-only Blynk diagnostics
- `GET/POST /api/crops`, `GET/PUT/DELETE /api/crops/<crop_id>` — Crop profile CRUD
- `GET /api/zones`, `GET/PUT /api/zones/<zone_number>` — Two-zone crop & moisture threshold configuration
- `GET/PUT /api/system/settings` — Persistent farm and system settings
- `GET /api/irrigation/history` — Filtered & paginated irrigation event logs
- `GET /api/water/summary` — Shared reservoir capacity/availability & estimated zone/crop water consumption
- `GET /api/analytics/overview` — Historical two-zone KPIs, trends, and crop performance
- `GET /api/reports/export` — Genuine CSV export (`format=csv`, types: `soil_moisture`, `water_consumption`, `irrigation_activity`, `crop_performance`, `complete`; PDF export is not supported)

---

## Running Automated Tests
All automated tests run against isolated temporary SQLite databases and mocked Blynk HTTP calls so `backend/instance/agropulse.db` and `backend/.env` remain untouched:

```powershell
backend\venv\Scripts\python.exe -m unittest discover -s backend/tests -v
```
