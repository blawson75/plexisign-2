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
        "init": ["IN;", "PA;"],
        "header": ["SP1;", "VS{speed};", "FS{force};"],
        "footer": ["PU;", "SP0;"],
        "speed_range": (1, 60),
        "force_range": (1, 8),
        "speed_hint": "cm/s",
        "size_query": "OH;",
        "margin_left_mm": 0.0,
        "margin_right_mm": 0.0,
        "note": "Classic HP-GL/2 pen commands (PU/PD), 40 units per mm.",
    },
    "lynx_s60": {
        "name": "Vinyl Express Lynx S-60",
        "kind": "hpgl",
        "ext": "plt",
        "unit_mm": 0.025,
        "decimals": 0,
        "init": ["IN;", "PA;"],
        # GCC cutters use tool 0 (SP0) for the drag-knife blade and express
        # force in grams; SP1 selects a pen/tangential tool on some models.
        "header": ["SP0;", "VS{speed};", "FS{force};"],
        "footer": ["PU;", "SP0;"],
        "speed_range": (3, 60),
        "force_range": (10, 300),
        "speed_hint": "cm/s",
        "force_hint": "g",
        "size_query": "OH;",
        # The Lynx reports the distance between its pinch rollers, i.e. the
        # usable cutting width; the preview adds the configured side margins
        # to reconstruct the full substrate width.
        "size_query_between_rollers": True,
        "serial_defaults": {
            "baud": 9600,
            "data_bits": 8,
            "parity": "none",
            "stop_bits": 1,
            "flow": "none",
        },
        "margin_left_mm": 15.0,
        "margin_right_mm": 15.0,
        "note": ("Exact-model documentation verifies HP-GL/HP-GL/2 over "
                 "RS-232C and 9600/8/N/1/no-handshake defaults. Output sends "
                 "IN;PA; so coordinates are absolute, selects the GCC drag "
                 "knife with SP0;, and uses cm/s speed plus force in grams "
                 "(10-300 g). Default track margin is 15 mm per side (manual: "
                 "0.5-15 mm for rolls under 4 m; at least 25 mm for longer "
                 "rolls). Size polling reports the usable width between the "
                 "pinch rollers; the preview adds the left/right margins to "
                 "show the full substrate."),
    },
    "roland": {
        "name": "Roland CAMM-1 (RML-1)",
        "kind": "hpgl",
        "ext": "plt",
        "unit_mm": 0.025,
        "decimals": 0,
        "init": ["IN;", "PA;"],
        "header": ["SP1;", "VS{speed};", "FS{force};"],
        "footer": ["PU;", "SP0;"],
        "speed_range": (1, 60),
        "force_range": (1, 8),
        "speed_hint": "cm/s",
        "size_query": "OH;",
        "margin_left_mm": 13.0,
        "margin_right_mm": 13.0,
        "note": ("RML-1 style HP-GL subset; set the blade force on the cutter too. "
                 "Default track margin is 13 mm per side (CX-24 584 mm max "
                 "cutting width on 610 mm media; manual notes 1 mm inside the "
                 "pinch rollers and 25 mm side margins for long rolls)."),
    },
    "graphtec": {
        "name": "Graphtec GP-GL",
        "kind": "hpgl",
        "ext": "plt",
        "unit_mm": 0.025,
        "decimals": 0,
        "init": ["IN;", "PA;"],
        "header": ["SP1;", "VS{speed};", "FS{force};"],
        "footer": ["PU;", "SP0;"],
        "speed_range": (1, 60),
        "force_range": (1, 38),
        "speed_hint": "cm/s",
        "size_query": "OH;",
        "margin_left_mm": 15.0,
        "margin_right_mm": 15.0,
        "note": ("GP-GL commands in 0.025 mm units. Force range 1-38. "
                 "Default track margin is 15 mm per side (CE6000 normal-mode "
                 "left/right cutting margin)."),
    },
    "summa": {
        "name": "Summa HP-GL",
        "kind": "hpgl",
        "ext": "plt",
        "unit_mm": 0.025,
        "decimals": 0,
        "init": ["IN;", "PA;"],
        "header": ["SP1;", "VS{speed};", "FS{force};"],
        "footer": ["PU;", "SP0;"],
        "speed_range": (1, 60),
        "force_range": (1, 8),
        "speed_hint": "cm/s",
        "size_query": "OH;",
        "margin_left_mm": 25.0,
        "margin_right_mm": 25.0,
        "note": ("Standard HP-GL command set used by Summa cutters. Default "
                 "track margin is 25 mm per side (S Class 2 minimum left/right "
                 "pinch-roller margin)."),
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
        "size_query": None,
        "margin_left_mm": 0.0,
        "margin_right_mm": 0.0,
        "note": "Metric G21/G90 G-code. Z-0.5 is down, Z3 is up. Speed is feed rate.",
    },
}

