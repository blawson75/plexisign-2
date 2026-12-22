"""Application entry point."""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from . import APP_NAME, __version__
from .ui import theme
from .ui.main_window import MainWindow


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_NAME)
    app.setDesktopFileName("plexisign")
    app.setStyle("Fusion")
    app.setFont(QFont("DejaVu Sans", 10))
    app.setStyleSheet(theme.STYLESHEET)

    win = MainWindow()
    win.show()

    for arg in argv[1:]:
        if not os.path.isfile(arg):
            continue
        low = arg.lower()
        if low.endswith(".plexisign"):
            win.open_path(arg)
            QTimer.singleShot(0, win.fit_view)
            break
        if low.endswith(".svg"):
            win.import_svg_path(arg)
            QTimer.singleShot(0, win.fit_view)
            break

    if not os.environ.get("PLEXISIGN_DISABLE_UPDATE_CHECK"):
        QTimer.singleShot(1500, lambda: win.check_for_updates(manual=False))

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
