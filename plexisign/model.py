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
    "weed_border": False,
    "weed_margin": 5.0,
    "weed_lines_h": False,
    "weed_lines_v": False,
    "cut_passes": 1,
    "tile_enabled": False,
    "tile_w": 0.0,
    "tile_h": 0.0,
    "tile_overlap": 10.0,
    "tile_border": True,
    "tile_gap": 20.0,
    "tile_mode": "stack",
    "tile_index": 1,
    "blade_offset": 0.0,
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

def rect_subpaths(x, y, w, h, radius=0.0):
    x, y, w, h = float(x), float(y), float(w), float(h)
    if float(radius) > 0:
        return rounded_rect_subpaths(x, y, w, h, radius)
    return [{
        "nodes": [node(x, y), node(x + w, y), node(x + w, y + h), node(x, y + h)],
        "closed": True,
    }]


def rounded_rect_subpaths(x, y, w, h, radius):
    """Build a rectangle whose corners are rounded with the given radius."""
    x, y, w, h = float(x), float(y), float(w), float(h)
    if w < 0:
        x += w
        w = -w
    if h < 0:
        y += h
        h = -h
    return rounded_rect_from_corners(
        [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], radius)


def rounded_rect_from_corners(corners, radius):
    """Round the four corners of a rectangle given in clockwise order."""
    pts = [(float(px), float(py)) for px, py in corners]
    if len(pts) != 4:
        return []
    edge_lengths = [
        math.hypot(pts[(i + 1) % 4][0] - pts[i][0],
                   pts[(i + 1) % 4][1] - pts[i][1])
        for i in range(4)
    ]
    max_r = min(edge_lengths) / 2.0
    r = max(0.0, min(float(radius), max_r))
    if r <= 1e-9:
        return [{"nodes": [node(px, py) for px, py in pts], "closed": True}]
    nodes = []
    for i in range(4):
        cur = pts[i]
        nxt = pts[(i + 1) % 4]
        ex, ey = nxt[0] - cur[0], nxt[1] - cur[1]
        edge_len = math.hypot(ex, ey)
        if edge_len < 1e-12:
            return [{"nodes": [node(px, py) for px, py in pts], "closed": True}]
        ux, uy = ex / edge_len, ey / edge_len
        # Tangent point on the outgoing edge from this corner.
        bx, by = cur[0] + ux * r, cur[1] + uy * r
        ix = bx + (cur[0] - bx) * KAPPA
        iy = by + (cur[1] - by) * KAPPA
        nodes.append(node(bx, by, ix=ix, iy=iy))
        # Tangent point on the incoming edge of the next corner.
        ax, ay = nxt[0] - ux * r, nxt[1] - uy * r
        ox = ax + (nxt[0] - ax) * KAPPA
        oy = ay + (nxt[1] - ay) * KAPPA
        nodes.append(node(ax, ay, ox=ox, oy=oy))
    return [{"nodes": nodes, "closed": True}]


def _line_intersection(a, b, c, d):
    ax, ay = a
    bx, by = b
    cx, cy = c
    dx, dy = d
    denom = (ax - bx) * (cy - dy) - (ay - by) * (cx - dx)
    if abs(denom) < 1e-12:
        return None
    px = ((ax * by - ay * bx) * (cx - dx) - (ax - bx) * (cx * dy - cy * dx)) / denom
    py = ((ax * by - ay * bx) * (cy - dy) - (ay - by) * (cx * dy - cy * dx)) / denom
    return px, py


