"""Document model: shapes, nodes, subpaths and simple transforms.

A subpath is ``{"nodes": [node, ...], "closed": bool}``.
A node is ``{"x", "y", "ix", "iy", "ox", "oy", "s"}`` where ``(x, y)`` is the
anchor point, ``(ix, iy)`` the incoming Bezier handle, ``(ox, oy)`` the
outgoing handle and ``s`` a "smooth" flag.  A handle equal to its anchor means
the adjoining segment is a straight line on that side.
"""

from __future__ import annotations

import copy
import math
import uuid

KAPPA = 0.5522847498307936

DEFAULT_FILL = "#c7d2fe"
DEFAULT_STROKE = "#1e293b"
DEFAULT_STROKE_WIDTH = 0.3

DEFAULT_SETTINGS = {
    "profile": "hpgl",
    "speed": 25.0,
    "force": 4,
    "overcut": 0.0,
    "sort": True,
    "unify": True,
    "by_color": False,
    "origin_x": 0.0,
    "origin_y": 0.0,
    "media_w": None,
    "media_h": None,
    "media_margin_left": None,
    "media_margin_right": None,
    "job_rotate": 0,
    "job_mirror_h": False,
    "job_mirror_v": False,
    "job_scale": 1.0,
    "job_x": None,
    "job_y": None,
    "copies": 1,
    "copy_spacing_x": 0.0,
    "copy_spacing_y": 0.0,
    "baud": 9600,
    "data_bits": 8,
    "parity": "none",
    "stop_bits": 1,
    "flow": "none",
    "port": "",
}


def new_id(prefix: str = "s") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def node(x, y, ix=None, iy=None, ox=None, oy=None, smooth=False):
    x, y = float(x), float(y)
    return {
        "x": x,
        "y": y,
        "ix": x if ix is None else float(ix),
        "iy": y if iy is None else float(iy),
        "ox": x if ox is None else float(ox),
        "oy": y if oy is None else float(oy),
        "s": bool(smooth),
    }


def new_document(page_w=600.0, page_h=600.0):
    return {
        "version": 1,
        "page": {"w": float(page_w), "h": float(page_h)},
        "shapes": [],
        "settings": dict(DEFAULT_SETTINGS),
    }


def make_shape(kind="path", subpaths=None, name="Path", fill=DEFAULT_FILL,
               stroke=DEFAULT_STROKE, stroke_width=DEFAULT_STROKE_WIDTH,
               **extra):
    shape = {
        "id": new_id(),
        "type": kind,
        "name": name,
        "subpaths": subpaths or [],
        "closed_hint": True,
        "fill": fill,
        "stroke": stroke,
        "stroke_width": float(stroke_width),
        "visible": True,
        "locked": False,
    }
    shape.update(extra)
    return shape


def make_text_shape(text, font, size, x, y, subpaths, tracking=0.0,
                    line_spacing=1.2, name=None, width=1.0, bold=False,
                    italic=False, underline=False):
    return make_shape(
        kind="text",
        subpaths=subpaths,
        name=name or ("Text: " + text.splitlines()[0][:24] if text.splitlines() else "Text"),
        fill="#0f172a",
        stroke=None,
        stroke_width=0.0,
        text=text,
        font=font,
        size=float(size),
        tracking=float(tracking),
        line_spacing=float(line_spacing),
        width=float(width),
        bold=bool(bold),
        italic=bool(italic),
        underline=bool(underline),
        x=float(x),
        y=float(y),
    )


# --------------------------------------------------------------------------
# shape constructors
# --------------------------------------------------------------------------

def rect_subpaths(x, y, w, h):
    x, y, w, h = float(x), float(y), float(w), float(h)
    return [{
        "nodes": [node(x, y), node(x + w, y), node(x + w, y + h), node(x, y + h)],
        "closed": True,
    }]


