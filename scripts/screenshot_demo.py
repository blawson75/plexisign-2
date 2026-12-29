#!/usr/bin/env python3
"""Render offscreen screenshots of the real application with the demo design."""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from plexisign.ui import theme  # noqa: E402
from plexisign.ui.main_window import MainWindow  # noqa: E402
from scripts.build_demo import build_demo_doc  # noqa: E402


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "/tmp/opencode"
    os.makedirs(out_dir, exist_ok=True)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(theme.STYLESHEET)
    win = MainWindow()
    win.resize(1440, 900)
    win.show()
    app.processEvents()
    win.doc = build_demo_doc()
    win.current_path = os.path.join(ROOT, "examples", "demo.plexisign")
    win.dirty = False
    win._sync_document_panel()
    win._sync_cut_panel()
    win._sync_shape_panel()
    win._sync_layers()
    win._update_title()
    win._update_undo_buttons()
    win.fit_view()
    app.processEvents()

    # 1. Select the headline text to show the text/shape inspector
    text1 = next(s for s in win.doc["shapes"] if s.get("text") == "PLEXI")
    win.set_selection([text1["id"]])
    win.set_tool("select")
    app.processEvents()
    win.grab().save(os.path.join(out_dir, "plexisign_design.png"))

    # 2. Node tool on the star to show node editing
    star = next(s for s in win.doc["shapes"] if s.get("name") == "Star")
    win.set_selection([star["id"]])
    win.set_tool("node")
    win.sel_nodes = {(star["id"], 0, 0), (star["id"], 0, 1)}
    win.refresh_node_buttons()
    win.canvas.update()
    app.processEvents()
    win.grab().save(os.path.join(out_dir, "plexisign_nodes.png"))

    # 3. Toolpath preview
    win.set_selection([])
    win.set_tool("select")
    win.preview_btn.setChecked(True)
    app.processEvents()
    win.grab().save(os.path.join(out_dir, "plexisign_preview.png"))

    # 4. Scrolled-down sidebar to show the Cut / Output card
    bar = win.sidebar_scroll.verticalScrollBar()
    bar.setValue(bar.maximum())
    win.set_tool("select")
    win.set_selection([next(s for s in win.doc["shapes"] if s.get("text") == "PLEXI")["id"]])
    app.processEvents()
    win.grab().save(os.path.join(out_dir, "plexisign_cut.png"))

    # 5. Colour separation: one cut pass per colour, coloured preview overlay
    win.set_selection([])
    win.color_chk.setChecked(True)
    app.processEvents()
    bar.setValue(bar.maximum())
    app.processEvents()
    win.grab().save(os.path.join(out_dir, "plexisign_color_passes.png"))
    win.color_chk.setChecked(False)
    win.preview_btn.setChecked(False)
    app.processEvents()

    # 6. Color Trace on the imported sample logo, with the live colour preview
    logo = os.path.join(ROOT, "examples", "sample-logo.png")
    if os.path.isfile(logo):
        win.dirty = False
        win.new_document()
        sh = win.place_image(logo, width_mm=150.0)
        win.set_tool("colortrace")
        win.run_trace(sh, None, "colortrace")
        app.processEvents()
        bar.setValue(win.trace_box.mapTo(win.sidebar_scroll.widget(), win.trace_box.rect()
                                         .topLeft()).y() - 40)
        app.processEvents()
        win.grab().save(os.path.join(out_dir, "plexisign_trace.png"))
        win.clear_trace_preview()
        app.processEvents()

    win.dirty = False
    win.close()
    print("Screenshots written to", out_dir)


if __name__ == "__main__":
    main()
