"""Endpoint module registry: discovery + execution."""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Type

import pandas as pd

from .base import ENDPOINT_COLUMNS, EndpointContext, EndpointModule

_REGISTRY: Dict[str, Type[EndpointModule]] = {}


def register_endpoint(cls: Type[EndpointModule]) -> Type[EndpointModule]:
    """Decorator: register an endpoint module class under its ``name``."""
    if not getattr(cls, "name", None) or cls.name == "base":
        raise ValueError(f"Endpoint module {cls.__name__} must set a unique 'name'.")
    _REGISTRY[cls.name] = cls
    return cls


def available_endpoints() -> Dict[str, str]:
    """Map of registered endpoint name -> description."""
    return {name: cls.description for name, cls in sorted(_REGISTRY.items())}


def get_endpoint(name: str) -> Optional[Type[EndpointModule]]:
    return _REGISTRY.get(name)


def compute_endpoints(ctx: EndpointContext, enabled: Optional[Iterable[str]] = None) -> pd.DataFrame:
    """Run enabled (default: all applicable) endpoint modules over `ctx`.

    Modules whose required tracking columns are absent (e.g. posture needs
    spine columns, produced only by the well-engine path) are skipped
    silently, so the same endpoint set works for legacy centroid tracks.
    """
    names = list(enabled) if enabled else sorted(_REGISTRY)
    rows: list[dict] = []
    for name in names:
        cls = _REGISTRY.get(name)
        if cls is None:
            continue
        module = cls()
        if not module.is_applicable(ctx):
            continue
        for row in module.compute(ctx):
            rows.append(row.to_dict(module=name))
    return pd.DataFrame(rows, columns=ENDPOINT_COLUMNS)
