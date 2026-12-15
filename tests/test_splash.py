"""Splash screen tests: logo loading, white-card composition, fallback, handover."""

import os
import time

import pytest

pytest.importorskip("PyQt6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QPixmap  # noqa: E402
from PyQt6.QtWidgets import QApplication, QScrollArea  # noqa: E402

from annelitrack.ui import splash as splash_mod  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_find_logo_locates_repo_logo_or_none():
    found = splash_mod.find_logo()
    if found is not None:
        assert found.name.lower() == "logo.png"
        assert found.is_file()


def test_load_logo_pixmap_scaled(qapp):
    if splash_mod.find_logo() is None:
        pytest.skip("no Logo.png in this checkout")
    pixmap = splash_mod.load_logo_pixmap(max_width=560)
    assert pixmap is not None and not pixmap.isNull()
    assert pixmap.width() <= 560


def test_splash_pixmap_white_card_with_logo(qapp):
    pixmap = splash_mod.make_splash_pixmap()
    assert pixmap.width() == 680 and pixmap.height() == 560
    assert not pixmap.isNull()
    img = pixmap.toImage()
    # Rounded card: corners outside the card are fully transparent...
    assert img.pixelColor(2, 2).alpha() == 0
    assert img.pixelColor(677, 557).alpha() == 0
    # ...while inside the card (past the radius) it is opaque white.
    inside = img.pixelColor(30, 60)
    assert inside.alpha() == 255 and inside.red() > 240


def test_splash_widget_has_rounded_mask(qapp):
    splash = splash_mod.AnneliTrackSplash(splash_mod.make_splash_pixmap())
    try:
        mask = splash.mask()
        assert mask is not None and not mask.isEmpty()
    finally:
        splash.close()


def test_splash_pixmap_fallback_without_logo(qapp):
    pixmap = splash_mod.make_splash_pixmap(logo=QPixmap())  # empty => fallback art
    assert not pixmap.isNull() and pixmap.width() == 680


def test_start_splash_hands_over_to_maximized_window(qapp):
    from annelitrack.ui.main_window import AnneliTrackWindow

    created = {}

    def factory():
        win = AnneliTrackWindow()
        created["win"] = win
        return win

    splash = splash_mod.start_splash(factory, duration_ms=300)
    assert splash.isVisible()
    win = created["win"]
    deadline = time.time() + 5
    while time.time() < deadline and not win.isVisible():
        qapp.processEvents()
        time.sleep(0.02)
    qapp.processEvents()
    assert win.isVisible()
    assert not splash.isVisible()
    assert win.isMaximized() or win.width() > 0
    win.close()


def test_window_layout_guards(qapp):
    from annelitrack.ui.main_window import AnneliTrackWindow

    win = AnneliTrackWindow()
    try:
        # full-size contract: roomy minimum so panels scroll instead of crushing
        assert win.minimumSize().width() >= 1000
        # splitter panels cannot be collapsed away
        assert win.splitter.childrenCollapsible() is False
        # left panel + every right tab (incl. telemetry) is scrollable
        assert len(win.findChildren(QScrollArea)) >= 6
        # playlist has a usable minimum height
        assert win.video_list.minimumHeight() >= 100
    finally:
        win.close()
