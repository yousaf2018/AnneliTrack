"""Per-animal Kalman-style state filter (from the reference engine).

A lightweight constant-velocity filter with measurement clamping, jump
gating and EMA + weighted-history smoothing. It is deliberately tuned for
jittery segmentation centroids of elongated animals rather than being a
textbook Kalman filter — the gain and clamping constants were validated on
polychaete recordings.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class KalmanTrackerState:
    initialized: bool = False
    x: float = 0.0
    y: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    ema_x: float = 0.0
    ema_y: float = 0.0
    p_pos: float = 4.0
    p_vel: float = 16.0
    missed_frames: int = 0
    smooth_speed: float = 0.0
    last_meas_x: Optional[float] = None
    last_meas_y: Optional[float] = None
    pos_history: Optional[deque] = field(default=None, repr=False)
    last_valid_spine: Optional[object] = field(default=None, repr=False)  # np.ndarray | None


def update_kalman_state(
    tr: KalmanTrackerState,
    meas_x: float,
    meas_y: float,
    dt: float,
    well_span: float,
    kalman_gain: float = 0.65,
) -> tuple[float, float]:
    """Feed one measurement; returns the smoothed (x, y) position."""
    safe_dt = max(0.005, min(0.5, dt))
    if tr.pos_history is None:
        tr.pos_history = deque(maxlen=5)

    if not tr.initialized or tr.missed_frames > 20:
        tr.initialized = True
        tr.x = tr.ema_x = meas_x
        tr.y = tr.ema_y = meas_y
        tr.vx = tr.vy = 0.0
        tr.p_pos, tr.p_vel = 1.5, 5.0
        tr.missed_frames = 0
        tr.last_meas_x, tr.last_meas_y = meas_x, meas_y
        tr.pos_history.clear()
        tr.pos_history.append((meas_x, meas_y))
        return meas_x, meas_y

    # Clamp implausibly large measurement jumps (segmentation artefacts)
    max_step = max(5.0, well_span * 0.22)
    ref_x = tr.last_meas_x if tr.last_meas_x is not None else tr.x
    ref_y = tr.last_meas_y if tr.last_meas_y is not None else tr.y
    dx_raw, dy_raw = meas_x - ref_x, meas_y - ref_y
    raw_jump = math.hypot(dx_raw, dy_raw)
    if raw_jump > max_step and raw_jump > 1e-6:
        scale = max_step / raw_jump
        clamped_x, clamped_y = ref_x + dx_raw * scale, ref_y + dy_raw * scale
    else:
        clamped_x, clamped_y = meas_x, meas_y

    if math.hypot(clamped_x - tr.ema_x, clamped_y - tr.ema_y) < 0.45 and math.hypot(tr.vx, tr.vy) < 2.5:
        clamped_x, clamped_y = tr.ema_x, tr.ema_y

    pred_x, pred_y = tr.x + tr.vx * safe_dt, tr.y + tr.vy * safe_dt
    q_pos, q_vel = 5.0 * safe_dt, 30.0 * safe_dt
    p_pos_pred = tr.p_pos + 2.0 * safe_dt * tr.p_vel + q_pos
    p_vel_pred = tr.p_vel + q_vel

    innov_x, innov_y = clamped_x - pred_x, clamped_y - pred_y
    jump_dist = math.hypot(innov_x, innov_y)
    max_plausible = max(10.0, well_span * 0.30)
    gain_factor = max(0.05, min(0.95, float(kalman_gain)))
    r_meas = max(0.8, (1.05 - gain_factor) * 28.0)
    gate_scale = 0.12 if jump_dist > max_plausible else 1.0

    s_cov = p_pos_pred + r_meas
    k_pos = min(0.65, (p_pos_pred / s_cov) * gate_scale * (0.35 + 0.65 * gain_factor))
    k_vel = ((p_pos_pred / safe_dt) / s_cov) * 0.20 * gate_scale

    tr.x = pred_x + k_pos * innov_x
    tr.y = pred_y + k_pos * innov_y
    tr.vx = max(-well_span * 1.8, min(well_span * 1.8, (tr.vx + k_vel * innov_x) * 0.85))
    tr.vy = max(-well_span * 1.8, min(well_span * 1.8, (tr.vy + k_vel * innov_y) * 0.85))
    tr.p_pos = max(0.25, (1.0 - k_pos) * p_pos_pred)
    tr.p_vel = max(0.5, (1.0 - k_vel * safe_dt) * p_vel_pred)
    tr.missed_frames = 0
    tr.last_meas_x, tr.last_meas_y = clamped_x, clamped_y

    alpha = max(0.18, min(0.75, 0.22 + 0.50 * gain_factor))
    tr.ema_x = (1.0 - alpha) * tr.ema_x + alpha * tr.x
    tr.ema_y = (1.0 - alpha) * tr.ema_y + alpha * tr.y
    tr.pos_history.append((tr.ema_x, tr.ema_y))

    weights = [1.0, 2.0, 3.0, 4.0, 5.0][-len(tr.pos_history):]
    w_tot = sum(weights)
    smooth_x = sum(p[0] * w for p, w in zip(tr.pos_history, weights)) / w_tot
    smooth_y = sum(p[1] * w for p, w in zip(tr.pos_history, weights)) / w_tot
    return smooth_x, smooth_y
