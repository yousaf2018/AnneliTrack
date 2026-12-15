"""First-run guided tour (highlight + arrow coach marks) and Help browser.

The tour walks a new user through every module of the studio step by step,
pointing at each control with a highlight box and arrow and an explanatory
card. Skipping or finishing persists the choice in QSettings
(``onboarding/state`` = ``skipped``/``completed`` at the current tour
version), so the tour never auto-shows again on later runs unless the user
re-enables it from the Help dialog or resets it. The full text remains
available any time via the Help browser (topics = :mod:`.help_content`).
"""

from __future__ import annotations

import html
import os
from typing import List, Optional

from PyQt6.QtCore import QObject, QPoint, QPointF, QRectF, QSettings, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from annelitrack.ui.help_content import TOPICS, HelpTopic

ONBOARDING_VERSION = 1
_STATE_KEY = "onboarding/state"
_VERSION_KEY = "onboarding/version"
CARD_WIDTH = 392


# --------------------------------------------------------------------------
# Persistent show/skip state
# --------------------------------------------------------------------------

def default_settings() -> QSettings:
    return QSettings("AnneliTrack", "AnneliTrack")


def get_onboarding_state(settings) -> str:
    try:
        return str(settings.value(_STATE_KEY, "") or "")
    except Exception:
        return ""


def should_show_onboarding(settings) -> bool:
    """True only for a fresh install (or after a reset) at this tour version."""
    try:
        version = int(settings.value(_VERSION_KEY, 0) or 0)
    except Exception:
        version = 0
    if version < ONBOARDING_VERSION:
        return True
    return get_onboarding_state(settings) not in ("skipped", "completed")


def save_onboarding_state(settings, state: str) -> None:
    try:
        settings.setValue(_STATE_KEY, state)
        settings.setValue(_VERSION_KEY, ONBOARDING_VERSION)
        settings.sync()
    except Exception:
        pass


# --------------------------------------------------------------------------
# Highlight overlay (dim + target border + arrow), mouse-transparent
# --------------------------------------------------------------------------

class HighlightOverlay(QWidget):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.target_rect = QRectF()
        self.card_rect = QRectF()

    @staticmethod
    def _nearest_point(rect: QRectF, point) -> QPoint:
        x = min(max(point.x(), rect.left()), rect.right())
        y = min(max(point.y(), rect.top()), rect.bottom())
        return QPoint(int(x), int(y))

    def paintEvent(self, event):  # noqa: N802 (Qt naming)
        super().paintEvent(event)
        if not self.target_rect.isValid() or self.target_rect.width() < 8:
            return
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            area = self.rect()
            t = self.target_rect
            dim = QColor(2, 6, 23, 135)
            painter.fillRect(QRectF(area.x(), area.y(), area.width(), max(0.0, t.top() - area.y())), dim)
            painter.fillRect(QRectF(area.x(), t.bottom(), area.width(), max(0.0, area.bottom() - t.bottom())), dim)
            painter.fillRect(QRectF(area.x(), t.top(), max(0.0, t.left() - area.x()), t.height()), dim)
            painter.fillRect(QRectF(t.right(), t.top(), max(0.0, area.right() - t.right()), t.height()), dim)
            pen = QPen(QColor("#facc15"), 3)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(t.adjusted(-3, -3, 3, 3), 8, 8)
            # Arrow from the coach card toward the highlighted control.
            if self.card_rect.isValid():
                start = self._nearest_point(self.card_rect, t.center())
                end = self._nearest_point(t, self.card_rect.center())
                painter.setPen(QPen(QColor("#facc15"), 3))
                painter.drawLine(start, end)
                dx, dy = end.x() - start.x(), end.y() - start.y()
                length = max(1.0, (dx * dx + dy * dy) ** 0.5)
                ux, uy = dx / length, dy / length
                px_, py_ = -uy, ux
                tip = QPointF(end)
                base = QPointF(end.x() - ux * 16, end.y() - uy * 16)
                arrow = QPolygonF([
                    tip,
                    QPointF(base.x() + px_ * 7, base.y() + py_ * 7),
                    QPointF(base.x() - px_ * 7, base.y() - py_ * 7),
                ])
                painter.setBrush(QColor("#facc15"))
                painter.drawPolygon(arrow)
        finally:
            painter.end()


