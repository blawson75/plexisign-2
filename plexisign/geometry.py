"""Area geometry operations (weld, subtract, intersect, offset, simplify).

Curves are flattened to polygons at a fine tolerance, processed with Shapely
and converted back to straight-segment subpaths.  Subpaths of a shape are
combined with the even-odd rule, so holes behave as expected.
"""

from __future__ import annotations

import math

import shapely
from shapely.geometry import GeometryCollection, MultiPolygon, Polygon
from shapely.ops import unary_union

from .model import closed_ring, subpath_from_points

FLATTEN_TOL = 0.05


def _polygons(geom):
    """Extract the polygonal parts of an arbitrary geometry as a list."""
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom] if geom.area > 1e-12 else []
    if isinstance(geom, (MultiPolygon, GeometryCollection)):
        out = []
        for g in geom.geoms:
            out.extend(_polygons(g))
        return out
    return []


def _clean(geom):
    """Repair invalid geometry and return a polygonal geometry (or None)."""
    if geom is None or geom.is_empty:
        return None
    cleaned = shapely.make_valid(geom)
    polys = _polygons(cleaned)
    if not polys:
        return None
    return unary_union(polys)


def evenodd_geometry(subpaths, tol=FLATTEN_TOL):
    """Combine closed subpaths of one shape using the even-odd rule."""
    geom = None
    for sub in subpaths:
        ring = closed_ring(sub, tol)
        if ring is None:
            continue
        try:
            poly = Polygon(ring)
            if not poly.is_valid:
                poly = _clean(poly)
            if poly is None or poly.is_empty:
                continue
        except Exception:
            continue
        geom = poly if geom is None else geom.symmetric_difference(poly)
        geom = _clean(geom)
    return geom


def geometry_to_subpaths(geom, decimals=3, min_edge=1e-4):
    """Convert polygonal geometry to closed, straight-segment subpaths."""
    out = []
    for poly in _polygons(geom):
        rings = [poly.exterior] + list(poly.interiors)
        for ring in rings:
            pts = [(round(x, decimals), round(y, decimals)) for x, y in ring.coords]
            deduped = []
            for p in pts:
                if not deduped or abs(p[0] - deduped[-1][0]) > min_edge or abs(p[1] - deduped[-1][1]) > min_edge:
                    deduped.append(p)
            if len(deduped) > 1 and deduped[0] == deduped[-1]:
                deduped.pop()
            if len(deduped) >= 3:
                out.append(subpath_from_points(deduped, closed=True))
    return out


def boolean_op(op, shape_subpaths, tol=FLATTEN_TOL):
    """Run a boolean operation over a list of shapes (each a subpath list).

    ``weld``      union of all shapes
    ``subtract``  first shape minus the union of the remaining shapes
    ``intersect`` intersection of all shapes
    ``exclude``   exclusive or: areas covered by an odd number of shapes
    """
    geoms = []
    for subpaths in shape_subpaths:
        g = evenodd_geometry(subpaths, tol)
        if g is not None:
            geoms.append(g)
    if not geoms:
        return []
    if op == "weld":
        result = geoms[0]
        for g in geoms[1:]:
            result = _clean(result.union(g))
    elif op == "subtract":
        result = geoms[0]
        for g in geoms[1:]:
            result = _clean(result.difference(g))
            if result is None:
                break
    elif op == "intersect":
        result = geoms[0]
        for g in geoms[1:]:
            result = _clean(result.intersection(g))
            if result is None:
                break
    elif op == "exclude":
        result = geoms[0]
        for g in geoms[1:]:
            result = _clean(result.symmetric_difference(g)) if result is not None else g
    else:
        raise ValueError(f"unknown boolean operation: {op}")
    if result is None:
        return []
    return geometry_to_subpaths(result)


def offset_subpaths(subpaths, distance, join="round", miter_limit=4.0,
                    tol=FLATTEN_TOL, quad_segs=12):
    """Grow (positive) or shrink (negative) a shape's outline."""
    geom = evenodd_geometry(subpaths, tol)
    if geom is None:
        return []
    join_style = {"round": 1, "miter": 2, "bevel": 3}.get(join, 1)
    result = geom.buffer(float(distance), quad_segs=quad_segs,
                         join_style=join_style, mitre_limit=float(miter_limit))
    result = _clean(result)
    if result is None:
        return []
    return geometry_to_subpaths(result)


