"""End-to-end orchestration pipeline for AnneliTrack.

Two tracking paths share one output contract:

* **Legacy centroid path** (default when no ``wells`` are configured):
  background-subtractor detection + centroid tracker — unchanged behaviour.
* **Well-engine path** (when ``wells`` ROIs are configured): static
  background model + multi-method thresholding + spine extraction +
  per-well Kalman tracking (:class:`PolychaeteTrackerEngine`), producing
  head/tail endpoints, body length, curvature and thigmotaxis per frame.

Both paths finish with the same derived metrics, summary table and
pluggable endpoint extraction (``annelitrack.endpoints``).
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
import cv2
import numpy as np
import pandas as pd

from annelitrack.config import AppConfig
from annelitrack.detect import Detection, SpecimenDetector
from annelitrack.endpoints import EndpointContext, compute_endpoints
from annelitrack.export import (
    export_csv_tables,
    export_endpoints,
    export_excel_workbook,
    export_json_summary,
)
from annelitrack.metrics import add_tracking_derived_columns, compute_summary_metrics, compute_timeseries_metrics
from annelitrack.preprocess import crop_arena, get_video_metadata, iter_video_frames
from annelitrack.track import CentroidTracker, TrackedPoint
from annelitrack.visualize import draw_annotations, save_trajectories_and_heatmaps


@dataclass
class PipelineResult:
    output_dir: Path
    timeseries_df: pd.DataFrame
    summary_df: pd.DataFrame
    artifacts: Dict[str, Any]
    endpoints_df: pd.DataFrame = field(default_factory=pd.DataFrame)


class PipelineCancelled(Exception):
    """Raised when a user cancel request stops a pipeline run mid-operation."""


class Pipeline:
    def __init__(
        self,
        cfg: AppConfig,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        progress_interval_s: float = 0.15,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> None:
        self.cfg = cfg
        # Optional realtime progress: callback(frame_done, frame_total, message).
        # frame_total is 0 when the container does not report a frame count.
        # Calls are throttled to progress_interval_s (stage messages always fire).
        self._progress_callback = progress_callback
        self._progress_interval_s = max(0.0, float(progress_interval_s))
        self._last_progress_mono = 0.0
        # Optional cooperative cancellation: polled every frame (and at each
        # stage boundary); when it returns True the run stops immediately
        # with PipelineCancelled instead of finishing the current video.
        self._cancel_check = cancel_check

    def _check_cancelled(self) -> None:
        if self._cancel_check is None:
            return
        try:
            cancelled = bool(self._cancel_check())
        except Exception:
            cancelled = False
        if cancelled:
            raise PipelineCancelled("Pipeline cancelled by user")

    def _frame_total(self, meta) -> int:
        total = int(getattr(meta, "frame_count", 0) or 0)
        max_frames = int(self.cfg.input.max_frames or 0)
        if max_frames > 0:
            total = min(total, max_frames) if total > 0 else max_frames
        return total

    def _progress(self, frame_done: int, frame_total: int, message: str, force: bool = False) -> None:
        if self._progress_callback is None:
            return
        now = time.monotonic()
        if not force and now - self._last_progress_mono < self._progress_interval_s:
            return
        self._last_progress_mono = now
        try:
            self._progress_callback(int(frame_done), int(frame_total), message)
        except Exception:
            pass  # progress reporting must never break tracking

    def _frame_message(self, frame_done: int, frame_total: int, detail: str) -> str:
        if frame_total > 0:
            pct = min(100.0, 100.0 * frame_done / frame_total)
            return f"Frame {frame_done}/{frame_total} ({pct:.1f}%) — {detail}"
        return f"Frame {frame_done} — {detail}"

    # -- public ------------------------------------------------------------
    def run(self) -> PipelineResult:
        meta = get_video_metadata(self.cfg.input.video_path, override_fps=self.cfg.input.fps)
        out_dir = Path(self.cfg.project.output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        total_frames = self._frame_total(meta)
        self._progress(
            0, total_frames,
            f"Opened {meta.path.name} ({meta.width}x{meta.height} @ {meta.fps:g} fps"
            + (f", {total_frames} frames" if total_frames else "")
            + ") — starting tracking…",
            force=True,
        )

        if self.cfg.wells:
            timeseries_df, annotated_frames, arenas_ctx = self._run_engine(meta)
        else:
            timeseries_df, annotated_frames = self._run_legacy(meta)
            arenas_ctx = self._legacy_arenas(meta)

        self._progress(
            total_frames, total_frames,
            f"Tracking finished ({len(timeseries_df)} observations) — computing summary & endpoints…",
            force=True,
        )
        self._check_cancelled()
        summary_df = compute_summary_metrics(timeseries_df)
        endpoints_df = self._compute_endpoints(timeseries_df, summary_df, meta, arenas_ctx)
        self._check_cancelled()

        artifacts: Dict[str, Any] = {}
        if self.cfg.export.csv:
            artifacts.update(export_csv_tables(timeseries_df, summary_df, out_dir))
        if endpoints_df is not None and self.cfg.endpoints.enabled:
            artifacts["endpoints_csv"] = str(export_endpoints(endpoints_df, out_dir))
            if self.cfg.endpoints.export_kinetics:
                try:
                    from annelitrack.endpoints.behavioral import compute_behavioral_kinetics

                    ep_cfg = self.cfg.endpoints
                    px_per_cm = ep_cfg.pixels_per_cm or (self.cfg.input.pixels_per_mm * 10.0)
                    kin = compute_behavioral_kinetics(
                        timeseries_df, px_per_cm,
                        ep_cfg.fps_override or meta.fps,
                        self._endpoint_params(meta),
                    )
                    if not kin.empty:
                        kin_path = out_dir / "endpoints_kinetics.csv"
                        kin.to_csv(kin_path, index=False)
                        artifacts["endpoints_kinetics_csv"] = str(kin_path)
                except Exception:
                    pass  # kinetics are supplementary; never fail a run for them
        if self.cfg.export.excel:
            xlsx_path = export_excel_workbook(timeseries_df, summary_df, out_dir, endpoints_df=endpoints_df)
            artifacts["excel_workbook"] = str(xlsx_path)
        if self.cfg.export.heatmaps:
            fig_path = save_trajectories_and_heatmaps(
                timeseries_df=timeseries_df,
                frame_width=meta.width,
                frame_height=meta.height,
                out_path=out_dir / "trajectories_and_heatmaps.png",
            )
            artifacts["trajectories_and_heatmaps"] = str(fig_path)
        if self.cfg.export.annotated_video and annotated_frames:
            vid_out = out_dir / "annotated_output.mp4"
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            writer = cv2.VideoWriter(str(vid_out), fourcc, meta.fps, (meta.width, meta.height))
            try:
                for af in annotated_frames:
                    self._check_cancelled()
                    writer.write(af)
            finally:
                writer.release()
            artifacts["annotated_video"] = str(vid_out)
        if self.cfg.export.json_summary:
            manifest = {
                "project_name": self.cfg.project.name,
                "video_path": str(meta.path),
                "fps": meta.fps,
                "pixels_per_mm": self.cfg.input.pixels_per_mm,
                "tracking_mode": "well_engine" if self.cfg.wells else "legacy_centroid",
                "total_tracked_observations": len(timeseries_df),
                "unique_tracks": int(summary_df["track_id"].nunique()) if not summary_df.empty else 0,
                "endpoints": int(len(endpoints_df)) if endpoints_df is not None else 0,
                "artifacts": artifacts,
            }
            json_path = export_json_summary(manifest, out_dir)
            artifacts["run_summary_json"] = str(json_path)

        return PipelineResult(
            output_dir=out_dir,
            timeseries_df=timeseries_df,
            summary_df=summary_df,
            artifacts=artifacts,
            endpoints_df=endpoints_df if endpoints_df is not None else pd.DataFrame(),
        )

    # -- endpoints -----------------------------------------------------------
    def _endpoint_params(self, meta=None):
        ep = self.cfg.endpoints
        px_per_cm = ep.pixels_per_cm or (self.cfg.input.pixels_per_mm * 10.0)
        return {
            "immobility_speed_mm_s": ep.immobility_speed_mm_s,
            "activity_bin_s": ep.activity_bin_s,
            "wall_normalized_distance": ep.wall_normalized_distance,
            "pixels_per_cm": px_per_cm,
            "fps_override": ep.fps_override or (meta.fps if meta is not None else 0.0),
            "immobility_threshold_cm_s": ep.immobility_threshold_cm_s,
            "rapid_threshold_cm_s": ep.rapid_threshold_cm_s,
            "immobility_threshold_bl_s": ep.immobility_threshold_bl_s,
            "rapid_threshold_bl_s": ep.rapid_threshold_bl_s,
            "body_length_cm": ep.body_length_cm,
            "use_body_length_scaling": ep.use_body_length_scaling,
            "speed_outlier_cm_s": ep.speed_outlier_cm_s,
            "view_type": ep.view_type,
            "division_rule": ep.division_rule,
            "center_x_pct": ep.center_x_pct,
            "center_y_pct": ep.center_y_pct,
            "arena_centers": dict(ep.arena_centers or {}),
        }

    def _compute_endpoints(self, timeseries_df, summary_df, meta, arenas_ctx) -> pd.DataFrame:
        if not self.cfg.endpoints.enabled:
            return pd.DataFrame()
        ep_cfg = self.cfg.endpoints
        px_per_cm = ep_cfg.pixels_per_cm or (self.cfg.input.pixels_per_mm * 10.0)
        ctx = EndpointContext(
            timeseries_df=timeseries_df,
            summary_df=summary_df,
            pixels_per_mm=px_per_cm / 10.0,
            fps=ep_cfg.fps_override or meta.fps,
            frame_width=meta.width,
            frame_height=meta.height,
            arenas=arenas_ctx,
            params=self._endpoint_params(meta),
            video_path=str(meta.path),
        )
        modules = self.cfg.endpoints.modules or None
        return compute_endpoints(ctx, enabled=modules)

    def _legacy_arenas(self, meta) -> Dict[int, Dict[str, Any]]:
        arenas: Dict[int, Dict[str, Any]] = {}
        for i, bbox in enumerate(self.cfg.input.arenas, start=1):
            x1, y1, x2, y2 = bbox
            arenas[i] = {
                "cx": (x1 + x2) / 2.0, "cy": (y1 + y2) / 2.0,
                "r": max(x2 - x1, y2 - y1) / 2.0, "shape": "rect",
                "ry": (y2 - y1) / 2.0,
            }
        return arenas

    # -- legacy centroid path -------------------------------------------------
    def _run_legacy(self, meta):
        detector = SpecimenDetector(self.cfg.detection)
        tracker = CentroidTracker(self.cfg.tracking)
        all_tracked_points: List[TrackedPoint] = []
        annotated_frames: List[Any] = []

        for frame_rec in iter_video_frames(
            video_path=meta.path,
            fps=meta.fps,
            chunk_seconds=self.cfg.input.chunk_seconds,
            max_frames=self.cfg.input.max_frames,
        ):
            self._check_cancelled()
            frame_detections: List[Detection] = []
            if self.cfg.input.arenas:
                for idx, bbox in enumerate(self.cfg.input.arenas, start=1):
                    crop_img, ox, oy = crop_arena(frame_rec.image, bbox)
                    frame_detections.extend(
                        detector.detect_in_region(crop_img, arena_id=idx, offset_x=ox, offset_y=oy)
                    )
            else:
                frame_detections.extend(
                    detector.detect_in_region(frame_rec.image, arena_id=1, offset_x=0, offset_y=0)
                )

            tracked_pts = tracker.update(
                detections=frame_detections,
                frame_idx=frame_rec.frame_idx,
                timestamp_s=frame_rec.timestamp_s,
                chunk_idx=frame_rec.chunk_idx,
            )
            all_tracked_points.extend(tracked_pts)

            frame_done = frame_rec.frame_idx + 1
            self._progress(
                frame_done, self._frame_total(meta),
                self._frame_message(
                    frame_done, self._frame_total(meta),
                    f"{len(tracked_pts)} tracked, {len(frame_detections)} detected"),
            )
            if self.cfg.export.annotated_video:
                trails = tracker.get_trails(max_points=25)
                from dataclasses import asdict as _asdict

                annotated_frames.append(draw_annotations(
                    frame_rec.image, tracked_pts, trails, overlay=_asdict(self.cfg.overlay)))

        timeseries_df = compute_timeseries_metrics(
            points=all_tracked_points,
            pixels_per_mm=self.cfg.input.pixels_per_mm,
            fps=meta.fps,
        )
        return timeseries_df, annotated_frames

    # -- well-engine path -------------------------------------------------------
    def _run_engine(self, meta):
        from annelitrack.engine import PolychaeteTrackerEngine
        from annelitrack.roi import WellROI
        from annelitrack.segmentation import SegmentationConfig

        cfg = self.cfg
        proc_w = cfg.engine.proc_w or min(meta.width, 480)
        if cfg.engine.proc_h:
            proc_h = cfg.engine.proc_h
        else:
            proc_h = max(120, int(round(proc_w * meta.height / max(1, meta.width))))

        # Wells are authored in cfg.engine.proc_w/proc_h coordinates (as drawn
        # in the GUI); rescale if the actual processing size differs.
        wells: List[WellROI] = []
        authored_w = cfg.engine.proc_w or proc_w
        authored_h = cfg.engine.proc_h or proc_h
        sx_auth, sy_auth = proc_w / max(1, authored_w), proc_h / max(1, authored_h)
        for w in cfg.wells:
            wells.append(w.scaled(sx_auth, sy_auth) if (sx_auth != 1.0 or sy_auth != 1.0) else w)

        seg_cfg = SegmentationConfig(
            method=cfg.segmentation.method,
            threshold=cfg.segmentation.threshold,
            contrast_mode=cfg.segmentation.contrast_mode,
            signed_polarity=cfg.segmentation.signed_polarity,
            intensity_min=cfg.segmentation.intensity_min,
            intensity_max=cfg.segmentation.intensity_max,
            adaptive_block_size=cfg.segmentation.adaptive_block_size,
            adaptive_c=cfg.segmentation.adaptive_c,
            otsu_bias=cfg.segmentation.otsu_bias,
            erode_px=cfg.segmentation.erode_px,
            dilate_px=cfg.segmentation.dilate_px,
            morph_iters=cfg.segmentation.morph_iters,
            watershed_split=cfg.segmentation.watershed_split,
            min_area_px=cfg.segmentation.min_area_px,
            max_area_px=cfg.segmentation.max_area_px,
        )
        engine = PolychaeteTrackerEngine(
            proc_w=proc_w,
            proc_h=proc_h,
            segmentation=seg_cfg,
            kalman_gain=cfg.spine.kalman_gain,
            n_spine_points=cfg.spine.n_points,
            spur_prune_px=cfg.spine.spur_prune_px,
            bg_enabled=cfg.background.enabled,
            bg_method=cfg.background.method,
            bg_sample_count=cfg.background.sample_count,
            bg_custom_path=cfg.background.custom_path or None,
            expected_worms_per_tank=cfg.segmentation.expected_worms_per_tank,
        )
        engine.set_wells(wells)
        if cfg.background.enabled:
            self._progress(0, self._frame_total(meta),
                           "Building background model…", force=True)

            def _bg_progress(done, total):
                self._check_cancelled()
                if total:
                    self._progress(done, self._frame_total(meta),
                                   f"Building background model… ({done}/{total})")

            engine.build_background_model(str(meta.path), progress_cb=_bg_progress)  # falls back to blur if it fails
            self._check_cancelled()
            self._progress(0, self._frame_total(meta),
                           "Background model ready — tracking frames…", force=True)

        sx = meta.width / max(1, proc_w)   # proc px -> original px
        sy = meta.height / max(1, proc_h)
        s_avg = 0.5 * (sx + sy)

        records: List[dict] = []
        annotated_frames: List[Any] = []
        trails: Dict[int, deque] = {w.well_id: deque(maxlen=4000) for w in wells}

        for frame_rec in iter_video_frames(
            video_path=meta.path,
            fps=meta.fps,
            chunk_seconds=cfg.input.chunk_seconds,
            max_frames=cfg.input.max_frames,
        ):
            self._check_cancelled()
            dt = 1.0 / max(1.0, meta.fps)
            _proc, results = engine.process_frame(
                frame_rec.image, dt=dt,
                include_mask=cfg.export.annotated_video and cfg.overlay.show_mask,
            )
            res_by_well = {r.well_id: r for r in results if r is not None}
            for well in wells:
                r = res_by_well.get(well.well_id)
                if r is None:
                    continue
                trail = trails.setdefault(well.well_id, deque(maxlen=4000))
                if not trail or np.hypot(r.mid_x - trail[-1][0], r.mid_y - trail[-1][1]) >= 0.6:
                    trail.append((r.mid_x, r.mid_y))

                spine = r.spine
                rec: Dict[str, Any] = {
                    "frame_idx": frame_rec.frame_idx,
                    "timestamp_s": round(frame_rec.timestamp_s, 4),
                    "chunk_idx": frame_rec.chunk_idx,
                    "arena_id": well.well_id,
                    "track_id": well.well_id,
                    "centroid_x_px": round(r.mid_x * sx, 3),
                    "centroid_y_px": round(r.mid_y * sy, 3),
                    "area_px": round(r.area_px * sx * sy, 2),
                    "confidence": 0.95,
                    "bbox": [
                        int(np.min(spine[:, 0]) * sx), int(np.min(spine[:, 1]) * sy),
                        int(np.max(spine[:, 0]) * sx) + 1, int(np.max(spine[:, 1]) * sy) + 1,
                    ],
                    "head_x_px": round(r.head_x * sx, 3),
                    "head_y_px": round(r.head_y * sy, 3),
                    "tail_x_px": round(r.tail_x * sx, 3),
                    "tail_y_px": round(r.tail_y * sy, 3),
                    "naive_x_px": round(r.naive_centroid[0] * sx, 3),
                    "naive_y_px": round(r.naive_centroid[1] * sy, 3),
                    "body_length_px": round(r.body_length_px * s_avg, 3),
                    "mean_curvature": round(r.mean_curvature / s_avg, 6),
                    "thigmotaxis_pct": round(r.thigmotaxis_pct, 3),
                    "straightness": round(r.straightness, 4),
                    "is_coiled": int(r.is_coiled),
                    "blob_count": int(r.blob_count),
                }
                for k in range(len(spine)):
                    rec[f"spine_{k:02d}_x_px"] = round(float(spine[k, 0] * sx), 3)
                    rec[f"spine_{k:02d}_y_px"] = round(float(spine[k, 1] * sy), 3)
                records.append(rec)

            frame_done = frame_rec.frame_idx + 1
            detected = len(res_by_well)
            self._progress(
                frame_done, self._frame_total(meta),
                self._frame_message(
                    frame_done, self._frame_total(meta),
                    f"detected in {detected}/{len(wells)} tank(s), {len(records)} observations so far"),
            )
            if cfg.export.annotated_video:
                from dataclasses import asdict as _asdict

                annotated_frames.append(
                    engine.render_overlays_on_frame(
                        base_bgr=frame_rec.image,
                        results=results,
                        trajectories=trails,
                        frame_idx=frame_rec.frame_idx,
                        overlay=_asdict(cfg.overlay),
                    )
                )

        timeseries_df = pd.DataFrame(records)
        if not timeseries_df.empty:
            timeseries_df = add_tracking_derived_columns(timeseries_df, cfg.input.pixels_per_mm, meta.fps)

        arenas_ctx = {
            w.well_id: {
                "cx": w.cx * sx, "cy": w.cy * sy,
                "r": w.half_w * sx, "shape": w.shape,
                "ry": w.half_h * sy,
            }
            for w in wells
        }
        return timeseries_df, annotated_frames, arenas_ctx
