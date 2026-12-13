"""AGROPULSE REST API Blueprints."""

from .analytics_routes import analytics_bp
from .crop_routes import crop_bp
from .irrigation_routes import irrigation_bp
from .report_routes import report_bp
from .settings_routes import settings_bp
from .water_routes import water_bp
from .zone_routes import zone_bp

__all__ = [
    "analytics_bp",
    "crop_bp",
    "irrigation_bp",
    "report_bp",
    "settings_bp",
    "water_bp",
    "zone_bp",
]
