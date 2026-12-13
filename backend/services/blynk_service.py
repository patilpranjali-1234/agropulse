"""Read-only Blynk Device HTTPS API client for AGROPULSE."""

from __future__ import annotations

import logging
import os
import re
from typing import Any
from urllib.parse import urlencode, urlparse

import requests

logger = logging.getLogger(__name__)

_PLACEHOLDER_TOKENS = {"", "YOUR_DEVICE_AUTH_TOKEN"}
_PLACEHOLDER_SERVERS = {"", "https://YOUR_BLYNK_REGION_SERVER", "YOUR_BLYNK_REGION_SERVER"}
_PIN_PATTERN = re.compile(r"^V\d+$", re.IGNORECASE)

# Logical signal -> (env_var_name, default_pin)
LOGICAL_PIN_ENV_SPEC: dict[str, tuple[str, str | None]] = {
    "zone1_soil_moisture": ("BLYNK_PIN_ZONE1_SOIL_MOISTURE", "V0"),
    "pump_command": ("BLYNK_PIN_PUMP_COMMAND", "V1"),
    "tank_level": ("BLYNK_PIN_TANK_LEVEL", "V2"),
    "rain_detection": ("BLYNK_PIN_RAIN_DETECTION", "V3"),
    "irrigation_mode": ("BLYNK_PIN_IRRIGATION_MODE", "V4"),
    "pump_status": ("BLYNK_PIN_PUMP_STATUS", "V5"),
    "zone1_valve_status": ("BLYNK_PIN_ZONE1_VALVE_STATUS", None),
    "zone2_soil_moisture": ("BLYNK_PIN_ZONE2_SOIL_MOISTURE", None),
    "zone2_valve_status": ("BLYNK_PIN_ZONE2_VALVE_STATUS", None),
    "zone1_irrigation_status": ("BLYNK_PIN_ZONE1_IRRIGATION_STATUS", None),
    "zone2_irrigation_status": ("BLYNK_PIN_ZONE2_IRRIGATION_STATUS", None),
}


