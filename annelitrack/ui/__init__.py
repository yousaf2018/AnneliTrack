"""Professional PyQt6 desktop GUI for AnneliTrack.

Launch via ``annelitrack gui`` / ``annelitrack-gui`` / ``python -m annelitrack.ui``.
If PyQt6 is not installed, :mod:`annelitrack.gui` falls back to the
dependency-free Tkinter GUI.
"""

from __future__ import annotations

import sys

try:
    import PyQt6.QtWidgets  # noqa: F401

    QT_AVAILABLE = True
except Exception:  # pragma: no cover - exercised only without PyQt6
    QT_AVAILABLE = False


def launch_gui(argv: list | None = None) -> int:
    if not QT_AVAILABLE:
        print(
            "PyQt6 is not installed, so the professional GUI cannot start.\n"
            "Install it with:  pip install \"annelitrack[gui]\"   (or: pip install PyQt6)\n"
            "Falling back to the built-in Tkinter GUI…",
            file=sys.stderr,
        )
        return 1
    from annelitrack.ui.main_window import main

    return main(argv)


def main(argv: list | None = None) -> int:
    return launch_gui(argv)


if __name__ == "__main__":
    raise SystemExit(main())