def shadow_subpaths(shape_subpaths, dx, dy, style="drop", knockout=True,
                    tol=FLATTEN_TOL):
    """Outline of a shadow for one or more shapes (each a subpath list).

    ``drop``  the artwork's silhouette moved by (dx, dy)
    ``block`` the silhouette swept from its original place to (dx, dy),
              giving a solid extruded / 3-D block shadow
    With ``knockout`` the area covered by the artwork itself is removed so
    the shadow vinyl does not sit underneath the letters.
    """
    geoms = [g for g in (evenodd_geometry(s, tol) for s in shape_subpaths) if g is not None]
    if not geoms:
        return []
    base = _clean(unary_union(geoms))
    if base is None:
        return []
    from shapely import affinity
    dist = math.hypot(dx, dy)
    if style == "block" and dist > 1e-9:
        # Exact sweep: the outline at both ends plus every edge dragged
        # along the offset vector (a parallelogram per edge).
        parts = [base, affinity.translate(base, dx, dy)]
        for poly in _polygons(base):
            for ring in [poly.exterior] + list(poly.interiors):
                coords = list(ring.coords)
                for (ax, ay), (bx, by) in zip(coords, coords[1:]):
                    quad = Polygon([(ax, ay), (bx, by), (bx + dx, by + dy), (ax + dx, ay + dy)])
                    if quad.area > 1e-12:
                        parts.append(quad)
        result = _clean(unary_union(parts))
    else:
        result = _clean(affinity.translate(base, dx, dy))
    if result is not None and knockout:
        result = _clean(result.difference(base))
    if result is None:
        return []
    return geometry_to_subpaths(result)


def _open_lines(subpaths, tol):
    from shapely.geometry import LineString
    from .model import dedupe_points, flatten_subpath
    out = []
    for sub in subpaths:
        if sub.get("closed"):
            continue
        pts = dedupe_points(flatten_subpath(sub, tol))
        if len(pts) >= 2:
            out.append((sub, LineString(pts)))
    return out


def _line_parts(geom):
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type == "LineString":
        return [geom] if geom.length > 1e-6 else []
    out = []
    for g in getattr(geom, "geoms", []):
        out.extend(_line_parts(g))
    return out


def _line_subpath(line, decimals=3):
    pts = [(round(x, decimals), round(y, decimals)) for x, y in line.coords]
    return subpath_from_points(pts, closed=False)


def knife_subpaths(subpaths, p0, p1, tol=FLATTEN_TOL):
    """Cut a shape along the segment ``p0``–``p1``.

    Closed areas are split where the segment crosses them completely; open
    paths are split where the segment crosses them.  Returns a list of
    pieces (each a subpath list), or ``None`` when the knife misses.
    """
    from shapely.geometry import LineString
    from shapely.ops import split
    blade = LineString([tuple(p0), tuple(p1)])
    if blade.length < 1e-9:
        return None
    pieces = []
    cut = False
    area = evenodd_geometry(subpaths, tol)
    if area is not None:
        parts = []
        for poly in _polygons(area):
            try:
                res = split(poly, blade)
                got = _polygons(res)
            except Exception:  # noqa: BLE001 - shapely rejects degenerate input
                got = [poly]
            if len(got) > 1:
                cut = True
            parts.extend(got)
        pieces.extend(geometry_to_subpaths(p) for p in parts)
    for _sub, line in _open_lines(subpaths, tol):
        try:
            res = _line_parts(split(line, blade))
        except Exception:  # noqa: BLE001
            res = [line]
        if len(res) > 1:
            cut = True
        pieces.extend([_line_subpath(g)] for g in res)
    pieces = [p for p in pieces if p]
    return pieces if cut else None


def erase_subpaths(subpaths, stroke_points, width, tol=FLATTEN_TOL):
    """Remove a round-ended brush stroke of ``width`` from a shape.

    Returns the remaining subpaths (possibly empty), or ``None`` when the
    stroke does not touch the shape.
    """
    from shapely.geometry import LineString, Point
    pts = [tuple(p) for p in stroke_points]
    if not pts or width <= 0:
        return None
    radius = float(width) / 2.0
    brush = (Point(pts[0]) if len(pts) == 1 else LineString(pts)).buffer(radius, quad_segs=8)
    touched = False
    out = []
    area = evenodd_geometry(subpaths, tol)
    if area is not None:
        if area.intersects(brush):
            touched = True
            rest = _clean(area.difference(brush))
            if rest is not None:
                out.extend(geometry_to_subpaths(rest))
        else:
            out.extend(s for s in subpaths if s.get("closed"))
    for sub, line in _open_lines(subpaths, tol):
        if line.intersects(brush):
            touched = True
            out.extend(_line_subpath(g) for g in _line_parts(line.difference(brush)))
        else:
            out.append(sub)
    return out if touched else None


