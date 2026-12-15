"""Headless-safe tests for the GUI helpers and CLI wiring (no display needed)."""

import pytest

from annelitrack import gui
from annelitrack.cli import build_parser


def test_parse_optional_float_blank_and_values() -> None:
    assert gui.parse_optional_float("", "FPS") is None
    assert gui.parse_optional_float("   ", "FPS") is None
    assert gui.parse_optional_float("29.97", "FPS") == 29.97
    assert gui.parse_optional_float("2,5", "Pixels per mm") == 2.5  # comma decimal


def test_parse_optional_float_invalid() -> None:
    with pytest.raises(ValueError, match="FPS"):
        gui.parse_optional_float("fast", "FPS")


def test_parse_optional_int() -> None:
    assert gui.parse_optional_int("", "Min area") is None
    assert gui.parse_optional_int("120", "Min area") == 120
    with pytest.raises(ValueError, match="Min area"):
        gui.parse_optional_int("big", "Min area")


def test_cli_has_gui_subcommand() -> None:
    args = build_parser().parse_args(["gui"])
    assert args.command == "gui"


def test_gui_main_without_any_gui_toolkit_returns_1(monkeypatch, capsys) -> None:
    monkeypatch.setattr(gui, "TK_AVAILABLE", False)
    import annelitrack.ui as ui_module

    monkeypatch.setattr(ui_module, "QT_AVAILABLE", False)
    assert gui.main() == 1
    assert "annelitrack run" in capsys.readouterr().err