DEFAULT_SETTINGS = {
    "profile": "hpgl", "speed": 25.0, "force": 4, "overcut": 0.0,
    "sort": True, "unify": True, "origin_x": 0.0, "origin_y": 0.0,
    "by_color": False,
    # Production / substrate preview settings.  None means "inherit the
    # design page" (or the artwork's bounding-box origin) for compatibility
    # with projects created before the cutter preview existed.
    "media_w": None, "media_h": None,
    # None inherits the cutter profile's roller/track margin on each side.
    "media_margin_left": None, "media_margin_right": None,
    "job_rotate": 0, "job_mirror_h": False, "job_mirror_v": False,
    "job_scale": 1.0, "job_x": None, "job_y": None,
    "copies": 1, "copy_spacing_x": 0.0, "copy_spacing_y": 0.0,
    # Weeding aids and repeated cutting.
    "weed_border": False, "weed_margin": 5.0,
    "weed_lines_h": False, "weed_lines_v": False,
    "cut_passes": 1,
    # Tiling / paneling for jobs larger than the media.  0 width means the
    # usable media width; 0 length means no limit along the roll.
    "tile_enabled": False, "tile_w": 0.0, "tile_h": 0.0, "tile_overlap": 10.0,
    "tile_border": True, "tile_gap": 20.0, "tile_mode": "stack", "tile_index": 1,
    # Drag-knife offset compensation (0 = off; most cutters do this themselves).
    "blade_offset": 0.0,
}

TILE_EDGE_PAD = 5.0  # border clearance around the outside of a tiled job (mm)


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


def _merge_intervals(intervals):
    merged = []
    for lo, hi in sorted(intervals):
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return merged


def weed_contours(contours, margin=5.0, border=True, lines_h=False, lines_v=False,
                  min_gap=0.2):
    """Weeding aids for one colour's contours.

    ``border``  a rectangle ``margin`` mm outside everything
    ``lines_h`` horizontal weed lines through every gap that runs right
                across the job between rows of artwork (never touching it)
    ``lines_v`` vertical weed lines between columns / characters
    Lines run out to the border's edges.  Returns open/closed contour dicts.
    """
    pts = [p for c in contours for p in c["points"]]
    if not pts:
        return []
    margin = max(0.0, float(margin))
    x0 = min(p[0] for p in pts) - margin
    y0 = min(p[1] for p in pts) - margin
    x1 = max(p[0] for p in pts) + margin
    y1 = max(p[1] for p in pts) + margin
    boxes = []
    for c in contours:
        xs = [p[0] for p in c["points"]]
        ys = [p[1] for p in c["points"]]
        boxes.append((min(xs), min(ys), max(xs), max(ys)))
    out = []

    def gaps(intervals):
        merged = _merge_intervals(intervals)
        for (_, a_hi), (b_lo, _) in zip(merged, merged[1:]):
            if b_lo - a_hi >= min_gap:
                yield (a_hi + b_lo) / 2.0

    if lines_h:
        for y in gaps([(b[1], b[3]) for b in boxes]):
            out.append({"points": [[x0, y], [x1, y]], "closed": False, "weed": True})
    if lines_v:
        for x in gaps([(b[0], b[2]) for b in boxes]):
            out.append({"points": [[x, y0], [x, y1]], "closed": False, "weed": True})
    if border:
        out.append({"points": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
                    "closed": True, "weed": True})
    return out


