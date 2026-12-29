"""Interactive design canvas: painting, hit testing and all direct tools."""

from __future__ import annotations

import copy
import math

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QCursor, QFont, QPainter, QPainterPath,
                           QPainterPathStroker, QPen, QPolygonF, QTransform)
from PySide6.QtWidgets import QApplication, QWidget

from .. import bitmaps, cutters, fonts, geometry, model, pathedit, textpath
from ..model import (ellipse_subpaths, flatten_cubic, iter_segments, line_subpaths, node,
                     rect_subpaths, subpaths_bbox, translate_subpaths)
from . import theme


def subpaths_to_qpath(subpaths):
    path = QPainterPath()
    path.setFillRule(Qt.OddEvenFill)
    for sub in subpaths:
        nodes = sub.get("nodes") or []
        if not nodes:
            continue
        path.moveTo(nodes[0]["x"], nodes[0]["y"])
        for p0, p1, p2, p3, is_line in iter_segments(sub):
            if is_line:
                path.lineTo(*p3)
            else:
                path.cubicTo(p1[0], p1[1], p2[0], p2[1], p3[0], p3[1])
        if sub.get("closed"):
            path.closeSubpath()
    return path


def _split_cubic_at(p0, p1, p2, p3, t):
    def lerp(a, b):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    a = lerp(p0, p1)
    b = lerp(p1, p2)
    c = lerp(p2, p3)
    d = lerp(a, b)
    e = lerp(b, c)
    f = lerp(d, e)
    return (p0, a, d, f), (f, e, c, p3)


HANDLE_NAMES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")
# Path Edit tools that show and work on points
POINT_TOOLS = ("node", "addpoint", "delpoint", "scissors", "startpoint", "makearc")


