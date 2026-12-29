"""Interchange: SVG export/import, DXF (R12) export, project files.

All converters work directly on the PlexiSign document model.
"""

from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET

from .model import (DEFAULT_SETTINGS, dedupe_points, flatten_subpath, iter_segments,
                    map_subpaths, make_shape, new_document, node, rect_subpaths,
                    subpaths_bbox)

PX_TO_MM = 25.4 / 96.0


# ---------------------------------------------------------------------------
# SVG export
# ---------------------------------------------------------------------------

def _fmt(v, dec=3):
    s = f"{round(float(v), dec):.{dec}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def subpath_to_d(sub):
    nodes = sub["nodes"]
    if not nodes:
        return ""
    parts = [f"M {_fmt(nodes[0]['x'])} {_fmt(nodes[0]['y'])}"]
    n = len(nodes)
    last = n if sub.get("closed") else n - 1
    for i in range(last):
        a = nodes[i]
        b = nodes[(i + 1) % n]
        is_line = (abs(a["ox"] - a["x"]) < 1e-9 and abs(a["oy"] - a["y"]) < 1e-9
                   and abs(b["ix"] - b["x"]) < 1e-9 and abs(b["iy"] - b["y"]) < 1e-9)
        if is_line:
            parts.append(f"L {_fmt(b['x'])} {_fmt(b['y'])}")
        else:
            parts.append(f"C {_fmt(a['ox'])} {_fmt(a['oy'])} {_fmt(b['ix'])} {_fmt(b['iy'])} {_fmt(b['x'])} {_fmt(b['y'])}")
    if sub.get("closed"):
        parts.append("Z")
    return " ".join(parts)


def subpaths_to_d(subpaths):
    return " ".join(d for d in (subpath_to_d(s) for s in subpaths) if d)


def export_svg(doc, cut_only=False):
    page = doc.get("page", {"w": 600, "h": 600})
    w, h = float(page["w"]), float(page["h"])
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_fmt(w)}mm" height="{_fmt(h)}mm" '
        f'viewBox="0 0 {_fmt(w)} {_fmt(h)}">',
    ]
    for shape in doc.get("shapes", []):
        if not shape.get("visible", True) or shape.get("type") == "image":
            continue
        d = subpaths_to_d(shape.get("subpaths", []))
        if not d:
            continue
        if cut_only:
            fill, stroke, sw = "none", "#000000", 0.1
        else:
            fill = shape.get("fill") or "none"
            stroke = shape.get("stroke") or "none"
            sw = float(shape.get("stroke_width", 0.0))
        title = (shape.get("name") or "").replace("&", "&amp;").replace("<", "&lt;")
        out.append(f'  <g id="{shape["id"]}" data-name="{title}" fill="{fill}" stroke="{stroke}" '
                   f'stroke-width="{_fmt(sw)}" stroke-linejoin="round" stroke-linecap="round">')
        out.append(f'    <path d="{d}" fill-rule="evenodd"/>')
        out.append("  </g>")
    out.append("</svg>")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# DXF export (R12 ASCII, POLYLINE entities)
# ---------------------------------------------------------------------------

