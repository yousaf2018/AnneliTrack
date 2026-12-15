"""Two-point pixels-per-cm calibration dialog (adapted from the fish dialog).

Shows a reference frame; the user clicks two points on a known-length
object, types its length in cm, and the dialog returns pixels-per-cm via
:func:`annelitrack.endpoints.calibration.calculate_pixel_cm_ratio`.
Points are in the *displayed frame's* pixel coordinates — use a frame at
the same resolution as the tracking CSV/video being calibrated.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from annelitrack.endpoints.calibration import calculate_pixel_cm_ratio

Point = Tuple[float, float]


class _ClickImageLabel(QLabel):
    """Label that paints calibration points and reports image-space clicks."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.pixmap: Optional[QPixmap] = None
        self.points: List[Point] = []
        self.click_callback = None  # callable(x_px, y_px)
        self.setMinimumSize(480, 320)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("background:#0f172a;")

    def set_pixmap_image(self, pixmap: QPixmap) -> None:
        self.pixmap = pixmap
        self.points = []
        self.update()

    def _display_rect(self):
        """(x, y, w, h) of the scaled pixmap inside the label, or None."""
        if self.pixmap is None or self.pixmap.isNull():
            return None
        scale = min(self.width() / self.pixmap.width(), self.height() / self.pixmap.height())
        w, h = self.pixmap.width() * scale, self.pixmap.height() * scale
        return (self.width() - w) / 2, (self.height() - h) / 2, w, h

    def widget_to_image(self, wx: float, wy: float) -> Optional[Point]:
        rect = self._display_rect()
        if rect is None:
            return None
        x, y, w, h = rect
        if not (x <= wx <= x + w and y <= wy <= y + h):
            return None
        scale = w / self.pixmap.width()
        return (wx - x) / scale, (wy - y) / scale

    def mousePressEvent(self, event):  # noqa: N802 (Qt naming)
        pos = event.position()
        pt = self.widget_to_image(pos.x(), pos.y())
        if pt is not None and self.click_callback is not None:
            self.click_callback(pt[0], pt[1])
        super().mousePressEvent(event)

    def paintEvent(self, event):  # noqa: N802 (Qt naming)
        super().paintEvent(event)
        rect = self._display_rect()
        if rect is None:
            painter = QPainter(self)
            try:
                painter.setPen(QColor("#94a3b8"))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                                 "No reference frame loaded")
            finally:
                painter.end()
            return
        x, y, w, h = rect
        scale = w / self.pixmap.width()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.drawPixmap(int(x), int(y), int(w), int(h), self.pixmap)
            painter.setPen(QPen(QColor("#facc15"), 2))
            painter.setBrush(QColor("#facc15"))
            for px, py in self.points:
                cx, cy = x + px * scale, y + py * scale
                painter.drawEllipse(int(cx) - 5, int(cy) - 5, 10, 10)
            if len(self.points) == 2:
                (x1, y1), (x2, y2) = self.points
                painter.drawLine(int(x + x1 * scale), int(y + y1 * scale),
                                 int(x + x2 * scale), int(y + y2 * scale))
        finally:
            painter.end()


class PixelCmCalibrationDialog(QDialog):
    """Click two points on a known-length feature; get pixels-per-cm."""

    def __init__(self, parent: Optional[QWidget] = None,
                 reference_pixmap: Optional[QPixmap] = None,
                 initial_px_per_cm: float = 0.0):
        super().__init__(parent)
        self.setWindowTitle("Calibrate Scale (pixels / cm)")
        self.resize(760, 560)
        self._px_per_cm = float(initial_px_per_cm or 0.0)

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(
            "Click two points on an object of known length in the frame "
            "(e.g. arena diameter, scale bar), then enter its length in cm."))
        self.image_label = _ClickImageLabel(self)
        self.image_label.click_callback = self._on_image_click
        if reference_pixmap is not None and not reference_pixmap.isNull():
            self.image_label.set_pixmap_image(reference_pixmap)
        lay.addWidget(self.image_label, stretch=1)

        row = QHBoxLayout()
        row.addWidget(QLabel("Known length (cm):"))
        self.spin_known_cm = QDoubleSpinBox()
        self.spin_known_cm.setRange(0.05, 10000.0)
        self.spin_known_cm.setSingleStep(0.1)
        self.spin_known_cm.setValue(2.0)
        self.spin_known_cm.valueChanged.connect(lambda _v: self._refresh())
        row.addWidget(self.spin_known_cm)
        self.btn_clear = QPushButton("Clear Points")
        self.btn_clear.clicked.connect(self.set_points)
        row.addWidget(self.btn_clear)
        lay.addLayout(row)

        self.lbl_result = QLabel("Click two points to calibrate.")
        self.lbl_result.setStyleSheet("font-weight:bold;")
        lay.addWidget(self.lbl_result)

        btns = QHBoxLayout()
        self.btn_ok = QPushButton("Use This Calibration")
        self.btn_ok.setEnabled(False)
        self.btn_ok.setStyleSheet("background-color:#059669;color:white;font-weight:bold;")
        self.btn_ok.clicked.connect(self.accept)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.reject)
        btns.addWidget(self.btn_ok)
        btns.addWidget(self.btn_cancel)
        lay.addLayout(btns)

    # -- points API (also used by tests) -------------------------------------
    @property
    def points(self) -> List[Point]:
        return list(self.image_label.points)

    def set_points(self, points: Optional[List[Point]] = None) -> None:
        self.image_label.points = [(float(p[0]), float(p[1])) for p in (points or [])][:2]
        self.image_label.update()
        self._refresh()

    def _on_image_click(self, x: float, y: float) -> None:
        pts = self.image_label.points
        if len(pts) >= 2:
            pts = []
        pts.append((float(x), float(y)))
        self.image_label.points = pts
        self.image_label.update()
        self._refresh()

    def _refresh(self) -> None:
        try:
            ratio = calculate_pixel_cm_ratio(self.image_label.points,
                                             float(self.spin_known_cm.value()))
        except ValueError as exc:
            self._px_per_cm = 0.0
            self.btn_ok.setEnabled(False)
            self.lbl_result.setText(f"{exc}")
            return
        self._px_per_cm = ratio
        self.btn_ok.setEnabled(True)
        self.lbl_result.setText(
            f"Calibration: {ratio:.3f} px/cm  ({ratio / 10.0:.4f} px/mm)")

    def px_per_cm(self) -> float:
        """Validated ratio, or 0.0 when the current points/length are invalid."""
        try:
            return calculate_pixel_cm_ratio(self.image_label.points,
                                            float(self.spin_known_cm.value()))
        except ValueError:
            return 0.0

    def accept(self) -> None:  # noqa: D102 - Qt override
        if self.px_per_cm() <= 0:
            QMessageBox.warning(self, "Calibration incomplete",
                                "Click two distinct points and enter a positive known length.")
            return
        super().accept()
