"""Standalone endpoint extraction from existing tracking CSV files.

Mirrors the fish dialog's "extract endpoints from tracking results" workflow:
give it one or more tracking CSVs (AnneliTrack schema or the fish-style
``center_x/center_y/head_x/head_y/tail_x/tail_y/frame/track_id`` schema) plus
calibration/behaviour parameters, and it writes a wide summary workbook and
(optional) per-frame kinetics — no re-tracking needed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Union

import numpy as np
import pandas as pd

from .base import EndpointContext
from .behavioral import compute_behavioral_kinetics
from .registry import compute_endpoints

_RENAME = {
    "frame": "frame_idx", "frame_number": "frame_idx", "frame_id": "frame_idx",
    "center_x": "centroid_x_px", "center_y": "centroid_y_px",
    "centroid_x": "centroid_x_px", "centroid_y": "centroid_y_px",
    "x": "centroid_x_px", "y": "centroid_y_px",
    "head_x": "head_x_px", "head_y": "head_y_px",
    "tail_x": "tail_x_px", "tail_y": "tail_y_px",
    "body_length": "body_length_px", "length_px": "body_length_px",
    "timestamp": "timestamp_s", "time_s": "timestamp_s", "time": "timestamp_s",
}


def normalize_tracking_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Map fish/AnneliTrack tracking-CSV variants onto the canonical schema."""
    out = df.copy()
    renames = {}
    for src, dst in _RENAME.items():
        if src in out.columns and (dst not in out.columns or src != dst and dst == "centroid_x_px" and "centroid_x_px" not in out.columns):
            renames[src] = dst
    out = out.rename(columns=renames)
    if "frame_idx" not in out.columns:
        out["frame_idx"] = np.arange(len(out))
    if "track_id" not in out.columns:
        out["track_id"] = 1
    if "arena_id" not in out.columns:
        out["arena_id"] = 1
    for col in ("frame_idx", "track_id", "arena_id"):
        out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0).astype(int)
    for col in ("centroid_x_px", "centroid_y_px"):
        if col not in out.columns:
            raise ValueError(f"Tracking CSV needs centroid/center x and y columns; got {list(df.columns)}")
        out[col] = pd.to_numeric(out[col], errors="coerce")
    return out.dropna(subset=["centroid_x_px", "centroid_y_px"]).reset_index(drop=True)


def _arenas_from_params(params: Dict[str, Any], df: pd.DataFrame) -> Dict[int, Dict[str, Any]]:
    """Build EndpointContext.arenas from param rects, else per-arena data extent."""
    rects = params.get("arena_rects") or params.get("arenas") or {}
    arenas: Dict[int, Dict[str, Any]] = {}
    norm: Dict[int, Any] = {}
    for k, v in (rects.items() if isinstance(rects, dict) else [(i + 1, r) for i, r in enumerate(rects)]):
        if isinstance(v, dict) and {"x", "y", "w", "h"} <= set(v):
            norm[int(k)] = {"x": float(v["x"]), "y": float(v["y"]),
                            "w": float(v["w"]), "h": float(v["h"]),
                            "cx": float(v["x"]) + float(v["w"]) / 2,
                            "cy": float(v["y"]) + float(v["h"]) / 2,
                            "r": float(v["w"]) / 2, "ry": float(v["h"]) / 2, "shape": "rect"}
        elif isinstance(v, dict) and {"cx", "cy", "r"} <= set(v):
            norm[int(k)] = v
        elif isinstance(v, (list, tuple)) and len(v) == 4:
            x, y, w, h = (float(t) for t in v)
            norm[int(k)] = {"x": x, "y": y, "w": w, "h": h, "cx": x + w / 2,
                            "cy": y + h / 2, "r": w / 2, "ry": h / 2, "shape": "rect"}
    fw, fh = float(params.get("frame_width") or 0), float(params.get("frame_height") or 0)
    for arena_id, grp in df.groupby("arena_id"):
        aid = int(arena_id)
        if aid in norm:
            arenas[aid] = norm[aid]
        elif fw > 0 and fh > 0:
            arenas[aid] = {"x": 0.0, "y": 0.0, "w": fw, "h": fh, "cx": fw / 2, "cy": fh / 2,
                           "r": fw / 2, "ry": fh / 2, "shape": "rect"}
        else:
            x1, x2 = float(grp["centroid_x_px"].min()), float(grp["centroid_x_px"].max())
            y1, y2 = float(grp["centroid_y_px"].min()), float(grp["centroid_y_px"].max())
            arenas[aid] = {"x": x1, "y": y1, "w": (x2 - x1) or 1.0, "h": (y2 - y1) or 1.0,
                           "cx": (x1 + x2) / 2, "cy": (y1 + y2) / 2,
                           "r": ((x2 - x1) or 1.0) / 2, "ry": ((y2 - y1) or 1.0) / 2,
                           "shape": "rect"}
    return arenas