def ellipse_subpaths(cx, cy, rx, ry):
    cx, cy, rx, ry = float(cx), float(cy), abs(float(rx)), abs(float(ry))
    kx, ky = KAPPA * rx, KAPPA * ry
    nodes = [
        node(cx, cy - ry, ix=cx - kx, iy=cy - ry, ox=cx + kx, oy=cy - ry, smooth=True),
        node(cx + rx, cy, ix=cx + rx, iy=cy - ky, ox=cx + rx, oy=cy + ky, smooth=True),
        node(cx, cy + ry, ix=cx + kx, iy=cy + ry, ox=cx - kx, oy=cy + ry, smooth=True),
        node(cx - rx, cy, ix=cx - rx, iy=cy + ky, ox=cx - rx, oy=cy - ky, smooth=True),
    ]
    return [{"nodes": nodes, "closed": True}]


def line_subpaths(x1, y1, x2, y2):
    return [{"nodes": [node(x1, y1), node(x2, y2)], "closed": False}]


def polygon_subpaths(cx, cy, radius, sides=6, rotation=-90.0):
    pts = []
    for i in range(sides):
        a = math.radians(rotation + i * 360.0 / sides)
        pts.append(node(cx + radius * math.cos(a), cy + radius * math.sin(a)))
    return [{"nodes": pts, "closed": True}]


# --------------------------------------------------------------------------
# segment helpers
# --------------------------------------------------------------------------

def iter_segments(sub):
    """Yield (p0, c1, c2, p3, is_line) for every segment of a subpath."""
    nodes = sub["nodes"]
    n = len(nodes)
    if n < 2:
        return
    last = n if sub.get("closed") else n - 1
    for i in range(last):
        a = nodes[i]
        b = nodes[(i + 1) % n]
        p0 = (a["x"], a["y"])
        p1 = (a["ox"], a["oy"])
        p2 = (b["ix"], b["iy"])
        p3 = (b["x"], b["y"])
        is_line = (
            abs(p1[0] - p0[0]) < 1e-9 and abs(p1[1] - p0[1]) < 1e-9
            and abs(p2[0] - p3[0]) < 1e-9 and abs(p2[1] - p3[1]) < 1e-9
        )
        yield p0, p1, p2, p3, is_line


def _cubic_flat_enough(p0, p1, p2, p3, tol):
    # distance of control points from the chord, measured by area / base
    dx, dy = p3[0] - p0[0], p3[1] - p0[1]
    base = math.hypot(dx, dy)
    d1 = abs((p1[0] - p0[0]) * dy - (p1[1] - p0[1]) * dx)
    d2 = abs((p2[0] - p0[0]) * dy - (p2[1] - p0[1]) * dx)
    if base < 1e-12:
        return max(math.hypot(p1[0] - p0[0], p1[1] - p0[1]),
                   math.hypot(p2[0] - p0[0], p2[1] - p0[1])) < tol
    return max(d1, d2) / base < tol


def _split_cubic(p0, p1, p2, p3):
    def mid(a, b):
        return ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
    a = mid(p0, p1)
    b = mid(p1, p2)
    c = mid(p2, p3)
    d = mid(a, b)
    e = mid(b, c)
    f = mid(d, e)
    return (p0, a, d, f), (f, e, c, p3)


def flatten_cubic(p0, p1, p2, p3, tol=0.05, out=None, depth=0):
    if out is None:
        out = []
    if depth >= 16 or _cubic_flat_enough(p0, p1, p2, p3, tol):
        out.append(p3)
        return out
    left, right = _split_cubic(p0, p1, p2, p3)
    flatten_cubic(*left, tol, out, depth + 1)
    flatten_cubic(*right, tol, out, depth + 1)
    return out


def flatten_subpath(sub, tol=0.05):
    """Return the subpath as a list of (x, y) points (no repeated end point)."""
    nodes = sub["nodes"]
    if not nodes:
        return []
    pts = [(nodes[0]["x"], nodes[0]["y"])]
    for p0, p1, p2, p3, is_line in iter_segments(sub):
        if is_line:
            pts.append(p3)
        else:
            flatten_cubic(p0, p1, p2, p3, tol, pts)
    return pts