def tile_rects(bbox, tile_w, tile_h=0.0, overlap=0.0):
    """Panel rectangles covering ``bbox``: ``[(row, col, (x0, y0, x1, y1)), ...]``.

    Panels are at most ``tile_w`` × ``tile_h`` (``tile_h`` <= 0 means one row)
    and neighbouring panels overlap by ``overlap``.  The last panel in each
    direction is shortened to end at the bbox edge.
    """
    x0, y0, x1, y1 = bbox

    def spans(lo, hi, size):
        if size <= 0 or hi - lo <= size + 1e-9:
            return [(lo, hi)]
        step = max(1.0, size - max(0.0, overlap))
        out = []
        a = lo
        while True:
            b = min(a + size, hi)
            out.append((a, b))
            if b >= hi - 1e-9:
                return out
            a += step

    rects = []
    for r, (ya, yb) in enumerate(spans(y0, y1, tile_h)):
        for c, (xa, xb) in enumerate(spans(x0, x1, tile_w)):
            rects.append((r, c, (xa, ya, xb, yb)))
    return rects


def clip_contour(contour, rect):
    """Parts of a contour inside ``rect`` as contour dicts (open where cut)."""
    from shapely.geometry import LineString, box
    from shapely.ops import linemerge
    pts = contour["points"]
    closed = bool(contour.get("closed"))
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    eps = 1e-9
    if (min(xs) >= rect[0] - eps and max(xs) <= rect[2] + eps
            and min(ys) >= rect[1] - eps and max(ys) <= rect[3] + eps):
        return [dict(contour)]
    if (max(xs) < rect[0] or min(xs) > rect[2] or max(ys) < rect[1] or min(ys) > rect[3]):
        return []
    coords = [tuple(p) for p in pts] + ([tuple(pts[0])] if closed else [])
    inter = LineString(coords).intersection(box(*rect))
    if inter.is_empty:
        return []
    lines = [g for g in getattr(inter, "geoms", [inter]) if g.geom_type == "LineString"]
    if not lines:
        return []
    merged = linemerge(lines) if len(lines) > 1 else lines[0]
    out = []
    for g in getattr(merged, "geoms", [merged]):
        cpts = [list(p) for p in dedupe_points([(float(x), float(y)) for x, y in g.coords])]
        if len(cpts) < 2 or arc_length(cpts, False) < 1e-6:
            continue
        item = dict(contour)
        item["points"] = cpts
        item["closed"] = False
        out.append(item)
    return out


def _tile_layout(contours, settings, usable, anchor_y):
    """Split substrate contours into panels; return (contours, tiles)."""
    bbox = _contours_bbox(contours)
    if bbox is None:
        return contours, []
    tile_w = _finite_float(settings.get("tile_w"), 0.0) or 0.0
    if tile_w <= 0:
        tile_w = float(usable["w"])
    tile_h = max(0.0, _finite_float(settings.get("tile_h"), 0.0) or 0.0)
    overlap = max(0.0, _finite_float(settings.get("tile_overlap"), 0.0) or 0.0)
    gap = max(0.0, _finite_float(settings.get("tile_gap"), 0.0) or 0.0)
    border = bool(settings.get("tile_border", True))
    pad = TILE_EDGE_PAD if border else 0.0
    rects = tile_rects(bbox, tile_w - 2 * pad if tile_w > 2 * pad + 1 else tile_w,
                       tile_h - 2 * pad if tile_h > 2 * pad + 1 else tile_h, overlap)
    n_rows = 1 + max(r for r, _, _ in rects)
    n_cols = 1 + max(c for _, c, _ in rects)
    mode = settings.get("tile_mode", "stack")
    try:
        only = int(settings.get("tile_index", 1) or 1)
    except (TypeError, ValueError):
        only = 1
    only = max(1, min(len(rects), only))
    # Panels start at the left margin and never above the media's leading edge.
    anchor_y = max(float(anchor_y), float(usable.get("y", 0.0)))
    out = []
    tiles = []
    y_cursor = anchor_y
    for index, (row, col, rect) in enumerate(rects, start=1):
        # the panel's own cut edge: exact at seams, padded on the outside
        edge = (rect[0] - (pad if col == 0 else 0.0), rect[1] - (pad if row == 0 else 0.0),
                rect[2] + (pad if col == n_cols - 1 else 0.0),
                rect[3] + (pad if row == n_rows - 1 else 0.0))
        info = {"index": index, "row": row + 1, "col": col + 1, "rect": list(rect),
                "edge": list(edge), "w": edge[2] - edge[0], "h": edge[3] - edge[1]}
        tiles.append(info)
        if mode == "single" and index != only:
            continue
        dx = float(usable["x"]) - edge[0]
        dy = (anchor_y if mode == "single" else y_cursor) - edge[1]
        y_cursor += info["h"] + gap
        info["placed"] = [edge[0] + dx, edge[1] + dy, edge[2] + dx, edge[3] + dy]
        pieces = []
        for c in contours:
            pieces.extend(clip_contour(c, rect))
        if border:
            pieces.append({"points": [[edge[0], edge[1]], [edge[2], edge[1]],
                                      [edge[2], edge[3]], [edge[0], edge[3]]],
                           "closed": True, "weed": True, "tile_border": True,
                           "color": contours[0].get("color") if contours else None,
                           "pass": max(int(c.get("pass", 1) or 1) for c in contours)})
        for p in pieces:
            item = dict(p)
            item["points"] = [[x + dx, y + dy] for x, y in p["points"]]
            item["tile"] = index
            out.append(item)
    return out, tiles


