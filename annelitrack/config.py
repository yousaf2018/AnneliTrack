"""Configuration loading and validation for AnneliTrack."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
import yaml


@dataclass
class ProjectConfig:
    name: str = "anneli_experiment"
    output_dir: str = "outputs/run_01"


@dataclass
class InputConfig:
    video_path: str = "data/raw_videos/sample_worm.mp4"
    fps: Optional[float] = None
    pixels_per_mm: float = 1.0
    chunk_seconds: float = 0.0
    max_frames: int = 0
    arenas: List[List[int]] = field(default_factory=list)


@dataclass
class DetectionConfig:
    method: str = "background_subtractor"
    confidence_threshold: float = 0.40
    min_area_px: int = 60
    max_area_px: int = 30000
    blur_kernel: int = 5
    history: int = 200
    var_threshold: float = 16.0


@dataclass
class TrackingConfig:
    max_distance_px: float = 65.0
    max_missing_frames: int = 10


@dataclass
class ExportConfig:
    excel: bool = True
    csv: bool = True
    json_summary: bool = True
    annotated_video: bool = True
    heatmaps: bool = True


@dataclass
class BackgroundConfig:
    """idtracker.ai-style static background model (engine path)."""

    enabled: bool = True
    method: str = "median"  # median | mean | max | min | custom_image
    sample_count: int = 50
    custom_path: str = ""


@dataclass
class ThresholdConfig:
    """Multi-method thresholding + blob dissection (engine path)."""

    method: str = "abs_diff"  # abs_diff | signed_diff | dual_range | adaptive_gaussian | otsu
    threshold: int = 18
    contrast_mode: str = "auto"  # auto | dark | bright
    signed_polarity: str = "dark"  # dark | bright
    intensity_min: int = 0
    intensity_max: int = 120
    adaptive_block_size: int = 31
    adaptive_c: int = 5
    otsu_bias: int = 0
    erode_px: int = 0
    dilate_px: int = 1
    morph_iters: int = 1
    watershed_split: bool = True
    min_area_px: int = 25
    max_area_px: int = 25000
    expected_worms_per_tank: int = 1


@dataclass
class SpineConfig:
    """Spine extraction + Kalman smoothing (engine path)."""

    n_points: int = 21
    spur_prune_px: float = 6.0
    kalman_gain: float = 0.65


@dataclass
class EngineConfig:
    """Processing resolution for the well engine. 0 = auto (cap width)."""

    proc_w: int = 0
    proc_h: int = 0


@dataclass
class EndpointsConfig:
    """Post-tracking endpoint extraction (see annelitrack.endpoints)."""

    enabled: bool = True
    modules: List[str] = field(default_factory=list)  # empty = all registered
    immobility_speed_mm_s: float = 0.05
    activity_bin_s: float = 10.0
    wall_normalized_distance: float = 0.80
    # Behavioral-state calibration/classification (behavioral module). 0 = unset.
    pixels_per_cm: float = 0.0  # 0 = derive from input.pixels_per_mm (x10)
    fps_override: float = 0.0  # 0 = use the video's fps
    immobility_threshold_cm_s: float = 0.1
    rapid_threshold_cm_s: float = 3.0
    immobility_threshold_bl_s: float = 0.05
    rapid_threshold_bl_s: float = 1.0
    body_length_cm: float = 3.0  # fallback when a track has no measured body length
    use_body_length_scaling: bool = True
    export_kinetics: bool = True
    speed_outlier_cm_s: float = 50.0
    view_type: str = "Top / Dorsal View"
    division_rule: str = "Horizontal Split (Y < Center is Zone A)"
    center_x_pct: float = 50.0  # global zone-division center (% of arena)
    center_y_pct: float = 50.0
    # Per-arena division centers: {"1": [cx_pct, cy_pct], ...}
    arena_centers: Dict[str, List[float]] = field(default_factory=dict)


@dataclass
class OverlayConfig:
    """Annotated-video overlay: what is drawn, in which colors, how thick.

    ROI (tank) outlines are OFF by default so the final annotated video is
    clean; the tank number + unique animal ID label is drawn per animal.
    Colors are OpenCV BGR triples ``[B, G, R]`` (0-255). The special
    trajectory color ``[0, 0, 0]`` means "cycle the per-tank palette".
    Label template placeholders: ``{tank}``, ``{animal}``, ``{track}``,
    ``{frame}``, ``{frame_total}`` (unknown placeholders stay literal).
    """

    show_wells: bool = False  # tank ROI outlines on the annotated video
    show_spine: bool = True
    show_centroid: bool = True
    show_head_tail: bool = True
    show_trajectory: bool = True
    show_mask: bool = False  # segmentation mask overlay
    show_naive_centroid: bool = False
    show_labels: bool = True  # tank number + unique animal ID text
    label_template: str = "Tank {tank} - Animal {animal}"
    show_frame_hud: bool = False  # "Frame n/total" corner text

    spine_color: List[int] = field(default_factory=lambda: [212, 182, 6])
    spine_coiled_color: List[int] = field(default_factory=lambda: [94, 63, 244])
    centroid_color: List[int] = field(default_factory=lambda: [36, 191, 251])
    head_color: List[int] = field(default_factory=lambda: [129, 185, 16])
    tail_color: List[int] = field(default_factory=lambda: [220, 120, 40])
    trajectory_color: List[int] = field(default_factory=lambda: [0, 0, 0])
    well_color: List[int] = field(default_factory=lambda: [11, 158, 245])
    mask_color: List[int] = field(default_factory=lambda: [129, 185, 16])
    naive_color: List[int] = field(default_factory=lambda: [94, 63, 244])
    label_color: List[int] = field(default_factory=lambda: [255, 255, 255])
    label_bg_color: List[int] = field(default_factory=lambda: [15, 23, 42])
    hud_color: List[int] = field(default_factory=lambda: [248, 250, 252])

    spine_thickness: int = 2
    trajectory_thickness: int = 2
    well_thickness: int = 2
    naive_thickness: int = 1
    centroid_radius: int = 4
    endpoint_radius: int = 4
    label_font_scale: float = 0.5
    label_thickness: int = 2
    mask_alpha: float = 0.38

    def validate(self) -> None:
        color_fields = (
            "spine_color", "spine_coiled_color", "centroid_color", "head_color",
            "tail_color", "trajectory_color", "well_color", "mask_color",
            "naive_color", "label_color", "label_bg_color", "hud_color",
        )
        for name in color_fields:
            col = getattr(self, name)
            if (not isinstance(col, (list, tuple)) or len(col) != 3
                    or any(not isinstance(v, (int, float)) or v < 0 or v > 255 for v in col)):
                raise ValueError(f"overlay.{name} must be a [B, G, R] triple within 0-255.")
        for name in ("spine_thickness", "trajectory_thickness", "well_thickness",
                     "naive_thickness", "centroid_radius", "endpoint_radius",
                     "label_thickness"):
            if int(getattr(self, name)) < 1:
                raise ValueError(f"overlay.{name} must be at least 1.")
        if self.label_font_scale <= 0:
            raise ValueError("overlay.label_font_scale must be greater than 0.")
        if not (0.0 <= float(self.mask_alpha) <= 1.0):
            raise ValueError("overlay.mask_alpha must be within 0-1.")


@dataclass
class AppConfig:
    project: ProjectConfig = field(default_factory=ProjectConfig)
    input: InputConfig = field(default_factory=InputConfig)
    detection: DetectionConfig = field(default_factory=DetectionConfig)
    tracking: TrackingConfig = field(default_factory=TrackingConfig)
    export: ExportConfig = field(default_factory=ExportConfig)
    background: BackgroundConfig = field(default_factory=BackgroundConfig)
    segmentation: ThresholdConfig = field(default_factory=ThresholdConfig)
    spine: SpineConfig = field(default_factory=SpineConfig)
    engine: EngineConfig = field(default_factory=EngineConfig)
    endpoints: EndpointsConfig = field(default_factory=EndpointsConfig)
    overlay: OverlayConfig = field(default_factory=OverlayConfig)
    # Tank/well ROIs in engine processing coordinates. When non-empty the
    # pipeline runs the background/spine/Kalman well engine instead of the
    # legacy centroid pipeline.
    wells: List = field(default_factory=list)

    def validate(self) -> None:
        if self.input.pixels_per_mm <= 0:
            raise ValueError("input.pixels_per_mm must be greater than 0.")
        if self.detection.min_area_px < 1:
            raise ValueError("detection.min_area_px must be at least 1.")
        if self.detection.max_area_px < self.detection.min_area_px:
            raise ValueError("detection.max_area_px must be >= detection.min_area_px.")
        if self.tracking.max_distance_px <= 0:
            raise ValueError("tracking.max_distance_px must be greater than 0.")
        if self.tracking.max_missing_frames < 0:
            raise ValueError("tracking.max_missing_frames must be >= 0.")
        if self.background.method not in ("median", "mean", "max", "min", "custom_image"):
            raise ValueError(f"background.method invalid: {self.background.method!r}")
        if self.segmentation.method not in (
            "abs_diff", "signed_diff", "dual_range", "adaptive_gaussian", "otsu",
        ):
            raise ValueError(f"segmentation.method invalid: {self.segmentation.method!r}")
        if self.segmentation.min_area_px < 1 or self.segmentation.max_area_px < self.segmentation.min_area_px:
            raise ValueError("segmentation.min_area_px/max_area_px invalid.")
        if not (0.05 <= self.spine.kalman_gain <= 0.99):
            raise ValueError("spine.kalman_gain must be between 0.05 and 0.99.")
        if self.spine.n_points < 5:
            raise ValueError("spine.n_points must be at least 5.")
        self.overlay.validate()
        ep = self.endpoints
        if ep.pixels_per_cm < 0 or ep.fps_override < 0:
            raise ValueError("endpoints.pixels_per_cm/fps_override must be >= 0 (0 = auto).")
        if not (0.0 <= ep.immobility_threshold_cm_s < ep.rapid_threshold_cm_s):
            raise ValueError("endpoints thresholds must satisfy 0 <= immobility < rapid (cm/s).")
        if not (0.0 <= ep.immobility_threshold_bl_s < ep.rapid_threshold_bl_s):
            raise ValueError("endpoints thresholds must satisfy 0 <= immobility < rapid (BL/s).")
        if ep.use_body_length_scaling and ep.body_length_cm <= 0:
            raise ValueError("endpoints.body_length_cm must be > 0 when BL scaling is enabled.")
        if ep.speed_outlier_cm_s <= 0:
            raise ValueError("endpoints.speed_outlier_cm_s must be > 0.")
        if not (0.0 <= ep.center_x_pct <= 100.0 and 0.0 <= ep.center_y_pct <= 100.0):
            raise ValueError("endpoints center percentages must be within 0-100.")
        for arena_id, center in (ep.arena_centers or {}).items():
            if not center or len(center) != 2:
                raise ValueError(f"endpoints.arena_centers[{arena_id!r}] must be [cx_pct, cy_pct].")


def _merge_dataclass(dc_cls: type, raw: Optional[Dict[str, Any]]) -> Any:
    if not raw:
        return dc_cls()
    valid_fields = {f.name for f in dc_cls.__dataclass_fields__.values()}
    filtered = {k: v for k, v in raw.items() if k in valid_fields}
    return dc_cls(**filtered)


def load_config(config_path: str | Path) -> AppConfig:
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")

    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    cfg = AppConfig(
        project=_merge_dataclass(ProjectConfig, data.get("project")),
        input=_merge_dataclass(InputConfig, data.get("input")),
        detection=_merge_dataclass(DetectionConfig, data.get("detection")),
        tracking=_merge_dataclass(TrackingConfig, data.get("tracking")),
        export=_merge_dataclass(ExportConfig, data.get("export")),
        background=_merge_dataclass(BackgroundConfig, data.get("background")),
        segmentation=_merge_dataclass(ThresholdConfig, data.get("segmentation")),
        spine=_merge_dataclass(SpineConfig, data.get("spine")),
        engine=_merge_dataclass(EngineConfig, data.get("engine")),
        endpoints=_merge_dataclass(EndpointsConfig, data.get("endpoints")),
        overlay=_merge_dataclass(OverlayConfig, data.get("overlay")),
        wells=_load_wells(data.get("wells")),
    )
    cfg.validate()
    return cfg


def _load_wells(raw: Optional[List[Any]]) -> List:
    if not raw:
        return []
    from annelitrack.roi import WellROI

    return [WellROI.from_dict(w) for w in raw]


def save_config(cfg: AppConfig, config_path: str | Path) -> Path:
    """Write an AppConfig back to YAML (used by the GUI 'Save Config')."""
    from dataclasses import asdict as _asdict

    data = {
        "project": _asdict(cfg.project),
        "input": _asdict(cfg.input),
        "detection": _asdict(cfg.detection),
        "tracking": _asdict(cfg.tracking),
        "export": _asdict(cfg.export),
        "background": _asdict(cfg.background),
        "segmentation": _asdict(cfg.segmentation),
        "spine": _asdict(cfg.spine),
        "engine": _asdict(cfg.engine),
        "endpoints": _asdict(cfg.endpoints),
        "overlay": _asdict(cfg.overlay),
        "wells": [w.to_dict() if hasattr(w, "to_dict") else dict(w) for w in cfg.wells],
    }
    path = Path(config_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, sort_keys=False)
    return path
