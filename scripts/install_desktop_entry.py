#!/usr/bin/env python3
"""Add PlexiSign to the desktop application menu (or remove it)."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plexisign.desktop import install_desktop_entry, uninstall_desktop_entry  # noqa: E402


def refresh_caches(applications_dir):
    """Ask the desktop environment to notice the new launcher when possible."""
    update_db = shutil.which("update-desktop-database")
    if update_db:
        subprocess.run([update_db, applications_dir], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for name in ("kbuildsycoca6", "kbuildsycoca5"):
        tool = shutil.which(name)
        if tool:
            subprocess.run([tool, "--noincremental"], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            break


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Add PlexiSign to the Linux desktop application menu.")
    parser.add_argument("--uninstall", action="store_true",
                        help="remove the menu entry and icon")
    parser.add_argument("--applications-dir", default=None,
                        help="override the applications directory")
    parser.add_argument("--icons-dir", default=None,
                        help="override the icons directory")
    args = parser.parse_args(argv)

    if args.uninstall:
        paths = uninstall_desktop_entry(args.applications_dir, args.icons_dir)
        applications_dir = args.applications_dir or os.path.dirname(paths["desktop"])
        refresh_caches(applications_dir)
        print(f"Removed menu entry: {paths['desktop']}")
        print(f"Removed icon:       {paths['icon']}")
        for path in paths.get("removed_masks", []):
            print(f"Removed mask:       {path}")
        return 0

    try:
        paths = install_desktop_entry(root=ROOT,
                                      applications_dir=args.applications_dir,
                                      icons_dir=args.icons_dir)
    except OSError as exc:
        print(f"Could not install PlexiSign menu entry: {exc}", file=sys.stderr)
        return 1
    refresh_caches(os.path.dirname(paths["desktop"]))
    print(f"Installed menu entry: {paths['desktop']}")
    print(f"Installed icon:       {paths['icon']}")
    if paths.get("masked"):
        print("Hid competing PlexiSign menu entries:")
        for path in paths["masked"]:
            print(f"  {path}")
    print("PlexiSign should now appear in your applications menu. "
          "Some desktops may need a logout/login or menu refresh.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
