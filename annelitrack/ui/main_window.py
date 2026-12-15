"""AnneliTrack professional desktop window (PyQt6).

Layout follows the validated reference workflow:
  * Left:   experiment preset (save/load JSON) + video playlist + batch export
  * Center: interactive ROI canvas + playback + overlay toggles
  * Right:  tabbed panels — Segmentation (background + thresholding),
            Spine & Kalman, Tank ROIs (grid/geometry/scale), Endpoints, Telemetry

All tracking maths lives in the headless core (``annelitrack.engine`` etc.);
this window only collects parameters and visualizes results.
"""

from __future__ import annotations

import json
import math
import os
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import cv2
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from annelitrack.config import AppConfig, OverlayConfig
from annelitrack.engine import PolychaeteTrackerEngine, WellTrackingResult
from annelitrack.endpoints import available_endpoints
from annelitrack.roi import WellROI, load_rois, make_grid_rois, save_rois
from annelitrack.ui.calibration_dialog import PixelCmCalibrationDialog
from annelitrack.ui.canvas import TrackingCanvasWidget
from annelitrack.ui.division_preview import DivisionPreviewWidget, bgr_to_pixmap
from annelitrack.ui.splash import load_logo_pixmap
from annelitrack.ui.workers import BatchExportThread, BgBuildThread, EndpointsExtractionThread

APP_QSS = """
QMainWindow, QWidget { background: #f1f5f9; color: #0f172a; font-size: 12px; }
QGroupBox { font-weight: bold; border: 1px solid #cbd5e1; border-radius: 6px; margin-top: 10px; padding-top: 10px; background: #ffffff; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
QPushButton { background: #e2e8f0; border: 1px solid #94a3b8; border-radius: 5px; padding: 5px 10px; }
QPushButton:hover { background: #cbd5e1; }
QPushButton:checked { background: #0284c7; color: white; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: #ffffff; border: 1px solid #94a3b8; border-radius: 4px; padding: 2px; }
QListWidget { background: #ffffff; border: 1px solid #94a3b8; border-radius: 4px; }
"""


class AnneliTrackWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AnneliTrack — Professional Animal Tracking Studio")
        # The window is shown maximized by main() (full width/height); the
        # resize below is only a sane fallback size for non-maximized state.
        self.setMinimumSize(1180, 680)
        self.resize(1540, 920)
        try:
            _logo = load_logo_pixmap(max_width=256)
            if _logo is not None and not _logo.isNull():
                self.setWindowIcon(QIcon(_logo))
        except Exception:
            pass  # a missing icon must never block startup

        self.engine = PolychaeteTrackerEngine(proc_w=480, proc_h=360)
        self.video_paths: List[str] = []
        self.current_video_path: Optional[str] = None
        self.cap: Optional[cv2.VideoCapture] = None
        self.video_fps = 30.0
        self.total_frames = 0
        self.is_playing = False
        self._bg_thread: Optional[BgBuildThread] = None
        self._export_thread: Optional[BatchExportThread] = None
        self._ep_thread: Optional[EndpointsExtractionThread] = None
        self.ep_arena_centers: Dict[int, tuple] = {}
        self._ep_preview_tick = 0
        self._last_frame_bgr = None
        self.trajectories: Dict[int, deque] = {}
        self.well_px_per_cm: Dict[int, float] = {}
        self.default_px_per_cm: Optional[float] = None

        self._build_ui()
        self._generate_grid_tanks(2, 3, "circle")
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_timer_tick)
        self._timer.start(33)

    # ======================================================================
    # UI construction
    # ======================================================================
    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)  # panels shrink + scroll, never vanish/crush
        root.addWidget(splitter)
        splitter.addWidget(self._build_left_panel())
        splitter.addWidget(self._build_center_panel())
        splitter.addWidget(self._build_right_panel())
        # Proportions of the available screen: left & right fixed-ish widths,
        # the canvas takes everything else (full width/height when maximized).
        try:
            avail_w = self.screen().availableGeometry().width() if self.screen() else 1600
        except Exception:
            avail_w = 1600
        left_w = max(280, min(340, int(avail_w * 0.19)))
        right_w = max(380, min(470, int(avail_w * 0.27)))
        center_w = max(480, avail_w - left_w - right_w)
        splitter.setSizes([left_w, center_w, right_w])
        self.splitter = splitter
        self.statusBar().showMessage("Ready — add a video to the playlist to begin.")

    def _scroll(self, widget: QWidget, min_width: int = 260) -> QScrollArea:
        """Scroll area that always shows scrollbars when content overflows.

        Side panels keep a minimum content width so forms/labels are never
        crushed into unreadable slivers on smaller windows — they scroll
        instead (this is what prevents layout blow-ups/crashes on resize).
        """
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        if min_width:
            widget.setMinimumWidth(min_width)
        area.setWidget(widget)
        return area

    def _build_left_panel(self) -> QScrollArea:
        panel = QWidget()
        panel.setMinimumWidth(272)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(6, 6, 6, 6)

        # Brand header: project logo (white background) on a white card.
        # Fully guarded — a missing/corrupt logo shows the app name instead.
        try:
            logo = load_logo_pixmap(max_width=228)
        except Exception:
            logo = None
        if logo is not None and not logo.isNull():
            logo_label = QLabel()
            logo_label.setPixmap(logo)
            logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            logo_label.setStyleSheet("background:#ffffff;border:1px solid #cbd5e1;border-radius:8px;padding:6px;")
            lay.addWidget(logo_label)
        else:
            brand = QLabel("AnneliTrack")
            brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
            brand.setStyleSheet("font-size:20px;font-weight:bold;color:#0284c7;background:#ffffff;"
                                "border:1px solid #cbd5e1;border-radius:8px;padding:10px;")
            lay.addWidget(brand)
        lay.addWidget(QLabel("Professional Animal Tracking Studio"))
        self.btn_help_tour = QPushButton("Help & Guided Tour…")
        self.btn_help_tour.setStyleSheet("background-color:#0f766e;color:white;font-weight:bold;padding:6px;")
        self.btn_help_tour.setToolTip("Step-by-step guided tour with arrows pointing at every control, "
                                      "plus detailed text for each module. Skip Training in the tour "
                                      "turns the automatic first-run tour off permanently.")
        self.btn_help_tour.clicked.connect(self._on_help_clicked)
        lay.addWidget(self.btn_help_tour)

        grp = QGroupBox("Experiment Configuration Preset")
        gl = QVBoxLayout(grp)
        self.txt_exp_name = QLineEdit("AnneliTrack_Experiment")
        gl.addWidget(self.txt_exp_name)
        row = QHBoxLayout()
        self.btn_save_preset = QPushButton("Save Config")
        self.btn_save_preset.setStyleSheet("background-color:#2563eb;color:white;font-weight:bold;")
        self.btn_load_preset = QPushButton("Load Config")
        self.btn_load_preset.setStyleSheet("background-color:#0284c7;color:white;font-weight:bold;")
        self.btn_save_preset.clicked.connect(self._on_save_preset)
        self.btn_load_preset.clicked.connect(self._on_load_preset)
        row.addWidget(self.btn_save_preset); row.addWidget(self.btn_load_preset)
        gl.addLayout(row)
        gl.addWidget(QLabel("Preset = engine params + tank ROIs + scale + endpoint modules (JSON)."))
        lay.addWidget(grp)

        lay.addWidget(QLabel("Raw Videos Batch Queue"))
        brow = QHBoxLayout()
        self.btn_add_videos = QPushButton("+ Add Videos")
        self.btn_add_videos.clicked.connect(self._on_add_videos)
        self.btn_clear_videos = QPushButton("Clear")
        self.btn_clear_videos.clicked.connect(self._on_clear_videos)
        brow.addWidget(self.btn_add_videos); brow.addWidget(self.btn_clear_videos)
        lay.addLayout(brow)
        self.video_list = QListWidget()
        self.video_list.setMinimumHeight(120)  # playlist stays usable at any window height
        self.video_list.setSelectionBehavior(QListWidget.SelectionBehavior.SelectRows)
        self.video_list.itemDoubleClicked.connect(self._on_video_selected)
        lay.addWidget(self.video_list)

        grp2 = QGroupBox("Batch Export")
        f2 = QFormLayout(grp2)
        self.chk_export_mp4 = QCheckBox("Export annotated MP4")
        self.chk_export_mp4.setChecked(True)
        self.chk_export_endpoints = QCheckBox("Export endpoints (CSV + Excel sheet)")
        self.chk_export_endpoints.setChecked(True)
        f2.addRow(self.chk_export_mp4)
        f2.addRow(self.chk_export_endpoints)
        lay.addWidget(grp2)

        self.btn_fast_export = QPushButton("Batch Export All (MP4 · CSV · Traj · Heat · Endpoints)")
        self.btn_fast_export.setStyleSheet("background-color:#059669;color:white;font-weight:bold;padding:7px;")
        self.btn_fast_export.clicked.connect(self._on_batch_clicked)
        lay.addWidget(self.btn_fast_export)
        self.prog_export = QProgressBar()
        self.prog_export.setVisible(False)
        lay.addWidget(self.prog_export)
        self.lbl_export_frame = QLabel("")
        self.lbl_export_frame.setWordWrap(True)
        self.lbl_export_frame.setVisible(False)
        lay.addWidget(self.lbl_export_frame)
        self.prog_frames = QProgressBar()
        self.prog_frames.setVisible(False)
        self.prog_frames.setFormat("Frame %v / %m (%p%)")
        lay.addWidget(self.prog_frames)
        self.lbl_status = QLabel("Status: Ready")
        self.lbl_status.setWordWrap(True)
        lay.addWidget(self.lbl_status)
        lay.addStretch(1)
        return self._scroll(panel)

    def _build_center_panel(self) -> QWidget:
        panel = QWidget()
        panel.setMinimumWidth(520)  # canvas area scrolls/squeezes gracefully below this via window min size
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(6, 6, 6, 6)

        toolbar = QHBoxLayout()
        self.btn_draw_circle = QPushButton("+ Circle ROI"); self.btn_draw_circle.setCheckable(True)
        self.btn_draw_circle.clicked.connect(lambda: self._set_mode("draw_circle"))
        self.btn_draw_rect = QPushButton("+ Rectangle ROI"); self.btn_draw_rect.setCheckable(True)
        self.btn_draw_rect.clicked.connect(lambda: self._set_mode("draw_rect"))
        self.btn_edit_roi = QPushButton("Move / Resize"); self.btn_edit_roi.setCheckable(True); self.btn_edit_roi.setChecked(True)
        self.btn_edit_roi.clicked.connect(lambda: self._set_mode("edit"))
        self.btn_del_roi = QPushButton("Delete Tank"); self.btn_del_roi.clicked.connect(self._on_delete_roi)
        self.btn_save_rois = QPushButton("Save ROIs"); self.btn_save_rois.clicked.connect(self._on_save_rois)
        self.btn_load_rois = QPushButton("Load ROIs"); self.btn_load_rois.clicked.connect(self._on_load_rois)
        for b in (self.btn_draw_circle, self.btn_draw_rect, self.btn_edit_roi,
                  self.btn_del_roi, self.btn_save_rois, self.btn_load_rois):
            toolbar.addWidget(b)
        self.lbl_blob_badge = QLabel("Blobs: 0 / 0")
        self.lbl_blob_badge.setStyleSheet("background-color:#1e293b;color:#f8fafc;font-weight:bold;padding:3px 8px;border-radius:4px;")
        toolbar.addWidget(self.lbl_blob_badge)
        lay.addLayout(toolbar)

        self.canvas = TrackingCanvasWidget(self.engine)
        self.canvas.rois_changed.connect(self._on_rois_changed)
        self.canvas.well_selected.connect(self._on_well_selected)
        lay.addWidget(self.canvas, stretch=1)

        play = QHBoxLayout()
        self.btn_play_pause = QPushButton("Play"); self.btn_play_pause.clicked.connect(self._toggle_play)
        self.btn_step = QPushButton("Step ›"); self.btn_step.clicked.connect(self._step_frame)
        self.slider_seek = QSlider(Qt.Orientation.Horizontal)
        self.slider_seek.setMaximum(100)
        self.slider_seek.sliderMoved.connect(self._on_seek)
        self.lbl_frame_info = QLabel("Frame: 0 / 0")
        play.addWidget(self.btn_play_pause); play.addWidget(self.btn_step)
        play.addWidget(self.slider_seek, stretch=1); play.addWidget(self.lbl_frame_info)
        lay.addLayout(play)

        overlays = QHBoxLayout()
        self.chk_spine = QCheckBox("Spine"); self.chk_spine.setChecked(True)
        self.chk_centroid = QCheckBox("Centroid"); self.chk_centroid.setChecked(True)
        self.chk_traj = QCheckBox("Trajectory"); self.chk_traj.setChecked(True)
        self.chk_mask = QCheckBox("Blob Mask")
        self.chk_naive = QCheckBox("Naive Centroid")
        self.chk_wells = QCheckBox("Tank ROIs"); self.chk_wells.setChecked(True)
        for c, attr in ((self.chk_spine, "show_spine"), (self.chk_centroid, "show_centroid"),
                        (self.chk_traj, "show_trajectory"),
                        (self.chk_mask, "show_mask"), (self.chk_naive, "show_naive"), (self.chk_wells, "show_wells")):
            c.toggled.connect(lambda v, a=attr: self._set_overlay(a, v))
            overlays.addWidget(c)
        btn_clear = QPushButton("Clear Trails"); btn_clear.clicked.connect(self._clear_trails)
        overlays.addWidget(btn_clear)
        lay.addLayout(overlays)
        return panel

    def _build_right_panel(self) -> QTabWidget:
        tabs = QTabWidget()
        self.tabs_right = tabs  # the guided tour activates tabs through this
        tabs.addTab(self._scroll(self._segmentation_tab()), "Segmentation")
        tabs.addTab(self._scroll(self._spine_tab()), "Spine & Kalman")
        tabs.addTab(self._scroll(self._roi_tab()), "Tank ROIs")
        tabs.addTab(self._scroll(self._endpoints_tab()), "Endpoints")
        tabs.addTab(self._scroll(self._telemetry_tab(), min_width=0), "Telemetry")
        return tabs

    # -- Segmentation tab ---------------------------------------------------
    def _segmentation_tab(self) -> QWidget:
        panel = QWidget(); lay = QVBoxLayout(panel)
        form = QFormLayout()

        grp_bg = QGroupBox("Background Subtraction (idtracker-style)")
        fbg = QFormLayout(grp_bg)
        self.chk_bg_enable = QCheckBox("Enable Background Subtraction"); self.chk_bg_enable.setChecked(True)
        self.chk_bg_enable.toggled.connect(self._on_bg_toggled)
        self.combo_bg_method = QComboBox(); self.combo_bg_method.addItems(["median", "mean", "max", "min", "custom_image"])
        self.combo_bg_method.currentTextChanged.connect(self._on_bg_method_changed)
        self.spin_bg_samples = QSpinBox(); self.spin_bg_samples.setRange(5, 300); self.spin_bg_samples.setValue(50)
        brow = QHBoxLayout()
        self.btn_rebuild_bg = QPushButton("Recompute BG"); self.btn_rebuild_bg.setStyleSheet("background-color:#4f46e5;color:white;font-weight:bold;")
        self.btn_rebuild_bg.clicked.connect(self._start_bg_build)
        self.btn_load_bg = QPushButton("Load BG Img"); self.btn_load_bg.clicked.connect(self._on_load_bg_image)
        self.btn_save_bg = QPushButton("Save BG PNG"); self.btn_save_bg.clicked.connect(self._on_save_bg_image)
        for b in (self.btn_rebuild_bg, self.btn_load_bg, self.btn_save_bg):
            brow.addWidget(b)
        fbg.addRow(self.chk_bg_enable); fbg.addRow("BG Statistic:", self.combo_bg_method)
        fbg.addRow("Sample Frames:", self.spin_bg_samples); fbg.addRow(brow)
        lay.addWidget(grp_bg)

        grp_th = QGroupBox("Thresholding & Blob Dissection")
        fth = QFormLayout(grp_th)
        self.combo_thresh = QComboBox(); self.combo_thresh.addItems(
            ["abs_diff", "signed_diff", "dual_range", "adaptive_gaussian", "otsu"])
        self.combo_thresh.currentTextChanged.connect(lambda v: self._engine_param("method", v))
        self.spin_threshold = QSpinBox(); self.spin_threshold.setRange(1, 250); self.spin_threshold.setValue(18)
        self.spin_threshold.valueChanged.connect(lambda v: self._engine_param("threshold", int(v)))
        self.combo_polarity = QComboBox(); self.combo_polarity.addItems(["dark", "bright"])
        self.combo_polarity.currentTextChanged.connect(lambda v: self._engine_param("signed_polarity", v))
        self.combo_contrast = QComboBox(); self.combo_contrast.addItems(["auto", "dark", "bright"])
        self.combo_contrast.currentTextChanged.connect(lambda v: self._engine_param("contrast_mode", v))
        self.spin_int_min = QSpinBox(); self.spin_int_min.setRange(0, 255)
        self.spin_int_min.valueChanged.connect(lambda v: self._engine_param("intensity_min", int(v)))
        self.spin_int_max = QSpinBox(); self.spin_int_max.setRange(0, 255); self.spin_int_max.setValue(120)
        self.spin_int_max.valueChanged.connect(lambda v: self._engine_param("intensity_max", int(v)))
        self.spin_adap_block = QSpinBox(); self.spin_adap_block.setRange(5, 101); self.spin_adap_block.setSingleStep(2)
        self.spin_adap_block.setValue(31); self.spin_adap_block.valueChanged.connect(self._on_adap_block)
        self.spin_adap_c = QSpinBox(); self.spin_adap_c.setRange(-40, 40); self.spin_adap_c.setValue(5)
        self.spin_adap_c.valueChanged.connect(lambda v: self._engine_param("adaptive_c", int(v)))
        self.spin_otsu_bias = QSpinBox(); self.spin_otsu_bias.setRange(-80, 80)
        self.spin_otsu_bias.valueChanged.connect(lambda v: self._engine_param("otsu_bias", int(v)))
        self.spin_erode = QSpinBox(); self.spin_erode.setRange(0, 12)
        self.spin_erode.valueChanged.connect(lambda v: self._engine_param("erode_px", int(v)))
        self.spin_dilate = QSpinBox(); self.spin_dilate.setRange(0, 12); self.spin_dilate.setValue(1)
        self.spin_dilate.valueChanged.connect(lambda v: self._engine_param("dilate_px", int(v)))
        self.chk_watershed = QCheckBox("Watershed merged-blob split"); self.chk_watershed.setChecked(True)
        self.chk_watershed.toggled.connect(lambda v: self._engine_param("watershed_split", bool(v)))
        self.spin_morph = QSpinBox(); self.spin_morph.setRange(0, 5); self.spin_morph.setValue(1)
        self.spin_morph.valueChanged.connect(lambda v: self._engine_param("morph_iters", int(v)))
        self.spin_min_area = QSpinBox(); self.spin_min_area.setRange(2, 10000); self.spin_min_area.setValue(25)
        self.spin_min_area.valueChanged.connect(lambda v: self._engine_param("min_area_px", int(v)))
        self.spin_max_area = QSpinBox(); self.spin_max_area.setRange(50, 100000); self.spin_max_area.setSingleStep(100); self.spin_max_area.setValue(25000)
        self.spin_max_area.valueChanged.connect(lambda v: self._engine_param("max_area_px", int(v)))
        self.spin_expected = QSpinBox(); self.spin_expected.setRange(1, 20); self.spin_expected.setValue(1)
        self.spin_expected.setToolTip("Bulk setter: applies this maximum-animal count to ALL tanks. "
                                      "Each tank can then be adjusted individually in the Tank ROIs tab "
                                      "('Animals in this tank'). Extra blobs beyond a tank's count are ignored.")
        self.spin_expected.valueChanged.connect(self._on_expected_all)
        for label, w in (("Threshold Method:", self.combo_thresh), ("Diff Threshold:", self.spin_threshold),
                         ("Polarity:", self.combo_polarity), ("Abs-Diff Contrast:", self.combo_contrast),
                         ("Range Min:", self.spin_int_min), ("Range Max:", self.spin_int_max),
                         ("Adaptive Block:", self.spin_adap_block), ("Adaptive C:", self.spin_adap_c),
                         ("Otsu Bias:", self.spin_otsu_bias), ("Erode (px):", self.spin_erode),
                         ("Dilate (px):", self.spin_dilate), (self.chk_watershed, None),
                         ("Morph Close Iters:", self.spin_morph), ("Min Blob Area (px):", self.spin_min_area),
                         ("Max Blob Area (px):", self.spin_max_area), ("Max animals / tank (all):", self.spin_expected)):
            if w is None:
                fth.addRow(label)
            else:
                fth.addRow(label, w)
        lay.addWidget(grp_th)
        lay.addStretch(1)
        return panel

    # -- Spine & Kalman tab -----------------------------------------------------
    def _spine_tab(self) -> QWidget:
        panel = QWidget(); lay = QVBoxLayout(panel)
        grp = QGroupBox("Spine & Kalman Tracker Parameters")
        f = QFormLayout(grp)
        self.spin_spine_pts = QSpinBox(); self.spin_spine_pts.setRange(7, 61); self.spin_spine_pts.setSingleStep(2); self.spin_spine_pts.setValue(21)
        self.spin_spine_pts.valueChanged.connect(self._on_spine_pts)
        self.spin_spur = QDoubleSpinBox(); self.spin_spur.setRange(0.0, 30.0); self.spin_spur.setValue(6.0)
        self.spin_spur.valueChanged.connect(lambda v: setattr(self.engine, "spur_prune_px", float(v)))
        self.spin_kalman = QDoubleSpinBox(); self.spin_kalman.setRange(0.05, 0.99); self.spin_kalman.setSingleStep(0.05); self.spin_kalman.setValue(0.65)
        self.spin_kalman.valueChanged.connect(lambda v: setattr(self.engine, "kalman_gain", float(v)))
        self.spin_proc_w = QSpinBox(); self.spin_proc_w.setRange(240, 1280); self.spin_proc_w.setSingleStep(40); self.spin_proc_w.setValue(480)
        self.spin_proc_w.valueChanged.connect(self._on_proc_width)
        f.addRow("Spine Points (N):", self.spin_spine_pts)
        f.addRow("Spur Prune Max (px):", self.spin_spur)
        f.addRow("Kalman Gain:", self.spin_kalman)
        f.addRow("Processing Width (px):", self.spin_proc_w)
        f.addRow(QLabel("Lower width = faster. 480px is a good default for arena videos."))
        lay.addWidget(grp)
        lay.addWidget(self._overlay_group())
        lay.addStretch(1)
        return panel

    # -- Annotated-video overlay customization --------------------------------
    def _overlay_group(self) -> QGroupBox:
        grp = QGroupBox("Annotated Video Overlay (final output)")
        lay = QVBoxLayout(grp)
        lay.addWidget(QLabel(
            "Everything drawn on the exported annotated video is adjustable here. "
            "Tank ROI outlines are OFF by default (clean final output); the "
            "tank number + unique animal ID label is drawn per animal. "
            "Placeholders: {tank} {animal} {track} {frame} {frame_total}."))

        defaults = OverlayConfig()
        self.ov_checks: Dict[str, QCheckBox] = {}
        tog = QVBoxLayout()
        for key, label in (
            ("show_wells", "Tank ROI outlines (ROIs)"),
            ("show_spine", "Spine midline"),
            ("show_centroid", "Centroid marker"),
            ("show_head_tail", "Head / tail endpoint dots"),
            ("show_trajectory", "Trajectory trail"),
            ("show_mask", "Segmentation mask"),
            ("show_naive_centroid", "Naive centroid link"),
            ("show_labels", "Tank + animal ID labels"),
            ("show_frame_hud", "Frame number HUD (corner)"),
        ):
            cb = QCheckBox(label); cb.setChecked(bool(getattr(defaults, key)))
            cb.toggled.connect(lambda v, k=key: self._on_ov_toggled(k, v))
            self.ov_checks[key] = cb
            tog.addWidget(cb)
        lay.addLayout(tog)

        form = QFormLayout()
        self.ov_colors: Dict[str, list] = {}
        self.ov_color_buttons: Dict[str, QPushButton] = {}
        for key, label in (
            ("spine_color", "Spine"), ("spine_coiled_color", "Spine (coiled)"),
            ("centroid_color", "Centroid"), ("head_color", "Head dot"),
            ("tail_color", "Tail dot"), ("trajectory_color", "Trajectory (black = per-tank palette)"),
            ("well_color", "Tank ROI / bbox"), ("mask_color", "Segmentation mask"),
            ("naive_color", "Naive centroid"), ("label_color", "Label text"),
            ("label_bg_color", "Label background"), ("hud_color", "Frame HUD text"),
        ):
            form.addRow(f"{label}:", self._make_ov_color_button(key, list(getattr(defaults, key))))
        lay.addLayout(form)

        nums = QFormLayout()
        self.spin_ov_spine_thick = QSpinBox(); self.spin_ov_spine_thick.setRange(1, 20); self.spin_ov_spine_thick.setValue(defaults.spine_thickness)
        self.spin_ov_traj_thick = QSpinBox(); self.spin_ov_traj_thick.setRange(1, 20); self.spin_ov_traj_thick.setValue(defaults.trajectory_thickness)
        self.spin_ov_well_thick = QSpinBox(); self.spin_ov_well_thick.setRange(1, 20); self.spin_ov_well_thick.setValue(defaults.well_thickness)
        self.spin_ov_centroid_r = QSpinBox(); self.spin_ov_centroid_r.setRange(1, 40); self.spin_ov_centroid_r.setValue(defaults.centroid_radius)
        self.spin_ov_endpoint_r = QSpinBox(); self.spin_ov_endpoint_r.setRange(1, 40); self.spin_ov_endpoint_r.setValue(defaults.endpoint_radius)
        self.spin_ov_label_scale = QDoubleSpinBox(); self.spin_ov_label_scale.setRange(0.1, 3.0); self.spin_ov_label_scale.setSingleStep(0.05); self.spin_ov_label_scale.setValue(defaults.label_font_scale)
        self.spin_ov_label_thick = QSpinBox(); self.spin_ov_label_thick.setRange(1, 10); self.spin_ov_label_thick.setValue(defaults.label_thickness)
        self.spin_ov_mask_alpha = QDoubleSpinBox(); self.spin_ov_mask_alpha.setRange(0.0, 1.0); self.spin_ov_mask_alpha.setSingleStep(0.05); self.spin_ov_mask_alpha.setValue(defaults.mask_alpha)
        nums.addRow("Spine thickness:", self.spin_ov_spine_thick)
        nums.addRow("Trajectory thickness:", self.spin_ov_traj_thick)
        nums.addRow("Tank ROI thickness:", self.spin_ov_well_thick)
        nums.addRow("Centroid radius:", self.spin_ov_centroid_r)
        nums.addRow("Head/tail dot radius:", self.spin_ov_endpoint_r)
        nums.addRow("Label font scale:", self.spin_ov_label_scale)
        nums.addRow("Label thickness:", self.spin_ov_label_thick)
        nums.addRow("Mask opacity (0-1):", self.spin_ov_mask_alpha)
        lay.addLayout(nums)

        self.txt_ov_template = QLineEdit(defaults.label_template)
        lay.addWidget(QLabel("Label text template:"))
        lay.addWidget(self.txt_ov_template)
        self.btn_ov_reset = QPushButton("Reset Overlay to Defaults")
        self.btn_ov_reset.clicked.connect(lambda: self._apply_overlay_dict(OverlayConfig().__dict__))
        lay.addWidget(self.btn_ov_reset)
        return grp

    def _make_ov_color_button(self, key: str, bgr: list) -> QPushButton:
        btn = QPushButton(key.replace("_color", "").replace("_", " ").title())
        btn.clicked.connect(lambda _checked=False, k=key: self._on_ov_color_clicked(k))
        self.ov_color_buttons[key] = btn
        self._set_ov_color(key, bgr)
        return btn

    def _set_ov_color(self, key: str, bgr) -> None:
        try:
            vals = [max(0, min(255, int(round(float(v))))) for v in list(bgr)[:3]]
        except Exception:
            vals = [0, 0, 0]
        while len(vals) < 3:
            vals.append(0)
        self.ov_colors[key] = vals
        btn = self.ov_color_buttons.get(key)
        if btn is not None:
            b, g, r = vals
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            fg = "#111827" if lum > 140 else "#ffffff"
            btn.setStyleSheet(f"background-color: rgb({r},{g},{b}); color: {fg}; font-weight: bold;")
            btn.setText(f"{key.replace('_color', '').replace('_', ' ').title()}  #{r:02X}{g:02X}{b:02X}")

    def _on_ov_color_clicked(self, key: str):
        cur = self.ov_colors.get(key, [0, 0, 0])
        color = QColorDialog.getColor(QColor(cur[2], cur[1], cur[0]), self, f"Pick color: {key}")
        if color.isValid():
            self._set_ov_color(key, [color.blue(), color.green(), color.red()])

    def _on_ov_toggled(self, key: str, value: bool):
        """Mirror exported-overlay toggles onto the live preview where possible."""
        preview_map = {
            "show_wells": ("show_wells", self.chk_wells),
            "show_spine": ("show_spine", self.chk_spine),
            "show_centroid": ("show_centroid", self.chk_centroid),
            "show_trajectory": ("show_trajectory", self.chk_traj),
            "show_mask": ("show_mask", self.chk_mask),
            "show_naive_centroid": ("show_naive", self.chk_naive),
        }
        entry = preview_map.get(key)
        if entry is not None:
            attr, chk = entry
            setattr(self.canvas, attr, bool(value))
            chk.blockSignals(True); chk.setChecked(bool(value)); chk.blockSignals(False)
            if key in ("show_mask", "show_naive_centroid"):
                self._reprocess_current()
            else:
                self.canvas.update()

    def _collect_overlay_dict(self) -> dict:
        if not hasattr(self, "ov_checks"):
            d = OverlayConfig().__dict__
            return {k: (list(v) if isinstance(v, list) else v) for k, v in d.items()}
        data = {k: bool(cb.isChecked()) for k, cb in self.ov_checks.items()}
        data.update({k: list(v) for k, v in self.ov_colors.items()})
        data.update({
            "label_template": self.txt_ov_template.text(),
            "spine_thickness": int(self.spin_ov_spine_thick.value()),
            "trajectory_thickness": int(self.spin_ov_traj_thick.value()),
            "well_thickness": int(self.spin_ov_well_thick.value()),
            "centroid_radius": int(self.spin_ov_centroid_r.value()),
            "endpoint_radius": int(self.spin_ov_endpoint_r.value()),
            "label_font_scale": float(self.spin_ov_label_scale.value()),
            "label_thickness": int(self.spin_ov_label_thick.value()),
            "mask_alpha": float(self.spin_ov_mask_alpha.value()),
        })
        return data

    def _apply_overlay_dict(self, data: dict):
        if not data or not hasattr(self, "ov_checks"):
            return
        for key, cb in self.ov_checks.items():
            if data.get(key) is not None:
                cb.blockSignals(True); cb.setChecked(bool(data[key])); cb.blockSignals(False)
                self._on_ov_toggled(key, bool(data[key]))
        for key in list(self.ov_colors):
            if data.get(key) is not None:
                self._set_ov_color(key, data[key])
        if data.get("label_template") is not None:
            self.txt_ov_template.setText(str(data["label_template"]))
        spin_map = {
            "spine_thickness": self.spin_ov_spine_thick,
            "trajectory_thickness": self.spin_ov_traj_thick,
            "well_thickness": self.spin_ov_well_thick,
            "centroid_radius": self.spin_ov_centroid_r,
            "endpoint_radius": self.spin_ov_endpoint_r,
            "label_font_scale": self.spin_ov_label_scale,
            "label_thickness": self.spin_ov_label_thick,
            "mask_alpha": self.spin_ov_mask_alpha,
        }
        for key, spin in spin_map.items():
            if data.get(key) is not None:
                spin.blockSignals(True); spin.setValue(data[key]); spin.blockSignals(False)

    # -- Tank ROIs tab ------------------------------------------------------------
    def _roi_tab(self) -> QWidget:
        panel = QWidget(); lay = QVBoxLayout(panel)
        grp_grid = QGroupBox("Grid Tank ROI Generator (Top-Right → Left)")
        fg = QFormLayout(grp_grid)
        self.spin_grid_rows = QSpinBox(); self.spin_grid_rows.setRange(1, 20); self.spin_grid_rows.setValue(2)
        self.spin_grid_cols = QSpinBox(); self.spin_grid_cols.setRange(1, 20); self.spin_grid_cols.setValue(3)
        self.combo_grid_shape = QComboBox(); self.combo_grid_shape.addItems(["circle", "rect"])
        self.btn_apply_grid = QPushButton("Generate Grid Tanks (1 → N)")
        self.btn_apply_grid.setStyleSheet("background-color:#0284c7;color:white;font-weight:bold;")
        self.btn_apply_grid.clicked.connect(lambda: self._generate_grid_tanks(
            self.spin_grid_rows.value(), self.spin_grid_cols.value(), self.combo_grid_shape.currentText()))
        fg.addRow("Rows:", self.spin_grid_rows); fg.addRow("Columns:", self.spin_grid_cols)
        fg.addRow("Tank Shape:", self.combo_grid_shape); fg.addRow(self.btn_apply_grid)
        lay.addWidget(grp_grid)

        grp_sel = QGroupBox("Selected Tank ROI Geometry")
        fs = QFormLayout(grp_sel)
        self.lbl_sel_well = QLabel("Selected: None")
        self.combo_roi_shape = QComboBox(); self.combo_roi_shape.addItems(["circle", "rect"])
        self.combo_roi_shape.currentTextChanged.connect(self._on_roi_shape_changed)
        self.spin_roi_x = QDoubleSpinBox(); self.spin_roi_x.setRange(10, 3840)
        self.spin_roi_y = QDoubleSpinBox(); self.spin_roi_y.setRange(10, 2160)
        self.spin_roi_r = QDoubleSpinBox(); self.spin_roi_r.setRange(10, 1600)
        self.spin_roi_ry = QDoubleSpinBox(); self.spin_roi_ry.setRange(10, 1600)
        for sp in (self.spin_roi_x, self.spin_roi_y, self.spin_roi_r, self.spin_roi_ry):
            sp.valueChanged.connect(self._on_roi_spin_edited)
        self.spin_roi_animals = QSpinBox(); self.spin_roi_animals.setRange(1, 20); self.spin_roi_animals.setValue(1)
        self.spin_roi_animals.setToolTip("Maximum number of animals considered in the SELECTED tank ROI. "
                                         "Editable per ROI here; blobs beyond this count in this tank are ignored.")
        self.spin_roi_animals.valueChanged.connect(self._on_roi_animals_edited)
        fs.addRow(self.lbl_sel_well); fs.addRow("Shape:", self.combo_roi_shape)
        fs.addRow("Center X (px):", self.spin_roi_x); fs.addRow("Center Y (px):", self.spin_roi_y)
        fs.addRow("Radius / Half-W (px):", self.spin_roi_r); fs.addRow("Half-H (rect px):", self.spin_roi_ry)
        fs.addRow("Animals in this tank (max):", self.spin_roi_animals)
        lay.addWidget(grp_sel)

        grp_scale = QGroupBox("Scale Calibration (px/cm)")
        fc = QFormLayout(grp_scale)
        self.combo_calib_well = QComboBox()
        self.combo_calib_well.currentIndexChanged.connect(self._on_calib_combo)
        self.spin_known_cm = QDoubleSpinBox(); self.spin_known_cm.setRange(0.05, 500.0); self.spin_known_cm.setSingleStep(0.1); self.spin_known_cm.setValue(2.0)
        self.chk_apply_all = QCheckBox("Apply to all tanks"); self.chk_apply_all.setChecked(True)
        self.btn_calc_scale = QPushButton("Calculate px/cm from Tank ROI")
        self.btn_calc_scale.clicked.connect(self._on_calibrate)
        self.lbl_scale_info = QLabel("Scale: Uncalibrated (px only)")
        self.lbl_scale_info.setWordWrap(True); self.lbl_scale_info.setStyleSheet("font-weight:bold;")
        fc.addRow("Reference Tank:", self.combo_calib_well); fc.addRow("Known Width/Diam (cm):", self.spin_known_cm)
        fc.addRow(self.chk_apply_all); fc.addRow(self.btn_calc_scale); fc.addRow(self.lbl_scale_info)
        lay.addWidget(grp_scale)
        lay.addStretch(1)
        return panel

    # -- Endpoints tab -------------------------------------------------------------
    def _bind_ep_percent(self, slider: QSlider, spin: QDoubleSpinBox, on_change=None):
        """Bind a 0-1000 slider (tenths of a percent) to a 0-100 % spinbox."""
        def from_slider(v):
            spin.blockSignals(True); spin.setValue(v / 10.0); spin.blockSignals(False)
            if on_change:
                on_change()
        def from_spin(v):
            slider.blockSignals(True); slider.setValue(int(round(v * 10))); slider.blockSignals(False)
            if on_change:
                on_change()
        slider.valueChanged.connect(from_slider)
        spin.valueChanged.connect(from_spin)

    def _percent_row(self, slider: QSlider, spin: QDoubleSpinBox) -> QWidget:
        w = QWidget(); lay = QHBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(slider, stretch=1); lay.addWidget(spin); return w

    def _make_percent_widgets(self, initial: float = 50.0):
        slider = QSlider(Qt.Orientation.Horizontal); slider.setRange(0, 1000)
        spin = QDoubleSpinBox(); spin.setRange(0.0, 100.0); spin.setDecimals(1); spin.setSingleStep(0.5)
        slider.setValue(int(round(initial * 10))); spin.setValue(initial)
        self._bind_ep_percent(slider, spin, self._update_ep_preview)
        return slider, spin

    def _endpoints_tab(self) -> QWidget:
        panel = QWidget(); lay = QVBoxLayout(panel)

        grp = QGroupBox("Endpoint Extraction Modules")
        gl = QVBoxLayout(grp)
        gl.addWidget(QLabel("Study read-outs computed from tracking data after each run.\n"
                            "Outputs: endpoints.csv + 'Endpoints' sheet in the Excel workbook.\n"
                            "New modules: drop a file in annelitrack/endpoints/ (see README)."))
        self.ep_checks: Dict[str, QCheckBox] = {}
        for name, desc in available_endpoints().items():
            cb = QCheckBox(f"{name} — {desc}")
            cb.setChecked(True)
            self.ep_checks[name] = cb
            gl.addWidget(cb)
        lay.addWidget(grp)

        grp_cal = QGroupBox("Scale Calibration & FPS")
        fc = QFormLayout(grp_cal)
        self.spin_ep_px_per_cm = QDoubleSpinBox(); self.spin_ep_px_per_cm.setRange(0.0, 100000.0)
        self.spin_ep_px_per_cm.setDecimals(3); self.spin_ep_px_per_cm.setSingleStep(0.5)
        self.spin_ep_px_per_cm.setToolTip("0 = derive from the px/mm scale (Tank ROIs tab). "
                                          "Set explicitly for standalone CSV extraction.")
        self.btn_ep_calibrate = QPushButton("Calibrate from Video (click 2 points)…")
        self.btn_ep_calibrate.setStyleSheet("background-color:#0284c7;color:white;font-weight:bold;")
        self.btn_ep_calibrate.clicked.connect(self._on_ep_calibrate)
        self.lbl_ep_cal_info = QLabel("Scale: derived from px/mm (Tank ROIs tab)")
        self.lbl_ep_cal_info.setWordWrap(True)
        self.spin_ep_fps = QDoubleSpinBox(); self.spin_ep_fps.setRange(0.0, 1000.0); self.spin_ep_fps.setDecimals(2)
        self.spin_ep_fps.setToolTip("0 = use each video's own frame rate.")
        fc.addRow("Pixels per cm (0 = auto):", self.spin_ep_px_per_cm)
        fc.addRow(self.btn_ep_calibrate); fc.addRow(self.lbl_ep_cal_info)
        fc.addRow("FPS override (0 = video):", self.spin_ep_fps)
        lay.addWidget(grp_cal)

        grp_th = QGroupBox("Behavioral Thresholds (cm/s · BL/s)")
        ft = QFormLayout(grp_th)
        self.spin_ep_immob_cm = QDoubleSpinBox(); self.spin_ep_immob_cm.setRange(0.0, 100.0); self.spin_ep_immob_cm.setSingleStep(0.01); self.spin_ep_immob_cm.setValue(0.1); self.spin_ep_immob_cm.setToolTip("Below = immobile (resting).")
        self.spin_ep_rapid_cm = QDoubleSpinBox(); self.spin_ep_rapid_cm.setRange(0.0, 500.0); self.spin_ep_rapid_cm.setSingleStep(0.1); self.spin_ep_rapid_cm.setValue(3.0); self.spin_ep_rapid_cm.setToolTip("At/above = rapid movement.")
        self.chk_ep_use_bl = QCheckBox("Body-length scaling (BL/s endpoints)"); self.chk_ep_use_bl.setChecked(True)
        self.chk_ep_use_bl.toggled.connect(self._on_ep_bl_toggled)
        self.spin_ep_immob_bl = QDoubleSpinBox(); self.spin_ep_immob_bl.setRange(0.0, 20.0); self.spin_ep_immob_bl.setSingleStep(0.01); self.spin_ep_immob_bl.setValue(0.05)
        self.spin_ep_rapid_bl = QDoubleSpinBox(); self.spin_ep_rapid_bl.setRange(0.0, 100.0); self.spin_ep_rapid_bl.setSingleStep(0.1); self.spin_ep_rapid_bl.setValue(1.0)
        self.spin_ep_body_cm = QDoubleSpinBox(); self.spin_ep_body_cm.setRange(0.01, 1000.0); self.spin_ep_body_cm.setSingleStep(0.1); self.spin_ep_body_cm.setValue(3.0)
        self.spin_ep_body_cm.setToolTip("Fallback body length (cm) when a track has no measured body_length_px. Measured lengths take precedence.")
        self.spin_ep_outlier = QDoubleSpinBox(); self.spin_ep_outlier.setRange(0.1, 10000.0); self.spin_ep_outlier.setValue(50.0)
        self.spin_ep_outlier.setToolTip("Speeds at/above this (cm/s) are treated as tracking glitches and excluded.")
        self.chk_ep_kinetics = QCheckBox("Export per-frame kinetics CSV"); self.chk_ep_kinetics.setChecked(True)
        ft.addRow("Immobility below (cm/s):", self.spin_ep_immob_cm)
        ft.addRow("Rapid at/above (cm/s):", self.spin_ep_rapid_cm)
        ft.addRow(self.chk_ep_use_bl)
        ft.addRow("Immobility below (BL/s):", self.spin_ep_immob_bl)
        ft.addRow("Rapid at/above (BL/s):", self.spin_ep_rapid_bl)
        ft.addRow("Fallback body length (cm):", self.spin_ep_body_cm)
        ft.addRow("Speed outlier ceiling (cm/s):", self.spin_ep_outlier)
        ft.addRow(self.chk_ep_kinetics)
        lay.addWidget(grp_th)

        grp2 = QGroupBox("Locomotion / Activity Parameters")
        f2 = QFormLayout(grp2)
        self.spin_immobile = QDoubleSpinBox(); self.spin_immobile.setRange(0.0, 10.0); self.spin_immobile.setSingleStep(0.01); self.spin_immobile.setValue(0.05)
        self.spin_ep_bin = QDoubleSpinBox(); self.spin_ep_bin.setRange(1.0, 600.0); self.spin_ep_bin.setValue(10.0)
        f2.addRow("Immobility below (mm/s, locomotion module):", self.spin_immobile)
        f2.addRow("Activity bin width (s):", self.spin_ep_bin)
        lay.addWidget(grp2)

        grp_zone = QGroupBox("Zone Division & Arena Center")
        fz = QFormLayout(grp_zone)
        self.combo_ep_view = QComboBox(); self.combo_ep_view.addItems(["Top / Dorsal View", "Side / Lateral View"])
        self.combo_ep_rule = QComboBox(); self.combo_ep_rule.addItems([
            "Horizontal Split (Y < Center is Zone A)",
            "Horizontal Split (Y > Center is Zone A)",
            "Vertical Split (X < Center is Zone A)",
            "Vertical Split (X > Center is Zone A)",
        ])
        self.combo_ep_rule.currentTextChanged.connect(lambda _v: self._update_ep_preview())
        self.slider_ep_gcx, self.spin_ep_gcx = self._make_percent_widgets(50.0)
        self.slider_ep_gcy, self.spin_ep_gcy = self._make_percent_widgets(50.0)
        self.combo_ep_arena = QComboBox()
        self.combo_ep_arena.currentIndexChanged.connect(self._on_ep_arena_combo)
        self.slider_ep_acx, self.spin_ep_acx = self._make_percent_widgets(50.0)
        self.slider_ep_acy, self.spin_ep_acy = self._make_percent_widgets(50.0)
        brow = QHBoxLayout()
        self.btn_ep_apply_center = QPushButton("Apply Center to Tank")
        self.btn_ep_apply_center.clicked.connect(self._on_ep_apply_center)
        self.btn_ep_reset_center = QPushButton("Reset Tank Center")
        self.btn_ep_reset_center.clicked.connect(self._on_ep_reset_center)
        brow.addWidget(self.btn_ep_apply_center); brow.addWidget(self.btn_ep_reset_center)
        self.lbl_ep_center_info = QLabel("Global center applies to all tanks; per-tank centers override it.")
        self.lbl_ep_center_info.setWordWrap(True)
        fz.addRow("View type:", self.combo_ep_view)
        fz.addRow("Division rule:", self.combo_ep_rule)
        fz.addRow("Global center X (%):", self._percent_row(self.slider_ep_gcx, self.spin_ep_gcx))
        fz.addRow("Global center Y (%):", self._percent_row(self.slider_ep_gcy, self.spin_ep_gcy))
        fz.addRow("Arena:", self.combo_ep_arena)
        fz.addRow("Tank center X (%):", self._percent_row(self.slider_ep_acx, self.spin_ep_acx))
        fz.addRow("Tank center Y (%):", self._percent_row(self.slider_ep_acy, self.spin_ep_acy))
        fz.addRow(brow); fz.addRow(self.lbl_ep_center_info)
        self.ep_preview = DivisionPreviewWidget()
        self.ep_preview.set_division_rule(self.combo_ep_rule.currentText())
        fz.addRow("Preview:", self.ep_preview)
        lay.addWidget(grp_zone)

        grp_run = QGroupBox("Standalone Endpoints Extraction (tracking CSVs)")
        fr = QVBoxLayout(grp_run)
        fr.addWidget(QLabel("Re-extract endpoints from existing tracking CSVs "
                            "(AnneliTrack or center_x/head_x fish-style columns) "
                            "without re-tracking. Outputs: endpoints_summary.csv/.xlsx "
                            "+ endpoints_kinetics.csv."))
        orow = QHBoxLayout()
        self.txt_ep_outdir = QLineEdit(str(Path("outputs") / "endpoints_extraction"))
        self.btn_ep_outdir = QPushButton("Output Folder…")
        self.btn_ep_outdir.clicked.connect(self._on_ep_outdir)
        orow.addWidget(self.txt_ep_outdir, stretch=1); orow.addWidget(self.btn_ep_outdir)
        fr.addLayout(orow)
        rrow = QHBoxLayout()
        self.btn_ep_run_csv = QPushButton("Extract Endpoints from Tracking CSV(s)…")
        self.btn_ep_run_csv.setStyleSheet("background-color:#059669;color:white;font-weight:bold;padding:7px;")
        self.btn_ep_run_csv.clicked.connect(self._on_ep_run_csv)
        self.btn_ep_open_out = QPushButton("Open Output Folder")
        self.btn_ep_open_out.clicked.connect(self._on_ep_open_out)
        rrow.addWidget(self.btn_ep_run_csv, stretch=1); rrow.addWidget(self.btn_ep_open_out)
        fr.addLayout(rrow)
        self.prog_ep = QProgressBar(); self.prog_ep.setVisible(False); self.prog_ep.setRange(0, 0)
        fr.addWidget(self.prog_ep)
        self.txt_ep_console = QPlainTextEdit(); self.txt_ep_console.setReadOnly(True)
        self.txt_ep_console.setMinimumHeight(110)
        self.txt_ep_console.setPlaceholderText("Extraction console — progress and results appear here.")
        fr.addWidget(self.txt_ep_console)
        lay.addWidget(grp_run)
        lay.addStretch(1)
        return panel

    # -- Endpoints tab helpers ---------------------------------------------------
    def _on_ep_bl_toggled(self, enabled: bool):
        for w in (self.spin_ep_immob_bl, self.spin_ep_rapid_bl, self.spin_ep_body_cm):
            w.setEnabled(bool(enabled))

    def _ep_log(self, msg: str):
        self.txt_ep_console.appendPlainText(msg)

    def _on_ep_outdir(self):
        path = QFileDialog.getExistingDirectory(self, "Endpoints output folder", self.txt_ep_outdir.text())
        if path:
            self.txt_ep_outdir.setText(path)

    def _on_ep_open_out(self):
        out = Path(self.txt_ep_outdir.text().strip() or ".")
        out.mkdir(parents=True, exist_ok=True)
        try:
            from PyQt6.QtCore import QUrl
            from PyQt6.QtGui import QDesktopServices

            QDesktopServices.openUrl(QUrl.fromLocalFile(str(out.resolve())))
        except Exception as exc:
            self._ep_log(f"Could not open folder: {exc}")

    def _current_ep_params(self) -> dict:
        """Runner/pipeline params dict from the Endpoints tab widgets."""
        arena_centers = {str(k): [float(v[0]), float(v[1])] for k, v in self.ep_arena_centers.items()}
        return {
            "pixels_per_cm": float(self.spin_ep_px_per_cm.value()),
            "fps_override": float(self.spin_ep_fps.value()),
            "immobility_threshold_cm_s": float(self.spin_ep_immob_cm.value()),
            "rapid_threshold_cm_s": float(self.spin_ep_rapid_cm.value()),
            "immobility_threshold_bl_s": float(self.spin_ep_immob_bl.value()),
            "rapid_threshold_bl_s": float(self.spin_ep_rapid_bl.value()),
            "body_length_cm": float(self.spin_ep_body_cm.value()),
            "use_body_length_scaling": bool(self.chk_ep_use_bl.isChecked()),
            "export_kinetics": bool(self.chk_ep_kinetics.isChecked()),
            "speed_outlier_cm_s": float(self.spin_ep_outlier.value()),
            "view_type": self.combo_ep_view.currentText(),
            "division_rule": self.combo_ep_rule.currentText(),
            "center_x_pct": float(self.spin_ep_gcx.value()),
            "center_y_pct": float(self.spin_ep_gcy.value()),
            "arena_centers": arena_centers,
            "immobility_speed_mm_s": float(self.spin_immobile.value()),
            "activity_bin_s": float(self.spin_ep_bin.value()),
            "modules": [n for n, cb in self.ep_checks.items() if cb.isChecked()],
        }

    def _collect_ep_dict(self) -> dict:
        return self._current_ep_params()

    def _apply_ep_dict(self, data: dict):
        if not data:
            return
        def set_spin(w, key):
            if data.get(key) is not None:
                w.blockSignals(True); w.setValue(float(data[key])); w.blockSignals(False)
        set_spin(self.spin_ep_px_per_cm, "pixels_per_cm")
        set_spin(self.spin_ep_fps, "fps_override")
        set_spin(self.spin_ep_immob_cm, "immobility_threshold_cm_s")
        set_spin(self.spin_ep_rapid_cm, "rapid_threshold_cm_s")
        set_spin(self.spin_ep_immob_bl, "immobility_threshold_bl_s")
        set_spin(self.spin_ep_rapid_bl, "rapid_threshold_bl_s")
        set_spin(self.spin_ep_body_cm, "body_length_cm")
        set_spin(self.spin_ep_outlier, "speed_outlier_cm_s")
        set_spin(self.spin_immobile, "immobility_speed_mm_s")
        set_spin(self.spin_ep_bin, "activity_bin_s")
        if data.get("use_body_length_scaling") is not None:
            self.chk_ep_use_bl.setChecked(bool(data["use_body_length_scaling"]))
            self._on_ep_bl_toggled(self.chk_ep_use_bl.isChecked())
        if data.get("export_kinetics") is not None:
            self.chk_ep_kinetics.setChecked(bool(data["export_kinetics"]))
        if data.get("view_type"):
            self.combo_ep_view.setCurrentText(str(data["view_type"]))
        if data.get("division_rule"):
            self.combo_ep_rule.setCurrentText(str(data["division_rule"]))
        for spin, slider, key in (
            (self.spin_ep_gcx, self.slider_ep_gcx, "center_x_pct"),
            (self.spin_ep_gcy, self.slider_ep_gcy, "center_y_pct"),
        ):
            if data.get(key) is not None:
                spin.blockSignals(True); spin.setValue(float(data[key])); spin.blockSignals(False)
                slider.blockSignals(True); slider.setValue(int(round(float(data[key]) * 10))); slider.blockSignals(False)
        self.ep_arena_centers = {}
        for k, v in (data.get("arena_centers") or {}).items():
            try:
                self.ep_arena_centers[int(k)] = (float(v[0]), float(v[1]))
            except Exception:
                continue
        if data.get("modules") is not None:
            for n, cb in self.ep_checks.items():
                cb.setChecked(n in data["modules"])
        self._refresh_ep_arena_combo()
        self._update_ep_preview()

    def _refresh_ep_arena_combo(self):
        if not hasattr(self, "combo_ep_arena"):
            return
        current = self.combo_ep_arena.currentData()
        self.combo_ep_arena.blockSignals(True); self.combo_ep_arena.clear()
        self.combo_ep_arena.addItem("Global (all tanks)", None)
        sel = 0
        for i, w in enumerate(self.engine.wells):
            self.combo_ep_arena.addItem(f"Tank {w.well_id}", int(w.well_id))
            if current is not None and int(w.well_id) == int(current):
                sel = i + 1
            elif current is None and w.well_id == self.canvas.selected_well_id:
                sel = i + 1
        self.combo_ep_arena.setCurrentIndex(sel)
        self.combo_ep_arena.blockSignals(False)
        self._on_ep_arena_combo(self.combo_ep_arena.currentIndex())

    def _on_ep_arena_combo(self, _idx: int = 0):
        if not hasattr(self, "combo_ep_arena"):
            return
        arena_id = self.combo_ep_arena.currentData()
        if arena_id is not None and int(arena_id) in self.ep_arena_centers:
            cx, cy = self.ep_arena_centers[int(arena_id)]
            source = f"Tank {arena_id} custom center"
        elif arena_id is not None:
            cx, cy = float(self.spin_ep_gcx.value()), float(self.spin_ep_gcy.value())
            source = f"Tank {arena_id} using global center"
        else:
            cx, cy = float(self.spin_ep_gcx.value()), float(self.spin_ep_gcy.value())
            source = "Global center (all tanks)"
        for spin, slider, val in ((self.spin_ep_acx, self.slider_ep_acx, cx),
                                  (self.spin_ep_acy, self.slider_ep_acy, cy)):
            spin.blockSignals(True); spin.setValue(val); spin.blockSignals(False)
            slider.blockSignals(True); slider.setValue(int(round(val * 10))); slider.blockSignals(False)
        self.lbl_ep_center_info.setText(
            f"{source}: ({cx:.1f}%, {cy:.1f}%). Edit the tank sliders, then Apply Center to Tank.")
        self._update_ep_preview()

    def _on_ep_apply_center(self):
        arena_id = self.combo_ep_arena.currentData()
        if arena_id is None:
            self._ep_log("Select a specific Tank first to store a per-tank center.")
            return
        self.ep_arena_centers[int(arena_id)] = (float(self.spin_ep_acx.value()),
                                                float(self.spin_ep_acy.value()))
        self._ep_log(f"Tank {arena_id} center set to "
                     f"({self.spin_ep_acx.value():.1f}%, {self.spin_ep_acy.value():.1f}%).")
        self._update_ep_preview()

    def _on_ep_reset_center(self):
        arena_id = self.combo_ep_arena.currentData()
        if arena_id is not None:
            self.ep_arena_centers.pop(int(arena_id), None)
        for spin, slider in ((self.spin_ep_acx, self.slider_ep_acx),
                             (self.spin_ep_acy, self.slider_ep_acy)):
            spin.blockSignals(True); spin.setValue(50.0); spin.blockSignals(False)
            slider.blockSignals(True); slider.setValue(500); slider.blockSignals(False)
        self._ep_log("Tank center reset to global/default (50%, 50%).")
        self._update_ep_preview()

    def _update_ep_preview(self):
        if not hasattr(self, "ep_preview"):
            return
        try:
            arena_id = self.combo_ep_arena.currentData() if hasattr(self, "combo_ep_arena") else None
            well = None
            if arena_id is not None:
                well = next((w for w in self.engine.wells if w.well_id == int(arena_id)), None)
            if well is None:
                well = self._selected_well() or (self.engine.wells[0] if self.engine.wells else None)
            if well is not None:
                self.ep_preview.set_arena_rect((well.cx - well.half_w, well.cy - well.half_h,
                                                well.span_x_px, well.span_y_px))
            else:
                self.ep_preview.set_arena_rect(None)
            if arena_id is not None:
                cx, cy = float(self.spin_ep_acx.value()), float(self.spin_ep_acy.value())
            else:
                cx, cy = float(self.spin_ep_gcx.value()), float(self.spin_ep_gcy.value())
            self.ep_preview.set_center_pct(cx, cy)
            self.ep_preview.set_division_rule(self.combo_ep_rule.currentText())
        except Exception:
            pass  # preview is cosmetic; never break the tab

    def _on_ep_calibrate(self):
        frame = self._last_frame_bgr
        if frame is None and self.current_video_path:
            try:
                cap = cv2.VideoCapture(self.current_video_path)
                ok, frame = cap.read()
                cap.release()
                if not ok:
                    frame = None
            except Exception:
                frame = None
        pixmap = bgr_to_pixmap(frame)
        if pixmap is None:
            QMessageBox.information(self, "No Reference Frame",
                                    "Load a video first, then calibrate from its frame.")
            return
        dlg = PixelCmCalibrationDialog(self, reference_pixmap=pixmap,
                                       initial_px_per_cm=float(self.spin_ep_px_per_cm.value()))
        if dlg.exec():
            ratio = dlg.px_per_cm()
            if ratio > 0:
                self.spin_ep_px_per_cm.setValue(ratio)
                self.lbl_ep_cal_info.setText(
                    f"Calibrated: {ratio:.3f} px/cm (clicked points in original video pixels)")
                self._ep_log(f"Calibration set: {ratio:.3f} px/cm from "
                             f"{dlg.spin_known_cm.value():g} cm reference.")

    def _on_ep_run_csv(self):
        if self._ep_thread is not None and self._ep_thread.isRunning():
            self._ep_log("An extraction is already running.")
            return
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select Tracking CSV(s)", "", "CSV (*.csv);;All Files (*)")
        if not files:
            return
        out_dir = self.txt_ep_outdir.text().strip() or str(Path("outputs") / "endpoints_extraction")
        self._set_playing(False)
        self.btn_ep_run_csv.setEnabled(False)
        self.prog_ep.setVisible(True)
        self._ep_log(f"Extracting endpoints from {len(files)} CSV(s) → {out_dir}")
        self._ep_thread = EndpointsExtractionThread(files, out_dir, self._current_ep_params())
        self._ep_thread.progress.connect(self._ep_log)
        self._ep_thread.finished_ep.connect(self._on_ep_done)
        self._ep_thread.start()

    def _on_ep_done(self, ok: bool, msg: str, _out_dir: str):
        self.btn_ep_run_csv.setEnabled(True)
        self.prog_ep.setVisible(False)
        self._ep_log(msg)
        self._set_status(msg)
        if ok:
            QMessageBox.information(self, "Endpoints Extraction Complete", msg)
        else:
            QMessageBox.warning(self, "Endpoints Extraction Failed", msg)

    def _telemetry_tab(self) -> QWidget:
        panel = QWidget(); lay = QVBoxLayout(panel)
        lay.addWidget(QLabel("Live per-tank readout (processing frame)"))
        self.txt_telemetry = QLabel("No active detections yet.")
        self.txt_telemetry.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.txt_telemetry.setStyleSheet("font-family:Monospace;font-size:11px;")
        lay.addWidget(self.txt_telemetry)
        grp = QGroupBox("How to use")
        gl = QVBoxLayout(grp)
        gl.addWidget(QLabel(
            "1. Add a video (left) — background model builds automatically.\n"
            "2. Draw tanks with +Circle/+Rectangle, or use the grid generator.\n"
            "3. Tune segmentation until the badge reads Detected/Expected.\n"
            "4. Press Play to preview, or Batch Export to process everything.\n"
            "5. Pick endpoint modules, then read endpoints.csv in the results."))
        lay.addWidget(grp); lay.addStretch(1)
        return panel

    # ======================================================================
    # Parameter plumbing
    # ======================================================================
    def _engine_param(self, attr: str, val):
        setattr(self.engine.segmentation, attr, val)
        self.engine.reset_trackers()
        self._reprocess_current()

    def _on_adap_block(self, val: int):
        bs = int(val) if int(val) % 2 == 1 else int(val) + 1
        self.spin_adap_block.blockSignals(True); self.spin_adap_block.setValue(bs); self.spin_adap_block.blockSignals(False)
        self._engine_param("adaptive_block_size", bs)

    def _on_spine_pts(self, val: int):
        self.engine.n_spine_points = int(val)
        self.engine.reset_trackers(); self._reprocess_current()

    def _on_proc_width(self, new_w: int):
        if new_w == self.engine.proc_w:
            return
        old_w, old_h = self.engine.proc_w, self.engine.proc_h
        new_h = max(120, int(round(new_w * old_h / max(1, old_w))))
        sr = new_w / max(1, old_w)
        self.engine.set_resolution(new_w, new_h)
        for w in self.engine.wells:
            w.cx *= sr; w.cy *= sr; w.r *= sr
            if w.ry is not None:
                w.ry *= sr
        self.engine.set_wells(self.engine.wells, reset=True)
        self.well_px_per_cm = {k: v * sr for k, v in self.well_px_per_cm.items()}
        if self.default_px_per_cm is not None:
            self.default_px_per_cm *= sr
        self._sync_roi_spins(); self._refresh_calib_combo(); self._update_scale_label()
        if self.current_video_path:
            self._start_bg_build()

    def _sync_widgets_from_engine(self):
        s = self.engine.segmentation
        def set_combo(combo: QComboBox, text: str):
            combo.blockSignals(True); combo.setCurrentText(text); combo.blockSignals(False)
        def set_spin(spin, val):
            spin.blockSignals(True); spin.setValue(val); spin.blockSignals(False)
        set_combo(self.combo_thresh, s.method); set_spin(self.spin_threshold, s.threshold)
        set_combo(self.combo_polarity, s.signed_polarity); set_combo(self.combo_contrast, s.contrast_mode)
        set_spin(self.spin_int_min, s.intensity_min); set_spin(self.spin_int_max, s.intensity_max)
        set_spin(self.spin_adap_block, s.adaptive_block_size); set_spin(self.spin_adap_c, s.adaptive_c)
        set_spin(self.spin_otsu_bias, s.otsu_bias); set_spin(self.spin_erode, s.erode_px)
        set_spin(self.spin_dilate, s.dilate_px); set_spin(self.spin_morph, s.morph_iters)
        set_spin(self.spin_min_area, s.min_area_px); set_spin(self.spin_max_area, s.max_area_px)
        set_spin(self.spin_expected, self.engine.expected_worms_per_tank)
        self.chk_bg_enable.blockSignals(True); self.chk_bg_enable.setChecked(self.engine.bg_enabled); self.chk_bg_enable.blockSignals(False)
        set_combo(self.combo_bg_method, self.engine.bg_method); set_spin(self.spin_bg_samples, self.engine.bg_sample_count)
        set_spin(self.spin_spine_pts, self.engine.n_spine_points); set_spin(self.spin_spur, self.engine.spur_prune_px)
        set_spin(self.spin_kalman, self.engine.kalman_gain); set_spin(self.spin_proc_w, self.engine.proc_w)
        self.chk_watershed.blockSignals(True); self.chk_watershed.setChecked(s.watershed_split); self.chk_watershed.blockSignals(False)

    def make_app_config(self, video_path: str, output_dir: str) -> AppConfig:
        """Build a pipeline AppConfig from the current GUI/engine state."""
        cfg = AppConfig()
        e = self.engine.get_config_dict()
        cfg.project.name = self.txt_exp_name.text().strip() or "annelitrack_run"
        cfg.project.output_dir = output_dir
        cfg.input.video_path = video_path
        px_per_cm = self.default_px_per_cm
        cfg.input.pixels_per_mm = (px_per_cm / 10.0) if px_per_cm else 1.0
        cfg.background.enabled = self.engine.bg_enabled
        cfg.background.method = self.engine.bg_method
        cfg.background.sample_count = self.spin_bg_samples.value()
        cfg.background.custom_path = self.engine.bg_custom_path or ""
        seg = cfg.segmentation
        seg.method = e["threshold_mode"]; seg.threshold = e["threshold"]
        seg.contrast_mode = e["contrast_mode"]; seg.signed_polarity = e["signed_polarity"]
        seg.intensity_min = e["intensity_min"]; seg.intensity_max = e["intensity_max"]
        seg.adaptive_block_size = e["adaptive_block_size"]; seg.adaptive_c = e["adaptive_c"]
        seg.otsu_bias = e["otsu_bias"]; seg.erode_px = e["erode_px"]; seg.dilate_px = e["dilate_px"]
        seg.morph_iters = e["morph_iters"]; seg.watershed_split = e["watershed_split"]
        seg.min_area_px = e["min_worm_area"]; seg.max_area_px = e["max_worm_area"]
        seg.expected_worms_per_tank = e["expected_worms_per_tank"]
        cfg.spine.n_points = e["n_spine_points"]; cfg.spine.spur_prune_px = e["spur_prune_px"]
        cfg.spine.kalman_gain = e["kalman_gain"]
        cfg.engine.proc_w = self.engine.proc_w; cfg.engine.proc_h = self.engine.proc_h
        cfg.wells = list(self.engine.wells)
        cfg.export.annotated_video = self.chk_export_mp4.isChecked()
        cfg.endpoints.enabled = self.chk_export_endpoints.isChecked()
        cfg.endpoints.modules = [n for n, cb in self.ep_checks.items() if cb.isChecked()]
        cfg.endpoints.immobility_speed_mm_s = self.spin_immobile.value()
        cfg.endpoints.activity_bin_s = self.spin_ep_bin.value()
        ep_params = self._current_ep_params()
        cfg.endpoints.pixels_per_cm = ep_params["pixels_per_cm"]
        cfg.endpoints.fps_override = ep_params["fps_override"]
        cfg.endpoints.immobility_threshold_cm_s = ep_params["immobility_threshold_cm_s"]
        cfg.endpoints.rapid_threshold_cm_s = ep_params["rapid_threshold_cm_s"]
        cfg.endpoints.immobility_threshold_bl_s = ep_params["immobility_threshold_bl_s"]
        cfg.endpoints.rapid_threshold_bl_s = ep_params["rapid_threshold_bl_s"]
        cfg.endpoints.body_length_cm = ep_params["body_length_cm"]
        cfg.endpoints.use_body_length_scaling = ep_params["use_body_length_scaling"]
        cfg.endpoints.export_kinetics = ep_params["export_kinetics"]
        cfg.endpoints.speed_outlier_cm_s = ep_params["speed_outlier_cm_s"]
        cfg.endpoints.view_type = ep_params["view_type"]
        cfg.endpoints.division_rule = ep_params["division_rule"]
        cfg.endpoints.center_x_pct = ep_params["center_x_pct"]
        cfg.endpoints.center_y_pct = ep_params["center_y_pct"]
        cfg.endpoints.arena_centers = ep_params["arena_centers"]
        cfg.overlay = OverlayConfig(**self._collect_overlay_dict())
        cfg.validate()
        return cfg

    # ======================================================================
    # Presets / ROIs
    # ======================================================================
    def _on_save_preset(self):
        name = self.txt_exp_name.text().strip() or "experiment_config"
        path, _ = QFileDialog.getSaveFileName(self, "Save Experiment Configuration", f"{name}.json", "JSON (*.json)")
        if not path:
            return
        payload = {
            "experiment_name": name,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "engine": self.engine.get_config_dict(),
            "calibration": {"default_px_per_cm": self.default_px_per_cm,
                            "well_px_per_cm": {str(k): v for k, v in self.well_px_per_cm.items()}},
            "endpoints_modules": [n for n, cb in self.ep_checks.items() if cb.isChecked()],
            "overlay": self._collect_overlay_dict(),
            "endpoints": self._collect_ep_dict(),
            "wells": [w.to_dict() for w in self.engine.wells],
        }
        Path(path).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        self._set_status(f"Saved experiment config: {os.path.basename(path)}")

    def _on_load_preset(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load Experiment Configuration", "", "JSON (*.json)")
        if not path:
            return
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            self.txt_exp_name.setText(str(payload.get("experiment_name") or Path(path).stem))
            self.engine.apply_config_dict(payload.get("engine", payload))
            if payload.get("wells"):
                wells = [WellROI.from_dict(w) for w in payload["wells"]]
                self.engine.set_wells(wells, reset=True)
                self.trajectories = {w.well_id: deque(maxlen=4000) for w in wells}
                self.canvas.selected_well_id = wells[0].well_id
            cal = payload.get("calibration", {})
            self.default_px_per_cm = cal.get("default_px_per_cm")
            self.well_px_per_cm = {int(k): float(v) for k, v in (cal.get("well_px_per_cm") or {}).items()}
            if payload.get("endpoints"):
                self._apply_ep_dict(payload["endpoints"])
            elif payload.get("endpoints_modules") is not None:
                for n, cb in self.ep_checks.items():
                    cb.setChecked(n in payload["endpoints_modules"])
            if payload.get("overlay"):
                self._apply_overlay_dict(payload["overlay"])
            self._sync_widgets_from_engine()
            if self.engine.bg_method == "custom_image" and self.engine.bg_custom_path and os.path.exists(self.engine.bg_custom_path):
                self.engine.load_custom_background(self.engine.bg_custom_path)
            self._sync_roi_spins(); self._refresh_calib_combo(); self._update_scale_label()
            self.canvas.update(); self._reprocess_current()
            self._set_status(f"Loaded experiment config: {Path(path).name}")
        except Exception as exc:
            QMessageBox.critical(self, "Load failed", f"Could not load preset:\n{exc}")

    def _on_save_rois(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Tank ROIs", "tank_rois.json", "JSON (*.json)")
        if not path:
            return
        save_rois(path, self.engine.wells, self.engine.proc_w, self.engine.proc_h,
                  extra={"default_px_per_cm": self.default_px_per_cm,
                         "well_px_per_cm": {str(k): v for k, v in self.well_px_per_cm.items()}})
        self._set_status(f"Saved {len(self.engine.wells)} Tank ROIs")

    def _on_load_rois(self):
        path, _ = QFileDialog.getOpenFileName(self, "Load Tank ROIs", "", "JSON (*.json)")
        if not path:
            return
        try:
            wells, payload = load_rois(path, self.engine.proc_w, self.engine.proc_h)
        except Exception as exc:
            QMessageBox.critical(self, "Load failed", f"Could not load ROIs:\n{exc}")
            return
        self.engine.set_wells(wells, reset=True)
        self.trajectories = {w.well_id: deque(maxlen=4000) for w in wells}
        self.well_px_per_cm = {int(k): float(v) for k, v in (payload.get("well_px_per_cm") or {}).items()}
        self.default_px_per_cm = payload.get("default_px_per_cm")
        self.canvas.selected_well_id = wells[0].well_id if wells else None
        self._sync_roi_spins(); self._refresh_calib_combo(); self._update_scale_label(); self.canvas.update()
        self._set_status(f"Loaded {len(wells)} Tank ROIs")

    # ======================================================================
    # Background
    # ======================================================================
    def _on_bg_toggled(self, enabled: bool):
        self.engine.bg_enabled = bool(enabled)
        self.engine.reset_trackers(); self._reprocess_current()

    def _on_bg_method_changed(self, method: str):
        self.engine.bg_method = str(method)
        if method == "custom_image":
            if self.engine.bg_custom_path and os.path.exists(self.engine.bg_custom_path):
                self.engine.load_custom_background(self.engine.bg_custom_path)
                self._reprocess_current()
            return
        if self.current_video_path and self.engine.bg_enabled:
            self._start_bg_build()

    def _on_load_bg_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Custom Background Image", "",
                                               "Images (*.png *.jpg *.jpeg *.tif *.tiff)")
        if path and self.engine.load_custom_background(path):
            self.combo_bg_method.blockSignals(True); self.combo_bg_method.setCurrentText("custom_image"); self.combo_bg_method.blockSignals(False)
            self._reprocess_current()
            self._set_status(f"Loaded custom BG: {os.path.basename(path)}")

    def _on_save_bg_image(self):
        if self.engine.bg_green is None:
            QMessageBox.information(self, "No Background", "Build or load a background model first.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export Background Model", "background_model.png", "PNG (*.png)")
        if path:
            cv2.imwrite(path, self.engine.bg_green)

    def _start_bg_build(self):
        if not self.current_video_path:
            return
        if self.engine.bg_method == "custom_image" and self.engine.bg_custom_path:
            self.engine.load_custom_background(self.engine.bg_custom_path)
            self._seek_and_process(0)
            return
        self._set_playing(False)
        self.btn_rebuild_bg.setEnabled(False)
        n = self.spin_bg_samples.value(); m = self.combo_bg_method.currentText()
        self._set_status(f"Building {n}-frame {m} background…")
        self._bg_thread = BgBuildThread(self.engine, self.current_video_path, m, n)
        self._bg_thread.progress.connect(lambda c, t: self._set_status(f"Building {m} BG: {c}/{t}…"))
        self._bg_thread.finished_bg.connect(self._on_bg_done)
        self._bg_thread.start()

    def _on_bg_done(self, ok: bool):
        self.btn_rebuild_bg.setEnabled(True)
        self._set_status(f"{self.engine.bg_method.upper()} background ready." if ok
                         else "Warning: BG build failed — using blur fallback.")
        self._seek_and_process(0)

    # ======================================================================
    # ROIs / grid / scale
    # ======================================================================
    def _generate_grid_tanks(self, rows: int, cols: int, shape: str):
        default_animals = self.spin_expected.value() if hasattr(self, "spin_expected") else 1
        wells = make_grid_rois(rows, cols, shape, self.engine.proc_w, self.engine.proc_h,
                               expected_animals=int(default_animals))
        self.engine.set_wells(wells, reset=True)
        self.trajectories = {w.well_id: deque(maxlen=4000) for w in wells}
        self.canvas.selected_well_id = wells[0].well_id if wells else None
        self._sync_roi_spins(); self._refresh_calib_combo(); self._update_scale_label(); self.canvas.update()
        self._refresh_ep_arena_combo()
        self._set_status(f"Generated {rows}x{cols} ({shape}) grid: Tanks 1..{len(wells)} (Top-Right → Left)")

    def _selected_well(self) -> Optional[WellROI]:
        return next((w for w in self.engine.wells if w.well_id == self.canvas.selected_well_id), None)

    def _sync_roi_spins(self):
        well = self._selected_well()
        if well is None:
            self.lbl_sel_well.setText("Selected: None"); return
        self.lbl_sel_well.setText(f"Selected: Tank {well.well_id}")
        self.combo_roi_shape.blockSignals(True); self.combo_roi_shape.setCurrentText(well.shape); self.combo_roi_shape.blockSignals(False)
        self.spin_roi_ry.setEnabled(well.shape == "rect")
        for sp, val in ((self.spin_roi_x, well.cx), (self.spin_roi_y, well.cy),
                        (self.spin_roi_r, well.half_w), (self.spin_roi_ry, well.half_h)):
            sp.blockSignals(True); sp.setValue(val); sp.blockSignals(False)
        effective_animals = max(1, int(getattr(well, "expected_animals", 0) or self.engine.expected_worms_per_tank or 1))
        if hasattr(self, "spin_roi_animals"):
            self.spin_roi_animals.blockSignals(True)
            self.spin_roi_animals.setValue(effective_animals)
            self.spin_roi_animals.blockSignals(False)
        if hasattr(self, "spin_expected"):
            self.spin_expected.blockSignals(True)
            self.spin_expected.setValue(effective_animals)
            self.spin_expected.blockSignals(False)

    def _on_expected_all(self, value: int):
        """Bulk setter (Segmentation tab): set the cap on every tank ROI."""
        value = max(1, int(value))
        self.engine.expected_worms_per_tank = value
        for well in self.engine.wells:
            well.expected_animals = value
        if hasattr(self, "spin_roi_animals"):
            self.spin_roi_animals.blockSignals(True)
            self.spin_roi_animals.setValue(value)
            self.spin_roi_animals.blockSignals(False)
        self.canvas.update()

    def _on_roi_animals_edited(self, value: int):
        """Per-ROI editor (Tank ROIs tab): cap only the selected tank."""
        well = self._selected_well()
        if well is None:
            return
        well.expected_animals = max(1, int(value))
        if hasattr(self, "spin_expected"):
            self.spin_expected.blockSignals(True)
            self.spin_expected.setValue(well.expected_animals)
            self.spin_expected.blockSignals(False)
        self._set_status(f"Tank {well.well_id}: max animals set to {well.expected_animals}")
        self.canvas.update()
        self._reprocess_current()

    def _on_roi_shape_changed(self, shape: str):
        well = self._selected_well()
        if well is None:
            return
        well.shape = shape
        well.ry = well.r if shape == "rect" else None
        self.engine._roi_mask_cache.clear(); self.engine.reset_trackers(well.well_id)
        self._sync_roi_spins(); self.canvas.update(); self._reprocess_current()

    def _on_roi_spin_edited(self):
        well = self._selected_well()
        if well is None:
            return
        well.cx, well.cy, well.r = self.spin_roi_x.value(), self.spin_roi_y.value(), self.spin_roi_r.value()
        if well.shape == "rect":
            well.ry = self.spin_roi_ry.value()
        self.engine._roi_mask_cache.clear(); self.engine.reset_trackers(well.well_id)
        self._refresh_calib_combo(); self.canvas.update()

    def _on_delete_roi(self):
        wid = self.canvas.selected_well_id
        if wid is None:
            return
        self.engine.set_wells([w for w in self.engine.wells if w.well_id != wid], reset=False)
        self.trajectories.pop(wid, None); self.well_px_per_cm.pop(wid, None)
        self.canvas.selected_well_id = self.engine.wells[0].well_id if self.engine.wells else None
        self._sync_roi_spins(); self._refresh_calib_combo(); self._update_scale_label(); self.canvas.update()

    def _refresh_calib_combo(self):
        self.combo_calib_well.blockSignals(True); self.combo_calib_well.clear()
        sel = 0
        for i, w in enumerate(self.engine.wells):
            dim = f"W={w.span_x_px:.1f}xH={w.span_y_px:.1f}px" if w.shape == "rect" else f"D={w.span_x_px:.1f}px"
            self.combo_calib_well.addItem(f"Tank {w.well_id} ({dim})", w.well_id)
            if w.well_id == self.canvas.selected_well_id:
                sel = i
        if self.engine.wells:
            self.combo_calib_well.setCurrentIndex(sel)
        self.combo_calib_well.blockSignals(False)
        if hasattr(self, "combo_ep_arena"):
            self._refresh_ep_arena_combo()

    def _on_calib_combo(self, idx: int):
        if idx < 0:
            return
        wid = self.combo_calib_well.itemData(idx)
        if wid is not None:
            self.canvas.selected_well_id = wid
            self._sync_roi_spins(); self.canvas.update()

    def _update_scale_label(self):
        wid = self.combo_calib_well.currentData()
        scale = self.well_px_per_cm.get(wid, self.default_px_per_cm) if wid is not None else self.default_px_per_cm
        self.lbl_scale_info.setText(f"Scale: {scale:.2f} px/cm ({10.0/scale:.4f} mm/px)" if scale and scale > 0
                                    else "Scale: Uncalibrated (px only)")

    def _on_calibrate(self):
        wid = self.combo_calib_well.currentData()
        well = next((w for w in self.engine.wells if w.well_id == wid), None)
        known = float(self.spin_known_cm.value())
        if well is None or known <= 1e-6:
            return
        self.default_px_per_cm = well.span_x_px / known
        if self.chk_apply_all.isChecked():
            for w in self.engine.wells:
                self.well_px_per_cm[w.well_id] = self.default_px_per_cm
        else:
            self.well_px_per_cm[well.well_id] = self.default_px_per_cm
        self._update_scale_label(); self._reprocess_current()

    def _on_rois_changed(self):
        self._sync_roi_spins(); self._refresh_calib_combo(); self._update_scale_label()
        self._refresh_ep_arena_combo()

    def _on_well_selected(self, _wid: int):
        self._sync_roi_spins(); self._refresh_calib_combo()
        self._refresh_ep_arena_combo()

    def _set_mode(self, mode: str):
        self.canvas.interaction_mode = mode
        self.btn_draw_circle.setChecked(mode == "draw_circle")
        self.btn_draw_rect.setChecked(mode == "draw_rect")
        self.btn_edit_roi.setChecked(mode == "edit")
        self.canvas.setCursor(Qt.CursorShape.CrossCursor if mode != "edit" else Qt.CursorShape.SizeAllCursor)
        self.canvas.update()

    def _set_overlay(self, attr: str, val: bool):
        setattr(self.canvas, attr, bool(val))
        if attr == "show_mask":
            self._reprocess_current()
        else:
            self.canvas.update()

    def _clear_trails(self):
        self.trajectories = {w.well_id: deque(maxlen=4000) for w in self.engine.wells}
        self.canvas.update()

    # ======================================================================
    # Video playlist / playback
    # ======================================================================
    def _set_status(self, msg: str):
        self.lbl_status.setText(f"Status: {msg}")
        self.statusBar().showMessage(msg, 8000)

    def _tour_controller(self):
        ctrl = getattr(self, "_tour_ctrl", None)
        if ctrl is None:
            from annelitrack.ui.onboarding import TourController

            ctrl = TourController(self)
            self._tour_ctrl = ctrl
        return ctrl

    def _on_help_clicked(self):
        """Open the detailed Help browser; optionally (re)start the guided tour."""
        from annelitrack.ui.onboarding import HelpDialog

        ctrl = self._tour_controller()
        dlg = HelpDialog(self, settings=ctrl.settings)
        dlg.exec()
        if dlg.start_requested:
            ctrl.start()

    def _on_add_videos(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Select Raw Videos", "",
                                                 "Videos (*.mp4 *.avi *.mov *.mkv *.webm);;All Files (*)")
        for f in files:
            if f not in self.video_paths:
                self.video_paths.append(f)
                item = QListWidgetItem(os.path.basename(f)); item.setData(Qt.ItemDataRole.UserRole, f)
                self.video_list.addItem(item)
        if files and self.current_video_path is None:
            self.video_list.setCurrentItem(self.video_list.item(0))
            self._load_video(files[0])

    def _on_clear_videos(self):
        self._set_playing(False)
        if self.cap is not None:
            self.cap.release(); self.cap = None
        self.video_paths.clear(); self.video_list.clear(); self.current_video_path = None
        self._last_frame_bgr = None

    def _on_video_selected(self, item: QListWidgetItem):
        self._load_video(item.data(Qt.ItemDataRole.UserRole))

    def _load_video(self, path: str):
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None
        try:
            self.cap = cv2.VideoCapture(path)
            opened = self.cap.isOpened()
        except Exception:
            opened = False
        if not opened:
            QMessageBox.warning(self, "Video Error", f"Could not open video:\n{path}")
            self.cap = None
            return
        self.current_video_path = path
        self.video_fps = self.cap.get(cv2.CAP_PROP_FPS) or 30.0
        self.total_frames = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        vw = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 640
        vh = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 480
        target_w = self.engine.proc_w
        target_h = max(120, int(round(target_w * vh / max(1, vw))))
        old_w, old_h = self.engine.proc_w, self.engine.proc_h
        if (target_w, target_h) != (old_w, old_h):
            self.engine.set_resolution(target_w, target_h)
            sx, sy = target_w / old_w, target_h / old_h
            sr = min(sx, sy)
            for w in self.engine.wells:
                w.cx *= sx; w.cy *= sy
                w.r *= sx if w.shape == "rect" else sr
                if w.ry is not None:
                    w.ry *= sy
            self.engine.set_wells(self.engine.wells, reset=True)
            self.well_px_per_cm = {k: v * sr for k, v in self.well_px_per_cm.items()}
            if self.default_px_per_cm is not None:
                self.default_px_per_cm *= sr
            self._sync_roi_spins(); self._refresh_calib_combo(); self._update_scale_label()
        self._clear_trails()
        self.slider_seek.setMaximum(max(1, self.total_frames - 1)); self.slider_seek.setValue(0)
        self._start_bg_build()

    def _set_playing(self, playing: bool):
        self.is_playing = bool(playing)
        self.btn_play_pause.setText("Pause" if self.is_playing else "Play")

    def _toggle_play(self):
        if self.cap is not None:
            self._set_playing(not self.is_playing)

    def _step_frame(self):
        self._set_playing(False)
        self._read_next_frame()

    def _on_seek(self, frame_idx: int):
        if self.cap is None:
            return
        self.cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
        self.engine.reset_trackers()
        self._read_next_frame()

    def _seek_and_process(self, frame_idx: int):
        self._on_seek(frame_idx)

    def _on_timer_tick(self):
        if self.is_playing and self.cap is not None:
            try:
                self._read_next_frame()
            except Exception as exc:  # a bad frame must never crash playback
                self._set_playing(False)
                self._set_status(f"Playback stopped: {exc}")

    def _read_next_frame(self):
        if self.cap is None:
            return
        try:
            ret, frame = self.cap.read()
            if not ret or frame is None:
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                self.engine.reset_trackers()
                ret, frame = self.cap.read()
                if not ret or frame is None:
                    return
        except Exception:
            return  # unreadable/corrupt video tail: keep last shown frame
        self._last_frame_bgr = frame
        self._process_frame(frame)

    def _process_frame(self, frame):
        try:
            dt = 1.0 / max(1.0, self.video_fps)
            proc_bgr, results = self.engine.process_frame(frame, dt=dt, include_mask=self.canvas.show_mask)
        except Exception as exc:  # segmentation hiccup: pause, tell user, keep UI alive
            self._set_playing(False)
            self._set_status(f"Frame processing failed ({exc}) — playback paused.")
            return
        for res in results:
            if res is None:
                continue
            traj = self.trajectories.setdefault(res.well_id, deque(maxlen=4000))
            if not traj or math.hypot(res.mid_x - traj[-1][0], res.mid_y - traj[-1][1]) >= 0.6:
                traj.append((res.mid_x, res.mid_y))
        try:
            self.canvas.set_frame_data(proc_bgr, results, self.trajectories)
        except Exception:
            pass  # display glitch must not take the app down
        # Endpoints-tab zone preview (proc coordinates match well ROIs):
        # throttled so playback stays smooth.
        self._ep_preview_tick += 1
        if self._ep_preview_tick % 15 == 1 and hasattr(self, "ep_preview"):
            try:
                self.ep_preview.set_frame_bgr(proc_bgr)
                self._update_ep_preview()
            except Exception:
                pass
        try:
            pos = int(self.cap.get(cv2.CAP_PROP_POS_FRAMES)) if self.cap is not None else 0
        except Exception:
            pos = 0
        self.slider_seek.blockSignals(True)
        self.slider_seek.setValue(min(self.slider_seek.maximum(), pos))
        self.slider_seek.blockSignals(False)
        self.lbl_frame_info.setText(f"Frame: {pos} / {self.total_frames}")
        self._update_telemetry(results)

    def _reprocess_current(self):
        if not self.is_playing and self._last_frame_bgr is not None:
            self._process_frame(self._last_frame_bgr)

    def _update_telemetry(self, results: List[Optional[WellTrackingResult]]):
        total = len(self.engine.wells)
        expected = total * self.engine.expected_worms_per_tank
        detected = sum(1 for r in results if r is not None)
        bg = "#065f46" if detected == expected and total else ("#92400e" if detected else "#991b1b")
        self.lbl_blob_badge.setStyleSheet(f"background-color:{bg};color:#f8fafc;font-weight:bold;padding:3px 8px;border-radius:4px;")
        self.lbl_blob_badge.setText(f"Tanks Detected: {detected}/{total} (Exp {expected})")
        lines = []
        for well in sorted(self.engine.wells, key=lambda w: w.well_id):
            res = next((r for r in results if r and r.well_id == well.well_id), None)
            if res is None:
                lines.append(f"T{well.well_id}: NO SIGNAL")
            else:
                tag = "COILED" if res.is_coiled else ("WALL" if res.thigmotaxis_pct > 60 else "OK")
                scale = self.well_px_per_cm.get(well.well_id, self.default_px_per_cm)
                if scale and scale > 0:
                    len_s, spd_s = f"{res.body_length_px/scale:4.2f}cm", f"{res.mid_speed_px_s/scale:4.2f}cm/s"
                else:
                    len_s, spd_s = f"{res.body_length_px:4.1f}px", f"{res.mid_speed_px_s:5.1f}px/s"
                lines.append(f"T{well.well_id} [{tag}|b:{res.blob_count}] | Mid:({res.mid_x:5.1f},{res.mid_y:5.1f}) | Len:{len_s} | Spd:{spd_s}")
        self.txt_telemetry.setText("\n".join(lines) if lines else "No Tank ROIs defined.")

    # ======================================================================
    # Batch export
    # ======================================================================
    def _on_batch_clicked(self):
        if self._export_thread is not None and self._export_thread.isRunning():
            self._export_thread.cancel()
            # Remove ALL progress immediately; the pipeline stops the current
            # video at the next frame and _on_batch_done restores the button.
            self.prog_export.setVisible(False); self.prog_export.setValue(0)
            self.prog_frames.setVisible(False); self.prog_frames.setValue(0)
            self.lbl_export_frame.setVisible(False); self.lbl_export_frame.setText("")
            self.btn_fast_export.setText("Cancelling…")
            self.btn_fast_export.setEnabled(False)
            self._set_status("Cancelling batch export — stopping the current video…")
            return
        targets = list(self.video_paths) or ([self.current_video_path] if self.current_video_path else [])
        if not targets:
            QMessageBox.information(self, "No Videos", "Add or load at least one video first.")
            return
        if not self.engine.wells:
            QMessageBox.warning(self, "No Tank ROIs", "Define at least one tank ROI before batch export.")
            return
        out_dir = QFileDialog.getExistingDirectory(self, "Output folder for batch results",
                                                    str(Path(targets[0]).parent))
        if not out_dir:
            return
        self._set_playing(False)
        try:
            base_cfg = self.make_app_config(targets[0], out_dir)
        except Exception as exc:
            QMessageBox.critical(self, "Config error", str(exc)); return
        self.btn_fast_export.setText("Cancel Batch Export")
        self.btn_fast_export.setStyleSheet("background-color:#dc2626;color:white;font-weight:bold;padding:7px;")
        self.prog_export.setVisible(True); self.prog_export.setRange(0, max(1, len(targets))); self.prog_export.setValue(0)
        self.lbl_export_frame.setVisible(True); self.lbl_export_frame.setText("Starting…")
        self.prog_frames.setVisible(True); self.prog_frames.setRange(0, 0); self.prog_frames.setValue(0)
        self._export_thread = BatchExportThread(base_cfg, targets, out_dir)
        self._export_thread.progress.connect(self._on_batch_progress)
        self._export_thread.frame_progress.connect(self._on_batch_frame_progress)
        self._export_thread.finished_batch.connect(self._on_batch_done)
        self._export_thread.start()

    def _on_batch_progress(self, done: int, total: int, msg: str):
        self.prog_export.setMaximum(max(1, total)); self.prog_export.setValue(done)
        self._set_status(msg)

    def _on_batch_frame_progress(self, frame_done: int, frame_total: int,
                                 video_idx: int, video_count: int, msg: str):
        """Realtime per-frame tracking progress from the pipeline callback."""
        if frame_total > 0:
            self.prog_frames.setRange(0, frame_total)
            self.prog_frames.setValue(min(frame_done, frame_total))
        else:  # container reported no frame count: busy bar, count in the label
            self.prog_frames.setRange(0, 0)
            self.prog_frames.setValue(0)
        prefix = f"Video {video_idx}/{video_count} · " if video_count > 1 else ""
        self.lbl_export_frame.setText(f"{prefix}{msg}")
        self._set_status(f"{prefix}{msg}")

    def _on_batch_done(self, ok: bool, msg: str):
        self.btn_fast_export.setText("Batch Export All (MP4 · CSV · Traj · Heat · Endpoints)")
        self.btn_fast_export.setStyleSheet("background-color:#059669;color:white;font-weight:bold;padding:7px;")
        self.btn_fast_export.setEnabled(True)
        # Remove/reset every progress indicator, including after a cancel.
        self.prog_export.setVisible(False); self.prog_export.setValue(0)
        self.prog_frames.setVisible(False); self.prog_frames.setValue(0)
        self.lbl_export_frame.setVisible(False); self.lbl_export_frame.setText("")
        self._set_status(msg)
        if ok:
            QMessageBox.information(self, "Batch Export Complete", msg)
        elif "cancelled" not in msg.lower():
            QMessageBox.warning(self, "Batch Export Error", msg)

    def closeEvent(self, event):  # noqa: N802 (Qt naming)
        """Clean shutdown: stop timers/threads and release the video capture.

        Destroying a window while a QThread is still running is a classic
        Qt crash, so worker threads are always joined (bounded wait) here.
        """
        try:
            self._timer.stop()
        except Exception:
            pass
        self._set_playing(False)
        # A running batch cannot finish instantly: ask, cancel, then join.
        if self._export_thread is not None and self._export_thread.isRunning():
            reply = QMessageBox.question(
                self, "Batch export running",
                "A batch export is still running. Cancel it and exit?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                self._timer.start(33)
                return
            self._export_thread.cancel()
            self._export_thread.wait(5000)
        if self._bg_thread is not None and self._bg_thread.isRunning():
            self._bg_thread.wait(5000)
        if self._ep_thread is not None and self._ep_thread.isRunning():
            self._ep_thread.wait(5000)
            if self._ep_thread.isRunning():
                event.ignore()
                self._timer.start(33)
                return
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None
        event.accept()


def _install_exception_hook() -> None:
    """Last-resort crash guard: log the traceback and inform the user
    instead of dying with a bare Python traceback on the desktop."""
    import sys
    import traceback

    def hook(exc_type, exc_value, exc_tb):
        traceback.print_exception(exc_type, exc_value, exc_tb, file=sys.stderr)
        app = QApplication.instance()
        if app is not None:
            try:
                QMessageBox.critical(
                    None, "AnneliTrack — unexpected error",
                    "An unexpected error occurred, but AnneliTrack is still running.\n\n"
                    f"{exc_type.__name__}: {exc_value}\n\n"
                    "Full details were printed to the terminal/console.")
            except Exception:
                pass

    sys.excepthook = hook


def main(argv=None) -> int:
    app = QApplication(argv if argv is not None else [])
    app.setStyle("Fusion")
    app.setStyleSheet(APP_QSS)
    _install_exception_hook()

    # Optional overrides for automation/CI: ANNELITRACK_NO_SPLASH=1 skips the
    # splash; ANNELITRACK_SPLASH_MS=<ms> changes its duration (default 5000).
    splash_ms = 5000
    try:
        splash_ms = int(os.environ.get("ANNELITRACK_SPLASH_MS", "5000"))
    except ValueError:
        splash_ms = 5000
    if os.environ.get("ANNELITRACK_NO_SPLASH") == "1":
        splash_ms = 0

    win = None
    if splash_ms > 0:
        from annelitrack.ui.splash import start_splash

        # Splash shows for splash_ms while the window is built hidden behind
        # it, then the window appears maximized (full width/height).
        # Keep the returned splash referenced until exec() returns.
        _splash_ref = start_splash(AnneliTrackWindow, duration_ms=splash_ms)
        win = getattr(app, "_annelitrack_main_window", None)
    else:
        from annelitrack.ui.splash import show_fullscreen_window

        win = AnneliTrackWindow()
        show_fullscreen_window(win)

    # First-run guided tour (step-by-step coach marks): shown once, after the
    # splash/window appears; Skip Training or finishing hides it permanently
    # via QSettings. ANNELITRACK_NO_ONBOARDING=1 opts out; =ONBOARDING force-shows.
    if win is not None:
        from annelitrack.ui.onboarding import maybe_start_onboarding

        delay_ms = (splash_ms + 800) if splash_ms > 0 else 600
        QTimer.singleShot(delay_ms, lambda: maybe_start_onboarding(win))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