def rect_corners(subpaths):
    """Return the four corner points of a (possibly rounded) rectangle.

    Returns ``None`` when the subpaths do not describe a single closed
    rectangular shape.
    """
    if not subpaths or len(subpaths) != 1:
        return None
    sub = subpaths[0]
    nodes = sub.get("nodes") or []
    if not sub.get("closed"):
        return None
    if len(nodes) == 4:
        pts = [(nd["x"], nd["y"]) for nd in nodes]
    elif len(nodes) == 8:
        # Each rounded corner is the intersection of the tangent lines
        # defined by the outgoing handle of its incoming tangent node and
        # the incoming handle of its outgoing tangent node.
        specs = ((7, 0), (1, 2), (3, 4), (5, 6))
        pts = []
        for a, b in specs:
            na, nb = nodes[a], nodes[b]
            p = _line_intersection(
                (na["x"], na["y"]), (na["ox"], na["oy"]),
                (nb["x"], nb["y"]), (nb["ix"], nb["iy"]))
            if p is None:
                return None
            pts.append(p)
    else:
        return None
    for i in range(4):
        prev = pts[(i - 1) % 4]
        cur = pts[i]
        nxt = pts[(i + 1) % 4]
        v1 = (prev[0] - cur[0], prev[1] - cur[1])
        v2 = (nxt[0] - cur[0], nxt[1] - cur[1])
        l1 = math.hypot(v1[0], v1[1])
        l2 = math.hypot(v2[0], v2[1])
        if l1 < 1e-9 or l2 < 1e-9:
            return None
        if abs(v1[0] * v2[0] + v1[1] * v2[1]) > 1e-6 * l1 * l2:
            return None
    return pts


def rect_corner_radius(subpaths):
    """Best-effort current corner radius of a rounded rectangle."""
    corners = rect_corners(subpaths)
    if corners is None:
        return 0.0
    nodes = subpaths[0]["nodes"]
    if len(nodes) == 8:
        return math.hypot(nodes[0]["x"] - corners[0][0],
                          nodes[0]["y"] - corners[0][1])
    return 0.0


def round_rect_subpaths(subpaths, radius):
    """Re-round an existing rectangular shape to the requested radius."""
    corners = rect_corners(subpaths)
    if corners is None:
        return None
    return rounded_rect_from_corners(corners, radius)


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


def arrow_subpaths(x0, y0, x1, y1, shaft=0.5, head=None):
    """Block arrow filling the box from (x0, y0) to (x1, y1).

    It points from the drag start towards the drag end horizontally (right
    when x1 > x0, left otherwise).  ``shaft`` is the shaft thickness as a
    fraction of the height; ``head`` the head length (default: the smaller of
    the height and 45 % of the length).
    """
    left, right = min(x0, x1), max(x0, x1)
    top, bottom = min(y0, y1), max(y0, y1)
    w, h = right - left, bottom - top
    if head is None:
        head = min(h, w * 0.45)
    head = max(0.0, min(float(head), w))
    cy = (top + bottom) / 2.0
    half = h * max(0.05, min(1.0, float(shaft))) / 2.0
    neck = right - head
    pts = [(left, cy - half), (neck, cy - half), (neck, top), (right, cy),
           (neck, bottom), (neck, cy + half), (left, cy + half)]
    if x1 < x0:  # point left: mirror about the box centre
        cx = (left + right) / 2.0
        pts = [(2 * cx - x, y) for x, y in reversed(pts)]
    return [{"nodes": [node(x, y) for x, y in pts], "closed": True}]


def line_subpaths(x1, y1, x2, y2):
    return [{"nodes": [node(x1, y1), node(x2, y2)], "closed": False}]


def polygon_subpaths(cx, cy, radius, sides=6, rotation=-90.0):
    sides = max(3, int(sides))
    pts = []
    for i in range(sides):
        a = math.radians(rotation + i * 360.0 / sides)
        pts.append(node(cx + radius * math.cos(a), cy + radius * math.sin(a)))
    return [{"nodes": pts, "closed": True}]


def star_subpaths(cx, cy, outer_radius, points=5, inner_ratio=0.5, rotation=-90.0):
    """Build a star with alternating outer and inner vertices."""
    points = max(3, int(points))
    cx, cy, outer_radius = float(cx), float(cy), abs(float(outer_radius))
    ratio = max(0.0, min(1.0, float(inner_ratio)))
    inner_radius = outer_radius * ratio
    pts = []
    for i in range(points * 2):
        angle = math.radians(rotation + i * 180.0 / points)
        radius = outer_radius if i % 2 == 0 else inner_radius
        pts.append(node(cx + radius * math.cos(angle),
                        cy + radius * math.sin(angle)))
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
        pt = shape.get("path_text")
        if pt and pt.get("path"):
            pt["path"] = translate_subpaths(pt["path"], dx, dy)
        if pt and pt.get("arc"):
            pt["arc"] = dict(pt["arc"], cx=pt["arc"]["cx"] + dx, cy=pt["arc"]["cy"] + dy)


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
