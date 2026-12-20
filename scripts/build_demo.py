#!/usr/bin/env python3
"""Build a sample PlexiSign design and write example output files.

Usage:  .venv/bin/python scripts/build_demo.py
Writes to the ``examples/`` folder: demo.plexisign, demo.plt, demo.gcode,
demo.svg, demo.dxf, sample-logo.png (a bitmap to try Trace Image on) and
traced-logo.plexisign (that bitmap already traced into editable vectors).
"""

from __future__ import annotations

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from plexisign import cutters, fonts, formats, geometry, model, trace  # noqa: E402
from plexisign.model import (ellipse_subpaths, make_shape, make_text_shape, new_document,
                             node, rect_subpaths, translate_subpaths)


def pick_font(style_word="Bold", family="DejaVu Sans"):
    candidates = [f for f in fonts.list_fonts() if f["family"] == family]
    for f in candidates:
        if style_word.lower() in f["style"].lower() or style_word.lower() in f["label"].lower():
            return f["id"]
    if candidates:
        return candidates[0]["id"]
    return fonts.list_fonts()[0]["id"]


def star_subpath(cx, cy, r_out, r_in, points=5, rotation=-90.0):
    nodes = []
    for i in range(points * 2):
        r = r_out if i % 2 == 0 else r_in
        a = math.radians(rotation + i * 180.0 / points)
        nodes.append(node(cx + r * math.cos(a), cy + r * math.sin(a)))
    return {"nodes": nodes, "closed": True}


def build_demo_doc():
    doc = new_document(400, 300)
    bold = pick_font("Bold")
    regular = pick_font("Regular")

    frame = make_shape(subpaths=rect_subpaths(18, 18, 364, 264), name="Frame",
                       fill=None, stroke="#334155", stroke_width=0.5)

    star = make_shape(subpaths=[star_subpath(320, 80, 38, 16)], name="Star",
                      fill="#f59e0b", stroke="#b45309", stroke_width=0.4)

    t1_out = translate_subpaths(fonts.outline_text("PLEXI", bold, 66, tracking=1.5), 42, 136)
    t1 = make_text_shape("PLEXI", bold, 66, 42, 136, t1_out, tracking=1.5, name="Text: PLEXI")
    t1["fill"] = "#1d4ed8"
    t1["stroke"] = None

    t2_out = translate_subpaths(fonts.outline_text("SIGN STUDIO", regular, 16, tracking=2.6), 45, 166)
    t2 = make_text_shape("SIGN STUDIO", regular, 16, 45, 166, t2_out, tracking=2.6, name="Text: SIGN STUDIO")
    t2["fill"] = "#0f172a"
    t2["stroke"] = None

    # pill badge: weld two circles and a bar, then subtract the centre hole
    badge_subs = geometry.boolean_op("weld", [
        [ellipse_subpaths(72, 228, 24, 24)[0]],
        [rect_subpaths(72, 204, 240, 48)[0]],
        [ellipse_subpaths(312, 228, 24, 24)[0]],
    ])
    badge_subs = geometry.boolean_op("subtract", [
        badge_subs,
        [ellipse_subpaths(192, 228, 10, 10)[0]],
    ])
    badge = make_shape(subpaths=badge_subs, name="Badge (welded, hole cut out)",
                       fill="#10b981", stroke="#065f46", stroke_width=0.4)

    t3_out = translate_subpaths(fonts.outline_text("VINYL", bold, 15, tracking=2.2), 108, 234)
    t3 = make_text_shape("VINYL", bold, 15, 108, 234, t3_out, tracking=2.2, name="Text: VINYL")
    t3["fill"] = "#052e16"
    t3["stroke"] = None

    t4_out = translate_subpaths(fonts.outline_text("CUT", bold, 15, tracking=2.2), 232, 234)
    t4 = make_text_shape("CUT", bold, 15, 232, 234, t4_out, tracking=2.2, name="Text: CUT")
    t4["fill"] = "#052e16"
    t4["stroke"] = None

    doc["shapes"] = [frame, star, t1, t2, badge, t3, t4]
    settings = doc["settings"]
    settings.update({"profile": "hpgl", "speed": 25.0, "force": 4.0, "overcut": 0.5,
                     "sort": True, "unify": True})
    return doc


