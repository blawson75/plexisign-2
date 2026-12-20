"""Cutter toolpath generation and plotter output formats.

Output is generated entirely from the document geometry and the settings
below.  Nothing is licensed, gated or tied to a particular vendor's software.
"""

from __future__ import annotations

import math

from .geometry import arc_length, point_in_ring, signed_area
from .model import dedupe_points, flatten_subpath

# unit_mm is the size of one output unit in millimetres.
PROFILES = {
    "hpgl": {
        "name": "Generic HP-GL plotter",
        "kind": "hpgl",
        "ext": "plt",
        "unit_mm": 0.025,
        "decimals": 0,
        "init": ["IN;"],
        "header": ["SP1;", "VS{speed};", "FS{force};"],
        "footer": ["PU;", "SP0;"],
        "speed_range": (1, 60),
        "force_range": (1, 8),
        "speed_hint": "cm/s",
        "note": "Classic HP-GL/2 pen commands (PU/PD), 40 units per mm.",
    },
    "lynx_s60": {
        "name": "Vinyl Express Lynx S-60",
        "kind": "hpgl",
        "ext": "plt",
        "unit_mm": 0.025,
        "decimals": 0,
        "init": ["IN;"],
        "header": ["SP1;", "VS{speed};", "FS{force};"],
        "footer": ["PU;", "SP0;"],
        "speed_range": (1, 60),
        "force_range": (1, 8),
        "speed_hint": "cm/s",
        "serial_defaults": {
            "baud": 9600,
            "data_bits": 8,
            "parity": "none",
            "stop_bits": 1,
            "flow": "none",
        },
        "note": ("Exact-model documentation verifies HP-GL/HP-GL/2 over "
                 "RS-232C and 9600/8/N/1/no-handshake defaults. Output uses "
                 "PlexiSign's conservative generic HP-GL envelope."),
    },
    "roland": {
        "name": "Roland CAMM-1 (RML-1)",
        "kind": "hpgl",
        "ext": "plt",
        "unit_mm": 0.025,
        "decimals": 0,
        "init": ["IN;"],
        "header": ["SP1;", "VS{speed};", "FS{force};"],
        "footer": ["PU;", "SP0;"],
        "speed_range": (1, 60),
        "force_range": (1, 8),
        "speed_hint": "cm/s",
        "note": "RML-1 style HP-GL subset; set the blade force on the cutter too.",
    },
    "graphtec": {
        "name": "Graphtec GP-GL",
        "kind": "hpgl",
        "ext": "plt",
        "unit_mm": 0.025,
        "decimals": 0,
        "init": ["IN;"],
        "header": ["SP1;", "VS{speed};", "FS{force};"],
        "footer": ["PU;", "SP0;"],
        "speed_range": (1, 60),
        "force_range": (1, 38),
        "speed_hint": "cm/s",
        "note": "GP-GL commands in 0.025 mm units. Force range 1-38.",
    },
    "summa": {
        "name": "Summa HP-GL",
        "kind": "hpgl",
        "ext": "plt",
        "unit_mm": 0.025,
        "decimals": 0,
        "init": ["IN;"],
        "header": ["SP1;", "VS{speed};", "FS{force};"],
        "footer": ["PU;", "SP0;"],
        "speed_range": (1, 60),
        "force_range": (1, 8),
        "speed_hint": "cm/s",
        "note": "Standard HP-GL command set used by Summa cutters.",
    },
    "gcode": {
        "name": "G-code (CNC / pen plotter)",
        "kind": "gcode",
        "ext": "gcode",
        "unit_mm": 1.0,
        "decimals": 3,
        "speed_range": (60, 30000),
        "force_range": (0, 10),
        "speed_hint": "mm/min",
        "note": "Metric G21/G90 G-code. Z-0.5 is down, Z3 is up. Speed is feed rate.",
    },
}

