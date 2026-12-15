"""Interactive tracking canvas: video frame + tank ROIs + overlays.

Adapted from the reference PyQt6 engine canvas: draw/move/resize circle and
rectangle tank ROIs directly on the frame, with live spine, trajectory,
mask and naive-centroid overlays rendered by QPainter.
"""

from __future__ import annotations

import math
from collections import deque
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from annelitrack.engine import PolychaeteTrackerEngine, WellTrackingResult
from annelitrack.roi import WellROI


class TrackingCanvasWidget(QWidget):
    rois_changed = pyqtSignal()
    well_selected = pyqtSignal(int)

    WELL_COLORS = ["#0284c7", "#7c3aed", "#059669", "#d97706",
                   "#db2777", "#0d9488", "#2563eb", "#dc2626"]

    def __init__(self, engine: PolychaeteTrackerEngine, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.setMinimumSize(640, 480)
        self.setMouseTracking(True)

        self.current_qimage: Optional[QImage] = None
        self.latest_results: List[Optional[WellTrackingResult]] = []
        self.trajectories: Dict[int, deque] = {}

        self.show_spine = True
        self.show_centroid = True
        self.show_trajectory = True
        self.show_mask = False
        self.show_naive = False
        self.show_wells = True

        self.interaction_mode = "edit"  # edit | draw_circle | draw_rect
        self.selected_well_id: Optional[int] = None
        self._drag_state: Optional[dict] = None
        self._draft_shape: Optional[dict] = None

    # -- frame data ---------------------------------------------------------
    def set_frame_data(self, proc_bgr: np.ndarray,
                       results: List[Optional[WellTrackingResult]],
                       trajectories: Dict[int, deque]):
        rgb = cv2.cvtColor(proc_bgr, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        self.current_qimage = QImage(rgb.data, w, h, ch * w, QImage.Format.Format_RGB888).copy()
        self.latest_results = results
        self.trajectories = trajectories
        self.update()

    # -- coordinate mapping ---------------------------------------------------
    def _get_image_rect(self) -> QRectF:
        w_widget, h_widget = self.width(), self.height()
        aspect = self.engine.proc_w / max(1, self.engine.proc_h)
        if w_widget / max(1, h_widget) > aspect:
            draw_h, draw_w = h_widget, h_widget * aspect
        else:
            draw_w, draw_h = w_widget, w_widget / aspect
        return QRectF((w_widget - draw_w) * 0.5, (h_widget - draw_h) * 0.5, draw_w, draw_h)

    def _widget_to_proc(self, pos: QPointF) -> Tuple[float, float]:
        rect = self._get_image_rect()
        return (
            (pos.x() - rect.x()) / max(1.0, rect.width()) * self.engine.proc_w,
            (pos.y() - rect.y()) / max(1.0, rect.height()) * self.engine.proc_h,
        )

    def _proc_to_widget(self, px: float, py: float) -> QPointF:
        rect = self._get_image_rect()
        return QPointF(
            rect.x() + px / self.engine.proc_w * rect.width(),
            rect.y() + py / self.engine.proc_h * rect.height(),
        )

    # -- mouse interaction ------------------------------------------------------
    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        px, py = self._widget_to_proc(event.position())
        if self.interaction_mode == "draw_circle":
            self._drag_state = {"type": "draw_circle", "cx": px, "cy": py}
            self._draft_shape = {"shape": "circle", "cx": px, "cy": py, "rx": 10.0, "ry": 10.0}
            self.update(); return
        if self.interaction_mode == "draw_rect":
            self._drag_state = {"type": "draw_rect", "x0": px, "y0": py}
            self._draft_shape = {"shape": "rect", "cx": px, "cy": py, "rx": 8.0, "ry": 8.0}
            self.update(); return
        # edit mode: resize handle first, then move
        for well in self.engine.wells:
            hx, hy = (well.cx + well.half_w, well.cy + well.half_h) if well.shape == "rect" else (well.cx + well.half_w, well.cy)
            on_ring = well.shape == "circle" and abs(math.hypot(px - well.cx, py - well.cy) - well.half_w) < 6.0
            if math.hypot(px - hx, py - hy) < 11.0 or on_ring:
                self.selected_well_id = well.well_id
                self.well_selected.emit(well.well_id)
                self._drag_state = {"type": "resize", "well": well}
                self.update(); return
        for well in self.engine.wells:
            if well.contains(px, py):
                self.selected_well_id = well.well_id
                self.well_selected.emit(well.well_id)
                self._drag_state = {"type": "move", "well": well,
                                    "offset_x": px - well.cx, "offset_y": py - well.cy}
                self.update(); return

    def mouseMoveEvent(self, event):
        if not self._drag_state:
            return
        px, py = self._widget_to_proc(event.position())
        dtype = self._drag_state["type"]
        if dtype == "draw_circle":
            cx, cy = self._drag_state["cx"], self._drag_state["cy"]
            r = max(12.0, min(min(self.engine.proc_w, self.engine.proc_h) * 0.48, math.hypot(px - cx, py - cy)))
            self._draft_shape = {"shape": "circle", "cx": cx, "cy": cy, "rx": r, "ry": r}
        elif dtype == "draw_rect":
            x0, y0 = self._drag_state["x0"], self._drag_state["y0"]
            x1 = max(2.0, min(self.engine.proc_w - 2.0, px)); y1 = max(2.0, min(self.engine.proc_h - 2.0, py))
            self._draft_shape = {"shape": "rect", "cx": 0.5 * (x0 + x1), "cy": 0.5 * (y0 + y1),
                                 "rx": max(10.0, 0.5 * abs(x1 - x0)), "ry": max(10.0, 0.5 * abs(y1 - y0))}
        elif dtype == "move":
            well: WellROI = self._drag_state["well"]
            well.cx = max(10.0, min(self.engine.proc_w - 10.0, px - self._drag_state["offset_x"]))
            well.cy = max(10.0, min(self.engine.proc_h - 10.0, py - self._drag_state["offset_y"]))
            self.rois_changed.emit()
        elif dtype == "resize":
            well: WellROI = self._drag_state["well"]
            if well.shape == "rect":
                well.r = max(12.0, min(self.engine.proc_w * 0.49, abs(px - well.cx)))
                well.ry = max(12.0, min(self.engine.proc_h * 0.49, abs(py - well.cy)))
            else:
                well.r = max(15.0, min(min(self.engine.proc_w, self.engine.proc_h) * 0.48,
                                       math.hypot(px - well.cx, py - well.cy)))
                well.ry = well.r
            self.rois_changed.emit()
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self._drag_state:
            return
        dtype = self._drag_state["type"]
        self._drag_state = None
        if dtype in ("draw_circle", "draw_rect") and self._draft_shape is not None:
            shp, self._draft_shape = self._draft_shape, None
            if shp["rx"] >= 12.0 and shp["ry"] >= 12.0:
                nid = max([w.well_id for w in self.engine.wells], default=0) + 1
                self.engine.wells.append(WellROI(
                    well_id=nid, cx=shp["cx"], cy=shp["cy"], r=shp["rx"], shape=shp["shape"],
                    ry=shp["ry"] if shp["shape"] == "rect" else None))
                self.engine.reset_trackers(nid)
                self.selected_well_id = nid
                self.well_selected.emit(nid)
                self.rois_changed.emit()
        elif dtype in ("move", "resize"):
            if self.selected_well_id is not None:
                self.engine.reset_trackers(self.selected_well_id)
            self.rois_changed.emit()
        self.update()

    # -- painting ---------------------------------------------------------------
    def paintEvent(self, event):  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#0f172a"))
        img_rect = self._get_image_rect()
        if self.current_qimage is None:
            painter.setPen(QColor("#94a3b8"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             "Add a video from the playlist to begin tracking")
            return
        painter.drawImage(img_rect, self.current_qimage)
        sx = img_rect.width() / self.engine.proc_w
        sy = img_rect.height() / self.engine.proc_h

        if self.show_mask:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(16, 185, 129, 105))
            for res in self.latest_results:
                if res is None or res.mask_patch is None:
                    continue
                mask, ox, oy = res.mask_patch
                ys, xs = np.where(mask > 0)
                for x, y in zip(xs[::2], ys[::2]):
                    pt = self._proc_to_widget(ox + x, oy + y)
                    painter.drawRect(QRectF(pt.x(), pt.y(), max(2.0, sx * 2), max(2.0, sy * 2)))

        if self.show_trajectory:
            for wid, pts in self.trajectories.items():
                if len(pts) < 2:
                    continue
                from annelitrack.spine import smooth_trajectory_points

                sm = smooth_trajectory_points(list(pts), passes=1)
                col = QColor(self.WELL_COLORS[(wid - 1) % len(self.WELL_COLORS)])
                col.setAlpha(210)
                pen = QPen(col, 2.2); pen.setCapStyle(Qt.PenCapStyle.RoundCap); pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen); painter.setBrush(Qt.BrushStyle.NoBrush)
                path = QPainterPath(self._proc_to_widget(sm[0][0], sm[0][1]))
                for p in sm[1:]:
                    path.lineTo(self._proc_to_widget(p[0], p[1]))
                painter.drawPath(path)

        if self.show_wells or self.interaction_mode != "edit" or self._draft_shape is not None:
            painter.setFont(QFont("Monospace", 10, QFont.Weight.Bold))
            for well in self.engine.wells:
                is_sel = well.well_id == self.selected_well_id
                center_w = self._proc_to_widget(well.cx, well.cy)
                rx, ry = well.half_w * sx, well.half_h * sy
                pen = QPen(QColor("#06b6d4") if is_sel else QColor("#f59e0b"), 2.4 if is_sel else 1.6)
                if not is_sel:
                    pen.setStyle(Qt.PenStyle.DashLine)
                painter.setPen(pen); painter.setBrush(Qt.BrushStyle.NoBrush)
                tag_pt = self._proc_to_widget(well.cx - well.half_w + 4, well.cy - well.half_h + 4)
                if well.shape == "rect":
                    painter.drawRect(QRectF(center_w.x() - rx, center_w.y() - ry, 2 * rx, 2 * ry))
                    handle_pt = self._proc_to_widget(well.cx + well.half_w, well.cy + well.half_h)
                else:
                    painter.drawEllipse(center_w, rx, ry)
                    handle_pt = self._proc_to_widget(well.cx + well.half_w, well.cy)
                tag_text = f"T{well.well_id}"
                if int(getattr(well, "expected_animals", 1) or 1) > 1:
                    tag_text += f" x{well.expected_animals}"
                tag_w = painter.fontMetrics().horizontalAdvance(tag_text) + 10
                painter.fillRect(QRectF(tag_pt.x(), tag_pt.y(), tag_w, 18),
                                 QColor("#0891b2") if is_sel else QColor(15, 23, 42, 210))
                painter.setPen(QColor("#ffffff"))
                painter.drawText(QPointF(tag_pt.x() + 5, tag_pt.y() + 13), tag_text)
                if self.interaction_mode == "edit":
                    painter.setBrush(QBrush(QColor("#06b6d4") if is_sel else QColor("#f59e0b")))
                    painter.setPen(QPen(QColor("#ffffff"), 1.5))
                    painter.drawEllipse(center_w, 5.0, 5.0)
                    painter.setBrush(QBrush(QColor("#ffffff")))
                    painter.setPen(QPen(QColor("#06b6d4") if is_sel else QColor("#d97706"), 2.0))
                    painter.drawRect(QRectF(handle_pt.x() - 5, handle_pt.y() - 5, 10, 10))

        if self._draft_shape is not None:
            shp = self._draft_shape
            c_pt = self._proc_to_widget(shp["cx"], shp["cy"])
            painter.setPen(QPen(QColor("#10b981"), 2.2, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(16, 185, 129, 35))
            if shp["shape"] == "rect":
                painter.drawRect(QRectF(c_pt.x() - shp["rx"] * sx, c_pt.y() - shp["ry"] * sy,
                                        2 * shp["rx"] * sx, 2 * shp["ry"] * sy))
            else:
                painter.drawEllipse(c_pt, shp["rx"] * sx, shp["ry"] * sy)

        for res in self.latest_results:
            if res is None:
                continue
            if self.show_naive:
                n_pt = self._proc_to_widget(*res.naive_centroid)
                m_pt = self._proc_to_widget(res.mid_x, res.mid_y)
                painter.setPen(QPen(QColor("#f43f5e"), 1.4, Qt.PenStyle.DashLine))
                painter.drawLine(n_pt, m_pt)
                pen_x = QPen(QColor("#f43f5e"), 2.0); painter.setPen(pen_x)
                painter.drawLine(QPointF(n_pt.x() - 4, n_pt.y() - 4), QPointF(n_pt.x() + 4, n_pt.y() + 4))
                painter.drawLine(QPointF(n_pt.x() + 4, n_pt.y() - 4), QPointF(n_pt.x() - 4, n_pt.y() + 4))
            if self.show_spine and len(res.spine) > 1:
                painter.setPen(QPen(QColor("#f43f5e") if res.is_coiled else QColor("#06b6d4"), 2.6))
                prev = self._proc_to_widget(res.spine[0, 0], res.spine[0, 1])
                for k in range(1, len(res.spine)):
                    cur = self._proc_to_widget(res.spine[k, 0], res.spine[k, 1])
                    painter.drawLine(prev, cur); prev = cur
                painter.setBrush(QBrush(QColor("#10b981")))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(self._proc_to_widget(res.head_x, res.head_y), 4.8, 4.8)
            if self.show_centroid:
                painter.setBrush(QBrush(QColor("#fbbf24")))
                painter.setPen(QPen(QColor("#0f172a"), 1.5))
                painter.drawEllipse(self._proc_to_widget(res.mid_x, res.mid_y), 4.8, 4.8)
