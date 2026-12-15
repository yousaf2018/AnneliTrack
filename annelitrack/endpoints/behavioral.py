"""Behavioral-state endpoints adapted from the fish reference dialog.

The fish ``EndpointsEngine`` classified every frame by centre-point speed
(cm/s and body-lengths/s): freezing below a low threshold, swimming between,
rapid above a high threshold, plus mean speed, mean distance from the arena
centre (thigmotaxis), turning-angle entropy and a fractal dimension of the
step series. For annelids (top-view earthworm / *Nereis* assays) the same
maths is kept but renamed defensibly:

* freezing  -> **immobility** (speed below the immobility threshold)
* swimming  -> **moving**
* rapid     -> **rapid movement**
* lateral Top/Bottom % (a side-view fish concept) -> generic **Zone A / Zone B**
  occupancy split by the configured division rule, which suits top-view
  choice assays; the view type is recorded in the row details/config.

Determinism rules (deliberate departures from the fish engine): the fractal
dimension never fabricates a random fallback value — it is omitted when the
track is too short or degenerate; turning entropy is omitted with fewer
than two valid turns. Speeds at/above the outlier ceiling (default
50 cm/s, i.e. tracking glitches, not worm locomotion) are excluded from
behavioral statistics and marked NaN in the kinetics export.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterator, Optional, Tuple

import numpy as np
import pandas as pd

from .base import EndpointContext, EndpointModule, EndpointRow
from .registry import register_endpoint

_X_COLS = ("centroid_x_px", "center_x", "centroid_x", "x_px", "x")
_Y_COLS = ("centroid_y_px", "center_y", "centroid_y", "y_px", "y")
_FRAME_COLS = ("frame_idx", "frame", "frame_number", "frame_id")
_TIME_COLS = ("timestamp_s", "timestamp", "t_s", "time_s", "time")
_BODY_COLS = ("body_length_px", "body_length", "length_px")


def _first_col(df: pd.DataFrame, candidates) -> Optional[str]:
    for c in candidates:
        if c in df.columns:
            return c
    return None


def _col(df: pd.DataFrame, candidates) -> np.ndarray:
    c = _first_col(df, candidates)
    if c is None:
        raise KeyError(f"none of {candidates} in tracking table")
    return pd.to_numeric(df[c], errors="coerce").to_numpy(dtype=float)


def resolve_px_per_cm(params: Dict[str, Any], pixels_per_mm: float) -> float:
    """pixels_per_cm param wins; otherwise derive from pixels/mm (x10)."""
    px_cm = float(params.get("pixels_per_cm") or 0.0)
    if px_cm > 0:
        return px_cm
    return max(1e-9, float(pixels_per_mm)) * 10.0


def resolve_fps(ctx: EndpointContext) -> float:
    override = float(ctx.params.get("fps_override") or 0.0)
    if override > 0:
        return override
    return max(1.0, float(ctx.fps or 30.0))


def _group_arrays(grp: pd.DataFrame, fps: float) -> Dict[str, Any]:
    x = _col(grp, _X_COLS)
    y = _col(grp, _Y_COLS)
    frame_col = _first_col(grp, _FRAME_COLS)
    frame = (pd.to_numeric(grp[frame_col], errors="coerce").to_numpy(dtype=float)
             if frame_col else np.arange(len(grp), dtype=float))
    frame = np.where(np.isfinite(frame), frame, np.arange(len(grp), dtype=float))
    t_col = _first_col(grp, _TIME_COLS)
    if t_col:
        t = pd.to_numeric(grp[t_col], errors="coerce").to_numpy(dtype=float).copy()
        bad = ~np.isfinite(t)
        t[bad] = frame[bad] / max(1.0, fps)
    else:
        t = frame / max(1.0, fps)
    body_col = _first_col(grp, _BODY_COLS)
    body_px = (pd.to_numeric(grp[body_col], errors="coerce").to_numpy(dtype=float)
               if body_col else None)
    return {"x": x, "y": y, "frame": frame, "t": t, "body_px": body_px}


def _speeds_cm(arr: Dict[str, Any], px_per_cm: float, fps: float) -> np.ndarray:
    """Per-frame speed (cm/s); first frame NaN (no step yet)."""
    x, y, t, frame = arr["x"], arr["y"], arr["t"], arr["frame"]
    speed = np.full(len(x), np.nan)
    if len(x) < 2:
        return speed
    steps_px = np.hypot(np.diff(x), np.diff(y))
    dt = np.diff(t)
    bad_dt = ~np.isfinite(dt) | (dt <= 1e-9)
    if np.any(bad_dt):
        dframe = np.diff(frame)
        dt = np.where(bad_dt, np.where(dframe > 0, dframe, 1.0) / max(1.0, fps), dt)
    speed[1:] = steps_px / max(1e-9, px_per_cm) / dt
    return speed


def classify_states(speed: np.ndarray, low: float, high: float) -> np.ndarray:
    """['immobile'|'moving'|'rapid'|None] per frame (None = no valid speed)."""
    out = np.array([None] * len(speed), dtype=object)
    ok = np.isfinite(speed)
    out[ok & (speed < low)] = "immobile"
    out[ok & (speed >= low) & (speed < high)] = "moving"
    out[ok & (speed >= high)] = "rapid"
    return out


def turning_entropy_bits(x: np.ndarray, y: np.ndarray) -> Optional[float]:
    """Binary Shannon entropy (bits) of turning angles at/above vs below 90 deg.

    Deterministic; ``None`` when fewer than two valid (non-zero-step) turns.
    """
    if len(x) < 3:
        return None
    dx, dy = np.diff(x), np.diff(y)
    mag = np.hypot(dx, dy)
    keep = [i for i in range(len(dx) - 1) if mag[i] > 0 and mag[i + 1] > 0]
    if len(keep) < 2:
        return None
    sharp = 0
    for i in keep:
        cosang = (dx[i] * dx[i + 1] + dy[i] * dy[i + 1]) / max(1e-12, mag[i] * mag[i + 1])
        angle = math.degrees(math.acos(max(-1.0, min(1.0, cosang))))
        sharp += int(angle >= 90.0)
    p = sharp / len(keep)
    if p <= 0.0 or p >= 1.0:
        return 0.0
    return float(-(p * math.log2(p) + (1 - p) * math.log2(1 - p)))


def _fractal_step_series(steps: np.ndarray) -> Optional[float]:
    """Correlation-integral dimension of the (3-pt smoothed) step series."""
    s = np.asarray(steps, dtype=float)
    s = s[np.isfinite(s)]
    if len(s) < 50:
        return None
    if len(s) >= 3:  # 3-point moving average, as in the fish engine
        s = np.convolve(s, np.ones(3) / 3.0, mode="valid")
    if len(s) > 800:  # deterministic stride subsample (never random)
        s = s[:: int(math.ceil(len(s) / 800))]
    d = np.abs(s[:, None] - s[None, :])
    iu = np.triu_indices(len(s), k=1)
    dists = d[iu]
    dists = dists[dists > 0]
    if len(dists) < 10:
        return None
    radii = np.geomspace(np.percentile(dists, 10), np.percentile(dists, 90), 12)
    counts = np.array([(dists <= r).mean() for r in radii])
    sel = (counts > 0.01) & (counts < 0.95) & (radii > 0)
    if sel.sum() < 3:
        return None
    slope = float(np.polyfit(np.log(radii[sel]), np.log(counts[sel]), 1)[0])
    return slope if math.isfinite(slope) and slope > 0 else None


def _fractal_trajectory(x: np.ndarray, y: np.ndarray) -> Optional[float]:
    """Box-counting dimension of the 2-D path (deterministic fallback)."""
    if len(x) < 50:
        return None
    diag = float(np.hypot(np.ptp(x), np.ptp(y)))
    if diag <= 0:
        return None
    eps_fracs = np.array([0.4, 0.2, 0.1, 0.05, 0.025])
    counts = []
    for f in eps_fracs:
        eps = max(1.0, diag * f)
        cells = set(zip(np.floor(x / eps).astype(int), np.floor(y / eps).astype(int)))
        counts.append(max(1, len(cells)))
    counts = np.array(counts, dtype=float)
    if np.all(counts <= 1):
        return None
    slope = float(np.polyfit(np.log(1.0 / eps_fracs), np.log(counts), 1)[0])
    return slope if math.isfinite(slope) and slope > 0 else None


def fractal_dimension(x: np.ndarray, y: np.ndarray) -> Optional[Tuple[float, str]]:
    """Deterministic fractal dimension + method, or ``None`` if not computable."""
    if len(x) < 2:
        return None
    steps = np.hypot(np.diff(x), np.diff(y))
    val = _fractal_step_series(steps)
    if val is not None:
        return val, "correlation_integral_step_series"
    val = _fractal_trajectory(x, y)
    if val is not None:
        return val, "box_counting_trajectory"
    return None


def _arena_rect(ctx: EndpointContext, arena_id: int, arr: Dict[str, Any]):
    """(x, y, w, h) of the arena in tracking pixels, or None if unknown."""
    arenas = ctx.arenas or {}
    a = arenas.get(int(arena_id)) or arenas.get(arena_id) or {}
    if a:
        if "w" in a and "h" in a:
            return float(a.get("x", 0.0)), float(a.get("y", 0.0)), float(a["w"]), float(a["h"])
        cx, cy = float(a.get("cx", 0.0)), float(a.get("cy", 0.0))
        hw = float(a.get("r", 0.0))
        hh = float(a.get("ry") or hw)
        return cx - hw, cy - hh, 2 * hw, 2 * hh
    rects = ctx.params.get("arena_rects") or {}
    r = rects.get(int(arena_id)) or rects.get(str(arena_id))
    if r:
        if isinstance(r, dict):
            return float(r["x"]), float(r["y"]), float(r["w"]), float(r["h"])
        x1, y1, x2, y2 = (float(v) for v in r)
        return x1, y1, x2 - x1, y2 - y1
    if ctx.frame_width > 0 and ctx.frame_height > 0:
        return 0.0, 0.0, float(ctx.frame_width), float(ctx.frame_height)
    if len(arr.get("x", [])):
        return float(np.nanmin(arr["x"])), float(np.nanmin(arr["y"])), \
            float(np.ptp(arr["x"])) or 1.0, float(np.ptp(arr["y"])) or 1.0
    return None


def _arena_center_pct(ctx: EndpointContext, arena_id: int) -> Tuple[float, float]:
    centers = ctx.params.get("arena_centers") or {}
    entry = centers.get(int(arena_id)) or centers.get(str(arena_id))
    if entry is not None:
        if isinstance(entry, dict):
            return float(entry.get("cx_pct", 50.0)), float(entry.get("cy_pct", 50.0))
        return float(entry[0]), float(entry[1])
    return (float(ctx.params.get("center_x_pct", 50.0)),
            float(ctx.params.get("center_y_pct", 50.0)))


def _iter_groups(ctx: EndpointContext) -> Iterator[Tuple[Tuple[int, int], pd.DataFrame]]:
    df = ctx.timeseries_df
    if df is None or df.empty:
        return
    if "timestamp_s" in df.columns and "arena_id" in df.columns and "track_id" in df.columns:
        yield from ctx.groups()
        return
    frame_col = _first_col(df, _FRAME_COLS) or df.columns[0]
    arena_vals = df["arena_id"] if "arena_id" in df.columns else pd.Series(1, index=df.index)
    track_vals = df["track_id"] if "track_id" in df.columns else pd.Series(1, index=df.index)
    tmp = df.assign(_arena=arena_vals, _track=track_vals)
    for key, grp in tmp.groupby(["_arena", "_track"], sort=True):
        yield (int(key[0]), int(key[1])), grp.sort_values(frame_col)


def _track_body_length_cm(arr: Dict[str, Any], px_per_cm: float,
                          params: Dict[str, Any]) -> Tuple[Optional[float], str]:
    """Measured mean body length (cm) per track, else the configured fallback."""
    if arr.get("body_px") is not None:
        vals = arr["body_px"][np.isfinite(arr["body_px"]) & (arr["body_px"] > 0)]
        if len(vals):
            return float(np.mean(vals) / px_per_cm), "measured"
    cfg_len = float(params.get("body_length_cm") or 0.0)
    if cfg_len > 0:
        return cfg_len, "config"
    return None, ""


def _pct(states: np.ndarray, label: str) -> float:
    valid = states[states != None]  # noqa: E711 - object array of labels/None
    if len(valid) == 0:
        return float("nan")
    return float(np.mean(valid == label) * 100.0)


def compute_behavioral_kinetics(df: pd.DataFrame, px_per_cm: float, fps: float,
                                params: Optional[Dict[str, Any]] = None) -> pd.DataFrame:
    """Per-frame behavioral kinetics table (speeds + states) for export.

    Accepts AnneliTrack or fish-style tracking columns. Speeds at/above the
    outlier ceiling become NaN with state ``"outlier"``.
    """
    params = params or {}
    if df is None or df.empty:
        return pd.DataFrame(columns=["arena_id", "track_id", "frame_idx", "timestamp_s",
                                     "centroid_x_px", "centroid_y_px", "speed_cm_s",
                                     "speed_bl_s", "state", "state_bl", "body_length_cm"])
    outlier = float(params.get("speed_outlier_cm_s", 50.0))
    low = float(params.get("immobility_threshold_cm_s", 0.1))
    high = float(params.get("rapid_threshold_cm_s", 3.0))
    low_bl = float(params.get("immobility_threshold_bl_s", 0.05))
    high_bl = float(params.get("rapid_threshold_bl_s", 1.0))
    use_bl = bool(params.get("use_body_length_scaling", True))

    ctx = EndpointContext(timeseries_df=df, summary_df=pd.DataFrame(),
                          pixels_per_mm=px_per_cm / 10.0, fps=fps, params=params)
    out_rows = []
    for (arena_id, track_id), grp in _iter_groups(ctx):
        arr = _group_arrays(grp, fps)
        speed = _speeds_cm(arr, px_per_cm, fps)
        is_out = np.isfinite(speed) & (speed >= outlier)
        body_cm, _src = _track_body_length_cm(arr, px_per_cm, params)
        speed_bl = speed / body_cm if (use_bl and body_cm) else np.full(len(speed), np.nan)
        speed_clean = np.where(is_out, np.nan, speed)
        speed_bl_clean = np.where(is_out, np.nan, speed_bl)
        states = classify_states(speed_clean, low, high)
        states_bl = classify_states(speed_bl_clean, low_bl, high_bl)
        states = np.where(is_out, "outlier", states)
        states_bl = np.where(is_out, "outlier", states_bl)
        for i in range(len(grp)):
            out_rows.append({
                "arena_id": int(arena_id), "track_id": int(track_id),
                "frame_idx": int(arr["frame"][i]), "timestamp_s": round(float(arr["t"][i]), 4),
                "centroid_x_px": float(arr["x"][i]), "centroid_y_px": float(arr["y"][i]),
                "speed_cm_s": (None if not np.isfinite(speed_clean[i]) else round(float(speed_clean[i]), 6)),
                "speed_bl_s": (None if not np.isfinite(speed_bl_clean[i]) else round(float(speed_bl_clean[i]), 6)),
                "state": states[i], "state_bl": states_bl[i],
                "body_length_cm": (round(body_cm, 6) if body_cm else None),
            })
    return pd.DataFrame(out_rows)


@register_endpoint
class BehavioralEndpoints(EndpointModule):
    name = "behavioral"
    description = ("Behavioral states (immobility/moving/rapid, cm/s and body-lengths/s), "
                   "mean speed, distance from centre, Zone A/B occupancy, turning entropy "
                   "and deterministic fractal dimension.")
    required_columns = ("centroid_x_px", "centroid_y_px")

    def compute(self, ctx: EndpointContext) -> list[EndpointRow]:
        params = ctx.params or {}
        px_per_cm = resolve_px_per_cm(params, ctx.pixels_per_mm)
        fps = resolve_fps(ctx)
        outlier = float(params.get("speed_outlier_cm_s", 50.0))
        low = float(params.get("immobility_threshold_cm_s", 0.1))
        high = float(params.get("rapid_threshold_cm_s", 3.0))
        low_bl = float(params.get("immobility_threshold_bl_s", 0.05))
        high_bl = float(params.get("rapid_threshold_bl_s", 1.0))
        use_bl = bool(params.get("use_body_length_scaling", True))
        rule = str(params.get("division_rule", "Horizontal Split (Y < Center is Zone A)"))
        view = str(params.get("view_type", "Top / Dorsal View"))
        vertical = "Vertical" in rule or rule.lstrip().startswith("X")
        zone_a_below = "<" in rule  # "Y < Center is Zone A" (default)

        rows: list[EndpointRow] = []
        for key, grp in _iter_groups(ctx):
            arena_id = key[0]
            arr = _group_arrays(grp, fps)
            x, y = arr["x"], arr["y"]
            steps_px = np.hypot(np.diff(x), np.diff(y)) if len(x) > 1 else np.array([])
            speed = _speeds_cm(arr, px_per_cm, fps)
            is_out = np.isfinite(speed) & (speed >= outlier)
            valid = np.isfinite(speed) & ~is_out
            spd = speed[valid]
            if len(spd) == 0:
                continue
            states = classify_states(speed[valid], low, high)

            rows.append(self._row("mean_speed_cm_s", float(np.mean(spd)), "cm/s", key, grp,
                                  details=f"outlier_excluded>={outlier:g}cm/s"))
            rows.append(self._row("median_speed_cm_s", float(np.median(spd)), "cm/s", key, grp))
            rows.append(self._row("p95_speed_cm_s", float(np.percentile(spd, 95)), "cm/s", key, grp))
            rows.append(self._row("max_speed_cm_s", float(np.max(spd)), "cm/s", key, grp,
                                  details=f"outlier_excluded>={outlier:g}cm/s"))
            if len(steps_px):
                rows.append(self._row("total_distance_cm", float(np.sum(steps_px) / px_per_cm), "cm", key, grp))
            rows.append(self._row("immobility_pct", _pct(states, "immobile"), "%", key, grp))
            rows.append(self._row("moving_pct", _pct(states, "moving"), "%", key, grp))
            rows.append(self._row("rapid_movement_pct", _pct(states, "rapid"), "%", key, grp))

            body_cm, body_src = _track_body_length_cm(arr, px_per_cm, params)
            if body_cm and body_src == "measured":
                rows.append(self._row("mean_body_length_cm", body_cm, "cm", key, grp,
                                      details="measured_mean_body_length_px"))
            if use_bl and body_cm:
                spd_bl = spd / body_cm
                states_bl = classify_states(spd_bl, low_bl, high_bl)
                rows.append(self._row("mean_speed_bl_s", float(np.mean(spd_bl)), "BL/s", key, grp,
                                      details=f"body_length_source={body_src};body_length_cm={body_cm:.4f}"))
                rows.append(self._row("immobility_bl_pct", _pct(states_bl, "immobile"), "%", key, grp))
                rows.append(self._row("moving_bl_pct", _pct(states_bl, "moving"), "%", key, grp))
                rows.append(self._row("rapid_bl_pct", _pct(states_bl, "rapid"), "%", key, grp))

            rect = _arena_rect(ctx, arena_id, arr)
            if rect is not None:
                rx, ry, rw, rh = rect
                cx_pct, cy_pct = _arena_center_pct(ctx, arena_id)
                cx = rx + rw * cx_pct / 100.0
                cy = ry + rh * cy_pct / 100.0
                dist_cm = np.hypot(x - cx, y - cy) / px_per_cm
                rows.append(self._row("mean_distance_from_center_cm", float(np.nanmean(dist_cm)),
                                      "cm", key, grp, details=f"center_pct=({cx_pct:g},{cy_pct:g})"))
                coord = x if vertical else y
                center_line = cx if vertical else cy
                zone_a = coord < center_line if zone_a_below else coord > center_line
                rows.append(self._row("zone_a_pct", float(np.mean(zone_a) * 100.0), "%", key, grp,
                                      details=f"view={view};rule={rule}"))
                rows.append(self._row("zone_b_pct", float(np.mean(~zone_a) * 100.0), "%", key, grp,
                                      details=f"view={view};rule={rule}"))

            ent = turning_entropy_bits(x, y)
            if ent is not None:
                rows.append(self._row("turning_entropy_bits", ent, "bits", key, grp))
            frac = fractal_dimension(x, y)
            if frac is not None:
                rows.append(self._row("fractal_dimension", frac[0], "dimensionless", key, grp,
                                      details=f"method={frac[1]}"))
        return rows
