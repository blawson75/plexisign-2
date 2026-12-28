"""Persistent application preferences (startup defaults).

PlexiSign stores geometry and cutter settings in millimetres inside each
project.  This module keeps a small user-level preferences file so the cutter
profile, production-preview layout, serial framing, unit system and grid
choice chosen in the UI are restored whenever the application starts and are
used as defaults for new documents.
"""

from __future__ import annotations

import json
import os
import sys

from . import cutters, model

PERSISTENT_SETTINGS_KEYS = (
    "profile", "speed", "force", "overcut", "sort", "unify", "by_color",
    "origin_x", "origin_y",
    "media_w", "media_h", "media_margin_left", "media_margin_right",
    "job_rotate", "job_mirror_h", "job_mirror_v",
    "job_scale", "job_x", "job_y", "copies", "copy_spacing_x", "copy_spacing_y",
    "weed_border", "weed_margin", "weed_lines_h", "weed_lines_v", "cut_passes",
    "tile_enabled", "tile_w", "tile_h", "tile_overlap", "tile_border", "tile_gap",
    "tile_mode", "tile_index", "blade_offset",
    "baud", "data_bits", "parity", "stop_bits", "flow", "port",
)

PARITY_VALUES = ("none", "even", "odd", "mark", "space")
FLOW_VALUES = ("none", "xonxoff", "rtscts", "dsrdtr")
UNIT_VALUES = ("metric", "imperial")


def default_path():
    """Return the user-level preferences file path."""
    override = os.environ.get("PLEXISIGN_PREFS_PATH")
    if override:
        return os.path.abspath(os.path.expanduser(override))
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "PlexiSign", "preferences.json")


def _finite(value):
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if result != result or result in (float("inf"), float("-inf")):
        return None
    return result


def sanitize_settings(raw):
    """Return only valid, type-coerced persistent cutter/preview settings."""
    if not isinstance(raw, dict):
        return {}
    clean = {}
    defaults = model.DEFAULT_SETTINGS
    for key in PERSISTENT_SETTINGS_KEYS:
        if key not in raw:
            continue
        value = raw[key]
        if key == "profile":
            if isinstance(value, str) and value in cutters.PROFILES:
                clean[key] = value
            continue
        if key == "parity":
            if value in PARITY_VALUES:
                clean[key] = value
            continue
        if key == "flow":
            if value in FLOW_VALUES:
                clean[key] = value
            continue
        if key in ("media_w", "media_h"):
            if value is None:
                clean[key] = None
            else:
                number = _finite(value)
                if number is not None and number > 0:
                    clean[key] = number
            continue
        if key in ("media_margin_left", "media_margin_right"):
            if value is None:
                clean[key] = None
            else:
                number = _finite(value)
                if number is not None and number >= 0:
                    clean[key] = number
            continue
        if key in ("job_x", "job_y"):
            if value is None:
                clean[key] = None
            else:
                number = _finite(value)
                if number is not None:
                    clean[key] = number
            continue
        if key == "job_rotate":
            number = _finite(value)
            if number is not None:
                clean[key] = int(round(number / 90.0)) * 90 % 360
            continue
        if key == "copies":
            try:
                copies = int(value)
            except (TypeError, ValueError):
                continue
            if copies >= 1:
                clean[key] = copies
            continue
        if key in ("overcut", "copy_spacing_x", "copy_spacing_y"):
            number = _finite(value)
            if number is not None and number >= 0:
                clean[key] = number
            continue
        if key == "job_scale":
            number = _finite(value)
            if number is not None and number > 0:
                clean[key] = number
            continue
        default = defaults.get(key)
        if isinstance(default, bool):
            clean[key] = bool(value)
        elif isinstance(default, float):
            number = _finite(value)
            if number is not None:
                clean[key] = number
        elif isinstance(default, int):
            number = _finite(value)
            if number is not None:
                clean[key] = int(round(number))
        elif isinstance(default, str):
            clean[key] = "" if value is None else str(value)
    return clean


def apply_to_settings(settings, raw):
    """Apply saved startup defaults to a document settings dict in place."""
    clean = sanitize_settings(raw)
    if not clean:
        return settings
    settings.update(clean)
    try:
        profile = cutters.get_profile(settings.get("profile", "hpgl"))
        sr, fr = profile["speed_range"], profile["force_range"]
        settings["speed"] = float(min(max(float(settings.get("speed", 25.0)), sr[0]), sr[1]))
        settings["force"] = float(min(max(float(settings.get("force", 4.0)), fr[0]), fr[1]))
    except Exception:
        pass
    return settings


def load_preferences(path=None):
    """Load preferences from disk; missing or corrupt files yield ``{}``."""
    path = path or default_path()
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_preferences(data, path=None):
    """Atomically write preferences; return True on success."""
    if not isinstance(data, dict):
        return False
    path = path or default_path()
    parent = os.path.dirname(path)
    tmp = path + ".tmp"
    try:
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
        return True
    except (OSError, TypeError, ValueError):
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return False


SIDEBAR_DEFAULT_WIDTH = 344
SIDEBAR_MIN_WIDTH = 240
SIDEBAR_MAX_WIDTH = 720


def build_preferences(settings, units="metric", grid=True, proportional=True, snap=False,
                      sidebar_width=SIDEBAR_DEFAULT_WIDTH):
    """Create the serializable preferences payload."""
    return {
        "version": 1,
        "settings": sanitize_settings(settings),
        "units": units if units in UNIT_VALUES else "metric",
        "grid": bool(grid),
        "proportional": bool(proportional),
        "snap": bool(snap),
        "sidebar_width": sidebar_width_from({"sidebar_width": sidebar_width}),
    }


def sidebar_width_from(preferences, default=SIDEBAR_DEFAULT_WIDTH):
    """Saved right-panel width in pixels (0 = hidden), clamped to a usable range."""
    value = preferences.get("sidebar_width") if isinstance(preferences, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return int(default)
    value = int(round(value))
    if value <= 0:
        return 0
    return max(SIDEBAR_MIN_WIDTH, min(SIDEBAR_MAX_WIDTH, value))


def snap_from(preferences, default=False):
    if not isinstance(preferences, dict) or "snap" not in preferences:
        return bool(default)
    value = preferences.get("snap")
    return bool(value) if isinstance(value, (bool, int)) else bool(default)


def profile_from(preferences, default="hpgl"):
    """Return the saved startup cutter profile key, or a safe fallback."""
    raw = preferences.get("settings") if isinstance(preferences, dict) else None
    value = raw.get("profile") if isinstance(raw, dict) else None
    if isinstance(value, str) and value in cutters.PROFILES:
        return value
    return default if default in cutters.PROFILES else "hpgl"


def units_from(preferences):
    value = preferences.get("units") if isinstance(preferences, dict) else None
    return value if value in UNIT_VALUES else "metric"


def grid_from(preferences, default=True):
    if not isinstance(preferences, dict) or "grid" not in preferences:
        return bool(default)
    return bool(preferences.get("grid"))


def proportional_from(preferences, default=True):
    if not isinstance(preferences, dict) or "proportional" not in preferences:
        return bool(default)
    value = preferences.get("proportional")
    return bool(value) if isinstance(value, (bool, int)) else bool(default)