# --------------------------------------------------------------------------
# Coach card
# --------------------------------------------------------------------------

class CoachCard(QWidget):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFixedWidth(CARD_WIDTH)
        self.setStyleSheet(
            "CoachCard { background: #0f172a; border: 2px solid #facc15; border-radius: 10px; }"
            "QLabel { color: #f8fafc; }"
            "QTextEdit { background: #1e293b; color: #e2e8f0; border: 1px solid #334155; border-radius: 6px; }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        self.lbl_title = QLabel("")
        self.lbl_title.setStyleSheet("font-size: 15px; font-weight: bold; color: #facc15;")
        self.lbl_title.setWordWrap(True)
        lay.addWidget(self.lbl_title)
        self.lbl_step = QLabel("")
        self.lbl_step.setStyleSheet("color: #94a3b8; font-size: 11px;")
        lay.addWidget(self.lbl_step)
        self.txt_body = QTextEdit()
        self.txt_body.setReadOnly(True)
        self.txt_body.setMinimumHeight(150)
        self.txt_body.setMaximumHeight(240)
        lay.addWidget(self.txt_body)
        row = QHBoxLayout()
        self.btn_back = QPushButton("‹ Back")
        self.btn_skip = QPushButton("Skip Training")
        self.btn_skip.setToolTip("Close the tour and do not show it again on the next run")
        self.btn_next = QPushButton("Next ›")
        self.btn_back.setStyleSheet("background:#334155;color:#f8fafc;font-weight:bold;")
        self.btn_skip.setStyleSheet("background:#7f1d1d;color:#fecaca;font-weight:bold;")
        self.btn_next.setStyleSheet("background:#059669;color:white;font-weight:bold;")
        row.addWidget(self.btn_back)
        row.addWidget(self.btn_skip)
        row.addWidget(self.btn_next)
        lay.addLayout(row)

    def set_topic(self, topic: HelpTopic, index: int, total: int) -> None:
        self.lbl_title.setText(topic.title)
        self.lbl_step.setText(f"Step {index + 1} of {total}  ·  Guided tour (Help button reopens it anytime)")
        self.txt_body.setPlainText(topic.body)
        self.txt_body.verticalScrollBar().setValue(0)
        self.btn_back.setEnabled(index > 0)
        self.btn_next.setText("Finish" if index >= total - 1 else "Next ›")


# --------------------------------------------------------------------------
# Tour controller
# --------------------------------------------------------------------------

class TourController(QObject):
    def __init__(self, window: QWidget, settings=None, topics: Optional[List[HelpTopic]] = None):
        super().__init__(window)
        self.window = window
        self.settings = settings if settings is not None else default_settings()
        self.topics = list(topics or TOPICS)
        self._index = -1
        self.active = False
        self._overlay = HighlightOverlay(window)
        self._overlay.resize(window.size())
        self._overlay.hide()
        self._card = CoachCard(window)
        self._card.hide()
        self._card.btn_next.clicked.connect(lambda _v=False: self.advance())
        self._card.btn_back.clicked.connect(lambda _v=False: self.back())
        self._card.btn_skip.clicked.connect(lambda _v=False: self.skip())
        window.installEventFilter(self)

    # -- lifecycle ------------------------------------------------------------
    @property
    def current_topic(self) -> Optional[HelpTopic]:
        if 0 <= self._index < len(self.topics):
            return self.topics[self._index]
        return None

    def start(self) -> None:
        if not self.topics:
            return
        self.active = True
        self._index = 0
        self._overlay.resize(self.window.size())
        self._overlay.show()
        self._overlay.raise_()
        self._card.show()
        self._card.raise_()
        self._show_current()

    def stop(self) -> None:
        self.active = False
        self._index = -1
        self._overlay.hide()
        self._card.hide()

    def skip(self) -> None:
        save_onboarding_state(self.settings, "skipped")
        self.stop()

    def finish(self) -> None:
        save_onboarding_state(self.settings, "completed")
        self.stop()

    def advance(self) -> None:
        if not self.active:
            return
        if self._index >= len(self.topics) - 1:
            self.finish()
            return
        self._index += 1
        self._show_current()

    def back(self) -> None:
        if self.active and self._index > 0:
            self._index -= 1
            self._show_current()

    # -- step display -----------------------------------------------------------
    def _show_current(self) -> None:
        topic = self.current_topic
        if topic is None:
            return
        self._activate_tab(topic)
        target = self._target_widget(topic)
        if target is not None:
            self._ensure_visible(target)
        self._card.set_topic(topic, self._index, len(self.topics))
        self._overlay.target_rect = QRectF()
        self._overlay.card_rect = QRectF()
        self._overlay.update()
        self._place()
        QTimer.singleShot(60, self._place)  # after tab switch / scroll settles

    def _activate_tab(self, topic: HelpTopic) -> None:
        if not topic.tab_text:
            return
        tabs = getattr(self.window, "tabs_right", None)
        if tabs is None:
            return
        for i in range(tabs.count()):
            if tabs.tabText(i) == topic.tab_text:
                tabs.setCurrentIndex(i)
                return

    def _target_widget(self, topic: HelpTopic) -> Optional[QWidget]:
        if not topic.target_attr:
            return None
        widget = getattr(self.window, topic.target_attr, None)
        return widget if isinstance(widget, QWidget) else None

    @staticmethod
    def _ensure_visible(widget: QWidget) -> None:
        parent = widget.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                try:
                    parent.ensureWidgetVisible(widget, 8, 8)
                except Exception:
                    pass
                return
            parent = parent.parentWidget()

    def _target_local_rect(self, topic: HelpTopic) -> QRectF:
        widget = self._target_widget(topic)
        if widget is None or not widget.isVisible():
            return QRectF()
        top_left = widget.mapToGlobal(QPoint(0, 0))
        local = self.window.mapFromGlobal(top_left)
        rect = QRectF(float(local.x()), float(local.y()), float(widget.width()), float(widget.height()))
        clipped = rect.intersected(QRectF(self._overlay.rect()))
        return clipped if clipped.width() >= 8 and clipped.height() >= 8 else QRectF()

    def _place(self) -> None:
        if not self.active:
            return
        topic = self.current_topic
        if topic is None:
            return
        self._overlay.resize(self.window.size())
        target = self._target_local_rect(topic)
        self._overlay.target_rect = target
        card_w = min(CARD_WIDTH, max(240, self.window.width() - 24))
        self._card.setFixedWidth(card_w)
        self._card.adjustSize()
        card_h = self._card.sizeHint().height()
        area = self._overlay.rect()
        if not target.isValid():
            x = (area.width() - card_w) / 2
            y = (area.height() - card_h) / 2
        else:
            cx, cy = target.center().x(), target.center().y()
            side = (topic.side or "below").lower()
            if side == "right":
                x, y = target.right() + 18, cy - card_h / 2
            elif side == "left":
                x, y = target.left() - card_w - 18, cy - card_h / 2
            elif side == "above":
                x, y = cx - card_w / 2, target.top() - card_h - 18
            else:  # below (default)
                x, y = cx - card_w / 2, target.bottom() + 18
        x = min(max(x, 10), max(10, area.width() - card_w - 10))
        y = min(max(y, 10), max(10, area.height() - card_h - 10))
        self._card.move(int(x), int(y))
        self._card.show()
        self._card.raise_()
        self._overlay.raise_()
        self._card.raise_()
        self._overlay.card_rect = QRectF(self._card.geometry())
        self._overlay.update()

    def eventFilter(self, obj, event):  # noqa: N802 (Qt naming)
        if obj is self.window and self.active and event.type() in (
                event.Type.Resize, event.Type.LayoutRequest):
            QTimer.singleShot(30, self._place)
        return super().eventFilter(obj, event)


def maybe_start_onboarding(window: QWidget, settings=None) -> Optional[TourController]:
    """Start the tour on first run unless skipped/completed or opted out via env."""
    if os.environ.get("ANNELITRACK_NO_ONBOARDING") == "1":
        return None
    settings = settings if settings is not None else default_settings()
    force = os.environ.get("ANNELITRACK_ONBOARDING") == "1"
    if not force and not should_show_onboarding(settings):
        return None
    controller = TourController(window, settings=settings)
    controller.start()
    return controller


# --------------------------------------------------------------------------
# Help browser dialog (re-openable detailed learning)
# --------------------------------------------------------------------------

class HelpDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None, settings=None):
        super().__init__(parent)
        self.setWindowTitle("AnneliTrack Help — learn every module in detail")
        self.resize(880, 620)
        self.settings = settings if settings is not None else default_settings()
        self.start_requested = False

        root = QVBoxLayout(self)
        root.addWidget(QLabel(
            "Pick a module on the left to read detailed guidance. "
            "Start the guided tour any time for arrows pointing at the real controls."))
        split = QHBoxLayout()
        self.list_topics = QListWidget()
        self.list_topics.setMinimumWidth(220)
        for topic in TOPICS:
            self.list_topics.addItem(topic.title)
        self.list_topics.setCurrentRow(0)
        self.list_topics.currentRowChanged.connect(self._on_topic_changed)
        split.addWidget(self.list_topics)

        right = QVBoxLayout()
        self.txt_detail = QTextEdit()
        self.txt_detail.setReadOnly(True)
        right.addWidget(self.txt_detail)
        self.chk_startup = QCheckBox(
            "Show the guided tour automatically on the next startup")
        self.chk_startup.setChecked(should_show_onboarding(self.settings)
                                     and not (os.environ.get("ANNELITRACK_NO_ONBOARDING") == "1"))
        self.chk_startup.setToolTip(
            "Uncheck to skip training permanently (also done by Skip Training in the tour). "
            "Check to show the tour again on the next launch.")
        self.chk_startup.toggled.connect(self._on_startup_toggled)
        right.addWidget(self.chk_startup)
        split.addLayout(right, stretch=1)
        root.addLayout(split, stretch=1)

        row = QHBoxLayout()
        self.btn_start_tour = QPushButton("Start Guided Tour")
        self.btn_start_tour.setStyleSheet("background-color:#059669;color:white;font-weight:bold;")
        self.btn_start_tour.clicked.connect(self._on_start_tour_clicked)
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.accept)
        row.addWidget(self.btn_start_tour)
        row.addWidget(self.btn_close)
        root.addLayout(row)
        self._on_topic_changed(0)

    def _on_topic_changed(self, row: int) -> None:
        if not (0 <= row < len(TOPICS)):
            return
        body = TOPICS[row].body
        paras = "".join(
            f"<p>{html.escape(part)}</p>" if not part.startswith("•")
            else f"<p style='margin-left:16px'>{html.escape(part)}</p>"
            for part in body.split("\n") if part.strip())
        # Reassemble: plain lines become paragraphs; bullet lines keep indent.
        self.txt_detail.setHtml(
            "<style>body{font-size:13px} p{margin:4px 0}</style>" + paras)
        self.txt_detail.verticalScrollBar().setValue(0)

    def _on_startup_toggled(self, checked: bool) -> None:
        # Checked = tour will show next startup (clear state); unchecked =
        # never auto-show (persist the skip, same as Skip Training).
        save_onboarding_state(self.settings, "" if checked else "skipped")

    def _on_start_tour_clicked(self) -> None:
        self.start_requested = True
        self.accept()