class CanvasWidget(QWidget):
    def __init__(self, mw):
        super().__init__(mw)
        self.mw = mw
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(400, 320)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.drag = None
        self.pen = None
        self.space_down = False
        self._shift_key_down = False
        self._cursor_shape = Qt.ArrowCursor
        self.guide_preview = None   # (axis, value) while dragging from a ruler
        self.measurement = None     # ((x0, y0), (x1, y1)) from the Measure tool

    # ------------------------------------------------------------------
    # coordinate helpers
    # ------------------------------------------------------------------
    @property
    def z(self):
        return self.mw.zoom

    def screen_to_world(self, pos):
        return QPointF((pos.x() - self.mw.pan_x) / self.z, (pos.y() - self.mw.pan_y) / self.z)

    def world_to_screen(self, x, y):
        return QPointF(x * self.z + self.mw.pan_x, y * self.z + self.mw.pan_y)

    def _n(self, px):
        """Convert a pixel length to world (mm) units."""
        return px / self.z

    # ------------------------------------------------------------------
    # painting
    # ------------------------------------------------------------------
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.fillRect(self.rect(), QColor(theme.WORKSPACE))
        mw = self.mw
        doc = mw.doc
        z, px, py = self.z, mw.pan_x, mw.pan_y
        page_w = float(doc["page"]["w"])
        page_h = float(doc["page"]["h"])
        page_screen = QRectF(px, py, page_w * z, page_h * z)

        # page shadow + sheet
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(15, 23, 42, 28))
        p.drawRoundedRect(page_screen.translated(2, 4), 2, 2)
        p.setBrush(QColor(theme.PAGE))
        p.setPen(QPen(QColor("#c3cddb"), 1))
        p.drawRect(page_screen)

        p.save()
        p.setTransform(QTransform(z, 0, 0, z, px, py))

        self._paint_grid(p, page_w, page_h)

        # shapes
        for shape in doc["shapes"]:
            if shape.get("visible", True):
                self._paint_shape(p, shape)

        self._paint_guides(p)

        # transient creation / rubber band overlays (world coordinates)
        self._paint_transient(p)

        # cutter preview lines
        if mw.preview_on and mw.toolpath:
            self._paint_toolpath_lines(p, mw.toolpath)

        # selection visuals
        self._paint_selection(p)

        p.restore()

        # screen-space overlays: toolpath markers, page label, selection size
        if mw.preview_on and mw.toolpath:
            self._paint_toolpath_markers(p, mw.toolpath)
        self._paint_page_tag(p, page_screen)
        self._paint_selection_size_tag(p)
        self._paint_measurement(p)
        p.end()
        if hasattr(mw, "h_ruler"):
            mw.h_ruler.update()
        if hasattr(mw, "v_ruler"):
            mw.v_ruler.update()

    def _paint_grid(self, p, page_w, page_h):
        if not self.mw.grid_on or self.z < 0.25:
            return
        minor = 10.0
        major = 50.0
        pen_minor = QPen(QColor("#eef2f7"))
        pen_minor.setCosmetic(True)
        pen_minor.setWidthF(1.0)
        pen_major = QPen(QColor("#dfe6ef"))
        pen_major.setCosmetic(True)
        pen_major.setWidthF(1.0)
        p.save()
        p.setClipRect(QRectF(0, 0, page_w, page_h))
        p.setBrush(Qt.NoBrush)
        if minor * self.z >= 6:
            p.setPen(pen_minor)
            x = minor
            while x < page_w - 1e-6:
                p.drawLine(QPointF(x, 0), QPointF(x, page_h))
                x += minor
            y = minor
            while y < page_h - 1e-6:
                p.drawLine(QPointF(0, y), QPointF(page_w, y))
                y += minor
        p.setPen(pen_major)
        x = major
        while x < page_w - 1e-6:
            p.drawLine(QPointF(x, 0), QPointF(x, page_h))
            x += major
        y = major
        while y < page_h - 1e-6:
            p.drawLine(QPointF(0, y), QPointF(page_w, y))
            y += major
        p.restore()

    def _paint_trace_overlay(self, p, shape, img, scale):
        """Color Trace preview: the reduced colours on white, over the bitmap's frame."""
        t = bitmaps.image_transform(shape)
        if t is None:
            return
        p.save()
        p.setTransform(t, True)
        w, h = shape["px"]
        p.fillRect(QRectF(0, 0, w, h), QColor("#ffffff"))
        p.drawImage(QRectF(0, 0, w, h), img)
        p.restore()

    def _paint_pcut_overlay(self, p, shape, path, scale, color):
        """Picture Cut preview: the faded picture with the vinyl that will be cut on top."""
        t = bitmaps.image_transform(shape)
        if t is None:
            return
        p.save()
        p.setTransform(t, True)
        w, h = shape["px"]
        p.fillRect(QRectF(0, 0, w, h), QColor("#ffffff"))
        p.setOpacity(0.25)
        img = bitmaps.qimage(self.mw.doc, shape.get("image"))
        if img is not None:
            p.drawImage(QRectF(0, 0, w, h), img)
        p.setOpacity(1.0)
        p.scale(scale, scale)
        p.translate(0.5, 0.5)       # traced pixel centres sit on whole numbers
        p.fillPath(path, QColor(color))
        p.restore()

    def _paint_shape(self, p, shape):
        if bitmaps.is_image(shape):
            ov = getattr(self.mw, "trace_overlay", None)
            if ov is not None and ov[0] == shape.get("id"):
                self._paint_trace_overlay(p, shape, ov[1], ov[2])
                return
            pc = getattr(self.mw, "pcut_overlay", None)
            if pc is not None and pc[0] == shape.get("id"):
                self._paint_pcut_overlay(p, shape, *pc[1:])
                return
            if not bitmaps.paint_image(p, self.mw.doc, shape):
                pen = QPen(QColor("#94a3b8"))
                pen.setCosmetic(True)
                pen.setStyle(Qt.DashLine)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                p.drawPath(subpaths_to_qpath(shape.get("subpaths", [])))
            return
        path = subpaths_to_qpath(shape.get("subpaths", []))
        if path.isEmpty():
            return
        fill = shape.get("fill")
        stroke = shape.get("stroke")
        sw = float(shape.get("stroke_width") or 0.0)
        has_fill = bool(fill) and fill != "none"
        has_stroke = bool(stroke) and stroke != "none" and sw > 0
        if has_fill:
            c = QColor(fill)
            if not c.isValid():
                c = QColor("#64748b")
            p.setBrush(c)
            p.setPen(Qt.NoPen)
            p.drawPath(path)
        if has_stroke:
            c = QColor(stroke)
            if not c.isValid():
                c = QColor("#0f172a")
            pen = QPen(c, sw, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            p.setBrush(Qt.NoBrush)
            p.setPen(pen)
            p.drawPath(path)
        if not has_fill and not has_stroke:
            pen = QPen(QColor("#94a3b8"))
            pen.setCosmetic(True)
            pen.setWidthF(1.0)
            pen.setStyle(Qt.DashLine)
            p.setBrush(Qt.NoBrush)
            p.setPen(pen)
            p.drawPath(path)

    # ------------------------------------------------------------------
    # guides, snapping and measuring
    # ------------------------------------------------------------------
    GRID_STEP = 10.0

    def _snap_value(self, v, axis):
        """Snap a world coordinate on axis 'x' or 'y' to guides / grid."""
        mw = self.mw
        if not mw.snap_on:
            return v
        tol = self._n(6)
        best = None
        for g in mw.guides("v" if axis == "x" else "h"):
            if abs(g - v) <= tol and (best is None or abs(g - v) < abs(best - v)):
                best = g
        if best is None and mw.grid_on:
            g = round(v / self.GRID_STEP) * self.GRID_STEP
            if abs(g - v) <= tol:
                best = g
        return v if best is None else best

    def _snap_node(self, x, y, exclude_nodes=()):
        """Nearest shape anchor within reach of (x, y), or None."""
        tol = self._n(6)
        best = None
        best_d = tol
        for sh in self.mw.doc["shapes"]:
            if not sh.get("visible", True):
                continue
            sid = sh["id"]
            for si, sub in enumerate(sh.get("subpaths", [])):
                for ni, nd in enumerate(sub.get("nodes", [])):
                    nx, ny = nd["x"], nd["y"]
                    if abs(nx - x) > best_d or abs(ny - y) > best_d:
                        continue
                    if (sid, si, ni) in exclude_nodes:
                        continue
                    d = math.hypot(nx - x, ny - y)
                    if d <= best_d:
                        best, best_d = (nx, ny), d
        return best

    def snap_point(self, x, y, exclude_nodes=()):
        """Snap a point to shape nodes, then guides / grid (when snapping is on)."""
        if self.mw.snap_on:
            hit = self._snap_node(x, y, exclude_nodes)
            if hit is not None:
                return hit
        return self._snap_value(x, "x"), self._snap_value(y, "y")

    def _snap_correction(self, values, axis):
        """Smallest shift that snaps one of ``values`` (edges / centre)."""
        best = 0.0
        found = False
        for v in values:
            s = self._snap_value(v, axis)
            if abs(s - v) > 1e-12 and (not found or abs(s - v) < abs(best)):
                best = s - v
                found = True
        return best

    def _guide_at(self, w):
        tol = self._n(4)
        for axis, coord in (("v", w.x()), ("h", w.y())):
            for i, g in enumerate(self.mw.guides(axis)):
                if abs(g - coord) <= tol:
                    return axis, i
        return None

    def _drag_guide(self, w, pos):
        d = self.drag
        mw = self.mw
        guides = mw.doc.get("guides", {}).get(d["axis"], [])
        if d["index"] >= len(guides):
            return
        self._ensure_undo(d)
        guides[d["index"]] = w.x() if d["axis"] == "v" else w.y()
        mw.set_status_override(
            f"Guide {mw.units.label(guides[d['index']], 1)} — drop on a ruler to remove")
        self.update()

    def _paint_guides(self, p):
        guides = self.mw.doc.get("guides") or {}
        items = [("h", g) for g in guides.get("h", [])] + [("v", g) for g in guides.get("v", [])]
        if self.guide_preview is not None:
            items.append(self.guide_preview)
        if not items:
            return
        tl = self.screen_to_world(QPointF(0, 0))
        br = self.screen_to_world(QPointF(self.width(), self.height()))
        pen = QPen(QColor("#06b6d4"))
        pen.setCosmetic(True)
        pen.setWidthF(1.0)
        p.setPen(pen)
        for axis, g in items:
            if axis == "h":
                p.drawLine(QPointF(tl.x(), g), QPointF(br.x(), g))
            else:
                p.drawLine(QPointF(g, tl.y()), QPointF(g, br.y()))

    def measure_text(self, a, b):
        u = self.mw.units
        dx, dy = b[0] - a[0], b[1] - a[1]
        ang = -math.degrees(math.atan2(dy, dx))  # counter-clockwise, y up
        return (f"Distance {u.label(math.hypot(dx, dy), 2)}   ΔX {u.label(dx, 2)}   "
                f"ΔY {u.label(-dy, 2)}   Angle {ang:.1f}°")

    def _paint_measurement(self, p):
        if self.measurement is None or self.mw.tool != "measure":
            return
        a, b = self.measurement
        sa, sb = self.world_to_screen(*a), self.world_to_screen(*b)
        pen = QPen(QColor("#ea580c"), 1.5)
        p.setPen(pen)
        p.drawLine(sa, sb)
        for s in (sa, sb):
            p.drawEllipse(s, 3.0, 3.0)
        u = self.mw.units
        text = u.label(math.hypot(b[0] - a[0], b[1] - a[1]), 2)
        f = QFont("DejaVu Sans")
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        fm = p.fontMetrics()
        w = fm.horizontalAdvance(text) + 12
        mid = QPointF((sa.x() + sb.x()) / 2.0, (sa.y() + sb.y()) / 2.0)
        r = QRectF(mid.x() - w / 2.0, mid.y() - 22, w, 17)
        p.setPen(QPen(QColor("#fdba74"), 1.0))
        p.setBrush(QColor(255, 255, 255, 235))
        p.drawRoundedRect(r, 4, 4)
        p.setPen(QColor("#9a3412"))
        p.drawText(r, Qt.AlignCenter, text)

    @staticmethod
    def _snap45(start, cur, shift):
        if not shift:
            return cur
        dx, dy = cur[0] - start[0], cur[1] - start[1]
        ang = round(math.atan2(dy, dx) / (math.pi / 4.0)) * (math.pi / 4.0)
        length = math.hypot(dx, dy)
        return (start[0] + math.cos(ang) * length, start[1] + math.sin(ang) * length)

    def _paint_transient(self, p):
        d = self.drag
        if not d:
            return
        kind = d.get("kind")
        if kind == "trace-box":
            (x0, y0), (x1, y1) = d["start"], d["cur"]
            pen = QPen(QColor("#ea580c"))
            pen.setCosmetic(True)
            pen.setWidthF(1.3)
            pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.setBrush(QColor(234, 88, 12, 24))
            p.drawRect(QRectF(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0)))
            return
        if kind == "point-rubber":
            poly = self._point_rubber_polygon(d)
            pen = QPen(QColor(theme.SELECT))
            pen.setCosmetic(True)
            pen.setWidthF(1.2)
            pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.setBrush(QColor(37, 99, 235, 26))
            p.drawPolygon(QPolygonF([QPointF(*q) for q in poly]))
            return
        if kind == "text-box":
            (x0, y0), (x1, y1) = d["start"], d["cur"]
            pen = QPen(QColor(theme.SELECT))
            pen.setCosmetic(True)
            pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0)))
            return
        if kind == "knife":
            pen = QPen(QColor("#dc2626"))
            pen.setCosmetic(True)
            pen.setWidthF(1.5)
            pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(*d["start"]), QPointF(*d["cur"]))
            return
        if kind == "erase":
            width = self.mw.units.mm(self.mw.eraser_size_spin)
            pen = QPen(QColor(220, 38, 38, 90), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            path = QPainterPath()
            pts = d["points"]
            path.moveTo(*pts[0])
            if len(pts) == 1:
                path.lineTo(pts[0][0] + 1e-3, pts[0][1])
            for q in pts[1:]:
                path.lineTo(*q)
            p.drawPath(path)
            return
        if kind == "rubber":
            x0, y0 = d["start"]
            x1, y1 = d["cur"]
            rect = QRectF(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))
            pen = QPen(QColor(theme.SELECT))
            pen.setCosmetic(True)
            pen.setWidthF(1.2)
            pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.setBrush(QColor(37, 99, 235, 26))
            p.drawRect(rect)
        elif kind == "create":
            x0, y0 = d["start"]
            x1, y1 = d["cur"]
            pen = QPen(QColor(theme.SELECT))
            pen.setCosmetic(True)
            pen.setWidthF(1.5)
            p.setPen(pen)
            p.setBrush(QColor(37, 99, 235, 22))
            tool = d["tool"]
            if tool == "rect":
                w, h = abs(x1 - x0), abs(y1 - y0)
                if w > 1e-6 and h > 1e-6 and self.mw.rect_default_radius() > 0:
                    subs = model.rounded_rect_subpaths(
                        min(x0, x1), min(y0, y1), w, h, self.mw.rect_default_radius())
                    p.drawPath(subpaths_to_qpath(subs))
                else:
                    p.drawRect(QRectF(min(x0, x1), min(y0, y1), w, h))
            elif tool == "ellipse":
                p.drawEllipse(QRectF(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0)))
            elif tool == "arrow":
                if abs(x1 - x0) > 1e-6 and abs(y1 - y0) > 1e-6:
                    p.drawPath(subpaths_to_qpath(model.arrow_subpaths(x0, y0, x1, y1)))
            elif tool in ("polygon", "star"):
                dx, dy = x1 - x0, y1 - y0
                if self._shift_active():
                    side = max(abs(dx), abs(dy))
                    x1 = x0 + math.copysign(side, dx if dx != 0 else 1)
                    y1 = y0 + math.copysign(side, dy if dy != 0 else 1)
                w, h = abs(x1 - x0), abs(y1 - y0)
                radius = min(w, h) / 2.0
                if radius > 0.1:
                    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
                    if tool == "polygon":
                        subs = model.polygon_subpaths(
                            cx, cy, radius, self.mw.polygon_default_sides())
                    else:
                        subs = model.star_subpaths(
                            cx, cy, radius, self.mw.star_default_points(),
                            self.mw.star_default_inner_ratio())
                    p.drawPath(subpaths_to_qpath(subs))
            else:
                p.drawLine(QPointF(x0, y0), QPointF(x1, y1))

    # ------------------------------------------------------------------
    # toolpath preview
    # ------------------------------------------------------------------
    def _preview_color(self, c, colors):
        """Colour for one cut contour: its cut colour when separating passes."""
        if c.get("color") and self.mw.doc.get("settings", {}).get("by_color"):
            col = QColor(c["color"])
            if col.isValid():
                return col
        return QColor(colors[(c["order"] - 1) % len(colors)])

    def _paint_toolpath_lines(self, p, tp):
        colors = theme.TOOL_COLORS
        pen_travel = QPen(QColor("#94a3b8"))
        pen_travel.setCosmetic(True)
        pen_travel.setWidthF(1.0)
        pen_travel.setStyle(Qt.DashLine)
        p.setBrush(Qt.NoBrush)
        p.setPen(pen_travel)
        for t in tp.get("travels", []):
            if t["length"] > 0.05:
                p.drawLine(QPointF(*t["from"]), QPointF(*t["to"]))
        for c in tp.get("contours", []):
            color = self._preview_color(c, colors)
            pen = QPen(color)
            pen.setCosmetic(True)
            pen.setWidthF(2.0)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            path = QPainterPath()
            pts = c["points"]
            path.moveTo(pts[0][0], pts[0][1])
            for x, y in pts[1:]:
                path.lineTo(x, y)
            if c["closed"]:
                path.closeSubpath()
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)

    def _paint_toolpath_markers(self, p, tp):
        colors = theme.TOOL_COLORS
        contours = tp.get("contours", [])
        show_numbers = len(contours) <= 40
        for c in contours:
            if c.get("repeat", 1) > 1:
                continue  # repeated passes share the first pass's marker
            color = self._preview_color(c, colors)
            # keep marker numbers legible even on very light pass colours
            lum = 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()
            ink = QColor("#0f172a") if lum > 190 else QColor("#ffffff")
            pts = c["points"]
            s0 = self.world_to_screen(*pts[0])
            r = 8.0
            # direction arrow wedge
            nxt = pts[1] if len(pts) > 1 else None
            if nxt is not None:
                s1 = self.world_to_screen(*nxt)
                dx, dy = s1.x() - s0.x(), s1.y() - s0.y()
                d = math.hypot(dx, dy)
                if d > 1e-6:
                    ux, uy = dx / d, dy / d
                    tip = QPointF(s0.x() + ux * (r + 8), s0.y() + uy * (r + 8))
                    b1 = QPointF(s0.x() + ux * (r + 1) - uy * 4.5, s0.y() + uy * (r + 1) + ux * 4.5)
                    b2 = QPointF(s0.x() + ux * (r + 1) + uy * 4.5, s0.y() + uy * (r + 1) - ux * 4.5)
                    tri = QPolygonF([tip, b1, b2])
                    p.setPen(Qt.NoPen)
                    p.setBrush(color)
                    p.drawPolygon(tri)
            p.setPen(QPen(QColor("#ffffff"), 1.5))
            p.setBrush(color)
            p.drawEllipse(s0, r, r)
            if show_numbers:
                f = QFont("DejaVu Sans")
                f.setPixelSize(9)
                f.setBold(True)
                p.setFont(f)
                p.setPen(ink)
                p.drawText(QRectF(s0.x() - r, s0.y() - r, 2 * r, 2 * r), Qt.AlignCenter, str(c["order"]))

    def _paint_page_tag(self, p, page_screen):
        doc = self.mw.doc
        u = self.mw.units
        text = (f"{u.display(doc['page']['w']):.1f} × "
                f"{u.display(doc['page']['h']):.1f} {u.suffix().strip()}")
        f = QFont("DejaVu Sans")
        f.setPixelSize(11)
        p.setFont(f)
        fm = p.fontMetrics()
        w = fm.horizontalAdvance(text) + 14
        r = QRectF(page_screen.left(), page_screen.top() - 24, w, 19)
        if r.top() < 2:
            r.moveTop(page_screen.top() + 6)
            r.moveLeft(page_screen.left() + 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 220))
        p.drawRoundedRect(r, 4, 4)
        p.setPen(QColor(theme.MUTED))
        p.drawText(r, Qt.AlignCenter, text)

    def _paint_selection_size_tag(self, p):
        bb = self.selection_bbox()
        if bb is None:
            return
        u = self.mw.units
        text = f"{u.label(bb[2] - bb[0], 1)} × {u.label(bb[3] - bb[1], 1)}"
        f = QFont("DejaVu Sans")
        f.setPixelSize(10)
        f.setBold(True)
        p.setFont(f)
        fm = p.fontMetrics()
        w = fm.horizontalAdvance(text) + 14
        h = fm.height() + 6
        top_left = self.world_to_screen(bb[0], bb[1])
        bottom_left = self.world_to_screen(bb[0], bb[3])
        right = self.world_to_screen(bb[2], bb[3])
        x = (top_left.x() + right.x()) / 2.0 - w / 2.0
        y = bottom_left.y() + 8.0
        if y + h > self.height() - 4.0:
            y = top_left.y() - h - 8.0
        x = max(4.0, min(self.width() - w - 4.0, x))
        y = max(4.0, min(self.height() - h - 4.0, y))
        r = QRectF(x, y, w, h)
        p.setPen(QPen(QColor("#93c5fd"), 1.0))
        p.setBrush(QColor(255, 255, 255, 238))
        p.drawRoundedRect(r, 4.0, 4.0)
        p.setPen(QColor("#1d4ed8"))
        p.drawText(r, Qt.AlignCenter, text)

    # ------------------------------------------------------------------
    # selection visuals
    # ------------------------------------------------------------------
    def selection_bbox(self):
        shapes = self.mw.selected_shapes()
        if not shapes:
            return None
        boxes = [subpaths_bbox(s.get("subpaths", [])) for s in shapes]
        boxes = [b for b in boxes if b]
        if not boxes:
            return None
        return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))

    def handle_points(self, bb):
        x0, y0, x1, y1 = bb
        mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        return {
            "nw": (x0, y0), "n": (mx, y0), "ne": (x1, y0), "e": (x1, my),
            "se": (x1, y1), "s": (mx, y1), "sw": (x0, y1), "w": (x0, my),
        }

    def rotate_handle_point(self, bb):
        x0, y0, x1, y1 = bb
        return ((x0 + x1) / 2.0, y0 - self._n(28))

    def _paint_selection(self, p):
        mw = self.mw
        tool = mw.tool
        shapes = mw.selected_shapes()
        if not shapes:
            return
        accent = QColor(theme.SELECT)
        pen = QPen(accent)
        pen.setCosmetic(True)
        pen.setWidthF(1.3)

        if tool in POINT_TOOLS:
            # faint outline + all anchors, handles for selected nodes
            hint = QPen(QColor(37, 99, 235, 110))
            hint.setCosmetic(True)
            hint.setWidthF(1.0)
            hint.setStyle(Qt.DashLine)
            for sh in shapes:
                p.setPen(hint)
                p.setBrush(Qt.NoBrush)
                p.drawPath(subpaths_to_qpath(sh["subpaths"]))
            hs = self._n(3.2)
            for sh in shapes:
                sid = sh["id"]
                for si, sub in enumerate(sh["subpaths"]):
                    for ni, nd in enumerate(sub["nodes"]):
                        selected = (sid, si, ni) in mw.sel_nodes
                        if selected:
                            # handles
                            hp = QPen(QColor("#64748b"))
                            hp.setCosmetic(True)
                            hp.setWidthF(1.1)
                            p.setPen(hp)
                            for hx, hy in ((nd["ix"], nd["iy"]), (nd["ox"], nd["oy"])):
                                if abs(hx - nd["x"]) > 1e-9 or abs(hy - nd["y"]) > 1e-9:
                                    p.drawLine(QPointF(nd["x"], nd["y"]), QPointF(hx, hy))
                            p.setBrush(QColor("#ffffff"))
                            p.setPen(pen)
                            for hx, hy in ((nd["ix"], nd["iy"]), (nd["ox"], nd["oy"])):
                                if abs(hx - nd["x"]) > 1e-9 or abs(hy - nd["y"]) > 1e-9:
                                    p.drawEllipse(QPointF(hx, hy), hs, hs)
                        p.setBrush(accent if selected else QColor("#ffffff"))
                        p.setPen(pen)
                        p.drawRect(QRectF(nd["x"] - hs, nd["y"] - hs, 2 * hs, 2 * hs))
                        if ni == 0:
                            # the start point shows as a double square
                            p.setBrush(Qt.NoBrush)
                            p.drawRect(QRectF(nd["x"] - 2 * hs, nd["y"] - 2 * hs,
                                              4 * hs, 4 * hs))
            return

        if tool == "pen":
            for sh in shapes:
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                p.drawPath(subpaths_to_qpath(sh["subpaths"]))
            self._paint_pen_handles(p, pen, accent)
            return

        for sh in shapes:
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(subpaths_to_qpath(sh["subpaths"]))
        self._paint_path_text_guides(p, accent)
        self._paint_kern_handles(p, accent)

        if tool != "select":
            self._paint_path_text_handle(p, accent)
            return
        bb = self.selection_bbox()
        if bb is None:
            return
        # dashed bounding box
        bp = QPen(accent)
        bp.setCosmetic(True)
        bp.setWidthF(1.0)
        bp.setStyle(Qt.DashLine)
        p.setPen(bp)
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(bb[0], bb[1], bb[2] - bb[0], bb[3] - bb[1]))
        # rotate handle
        rc = self.rotate_handle_point(bb)
        p.setPen(pen)
        p.drawLine(QPointF((bb[0] + bb[2]) / 2.0, bb[1]), QPointF(*rc))
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QPointF(*rc), self._n(5.5), self._n(5.5))
        # resize handles
        hs = self._n(4.2)
        p.setBrush(QColor("#ffffff"))
        p.setPen(pen)
        corner_overlay = self._corner_handle_info()
        for name, (hx, hy) in self.handle_points(bb).items():
            if corner_overlay is not None and name in ("nw", "ne", "se", "sw"):
                continue
            p.drawRect(QRectF(hx - hs, hy - hs, 2 * hs, 2 * hs))
        if corner_overlay is not None:
            # Corner-radius dots sit at the center of each quarter-circle arc.
            r = self._n(4.6)     # outer white dot
            rd = self._n(1.8)    # inner accent dot
            for cx, cy in corner_overlay.get("centers", corner_overlay["corners"]):
                p.setPen(pen)
                p.setBrush(QColor("#ffffff"))
                p.drawEllipse(QPointF(cx, cy), r, r)
                p.setPen(Qt.NoPen)
                p.setBrush(accent)
                p.drawEllipse(QPointF(cx, cy), rd, rd)
        # the path-text slide handle sits on top of the resize handles
        self._paint_path_text_handle(p, accent)

    # ------------------------------------------------------------------
    # hit testing
    # ------------------------------------------------------------------
    def hit_shape(self, w, pos=None, include_locked=False):
        tol = self._n(6) if pos is None else max(self._n(6), 0.01)
        shapes = self.mw.doc["shapes"]
        for shape in reversed(shapes):
            if not shape.get("visible", True):
                continue
            if shape.get("locked") and not include_locked:
                continue
            bb = subpaths_bbox(shape.get("subpaths", []))
            if bb is None:
                continue
            if not (bb[0] - tol <= w.x() <= bb[2] + tol and bb[1] - tol <= w.y() <= bb[3] + tol):
                continue
            path = subpaths_to_qpath(shape.get("subpaths", []))
            fill = shape.get("fill")
            if (fill and fill != "none" or bitmaps.is_image(shape)) and path.contains(w):
                return shape["id"]
            sw = float(shape.get("stroke_width") or 0.0)
            stroke = shape.get("stroke")
            has_stroke = bool(stroke) and stroke != "none" and sw > 0
            stroker = QPainterPathStroker()
            stroker.setWidth(max(sw if has_stroke else 0.0, tol * 2))
            stroker.setCapStyle(Qt.RoundCap)
            stroker.setJoinStyle(Qt.RoundJoin)
            if stroker.createStroke(path).contains(w):
                return shape["id"]
        return None

    def _pen_edit_shapes(self):
        """Shapes whose nodes/handles are editable with the Pen tool."""
        if self.mw.tool != "pen":
            return []
        if self.pen is not None:
            sh = self.mw.shape_by_id(self.pen["sid"])
            return [sh] if sh is not None else []
        shapes = self.mw.selected_shapes()
        if len(shapes) == 1 and shapes[0].get("type") not in ("text", "image"):
            return [shapes[0]]
        return []

    def _pen_handle_at(self, w):
        tol = self._n(6)
        independent = getattr(self.mw, "handle_mode", "default") == "independent"
        for sh in self._pen_edit_shapes():
            for si, sub in enumerate(sh.get("subpaths", [])):
                for ni, nd in enumerate(sub.get("nodes", [])):
                    for which in ("out", "in"):
                        hx, hy = (nd["ox"], nd["oy"]) if which == "out" else (nd["ix"], nd["iy"])
                        # In independent mode, both handles are always reachable
                        if not independent:
                            # In default mode, skip the "in" handle if "s" is True
                            # (mirrored/smooth nodes have a single center handle concept)
                            if which == "in" and nd.get("s"):
                                continue
                        if abs(hx - nd["x"]) < 1e-9 and abs(hy - nd["y"]) < 1e-9:
                            continue
                        if abs(w.x() - hx) <= tol and abs(w.y() - hy) <= tol:
                            return sh, si, ni, which
        return None

    def _paint_pen_handles(self, p, pen, accent):
        """Show anchors and curve point handles while the Pen tool is active."""
        shapes = self._pen_edit_shapes()
        if not shapes:
            return
        hs = self._n(3.2)
        hp = QPen(QColor("#64748b"))
        hp.setCosmetic(True)
        hp.setWidthF(1.1)
        for sh in shapes:
            for si, sub in enumerate(sh.get("subpaths", [])):
                nodes = sub.get("nodes", [])
                for nd in nodes:
                    for hx, hy in ((nd["ix"], nd["iy"]), (nd["ox"], nd["oy"])):
                        if abs(hx - nd["x"]) < 1e-9 and abs(hy - nd["y"]) < 1e-9:
                            continue
                        p.setPen(hp)
                        p.drawLine(QPointF(nd["x"], nd["y"]), QPointF(hx, hy))
                        p.setBrush(QColor("#ffffff"))
                        p.setPen(pen)
                        p.drawEllipse(QPointF(hx, hy), hs, hs)
                for ni, nd in enumerate(nodes):
                    p.setPen(pen)
                    active = (self.pen is not None and sh["id"] == self.pen["sid"]
                              and si == self.pen["si"] and ni == len(nodes) - 1)
                    p.setBrush(accent if active else QColor("#ffffff"))
                    p.drawRect(QRectF(nd["x"] - hs, nd["y"] - hs, 2 * hs, 2 * hs))

    def hit_handle(self, w, bb):
        tol = self._n(8)
        rc = self.rotate_handle_point(bb)
        if math.hypot(w.x() - rc[0], w.y() - rc[1]) <= tol:
            return "rotate"
        for name, (hx, hy) in self.handle_points(bb).items():
            if abs(w.x() - hx) <= tol and abs(w.y() - hy) <= tol:
                return name
        return None

    def _corner_handle_info(self):
        """Return corner-radius handle data for the selected rounded rect.

        Returns ``{"shape": sh, "corners": corners, "centers": centers}`` where
        ``centers`` are the quarter-circle arc centers (dot positions) computed as
        ``corner + r * bisector`` so they sit at the center of each corner's circle.
        """
        if self.mw.tool != "select":
            return None
        shapes = self.mw.selected_shapes()
        if len(shapes) != 1:
            return None
        sh = shapes[0]
        if sh.get("type") in ("text", "image"):
            return None
        d = self.drag
        if d is not None and d.get("kind") == "corner-radius":
            # During drag, compute arc centers from the drag corners + current radius
            corners = d["corners"]
            # Use the shape's current corner radius (updated by _drag_corner_radius),
            # not the stale start_radius from drag start
            r = sh.get("corner_radius", 0.0)
            if r <= 1e-6:
                r = model.rect_corner_radius(sh.get("subpaths", []))
            # Compute bisector for each corner from edge directions
            centers = []
            n = len(corners)
            for i in range(n):
                cur = corners[i]
                prev = corners[(i - 1) % n]
                nxt = corners[(i + 1) % n]
                # incoming edge: cur -> prev (reversed to point into the corner),
                # outgoing edge: cur -> nxt
                v1x, v1y = prev[0] - cur[0], prev[1] - cur[1]  # reversed: points into corner
                v2x, v2y = nxt[0] - cur[0], nxt[1] - cur[1]
                l1 = math.hypot(v1x, v1y) or 1.0
                l2 = math.hypot(v2x, v2y) or 1.0
                ux, uy = v1x / l1 + v2x / l2, v1y / l1 + v2y / l2
                bl = math.hypot(ux, uy) or 1.0
                bx, by = ux / bl, uy / bl  # normalized bisector
                cx, cy = cur[0] + r * bx, cur[1] + r * by
                centers.append((cx, cy))
            return {"shape": sh, "corners": corners, "centers": centers}
        subpaths = sh.get("subpaths", [])
        if model.rect_corner_radius(subpaths) <= 1e-6:
            return None
        corners = model.rect_corners(subpaths)
        if corners is None:
            return None
        # Compute arc centers: corner + r * bisector
        r = model.rect_corner_radius(subpaths)
        centers = []
        n = len(corners)
        for i in range(n):
            cur = corners[i]
            prev = corners[(i - 1) % n]
            nxt = corners[(i + 1) % n]
            # incoming edge: cur -> prev (reversed to point into the corner),
            # outgoing edge: cur -> nxt
            v1x, v1y = prev[0] - cur[0], prev[1] - cur[1]  # reversed: points into corner
            v2x, v2y = nxt[0] - cur[0], nxt[1] - cur[1]
            l1 = math.hypot(v1x, v1y) or 1.0
            l2 = math.hypot(v2x, v2y) or 1.0
            ux, uy = v1x / l1 + v2x / l2, v1y / l1 + v2y / l2
            bl = math.hypot(ux, uy) or 1.0
            bx, by = ux / bl, uy / bl
            cx, cy = cur[0] + r * bx, cur[1] + r * by
            centers.append((cx, cy))
        return {"shape": sh, "corners": corners, "centers": centers}

    def _corner_handle_at(self, w):
        info = self._corner_handle_info()
        if info is None:
            return None
        tol = self._n(8)
        best = None
        best_dist = tol + 1e-12
        # Test against arc centers (dot positions); fall back to corners
        for cx, cy in info.get("centers", [info["corners"][idx] for idx in range(len(info["corners"]))]):
            dist = math.hypot(w.x() - cx, w.y() - cy)
            if dist <= best_dist:
                best_dist = dist
                best = None  # will be set below from centers indexing
        # If we found a center, map back to corner index; otherwise use original logic
        centers = info.get("centers")
        if centers is not None:
            # Find the closest center and return its index
            best_idx = None
            best_d2 = float('inf')
            for idx, (cx, cy) in enumerate(centers):
                d2 = (w.x() - cx) ** 2 + (w.y() - cy) ** 2
                if d2 < best_d2:
                    best_d2 = d2
                    best_idx = idx
            if best_idx is not None:
                return best_idx, info
        # Fall back to corner-based hit testing
        for idx, (cx, cy) in enumerate(info["corners"]):
            dist = math.hypot(w.x() - cx, w.y() - cy)
            if dist <= best_dist:
                best_dist = dist
                best = idx
        if best is None:
            return None
        return best, info

    def _snapshot_selected(self):
        return {sh["id"]: copy.deepcopy(sh) for sh in self.mw.selected_shapes()}

    # ------------------------------------------------------------------
    # mouse events
    # ------------------------------------------------------------------
    def mousePressEvent(self, event):
        self.setFocus(Qt.MouseFocusReason)
        pos = event.position()
        if event.button() == Qt.MiddleButton or (event.button() == Qt.LeftButton and self.space_down):
            self.drag = {"kind": "pan", "start": QPointF(pos), "pan": (self.mw.pan_x, self.mw.pan_y)}
            self._set_cursor(Qt.ClosedHandCursor)
            return
        if event.button() == Qt.RightButton:
            if self.mw.tool == "pen":
                self.finish_pen()
            return
        if event.button() != Qt.LeftButton:
            return
        w = self.screen_to_world(pos)
        tool = self.mw.tool
        if tool == "select":
            self._press_select(w, event.modifiers())
        elif tool == "node":
            self._press_node(w, event.modifiers())
        elif tool in ("addpoint", "delpoint", "scissors", "startpoint"):
            self._press_point_tool(w, tool)
        elif tool == "makearc":
            self._press_make_arc(w)
        elif tool in ("autotrace", "colortrace", "centertrace", "picturecut"):
            self.drag = {"kind": "trace-box", "start": (w.x(), w.y()), "cur": (w.x(), w.y()),
                         "ctrl": bool(event.modifiers() & Qt.ControlModifier)}
            self.update()
        elif tool == "pen":
            self._press_pen(w, event.modifiers())
        elif tool in ("rect", "ellipse", "line", "polygon", "star", "arrow"):
            sx, sy = self.snap_point(w.x(), w.y())
            self.drag = {"kind": "create", "start": (sx, sy), "cur": (sx, sy), "tool": tool}
            self.update()
        elif tool == "measure":
            sx, sy = self.snap_point(w.x(), w.y())
            self.measurement = None
            self.drag = {"kind": "measure", "start": (sx, sy), "cur": (sx, sy)}
            self.update()
        elif tool in ("text", "vtext", "blocktext"):
            self._press_text(w, tool)
        elif tool == "arctext":
            self._press_arctext(w)
        elif tool in ("pathtext", "vpathtext"):
            self._press_pathtext(w, vertical=tool == "vpathtext")
        elif tool == "knife":
            sx, sy = self.snap_point(w.x(), w.y())
            self.drag = {"kind": "knife", "start": (sx, sy), "cur": (sx, sy)}
            self.update()
        elif tool == "eraser":
            self.drag = {"kind": "erase", "points": [(w.x(), w.y())]}
            self.update()

    def _press_text(self, w, mode="text"):
        """Edit an existing text object, otherwise place a new one."""
        mw = self.mw
        kern = self._kern_handle_at(w) if mode == "text" else None
        if kern is not None:
            sh, prev_index = kern
            self.drag = {"kind": "kern", "sid": sh["id"], "prev": prev_index,
                         "start_x": w.x(), "undo": False, "moved": False,
                         "start_kern": textpath.text_kerning(sh).get(prev_index, 0.0),
                         "orig": {sh["id"]: copy.deepcopy(sh)}}
            return
        hit = self.hit_shape(w)
        sh = mw.shape_by_id(hit) if hit is not None else None
        if sh is not None and sh.get("type") == "text":
            mw.set_selection([hit])
            mw.focus_text_edit()
            mw.show_status("Text selected — edit the wording, font, size or spacing in the Shape panel.")
            return
        # click places text; dragging a box creates block text of that width
        sx, sy = self.snap_point(w.x(), w.y())
        self.drag = {"kind": "text-box", "start": (sx, sy), "cur": (sx, sy), "mode": mode}
        self.update()

    def _place_text(self, w, block_width=0.0, vertical=False):
        mw = self.mw
        font_id = mw.current_font_id()
        if not font_id:
            mw.show_status("No fonts available. Add .ttf or .otf files to the fonts folder.")
            return
        text = "Text"
        style = mw.text_style()
        size = style["size"]
        baseline_x = w.x()
        baseline_y = w.y() + size * 0.78
        try:
            local = fonts.outline_text(
                text, font_id, size, style["tracking"], 1.2,
                width=style["width"], bold=style["bold"],
                italic=style["italic"], underline=style["underline"])
        except Exception as exc:  # noqa: BLE001
            mw.show_status(f"Could not outline text: {exc}")
            return
        subpaths = translate_subpaths(local, baseline_x, baseline_y)
        sh = model.make_text_shape(
            text, font_id, size, baseline_x, baseline_y, subpaths,
            tracking=style["tracking"], width=style["width"],
            bold=style["bold"], italic=style["italic"],
            underline=style["underline"])
        if block_width > 0:
            sh["block_width"] = float(block_width)
        if vertical:
            sh["vertical"] = True
        if block_width > 0 or vertical:
            mw._reoutline_text(sh)
        mw.push_undo()
        mw.doc["shapes"].append(sh)
        mw.set_selection([sh["id"]])
        mw.doc_changed()
        mw.focus_text_edit(select_all=True)
        mw.show_status("Text placed — type to replace it, then pick a font, size and tracking in the Shape panel.")

    # ------------------------------------------------------------------
    # path text
    # ------------------------------------------------------------------
    def _press_arctext(self, w):
        """Arc Text tool: slide existing path text, or place text round a new arc."""
        mw = self.mw
        hit = self.hit_shape(w)
        sh = mw.shape_by_id(hit) if hit is not None else None
        if sh is not None and sh.get("path_text"):
            mw.set_selection([sh["id"]])
            self._start_path_text_slide(sh, w)
            return
        sx, sy = self.snap_point(w.x(), w.y())
        if mw.make_arc_text((sx, sy)) is None:
            return
        mw.focus_text_edit(select_all=True)
        mw.show_status("Arc text placed — type to replace it. Set the Radius, Side and Flip in "
                       "the Shape panel; drag the ◆ handle to slide the text round the arc.")

    def _press_pathtext(self, w, vertical=False):
        """Path Text tool: slide existing path text, or put new text on a shape."""
        mw = self.mw
        hit = self.hit_shape(w)
        sh = mw.shape_by_id(hit) if hit is not None else None
        if sh is not None and sh.get("path_text"):
            mw.set_selection([sh["id"]])
            self._start_path_text_slide(sh, w)
            mw.show_status("Drag to slide the text along its path.")
            return
        if sh is None or sh.get("type") == "text":
            guide = self._outline_near(w)
            if guide is None:
                mw.show_status("Click on a shape or path to put text on it.")
                return
            sh = guide
        if textpath.PathMeasure.from_subpaths(sh.get("subpaths", [])) is None:
            mw.show_status("That shape has no outline to put text on.")
            return
        new = mw.make_path_text(sh, at=(w.x(), w.y()), vertical=vertical)
        if new is None:
            return
        mw.focus_text_edit(select_all=True)
        mw.show_status("Path text placed — type to replace it. Drag the ◆ handle to slide "
                       "it along the shape; Side, Flip and Distance are in the Shape panel.")

    def _outline_near(self, w):
        """Topmost non-text shape whose outline passes near ``w``."""
        tol = self._n(8)
        stroker = QPainterPathStroker()
        stroker.setWidth(tol * 2)
        for shape in reversed(self.mw.doc["shapes"]):
            if not shape.get("visible", True) or shape.get("locked") or \
                    shape.get("type") in ("text", "image"):
                continue
            path = subpaths_to_qpath(shape.get("subpaths", []))
            if not path.isEmpty() and stroker.createStroke(path).contains(w):
                return shape
        return None

    def _overlay_path_text(self):
        """The single selected path text shape, if handles should show for it."""
        if self.mw.tool not in ("select", "pathtext", "vpathtext", "arctext"):
            return None
        shapes = self.mw.selected_shapes()
        if len(shapes) != 1 or not shapes[0].get("path_text"):
            return None
        return shapes[0]

    def _path_text_handle_at(self, w):
        sh = self._overlay_path_text()
        if sh is None:
            return None
        ap = textpath.anchor_point(sh["path_text"])
        if ap is None:
            return None
        if math.hypot(w.x() - ap[0], w.y() - ap[1]) <= self._n(8):
            return sh
        return None

    def _start_path_text_slide(self, sh, w):
        pm = textpath.PathMeasure.from_subpaths(sh["path_text"].get("path"))
        if pm is None or pm.length < 1e-9:
            return
        start = float(sh["path_text"].get("start", 0.0))
        self.drag = {
            "kind": "path-text-slide", "sid": sh["id"], "pm": pm,
            "last_s": pm.project(w.x(), w.y()), "pos": start * pm.length,
            "orig": {sh["id"]: copy.deepcopy(sh)}, "undo": False, "moved": False,
        }
        self.update()

    def _drag_path_text(self, w):
        d = self.drag
        mw = self.mw
        sh = mw.shape_by_id(d["sid"])
        if sh is None or not sh.get("path_text"):
            return
        pm = d["pm"]
        L = pm.length
        s_now = pm.project(w.x(), w.y())
        delta = s_now - d["last_s"]
        if pm.closed:
            # take the short way round when crossing the path's seam
            if delta > L / 2.0:
                delta -= L
            elif delta < -L / 2.0:
                delta += L
        d["last_s"] = s_now
        if abs(delta) < 1e-9:
            return
        self._ensure_undo(d)
        d["moved"] = True
        d["pos"] += delta
        if not pm.closed:
            d["pos"] = max(0.0, min(L, d["pos"]))
        mw.slide_path_text(sh, d["pos"] / L)
        mw.on_live_change()
        mw.set_status_override(
            f"Path text position  {sh['path_text']['start'] * 100.0:.1f}%")

    def _paint_path_text_guides(self, p, accent):
        sh = self._overlay_path_text()
        if sh is None:
            return
        pt = sh["path_text"]
        gp = QPen(QColor(37, 99, 235, 150))
        gp.setCosmetic(True)
        gp.setWidthF(1.0)
        gp.setStyle(Qt.DashLine)
        p.setPen(gp)
        p.setBrush(Qt.NoBrush)
        p.drawPath(subpaths_to_qpath(pt.get("path", [])))

    def _paint_path_text_handle(self, p, accent):
        sh = self._overlay_path_text()
        if sh is None:
            return
        ap = textpath.anchor_point(sh["path_text"])
        if ap is None:
            return
        x, y, tx, ty = ap
        r = self._n(6.0)
        # diamond aligned with the path direction
        pts = [QPointF(x + tx * r, y + ty * r), QPointF(x - ty * r, y + tx * r),
               QPointF(x - tx * r, y - ty * r), QPointF(x + ty * r, y - tx * r)]
        hp = QPen(QColor("#ffffff"))
        hp.setCosmetic(True)
        hp.setWidthF(1.5)
        p.setPen(hp)
        p.setBrush(accent)
        p.drawPolygon(QPolygonF(pts))

    # ------------------------------------------------------------------
    # on-canvas kerning (Text tool)
    # ------------------------------------------------------------------
    def _kern_handles(self):
        """``[(x, y, prev_index), ...]`` handle points for the selected text."""
        if self.mw.tool != "text":
            return None, []
        shapes = self.mw.selected_shapes()
        if len(shapes) != 1 or not textpath.kerning_supported(shapes[0]):
            return None, []
        sh = shapes[0]
        below = float(sh.get("size", 10.0)) * 0.12 + self._n(6)
        out = []
        prev = None
        prev_y = None
        for g in textpath.glyph_positions(sh):
            if prev is not None and abs(g["y"] - prev_y) < 1e-9:
                out.append((g["x"], g["y"] + below, prev["index"]))
            prev, prev_y = g, g["y"]
        return sh, out

    def _kern_handle_at(self, w):
        sh, handles = self._kern_handles()
        tol = self._n(5)
        for x, y, prev_index in handles:
            if abs(w.x() - x) <= tol and abs(w.y() - y) <= tol:
                return sh, prev_index
        return None

    def _paint_kern_handles(self, p, accent):
        sh, handles = self._kern_handles()
        if not handles:
            return
        hs = self._n(3.0)
        pen = QPen(accent)
        pen.setCosmetic(True)
        pen.setWidthF(1.1)
        p.setPen(pen)
        kern = textpath.text_kerning(sh)
        for x, y, prev_index in handles:
            p.setBrush(accent if prev_index in kern else QColor("#ffffff"))
            p.drawRect(QRectF(x - hs, y - hs, 2 * hs, 2 * hs))

    def _drag_kern(self, w):
        d = self.drag
        mw = self.mw
        sh = mw.shape_by_id(d["sid"])
        if sh is None:
            return
        value = round(d["start_kern"] + (w.x() - d["start_x"]), 3)
        kern = dict(sh.get("kerning") or {})
        if abs(value - float(kern.get(str(d["prev"]), 0.0))) < 1e-9:
            return
        self._ensure_undo(d)
        d["moved"] = True
        if abs(value) < 1e-6:
            kern.pop(str(d["prev"]), None)
        else:
            kern[str(d["prev"])] = value
        if kern:
            sh["kerning"] = kern
        else:
            sh.pop("kerning", None)
        mw._reoutline_text(sh)
        mw.on_live_change()
        mw.set_status_override(f"Kerning {mw.units.label(value, 2)} before this character")

    def _shift_active(self, mods=Qt.NoModifier):
        """True while Shift is held, even if a move event omits the modifier."""
        if mods & Qt.ShiftModifier or self._shift_key_down:
            return True
        return bool(QApplication.keyboardModifiers() & Qt.ShiftModifier)

    def _press_select(self, w, mods):
        shift = self._shift_active(mods)
        mw = self.mw
        pt_hit = self._path_text_handle_at(w)
        if pt_hit is not None:
            self._start_path_text_slide(pt_hit, w)
            return
        corner_hit = self._corner_handle_at(w)
        if corner_hit is not None:
            idx, info = corner_hit
            sh = info["shape"]
            corners = info["corners"]
            cur = corners[idx]
            prev = corners[(idx - 1) % 4]
            nxt = corners[(idx + 1) % 4]
            v1 = (prev[0] - cur[0], prev[1] - cur[1])
            v2 = (nxt[0] - cur[0], nxt[1] - cur[1])
            l1 = math.hypot(*v1) or 1.0
            l2 = math.hypot(*v2) or 1.0
            bx, by = v1[0] / l1 + v2[0] / l2, v1[1] / l1 + v2[1] / l2
            bl = math.hypot(bx, by) or 1.0
            edge_lengths = [math.hypot(corners[(i + 1) % 4][0] - corners[i][0],
                                       corners[(i + 1) % 4][1] - corners[i][1])
                            for i in range(4)]
            self.drag = {
                "kind": "corner-radius", "sid": sh["id"], "corner": idx,
                "corners": corners, "start": (w.x(), w.y()),
                "bx": bx / bl, "by": by / bl,
                "start_radius": model.rect_corner_radius(sh.get("subpaths", [])),
                "max_r": min(edge_lengths) / 2.0,
                "orig_subpaths": copy.deepcopy(sh.get("subpaths", [])),
                "orig_radius": sh.get("corner_radius"),
                "undo": False, "moved": False,
            }
            return
        bb = self.selection_bbox()
        if bb is not None:
            handle = self.hit_handle(w, bb)
            if handle is not None:
                self.drag = {"kind": "scale" if handle != "rotate" else "rotate", "handle": handle,
                             "bbox": bb, "orig": self._snapshot_selected(), "undo": False,
                             "moved": False, "baked": False, "start": (w.x(), w.y()),
                             "start_angle": math.degrees(math.atan2(
                                 w.y() - (bb[1] + bb[3]) / 2.0, w.x() - (bb[0] + bb[2]) / 2.0))}
                return
        hit = self.hit_shape(w)
        if hit is not None:
            if shift:
                if hit in mw.selection:
                    drop = set(mw.group_members(hit))
                    mw.set_selection([i for i in mw.selection if i not in drop])
                else:
                    mw.set_selection(mw.selection + [hit])
            else:
                if hit not in mw.selection:
                    mw.set_selection([hit])
            mw.sel_nodes = set()
            if hit in mw.selection:
                self.drag = {"kind": "move", "orig": self._snapshot_selected(),
                             "start": (w.x(), w.y()), "undo": False, "moved": False,
                             "collapse": None if shift else hit, "shift": shift}
        else:
            guide = self._guide_at(w)
            if guide is not None:
                axis, index = guide
                self.drag = {"kind": "guide", "axis": axis, "index": index,
                             "orig": mw.doc["guides"][axis][index], "undo": False}
                return
            if not shift:
                mw.set_selection([])
            mw.sel_nodes = set()
            self.drag = {"kind": "rubber", "start": (w.x(), w.y()), "cur": (w.x(), w.y()),
                         "additive": shift}
        self.update()

    def _press_node(self, w, mods):
        shift = bool(mods & Qt.ShiftModifier)
        mw = self.mw
        z = self.z
        shapes = list(reversed(bitmaps.vector_only(mw.selected_shapes())))
        # 1. handles of selected nodes
        for (sid, si, ni) in list(mw.sel_nodes):
            sh = mw.shape_by_id(sid)
            if sh is None:
                continue
            try:
                nd = sh["subpaths"][si]["nodes"][ni]
            except (IndexError, KeyError):
                continue
            for which in ("out", "in"):
                hx, hy = (nd["ox"], nd["oy"]) if which == "out" else (nd["ix"], nd["iy"])
                if abs(hx - nd["x"]) < 1e-9 and abs(hy - nd["y"]) < 1e-9:
                    continue
                if abs(w.x() - hx) <= 6.0 / z and abs(w.y() - hy) <= 6.0 / z:
                    self.drag = {"kind": "node-handle", "sid": sid, "si": si, "ni": ni,
                                 "which": which, "undo": False, "moved": False,
                                 "orig": copy.deepcopy(sh["subpaths"])}
                    return
        # 2. anchors
        hit_node = None
        for sh in shapes:
            for si, sub in enumerate(sh["subpaths"]):
                for ni, nd in enumerate(sub["nodes"]):
                    if abs(w.x() - nd["x"]) <= 5.5 / z and abs(w.y() - nd["y"]) <= 5.5 / z:
                        hit_node = (sh["id"], si, ni)
                        break
                if hit_node:
                    break
            if hit_node:
                break
        if hit_node:
            if shift:
                if hit_node in mw.sel_nodes:
                    mw.sel_nodes.discard(hit_node)
                    self.update()
                    return
                mw.sel_nodes.add(hit_node)
            else:
                if hit_node not in mw.sel_nodes:
                    mw.sel_nodes = {hit_node}
            anchor = mw.shape_by_id(hit_node[0])["subpaths"][hit_node[1]]["nodes"][hit_node[2]]
            self.drag = {"kind": "node-move", "start": (w.x(), w.y()), "undo": False,
                         "anchor": (anchor["x"], anchor["y"]), "moved": False,
                         "orig": {sh["id"]: copy.deepcopy(sh) for sh in mw.selected_shapes()}}
            mw.refresh_node_buttons()
            self.update()
            return
        # 3. other shapes
        hit = self.hit_shape(w)
        if hit is not None:
            if hit not in mw.selection:
                mw.set_selection([hit])
            else:
                mw.sel_nodes = set()
                mw.refresh_node_buttons()
                self.update()
            return
        # 4. empty space: drag a box around points (Ctrl+drag: a slanted box)
        self.drag = {"kind": "point-rubber", "start": (w.x(), w.y()), "cur": (w.x(), w.y()),
                     "additive": shift, "incline": bool(mods & Qt.ControlModifier),
                     "edge": None}
        self.update()

    def _press_pen(self, w, mods):
        mw = self.mw
        z = self.z
        handle_hit = self._pen_handle_at(w)
        if handle_hit is None:
            w = QPointF(*self.snap_point(w.x(), w.y()))
        if handle_hit is not None:
            sh, si, ni, which = handle_hit
            self.drag = {"kind": "node-handle", "sid": sh["id"], "si": si, "ni": ni,
                         "which": which, "undo": False, "moved": False,
                         "orig": copy.deepcopy(sh["subpaths"])}
            return
        if self.pen is None:
            sh = model.make_shape(subpaths=[{"nodes": [node(w.x(), w.y())], "closed": False}],
                                  name="Curve", fill=None, stroke="#0f172a", stroke_width=0.3)
            mw.push_undo()
            mw.doc["shapes"].append(sh)
            mw.set_selection([sh["id"]])
            self.pen = {"sid": sh["id"], "si": 0}
            self.drag = {"kind": "pen-handle", "index": 0, "start": (w.x(), w.y()),
                         "moved": False, "independent": getattr(mw, "handle_mode", "default") == "independent"}
            mw.on_live_change()
            mw.show_status("Pen: click to add corner nodes, click-drag for smooth nodes, click the first node to close, Enter to finish.")
            return
        sh = mw.shape_by_id(self.pen["sid"])
        if sh is None:
            self.pen = None
            return
        sub = sh["subpaths"][self.pen["si"]]
        nodes = sub["nodes"]
        first = nodes[0]
        if len(nodes) >= 2 and abs(w.x() - first["x"]) <= 8.0 / z and abs(w.y() - first["y"]) <= 8.0 / z:
            mw.push_undo()
            sub["closed"] = True
            self.pen = None
            self.drag = None
            mw.doc_changed()
            mw.show_status("Path closed.")
            return
        mw.push_undo()
        nodes.append(node(w.x(), w.y()))
        self.drag = {"kind": "pen-handle", "index": len(nodes) - 1, "start": (w.x(), w.y()),
                     "moved": False, "independent": getattr(mw, "handle_mode", "default") == "independent"}
        mw.on_live_change()

    def finish_pen(self, cancel=False):
        if self.pen is None:
            self.drag = None
            return
        mw = self.mw
        sh = mw.shape_by_id(self.pen["sid"])
        self.pen = None
        self.drag = None
        if sh is not None:
            ok = any(len(sub["nodes"]) >= 2 for sub in sh["subpaths"])
            if not ok:
                mw.doc["shapes"] = [s for s in mw.doc["shapes"] if s["id"] != sh["id"]]
                mw.selection = [i for i in mw.selection if i != sh["id"]]
                if mw.undo_stack:
                    mw.undo_stack.pop()
            else:
                mw.set_selection([sh["id"]])
        mw.sel_nodes = set()
        mw.doc_changed()
        self.update()

    def mouseMoveEvent(self, event):
        pos = event.position()
        w = self.screen_to_world(pos)
        self.mw.on_cursor_moved(w.x(), w.y())
        d = self.drag
        if d is None:
            self._update_hover_cursor(w)
            return
        kind = d["kind"]
        mods = event.modifiers()
        if kind == "pan":
            dx = pos.x() - d["start"].x()
            dy = pos.y() - d["start"].y()
            self.mw.pan_x = d["pan"][0] + dx
            self.mw.pan_y = d["pan"][1] + dy
            self.mw.canvas_view_changed()
        elif kind == "rubber":
            d["cur"] = (w.x(), w.y())
            self.update()
        elif kind == "create":
            d["cur"] = self.snap_point(w.x(), w.y())
            self.update()
        elif kind == "text-box":
            d["cur"] = self.snap_point(w.x(), w.y())
            self.update()
        elif kind in ("knife", "measure"):
            cur = self._snap45(d["start"], (w.x(), w.y()), self._shift_active(mods))
            if not self._shift_active(mods):
                cur = self.snap_point(*cur)
            d["cur"] = cur
            if kind == "measure":
                self.measurement = (d["start"], cur)
                self.mw.set_status_override(self.measure_text(d["start"], cur))
            self.update()
        elif kind == "guide":
            self._drag_guide(w, pos)
        elif kind == "make-arc":
            self._drag_make_arc(w, self._shift_active(mods))
        elif kind == "trace-box":
            x0, y0 = d["start"]
            x1, y1 = w.x(), w.y()
            if self._shift_active(mods):  # square box
                side = max(abs(x1 - x0), abs(y1 - y0))
                x1 = x0 + math.copysign(side, x1 - x0 or 1)
                y1 = y0 + math.copysign(side, y1 - y0 or 1)
            d["cur"] = (x1, y1)
            self.update()
        elif kind == "point-rubber":
            if d["incline"] and d["edge"] is None and not (mods & Qt.ControlModifier):
                d["edge"] = d["cur"]  # Ctrl released: the first edge is fixed
            d["cur"] = (w.x(), w.y())
            self.update()
        elif kind == "kern":
            self._drag_kern(w)
        elif kind == "erase":
            last = d["points"][-1]
            if math.hypot(w.x() - last[0], w.y() - last[1]) >= self._n(2):
                d["points"].append((w.x(), w.y()))
                self.update()
        elif kind == "move":
            self._move_selected(w)
        elif kind == "scale":
            self._scale_selected(w, self._shift_active(mods))
        elif kind == "rotate":
            self._rotate_selected(w, self._shift_active(mods))
        elif kind == "corner-radius":
            self._drag_corner_radius(w)
        elif kind == "path-text-slide":
            self._drag_path_text(w)
        elif kind == "node-move":
            self._move_nodes(w)
        elif kind == "node-handle":
            self._drag_handle(w, bool(mods & Qt.AltModifier))
        elif kind == "pen-handle":
            self._drag_pen_handle(w)

    def _ensure_undo(self, d):
        if not d.get("undo"):
            self.mw.push_undo()
            d["undo"] = True

    def _move_selected(self, w):
        d = self.drag
        mw = self.mw
        dx = w.x() - d["start"][0]
        dy = w.y() - d["start"][1]
        if abs(dx) < 1e-9 and abs(dy) < 1e-9 and not d["moved"]:
            return
        if mw.snap_on:
            if "bbox0" not in d:
                boxes = [b for b in (subpaths_bbox(o.get("subpaths", []))
                                     for o in d["orig"].values()) if b]
                d["bbox0"] = ((min(b[0] for b in boxes), min(b[1] for b in boxes),
                               max(b[2] for b in boxes), max(b[3] for b in boxes))
                              if boxes else None)
            bb = d["bbox0"]
            if bb is not None:
                dx += self._snap_correction((bb[0] + dx, (bb[0] + bb[2]) / 2 + dx, bb[2] + dx), "x")
                dy += self._snap_correction((bb[1] + dy, (bb[1] + bb[3]) / 2 + dy, bb[3] + dy), "y")
        self._ensure_undo(d)
        d["moved"] = True
        for sid, orig in d["orig"].items():
            sh = mw.shape_by_id(sid)
            if sh is None:
                continue
            new = copy.deepcopy(orig)
            model.translate_shape(new, dx, dy)
            sh["subpaths"] = new["subpaths"]
            if sh.get("type") == "text":
                sh["x"] = new["x"]
                sh["y"] = new["y"]
                if "path_text" in new:
                    sh["path_text"] = new["path_text"]
        mw.on_live_change()

    def _scale_selected(self, w, shift):
        d = self.drag
        mw = self.mw
        x0, y0, x1, y1 = d["bbox"]
        old_w, old_h = x1 - x0, y1 - y0
        if old_w < 1e-9 or old_h < 1e-9:
            return
        h = d["handle"]
        wx, wy = w.x(), w.y()
        left, right, top, bottom = x0, x1, y0, y1
        if "w" in h:
            left = min(wx, x1 - 0.2)
        if "e" in h:
            right = max(wx, x0 + 0.2)
        if "n" in h:
            top = min(wy, y1 - 0.2)
        if "s" in h:
            bottom = max(wy, y0 + 0.2)
        sx = (right - left) / old_w
        sy = (bottom - top) / old_h
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        ax = x0 if "e" in h else (x1 if "w" in h else cx)
        ay = y0 if "s" in h else (y1 if "n" in h else cy)
        if shift or mw.proportional_chk.isChecked():
            corner = len(h) == 2
            if corner:
                s = max(sx, sy)
                sx = sy = s
                if "e" in h:
                    ax = x0
                if "w" in h:
                    ax = x1
                if "s" in h:
                    ay = y0
                if "n" in h:
                    ay = y1
            elif h in ("e", "w"):
                s = sx
                sy = s
                ax = x0 if h == "e" else x1
                ay = cy
            else:
                s = sy
                sx = s
                ax = cx
                ay = y0 if h == "s" else y1
        if abs(sx - d.get("last_sx", 1.0)) < 1e-12 and abs(sy - d.get("last_sy", 1.0)) < 1e-12 and abs(ax - d.get("last_ax", ax)) < 1e-12 and abs(ay - d.get("last_ay", ay)) < 1e-12 and d.get("baked"):
            return
        if not d["moved"]:
            self.mw.push_undo()
            d["undo"] = True
            d["moved"] = True
        if not d["baked"]:
            mw.bake_text_in_selection()
            d["orig"] = self._snapshot_selected()
            d["baked"] = True
        d["last_sx"], d["last_sy"], d["last_ax"], d["last_ay"] = sx, sy, ax, ay
        for sid, orig in d["orig"].items():
            sh = mw.shape_by_id(sid)
            if sh is None:
                continue
            sh["subpaths"] = model.scale_subpaths(orig["subpaths"], sx, sy, ax, ay)
        mw.on_live_change()
        mw.set_status_override(
            f"Size  {mw.units.label(old_w * sx, 1)} × {mw.units.label(old_h * sy, 1)}")

    def _rotate_selected(self, w, shift):
        d = self.drag
        mw = self.mw
        cx, cy = (d["bbox"][0] + d["bbox"][2]) / 2.0, (d["bbox"][1] + d["bbox"][3]) / 2.0
        ang = math.degrees(math.atan2(w.y() - cy, w.x() - cx))
        delta = ang - d["start_angle"]
        while delta > 180:
            delta -= 360
        while delta < -180:
            delta += 360
        if shift:
            delta = round(delta / 15.0) * 15.0
        if abs(delta) < 0.01 and not d["moved"]:
            return
        if not d["moved"]:
            self.mw.push_undo()
            d["undo"] = True
            d["moved"] = True
        if not d["baked"]:
            mw.bake_text_in_selection()
            d["orig"] = self._snapshot_selected()
            d["baked"] = True
        d["angle"] = delta
        for sid, orig in d["orig"].items():
            sh = mw.shape_by_id(sid)
            if sh is None:
                continue
            sh["subpaths"] = model.rotate_subpaths(orig["subpaths"], delta, cx, cy)
        mw.on_live_change()
        mw.set_status_override(f"Rotate  {delta:.1f}°")

    def _drag_corner_radius(self, w):
        d = self.drag
        mw = self.mw
        sh = mw.shape_by_id(d["sid"])
        if sh is None:
            return
        dx = w.x() - d["start"][0]
        dy = w.y() - d["start"][1]
        delta = dx * d["bx"] + dy * d["by"]
        new_r = max(0.0, min(d["start_radius"] + delta, d["max_r"]))
        if abs(new_r - d.get("last_r", d["start_radius"])) < 1e-9:
            return
        self._ensure_undo(d)
        d["moved"] = True
        d["last_r"] = new_r
        sh["subpaths"] = model.rounded_rect_from_corners(d["corners"], new_r)
        sh["corner_radius"] = new_r
        mw.on_live_change()
        mw.set_status_override(
            f"Corner radius  {mw.units.label(new_r, 1)}")

    def _move_nodes(self, w):
        d = self.drag
        mw = self.mw
        dx = w.x() - d["start"][0]
        dy = w.y() - d["start"][1]
        if mw.snap_on and d.get("anchor"):
            ax, ay = d["anchor"]
            sx, sy = self.snap_point(ax + dx, ay + dy, exclude_nodes=mw.sel_nodes)
            dx, dy = sx - ax, sy - ay
        if abs(dx) < 1e-9 and abs(dy) < 1e-9 and not d["moved"]:
            return
        self._ensure_undo(d)
        d["moved"] = True
        for sid, orig_shape in d["orig"].items():
            sh = mw.shape_by_id(sid)
            if sh is None:
                continue
            for si, sub in enumerate(orig_shape["subpaths"]):
                if si >= len(sh["subpaths"]):
                    continue
                cur_nodes = sh["subpaths"][si]["nodes"]
                for ni, nd in enumerate(sub["nodes"]):
                    if ni >= len(cur_nodes):
                        continue
                    cur = cur_nodes[ni]
                    cur.update(nd)
                    if (sid, si, ni) in mw.sel_nodes:
                        cur["x"] += dx
                        cur["y"] += dy
                        cur["ix"] += dx
                        cur["iy"] += dy
                        cur["ox"] += dx
                        cur["oy"] += dy
        mw.on_live_change()

    def _drag_handle(self, w, alt):
        d = self.drag
        mw = self.mw
        sh = mw.shape_by_id(d["sid"])
        if sh is None:
            return
        nd = sh["subpaths"][d["si"]]["nodes"][d["ni"]]
        hx, hy = (nd["ox"], nd["oy"]) if d["which"] == "out" else (nd["ix"], nd["iy"])
        if abs(w.x() - hx) < 1e-9 and abs(w.y() - hy) < 1e-9 and not d["moved"]:
            return
        independent = bool(alt) or getattr(mw, "handle_mode", "default") == "independent"
        self._ensure_undo(d)
        d["moved"] = True
        this, other = (("ox", "oy"), ("ix", "iy")) if d["which"] == "out" else \
            (("ix", "iy"), ("ox", "oy"))
        nd[this[0]], nd[this[1]] = w.x(), w.y()
        if nd.get("s") and not independent:
            vx, vy = w.x() - nd["x"], w.y() - nd["y"]
            if nd.get("sym", True):
                # symmetric point: the other handle mirrors this one exactly
                nd[other[0]], nd[other[1]] = nd["x"] - vx, nd["y"] - vy
            else:
                # smooth point: the other handle stays in line, keeping its length
                vl = math.hypot(vx, vy)
                ol = math.hypot(nd[other[0]] - nd["x"], nd[other[1]] - nd["y"])
                if vl > 1e-9:
                    nd[other[0]] = nd["x"] - vx / vl * ol
                    nd[other[1]] = nd["y"] - vy / vl * ol
        else:
            nd["s"] = False if independent else nd.get("s", False)
        mw.on_live_change()

    def _drag_pen_handle(self, w):
        d = self.drag
        mw = self.mw
        if self.pen is None:
            return
        sh = mw.shape_by_id(self.pen["sid"])
        if sh is None:
            return
        sub = sh["subpaths"][self.pen["si"]]
        if d["index"] >= len(sub["nodes"]):
            return
        dx = w.x() - d["start"][0]
        dy = w.y() - d["start"][1]
        nd = sub["nodes"][d["index"]]
        if math.hypot(dx, dy) < self._n(1.5):
            return
        d["moved"] = True
        nd["ox"], nd["oy"] = w.x(), w.y()
        independent = getattr(mw, "handle_mode", "default") == "independent"
        if not independent:
            nd["ix"], nd["iy"] = nd["x"] - dx, nd["y"] - dy
        nd["s"] = True
        mw.on_live_change()

    def mouseReleaseEvent(self, event):
        d = self.drag
        if d is None:
            return
        kind = d["kind"]
        mw = self.mw
        if kind == "pan":
            self.drag = None
            self._update_hover_cursor(self.screen_to_world(event.position()))
            return
        if kind == "rubber":
            self.drag = None
            x0, y0 = d["start"]
            x1, y1 = d["cur"]
            if abs(x1 - x0) * self.z >= 3 and abs(y1 - y0) * self.z >= 3:
                rect = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
                picked = []
                for sh in mw.doc["shapes"]:
                    if not sh.get("visible", True) or sh.get("locked"):
                        continue
                    bb = subpaths_bbox(sh.get("subpaths", []))
                    if bb and not (bb[2] < rect[0] or bb[0] > rect[2] or bb[3] < rect[1] or bb[1] > rect[3]):
                        picked.append(sh["id"])
                if d.get("additive"):
                    merged = list(mw.selection)
                    for sid in picked:
                        if sid not in merged:
                            merged.append(sid)
                    mw.set_selection(merged)
                else:
                    mw.set_selection(picked)
            self.update()
            return
        if kind == "create":
            self.drag = None
            self._finish_create(d, bool(event.modifiers() & Qt.ShiftModifier))
            return
        if kind == "text-box":
            self.drag = None
            (x0, y0), (x1, y1) = d["start"], d["cur"]
            mode = d.get("mode", "text")
            dragged = abs(x1 - x0) * self.z >= 8
            if mode == "vtext":
                self._place_text(QPointF(x0, y0), vertical=True)
            elif mode == "blocktext" or dragged:
                width = abs(x1 - x0) if dragged else 100.0
                left = min(x0, x1) if dragged else x0
                top = min(y0, y1) if dragged else y0
                self._place_text(QPointF(left, top), block_width=width)
            else:
                self._place_text(QPointF(x0, y0))
            self.update()
            return
        if kind == "point-rubber":
            self.drag = None
            self._finish_point_rubber(d)
            return
        if kind == "make-arc":
            self.drag = None
            mw.set_status_override(None)
            if d.get("moved"):
                mw.doc_changed()
            return
        if kind == "trace-box":
            self.drag = None
            self._finish_trace_box(d)
            self.update()
            return
        if kind == "measure":
            self.drag = None
            self.measurement = (d["start"], d["cur"])
            self.mw.set_status_override(None)
            self.mw.show_status(self.measure_text(d["start"], d["cur"]))
            self.update()
            return
        if kind == "guide":
            self.drag = None
            pos = event.position()
            if pos.x() < 0 or pos.y() < 0 or pos.x() > self.width() or pos.y() > self.height():
                # dropped back onto a ruler / off the canvas: remove it
                guides = mw.doc.get("guides", {}).get(d["axis"], [])
                if d["index"] < len(guides):
                    guides.pop(d["index"])
                mw.show_status("Guide removed.")
            mw.doc_changed()
            return
        if kind == "knife":
            self.drag = None
            if math.hypot(d["cur"][0] - d["start"][0], d["cur"][1] - d["start"][1]) > self._n(3):
                mw.knife_cut(d["start"], d["cur"])
            self.update()
            return
        if kind == "erase":
            self.drag = None
            w = self.screen_to_world(event.position())
            pts = d["points"]
            if math.hypot(w.x() - pts[-1][0], w.y() - pts[-1][1]) > 1e-9:
                pts.append((w.x(), w.y()))
            mw.erase_stroke(pts)
            self.update()
            return
        if kind == "move":
            self.drag = None
            if d["moved"]:
                mw.doc_changed()
            elif d.get("collapse") is not None:
                mw.set_selection([d["collapse"]])
            self.update()
            return
        if kind in ("scale", "rotate", "corner-radius", "path-text-slide", "kern"):
            self.drag = None
            mw.set_status_override(None)
            if d["moved"]:
                mw.doc_changed()
            else:
                self.update()
            return
        if kind in ("node-move", "node-handle"):
            self.drag = None
            if d.get("moved"):
                mw.doc_changed()
            self.update()
            return
        if kind == "pen-handle":
            self.drag = None
            mw.on_live_change()
            return
        self.drag = None
        self.update()

    def _finish_create(self, d, shift):
        mw = self.mw
        tool = d["tool"]
        x0, y0 = d["start"]
        x1, y1 = d["cur"]
        dx, dy = x1 - x0, y1 - y0
        shape = None
        if tool == "line":
            if shift:
                ang = math.atan2(dy, dx)
                step = math.pi / 4.0
                ang = round(ang / step) * step
                length = math.hypot(dx, dy)
                x1 = x0 + math.cos(ang) * length
                y1 = y0 + math.sin(ang) * length
            if math.hypot(x1 - x0, y1 - y0) >= 0.5:
                shape = model.make_shape(subpaths=line_subpaths(x0, y0, x1, y1), name="Line",
                                         fill=None, stroke="#0f172a", stroke_width=0.3)
        elif tool == "rect":
            if shift:
                side = max(abs(dx), abs(dy))
                x1 = x0 + math.copysign(side, dx if dx != 0 else 1)
                y1 = y0 + math.copysign(side, dy if dy != 0 else 1)
            w, h = abs(x1 - x0), abs(y1 - y0)
            if w >= 0.5 and h >= 0.5:
                radius = min(max(0.0, mw.rect_default_radius()), min(w, h) / 2.0)
                shape = model.make_shape(subpaths=rect_subpaths(min(x0, x1), min(y0, y1), w, h, radius),
                                         name="Rectangle", fill=model.DEFAULT_FILL,
                                         stroke=model.DEFAULT_STROKE, stroke_width=model.DEFAULT_STROKE_WIDTH,
                                         corner_radius=radius)
        elif tool == "ellipse":
            rx, ry = abs(dx) / 2.0, abs(dy) / 2.0
            if shift:
                r = max(rx, ry)
                rx = ry = r
            if rx >= 0.3 and ry >= 0.3:
                cx = x0 + dx / 2.0
                cy = y0 + dy / 2.0
                shape = model.make_shape(subpaths=ellipse_subpaths(cx, cy, rx, ry), name="Ellipse",
                                         fill=model.DEFAULT_FILL, stroke=model.DEFAULT_STROKE,
                                         stroke_width=model.DEFAULT_STROKE_WIDTH)
        elif tool == "arrow":
            if abs(dx) >= 0.5 and abs(dy) >= 0.5:
                shape = model.make_shape(subpaths=model.arrow_subpaths(x0, y0, x1, y1),
                                         name="Arrow", fill=model.DEFAULT_FILL,
                                         stroke=model.DEFAULT_STROKE,
                                         stroke_width=model.DEFAULT_STROKE_WIDTH,
                                         shape_kind="arrow")
        elif tool in ("polygon", "star"):
            if shift:
                side = max(abs(dx), abs(dy))
                x1 = x0 + math.copysign(side, dx if dx != 0 else 1)
                y1 = y0 + math.copysign(side, dy if dy != 0 else 1)
            w, h = abs(x1 - x0), abs(y1 - y0)
            radius = min(w, h) / 2.0
            if radius >= 0.3:
                cx, cy = x0 + (x1 - x0) / 2.0, y0 + (y1 - y0) / 2.0
                if tool == "polygon":
                    sides = mw.polygon_default_sides()
                    shape = model.make_shape(
                        subpaths=model.polygon_subpaths(cx, cy, radius, sides),
                        name="Polygon", fill=model.DEFAULT_FILL,
                        stroke=model.DEFAULT_STROKE,
                        stroke_width=model.DEFAULT_STROKE_WIDTH,
                        shape_kind="polygon", sides=sides)
                else:
                    points = mw.star_default_points()
                    ratio = mw.star_default_inner_ratio()
                    shape = model.make_shape(
                        subpaths=model.star_subpaths(cx, cy, radius, points,
                                                     inner_ratio=ratio),
                        name="Star", fill=model.DEFAULT_FILL,
                        stroke=model.DEFAULT_STROKE,
                        stroke_width=model.DEFAULT_STROKE_WIDTH,
                        shape_kind="star", points=points, inner_ratio=ratio)
        if shape is not None:
            mw.push_undo()
            mw.doc["shapes"].append(shape)
            mw.set_selection([shape["id"]])
            mw.doc_changed()
            mw.show_status(f"Created {shape['name']} — draw another, or press V to select.")
        self.update()

    def mouseDoubleClickEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        w = self.screen_to_world(pos)
        tool = self.mw.tool
        if tool == "select":
            hit = self.hit_shape(w)
            if hit is not None:
                self.mw.set_selection([hit])
                sh = self.mw.shape_by_id(hit)
                if sh and sh.get("type") == "text":
                    self.mw.focus_text_edit()
                else:
                    self.mw.set_tool("node")
        elif tool == "node":
            self._node_double_click(w)
        elif tool == "pen":
            self.finish_pen()

    def _nearest_segment(self, w, shapes):
        """``(distance, sid, si, seg, t)`` of the closest segment to ``w``."""
        best = None
        for sh in shapes:
            for si, sub in enumerate(sh["subpaths"]):
                nodes = sub["nodes"]
                n = len(nodes)
                last = n if sub.get("closed") else n - 1
                for seg in range(last):
                    a = nodes[seg]
                    b = nodes[(seg + 1) % n]
                    p0 = (a["x"], a["y"])
                    p1 = (a["ox"], a["oy"])
                    p2 = (b["ix"], b["iy"])
                    p3 = (b["x"], b["y"])
                    steps = 20
                    samples = [p0]
                    for k in range(1, steps + 1):
                        t = k / steps
                        mt = 1 - t
                        samples.append((
                            mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t ** 3 * p3[0],
                            mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t ** 3 * p3[1]))
                    for k in range(steps):
                        ax, ay = samples[k]
                        bx, by = samples[k + 1]
                        vx, vy = bx - ax, by - ay
                        L2 = vx * vx + vy * vy
                        if L2 < 1e-12:
                            continue
                        t = max(0.0, min(1.0, ((w.x() - ax) * vx + (w.y() - ay) * vy) / L2))
                        px, py = ax + vx * t, ay + vy * t
                        dist = math.hypot(w.x() - px, w.y() - py)
                        if best is None or dist < best[0]:
                            best = (dist, sh["id"], si, seg, (k + t) / steps)
        return best

    def _node_at(self, w, shapes):
        """``(sid, si, ni)`` of a point under ``w`` (topmost shape first)."""
        tol = self._n(5.5)
        for sh in shapes:
            for si, sub in enumerate(sh["subpaths"]):
                for ni, nd in enumerate(sub["nodes"]):
                    if abs(w.x() - nd["x"]) <= tol and abs(w.y() - nd["y"]) <= tol:
                        return sh["id"], si, ni
        return None

    def _path_tool_targets(self, w):
        """Shapes the point tools act on: the selection, else the shape clicked."""
        mw = self.mw
        shapes = [s for s in reversed(bitmaps.vector_only(mw.selected_shapes()))
                  if not s.get("locked")]
        if shapes:
            return shapes
        hit = self.hit_shape(w)
        sh = mw.shape_by_id(hit) if hit is not None else None
        if sh is None:
            guide = self._outline_near(w)
            sh = guide
        if sh is None:
            return []
        mw.set_selection([sh["id"]])
        return [s for s in reversed(bitmaps.vector_only(mw.selected_shapes()))
                if not s.get("locked")]

    @staticmethod
    def _point_rubber_polygon(d):
        """Corners of the selection box (axis-aligned, or slanted with Ctrl)."""
        (x0, y0), (x1, y1) = d["start"], d["cur"]
        if not d.get("incline"):
            return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        ex, ey = d["edge"] if d.get("edge") is not None else d["cur"]
        if d.get("edge") is None:  # still drawing the first edge
            return [(x0, y0), (ex, ey), (ex, ey), (x0, y0)]
        ux, uy = ex - x0, ey - y0
        length = math.hypot(ux, uy) or 1.0
        nx, ny = -uy / length, ux / length
        width = (x1 - ex) * nx + (y1 - ey) * ny
        return [(x0, y0), (ex, ey), (ex + nx * width, ey + ny * width),
                (x0 + nx * width, y0 + ny * width)]

    def _finish_point_rubber(self, d):
        mw = self.mw
        poly = self._point_rubber_polygon(d)
        xs = [q[0] for q in poly]
        ys = [q[1] for q in poly]
        tiny = (max(xs) - min(xs)) * self.z < 3 and (max(ys) - min(ys)) * self.z < 3
        if tiny:  # a plain click in empty space clears the selection
            if not d.get("additive"):
                mw.set_selection([])
                mw.sel_nodes = set()
                mw.refresh_node_buttons()
            self.update()
            return
        ring = poly + [poly[0]]
        shapes = mw.selected_shapes() or [s for s in mw.doc["shapes"]
                                           if s.get("visible", True) and not s.get("locked")]
        found = set()
        for sh in shapes:
            for si, sub in enumerate(sh.get("subpaths", [])):
                for ni, nd in enumerate(sub.get("nodes", [])):
                    if geometry.point_in_ring(nd["x"], nd["y"], ring):
                        found.add((sh["id"], si, ni))
        picked = found | (mw.sel_nodes if d.get("additive") else set())
        ids = list(dict.fromkeys(list(mw.selection) + [k[0] for k in sorted(found)]))
        mw.set_selection(ids)
        mw.sel_nodes = {k for k in picked if k[0] in set(mw.selection)}
        mw.refresh_node_buttons()
        mw._sync_shape_panel()
        mw.show_status(f"{len(mw.sel_nodes)} point(s) selected.")
        self.update()

    def step_selected_points(self, step):
        """Tab / Shift+Tab: move the point selection along its path."""
        mw = self.mw
        out = set()
        for sid, si, ni in mw.sel_nodes:
            sh = mw.shape_by_id(sid)
            if sh is None or si >= len(sh["subpaths"]):
                continue
            n = len(sh["subpaths"][si]["nodes"])
            if n:
                out.add((sid, si, (ni + step) % n))
        if not out:
            return False
        mw.sel_nodes = out
        mw.refresh_node_buttons()
        if len(out) == 1:
            sid, si, ni = next(iter(out))
            n = len(mw.shape_by_id(sid)["subpaths"][si]["nodes"])
            mw.show_status(f"Point {ni + 1} of {n}.")
        self.update()
        return True

    def event(self, ev):
        # Tab / Shift+Tab step through points instead of moving keyboard focus
        if ev.type() == QEvent.KeyPress and ev.key() in (Qt.Key_Tab, Qt.Key_Backtab) \
                and self.mw.tool in POINT_TOOLS and self.mw.can_swap_span_side():
            self.mw.swap_span_side()  # Tab after a curve / arc: use the other side
            return True
        if ev.type() == QEvent.KeyPress and ev.key() in (Qt.Key_Tab, Qt.Key_Backtab) \
                and self.mw.tool in POINT_TOOLS \
                and self.mw.sel_nodes:
            back = ev.key() == Qt.Key_Backtab or bool(ev.modifiers() & Qt.ShiftModifier)
            self.step_selected_points(-1 if back else 1)
            return True
        return super().event(ev)

    def _finish_trace_box(self, d):
        """Click = trace one object, Ctrl+click = trace everything, drag = trace a box."""
        mw = self.mw
        (x0, y0), (x1, y1) = d["start"], d["cur"]
        dragged = max(abs(x1 - x0), abs(y1 - y0)) * self.z >= 4
        if dragged:
            sh = mw.image_at(x0, y0) or mw.image_in_box(x0, y0, x1, y1)
            region = ("rect", min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        else:
            sh = mw.image_at(x0, y0)
            region = ("all",) if d.get("ctrl") else ("point", x0, y0)
        if sh is None:
            mw.show_status("Click on a bitmap (place one with Trace Image or Import), or drag "
                           "a box over it.")
            return
        mw.run_trace(sh, region)

    def _press_make_arc(self, w):
        """Make Arc: grab a segment; dragging sideways bends it into an arc."""
        mw = self.mw
        shapes = self._path_tool_targets(w)
        best = self._nearest_segment(w, shapes) if shapes else None
        if best is None or best[0] > self._n(8):
            mw.show_status("Drag on a segment of a path to bend it into an arc.")
            return
        _, sid, si, seg, _t = best
        sh = mw.shape_by_id(sid)
        nodes = sh["subpaths"][si]["nodes"]
        a, b = nodes[seg], nodes[(seg + 1) % len(nodes)]
        self.drag = {"kind": "make-arc", "sid": sid, "si": si, "seg": seg,
                     "p0": (a["x"], a["y"]), "p3": (b["x"], b["y"]),
                     "orig": copy.deepcopy(sh["subpaths"]), "undo": False, "moved": False}

    def _drag_make_arc(self, w, shift):
        d = self.drag
        mw = self.mw
        sh = mw.shape_by_id(d["sid"])
        if sh is None:
            return
        (x0, y0), (x3, y3) = d["p0"], d["p3"]
        chord = math.hypot(x3 - x0, y3 - y0)
        if chord < 1e-9:
            return
        nx, ny = (y3 - y0) / chord, -(x3 - x0) / chord  # left of travel on screen
        mx, my = (x0 + x3) / 2.0, (y0 + y3) / 2.0
        sag = (w.x() - mx) * nx + (w.y() - my) * ny
        if shift:
            sag = math.copysign(chord / 2.0, sag if abs(sag) > 1e-9 else 1.0)
        self._ensure_undo(d)
        d["moved"] = True
        mw._prepare_path(sh)
        subs = copy.deepcopy(d["orig"])
        pathedit.make_arc_segment(subs[d["si"]], d["seg"], sag)
        sh["subpaths"] = subs
        mw.on_live_change()
        kind = "half circle" if abs(abs(sag) - chord / 2.0) < 1e-6 else "arc"
        mw.set_status_override(f"Make Arc: {kind}, bulge {mw.units.label(abs(sag), 2)}")

    def _press_point_tool(self, w, tool):
        """Add Point / Delete Point / Scissors / Change Start Point clicks."""
        mw = self.mw
        shapes = self._path_tool_targets(w)
        if not shapes:
            mw.show_status("Click on a shape or path.")
            return
        hit = self._node_at(w, shapes)
        if tool == "delpoint":
            if hit is None:
                mw.show_status("Click right on a point to delete it.")
            else:
                mw.path_delete_point(*hit)
            return
        if tool == "startpoint":
            if hit is None:
                mw.show_status("Click right on a point to start the path there.")
            else:
                mw.path_set_start(*hit)
            return
        if tool == "scissors" and hit is not None:
            mw.path_cut_at(*hit)
            return
        best = self._nearest_segment(w, shapes)
        if best is None or best[0] > self._n(8):
            mw.show_status("Click on the path itself.")
            return
        _, sid, si, seg, t = best
        if tool == "addpoint":
            mw.path_add_point(sid, si, seg, t)
        elif tool == "scissors":
            sh = mw.shape_by_id(sid)
            mw.push_undo()
            mw._prepare_path(sh)
            new_ni = self._split_segment(sh["subpaths"][si], seg, t)
            mw.undo_stack.pop()  # one undo step covers the split and the cut
            mw.path_cut_at(sid, si, new_ni)

    def _node_double_click(self, w):
        mw = self.mw
        z = self.z
        shapes = list(reversed(bitmaps.vector_only(mw.selected_shapes())))
        # node hit -> toggle smooth / corner
        for sh in shapes:
            for si, sub in enumerate(sh["subpaths"]):
                for ni, nd in enumerate(sub["nodes"]):
                    if abs(w.x() - nd["x"]) <= 5.5 / z and abs(w.y() - nd["y"]) <= 5.5 / z:
                        mw.push_undo()
                        if nd.get("s"):
                            nd["s"] = False
                            mw._sync_handle_mode_buttons("independent")
                        else:
                            self._auto_smooth_node(sub, ni)
                            mw._sync_handle_mode_buttons("default")
                        mw.doc_changed()
                        return
        # segment hit -> insert node
        best = self._nearest_segment(w, shapes)
        if best is not None and best[0] <= 8.0 / z:
            _, sid, si, seg, t = best
            sh = mw.shape_by_id(sid)
            sub = sh["subpaths"][si]
            mw.push_undo()
            new_ni = self._split_segment(sub, seg, t)
            mw.sel_nodes = {(sid, si, new_ni)}
            mw.refresh_node_buttons()
            mw.doc_changed()
            mw.show_status("Node added.")

    @staticmethod
    def _auto_smooth_node(sub, ni):
        nodes = sub["nodes"]
        n = len(nodes)
        nd = nodes[ni]
        closed = sub.get("closed")
        prev_i = ni - 1 if (ni > 0 or closed) else None
        next_i = ni + 1 if (ni < n - 1 or closed) else None
        if prev_i is None or next_i is None:
            nd["s"] = False
            nd["ix"], nd["iy"] = nd["x"], nd["y"]
            nd["ox"], nd["oy"] = nd["x"], nd["y"]
            return
        if prev_i < 0:
            prev_i += n
        if next_i >= n:
            next_i -= n
        p = nodes[prev_i]
        q = nodes[next_i]
        tx, ty = q["x"] - p["x"], q["y"] - p["y"]
        tl = math.hypot(tx, ty)
        if tl < 1e-9:
            nd["s"] = False
            return
        tx, ty = tx / tl, ty / tl
        d_prev = math.hypot(nd["x"] - p["x"], nd["y"] - p["y"])
        d_next = math.hypot(q["x"] - nd["x"], q["y"] - nd["y"])
        li = d_prev / 3.0
        lo = d_next / 3.0
        nd["ix"], nd["iy"] = nd["x"] - tx * li, nd["y"] - ty * li
        nd["ox"], nd["oy"] = nd["x"] + tx * lo, nd["y"] + ty * lo
        nd["s"] = True

    @staticmethod
    def _split_segment(sub, seg, t):
        nodes = sub["nodes"]
        n = len(nodes)
        a = nodes[seg]
        b = nodes[(seg + 1) % n]
        p0 = (a["x"], a["y"])
        p1 = (a["ox"], a["oy"])
        p2 = (b["ix"], b["iy"])
        p3 = (b["x"], b["y"])
        if abs(p1[0] - p0[0]) < 1e-9 and abs(p1[1] - p0[1]) < 1e-9 and \
           abs(p2[0] - p3[0]) < 1e-9 and abs(p2[1] - p3[1]) < 1e-9:
            # a straight segment stays straight: add a plain corner point
            new_node = node(p0[0] + (p3[0] - p0[0]) * t, p0[1] + (p3[1] - p0[1]) * t)
            if seg == n - 1:
                nodes.append(new_node)
                return n
            nodes.insert(seg + 1, new_node)
            return seg + 1
        (q0, q1, q2, q3), (r0, r1, r2, r3) = _split_cubic_at(p0, p1, p2, p3, t)
        a["ox"], a["oy"] = q1
        b["ix"], b["iy"] = r2
        new_node = node(q3[0], q3[1], ix=q2[0], iy=q2[1], ox=r1[0], oy=r1[1], smooth=True)
        if seg == n - 1:
            nodes.append(new_node)
            return n
        nodes.insert(seg + 1, new_node)
        return seg + 1

    # ------------------------------------------------------------------
    # wheel, keys, cursor
    # ------------------------------------------------------------------
    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta == 0:
            return
        factor = 1.15 ** (delta / 120.0)
        self.mw.zoom_at(event.position(), factor)

    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers()
        mw = self.mw
        if key == Qt.Key_Shift:
            self._shift_key_down = True
        if event.isAutoRepeat() and key == Qt.Key_Space:
            return
        if key == Qt.Key_Space:
            self.space_down = True
            self._set_cursor(Qt.OpenHandCursor)
            return
        if key == Qt.Key_Escape:
            if self.drag is not None:
                self._cancel_drag()
            elif self.pen is not None:
                self.finish_pen()
            elif mw.selection or mw.sel_nodes:
                mw.set_selection([])
                mw.sel_nodes = set()
                mw.refresh_node_buttons()
                self.update()
            elif mw.tool != "select":
                mw.set_tool("select")  # second Esc: back to the Select tool
            return
        if mw.tool == "pen" and key in (Qt.Key_Return, Qt.Key_Enter):
            self.finish_pen()
            return
        if key in (Qt.Key_Delete, Qt.Key_Backspace):
            if mw.tool in POINT_TOOLS \
                    and mw.sel_nodes:
                mw.delete_selected_nodes()
            elif mw.selection and self.pen is None:
                mw.delete_selected()
            return
        if key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down) and mw.selection and self.pen is None:
            step = 0.5
            if mods & Qt.ShiftModifier:
                step = 5.0
            if mods & Qt.ControlModifier:
                step = 10.0
            dx = -step if key == Qt.Key_Left else (step if key == Qt.Key_Right else 0.0)
            dy = -step if key == Qt.Key_Up else (step if key == Qt.Key_Down else 0.0)
            mw.nudge_selection(dx, dy)
            return
        if mods & Qt.ControlModifier:
            if key == Qt.Key_A:
                mw.select_all()
                return
            if key == Qt.Key_D:
                mw.duplicate_selection()
                return
            if key == Qt.Key_G:
                if mods & Qt.ShiftModifier:
                    mw.ungroup_selection()
                else:
                    mw.group_selection()
                return
            super().keyPressEvent(event)
            return
        if mods & (Qt.AltModifier | Qt.MetaModifier):
            super().keyPressEvent(event)
            return
        if key == Qt.Key_F:
            mw.fit_view()
            return
        if key == Qt.Key_T and mods & Qt.ShiftModifier:
            mw.set_tool("pathtext")
            return
        keymap = {
            Qt.Key_V: "select", Qt.Key_A: "node", Qt.Key_P: "pen", Qt.Key_R: "rect",
            Qt.Key_E: "ellipse", Qt.Key_G: "polygon", Qt.Key_S: "star",
            Qt.Key_L: "line", Qt.Key_T: "text", Qt.Key_W: "arrow",
            Qt.Key_K: "knife", Qt.Key_X: "eraser", Qt.Key_M: "measure",
        }
        if key in keymap:
            mw.set_tool(keymap[key])
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key_Shift and not event.isAutoRepeat():
            self._shift_key_down = False
        if event.key() == Qt.Key_Space and not event.isAutoRepeat():
            self.space_down = False
            self._update_hover_cursor(self._last_world())
        else:
            super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        self._shift_key_down = False
        self.space_down = False
        super().focusOutEvent(event)

    def _last_world(self):
        pos = self.mapFromGlobal(QCursor.pos())
        return self.screen_to_world(QPointF(pos))

    def _cancel_drag(self):
        d = self.drag
        if d is None:
            return
        kind = d.get("kind")
        mw = self.mw
        if kind in ("node-handle", "corner-radius"):
            sh = mw.shape_by_id(d["sid"])
            if sh is not None:
                sh["subpaths"] = copy.deepcopy(d["orig"] if kind == "node-handle"
                                                else d["orig_subpaths"])
                if kind == "corner-radius":
                    if d.get("orig_radius") is None:
                        sh.pop("corner_radius", None)
                    else:
                        sh["corner_radius"] = d["orig_radius"]
            if d.get("undo") and mw.undo_stack:
                mw.undo_stack.pop()
        elif kind in ("move", "scale", "rotate", "node-move", "path-text-slide", "kern"):
            orig = d.get("orig") or {}
            for sid, orig_shape in orig.items():
                sh = mw.shape_by_id(sid)
                if sh is None:
                    continue
                # restore full shape snapshot (subpaths and text anchors)
                idx = mw.doc["shapes"].index(sh)
                mw.doc["shapes"][idx] = copy.deepcopy(orig_shape)
            if d.get("undo") and mw.undo_stack:
                mw.undo_stack.pop()
        elif kind == "make-arc":
            sh = mw.shape_by_id(d["sid"])
            if sh is not None:
                sh["subpaths"] = copy.deepcopy(d["orig"])
            if d.get("undo") and mw.undo_stack:
                mw.undo_stack.pop()
        elif kind == "guide":
            guides = mw.doc.get("guides", {}).get(d["axis"], [])
            if d["index"] < len(guides):
                guides[d["index"]] = d["orig"]
            if d.get("undo") and mw.undo_stack:
                mw.undo_stack.pop()
        elif kind == "pen-handle":
            # remove the node added by this click
            if self.pen is not None:
                sh = mw.shape_by_id(self.pen["sid"])
                if sh is not None:
                    sub = sh["subpaths"][self.pen["si"]]
                    if len(sub["nodes"]) > 1 and d["index"] < len(sub["nodes"]):
                        sub["nodes"].pop(d["index"])
                    if mw.undo_stack:
                        mw.undo_stack.pop()
        self.drag = None
        mw.set_status_override(None)
        mw.doc_changed()
        self.update()

    def leaveEvent(self, event):
        self.mw.on_cursor_left()
        super().leaveEvent(event)

    def _update_hover_cursor(self, w):
        tool = self.mw.tool
        if self.space_down:
            self._set_cursor(Qt.OpenHandCursor)
            return
        if tool in ("rect", "ellipse", "line", "polygon", "star", "arrow", "text", "knife",
                    "eraser", "measure", "vtext", "blocktext", "arctext", "addpoint",
                    "delpoint", "scissors", "startpoint", "makearc", "autotrace", "colortrace",
                    "centertrace", "picturecut"):
            self._set_cursor(Qt.CrossCursor)
            return
        if tool in ("pathtext", "vpathtext"):
            hit = self.hit_shape(w)
            sh = self.mw.shape_by_id(hit) if hit is not None else None
            if sh is not None and sh.get("path_text"):
                self._set_cursor(Qt.SizeHorCursor)
            elif sh is not None and sh.get("type") != "text":
                self._set_cursor(Qt.IBeamCursor)
            else:
                self._set_cursor(Qt.CrossCursor)
            return
        if tool == "pen":
            if self._pen_handle_at(w) is not None:
                self._set_cursor(Qt.PointingHandCursor)
            else:
                self._set_cursor(Qt.CrossCursor)
            return
        if tool == "select":
            if self._path_text_handle_at(w) is not None:
                self._set_cursor(Qt.SizeHorCursor)
                return
            if self._corner_handle_at(w) is not None:
                self._set_cursor(Qt.PointingHandCursor)
                return
            bb = self.selection_bbox()
            if bb is not None:
                h = self.hit_handle(w, bb)
                if h == "rotate":
                    self._set_cursor(Qt.PointingHandCursor)
                    return
                if h in ("nw", "se"):
                    self._set_cursor(Qt.SizeFDiagCursor)
                    return
                if h in ("ne", "sw"):
                    self._set_cursor(Qt.SizeBDiagCursor)
                    return
                if h in ("n", "s"):
                    self._set_cursor(Qt.SizeVerCursor)
                    return
                if h in ("e", "w"):
                    self._set_cursor(Qt.SizeHorCursor)
                    return
            if self.hit_shape(w) is not None:
                self._set_cursor(Qt.SizeAllCursor)
            else:
                guide = self._guide_at(w)
                if guide is not None:
                    self._set_cursor(Qt.SplitVCursor if guide[0] == "h" else Qt.SplitHCursor)
                else:
                    self._set_cursor(Qt.ArrowCursor)
            return
        if tool == "node":
            z = self.z
            for sh in self.mw.selected_shapes():
                for si, sub in enumerate(sh["subpaths"]):
                    for ni, nd in enumerate(sub["nodes"]):
                        if abs(w.x() - nd["x"]) <= 5.5 / z and abs(w.y() - nd["y"]) <= 5.5 / z:
                            self._set_cursor(Qt.PointingHandCursor)
                            return
            self._set_cursor(Qt.ArrowCursor)
            return
        self._set_cursor(Qt.ArrowCursor)

    def _set_cursor(self, shape):
        if shape != self._cursor_shape:
            self._cursor_shape = shape
            self.setCursor(QCursor(shape))