DEFAULT_SETTINGS = {"profile": "hpgl", "speed": 25.0, "force": 4, "overcut": 0.0,
                    "sort": True, "unify": True, "origin_x": 0.0, "origin_y": 0.0,
                    "by_color": False}


class CutterError(Exception):
    pass


def shape_cut_color(shape):
    """The colour a shape is cut in: its fill if visible, else its stroke."""
    fill = shape.get("fill")
    if fill and fill not in ("none", ""):
        return str(fill).lower()
    stroke = shape.get("stroke")
    if stroke and stroke not in ("none", ""):
        return str(stroke).lower()
    return "#000000"


def get_profile(name):
    if name not in PROFILES:
        raise CutterError(f"unknown cutter profile: {name}")
    return PROFILES[name]


def _num(value, decimals=3):
    v = round(float(value), decimals)
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    s = f"{v:.{decimals}f}".rstrip("0").rstrip(".")
    return s


# ---------------------------------------------------------------------------
# Toolpath
# ---------------------------------------------------------------------------

def _reverse(points):
    return [list(p) for p in reversed(points)]


def _rotate_start(points, target):
    """Rotate a closed contour so it starts at the vertex nearest to target."""
    if len(points) < 3:
        return points
    best = 0
    best_d = float("inf")
    tx, ty = target
    for i, p in enumerate(points):
        d = (p[0] - tx) ** 2 + (p[1] - ty) ** 2
        if d < best_d:
            best_d = d
            best = i
    if best == 0:
        return points
    return points[best:] + points[:best]


