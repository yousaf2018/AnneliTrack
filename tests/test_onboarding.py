"""Guided-tour / help-system tests (offscreen Qt, skipped without PyQt6)."""

import os
import time

import pytest

pytest.importorskip("PyQt6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def qapp():
    from PyQt6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture(scope="module")
def window(qapp):
    from annelitrack.ui.main_window import AnneliTrackWindow

    win = AnneliTrackWindow()
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    yield win
    win.close()
    qapp.processEvents()


@pytest.fixture()
def settings(tmp_path):
    from PyQt6.QtCore import QSettings

    return QSettings(str(tmp_path / "onboarding.ini"), QSettings.Format.IniFormat)


def test_help_topics_are_detailed_and_targets_exist(window):
    from annelitrack.ui.help_content import TOPICS

    assert len(TOPICS) >= 15
    assert len({t.id for t in TOPICS}) == len(TOPICS)
    tab_texts = [window.tabs_right.tabText(i) for i in range(window.tabs_right.count())]
    for topic in TOPICS:
        assert len(topic.body) > 400, f"{topic.id} needs detailed text"
        assert topic.title and topic.body.strip()
        if topic.target_attr:
            assert hasattr(window, topic.target_attr), (
                f"{topic.id}: tour target {topic.target_attr} missing on window")
        if topic.tab_text:
            assert topic.tab_text in tab_texts


def test_onboarding_state_persistence(settings):
    from annelitrack.ui.onboarding import (
        get_onboarding_state,
        save_onboarding_state,
        should_show_onboarding,
    )

    assert should_show_onboarding(settings) is True  # fresh install
    save_onboarding_state(settings, "skipped")
    assert get_onboarding_state(settings) == "skipped"
    assert should_show_onboarding(settings) is False  # never again next run
    save_onboarding_state(settings, "completed")
    assert should_show_onboarding(settings) is False
    save_onboarding_state(settings, "")  # reset from Help dialog checkbox
    assert should_show_onboarding(settings) is True


def test_window_construction_does_not_autostart_tour(window):
    # The tour auto-starts only from main() after the window is shown, so
    # constructing the window (tests, splash factory) never pops a card.
    assert getattr(window, "_tour_ctrl", None) is None
    assert hasattr(window, "btn_help_tour")


def test_tour_steps_skip_and_persistence(window, settings, qapp):
    from annelitrack.ui.onboarding import (
        TourController,
        maybe_start_onboarding,
        should_show_onboarding,
    )

    ctrl = TourController(window, settings=settings)
    ctrl.start()
    qapp.processEvents()
    assert ctrl.active and ctrl.current_topic.id == "welcome"
    assert ctrl._card.isVisible()
    assert "Welcome" in ctrl._card.lbl_title.text()

    ctrl.advance()  # -> videos playlist step with a real highlight target
    qapp.processEvents()
    assert ctrl.current_topic.id == "videos"
    assert ctrl._overlay.target_rect.isValid()
    assert ctrl._overlay.target_rect.width() > 50

    ctrl.skip()
    qapp.processEvents()
    assert not ctrl.active
    assert not ctrl._card.isVisible()
    assert should_show_onboarding(settings) is False
    assert maybe_start_onboarding(window, settings=settings) is None


def test_tour_finish_after_last_step(window, settings, qapp):
    from annelitrack.ui.help_content import TOPICS
    from annelitrack.ui.onboarding import TourController, get_onboarding_state

    ctrl = TourController(window, settings=settings)
    ctrl.start()
    for _ in range(len(TOPICS) + 2):
        if not ctrl.active:
            break
        ctrl.advance()
        qapp.processEvents()
    assert not ctrl.active
    assert get_onboarding_state(settings) == "completed"


def test_every_tour_step_has_a_visible_highlight_target(window, settings, qapp):
    from annelitrack.ui.help_content import TOPICS
    from annelitrack.ui.onboarding import TourController

    ctrl = TourController(window, settings=settings)
    ctrl.start()
    try:
        for i, topic in enumerate(TOPICS):
            ctrl._index = i
            ctrl._show_current()
            time.sleep(0.08)  # let the deferred reposition timer fire
            qapp.processEvents()
            if topic.target_attr:
                assert ctrl._overlay.target_rect.isValid(), (
                    f"{topic.id}: expected highlight rect for {topic.target_attr}")
                assert ctrl._overlay.target_rect.width() >= 8
            assert ctrl._card.isVisible()
            assert ctrl._card.x() >= 0 and ctrl._card.y() >= 0
            assert ctrl._card.x() + ctrl._card.width() <= window.width() + 2
            assert ctrl._card.y() + ctrl._card.height() <= window.height() + 2
            if topic.tab_text:
                assert window.tabs_right.tabText(window.tabs_right.currentIndex()) == topic.tab_text
    finally:
        ctrl.stop()


def test_help_dialog_topics_and_startup_toggle(window, settings, qapp):
    from annelitrack.ui.help_content import TOPICS
    from annelitrack.ui.onboarding import HelpDialog, should_show_onboarding

    dlg = HelpDialog(window, settings=settings)
    assert dlg.list_topics.count() == len(TOPICS)
    tank_row = next(i for i, t in enumerate(TOPICS) if t.id == "tank_rois")
    dlg.list_topics.setCurrentRow(tank_row)
    qapp.processEvents()
    detail = dlg.txt_detail.toPlainText()
    assert "Animals in this tank" in detail

    # Unchecking "show on next startup" persists the skip; checking re-enables.
    dlg.chk_startup.setChecked(False)
    assert should_show_onboarding(settings) is False
    dlg.chk_startup.setChecked(True)
    assert should_show_onboarding(settings) is True

    dlg._on_start_tour_clicked()
    assert dlg.start_requested is True


def test_help_button_opens_browser(window, settings, qapp, monkeypatch):
    """_on_help_clicked wires the dialog result into starting the tour."""
    from annelitrack.ui import onboarding as onboarding_mod

    opened = {}

    class FakeDialog:
        def __init__(self, parent, settings=None):
            opened["settings"] = settings
            self.start_requested = True

        def exec(self):
            return 1

    monkeypatch.setattr(onboarding_mod, "HelpDialog", FakeDialog)
    window._on_help_clicked()
    qapp.processEvents()
    ctrl = getattr(window, "_tour_ctrl", None)
    assert ctrl is not None and ctrl.active
    ctrl.stop()
