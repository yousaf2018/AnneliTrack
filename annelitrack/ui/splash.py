"""5-second startup splash screen built around the project logo.

The supplied ``Logo.png`` has a plain white background, so the splash is a
white card: logo (aspect-preserved, centered) + app name/tagline + status
message + progress bar. If the logo file is missing or unreadable, a clean
text-based splash is drawn instead — the app must never fail to start just
because of artwork. Clicking the splash does not dismiss it early; it
finishes on its timer and hands over to the maximized main window.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Callable, List, Optional

from PyQt6.QtCore import QElapsedTimer, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QSplashScreen, QWidget

APP_NAME = "AnneliTrack"
TAGLINE = "Professional Animal Tracking Studio"
SPLASH_STAGES: List[str] = [
    "Loading AnneliTrack…",
    "Preparing tracking engine…",
    "Building workspace…",
    "Calibrating interface…",
    "Ready",
]
DEFAULT_SPLASH_MS = 5000
SPLASH_RADIUS = 36.0
SPLASH_MARGIN = 22.0


def splash_card_rect(width: int, height: int) -> QRectF:
    m = SPLASH_MARGIN
    return QRectF(m, m, max(1.0, width - 2 * m), max(1.0, height - 2 * m))


def rounded_card_path(rect: QRectF, radius: float = SPLASH_RADIUS) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def find_logo() -> Optional[Path]:
    """Locate Logo.png: $ANNELITRACK_LOGO, repo root, cwd, or assets/."""
    candidates: list[Path] = []
    env = os.environ.get("ANNELITRACK_LOGO")
    if env:
        candidates.append(Path(env).expanduser())
    repo_root = Path(__file__).resolve().parents[2]
    candidates += [
        repo_root / "Logo.png",
        repo_root / "logo.png",
        repo_root / "assets" / "logo.png",
        repo_root / "assets" / "Logo.png",
        Path.cwd() / "Logo.png",
        Path.cwd() / "logo.png",
    ]
    for cand in candidates:
        try:
            if cand.is_file() and cand.stat().st_size > 0:
                return cand
        except OSError:
            continue
    return None


def load_logo_pixmap(max_width: int = 560) -> Optional[QPixmap]:
    """Scaled logo pixmap, or None if unavailable/unreadable (never raises)."""
    path = find_logo()
    if path is None:
        return None
    try:
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            return None
        if pixmap.width() > max_width:
            pixmap = pixmap.scaled(max_width, int(max_width * pixmap.height() / pixmap.width()),
                                   Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
        return pixmap
    except Exception:
        return None


def _draw_fallback_logo(painter: QPainter, rect: QRectF) -> None:
    """Draw a simple branded mark when no logo image is available."""
    painter.setPen(QColor("#0284c7"))
    font = QFont("SansSerif", 44, QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "AnneliTrack")
    painter.setPen(QColor("#64748b"))
    painter.setFont(QFont("SansSerif", 15))
    painter.drawText(QRectF(rect.x(), rect.y() + rect.height() * 0.62, rect.width(), 30),
                     Qt.AlignmentFlag.AlignCenter, TAGLINE)


def make_splash_pixmap(width: int = 680, height: int = 560,
                       logo: Optional[QPixmap] = None) -> QPixmap:
    """Compose the rounded splash card: logo + name + tagline (progress is
    drawn live by :class:`AnneliTrackSplash` on top of this).

    The pixmap itself is transparent outside a white rounded-rectangle card
    (with a soft layered shadow and a light border), so the splash window
    never shows square white corners. Everything painted inside the card is
    clipped to the rounded path.
    """
    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.GlobalColor.transparent)
    card = splash_card_rect(width, height)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Soft shadow: a few translucent rounded rects expanding behind the card.
        for i, (dx, dy, alpha) in enumerate(((10, 12, 14), (6, 8, 20), (3, 4, 30))):
            shadow = QRectF(card.x() + dx, card.y() + dy, card.width(), card.height())
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(15, 23, 42, alpha))
            painter.drawRoundedRect(shadow, SPLASH_RADIUS, SPLASH_RADIUS)
        # Card body, clipped so the logo (white corners) cannot spill square.
        path = rounded_card_path(card)
        painter.setClipPath(path)
        painter.fillPath(path, QColor("#ffffff"))
        logo = logo if logo is not None else load_logo_pixmap(max_width=int(card.width()) - 120)
        if logo is not None and not logo.isNull():
            x = int(card.x() + (card.width() - logo.width()) // 2)
            y = int(max(card.y() + 24, card.y() + (card.height() - 190 - logo.height()) // 2))
            painter.drawPixmap(x, y, logo)
            text_y = y + logo.height() + 18
        else:
            _draw_fallback_logo(painter, QRectF(card.x(), card.y() + 60, card.width(), card.height() - 260))
            text_y = card.y() + card.height() - 190
        painter.setPen(QColor("#0f172a"))
        painter.setFont(QFont("SansSerif", 27, QFont.Weight.Bold))
        painter.drawText(QRectF(card.x(), text_y, card.width(), 40), Qt.AlignmentFlag.AlignCenter, APP_NAME)
        painter.setPen(QColor("#64748b"))
        painter.setFont(QFont("SansSerif", 14))
        painter.drawText(QRectF(card.x(), text_y + 40, card.width(), 26), Qt.AlignmentFlag.AlignCenter, TAGLINE)
        painter.setClipPath(path)  # keep any paint above inside the card
        # Border on top of the clipped contents.
        painter.setClipPath(QPainterPath())
        painter.setPen(QPen(QColor("#cbd5e1"), 2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
    finally:
        painter.end()
    return pixmap


class AnneliTrackSplash(QSplashScreen):
    """Splash with a live progress bar + status line at the bottom."""

    def __init__(self, pixmap: QPixmap, parent: Optional[QWidget] = None):
        # QSplashScreen is always top-level; Qt6 accepts only (pixmap[, flags]).
        super().__init__(pixmap)
        self._percent = 0
        self._message = SPLASH_STAGES[0]
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        # Mask away everything outside the rounded card so even shadow-free
        # window compositors never show square corners. Guarded: a mask
        # failure must not block startup (the pixmap alpha already helps).
        try:
            from PyQt6.QtGui import QRegion

            path = rounded_card_path(splash_card_rect(pixmap.width(), pixmap.height()))
            region = QRegion(path.toFillPolygon().toPolygon())
            self.setMask(region)
        except Exception:
            pass

    def mousePressEvent(self, event):  # clicks must not dismiss the splash early
        event.ignore()

    def show_message(self, text: str, percent: int) -> None:
        self._message = text
        self._percent = max(0, min(100, int(percent)))
        self.repaint()

    def drawContents(self, painter: QPainter) -> None:  # noqa: N802 (Qt naming)
        super().drawContents(painter)
        w, h = self.width(), self.height()
        bar_x, bar_y, bar_w, bar_h = 60, h - 78, w - 120, 12
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor("#cbd5e1"))
        painter.setBrush(QColor("#e2e8f0"))
        painter.drawRoundedRect(bar_x, bar_y, bar_w, bar_h, 6, 6)
        fill_w = int(bar_w * self._percent / 100)
        if fill_w > 0:
            painter.setPen(QColor("#0284c7"))
            painter.setBrush(QColor("#0284c7"))
            painter.drawRoundedRect(bar_x, bar_y, fill_w, bar_h, 6, 6)
        painter.setPen(QColor("#475569"))
        painter.setFont(QFont("SansSerif", 12))
        painter.drawText(QRectF(0, bar_y + 18, w, 24), Qt.AlignmentFlag.AlignCenter,
                         f"{self._message}  ({self._percent}%)")


def show_fullscreen_window(window: QWidget) -> None:
    """Show `window` at full width/height: size it to the screen's available
    geometry first (some window managers ignore showMaximized alone), then
    maximize. Never raises — falls back to a plain show()."""
    try:
        from PyQt6.QtGui import QGuiApplication

        screen = window.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            window.setGeometry(screen.availableGeometry())
    except Exception:
        pass
    try:
        window.showMaximized()
    except Exception:
        window.show()


def start_splash(window_factory: Callable[[], QWidget],
                 duration_ms: int = DEFAULT_SPLASH_MS,
                 on_ready: Optional[Callable[[QWidget], None]] = None) -> AnneliTrackSplash:
    """Show the splash, build the main window behind it, and after
    `duration_ms` show the window maximized with ``splash.finish(window)``.

    Returns the splash widget (already visible). When the timer completes
    (or if anything goes wrong building the window) the window is shown —
    splash problems must never block app startup.
    """
    splash = AnneliTrackSplash(make_splash_pixmap())
    # Keep strong Python references for the whole app lifetime: without an
    # anchor, CPython can garbage-collect the (parentless) splash/window
    # C++ objects right after this function returns, crashing on the next
    # paint/timer event. The QApplication instance lives until exec() ends.
    from PyQt6.QtCore import QCoreApplication

    _app = QCoreApplication.instance()
    if _app is not None:
        _app._annelitrack_splash = splash  # type: ignore[attr-defined]
    window: Optional[QWidget] = None
    elapsed = QElapsedTimer()
    done = {"flag": False}

    def finish() -> None:
        if done["flag"]:
            return
        done["flag"] = True
        timer.stop()
        nonlocal_window = window
        if nonlocal_window is not None:
            show_fullscreen_window(nonlocal_window)
            splash.finish(nonlocal_window)
            if on_ready is not None:
                on_ready(nonlocal_window)
        else:
            splash.close()
            try:
                from PyQt6.QtWidgets import QMessageBox

                QMessageBox.critical(
                    None, "AnneliTrack — startup failed",
                    "The main window could not be created. See the terminal/console "
                    "output for the full error, then try launching again.")
            except Exception:
                pass

    timer = QTimer(splash)
    timer.setInterval(100)

    def tick() -> None:
        if done["flag"]:
            return
        pct = int(elapsed.elapsed() * 100 / max(1, duration_ms))
        stage = SPLASH_STAGES[min(len(SPLASH_STAGES) - 1, int(pct / 100 * len(SPLASH_STAGES)))]
        splash.show_message(stage, pct)
        if pct >= 100:
            finish()

    timer.timeout.connect(tick)
    splash.show()
    splash.show_message(SPLASH_STAGES[0], 0)
    elapsed.start()
    timer.start()

    # Build the (hidden) main window while the splash is up.
    try:
        window = window_factory()
        if _app is not None:
            _app._annelitrack_main_window = window  # type: ignore[attr-defined]
        try:
            splash._main_window_ref = window  # type: ignore[attr-defined]
        except Exception:
            pass
    except Exception:
        import traceback

        traceback.print_exc(file=sys.stderr)
        window = None

    if duration_ms <= 0:
        finish()
    return splash


__all__ = [
    "APP_NAME", "TAGLINE", "SPLASH_STAGES", "DEFAULT_SPLASH_MS",
    "SPLASH_RADIUS", "SPLASH_MARGIN", "splash_card_rect", "rounded_card_path",
    "find_logo", "load_logo_pixmap", "make_splash_pixmap",
    "AnneliTrackSplash", "start_splash", "show_fullscreen_window",
]