def build_toolpath(shapes, page, settings=None, tol=0.05):
    """Flatten shapes into ordered cut contours and travel moves.

    Returns a dict with ``contours`` (points in document mm, y down),
    ``travels`` and ``stats``.
    """
    settings = {**DEFAULT_SETTINGS, **(settings or {})}
    page_h = float(page.get("h", 600.0))

    contours = []
    for shape in shapes:
        if not shape.get("visible", True):
            continue
        color = shape_cut_color(shape)
        for sub in shape.get("subpaths", []):
            closed = bool(sub.get("closed"))
            pts = dedupe_points(flatten_subpath(sub, tol))
            if closed and len(pts) > 1 and abs(pts[0][0] - pts[-1][0]) < 1e-6 and abs(pts[0][1] - pts[-1][1]) < 1e-6:
                pts.pop()
            if len(pts) < 2 or (closed and len(pts) < 3):
                continue
            contours.append({"points": [[float(x), float(y)] for x, y in pts],
                             "closed": closed, "color": color})

    if settings.get("unify"):
        closed_rings = []
        for c in contours:
            if c["closed"]:
                pts = [tuple(p) for p in c["points"]]
                closed_rings.append(pts + [pts[0]])
            else:
                closed_rings.append(None)
        for i, c in enumerate(contours):
            if not c["closed"]:
                continue
            px, py = c["points"][0]
            depth = 0
            for j, ring in enumerate(closed_rings):
                if j == i or ring is None:
                    continue
                if point_in_ring(px, py, ring):
                    depth += 1
            area = signed_area(c["points"])
            want_positive = (depth % 2 == 0)  # outer contours clockwise (screen)
            if (area > 0) != want_positive:
                c["points"] = _reverse(c["points"])

    # Group contours into passes.  With colour separation each cut colour is
    # one pass, visited in document order; otherwise everything is one pass.
    by_color = bool(settings.get("by_color", False))
    groups = []
    if by_color:
        index = {}
        for c in contours:
            key = c["color"]
            if key not in index:
                index[key] = len(groups)
                groups.append((key, []))
            groups[index[key]][1].append(c)
    else:
        groups = [(None, contours)]

    cur = [0.0, 0.0]
    travels = []
    ordered = []
    for pass_no, (color, group) in enumerate(groups, start=1):
        if settings.get("sort", True):
            remaining = list(group)
            while remaining:
                best_i = 0
                best_pts = None
                best_key = None
                best_reversed = False
                for i, c in enumerate(remaining):
                    pts = c["points"]
                    if c["closed"]:
                        cand = _rotate_start(pts, cur)
                        rev = False
                    else:
                        ds = math.dist(cur, pts[0])
                        de = math.dist(cur, pts[-1])
                        if de < ds:
                            cand = _reverse(pts)
                            rev = True
                        else:
                            cand = pts
                            rev = False
                    d = math.dist(cur, cand[0])
                    if best_key is None or d < best_key - 1e-9:
                        best_key = d
                        best_i = i
                        best_pts = cand
                        best_reversed = rev
                c = remaining.pop(best_i)
                c = {"points": best_pts, "closed": c["closed"], "reversed": best_reversed,
                     "color": color, "pass": pass_no}
                travel = math.dist(cur, best_pts[0])
                travels.append({"from": list(cur), "to": list(best_pts[0]), "length": travel})
                ordered.append(c)
                cur = best_pts[-1] if not c["closed"] else best_pts[0]
        else:
            for c in group:
                travel = math.dist(cur, c["points"][0])
                travels.append({"from": list(cur), "to": list(c["points"][0]), "length": travel})
                ordered.append({"points": c["points"], "closed": c["closed"], "reversed": False,
                                "color": color, "pass": pass_no})
                cur = c["points"][-1] if not c["closed"] else c["points"][0]

    cut_len = 0.0
    travel_len = 0.0
    point_count = 0
    result = []
    color_stats = {}
    for idx, c in enumerate(ordered):
        pts = c["points"]
        length = arc_length(pts, c["closed"])
        cut_len += length
        point_count += len(pts)
        entry = {
            "order": idx + 1,
            "points": pts,
            "closed": c["closed"],
            "length": length,
            "color": c["color"],
            "pass": c["pass"],
        }
        result.append(entry)
        if by_color:
            st = color_stats.setdefault((c["pass"], c["color"]),
                                        {"pass": c["pass"], "color": c["color"], "contours": 0,
                                         "cut_length_mm": 0.0})
            st["contours"] += 1
            st["cut_length_mm"] += length
    for t in travels:
        travel_len += t["length"]
    colors = [{"pass": st["pass"], "color": st["color"], "contours": st["contours"],
               "cut_length_mm": round(st["cut_length_mm"], 2)}
              for _, st in sorted(color_stats.items())]

    est_seconds = cut_len / 80.0 + travel_len / 200.0 + 0.2 * len(result)
    return {
        "contours": result,
        "travels": travels,
        "page": {"w": float(page.get("w", 600.0)), "h": page_h},
        "stats": {
            "contours": len(result),
            "points": point_count,
            "cut_length_mm": round(cut_len, 2),
            "travel_length_mm": round(travel_len, 2),
            "estimated_seconds": round(est_seconds, 1),
            "passes": len(groups),
            "colors": colors if by_color else [],
        },
    }


def extend_overcut(points, closed, overcut):
    """Extend the end of a closed contour past its start point."""
    if not closed or overcut <= 0 or len(points) < 2:
        return [list(p) for p in points]
    loop = [list(p) for p in points] + [list(points[0])]
    out = [list(p) for p in loop]
    remaining = float(overcut)
    i = 1
    while remaining > 1e-9 and i < len(loop):
        a, b = loop[i - 1], loop[i]
        seg = math.dist(a, b)
        if seg < 1e-12:
            i += 1
            continue
        if remaining <= seg:
            t = remaining / seg
            out.append([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t])
            remaining = 0.0
            break
        remaining -= seg
        if i + 1 < len(loop):
            out.append(list(loop[i]))
        i += 1
    return out


# ---------------------------------------------------------------------------
# Output generators
# ---------------------------------------------------------------------------

def _format_cmd(template, settings):
    return template.format(
        speed=_num(settings.get("speed", 25)),
        force=_num(settings.get("force", 4)),
    )