def export_dxf(doc):
    page = doc.get("page", {"w": 600, "h": 600})
    page_h = float(page.get("h", 600.0))
    lines = ["0", "SECTION", "2", "HEADER",
             "9", "$ACADVER", "1", "AC1009",
             "9", "$INSUNITS", "70", "4",
             "0", "ENDSEC",
             "0", "SECTION", "2", "ENTITIES"]
    for shape in doc.get("shapes", []):
        if not shape.get("visible", True) or shape.get("type") == "image":
            continue
        for sub in shape.get("subpaths", []):
            closed = bool(sub.get("closed"))
            pts = dedupe_points(flatten_subpath(sub, 0.05))
            if closed and len(pts) > 1 and abs(pts[0][0] - pts[-1][0]) < 1e-6 and abs(pts[0][1] - pts[-1][1]) < 1e-6:
                pts.pop()
            if len(pts) < 2:
                continue
            lines += ["0", "POLYLINE", "8", "CUT", "66", "1", "70", "1" if closed else "0"]
            for x, y in pts:
                lines += ["0", "VERTEX", "8", "CUT",
                          "10", _fmt(x, 4), "20", _fmt(page_h - y, 4)]
            lines += ["0", "SEQEND"]
    lines += ["0", "ENDSEC", "0", "EOF"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Raster and vector export (PNG, WebP, PDF, EPS, AI)
# ---------------------------------------------------------------------------

def _subpaths_to_qpath(subpaths):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPainterPath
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


def _paint_document(painter, doc):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPen
    for shape in doc.get("shapes", []):
        if not shape.get("visible", True):
            continue
        if shape.get("type") == "image":
            from .bitmaps import paint_image
            paint_image(painter, doc, shape)
            continue
        path = _subpaths_to_qpath(shape.get("subpaths", []))
        if path.isEmpty():
            continue
        fill = shape.get("fill")
        stroke = shape.get("stroke")
        sw = float(shape.get("stroke_width") or 0.0)
        has_fill = bool(fill) and fill != "none"
        has_stroke = bool(stroke) and stroke != "none" and sw > 0
        if has_fill:
            color = QColor(fill)
            if not color.isValid():
                color = QColor("#64748b")
            painter.setBrush(color)
            painter.setPen(Qt.NoPen)
            painter.drawPath(path)
        if has_stroke:
            color = QColor(stroke)
            if not color.isValid():
                color = QColor("#0f172a")
            pen = QPen(color, sw, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            painter.setBrush(Qt.NoBrush)
            painter.setPen(pen)
            painter.drawPath(path)
        if not has_fill and not has_stroke:
            pen = QPen(QColor("#94a3b8"))
            pen.setStyle(Qt.DashLine)
            pen.setWidthF(max(sw, 0.1))
            painter.setBrush(Qt.NoBrush)
            painter.setPen(pen)
            painter.drawPath(path)


def render_document_image(doc, dpi=300.0, background="#ffffff"):
    """Render the document model to a QImage at the requested DPI."""
    from PySide6.QtGui import QColor, QImage, QPainter
    page = doc.get("page", {"w": 600, "h": 600})
    w_mm, h_mm = float(page.get("w", 600.0)), float(page.get("h", 600.0))
    scale = float(dpi) / 25.4
    width = max(1, int(math.ceil(w_mm * scale)))
    height = max(1, int(math.ceil(h_mm * scale)))
    image = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    if background in (None, "none", "transparent"):
        image.fill(QColor(0, 0, 0, 0))
    else:
        image.fill(QColor(background))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.TextAntialiasing, True)
    painter.scale(scale, scale)
    _paint_document(painter, doc)
    painter.end()
    return image


def _encode_image(image, fmt, quality=None):
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    if quality is None:
        ok = image.save(buf, fmt)
    else:
        ok = image.save(buf, fmt, int(quality))
    buf.close()
    if not ok:
        raise OSError(f"Failed to encode {fmt} image")
    return bytes(data)


def export_png(doc, path=None, dpi=300.0, background="#ffffff"):
    """Export the document as a PNG image. Returns the PNG bytes."""
    image = render_document_image(doc, dpi=dpi, background=background)
    data = _encode_image(image, "PNG")
    if path:
        with open(path, "wb") as fh:
            fh.write(data)
    return data


def export_webp(doc, path=None, dpi=300.0, quality=90, background="#ffffff"):
    """Export the document as a lossy WebP image. Returns the WebP bytes."""
    image = render_document_image(doc, dpi=dpi, background=background)
    data = _encode_image(image, "WEBP", quality=quality)
    if path:
        with open(path, "wb") as fh:
            fh.write(data)
    return data


def export_pdf(doc, path=None, dpi=300.0, title="PlexiSign artwork", creator="PlexiSign"):
    """Export the document as a vector PDF. Returns the PDF bytes."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMarginsF, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter
    page = doc.get("page", {"w": 600, "h": 600})
    w_mm, h_mm = float(page.get("w", 600.0)), float(page.get("h", 600.0))

    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    writer = QPdfWriter(buf)
    writer.setResolution(max(72, int(round(float(dpi)))))
    writer.setPageSize(QPageSize(QSizeF(w_mm, h_mm), QPageSize.Millimeter))
    writer.setPageMargins(QMarginsF(0.0, 0.0, 0.0, 0.0), QPageLayout.Millimeter)
    writer.setTitle(title)
    writer.setCreator(creator)
    painter = QPainter(writer)
    painter.setRenderHint(QPainter.Antialiasing, True)
    scale = float(writer.resolution()) / 25.4
    painter.scale(scale, scale)
    _paint_document(painter, doc)
    painter.end()
    del writer
    buf.close()
    out = bytes(data)
    if path:
        with open(path, "wb") as fh:
            fh.write(out)
    return out


def export_ai(doc, path=None, dpi=300.0, title="PlexiSign artwork"):
    """Export a PDF-compatible Adobe Illustrator (.ai) document.

    Modern Illustrator files are PDF-based, so a vector PDF with an .ai
    extension opens directly in Illustrator, Inkscape and other vector editors.
    Returns the AI/PDF bytes.
    """
    data = export_pdf(doc, None, dpi=dpi, title=title,
                      creator="PlexiSign (Adobe Illustrator compatible)")
    if path:
        with open(path, "wb") as fh:
            fh.write(data)
    return data


_NAMED_COLORS = {
    "black": (0.0, 0.0, 0.0),
    "white": (1.0, 1.0, 1.0),
    "red": (1.0, 0.0, 0.0),
    "green": (0.0, 0.5, 0.0),
    "blue": (0.0, 0.0, 1.0),
    "yellow": (1.0, 1.0, 0.0),
    "gray": (0.5, 0.5, 0.5),
    "grey": (0.5, 0.5, 0.5),
}


def _color_to_rgb(value):
    if not value:
        return None
    text = str(value).strip().lower()
    if text in ("none", "transparent"):
        return None
    if text in _NAMED_COLORS:
        return _NAMED_COLORS[text]
    if text.startswith("#"):
        hexs = text[1:]
        if len(hexs) == 3:
            try:
                return tuple(int(ch * 2, 16) / 255.0 for ch in hexs)
            except ValueError:
                return (0.0, 0.0, 0.0)
        if len(hexs) >= 6:
            try:
                return tuple(int(hexs[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
            except ValueError:
                return (0.0, 0.0, 0.0)
    return (0.0, 0.0, 0.0)


def _ps_path_ops(subpaths):
    ops = []
    for sub in subpaths:
        nodes = sub.get("nodes") or []
        if not nodes:
            continue
        ops.append(f"{_fmt(nodes[0]['x'])} {_fmt(nodes[0]['y'])} moveto")
        for p0, p1, p2, p3, is_line in iter_segments(sub):
            if is_line:
                ops.append(f"{_fmt(p3[0])} {_fmt(p3[1])} lineto")
            else:
                ops.append(f"{_fmt(p1[0])} {_fmt(p1[1])} {_fmt(p2[0])} {_fmt(p2[1])} "
                           f"{_fmt(p3[0])} {_fmt(p3[1])} curveto")
        if sub.get("closed"):
            ops.append("closepath")
    return ops


def export_eps(doc, path=None, title="PlexiSign artwork"):
    """Export the document as Encapsulated PostScript. Returns the EPS text."""
    page = doc.get("page", {"w": 600, "h": 600})
    w_mm, h_mm = float(page.get("w", 600.0)), float(page.get("h", 600.0))
    pt_per_mm = 72.0 / 25.4
    w_pt, h_pt = w_mm * pt_per_mm, h_mm * pt_per_mm

    lines = [
        "%!PS-Adobe-3.0 EPSF-3.0",
        "%%Creator: PlexiSign",
        f"%%Title: {title}",
        f"%%BoundingBox: 0 0 {int(math.ceil(w_pt))} {int(math.ceil(h_pt))}",
        f"%%HiResBoundingBox: 0 0 {_fmt(w_pt, 3)} {_fmt(h_pt, 3)}",
        "%%EndComments",
        "%%BeginProlog",
        "/PlexiSignDict 4 dict def",
        "PlexiSignDict begin",
        "%%EndProlog",
        "gsave",
        f"[{_fmt(pt_per_mm, 6)} 0 0 -{_fmt(pt_per_mm, 6)} 0 {_fmt(h_pt, 4)}] concat",
        "1 setlinejoin",
        "1 setlinecap",
    ]
    for shape in doc.get("shapes", []):
        if not shape.get("visible", True) or shape.get("type") == "image":
            continue
        subpaths = shape.get("subpaths", [])
        ops = _ps_path_ops(subpaths)
        if not ops:
            continue
        fill_rgb = _color_to_rgb(shape.get("fill"))
        stroke_rgb = _color_to_rgb(shape.get("stroke"))
        sw = float(shape.get("stroke_width") or 0.0)
        has_stroke = stroke_rgb is not None and sw > 0
        if fill_rgb is not None:
            lines.append(f"{_fmt(fill_rgb[0])} {_fmt(fill_rgb[1])} {_fmt(fill_rgb[2])} setrgbcolor")
            lines.append("newpath")
            lines.extend(ops)
            lines.append("eofill")
        if has_stroke:
            lines.append(f"{_fmt(stroke_rgb[0])} {_fmt(stroke_rgb[1])} {_fmt(stroke_rgb[2])} setrgbcolor")
            lines.append(f"{_fmt(sw)} setlinewidth")
            lines.append("newpath")
            lines.extend(ops)
            lines.append("stroke")
        if fill_rgb is None and not has_stroke:
            lines.append("0.58 0.64 0.72 setrgbcolor")
            lines.append(f"{_fmt(max(sw, 0.1))} setlinewidth")
            lines.append("[3 2] 0 setdash")
            lines.append("newpath")
            lines.extend(ops)
            lines.append("stroke")
            lines.append("[] 0 setdash")
    lines += [
        "grestore",
        "%%Trailer",
        "%%EOF",
    ]
    out = "\n".join(lines) + "\n"
    if path:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(out)
    return out


# ---------------------------------------------------------------------------
# Project files
# ---------------------------------------------------------------------------

def save_project(doc, path):
    from .bitmaps import prune_images
    prune_images(doc)
    if not doc.get("images"):
        doc = {k: v for k, v in doc.items() if k != "images"}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)


def load_project(path):
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or "shapes" not in data:
        raise ValueError("not a PlexiSign project file")
    doc = new_document()
    doc["page"] = {"w": float(data.get("page", {}).get("w", 600)),
                   "h": float(data.get("page", {}).get("h", 600))}
    doc["shapes"] = data.get("shapes", [])
    for shape in doc["shapes"]:
        if isinstance(shape, dict) and shape.get("type") == "text":
            shape.setdefault("width", 1.0)
            shape.setdefault("bold", False)
            shape.setdefault("italic", False)
            shape.setdefault("underline", False)
            shape.setdefault("tracking", 0.0)
            shape.setdefault("line_spacing", 1.2)
    settings = dict(DEFAULT_SETTINGS)
    settings.update(data.get("settings", {}))
    doc["settings"] = settings
    images = data.get("images")
    if isinstance(images, dict):
        doc["images"] = {str(k): str(v) for k, v in images.items()}
    guides = data.get("guides")
    if isinstance(guides, dict):
        clean = {}
        for axis in ("h", "v"):
            vals = []
            for v in guides.get(axis) or []:
                try:
                    vals.append(float(v))
                except (TypeError, ValueError):
                    continue
            clean[axis] = vals
        doc["guides"] = clean
    return doc


# ---------------------------------------------------------------------------
# SVG import
# ---------------------------------------------------------------------------

_NUM_RE = re.compile(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
_CMD_CHARS = set("MmLlHhVvCcSsQqTtAaZz")
_SKIP_TAGS = {"defs", "clipPath", "mask", "symbol", "marker", "pattern", "metadata",
              "title", "desc", "style", "script", "filter", "linearGradient",
              "radialGradient", "namedview"}


def _strip_ns(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _multiply(m1, m2):
    """Affine composition m1 after m2.  Matrices are (a, b, c, d, e, f)."""
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def _apply_affine(subpaths, m):
    a, b, c, d, e, f = m
    return map_subpaths(subpaths, lambda x, y: (a * x + c * y + e, b * x + d * y + f))


def _parse_transform(text):
    m = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    if not text:
        return m
    for name, args_str in re.findall(r"([a-zA-Z]+)\s*\(([^)]*)\)", text):
        vals = [float(v) for v in _NUM_RE.findall(args_str)]
        t = None
        if name == "matrix" and len(vals) >= 6:
            t = tuple(vals[:6])
        elif name == "translate" and vals:
            tx = vals[0]
            ty = vals[1] if len(vals) > 1 else 0.0
            t = (1, 0, 0, 1, tx, ty)
        elif name == "scale" and vals:
            sx = vals[0]
            sy = vals[1] if len(vals) > 1 else sx
            t = (sx, 0, 0, sy, 0, 0)
        elif name == "rotate" and vals:
            ang = math.radians(vals[0])
            ca, sa = math.cos(ang), math.sin(ang)
            t = (ca, sa, -sa, ca, 0, 0)
            if len(vals) >= 3:
                cx, cy = vals[1], vals[2]
                t = _multiply(_multiply((1, 0, 0, 1, cx, cy), t), (1, 0, 0, 1, -cx, -cy))
        elif name == "skewX" and vals:
            t = (1, 0, math.tan(math.radians(vals[0])), 1, 0, 0)
        elif name == "skewY" and vals:
            t = (1, math.tan(math.radians(vals[0])), 0, 1, 0, 0)
        if t is not None:
            m = _multiply(m, t)
    return m


def _length_mm(value, default=None):
    if value is None:
        return default
    s = str(value).strip()
    m = _NUM_RE.match(s)
    if not m:
        return default
    v = float(m.group())
    unit = s[m.end():].strip().lower()
    factors = {"mm": 1.0, "cm": 10.0, "in": 25.4, "pt": 25.4 / 72.0,
               "pc": 25.4 / 6.0, "px": PX_TO_MM, "": PX_TO_MM}
    return v * factors.get(unit, PX_TO_MM)


def _normalize_color(value):
    if value is None:
        return None
    s = str(value).strip()
    low = s.lower()
    if low in ("", "none", "transparent"):
        return None
    if s.startswith("#"):
        h = s[1:]
        if len(h) in (3, 4):
            h = "".join(ch * 2 for ch in h[:3])
        elif len(h) >= 6:
            h = h[:6]
        else:
            return "#000000"
        try:
            int(h, 16)
        except ValueError:
            return "#000000"
        return "#" + h.lower()
    m = re.match(r"rgba?\(([^)]*)\)", s, re.I)
    if m:
        parts = [p.strip() for p in m.group(1).split(",")[:3]]
        rgb = []
        for p in parts:
            try:
                if p.endswith("%"):
                    rgb.append(max(0, min(255, int(round(float(p[:-1]) * 2.55)))))
                else:
                    rgb.append(max(0, min(255, int(round(float(p))))))
            except ValueError:
                rgb.append(0)
        while len(rgb) < 3:
            rgb.append(0)
        return "#{:02x}{:02x}{:02x}".format(*rgb)
    return s


class _PathBuilder:
    def __init__(self):
        self.subpaths = []
        self.nodes = None

    def move_to(self, x, y):
        self.finish()
        self.nodes = [node(x, y)]

    def line_to(self, x, y):
        if self.nodes is None:
            self.move_to(x, y)
            return
        self.nodes.append(node(x, y))

    def curve_to(self, x1, y1, x2, y2, x, y):
        if self.nodes is None:
            self.move_to(x, y)
            return
        last = self.nodes[-1]
        last["ox"], last["oy"] = float(x1), float(y1)
        self.nodes.append(node(x, y, ix=x2, iy=y2))

    def quad_to(self, qx, qy, x, y):
        if self.nodes is None:
            self.move_to(x, y)
            return
        p = self.nodes[-1]
        c1x = p["x"] + (2.0 / 3.0) * (qx - p["x"])
        c1y = p["y"] + (2.0 / 3.0) * (qy - p["y"])
        c2x = x + (2.0 / 3.0) * (qx - x)
        c2y = y + (2.0 / 3.0) * (qy - y)
        self.curve_to(c1x, c1y, c2x, c2y, x, y)

    def close(self):
        if self.nodes is None:
            return
        if len(self.nodes) > 1:
            first, last = self.nodes[0], self.nodes[-1]
            if abs(first["x"] - last["x"]) < 1e-6 and abs(first["y"] - last["y"]) < 1e-6:
                first["ix"], first["iy"] = last["ix"], last["iy"]
                self.nodes.pop()
        if len(self.nodes) >= 2:
            self.subpaths.append({"nodes": self.nodes, "closed": True})
        self.nodes = None

    def finish(self):
        if self.nodes is not None:
            if len(self.nodes) >= 2:
                self.subpaths.append({"nodes": self.nodes, "closed": False})
            self.nodes = None


def _arc_to_cubics(x1, y1, rx, ry, phi_deg, large_arc, sweep, x2, y2):
    """Return a list of cubic control tuples (c1x, c1y, c2x, c2y, x, y)."""
    if rx == 0 or ry == 0 or (abs(x1 - x2) < 1e-12 and abs(y1 - y2) < 1e-12):
        return [(x1, y1, x2, y2, x2, y2)]
    rx, ry = abs(rx), abs(ry)
    phi = math.radians(phi_deg % 360.0)
    cosphi, sinphi = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2.0, (y1 - y2) / 2.0
    x1p = cosphi * dx + sinphi * dy
    y1p = -sinphi * dx + cosphi * dy
    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1.0:
        s = math.sqrt(lam)
        rx *= s
        ry *= s
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(max(0.0, num / den)) if den > 1e-18 else 0.0
    if large_arc == sweep:
        coef = -coef
    cxp = coef * (rx * y1p / ry)
    cyp = coef * (-ry * x1p / rx)
    cx = cosphi * cxp - sinphi * cyp + (x1 + x2) / 2.0
    cy = sinphi * cxp + cosphi * cyp + (y1 + y2) / 2.0
    ux, uy = (x1p - cxp) / rx, (y1p - cyp) / ry
    vx, vy = (-x1p - cxp) / rx, (-y1p - cyp) / ry
    theta1 = math.atan2(uy, ux)
    dtheta = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
    if not sweep and dtheta > 0:
        dtheta -= 2 * math.pi
    elif sweep and dtheta < 0:
        dtheta += 2 * math.pi
    n = max(1, int(math.ceil(abs(dtheta) / (math.pi / 2.0) - 1e-9)))
    delta = dtheta / n
    alpha = 4.0 / 3.0 * math.tan(delta / 4.0)

    def point(t):
        ct, st = math.cos(t), math.sin(t)
        return (cx + rx * ct * cosphi - ry * st * sinphi,
                cy + rx * ct * sinphi + ry * st * cosphi)

    def deriv(t):
        ct, st = math.cos(t), math.sin(t)
        return (-rx * st * cosphi - ry * ct * sinphi,
                -rx * st * sinphi + ry * ct * cosphi)

    out = []
    t = theta1
    for _ in range(n):
        t2 = t + delta
        p1 = point(t)
        p2 = point(t2)
        d1 = deriv(t)
        d2 = deriv(t2)
        c1 = (p1[0] + alpha * d1[0], p1[1] + alpha * d1[1])
        c2 = (p2[0] - alpha * d2[0], p2[1] - alpha * d2[1])
        out.append((c1[0], c1[1], c2[0], c2[1], p2[0], p2[1]))
        t = t2
    return out


class _PathData:
    def __init__(self, d):
        self.d = d or ""
        self.i = 0
        self.n = len(self.d)

    def _skip(self):
        while self.i < self.n and self.d[self.i] in " \t\r\n,":
            self.i += 1

    def eof(self):
        self._skip()
        return self.i >= self.n

    def peek_cmd(self):
        self._skip()
        if self.i < self.n and self.d[self.i] in _CMD_CHARS:
            return self.d[self.i]
        return None

    def read_cmd(self):
        c = self.peek_cmd()
        if c:
            self.i += 1
        return c

    def number(self):
        self._skip()
        m = _NUM_RE.match(self.d, self.i)
        if not m:
            raise ValueError("bad number in path data")
        self.i = m.end()
        return float(m.group())

    def flag(self):
        self._skip()
        if self.i < self.n and self.d[self.i] in "01":
            v = self.d[self.i] == "1"
            self.i += 1
            return v
        raise ValueError("bad arc flag")


def _parse_path_data(d):
    p = _PathData(d)
    b = _PathBuilder()
    cx = cy = 0.0
    sx = sy = 0.0
    prev = ""
    last_cubic = None
    last_quad = None
    cmd = None
    try:
        while not p.eof():
            c = p.peek_cmd()
            if c:
                cmd = p.read_cmd()
            elif cmd is None:
                break
            if cmd is None:
                break
            rel = cmd.islower()
            C = cmd.upper()
            if C == "Z":
                b.close()
                cx, cy = sx, sy
                prev = "Z"
                last_cubic = last_quad = None
                cmd = None
                continue
            if C == "M":
                x, y = p.number(), p.number()
                if rel:
                    x += cx
                    y += cy
                b.move_to(x, y)
                cx, cy = x, y
                sx, sy = x, y
                prev = "M"
                last_cubic = last_quad = None
                cmd = "l" if rel else "L"
            elif C == "L":
                x, y = p.number(), p.number()
                if rel:
                    x += cx
                    y += cy
                b.line_to(x, y)
                cx, cy = x, y
                prev = "L"
                last_cubic = last_quad = None
            elif C == "H":
                x = p.number()
                if rel:
                    x += cx
                b.line_to(x, cy)
                cx = x
                prev = "H"
                last_cubic = last_quad = None
            elif C == "V":
                y = p.number()
                if rel:
                    y += cy
                b.line_to(cx, y)
                cy = y
                prev = "V"
                last_cubic = last_quad = None
            elif C == "C":
                x1, y1, x2, y2, x, y = (p.number() for _ in range(6))
                if rel:
                    x1 += cx; y1 += cy; x2 += cx; y2 += cy; x += cx; y += cy
                b.curve_to(x1, y1, x2, y2, x, y)
                last_cubic = (x2, y2)
                last_quad = None
                cx, cy = x, y
                prev = "C"
            elif C == "S":
                x2, y2, x, y = (p.number() for _ in range(4))
                if rel:
                    x2 += cx; y2 += cy; x += cx; y += cy
                if prev in ("C", "S") and last_cubic:
                    x1, y1 = 2 * cx - last_cubic[0], 2 * cy - last_cubic[1]
                else:
                    x1, y1 = cx, cy
                b.curve_to(x1, y1, x2, y2, x, y)
                last_cubic = (x2, y2)
                last_quad = None
                cx, cy = x, y
                prev = "S"
            elif C == "Q":
                qx, qy, x, y = (p.number() for _ in range(4))
                if rel:
                    qx += cx; qy += cy; x += cx; y += cy
                b.quad_to(qx, qy, x, y)
                last_quad = (qx, qy)
                last_cubic = None
                cx, cy = x, y
                prev = "Q"
            elif C == "T":
                x, y = p.number(), p.number()
                if rel:
                    x += cx; y += cy
                if prev in ("Q", "T") and last_quad:
                    qx, qy = 2 * cx - last_quad[0], 2 * cy - last_quad[1]
                else:
                    qx, qy = cx, cy
                b.quad_to(qx, qy, x, y)
                last_quad = (qx, qy)
                last_cubic = None
                cx, cy = x, y
                prev = "T"
            elif C == "A":
                rx, ry, rot = p.number(), p.number(), p.number()
                large = p.flag()
                sweep = p.flag()
                x, y = p.number(), p.number()
                if rel:
                    x += cx
                    y += cy
                for c1x, c1y, c2x, c2y, ex, ey in _arc_to_cubics(cx, cy, rx, ry, rot, large, sweep, x, y):
                    b.curve_to(c1x, c1y, c2x, c2y, ex, ey)
                cx, cy = x, y
                prev = "A"
                last_cubic = last_quad = None
            else:
                break
    except (ValueError, IndexError, ZeroDivisionError):
        pass
    b.finish()
    return b.subpaths


def _pts_attr(text):
    vals = [float(v) for v in _NUM_RE.findall(text or "")]
    return [(vals[i], vals[i + 1]) for i in range(0, len(vals) - 1, 2)]


def _rounded_rect_subpaths(x, y, w, h, rx, ry):
    rx = min(rx, w / 2.0)
    ry = min(ry, h / 2.0)
    if rx <= 0 or ry <= 0:
        return rect_subpaths(x, y, w, h)
    b = _PathBuilder()
    b.move_to(x + rx, y)
    b.line_to(x + w - rx, y)
    for c in _arc_to_cubics(x + w - rx, y, rx, ry, 0, False, True, x + w, y + ry):
        b.curve_to(*c)
    b.line_to(x + w, y + h - ry)
    for c in _arc_to_cubics(x + w, y + h - ry, rx, ry, 0, False, True, x + w - rx, y + h):
        b.curve_to(*c)
    b.line_to(x + rx, y + h)
    for c in _arc_to_cubics(x + rx, y + h, rx, ry, 0, False, True, x, y + h - ry):
        b.curve_to(*c)
    b.line_to(x, y + ry)
    for c in _arc_to_cubics(x, y + ry, rx, ry, 0, False, True, x + rx, y):
        b.curve_to(*c)
    b.close()
    return b.subpaths


def _float_attr(el, name, default=0.0):
    v = el.get(name)
    if v is None:
        return default
    m = _NUM_RE.match(v.strip())
    return float(m.group()) if m else default


def parse_svg(data):
    """Parse SVG text/bytes into PlexiSign shapes.

    Returns ``{"shapes": [...], "page": {"w", "h"}, "notes": [...]}``.
    """
    if isinstance(data, bytes):
        data = data.decode("utf-8", errors="replace")
    root = ET.fromstring(data)
    if _strip_ns(root.tag) != "svg":
        raise ValueError("root element is not <svg>")

    notes = []
    vb = None
    vb_vals = [float(v) for v in _NUM_RE.findall(root.get("viewBox", ""))]
    if len(vb_vals) == 4 and vb_vals[2] > 0 and vb_vals[3] > 0:
        vb = vb_vals
    width_mm = _length_mm(root.get("width"))
    height_mm = _length_mm(root.get("height"))
    if vb:
        if width_mm is None and height_mm is None:
            width_mm = vb[2] * PX_TO_MM
            height_mm = vb[3] * PX_TO_MM
        elif width_mm is None:
            width_mm = height_mm * vb[2] / vb[3]
        elif height_mm is None:
            height_mm = width_mm * vb[3] / vb[2]
        base = (width_mm / vb[2], 0.0, 0.0, height_mm / vb[3],
                -vb[0] * width_mm / vb[2], -vb[1] * height_mm / vb[3])
    else:
        sx = PX_TO_MM
        sy = PX_TO_MM
        base = (sx, 0.0, 0.0, sy, 0.0, 0.0)

    shapes = []
    style_keys = ("fill", "stroke", "stroke-width", "display", "visibility")
    default_style = {"fill": "#000000", "stroke": None, "stroke-width": 1.0,
                     "display": "inline", "visibility": "visible"}

    def elem_style(el, inherited):
        st = {k: inherited.get(k) for k in style_keys}
        if st.get("fill") is None and "fill" not in inherited:
            st["fill"] = "#000000"
        st["fill"] = inherited.get("fill", "#000000")
        st["stroke"] = inherited.get("stroke")
        st["stroke-width"] = inherited.get("stroke-width", 1.0)
        st["display"] = inherited.get("display", "inline")
        st["visibility"] = inherited.get("visibility", "visible")
        props = {}
        for k in style_keys:
            if el.get(k) is not None:
                props[k] = el.get(k)
        for decl in (el.get("style") or "").split(";"):
            if ":" in decl:
                k, v = decl.split(":", 1)
                k = k.strip()
                if k in style_keys:
                    props[k] = v.strip()
        for k, v in props.items():
            if k == "stroke-width":
                m = _NUM_RE.match(str(v).strip())
                if m:
                    st[k] = float(m.group())
            elif k in ("fill", "stroke"):
                val = str(v).strip()
                if val == "inherit":
                    continue
                if val.lower() == "currentColor":
                    val = "#000000"
                st[k] = _normalize_color(val)
            else:
                st[k] = str(v).strip()
        return st

    def walk(el, parent_m, inherited):
        tag = _strip_ns(el.tag)
        if tag in _SKIP_TAGS:
            return
        st = elem_style(el, inherited)
        if st.get("display") == "none":
            return
        m = _multiply(parent_m, _parse_transform(el.get("transform")))
        if tag in ("svg", "g", "a", "switch"):
            for child in el:
                walk(child, m, st)
            return
        local = []
        if tag == "path":
            local = _parse_path_data(el.get("d", ""))
        elif tag == "rect":
            x, y = _float_attr(el, "x"), _float_attr(el, "y")
            w, h = _float_attr(el, "width"), _float_attr(el, "height")
            if w > 0 and h > 0:
                rx = _float_attr(el, "rx", _float_attr(el, "ry", 0.0))
                ry = _float_attr(el, "ry", rx)
                local = _rounded_rect_subpaths(x, y, w, h, rx, ry)
        elif tag == "circle":
            r = _float_attr(el, "r")
            if r > 0:
                local = _rounded_rect_subpaths(_float_attr(el, "cx") - r, _float_attr(el, "cy") - r,
                                               2 * r, 2 * r, r, r)
        elif tag == "ellipse":
            rx, ry = _float_attr(el, "rx"), _float_attr(el, "ry")
            if rx > 0 and ry > 0:
                local = _rounded_rect_subpaths(_float_attr(el, "cx") - rx, _float_attr(el, "cy") - ry,
                                               2 * rx, 2 * ry, rx, ry)
        elif tag == "line":
            b = _PathBuilder()
            b.move_to(_float_attr(el, "x1"), _float_attr(el, "y1"))
            b.line_to(_float_attr(el, "x2"), _float_attr(el, "y2"))
            b.finish()
            local = b.subpaths
        elif tag in ("polyline", "polygon"):
            pts = _pts_attr(el.get("points", ""))
            if len(pts) >= 2:
                b = _PathBuilder()
                b.move_to(*pts[0])
                for p in pts[1:]:
                    b.line_to(*p)
                if tag == "polygon":
                    b.close()
                else:
                    b.finish()
                local = b.subpaths
        elif tag == "text":
            notes.append("text elements in SVG are not imported; convert text to curves in the source app first")
            return
        else:
            for child in el:
                walk(child, m, st)
            return

        if st.get("visibility") == "hidden":
            return
        if not local:
            return
        subpaths = _apply_affine(local, m)
        fill = st.get("fill")
        stroke = st.get("stroke")
        det = abs(m[0] * m[3] - m[1] * m[2])
        unit_scale = math.sqrt(det) if det > 0 else 1.0
        stroke_w = float(st.get("stroke-width", 1.0)) * unit_scale
        name = (el.get("id") or tag).strip()
        if tag == "path" and not el.get("id"):
            name = "Path"
        shapes.append(make_shape(
            kind="path", subpaths=subpaths, name=name.capitalize() if name.islower() else name,
            fill=fill, stroke=stroke, stroke_width=round(stroke_w, 4),
        ))

    walk(root, base, default_style)

    if width_mm is None or height_mm is None:
        bb = subpaths_bbox([s for sh in shapes for s in sh["subpaths"]])
        if bb:
            width_mm = max(10.0, math.ceil((bb[2] + 5.0) / 10.0) * 10.0)
            height_mm = max(10.0, math.ceil((bb[3] + 5.0) / 10.0) * 10.0)
        else:
            width_mm = height_mm = 600.0
    return {
        "shapes": shapes,
        "page": {"w": round(float(width_mm), 3), "h": round(float(height_mm), 3)},
        "notes": notes,
    }