def build_toolpath(shapes, page, settings=None, tol=0.05):
    """Flatten shapes into ordered cut contours and travel moves.

    Returns a dict with ``contours`` (points in document mm, y down),
    ``travels`` and ``stats``.
    """
    settings = {**DEFAULT_SETTINGS, **(settings or {})}
    page_h = float(page.get("h", 600.0))

    contours = []
    for shape in shapes:
        if not shape.get("visible", True) or shape.get("type") == "image":
            continue  # bitmaps are reference art and are never cut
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

    weed_on = any(bool(settings.get(k)) for k in ("weed_border", "weed_lines_h", "weed_lines_v"))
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
        if weed_on and group:
            # Weed lines and border are cut last in each pass, after the
            # artwork, so the vinyl stays put while the letters are cut.
            for w in weed_contours(group, settings.get("weed_margin", 5.0),
                                   bool(settings.get("weed_border")),
                                   bool(settings.get("weed_lines_h")),
                                   bool(settings.get("weed_lines_v"))):
                pts = w["points"]
                if not w["closed"] and math.dist(cur, pts[-1]) < math.dist(cur, pts[0]):
                    pts = _reverse(pts)
                elif w["closed"]:
                    pts = _rotate_start(pts, cur)
                ordered.append({"points": pts, "closed": w["closed"], "reversed": False,
                                "color": color,
                                "pass": pass_no, "weed": True})
                cur = pts[-1] if not w["closed"] else pts[0]

    # Multi-pass cutting: cut every contour several times in a row (open
    # paths go back and forth so there is no travel between repeats).
    try:
        repeats = max(1, min(10, int(settings.get("cut_passes", 1) or 1)))
    except (TypeError, ValueError):
        repeats = 1
    if repeats > 1:
        expanded = []
        for c in ordered:
            pts = c["points"]
            for k in range(repeats):
                item = dict(c)
                item["points"] = pts if (c["closed"] or k % 2 == 0) else _reverse(pts)
                item["repeat"] = k + 1
                expanded.append(item)
        ordered = expanded
    travels = []
    cur = [0.0, 0.0]
    for c in ordered:
        pts = c["points"]
        travels.append({"from": list(cur), "to": list(pts[0]), "length": math.dist(cur, pts[0])})
        cur = pts[-1] if not c["closed"] else pts[0]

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
        if c.get("weed"):
            entry["weed"] = True
        if c.get("repeat", 1) > 1:
            entry["repeat"] = c["repeat"]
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


def _finite_float(value, default=None):
    if value is None:
        return default
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def profile_margins(profile):
    """Return a cutter profile's default (left, right) track margin in mm."""
    if isinstance(profile, str):
        profile = get_profile(profile)
    left = _finite_float(profile.get("margin_left_mm"), 0.0)
    right = _finite_float(profile.get("margin_right_mm"), left)
    return max(0.0, float(left or 0.0)), max(0.0, float(right or 0.0))


def side_margins(settings=None):
    """Resolve the left/right roller or track margins for ``settings``.

    A None setting inherits the selected cutter profile's documented margin;
    any non-negative value overrides it for the current document.
    """
    merged = {**DEFAULT_SETTINGS, **(settings or {})}
    try:
        left, right = profile_margins(merged.get("profile", "hpgl"))
    except CutterError:
        left = right = 0.0
    override_left = _finite_float(merged.get("media_margin_left"))
    override_right = _finite_float(merged.get("media_margin_right"))
    if override_left is not None:
        left = override_left
    if override_right is not None:
        right = override_right
    return max(0.0, left), max(0.0, right)