DISTORT_STYLES = ("arch", "bulge", "pinch", "wave", "flag", "perspective")


def _distort_fn(style, amount, bbox):
    x0, y0, x1, y1 = bbox
    w = max(x1 - x0, 1e-9)
    h = max(y1 - y0, 1e-9)
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    a = float(amount)

    def fn(x, y):
        u = (x - x0) / w          # 0 left .. 1 right
        v = (y - y0) / h          # 0 top .. 1 bottom
        if style == "arch":       # the whole shape bends up (down if negative)
            return x, y - a * h * math.sin(math.pi * u)
        if style == "bulge":      # middle swells vertically
            return x, cy + (y - cy) * (1.0 + a * math.sin(math.pi * u))
        if style == "pinch":      # middle squeezes vertically
            return x, cy + (y - cy) * max(0.02, 1.0 - a * math.sin(math.pi * u))
        if style == "wave":       # one full wave across
            return x, y - a * h * 0.5 * math.sin(2.0 * math.pi * u)
        if style == "flag":       # wave that grows towards the right
            return x, y - a * h * 0.5 * math.sin(2.0 * math.pi * u) * u
        if style == "perspective":  # top narrower than bottom (wider if negative)
            return cx + (x - cx) * max(0.02, 1.0 - a * (1.0 - v)), y
        return x, y
    return fn


def distort_subpaths(subpaths, style, amount, bbox=None, pieces_per_width=48):
    """Warp shapes with an envelope preset; ``amount`` is about -1..1.

    Segments are first split into short cubic pieces so curves keep their
    shape under the non-linear mapping; anchors and handles are then mapped.
    ``bbox`` sets the envelope (default: the subpaths' own bounding box) so
    several shapes can be distorted together.
    """
    from .model import iter_segments, map_subpaths, node, subpaths_bbox
    if bbox is None:
        bbox = subpaths_bbox(subpaths)
    if bbox is None or style not in DISTORT_STYLES or abs(amount) < 1e-12:
        return [dict(s, nodes=[dict(n) for n in s["nodes"]]) for s in subpaths]
    max_len = max(bbox[2] - bbox[0], bbox[3] - bbox[1], 1e-6) / float(pieces_per_width)
    fine = []
    for sub in subpaths:
        nodes = sub.get("nodes") or []
        if len(nodes) < 2:
            continue
        out = [node(nodes[0]["x"], nodes[0]["y"])]
        for p0, p1, p2, p3, is_line in iter_segments(sub):
            if is_line:
                p1 = (p0[0] + (p3[0] - p0[0]) / 3.0, p0[1] + (p3[1] - p0[1]) / 3.0)
                p2 = (p0[0] + 2 * (p3[0] - p0[0]) / 3.0, p0[1] + 2 * (p3[1] - p0[1]) / 3.0)
            approx = (math.dist(p0, p1) + math.dist(p1, p2) + math.dist(p2, p3))
            n = max(1, min(64, int(math.ceil(approx / max_len))))
            seg = (p0, p1, p2, p3)
            for k in range(n, 0, -1):
                if k > 1:
                    left, seg = _split_bezier(seg, 1.0 / k)
                else:
                    left = seg
                q0, q1, q2, q3 = left
                out[-1]["ox"], out[-1]["oy"] = q1
                out.append(node(q3[0], q3[1], ix=q2[0], iy=q2[1]))
        if sub.get("closed") and len(out) > 1 and math.dist(
                (out[0]["x"], out[0]["y"]), (out[-1]["x"], out[-1]["y"])) < 1e-9:
            out[0]["ix"], out[0]["iy"] = out[-1]["ix"], out[-1]["iy"]
            out.pop()
        fine.append({"nodes": out, "closed": bool(sub.get("closed"))})
    return map_subpaths(fine, _distort_fn(style, amount, bbox))


def _split_bezier(seg, t):
    p0, p1, p2, p3 = seg

    def lerp(a, b):
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    a, b, c = lerp(p0, p1), lerp(p1, p2), lerp(p2, p3)
    d, e = lerp(a, b), lerp(b, c)
    f = lerp(d, e)
    return (p0, a, d, f), (f, e, c, p3)


