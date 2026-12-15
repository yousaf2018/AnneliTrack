"""Endpoints extraction: pluggable analysis modules over tracking results.

After tracking, AnneliTrack derives *endpoints* (study read-outs) from the
frame-by-frame tracking table: locomotion totals, posture/spine descriptors,
zone occupancy, activity time-courses, and so on. Each endpoint family is a
small module subclassing :class:`EndpointModule` and registering itself;
the pipeline runs every enabled module and writes one tidy table
(``endpoints.csv`` + an ``Endpoints`` Excel sheet).

Adding a new endpoint module takes ~20 lines — see ``locomotion.py`` for
the pattern and the README "Adding an endpoints module" section.
"""

from .base import EndpointContext, EndpointModule, EndpointRow, ENDPOINT_COLUMNS
from .registry import (
    available_endpoints,
    compute_endpoints,
    get_endpoint,
    register_endpoint,
)

# Import built-ins so they self-register.
from . import activity, behavioral, locomotion, occupancy, posture  # noqa: E402,F401
from .calibration import ArenaConfig, calculate_pixel_cm_ratio  # noqa: E402
from .runner import (  # noqa: E402
    extract_endpoints_from_dataframe,
    normalize_tracking_columns,
    run_endpoints_extraction,
)

__all__ = [
    "EndpointContext",
    "EndpointModule",
    "EndpointRow",
    "ENDPOINT_COLUMNS",
    "available_endpoints",
    "compute_endpoints",
    "get_endpoint",
    "register_endpoint",
    "ArenaConfig",
    "calculate_pixel_cm_ratio",
    "extract_endpoints_from_dataframe",
    "normalize_tracking_columns",
    "run_endpoints_extraction",
]