def dedupe_points(pts, eps=1e-6):
    out = []
    for p in pts:
        if not out or abs(p[0] - out[-1][0]) > eps or abs(p[1] - out[-1][1]) > eps:
            out.append(p)
    return out


def closed_ring(sub, tol=0.05):
    """Flatten a subpath to a closed ring (first point repeated at the end)."""
    pts = dedupe_points(flatten_subpath(sub, tol))
    if len(pts) > 1 and abs(pts[0][0] - pts[-1][0]) < 1e-6 and abs(pts[0][1] - pts[-1][1]) < 1e-6:
        pts.pop()
    if len(pts) < 3:
        return None
    return pts + [pts[0]]


# --------------------------------------------------------------------------
# transforms / measurement
# --------------------------------------------------------------------------

def map_subpaths(subpaths, fn):
    out = []
    for sub in subpaths:
        nodes = []
        for nd in sub["nodes"]:
            x, y = fn(nd["x"], nd["y"])
            ix, iy = fn(nd["ix"], nd["iy"])
            ox, oy = fn(nd["ox"], nd["oy"])
            nodes.append({"x": x, "y": y, "ix": ix, "iy": iy, "ox": ox, "oy": oy, "s": nd.get("s", False)})
        out.append({"nodes": nodes, "closed": sub.get("closed", False)})
    return out


def translate_subpaths(subpaths, dx, dy):
    return map_subpaths(subpaths, lambda x, y: (x + dx, y + dy))


def rotate_subpaths(subpaths, angle_deg, cx, cy):
    a = math.radians(angle_deg)
    ca, sa = math.cos(a), math.sin(a)

    def fn(x, y):
        dx, dy = x - cx, y - cy
        return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)
    return map_subpaths(subpaths, fn)


def scale_subpaths(subpaths, sx, sy, cx, cy):
    return map_subpaths(subpaths, lambda x, y: (cx + (x - cx) * sx, cy + (y - cy) * sy))


def subpaths_bbox(subpaths, tol=0.05):
    """Return (minx, miny, maxx, maxy) or None for empty input."""
    minx = miny = float("inf")
    maxx = maxy = float("-inf")
    for sub in subpaths:
        for x, y in flatten_subpath(sub, tol):
            if x < minx:
                minx = x
            if x > maxx:
                maxx = x
            if y < miny:
                miny = y
            if y > maxy:
                maxy = y
    if minx == float("inf"):
        return None
    return minx, miny, maxx, maxy


def shape_bbox(shape):
    return subpaths_bbox(shape.get("subpaths", []))


def translate_shape(shape, dx, dy):
    shape["subpaths"] = translate_subpaths(shape["subpaths"], dx, dy)
    if shape.get("type") == "text":
        shape["x"] = shape.get("x", 0.0) + dx
        shape["y"] = shape.get("y", 0.0) + dy


def clone_shape(shape, new_ids=True):
    s = copy.deepcopy(shape)
    if new_ids:
        s["id"] = new_id(shape.get("type", "s")[0])
    return s


def reverse_subpath(sub):
    nodes = list(reversed(sub["nodes"]))
    out = []
    for nd in nodes:
        out.append({
            "x": nd["x"], "y": nd["y"],
            "ix": nd["ox"], "iy": nd["oy"],
            "ox": nd["ix"], "oy": nd["iy"],
            "s": nd.get("s", False),
        })
    return {"nodes": out, "closed": sub.get("closed", False)}


def subpath_from_points(points, closed=True):
    pts = dedupe_points([(float(x), float(y)) for x, y in points])
    if closed and len(pts) > 1 and abs(pts[0][0] - pts[-1][0]) < 1e-6 and abs(pts[0][1] - pts[-1][1]) < 1e-6:
        pts.pop()
    return {"nodes": [node(x, y) for x, y in pts], "closed": bool(closed)}


def subpaths_from_polylines(polylines):
    """Convert list of (points, closed) into subpaths (used by SVG import)."""
    return [subpath_from_points(pts, closed) for pts, closed in polylines]