def _hpgl_coord(x, y, page_h, settings, prof):
    factor = 1.0 / prof["unit_mm"]
    ox = float(settings.get("origin_x", 0.0))
    oy = float(settings.get("origin_y", 0.0))
    px = (x + ox) * factor
    py = (page_h - y + oy) * factor
    return f"{int(round(px))},{int(round(py))}"


def generate_hpgl(toolpath, page, settings=None, profile="hpgl"):
    prof = get_profile(profile)
    settings = {**DEFAULT_SETTINGS, **(settings or {})}
    page_h = float(page.get("h", 600.0))
    overcut = float(settings.get("overcut", 0.0))
    lines = []
    lines.extend(prof["init"])
    lines.extend(_format_cmd(t, settings) for t in prof["header"])
    by_color = bool(settings.get("by_color", False))
    passes = int((toolpath.get("stats") or {}).get("passes", 1) or 1)
    cur_pen = 1
    for contour in toolpath.get("contours", []):
        if by_color and passes > 1:
            pen = min(max(1, int(contour.get("pass", 1))), 8)
            if pen != cur_pen:
                lines.append(f"SP{pen};")
                cur_pen = pen
        pts = extend_overcut(contour["points"], contour["closed"], overcut)
        if len(pts) < 2:
            continue
        first = _hpgl_coord(pts[0][0], pts[0][1], page_h, settings, prof)
        rest = [_hpgl_coord(x, y, page_h, settings, prof) for x, y in pts[1:]]
        line = f"PU{first};PD" + ",".join(rest) + ";" if rest else f"PU{first};"
        lines.append(line)
    lines.extend(prof["footer"])
    return "\n".join(lines) + "\n"


def generate_gcode(toolpath, page, settings=None, profile="gcode"):
    settings = {**DEFAULT_SETTINGS, **(settings or {})}
    page_h = float(page.get("h", 600.0))
    overcut = float(settings.get("overcut", 0.0))
    ox = float(settings.get("origin_x", 0.0))
    oy = float(settings.get("origin_y", 0.0))
    feed = _num(settings.get("speed", 1200), 3)

    def xy(x, y):
        return f"X{x + ox:.3f} Y{page_h - y + oy:.3f}"

    lines = [
        "G21 ; millimetres",
        "G90 ; absolute positioning",
        "G0 Z3.000 ; pen up",
    ]
    by_color = bool(settings.get("by_color", False))
    passes = int((toolpath.get("stats") or {}).get("passes", 1) or 1)
    cur_pass = 0
    for contour in toolpath.get("contours", []):
        pass_no = int(contour.get("pass", 1))
        if by_color and passes > 1 and pass_no != cur_pass:
            colour = contour.get("color") or "#000000"
            if pass_no > 1:
                lines.append(f"M0 ; change to colour {colour} (pass {pass_no}/{passes})")
            else:
                lines.append(f"; pass 1/{passes} colour {colour}")
            cur_pass = pass_no
        pts = extend_overcut(contour["points"], contour["closed"], overcut)
        if len(pts) < 2:
            continue
        lines.append("G0 " + xy(*pts[0]))
        lines.append("G1 Z-0.500 ; pen down")
        for i, (x, y) in enumerate(pts[1:]):
            lines.append("G1 " + xy(x, y) + (f" F{feed}" if i == 0 else ""))
        lines.append("G0 Z3.000 ; pen up")
    lines.append("M2")
    return "\n".join(lines) + "\n"


def generate_output(toolpath, page, settings=None):
    settings = {**DEFAULT_SETTINGS, **(settings or {})}
    prof = get_profile(settings.get("profile", "hpgl"))
    if prof["kind"] == "gcode":
        return generate_gcode(toolpath, page, settings, settings["profile"])
    return generate_hpgl(toolpath, page, settings, settings["profile"])


def suggested_filename(settings=None):
    settings = {**DEFAULT_SETTINGS, **(settings or {})}
    ext = get_profile(settings.get("profile", "hpgl"))["ext"]
    return f"plexisign-cut.{ext}"
