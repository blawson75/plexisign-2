"""Install a Linux desktop application-menu entry for PlexiSign.

The installer writes an XDG ``.desktop`` launcher into the user's
``~/.local/share/applications`` directory and installs the application icon
under ``~/.local/share/icons/hicolor/scalable/apps``.  No root access is
required.
"""

from __future__ import annotations

import os
import shutil
import stat

APP_NAME = "PlexiSign"
DESKTOP_ID = "plexisign.desktop"
ICON_NAME = "plexisign.svg"
COMMENT = "Vector sign design and vinyl-cutter application"


def _quote_exec(value):
    """Quote an executable path for the freedesktop Exec= field."""
    value = os.path.abspath(value)
    escaped = (value.replace("\\", "\\\\")
               .replace('"', '\\"')
               .replace("`", "\\`")
               .replace("$", "\\$")
               .replace("%", "%%"))
    return f'"{escaped}"'


def desktop_entry_text(launcher_path, icon_path, name=APP_NAME, comment=COMMENT,
                       working_dir=None):
    """Return the text of a freedesktop .desktop launcher."""
    if working_dir is None:
        working_dir = os.path.dirname(os.path.abspath(launcher_path))
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        f"Name={name}",
        f"Comment={comment}",
        f"Exec={_quote_exec(launcher_path)} %F",
        f"Path={os.path.abspath(working_dir)}",
        f"Icon={os.path.abspath(icon_path)}",
        "Terminal=false",
        "Categories=Graphics;VectorGraphics;",
        "StartupNotify=true",
        "StartupWMClass=PlexiSign",
        "",
    ])


def default_dirs():
    """Return the per-user XDG applications and icon directories."""
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return (
        os.path.join(data_home, "applications"),
        os.path.join(data_home, "icons", "hicolor", "scalable", "apps"),
    )


def install_desktop_entry(root=None, applications_dir=None, icons_dir=None,
                          name=APP_NAME):
    """Install the menu entry and icon; return the written paths."""
    if root is None:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    launcher = os.path.join(root, "PlexiSign")
    if not os.path.isfile(launcher):
        raise FileNotFoundError(f"PlexiSign launcher not found: {launcher}")
    icon_source = os.path.join(root, "assets", ICON_NAME)
    if not os.path.isfile(icon_source):
        raise FileNotFoundError(f"PlexiSign icon not found: {icon_source}")

    default_apps, default_icons = default_dirs()
    applications_dir = applications_dir or default_apps
    icons_dir = icons_dir or default_icons
    os.makedirs(applications_dir, exist_ok=True)
    os.makedirs(icons_dir, exist_ok=True)

    icon_dest = os.path.join(icons_dir, ICON_NAME)
    shutil.copyfile(icon_source, icon_dest)

    desktop_path = os.path.join(applications_dir, DESKTOP_ID)
    text = desktop_entry_text(launcher, icon_dest, name=name, working_dir=root)
    tmp_path = desktop_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(tmp_path, stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR |
             stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH)
    os.replace(tmp_path, desktop_path)
    return {"desktop": desktop_path, "icon": icon_dest}


def uninstall_desktop_entry(applications_dir=None, icons_dir=None):
    """Remove the installed menu entry and icon if present."""
    default_apps, default_icons = default_dirs()
    applications_dir = applications_dir or default_apps
    icons_dir = icons_dir or default_icons
    desktop_path = os.path.join(applications_dir, DESKTOP_ID)
    icon_path = os.path.join(icons_dir, ICON_NAME)
    for path in (desktop_path, icon_path):
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
    return {"desktop": desktop_path, "icon": icon_path}
