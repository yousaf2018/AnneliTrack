"""Polychaete tracking engine: background model + segmentation + spine + Kalman.

This is the modular (headless, Qt-free) core ported from the reference
PyQt6 engine. The Qt GUI in :mod:`annelitrack.ui` is a thin front-end over
this class; the CLI pipeline uses it when wells/ROIs are configured.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from annelitrack import background as bgmod
from annelitrack.kalman import KalmanTrackerState, update_kalman_state
from annelitrack.roi import WellROI, roi_mask
from annelitrack.segmentation import SegmentationConfig, apply_watershed_if_merged, compute_roi_mask
from annelitrack.spine import (
    contour_fallback_spine,
    extract_longest_path,
    pca_fallback_spine,
    resample_and_smooth_spine,
    smooth_trajectory_points,
    spine_metrics,
    zhang_suen_thinning,
)


@dataclass
class WellTrackingResult:
    well_id: int
    head_x: float
    head_y: float
    tail_x: float
    tail_y: float
    mid_x: float
    mid_y: float
    prev_x: Optional[float]
    prev_y: Optional[float]
    body_length_px: float
    mid_speed_px_s: float
    mean_curvature: float
    thigmotaxis_pct: float
    straightness: float
    is_coiled: bool
    blob_count: int
    naive_centroid: Tuple[float, float]
    spine: np.ndarray
    area_px: float = 0.0
    mask_patch: Optional[Tuple[np.ndarray, int, int]] = None
    # Unique animal ID (1-based, unique across tanks for the primary tracked
    # animal in each tank) and the uncapped blob count seen in the tank.
    animal_id: int = 1
    raw_blob_count: int = 0

    @property
    def head(self) -> Tuple[float, float]:
        return (self.head_x, self.head_y)

    @property
    def tail(self) -> Tuple[float, float]:
        return (self.tail_x, self.tail_y)


class PolychaeteTrackerEngine:
    """Per-tank segmentation + spine extraction + Kalman tracking."""

    def __init__(
        self,
        proc_w: int = 480,
        proc_h: int = 360,
        segmentation: Optional[SegmentationConfig] = None,
        kalman_gain: float = 0.65,
        n_spine_points: int = 21,
        spur_prune_px: float = 6.0,
        bg_enabled: bool = True,
        bg_method: str = "median",
        bg_sample_count: int = 50,
        bg_custom_path: Optional[str] = None,
        expected_worms_per_tank: int = 1,
    ) -> None:
        self.proc_w, self.proc_h = int(proc_w), int(proc_h)
        self.segmentation = segmentation or SegmentationConfig()
        self.kalman_gain = float(kalman_gain)
        self.n_spine_points = int(n_spine_points)
        self.spur_prune_px = max(0.0, float(spur_prune_px))
        self.bg_enabled = bool(bg_enabled)
        self.bg_method = str(bg_method)
        self.bg_sample_count = max(5, min(300, int(bg_sample_count)))
        self.bg_custom_path = bg_custom_path
        self.expected_worms_per_tank = max(1, int(expected_worms_per_tank))

        self.wells: List[WellROI] = []
        self.bg_green: Optional[np.ndarray] = None
        self.trackers: Dict[int, KalmanTrackerState] = {}
        self._roi_mask_cache: Dict[tuple, np.ndarray] = {}

    # -- config dict (preset JSON compatible with the reference app) -------
    def get_config_dict(self) -> dict:
        s = self.segmentation
        return {
            "proc_w": self.proc_w, "proc_h": self.proc_h,
            "threshold": s.threshold, "kalman_gain": self.kalman_gain,
            "n_spine_points": self.n_spine_points,
            "min_worm_area": s.min_area_px, "max_worm_area": s.max_area_px,
            "contrast_mode": s.contrast_mode, "morph_iters": s.morph_iters,
            "spur_prune_px": self.spur_prune_px,
            "bg_enabled": self.bg_enabled, "bg_method": self.bg_method,
            "bg_sample_count": self.bg_sample_count, "bg_custom_path": self.bg_custom_path,
            "threshold_mode": s.method, "signed_polarity": s.signed_polarity,
            "intensity_min": s.intensity_min, "intensity_max": s.intensity_max,
            "adaptive_block_size": s.adaptive_block_size, "adaptive_c": s.adaptive_c,
            "otsu_bias": s.otsu_bias, "erode_px": s.erode_px, "dilate_px": s.dilate_px,
            "watershed_split": s.watershed_split,
            "expected_worms_per_tank": self.expected_worms_per_tank,
        }

    def apply_config_dict(self, cfg: dict) -> None:
        s = self.segmentation
        if "proc_w" in cfg and "proc_h" in cfg:
            self.proc_w = max(160, int(cfg["proc_w"])); self.proc_h = max(120, int(cfg["proc_h"]))
        mapping = {
            "threshold": ("seg", "threshold"), "contrast_mode": ("seg", "contrast_mode"),
            "morph_iters": ("seg", "morph_iters"), "min_worm_area": ("seg", "min_area_px"),
            "max_worm_area": ("seg", "max_area_px"), "threshold_mode": ("seg", "method"),
            "signed_polarity": ("seg", "signed_polarity"), "intensity_min": ("seg", "intensity_min"),
            "intensity_max": ("seg", "intensity_max"), "adaptive_block_size": ("seg", "adaptive_block_size"),
            "adaptive_c": ("seg", "adaptive_c"), "otsu_bias": ("seg", "otsu_bias"),
            "erode_px": ("seg", "erode_px"), "dilate_px": ("seg", "dilate_px"),
            "watershed_split": ("seg", "watershed_split"),
            "kalman_gain": ("self", "kalman_gain"), "n_spine_points": ("self", "n_spine_points"),
            "spur_prune_px": ("self", "spur_prune_px"), "bg_enabled": ("self", "bg_enabled"),
            "bg_method": ("self", "bg_method"), "bg_sample_count": ("self", "bg_sample_count"),
            "bg_custom_path": ("self", "bg_custom_path"),
            "expected_worms_per_tank": ("self", "expected_worms_per_tank"),
        }
        for key, (where, attr) in mapping.items():
            if key in cfg:
                setattr(s if where == "seg" else self, attr, cfg[key])
        if s.adaptive_block_size % 2 == 0:
            s.adaptive_block_size += 1
        self._roi_mask_cache.clear()
        self.reset_trackers()

    # -- state management ---------------------------------------------------
    def set_resolution(self, proc_w: int, proc_h: int) -> None:
        self.proc_w, self.proc_h = max(160, int(proc_w)), max(120, int(proc_h))
        self.bg_green = None
        self._roi_mask_cache.clear()
        self.reset_trackers()

    def set_wells(self, wells: List[WellROI], reset: bool = True) -> None:
        self.wells = list(wells)
        self._roi_mask_cache.clear()
        if reset:
            self.reset_trackers()
        else:
            valid = {w.well_id for w in self.wells}
            self.trackers = {k: v for k, v in self.trackers.items() if k in valid}
            for w in self.wells:
                self.trackers.setdefault(w.well_id, KalmanTrackerState())

    def reset_trackers(self, well_id: Optional[int] = None) -> None:
        if well_id is not None:
            self.trackers[well_id] = KalmanTrackerState()
        else:
            self.trackers = {w.well_id: KalmanTrackerState() for w in self.wells}

    # -- background ---------------------------------------------------------
    def load_custom_background(self, path: str) -> bool:
        bg = bgmod.load_custom_background(path, self.proc_w, self.proc_h)
        if bg is None:
            return False
        self.bg_green, self.bg_custom_path, self.bg_method = bg, path, "custom_image"
        self.reset_trackers()
        return True

    def build_background_model(self, video_path: str, sample_count: Optional[int] = None,
                               method: Optional[str] = None, progress_cb=None) -> bool:
        bg = bgmod.build_background(
            video_path, self.proc_w, self.proc_h,
            method=method or self.bg_method,
            sample_count=sample_count if sample_count is not None else self.bg_sample_count,
            custom_path=self.bg_custom_path, progress_cb=progress_cb,
        )
        if bg is None:
            return False
        self.bg_green = bg
        self.reset_trackers()
        return True

    # Backwards-compatible alias from the reference engine
    build_median_background = build_background_model

    # -- per-well processing -------------------------------------------------
    def _cached_roi_mask(self, well: WellROI, x1: int, y1: int, x2: int, y2: int) -> np.ndarray:
        key = (well.well_id, well.shape, round(well.cx, 2), round(well.cy, 2),
               round(well.half_w, 2), round(well.half_h, 2), x1, y1, x2, y2)
        m = self._roi_mask_cache.get(key)
        if m is None:
            if len(self._roi_mask_cache) > 96:
                self._roi_mask_cache.clear()
            m = roi_mask(well, x1, y1, x2, y2)
            self._roi_mask_cache[key] = m
        return m

    def process_single_well(self, green_frame: np.ndarray, well: WellROI, dt: float,
                            include_mask: bool = False) -> Optional[WellTrackingResult]:
        tr = self.trackers.setdefault(well.well_id, KalmanTrackerState())
        seg = self.segmentation
        x1 = max(0, int(math.floor(well.cx - well.half_w)))
        y1 = max(0, int(math.floor(well.cy - well.half_h)))
        x2 = min(self.proc_w - 1, int(math.ceil(well.cx + well.half_w)))
        y2 = min(self.proc_h - 1, int(math.ceil(well.cy + well.half_h)))
        w, h = x2 - x1 + 1, y2 - y1 + 1
        if w < 8 or h < 8:
            tr.missed_frames += 1
            return None

        roi_green = green_frame[y1:y2 + 1, x1:x2 + 1]
        if self.bg_enabled and self.bg_green is not None:
            ref_green = self.bg_green[y1:y2 + 1, x1:x2 + 1]
        else:
            ref_green = cv2.GaussianBlur(roi_green, (15, 15), 0)
        in_roi = self._cached_roi_mask(well, x1, y1, x2, y2)

        clean_mask, salience = compute_roi_mask(roi_green, ref_green, in_roi, seg)
        if int(np.count_nonzero(clean_mask)) < seg.min_area_px:
            tr.missed_frames += 1
            return None

        n_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(clean_mask, connectivity=4)
        valid = [i for i in range(1, n_labels)
                 if seg.min_area_px <= int(stats[i, cv2.CC_STAT_AREA]) <= seg.max_area_px]
        if not valid:
            tr.missed_frames += 1
            return None

        well_span = min(well.half_w, well.half_h)
        # Rank candidate blobs: nearest to the Kalman prediction when a track
        # is established, otherwise largest first. The number of animals
        # considered per tank NEVER exceeds expected_worms_per_tank — extra
        # blobs are ignored (the primary candidate is the tracked animal).
        if tr.initialized and tr.missed_frames <= 12:
            pred_x = tr.x + tr.vx * max(0.005, min(0.5, dt))
            pred_y = tr.y + tr.vy * max(0.005, min(0.5, dt))

            def score(idx: int) -> float:
                ccx, ccy = x1 + float(centroids[idx][0]), y1 + float(centroids[idx][1])
                d = math.hypot(ccx - pred_x, ccy - pred_y)
                area = float(stats[idx, cv2.CC_STAT_AREA])
                return d + max(0.0, d - well_span * 0.30) * 3.0 - 0.02 * min(area, 2000.0)

            ranked = sorted(valid, key=score)
        else:
            ranked = sorted(valid, key=lambda i: -int(stats[i, cv2.CC_STAT_AREA]))

        # Per-ROI cap wins; the engine-wide expected_worms_per_tank is the
        # fallback/default for ROIs that carry no explicit count.
        cap = max(1, int(getattr(well, "expected_animals", 0) or self.expected_worms_per_tank))
        capped = ranked[:cap]
        best = capped[0]
        best_rank = capped.index(best)

        best_area = int(stats[best, cv2.CC_STAT_AREA])
        worm_mask = (labels == best).astype(np.uint8)
        worm_mask = apply_watershed_if_merged(worm_mask, best_area, seg)
        wy, wx = np.where(worm_mask > 0)
        if len(wx) < 3:
            tr.missed_frames += 1
            return None

        naive_cx, naive_cy = x1 + float(np.mean(wx)), y1 + float(np.mean(wy))
        weights = np.maximum(1.0, salience[wy, wx])
        w_sum = float(np.sum(weights))
        on_body_x = float(x1) + float(np.sum(wx * weights)) / w_sum
        on_body_y = float(y1) + float(np.sum(wy * weights)) / w_sum

        c_min_x = max(0, int(np.min(wx)) - 1); c_max_x = min(w - 1, int(np.max(wx)) + 1)
        c_min_y = max(0, int(np.min(wy)) - 1); c_max_y = min(h - 1, int(np.max(wy)) + 1)
        crop_mask = worm_mask[c_min_y:c_max_y + 1, c_min_x:c_max_x + 1]
        skel = zhang_suen_thinning(crop_mask)
        raw_path, is_coiled = extract_longest_path(skel, ox=x1 + c_min_x, oy=y1 + c_min_y,
                                                   spur_prune_px=self.spur_prune_px)
        if raw_path is None:
            is_coiled = True
            raw_path = contour_fallback_spine(crop_mask, ox=x1 + c_min_x, oy=y1 + c_min_y,
                                              n_points=self.n_spine_points)
            if raw_path is None:
                pts = np.column_stack((x1 + wx.astype(np.float64), y1 + wy.astype(np.float64)))
                raw_path = pca_fallback_spine(pts, self.n_spine_points)
        spine = resample_and_smooth_spine(raw_path, self.n_spine_points)

        # Keep head/tail orientation consistent with the previous frame
        if isinstance(tr.last_valid_spine, np.ndarray) and len(tr.last_valid_spine) == len(spine):
            cost_keep = float(np.sum(np.hypot(spine[:, 0] - tr.last_valid_spine[:, 0],
                                              spine[:, 1] - tr.last_valid_spine[:, 1])))
            rev = spine[::-1]
            cost_flip = float(np.sum(np.hypot(rev[:, 0] - tr.last_valid_spine[:, 0],
                                              rev[:, 1] - tr.last_valid_spine[:, 1])))
            if cost_flip < cost_keep:
                spine = rev.copy()
        tr.last_valid_spine = spine.copy()

        mid_i = len(spine) // 2
        raw_mid_x = 0.25 * spine[mid_i - 1, 0] + 0.5 * spine[mid_i, 0] + 0.25 * spine[mid_i + 1, 0]
        raw_mid_y = 0.25 * spine[mid_i - 1, 1] + 0.5 * spine[mid_i, 1] + 0.25 * spine[mid_i + 1, 1]
        body_w = 0.85 if is_coiled else 0.65
        meas_x = body_w * on_body_x + (1 - body_w) * raw_mid_x
        meas_y = body_w * on_body_y + (1 - body_w) * raw_mid_y

        prev_x = tr.ema_x if tr.initialized else None
        prev_y = tr.ema_y if tr.initialized else None
        px, py = update_kalman_state(tr, meas_x, meas_y, dt, well_span, self.kalman_gain)

        mets = spine_metrics(spine)
        inst_speed = 0.0
        if prev_x is not None and dt > 0.001:
            step = math.hypot(px - prev_x, py - prev_y)
            if 0.20 <= step < well_span * 0.40:
                inst_speed = step / dt
        tr.smooth_speed = 0.75 * tr.smooth_speed + 0.25 * inst_speed
        mid_speed = tr.smooth_speed if tr.smooth_speed >= 0.15 else 0.0

        norm_dists = [well.normalized_distance(float(p[0]), float(p[1])) for p in spine]
        thigmo = float(np.mean([d > 0.80 for d in norm_dists]) * 100.0) if norm_dists else 0.0

        return WellTrackingResult(
            well_id=well.well_id,
            head_x=float(spine[0, 0]), head_y=float(spine[0, 1]),
            tail_x=float(spine[-1, 0]), tail_y=float(spine[-1, 1]),
            mid_x=float(px), mid_y=float(py), prev_x=prev_x, prev_y=prev_y,
            body_length_px=mets["body_length_px"], mid_speed_px_s=mid_speed,
            mean_curvature=mets["mean_curvature"], thigmotaxis_pct=thigmo,
            straightness=mets["straightness"], is_coiled=bool(is_coiled),
            blob_count=len(capped), naive_centroid=(naive_cx, naive_cy),
            spine=spine, area_px=float(best_area),
            mask_patch=(worm_mask, x1, y1) if include_mask else None,
            animal_id=int((well.well_id - 1) * cap + best_rank + 1),
            raw_blob_count=len(valid),
        )

    def process_frame(self, bgr_frame: np.ndarray, dt: float = 1.0 / 30.0,
                      include_mask: bool = False) -> Tuple[np.ndarray, List[Optional[WellTrackingResult]]]:
        proc_bgr = cv2.resize(bgr_frame, (self.proc_w, self.proc_h), interpolation=cv2.INTER_AREA)
        green = proc_bgr[:, :, 1]
        results = [self.process_single_well(green, w, dt, include_mask) for w in self.wells]
        return proc_bgr, results

    # -- rendering / export (annotated video + trajectory/heatmap) ----------
    @staticmethod
    def _draw_well_cv(img, well: WellROI, sx: float, sy: float, color_bgr, thickness: int,
                      font_scale: float, label_bg_bgr=None, label_fg_bgr=(255, 255, 255),
                      show_label: bool = True):
        cx_i, cy_i = int(round(well.cx * sx)), int(round(well.cy * sy))
        rx_i = max(2, int(round(well.half_w * sx))); ry_i = max(2, int(round(well.half_h * sy)))
        if well.shape == "rect":
            pt1, pt2 = (cx_i - rx_i, cy_i - ry_i), (cx_i + rx_i, cy_i + ry_i)
            cv2.rectangle(img, pt1, pt2, color_bgr, thickness, lineType=cv2.LINE_AA)
            tag_x, tag_y = max(2, pt1[0] + 4), max(16, pt1[1] + int(round(18 * max(0.7, font_scale * 1.8))))
        else:
            cv2.ellipse(img, (cx_i, cy_i), (rx_i, ry_i), 0, 0, 360, color_bgr, thickness, lineType=cv2.LINE_AA)
            tag_x = max(2, int(round((well.cx - well.half_w * 0.72) * sx)))
            tag_y = max(16, int(round((well.cy - well.half_h * 0.72) * sy)))
        if not show_label:
            return
        label = f"T{well.well_id}"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, max(1, thickness))
        if label_bg_bgr is not None:
            cv2.rectangle(img, (tag_x - 3, tag_y - th - 3), (tag_x + tw + 4, tag_y + 4), label_bg_bgr, -1)
        cv2.putText(img, label, (tag_x, tag_y), cv2.FONT_HERSHEY_SIMPLEX, font_scale,
                    label_fg_bgr, max(1, int(round(thickness * 0.9))), cv2.LINE_AA)

    @staticmethod
    def _bgr_color(value, default) -> Tuple[int, int, int]:
        try:
            vals = tuple(int(round(float(v))) for v in value)  # type: ignore[arg-type]
        except Exception:
            return tuple(int(v) for v in default)  # type: ignore[return-value]
        if len(vals) != 3:
            return tuple(int(v) for v in default)  # type: ignore[return-value]
        return tuple(max(0, min(255, v)) for v in vals)  # type: ignore[return-value]

    def render_overlays_on_frame(self, base_bgr, results, trajectories: Dict[int, deque],
                                 show_spine=True, show_trajectory=True, show_mask=False,
                                 show_naive=False, show_wells=True, frame_idx=0, total_frames=0,
                                 overlay: Optional[Dict] = None):
        """Render the annotated-video overlay.

        ``overlay`` (an ``OverlayConfig`` dict, see ``annelitrack.config``)
        overrides every element: visibility toggles (wells/spine/centroid/
        head-tail/trajectory/mask/naive/labels/frame HUD), BGR colors,
        thicknesses/radii, label font scale/thickness, mask alpha and the
        label template (``{tank}``, ``{animal}``, ``{track}``, ``{frame}``,
        ``{frame_total}``). Explicit ``show_*`` kwargs remain as fallbacks
        for legacy callers when the overlay dict omits a key.
        """
        ov = dict(overlay or {})

        def _flag(key, current):
            return bool(ov[key]) if key in ov else bool(current)

        show_spine = _flag("show_spine", show_spine)
        show_trajectory = _flag("show_trajectory", show_trajectory)
        show_mask = _flag("show_mask", show_mask)
        show_naive = _flag("show_naive_centroid", show_naive)
        show_wells = _flag("show_wells", show_wells)
        show_centroid = bool(ov.get("show_centroid", True))
        show_head_tail = bool(ov.get("show_head_tail", True))
        show_labels = bool(ov.get("show_labels", True))
        show_frame_hud = bool(ov.get("show_frame_hud", False))

        out = base_bgr.copy()
        out_h, out_w = out.shape[:2]
        sx, sy = out_w / max(1.0, float(self.proc_w)), out_h / max(1.0, float(self.proc_h))
        s_avg = 0.5 * (sx + sy)

        def _thick(key, default):
            try:
                return max(1, int(round(float(ov.get(key, default)) * s_avg)))
            except Exception:
                return max(1, int(round(default * s_avg)))

        def _radius(key, default=4):
            try:
                return max(1, int(round(float(ov.get(key, default)) * s_avg)))
            except Exception:
                return max(2, int(round(default * s_avg)))

        spine_color = self._bgr_color(ov.get("spine_color"), (212, 182, 6))
        spine_coiled_color = self._bgr_color(ov.get("spine_coiled_color"), (94, 63, 244))
        centroid_color = self._bgr_color(ov.get("centroid_color"), (36, 191, 251))
        head_color = self._bgr_color(ov.get("head_color"), (129, 185, 16))
        tail_color = self._bgr_color(ov.get("tail_color"), (220, 120, 40))
        well_color = self._bgr_color(ov.get("well_color"), (11, 158, 245))
        mask_color = self._bgr_color(ov.get("mask_color"), (129, 185, 16))
        naive_color = self._bgr_color(ov.get("naive_color"), (94, 63, 244))
        label_color = self._bgr_color(ov.get("label_color"), (255, 255, 255))
        label_bg_color = self._bgr_color(ov.get("label_bg_color"), (15, 23, 42))
        hud_color = self._bgr_color(ov.get("hud_color"), (248, 250, 252))
        try:
            mask_alpha = max(0.0, min(1.0, float(ov.get("mask_alpha", 0.38))))
        except Exception:
            mask_alpha = 0.38
        try:
            label_scale = max(0.25, float(ov.get("label_font_scale", 0.5)) * s_avg)
        except Exception:
            label_scale = max(0.45, 0.52 * s_avg)
        label_thick = _thick("label_thickness", 2)
        template = str(ov.get("label_template") or "Tank {tank} - Animal {animal}")

        palette = [(199, 132, 2), (237, 58, 124), (105, 150, 5), (6, 119, 217),
                   (119, 39, 219), (136, 148, 13), (235, 99, 37), (38, 38, 220)]
        traj_color_cfg = self._bgr_color(ov.get("trajectory_color"), (0, 0, 0))
        use_traj_palette = traj_color_cfg == (0, 0, 0)

        if show_mask:
            layer = out.copy()
            for res in results:
                if res is None or res.mask_patch is None:
                    continue
                mask, ox, oy = res.mask_patch
                mh, mw = mask.shape[:2]
                x1, y1 = max(0, int(round(ox * sx))), max(0, int(round(oy * sy)))
                x2, y2 = min(out_w, int(round((ox + mw) * sx))), min(out_h, int(round((oy + mh) * sy)))
                if x2 > x1 and y2 > y1:
                    rm = cv2.resize(mask, (x2 - x1, y2 - y1), interpolation=cv2.INTER_NEAREST)
                    layer[y1:y2, x1:x2][rm > 0] = mask_color
            cv2.addWeighted(layer, mask_alpha, out, 1.0 - mask_alpha, 0, out)
        if show_trajectory:
            traj_thick = _thick("trajectory_thickness", 2)
            for wid, pts in trajectories.items():
                if len(pts) < 2:
                    continue
                sm = smooth_trajectory_points(list(pts), passes=1)
                poly = np.array([[int(round(p[0] * sx)), int(round(p[1] * sy))] for p in sm], dtype=np.int32).reshape((-1, 1, 2))
                col = palette[(wid - 1) % len(palette)] if use_traj_palette else traj_color_cfg
                cv2.polylines(out, [poly], False, col, traj_thick, lineType=cv2.LINE_AA)
        if show_wells:
            for well in self.wells:
                self._draw_well_cv(out, well, sx, sy, well_color, _thick("well_thickness", 2),
                                   label_scale, label_bg_bgr=label_bg_color, label_fg_bgr=label_color,
                                   show_label=show_labels)

        class _SafeFormat(dict):
            def __missing__(self, key):
                return "{" + key + "}"

        for res in results:
            if res is None:
                continue
            if show_naive:
                n_pt = (int(round(res.naive_centroid[0] * sx)), int(round(res.naive_centroid[1] * sy)))
                m_pt = (int(round(res.mid_x * sx)), int(round(res.mid_y * sy)))
                cv2.line(out, n_pt, m_pt, naive_color, _thick("naive_thickness", 1), cv2.LINE_AA)
            if show_spine and len(res.spine) > 1:
                col = spine_coiled_color if res.is_coiled else spine_color
                poly = np.array([[int(round(p[0] * sx)), int(round(p[1] * sy))] for p in res.spine], dtype=np.int32).reshape((-1, 1, 2))
                cv2.polylines(out, [poly], False, col, _thick("spine_thickness", 2), lineType=cv2.LINE_AA)
            if show_centroid:
                cv2.circle(out, (int(round(res.mid_x * sx)), int(round(res.mid_y * sy))),
                           _radius("centroid_radius"), centroid_color, -1, lineType=cv2.LINE_AA)
            if show_head_tail:
                er = _radius("endpoint_radius")
                cv2.circle(out, (int(round(res.head_x * sx)), int(round(res.head_y * sy))), er, head_color, -1, lineType=cv2.LINE_AA)
                cv2.circle(out, (int(round(res.tail_x * sx)), int(round(res.tail_y * sy))), er, tail_color, -1, lineType=cv2.LINE_AA)
            if show_labels:
                text = template.format_map(_SafeFormat(
                    tank=int(res.well_id), animal=int(getattr(res, "animal_id", res.well_id)),
                    track=int(res.well_id), frame=int(frame_idx), frame_total=int(total_frames)))
                (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, label_scale, label_thick)
                ax = int(round(res.head_x * sx)); ay = int(round(res.head_y * sy))
                tx = max(2, min(ax, max(2, out_w - tw - 6)))
                ty = ay - int(round(10 * s_avg))  # baseline above the head point
                if ty - th < 2:
                    ty = min(out_h - 4, ay + th + int(round(14 * s_avg)))
                cv2.rectangle(out, (tx - 3, ty - th - 3), (tx + tw + 4, ty + 4), label_bg_color, -1)
                cv2.putText(out, text, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, label_scale,
                            label_color, label_thick, cv2.LINE_AA)
        if show_frame_hud:
            hud = f"Frame {frame_idx}/{total_frames}" if total_frames > 0 else f"Frame {frame_idx}"
            cv2.putText(out, hud, (12, out_h - 12), cv2.FONT_HERSHEY_SIMPLEX,
                        max(0.45, 0.52 * s_avg), hud_color, max(1, int(round(1.5 * s_avg))), cv2.LINE_AA)
        return out

    @staticmethod
    def save_tracking_csv(csv_path, rows: List[dict], n_spine_points: int,
                          well_px_per_cm: Optional[Dict[int, float]] = None,
                          default_px_per_cm: Optional[float] = None):
        import csv as _csv
        well_px_per_cm = well_px_per_cm or {}
        base_cols = ["video_name", "frame_idx", "time_s", "tank_id", "detected", "blob_count",
                     "centroid_x_px", "centroid_y_px", "centroid_x_cm", "centroid_y_cm",
                     "naive_x_px", "naive_y_px", "head_x_px", "head_y_px", "tail_x_px", "tail_y_px",
                     "body_length_px", "body_length_cm", "speed_px_s", "speed_cm_s",
                     "mean_curvature", "thigmotaxis_pct", "straightness", "is_coiled"]
        spine_cols = [f"spine_{k:02d}_{ax}_px" for k in range(n_spine_points) for ax in ("x", "y")]
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = _csv.DictWriter(f, fieldnames=base_cols + spine_cols)
            writer.writeheader()
            for r in rows:
                wid = r.get("tank_id", r.get("well_id"))
                scale = well_px_per_cm.get(wid, default_px_per_cm)
                out_row = {c: r.get(c, "") for c in base_cols}
                out_row["tank_id"] = wid
                if scale and scale > 1e-6:
                    for src, dst in (("centroid_x_px", "centroid_x_cm"), ("centroid_y_px", "centroid_y_cm"),
                                     ("body_length_px", "body_length_cm"), ("speed_px_s", "speed_cm_s")):
                        if r.get(src) not in (None, ""):
                            out_row[dst] = round(float(r[src]) / scale, 5)
                pts = r.get("spine_pts")
                for k in range(n_spine_points):
                    if pts is not None and k < len(pts):
                        out_row[f"spine_{k:02d}_x_px"] = round(float(pts[k, 0]), 3)
                        out_row[f"spine_{k:02d}_y_px"] = round(float(pts[k, 1]), 3)
                    else:
                        out_row[f"spine_{k:02d}_x_px"] = out_row[f"spine_{k:02d}_y_px"] = ""
                writer.writerow(out_row)