def stripe_subpaths(subpaths, stripe, gap, angle=0.0, tol=FLATTEN_TOL):
    """Cut a shape into parallel stripes ``stripe`` wide with ``gap`` between.

    ``angle`` (degrees, counter-clockwise on screen) turns the stripes;
    0 gives horizontal bands.  Returns the striped outline (empty if the
    shape has no area).
    """
    from shapely import affinity
    from shapely.geometry import box
    area = evenodd_geometry(subpaths, tol)
    stripe, gap = float(stripe), float(gap)
    if area is None or stripe <= 0:
        return []
    if gap <= 0:
        return geometry_to_subpaths(area)
    c = area.centroid
    turned = affinity.rotate(area, angle, origin=c)  # work with horizontal bands
    x0, y0, x1, y1 = turned.bounds
    bands = []
    y = y0
    while y < y1:
        bands.append(box(x0 - 1, y, x1 + 1, min(y + stripe, y1 + 1)))
        y += stripe + gap
    result = _clean(turned.intersection(unary_union(bands)))
    if result is None:
        return []
    return geometry_to_subpaths(affinity.rotate(result, -angle, origin=c))


# Common rhinestone sizes (stone diameter in mm).
RHINESTONE_SIZES = (("SS6", 2.0), ("SS10", 2.8), ("SS12", 3.1), ("SS16", 3.9),
                    ("SS20", 4.7), ("SS30", 6.4))


def rhinestone_centers(subpaths, stone, gap=0.5, mode="outline", tol=FLATTEN_TOL):
    """Stone centre points for a rhinestone template.

    ``mode`` is ``outline`` (one row just inside every outline, evenly
    spaced so loops close neatly), ``fill`` (a honeycomb packed inside) or
    ``both``.  Stones never overlap: neighbours are at least ``stone + gap``
    apart.
    """
    area = evenodd_geometry(subpaths, tol)
    stone, gap = float(stone), max(0.0, float(gap))
    if area is None or stone <= 0:
        return []
    r = stone / 2.0
    pitch = stone + gap
    centers = []
    inner = _clean(area.buffer(-r, quad_segs=8))
    if inner is None:
        c = area.representative_point()
        return [(c.x, c.y)]
    if mode in ("outline", "both"):
        for poly in _polygons(inner):
            for ring in [poly.exterior] + list(poly.interiors):
                n = int(ring.length // pitch)
                if n < 1:
                    p = ring.interpolate(0)
                    centers.append((p.x, p.y))
                    continue
                step = ring.length / n
                for k in range(n):
                    p = ring.interpolate(k * step)
                    centers.append((p.x, p.y))
    if mode in ("fill", "both"):
        region = inner
        if mode == "both":
            region = _clean(inner.buffer(-pitch, quad_segs=8))
        if region is not None:
            from shapely.prepared import prep
            from shapely.geometry import Point
            target = prep(region)
            bx0, by0, bx1, by1 = region.bounds
            row_h = pitch * math.sqrt(3) / 2.0
            row = 0
            y = by0
            while y <= by1 + 1e-9:
                x = bx0 + (pitch / 2.0 if row % 2 else 0.0)
                while x <= bx1 + 1e-9:
                    if target.covers(Point(x, y)):
                        centers.append((x, y))
                    x += pitch
                y += row_h
                row += 1
    return centers


def simplify_subpaths(subpaths, tolerance, tol=FLATTEN_TOL):
    """Reduce node count while keeping the outline within ``tolerance`` mm."""
    geom = evenodd_geometry(subpaths, tol)
    if geom is None:
        return []
    result = geom.simplify(max(0.0, float(tolerance)), preserve_topology=True)
    result = _clean(result)
    if result is None:
        return []
    return geometry_to_subpaths(result)


def point_in_ring(x, y, ring):
    """Ray-casting point-in-polygon for a list of (x, y) with closing point."""
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y):
            xint = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < xint:
                inside = not inside
        j = i
    return inside


def signed_area(points):
    """Shoelace area.  Positive means clockwise on screen (y down)."""
    area = 0.0
    n = len(points)
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return area * 0.5


def arc_length(points, closed=False):
    total = 0.0
    n = len(points)
    for i in range(n - 1):
        total += math.dist(points[i], points[i + 1])
    if closed and n > 2:
        total += math.dist(points[-1], points[0])
    return total