def build_sample_logo(path):
    """Paint a simple black-and-white emblem bitmap for trying out Trace Image."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPolygonF

    img = QImage(480, 360, QImage.Format_RGB32)
    img.fill(QColor("#ffffff"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setPen(Qt.NoPen)
    # ring + star emblem on the left
    p.setBrush(QColor("#000000"))
    p.drawEllipse(QPointF(150, 180), 110, 110)
    p.setBrush(QColor("#ffffff"))
    p.drawEllipse(QPointF(150, 180), 78, 78)
    star = QPolygonF()
    for i in range(10):
        r = 50 if i % 2 == 0 else 21
        a = math.radians(-90 + i * 36)
        star.append(QPointF(150 + r * math.cos(a), 180 + r * math.sin(a)))
    p.setBrush(QColor("#000000"))
    p.drawPolygon(star)
    # three rounded bars + dot on the right
    for y, w in ((104, 150), (168, 110), (232, 132)):
        p.drawRoundedRect(QRectF(285, y, w, 28), 14, 14)
    p.drawEllipse(QPointF(407, 246), 16, 16)
    p.end()
    img.save(path)
    return path


def build_traced_doc(logo_path):
    """Trace the sample logo and wrap the result in a ready-to-open project."""
    doc = new_document(300, 200)
    res = trace.trace_image(logo_path, threshold=128, blur=1, simplify_mm=0.3, target_width_mm=150.0)
    sh = make_shape(subpaths=res.subpaths, name="Trace: sample-logo.png", fill="#334155",
                    stroke=None, stroke_width=0.0)
    bb = model.subpaths_bbox(sh["subpaths"])
    model.translate_shape(sh, (300.0 - (bb[2] - bb[0])) / 2.0 - bb[0],
                          (200.0 - (bb[3] - bb[1])) / 2.0 - bb[1])
    doc["shapes"] = [sh]
    return doc, res


def main():
    out_dir = os.path.join(ROOT, "examples")
    os.makedirs(out_dir, exist_ok=True)
    doc = build_demo_doc()
    formats.save_project(doc, os.path.join(out_dir, "demo.plexisign"))

    settings = doc["settings"]
    tp = cutters.build_toolpath(doc["shapes"], doc["page"], settings)
    st = tp["stats"]
    print(f"Toolpath: {st['contours']} contours, {st['points']} points, "
          f"cut {st['cut_length_mm']:.1f} mm, travel {st['travel_length_mm']:.1f} mm, "
          f"est {st['estimated_seconds']:.0f} s")

    with open(os.path.join(out_dir, "demo.plt"), "w", encoding="ascii") as fh:
        fh.write(cutters.generate_output(tp, doc["page"], settings))
    gcode_settings = {**settings, "profile": "gcode", "speed": 1200.0}
    with open(os.path.join(out_dir, "demo.gcode"), "w", encoding="ascii") as fh:
        fh.write(cutters.generate_output(tp, doc["page"], gcode_settings))
    with open(os.path.join(out_dir, "demo.svg"), "w", encoding="utf-8") as fh:
        fh.write(formats.export_svg(doc))
    with open(os.path.join(out_dir, "demo.dxf"), "w", encoding="utf-8") as fh:
        fh.write(formats.export_dxf(doc))
    # bitmap + auto-traced example
    logo_path = os.path.join(out_dir, "sample-logo.png")
    build_sample_logo(logo_path)
    traced_doc, res = build_traced_doc(logo_path)
    formats.save_project(traced_doc, os.path.join(out_dir, "traced-logo.plexisign"))
    print(f"Trace: {res.contours} contours, {res.nodes} nodes, {res.width_mm:.1f} x {res.height_mm:.1f} mm")

    for name in ("demo.plexisign", "demo.plt", "demo.gcode", "demo.svg", "demo.dxf",
                 "sample-logo.png", "traced-logo.plexisign"):
        size = os.path.getsize(os.path.join(out_dir, name))
        print(f"  wrote examples/{name} ({size:,} bytes)")


if __name__ == "__main__":
    main()