def _normalize_rotation(angle):
    """Clamp a rotation to the nearest 90-degree interval."""
    value = _finite_float(angle, 0.0)
    return int(round(value / 90.0)) * 90 % 360


def _contours_bbox(contours):
    minx = miny = float("inf")
    maxx = maxy = float("-inf")
    for contour in contours:
        for x, y in contour.get("points", []):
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


def _map_job_point(x, y, cx, cy, scale, mirror_h, mirror_v, rotate):
    dx = (float(x) - cx) * scale
    dy = (float(y) - cy) * scale
    if mirror_h:
        dx = -dx
    if mirror_v:
        dy = -dy
    if rotate == 90:
        dx, dy = -dy, dx
    elif rotate == 180:
        dx, dy = -dx, -dy
    elif rotate == 270:
        dx, dy = dy, -dx
    return cx + dx, cy + dy


def apply_job_transform(toolpath, page, settings=None):
    """Return a copy of ``toolpath`` laid out on the production substrate.

    Job rotation, mirroring, scaling, substrate positioning and copies are
    applied in document-space millimetres (y down).  The returned toolpath's
    coordinates are in substrate millimetres and its ``page`` is the
    substrate size, ready for :func:`generate_output` to flip into cutter
    coordinates.  With default settings the input geometry is unchanged.
    """
    settings = {**DEFAULT_SETTINGS, **(settings or {})}
    if toolpath.get("_job_applied"):
        return toolpath

    source_page = page or toolpath.get("page") or {"w": 600.0, "h": 600.0}
    src_w = float(source_page.get("w", 600.0) or 600.0)
    src_h = float(source_page.get("h", 600.0) or 600.0)

    media_w = _finite_float(settings.get("media_w"))
    media_h = _finite_float(settings.get("media_h"))
    media_w = src_w if media_w is None or media_w <= 0 else media_w
    media_h = src_h if media_h is None or media_h <= 0 else media_h
    margin_left, margin_right = side_margins(settings)
    usable = {"x": margin_left, "y": 0.0,
              "w": max(0.0, media_w - margin_left - margin_right),
              "h": media_h}

    rotate = _normalize_rotation(settings.get("job_rotate", 0))
    mirror_h = bool(settings.get("job_mirror_h", False))
    mirror_v = bool(settings.get("job_mirror_v", False))
    scale = _finite_float(settings.get("job_scale", 1.0), 1.0)
    if scale <= 0:
        scale = 1.0

    raw_contours = list(toolpath.get("contours", []))
    raw_bbox = _contours_bbox(raw_contours)

    if raw_bbox is None:
        stats = dict(toolpath.get("stats") or {})
        stats.setdefault("contours", 0)
        stats.setdefault("points", 0)
        stats.setdefault("cut_length_mm", 0.0)
        stats.setdefault("travel_length_mm", 0.0)
        stats.setdefault("estimated_seconds", 0.0)
        stats.setdefault("passes", 1)
        stats.setdefault("colors", [])
        result = dict(toolpath)
        result.update({
            "contours": [],
            "travels": [],
            "page": {"w": media_w, "h": media_h},
            "media": {"w": media_w, "h": media_h},
            "margins": {"left": margin_left, "right": margin_right},
            "usable": usable,
            "source_page": {"w": src_w, "h": src_h},
            "stats": stats,
            "job": {"x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0,
                    "bbox": None, "all_bbox": None,
                    "rotate": rotate, "mirror_h": mirror_h,
                    "mirror_v": mirror_v, "scale": scale,
                    "copies": 1},
            "fits": True,
            "overflow": False,
            "outside_media": False,
            "in_margin": False,
            "_job_applied": True,
        })
        return result

    cx = (raw_bbox[0] + raw_bbox[2]) / 2.0
    cy = (raw_bbox[1] + raw_bbox[3]) / 2.0

    transformed = []
    for contour in raw_contours:
        pts = [_map_job_point(x, y, cx, cy, scale, mirror_h, mirror_v, rotate)
               for x, y in contour.get("points", [])]
        item = dict(contour)
        item["points"] = [[float(x), float(y)] for x, y in pts]
        transformed.append(item)

    moved_bbox = _contours_bbox(transformed)
    job_x = _finite_float(settings.get("job_x"))
    job_y = _finite_float(settings.get("job_y"))
    anchor_x = float(raw_bbox[0]) if job_x is None else job_x
    anchor_y = float(raw_bbox[1]) if job_y is None else job_y
    shift_x = anchor_x - moved_bbox[0]
    shift_y = anchor_y - moved_bbox[1]
    for contour in transformed:
        contour["points"] = [[x + shift_x, y + shift_y] for x, y in contour["points"]]

    placed_bbox = _contours_bbox(transformed)
    job_w = placed_bbox[2] - placed_bbox[0]
    job_h = placed_bbox[3] - placed_bbox[1]

    try:
        copies = max(1, int(settings.get("copies", 1) or 1))
    except (TypeError, ValueError):
        copies = 1
    try:
        spacing_x = max(0.0, float(settings.get("copy_spacing_x", 0.0) or 0.0))
    except (TypeError, ValueError):
        spacing_x = 0.0
    try:
        spacing_y = max(0.0, float(settings.get("copy_spacing_y", 0.0) or 0.0))
    except (TypeError, ValueError):
        spacing_y = 0.0

    offsets = [(0.0, 0.0)]
    if copies > 1:
        step_x = job_w + spacing_x
        step_y = job_h + spacing_y
        cols = 1
        if job_w > 1e-9 and step_x > 1e-9:
            available = media_w - margin_right - anchor_x
            if available > 0:
                cols = int(math.floor((available + spacing_x + 1e-9) / step_x))
            cols = max(1, min(copies, cols))
        for index in range(1, copies):
            col = index % cols
            row = index // cols
            offsets.append((col * step_x, row * step_y))

    final_contours = []
    order = 0
    for copy_index, (ox, oy) in enumerate(offsets):
        for contour in transformed:
            order += 1
            pts = [[x + ox, y + oy] for x, y in contour["points"]]
            closed = bool(contour.get("closed"))
            item = dict(contour)
            item.update({
                "order": order,
                "points": pts,
                "closed": closed,
                "length": arc_length(pts, closed),
                "copy": copy_index + 1,
            })
            final_contours.append(item)

    tiles = []
    if settings.get("tile_enabled") and final_contours:
        final_contours, tiles = _tile_layout(final_contours, settings, usable, anchor_y)
        for order, contour in enumerate(final_contours, start=1):
            contour["order"] = order
            contour["length"] = arc_length(contour["points"], contour["closed"])

    travels = []
    cur = [0.0, 0.0]
    for contour in final_contours:
        pts = contour["points"]
        if not pts:
            continue
        travel = math.dist(cur, pts[0])
        travels.append({"from": list(cur), "to": list(pts[0]), "length": travel})
        cur = list(pts[-1] if not contour["closed"] else pts[0])

    cut_len = sum(c.get("length", 0.0) for c in final_contours)
    travel_len = sum(t.get("length", 0.0) for t in travels)
    point_count = sum(len(c.get("points", [])) for c in final_contours)
    by_color = bool(settings.get("by_color", False))
    passes = int((toolpath.get("stats") or {}).get("passes", 1) or 1)
    colors = []
    if by_color:
        color_stats = {}
        for contour in final_contours:
            key = (int(contour.get("pass", 1) or 1), contour.get("color") or "#000000")
            st = color_stats.setdefault(key, {
                "pass": key[0], "color": key[1], "contours": 0,
                "cut_length_mm": 0.0,
            })
            st["contours"] += 1
            st["cut_length_mm"] += contour.get("length", 0.0)
        colors = [{"pass": st["pass"], "color": st["color"],
                   "contours": st["contours"],
                   "cut_length_mm": round(st["cut_length_mm"], 2)}
                  for _, st in sorted(color_stats.items())]

    all_bbox = _contours_bbox(final_contours)
    outside_media = False
    in_margin = False
    if all_bbox is not None:
        eps = 1e-6
        outside_media = (all_bbox[0] < -eps or all_bbox[1] < -eps
                         or all_bbox[2] > media_w + eps
                         or all_bbox[3] > media_h + eps)
        in_margin = (all_bbox[0] < margin_left - eps
                     or all_bbox[2] > media_w - margin_right + eps)
    overflow = outside_media or in_margin

    stats = dict(toolpath.get("stats") or {})
    stats.update({
        "contours": len(final_contours),
        "points": point_count,
        "cut_length_mm": round(cut_len, 2),
        "travel_length_mm": round(travel_len, 2),
        "estimated_seconds": round(cut_len / 80.0 + travel_len / 200.0
                                   + 0.2 * len(final_contours), 1),
        "passes": passes,
        "colors": colors,
    })

    result = dict(toolpath)
    result.update({
        "contours": final_contours,
        "travels": travels,
        "page": {"w": media_w, "h": media_h},
        "media": {"w": media_w, "h": media_h},
        "margins": {"left": margin_left, "right": margin_right},
        "usable": usable,
        "source_page": {"w": src_w, "h": src_h},
        "stats": stats,
        "job": {
            "x": anchor_x,
            "y": anchor_y,
            "w": job_w,
            "h": job_h,
            "bbox": [anchor_x, anchor_y, anchor_x + job_w, anchor_y + job_h],
            "all_bbox": list(all_bbox) if all_bbox is not None else None,
            "rotate": rotate,
            "mirror_h": mirror_h,
            "mirror_v": mirror_v,
            "scale": scale,
            "copies": copies,
            "spacing_x": spacing_x,
            "spacing_y": spacing_y,
        },
        "fits": not overflow,
        "overflow": overflow,
        "outside_media": outside_media,
        "in_margin": in_margin,
        "tiles": tiles,
        "_job_applied": True,
    })
    if tiles:
        stats["tiles"] = len(tiles)
        if all_bbox is not None:
            result["job"]["bbox"] = list(all_bbox)
    return result


