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
DESKTOP_ID = "com.plexisign.PlexiSign.desktop"
LEGACY_DESKTOP_ID = "plexisign.desktop"
MASK_MARKER = "X-PlexiSign-Mask"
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


def _default_search_dirs(applications_dir):
    """Return application directories that can contribute visible menu entries."""
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    data_dirs = (os.environ.get("XDG_DATA_DIRS")
                 or "/usr/local/share:/usr/share").split(os.pathsep)
    roots = [
        data_home,
        os.path.join(data_home, "flatpak", "exports", "share"),
        "/var/lib/flatpak/exports/share",
        "/var/lib/snapd/desktop",
        "/run/current-system/sw/share",
        *data_dirs,
        "/usr/local/share",
        "/usr/share",
    ]
    candidates = [applications_dir] + [
        os.path.join(root, "applications") for root in roots if root
    ]
    seen = set()
    result = []
    for path in candidates:
        real = os.path.abspath(path)
        if real not in seen:
            seen.add(real)
            result.append(real)
    return result


def _desktop_fields(path):
    """Read top-level Desktop Entry string fields from a .desktop file."""
    fields = {}
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            in_entry = False
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("[") and line.endswith("]"):
                    if line == "[Desktop Entry]":
                        in_entry = True
                        continue
                    if in_entry:
                        break
                    continue
                if in_entry and "=" in line:
                    key, value = line.split("=", 1)
                    fields.setdefault(key.strip(), value.strip())
    except OSError:
        return {}
    return fields


def _is_visible_plexisign_entry(path, fields):
    if not fields:
        return False
    if fields.get("Hidden", "").lower() == "true":
        return False
    if fields.get("NoDisplay", "").lower() == "true":
        return False
    name = fields.get("Name", "").strip().casefold()
    exec_value = fields.get("Exec", "").strip().casefold()
    return name == "plexisign" or "plexisign" in exec_value


def _mask_text():
    # Keep the override a complete Desktop Entry (including Type, Exec and
    # Terminal).  Some menu implementations discard incomplete local files
    # instead of honouring Hidden=true, which leaves the system entry visible.
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        "Name=PlexiSign (hidden duplicate)",
        "Comment=Hidden local override for a competing PlexiSign menu entry",
        "Exec=/bin/true",
        "Terminal=false",
        "Hidden=true",
        "NoDisplay=true",
        f"{MASK_MARKER}=true",
        "",
    ])


def _write_text_atomic(path, text, executable=False):
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        fh.write(text)
    if executable:
        os.chmod(tmp_path, stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR |
                 stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH)
    os.replace(tmp_path, path)


def _is_mask_file(path):
    fields = _desktop_fields(path)
    return fields.get(MASK_MARKER, "").lower() == "true"


def _hide_competing_entries(applications_dir, search_dirs=None):
    """Mask other visible PlexiSign launch entries without touching system files."""
    search_dirs = _default_search_dirs(applications_dir) if search_dirs is None else search_dirs
    candidates = {}
    for directory in search_dirs:
        if not os.path.isdir(directory):
            continue
        try:
            names = sorted(os.listdir(directory))
        except OSError:
            continue
        for filename in names:
            if not filename.endswith(".desktop"):
                continue
            path = os.path.join(directory, filename)
            if not os.path.isfile(path):
                continue
            basename = filename
            if basename == DESKTOP_ID:
                continue
            fields = _desktop_fields(path)
            if not _is_visible_plexisign_entry(path, fields):
                continue
            candidates[basename] = os.path.join(applications_dir, basename)

    # Always mask the old lowercase ID.  This hides the previously installed
    # C++ PlexiSign RPM entry and any launcher written by older versions of
    # this installer, avoiding two identically named menu items.
    legacy_target = os.path.join(applications_dir, LEGACY_DESKTOP_ID)
    mask = _mask_text()
    masked = []
    for target in sorted(set(candidates.values()) | {legacy_target}):
        if os.path.basename(target) == DESKTOP_ID:
            continue
        _write_text_atomic(target, mask, executable=True)
        masked.append(target)
    return masked


def install_desktop_entry(root=None, applications_dir=None, icons_dir=None,
                          name=APP_NAME, search_dirs=None):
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
    _write_text_atomic(desktop_path, text, executable=True)
    masked = _hide_competing_entries(applications_dir, search_dirs=search_dirs)
    return {"desktop": desktop_path, "icon": icon_dest, "masked": masked}


def uninstall_desktop_entry(applications_dir=None, icons_dir=None):
    """Remove the installed menu entry and icon if present."""
    default_apps, default_icons = default_dirs()
    applications_dir = applications_dir or default_apps
    icons_dir = icons_dir or default_icons
    desktop_path = os.path.join(applications_dir, DESKTOP_ID)
    icon_path = os.path.join(icons_dir, ICON_NAME)
    removed_masks = []
    for path in (desktop_path, icon_path):
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
    try:
        names = os.listdir(applications_dir)
    except OSError:
        names = []
    for filename in names:
        if not filename.endswith(".desktop"):
            continue
        path = os.path.join(applications_dir, filename)
        if os.path.isfile(path) and _is_mask_file(path):
            try:
                os.remove(path)
                removed_masks.append(path)
            except OSError:
                pass
    return {"desktop": desktop_path, "icon": icon_path, "removed_masks": removed_masks}
