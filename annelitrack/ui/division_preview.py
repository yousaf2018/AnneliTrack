"""Zone-division preview widget for the Endpoints tab.

Paints the current video frame with the selected arena rectangle and the
Zone A/B division line (positioned by the center percentages) so the user
can verify the split visually before extracting endpoints. Coordinates are
in the frame image's own pixels.
"""

from __future__ import annotations

from typing import Optional, Tuple

import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QWidget


def bgr_to_pixmap(frame_bgr) -> Optional[QPixmap]:
    """Convert an OpenCV BGR frame to a QPixmap (None-safe)."""
    if frame_bgr is None:
        return None
    try:
        arr = np.ascontiguousarray(frame_bgr)
        if arr.ndim == 2:
            h, w = arr.shape
            img = QImage(arr.data, w, h, w, QImage.Format.Format_Grayscale8)
        elif arr.ndim == 3 and arr.shape[2] == 3:
            rgb = np.ascontiguousarray(arr[:, :, ::-1])
            h, w = rgb.shape[:2]
            img = QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888)
        else:
            return None
        return QPixmap.fromImage(img.copy())
    except Exception:
        return None


class DivisionPreviewWidget(QWidget):
    """Frame preview with arena rect + Zone A/B division line overlay."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setMinimumSize(260, 180)
        self._pixmap: Optional[QPixmap] = None
        self._arena_rect: Optional[Tuple[float, float, float, float]] = None  # x,y,w,h (image px)
        self._cx_pct = 50.0
        self._cy_pct = 50.0
        self._vertical = False
        self._zone_a_below = True
        self.setStyleSheet("background:#0f172a;")

    # -- setters ---------------------------------------------------------------
    def set_frame_pixmap(self, pixmap: Optional[QPixmap]) -> None:
        self._pixmap = pixmap
        self.update()

    def set_frame_bgr(self, frame_bgr) -> None:
        self.set_frame_pixmap(bgr_to_pixmap(frame_bgr))

    def set_arena_rect(self, rect: Optional[Tuple[float, float, float, float]]) -> None:
        self._arena_rect = rect
        self.update()

    def set_center_pct(self, cx_pct: float, cy_pct: float) -> None:
        self._cx_pct = float(cx_pct)
        self._cy_pct = float(cy_pct)
        self.update()

    def set_division_rule(self, rule: str) -> None:
        self._vertical = "Vertical" in str(rule) or str(rule).lstrip().startswith("X")
        self._zone_a_below = "<" in str(rule)
        self.update()

    # -- painting ---------------------------------------------------------------
    def paintEvent(self, event):  # noqa: N802 (Qt naming)
        super().paintEvent(event)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QColor("#64748b"))
            painter.setFont(self.font())
            if self._pixmap is None or self._pixmap.isNull():
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                                 "Load a video to preview the zone division")
                return
            avail = self.rect()
            scale = min(avail.width() / self._pixmap.width(),
                        avail.height() / self._pixmap.height())
            dw, dh = self._pixmap.width() * scale, self._pixmap.height() * scale
            ox, oy = (avail.width() - dw) / 2, (avail.height() - dh) / 2
            painter.drawPixmap(int(ox), int(oy), int(dw), int(dh), self._pixmap)

            if self._arena_rect is not None:
                rx, ry, rw, rh = self._arena_rect
                dx, dy = ox + rx * scale, oy + ry * scale
                dwr, dhr = rw * scale, rh * scale
            else:
                dx, dy, dwr, dhr = ox, oy, dw, dh

            painter.setPen(QPen(QColor("#38bdf8"), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(int(dx), int(dy), int(dwr), int(dhr))

            if self._vertical:
                line_x = dx + dwr * self._cx_pct / 100.0
                painter.drawLine(int(line_x), int(dy), int(line_x), int(dy + dhr))
                a_x = dx + dwr * 0.25 if self._zone_a_below else dx + dwr * 0.75
                b_x = dx + dwr * 0.75 if self._zone_a_below else dx + dwr * 0.25
                painter.drawText(int(a_x) - 22, int(dy) + 18, "Zone A")
                painter.drawText(int(b_x) - 22, int(dy) + 18, "Zone B")
            else:
                line_y = dy + dhr * self._cy_pct / 100.0
                painter.drawLine(int(dx), int(line_y), int(dx + dwr), int(line_y))
                a_y = dy + dhr * 0.25 if self._zone_a_below else dy + dhr * 0.75
                b_y = dy + dhr * 0.75 if self._zone_a_below else dy + dhr * 0.25
                painter.drawText(int(dx) + 8, int(a_y), "Zone A")
                painter.drawText(int(dx) + 8, int(b_y), "Zone B")

            painter.setPen(QColor("#facc15"))
            painter.setBrush(QColor("#facc15"))
            ccx = dx + dwr * self._cx_pct / 100.0
            ccy = dy + dhr * self._cy_pct / 100.0
            painter.drawEllipse(int(ccx) - 4, int(ccy) - 4, 8, 8)
        finally:
            painter.end()