def build_preview(shapes, page, settings=None):
    """Build the production preview: substrate, transformed toolpath and stats."""
    settings = {**DEFAULT_SETTINGS, **(settings or {})}
    raw = build_toolpath(shapes, page, settings)
    toolpath = apply_job_transform(raw, page, settings)
    media = dict(toolpath.get("media") or {"w": float(page.get("w", 600.0)),
                                           "h": float(page.get("h", 600.0))})
    return {
        "toolpath": toolpath,
        "media": media,
        "margins": dict(toolpath.get("margins") or {"left": 0.0, "right": 0.0}),
        "usable": dict(toolpath.get("usable") or {
            "x": 0.0, "y": 0.0, "w": media.get("w", 0.0), "h": media.get("h", 0.0)}),
        "job": dict(toolpath.get("job") or {}),
        "page": dict(toolpath.get("page") or page),
        "stats": toolpath.get("stats") or {},
        "fits": bool(toolpath.get("fits", True)),
        "overflow": bool(toolpath.get("overflow", False)),
        "outside_media": bool(toolpath.get("outside_media", False)),
        "in_margin": bool(toolpath.get("in_margin", False)),
    }


# Friendly alias used by callers that prefer the fuller name.
build_cutter_preview = build_preview


def build_show_me_output(preview_or_toolpath, page, settings=None):
    """Build a pen-up outline of the job's bounding box for cutter alignment."""
    settings = {**DEFAULT_SETTINGS, **(settings or {})}
    source = preview_or_toolpath
    if isinstance(source, dict) and "toolpath" in source:
        source = source["toolpath"]
    if not isinstance(source, dict):
        return None
    if not source.get("_job_applied"):
        source = apply_job_transform(source, page, settings)
    bbox = (source.get("job") or {}).get("all_bbox")
    if not bbox:
        return None
    x0, y0, x1, y1 = [float(v) for v in bbox]
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    prof = get_profile(settings.get("profile", "hpgl"))
    job_page = source.get("page") or page
    if prof["kind"] == "gcode":
        page_h = float(job_page.get("h", 600.0))
        ox = float(settings.get("origin_x", 0.0))
        oy = float(settings.get("origin_y", 0.0))

        def xy(x, y):
            return f"X{x + ox:.3f} Y{page_h - y + oy:.3f}"

        lines = ["G21 ; millimetres", "G90 ; absolute positioning",
                 "G0 Z3.000 ; pen up"]
        for x, y in corners:
            lines.append("G0 " + xy(x, y))
        lines.append("M2")
        return "\n".join(lines) + "\n"
    page_h = float(job_page.get("h", 600.0))
    lines = ["IN;", "SP1;"]
    for x, y in corners:
        lines.append(f"PU{_hpgl_coord(x, y, page_h, settings, prof)};")
    lines.append("SP0;")
    return "\n".join(lines) + "\n"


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