class BlynkServiceError(Exception):
    """Base exception for Blynk service errors (safe to expose in API responses)."""

    def __init__(self, message: str, status_code: int = 502, code: str = "blynk_error") -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class BlynkConfigError(BlynkServiceError):
    """Raised when required Blynk environment configuration is missing or invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=503, code="config_error")


class BlynkAuthError(BlynkServiceError):
    """Raised when Blynk rejects the device authentication token."""

    def __init__(self, message: str = "Blynk authentication failed. Check BLYNK_AUTH_TOKEN.") -> None:
        super().__init__(message, status_code=401, code="auth_error")


class BlynkTimeoutError(BlynkServiceError):
    """Raised when a request to the Blynk server times out."""

    def __init__(self, message: str = "Request to Blynk server timed out.") -> None:
        super().__init__(message, status_code=504, code="timeout")


class BlynkServerUnavailableError(BlynkServiceError):
    """Raised when the Blynk server cannot be reached or returns a 5xx error."""

    def __init__(self, message: str = "Blynk server is currently unavailable.") -> None:
        super().__init__(message, status_code=503, code="server_unavailable")


class BlynkAPIError(BlynkServiceError):
    """Raised when the Blynk API returns an unexpected response."""

    def __init__(self, message: str = "Unexpected response received from Blynk API.") -> None:
        super().__init__(message, status_code=502, code="invalid_response")


class BlynkService:
    """Read-only service for querying ESP32 status and datastreams via Blynk HTTPS API."""

    def __init__(
        self,
        template_id: str | None = None,
        device_name: str | None = None,
        auth_token: str | None = None,
        server_url: str | None = None,
        timeout: float | None = None,
        pin_mappings: dict[str, str | None] | None = None,
    ) -> None:
        self.template_id = (
            template_id if template_id is not None else os.getenv("BLYNK_TEMPLATE_ID", "TMPL31jG9mpGJ")
        ).strip()
        self.device_name = (
            device_name if device_name is not None else os.getenv("BLYNK_DEVICE_NAME", "AGROPULSE_ESP32_01")
        ).strip()
        self._auth_token = (
            auth_token if auth_token is not None else os.getenv("BLYNK_AUTH_TOKEN", "")
        ).strip()
        raw_server_url = (
            server_url if server_url is not None else os.getenv("BLYNK_SERVER_URL", "")
        ).strip().rstrip("/")
        self.server_url = raw_server_url

        if timeout is not None:
            self.timeout = float(timeout)
        else:
            self.timeout = self._parse_timeout(os.getenv("BLYNK_TIMEOUT_SECONDS", "5"))

        self._pin_config_errors: list[str] = []
        self.pin_mappings: dict[str, str | None] = self._load_pin_mappings(pin_mappings)

        self.config_error = self._validate_configuration()
        self.is_configured = self.config_error is None
        if not self.is_configured:
            logger.warning("BlynkService initialized without complete configuration: %s", self.config_error)

    @staticmethod
    def _parse_timeout(raw_value: str) -> float:
        try:
            parsed = float(raw_value)
            return parsed if parsed > 0 else 5.0
        except (TypeError, ValueError):
            return 5.0

    def _load_pin_mappings(self, overrides: dict[str, str | None] | None) -> dict[str, str | None]:
        mappings: dict[str, str | None] = {}
        for signal, (env_var, default_pin) in LOGICAL_PIN_ENV_SPEC.items():
            if overrides is not None and signal in overrides:
                raw_pin = overrides[signal]
            else:
                env_val = os.getenv(env_var)
                raw_pin = default_pin if env_val is None else env_val

            mappings[signal] = self._normalize_pin(signal, raw_pin)
        return mappings

    def _normalize_pin(self, signal: str, raw_pin: str | None) -> str | None:
        if raw_pin is None:
            return None
        cleaned = str(raw_pin).strip()
        if not cleaned:
            return None
        if not _PIN_PATTERN.match(cleaned):
            self._pin_config_errors.append(f"Invalid Virtual Pin '{cleaned}' configured for '{signal}'.")
            return None
        return cleaned.upper()

    def _validate_configuration(self) -> str | None:
        missing: list[str] = []
        if self._auth_token in _PLACEHOLDER_TOKENS:
            missing.append("BLYNK_AUTH_TOKEN")
        if self.server_url in _PLACEHOLDER_SERVERS:
            missing.append("BLYNK_SERVER_URL")

        if missing:
            return f"Missing or placeholder Blynk configuration: {', '.join(missing)}."

        parsed = urlparse(self.server_url)
        if parsed.scheme.lower() != "https" or not parsed.netloc:
            return "Invalid BLYNK_SERVER_URL: must be a valid HTTPS URL (e.g., https://blynk.cloud)."

        if self._pin_config_errors:
            return " ".join(self._pin_config_errors)

        return None

    def ensure_configured(self) -> None:
        """Raise BlynkConfigError if the service is not configured."""
        if not self.is_configured:
            raise BlynkConfigError(self.config_error or "Blynk IoT service is not configured.")

    def _build_url(self, endpoint: str, pin: str | None = None) -> str:
        query = urlencode({"token": self._auth_token})
        if pin is not None:
            if not _PIN_PATTERN.match(pin):
                raise ValueError(f"Unsupported virtual pin format: {pin}")
            query = f"{query}&{pin.upper()}"
        return f"{self.server_url}{endpoint}?{query}"

    def _get_json_or_text(self, endpoint: str, pin: str | None = None) -> tuple[int, Any]:
        """Perform a read-only HTTPS GET request without leaking tokens in logs or exceptions."""
        self.ensure_configured()
        url = self._build_url(endpoint, pin=pin)

        try:
            response = requests.get(url, timeout=self.timeout)
        except requests.exceptions.Timeout as exc:
            logger.warning("Blynk API timeout on %s", endpoint)
            raise BlynkTimeoutError() from exc
        except requests.exceptions.RequestException as exc:
            logger.warning("Blynk API connection error on %s", endpoint)
            raise BlynkServerUnavailableError("Unable to reach the configured Blynk server.") from exc

        status = response.status_code
        body_text = (response.text or "").strip()

        parsed_body: Any = None
        if body_text:
            try:
                parsed_body = response.json()
            except ValueError:
                parsed_body = body_text

        if status in (401, 403):
            raise BlynkAuthError()

        if status == 400:
            err_msg = self._extract_error_message(parsed_body, body_text).lower()
            if "token" in err_msg:
                raise BlynkAuthError()
            if "pin" in err_msg or "datastream" in err_msg or "not found" in err_msg or "doesn't exist" in err_msg:
                return status, None
            raise BlynkAPIError("Blynk API rejected the request.")

        if status >= 500:
            raise BlynkServerUnavailableError(f"Blynk server returned HTTP {status}.")

        if status != 200:
            raise BlynkAPIError(f"Unexpected HTTP {status} status from Blynk API.")

        return status, parsed_body

    @staticmethod
    def _extract_error_message(parsed_body: Any, fallback_text: str) -> str:
        if isinstance(parsed_body, dict):
            error_obj = parsed_body.get("error")
            if isinstance(error_obj, dict) and error_obj.get("message"):
                return str(error_obj["message"])
            if parsed_body.get("message"):
                return str(parsed_body["message"])
        return fallback_text

    def is_hardware_connected(self) -> bool:
        """Check whether the ESP32 device is currently connected to Blynk Cloud."""
        _, data = self._get_json_or_text("/external/api/isHardwareConnected")

        if isinstance(data, bool):
            return data
        if isinstance(data, str):
            lowered = data.strip().lower()
            if lowered == "true":
                return True
            if lowered == "false":
                return False

        raise BlynkAPIError("Unexpected hardware connection response from Blynk API.")

    def read_virtual_pin(self, pin: str) -> Any:
        """Read a single Virtual Pin value via GET; returns None if missing/empty."""
        if not pin or not _PIN_PATTERN.match(pin):
            raise ValueError(f"Unsupported virtual pin: {pin}")
        normalized_pin = pin.upper()

        status, data = self._get_json_or_text("/external/api/get", pin=normalized_pin)
        if status == 400 or data is None or data == "":
            return None

        if isinstance(data, list):
            if not data:
                return None
            data = data[0]

        if isinstance(data, dict):
            raise BlynkAPIError(f"Unexpected object payload received for datastream {normalized_pin}.")
        if isinstance(data, str) and data.lstrip().startswith("<"):
            raise BlynkAPIError(f"Unexpected non-JSON response received for datastream {normalized_pin}.")

        return data

    def read_logical_signals(self) -> dict[str, Any]:
        """Read ESP32 connectivity and only currently mapped logical signals."""
        connected = self.is_hardware_connected()

        # Deduplicate physical pin reads while skipping unmapped (None) signals.
        raw_by_pin: dict[str, Any] = {}
        for pin in self.pin_mappings.values():
            if pin is not None and pin not in raw_by_pin:
                raw_by_pin[pin] = self.read_virtual_pin(pin)

        def get_raw(signal: str) -> Any:
            pin = self.pin_mappings.get(signal)
            if pin is None:
                return None
            return raw_by_pin.get(pin)

        signals = {
            "zone1_soil_moisture": self._parse_percentage(get_raw("zone1_soil_moisture")),
            "pump_command": self._parse_on_off(get_raw("pump_command")),
            "tank_level": self._parse_percentage(get_raw("tank_level")),
            "rain_detection": self._parse_rain(get_raw("rain_detection")),
            "rain_detected": self._parse_rain_bool(get_raw("rain_detection")),
            "irrigation_mode": self._parse_mode(get_raw("irrigation_mode")),
            "pump_status": self._parse_on_off(get_raw("pump_status")),
            "zone1_valve_status": self._parse_valve_status(get_raw("zone1_valve_status")),
            "zone2_soil_moisture": self._parse_percentage(get_raw("zone2_soil_moisture")),
            "zone2_valve_status": self._parse_valve_status(get_raw("zone2_valve_status")),
            "zone1_irrigation_status": self._parse_irrigation_status(get_raw("zone1_irrigation_status")),
            "zone2_irrigation_status": self._parse_irrigation_status(get_raw("zone2_irrigation_status")),
        }

        return {
            "device_name": self.device_name,
            "template_id": self.template_id,
            "connected": connected,
            "pin_mappings": dict(self.pin_mappings),
            "signals": signals,
        }

    def read_all_readings(self) -> dict[str, Any]:
        """Read mapped Blynk Virtual Pins and return legacy + two-zone structured JSON."""
        result = self.read_logical_signals()
        signals = result["signals"]

        readings = {
            # Legacy single-zone keys preserved for backward compatibility
            "soil_moisture": signals["zone1_soil_moisture"],
            "pump_command": signals["pump_command"],
            "water_tank_level": signals["tank_level"],
            "rain_detection": signals["rain_detection"],
            "irrigation_mode": signals["irrigation_mode"],
            "pump_status": signals["pump_status"],
            # Explicit two-zone logical keys
            "zone1_soil_moisture": signals["zone1_soil_moisture"],
            "zone1_valve_status": signals["zone1_valve_status"],
            "zone1_irrigation_status": signals["zone1_irrigation_status"],
            "zone2_soil_moisture": signals["zone2_soil_moisture"],
            "zone2_valve_status": signals["zone2_valve_status"],
            "zone2_irrigation_status": signals["zone2_irrigation_status"],
        }

        return {
            "success": True,
            "device_name": result["device_name"],
            "connected": result["connected"],
            "readings": readings,
            "pin_mappings": result["pin_mappings"],
        }

    @staticmethod
    def _to_int(value: Any) -> int | None:
        if value is None:
            return None
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, (int, float)):
            return int(round(value))
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return None
            try:
                return int(round(float(stripped)))
            except ValueError:
                return None
        return None

    @classmethod
    def _parse_percentage(cls, value: Any) -> int | None:
        if isinstance(value, bool):
            return None
        num = cls._to_int(value)
        if num is None or num < 0 or num > 100:
            return None
        return num

    @classmethod
    def _parse_binary(cls, value: Any) -> int | None:
        num = cls._to_int(value)
        if num in (0, 1):
            return num
        return None

    @classmethod
    def _parse_on_off(cls, value: Any) -> str | None:
        binary = cls._parse_binary(value)
        if binary is None:
            return None
        return "ON" if binary == 1 else "OFF"

    @classmethod
    def _parse_rain(cls, value: Any) -> str | None:
        binary = cls._parse_binary(value)
        if binary is None:
            return None
        return "Rain" if binary == 1 else "No Rain"

    @classmethod
    def _parse_rain_bool(cls, value: Any) -> bool | None:
        binary = cls._parse_binary(value)
        if binary is None:
            return None
        return binary == 1

    @classmethod
    def _parse_mode(cls, value: Any) -> str | None:
        binary = cls._parse_binary(value)
        if binary is None:
            return None
        return "Manual" if binary == 1 else "Automatic"

    @classmethod
    def _parse_valve_status(cls, value: Any) -> str | None:
        if value is None:
            return None
        binary = cls._parse_binary(value)
        if binary is not None:
            return "OPEN" if binary == 1 else "CLOSED"
        if isinstance(value, str):
            cleaned = value.strip().upper()
            if cleaned in ("OPEN", "CLOSED"):
                return cleaned
        return None

    @classmethod
    def _parse_irrigation_status(cls, value: Any) -> str | None:
        if value is None:
            return None
        binary = cls._parse_binary(value)
        if binary is not None:
            return "irrigating" if binary == 1 else "idle"
        if isinstance(value, str):
            cleaned = value.strip().lower()
            if cleaned:
                return cleaned
        return None