def extract_endpoints_from_dataframe(df: pd.DataFrame, params: Optional[Dict[str, Any]] = None,
                                     source_name: str = "") -> Dict[str, pd.DataFrame]:
    """Normalize one tracking table and compute endpoints (+ kinetics).

    ``params`` keys follow :class:`annelitrack.config.EndpointsConfig`:
    ``pixels_per_cm``, ``fps``/``fps_override``, ``*_threshold_cm_s``,
    ``*_threshold_bl_s``, ``body_length_cm``, ``use_body_length_scaling``,
    ``export_kinetics``, ``view_type``, ``division_rule``,
    ``center_x_pct``/``center_y_pct``, ``arena_centers``, ``arena_rects``,
    ``modules`` (selected endpoint modules; default: behavioral only here —
    pass ``None`` inside the dict for all registered modules).
    """
    params = dict(params or {})
    px_per_cm = float(params.get("pixels_per_cm") or 0.0)
    if px_per_cm <= 0:
        px_per_mm = float(params.get("pixels_per_mm") or 1.0)
        px_per_cm = px_per_mm * 10.0
    fps = float(params.get("fps_override") or params.get("fps") or 30.0)
    norm = normalize_tracking_columns(df)
    if "timestamp_s" not in norm.columns:
        norm["timestamp_s"] = norm["frame_idx"] / max(1.0, fps)
    else:
        norm["timestamp_s"] = pd.to_numeric(norm["timestamp_s"], errors="coerce")
        norm["timestamp_s"] = norm["timestamp_s"].fillna(norm["frame_idx"] / max(1.0, fps))
    ctx_params = dict(params)
    ctx_params["pixels_per_cm"] = px_per_cm
    ctx_params["fps_override"] = fps
    ctx = EndpointContext(
        timeseries_df=norm, summary_df=pd.DataFrame(),
        pixels_per_mm=px_per_cm / 10.0, fps=fps,
        frame_width=int(params.get("frame_width") or 0),
        frame_height=int(params.get("frame_height") or 0),
        arenas=_arenas_from_params(params, norm), params=ctx_params,
        video_path=source_name,
    )
    modules = params.get("modules")
    enabled = list(modules) if modules else ["behavioral"]
    endpoints_df = compute_endpoints(ctx, enabled=enabled)
    kinetics_df = pd.DataFrame()
    if bool(params.get("export_kinetics", True)):
        kinetics_df = compute_behavioral_kinetics(norm, px_per_cm, fps, ctx_params)
    return {"endpoints": endpoints_df, "kinetics": kinetics_df, "normalized": norm}


def run_endpoints_extraction(csv_paths: Iterable[Union[str, Path]], output_dir: Union[str, Path],
                             params: Optional[Dict[str, Any]] = None,
                             progress_cb: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """Run extraction over tracking CSV(s); write summary CSV/XLSX (+kinetics).

    Returns a dict with ``output_dir``, ``summary_csv``, ``summary_xlsx``
    (may be None if openpyxl is unavailable), ``kinetics_csv`` (may be None),
    ``endpoints_df`` and ``summary_df`` (wide per-track table).
    """
    def log(msg: str) -> None:
        if progress_cb is not None:
            progress_cb(msg)

    paths = [Path(p) for p in csv_paths]
    if not paths:
        raise ValueError("No tracking CSV files given.")
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    params = dict(params or {})

    long_frames: List[pd.DataFrame] = []
    kinetics_frames: List[pd.DataFrame] = []
    for path in paths:
        log(f"Loading tracks: {path.name} …")
        try:
            raw = pd.read_csv(path)
        except Exception as exc:
            raise ValueError(f"Could not read tracking CSV {path}: {exc}") from exc
        result = extract_endpoints_from_dataframe(raw, params, source_name=str(path))
        ep = result["endpoints"]
        if not ep.empty:
            ep = ep.copy()
            ep.insert(0, "source_file", path.name)
            long_frames.append(ep)
        kin = result["kinetics"]
        if not kin.empty:
            kin = kin.copy()
            kin.insert(0, "source_file", path.name)
            kinetics_frames.append(kin)
        log(f"  {path.name}: {len(result['normalized'])} frames → {len(ep)} endpoint rows")

    endpoints_df = (pd.concat(long_frames, ignore_index=True) if long_frames
                    else pd.DataFrame(columns=["source_file", "endpoint", "module", "arena_id",
                                               "track_id", "value", "unit", "n_frames", "details"]))
    summary_df = pd.DataFrame()
    if not endpoints_df.empty:
        summary_df = endpoints_df.pivot_table(
            index=["source_file", "arena_id", "track_id"],
            columns="endpoint", values="value", aggfunc="first").reset_index()
        summary_df.columns = [str(c) for c in summary_df.columns]

    summary_csv = out / "endpoints_summary.csv"
    summary_df.to_csv(summary_csv, index=False)
    long_csv = out / "endpoints_long.csv"
    endpoints_df.to_csv(long_csv, index=False)
    log(f"Wrote {summary_csv.name} ({len(summary_df)} track(s))")

    xlsx_path: Optional[Path] = None
    try:
        xlsx_path = out / "endpoints_summary.xlsx"
        with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
            (summary_df if not summary_df.empty else pd.DataFrame([{"status": "no_endpoints"}])
             ).to_excel(writer, sheet_name="Summary_by_track", index=False)
            (endpoints_df if not endpoints_df.empty else pd.DataFrame([{"status": "no_endpoints"}])
             ).to_excel(writer, sheet_name="Endpoints_long", index=False)
    except Exception as exc:  # openpyxl missing etc. — CSVs are the contract
        log(f"Excel workbook skipped ({exc}); CSV outputs are complete.")
        xlsx_path = None

    kinetics_csv: Optional[Path] = None
    if kinetics_frames:
        kinetics_csv = out / "endpoints_kinetics.csv"
        pd.concat(kinetics_frames, ignore_index=True).to_csv(kinetics_csv, index=False)
        log(f"Wrote {kinetics_csv.name}")

    return {
        "output_dir": str(out),
        "summary_csv": str(summary_csv),
        "long_csv": str(long_csv),
        "summary_xlsx": str(xlsx_path) if xlsx_path else None,
        "kinetics_csv": str(kinetics_csv) if kinetics_csv else None,
        "endpoints_df": endpoints_df,
        "summary_df": summary_df,
    }