def blade_offset_path(points, closed, offset, min_angle=6.0, arc_step=10.0):
    """Holder path that makes a trailing drag knife cut ``points``.

    The blade tip trails the holder's axis by ``offset``.  Each segment is
    shifted forward by the offset along its own direction, and at corners
    sharper than ``min_angle`` degrees the holder swings around the corner
    point on an arc so the blade turns on the spot.  Closed contours finish
    with the blade turned back to the first segment's direction.
    """
    d = float(offset)
    pts = [list(p) for p in points]
    if closed and pts:
        pts = pts + [list(pts[0])]
    pts = [p for i, p in enumerate(pts) if i == 0 or math.dist(p, pts[i - 1]) > 1e-9]
    if d <= 0 or len(pts) < 2:
        return pts
    dirs = []
    for a, b in zip(pts, pts[1:]):
        L = math.dist(a, b)
        dirs.append(((b[0] - a[0]) / L, (b[1] - a[1]) / L))

    def arc(center, u0, u1):
        a0 = math.atan2(u0[1], u0[0])
        a1 = math.atan2(u1[1], u1[0])
        delta = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
        if abs(math.degrees(delta)) < min_angle:
            return []
        n = max(1, int(math.ceil(abs(math.degrees(delta)) / arc_step)))
        return [[center[0] + d * math.cos(a0 + delta * k / n),
                 center[1] + d * math.sin(a0 + delta * k / n)] for k in range(1, n + 1)]

    out = [[pts[0][0] + d * dirs[0][0], pts[0][1] + d * dirs[0][1]]]
    for i, u in enumerate(dirs):
        end = pts[i + 1]
        out.append([end[0] + d * u[0], end[1] + d * u[1]])
        if i + 1 < len(dirs):
            out.extend(arc(end, u, dirs[i + 1]))
    if closed:
        out.extend(arc(pts[-1], dirs[-1], dirs[0]))
    return out


