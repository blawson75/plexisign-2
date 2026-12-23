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


def _x11_display_available(display):
    """Return True when the DISPLAY value looks backed by an X server."""
    display = (display or "").strip()
    if not display:
        return False
    if display.startswith((":", "unix:")):
        rest = display.split(":", 1)[1]
        number = rest.split(".", 1)[0]
        if not number.isdigit():
            return False
        return os.path.exists(f"/tmp/.X11-unix/X{number}")
    return True


def preferred_qt_platform(env=None, argv=None, platform_name=None):
    """Choose a consistent Qt backend for Linux desktop-menu launches.

    Desktop menus can start the app with a different environment than a
    terminal (often native Wayland instead of X11/XWayland), which can leave
    custom-painted widgets blank or mis-sized on some compositors.  When an
    XWayland display is available alongside Wayland, use the X11 backend for
    consistent rendering unless the user explicitly selected a platform.
    """
    env = os.environ if env is None else env
    argv = [str(arg) for arg in (sys.argv if argv is None else argv)]
    if env.get("QT_QPA_PLATFORM") or env.get("PLEXISIGN_NATIVE_WAYLAND"):
        return None
    for arg in argv:
        if arg in ("-platform", "--platform"):
            return None
        if arg.startswith(("-platform=", "--platform=")):
            return None
    plat = sys.platform if platform_name is None else platform_name
    if (plat.startswith("linux") and env.get("WAYLAND_DISPLAY")
            and _x11_display_available(env.get("DISPLAY"))):
        return "xcb"
    return None


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    forced_platform = preferred_qt_platform(argv=argv)
    if forced_platform:
        os.environ["QT_QPA_PLATFORM"] = forced_platform
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName(APP_NAME)
    app.setDesktopFileName("com.plexisign.PlexiSign")
    app.setStyle("Fusion")
    app.setPalette(theme.app_palette())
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