def _cut_points(contour, settings):
    """Final pen-down points for a contour: overcut, then blade compensation."""
    overcut = float(settings.get("overcut", 0.0))
    pts = extend_overcut(contour["points"], contour["closed"], overcut)
    offset = _finite_float(settings.get("blade_offset"), 0.0) or 0.0
    if offset > 0:
        # overcut already ran past the start, so only close the loop ourselves
        # when there was no overcut
        pts = blade_offset_path(pts, contour["closed"] and overcut <= 0, offset)
    return pts


# ---------------------------------------------------------------------------
# Output generators
# ---------------------------------------------------------------------------

def _format_cmd(template, settings, prof=None):
    speed = float(settings.get("speed", 25))
    force = float(settings.get("force", 4))
    if prof is not None:
        sr = prof.get("speed_range") or (speed, speed)
        fr = prof.get("force_range") or (force, force)
        speed = min(max(speed, float(sr[0])), float(sr[1]))
        force = min(max(force, float(fr[0])), float(fr[1]))
    return template.format(
        speed=_num(speed),
        force=_num(force),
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
    if not toolpath.get("_job_applied"):
        toolpath = apply_job_transform(toolpath, page, settings)
        page = toolpath.get("page", page)
    page_h = float(page.get("h", 600.0))
    lines = []
    lines.extend(prof["init"])
    lines.extend(_format_cmd(t, settings, prof) for t in prof["header"])
    by_color = bool(settings.get("by_color", False))
    passes = int((toolpath.get("stats") or {}).get("passes", 1) or 1)
    cur_pen = 1
    for contour in toolpath.get("contours", []):
        if by_color and passes > 1:
            pen = min(max(1, int(contour.get("pass", 1))), 8)
            if pen != cur_pen:
                lines.append(f"SP{pen};")
                cur_pen = pen
        pts = _cut_points(contour, settings)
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
    if not toolpath.get("_job_applied"):
        toolpath = apply_job_transform(toolpath, page, settings)
        page = toolpath.get("page", page)
    page_h = float(page.get("h", 600.0))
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
        pts = _cut_points(contour, settings)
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
