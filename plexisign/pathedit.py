"""Point (node) editing operations behind the Path Edit tools.

Everything here works on plain subpath dicts (see :mod:`plexisign.model`) and
node indices, so it can be tested without the UI.  A node's ``s`` flag marks a
smooth point; ``sym`` (default True when ``s`` is set) says whether its two
direction handles are also kept the same length:

* **cusp** — handles move independently (``s`` False)
* **smooth** — handles stay in line but keep their own lengths (``s`` True,
  ``sym`` False)
* **symmetric** — handles stay in line and the same length (``s`` True,
  ``sym`` True)
"""

from __future__ import annotations

import copy
import math

from .model import node, subpaths_bbox

KAPPA_EPS = 1e-9


def _has_in(nd):
    return abs(nd["ix"] - nd["x"]) > KAPPA_EPS or abs(nd["iy"] - nd["y"]) > KAPPA_EPS


def _has_out(nd):
    return abs(nd["ox"] - nd["x"]) > KAPPA_EPS or abs(nd["oy"] - nd["y"]) > KAPPA_EPS


def _neighbours(sub, i):
    nodes = sub["nodes"]
    n = len(nodes)
    closed = bool(sub.get("closed"))
    prev_i = i - 1 if i > 0 else (n - 1 if closed else None)
    next_i = i + 1 if i < n - 1 else (0 if closed else None)
    return prev_i, next_i


def point_type(nd):
    if not nd.get("s"):
        return "cusp"
    return "symmetric" if nd.get("sym", True) else "smooth"


def set_point_type(sub, i, kind):
    """Make node ``i`` a cusp, smooth or symmetric point."""
    nd = sub["nodes"][i]
    if kind == "cusp":
        nd["s"] = False
        nd.pop("sym", None)
        return
    prev_i, next_i = _neighbours(sub, i)
    nodes = sub["nodes"]
    if not (_has_in(nd) or _has_out(nd)):
        # no handles yet: give the point handles along the neighbours' chord
        if prev_i is None or next_i is None:
            nd["s"] = False
            return
        p, q = nodes[prev_i], nodes[next_i]
        tx, ty = q["x"] - p["x"], q["y"] - p["y"]
        tl = math.hypot(tx, ty) or 1.0
        tx, ty = tx / tl, ty / tl
        li = math.hypot(nd["x"] - p["x"], nd["y"] - p["y"]) / 3.0
        lo = math.hypot(q["x"] - nd["x"], q["y"] - nd["y"]) / 3.0
        nd["ix"], nd["iy"] = nd["x"] - tx * li, nd["y"] - ty * li
        nd["ox"], nd["oy"] = nd["x"] + tx * lo, nd["y"] + ty * lo
    # shared direction: average of "out" and the reversed "in" handle
    ax, ay = nd["x"] - nd["ix"], nd["y"] - nd["iy"]
    bx, by = nd["ox"] - nd["x"], nd["oy"] - nd["y"]
    la, lb = math.hypot(ax, ay), math.hypot(bx, by)
    if la < KAPPA_EPS and lb < KAPPA_EPS:
        nd["s"] = False
        return
    dx = (ax / la if la else 0.0) + (bx / lb if lb else 0.0)
    dy = (ay / la if la else 0.0) + (by / lb if lb else 0.0)
    dl = math.hypot(dx, dy)
    if dl < KAPPA_EPS:  # handles pointing back on each other: keep "out"
        dx, dy, dl = bx, by, lb
    dx, dy = dx / dl, dy / dl
    if kind == "symmetric":
        la = lb = (la + lb) / 2.0 if la and lb else max(la, lb)
    else:
        la = la or lb
        lb = lb or la
    nd["ix"], nd["iy"] = nd["x"] - dx * la, nd["y"] - dy * la
    nd["ox"], nd["oy"] = nd["x"] + dx * lb, nd["y"] + dy * lb
    nd["s"] = True
    nd["sym"] = kind == "symmetric"


def segment_indices(sub, selected):
    """Segments (index of their first node) touched by the selected nodes.

    Segments whose two ends are both selected; if there are none, every
    segment next to a selected node.
    """
    n = len(sub["nodes"])
    closed = bool(sub.get("closed"))
    last = n if closed else n - 1
    sel = set(selected)
    both = [i for i in range(last) if i in sel and (i + 1) % n in sel]
    if both:
        return both
    out = set()
    for i in sel:
        if i < last:
            out.add(i)
        if i > 0:
            out.add(i - 1)
        elif closed:
            out.add(n - 1)
    return sorted(out)


def segment_to_line(sub, seg):
    nodes = sub["nodes"]
    a, b = nodes[seg], nodes[(seg + 1) % len(nodes)]
    a["ox"], a["oy"] = a["x"], a["y"]
    b["ix"], b["iy"] = b["x"], b["y"]
    a["s"] = False
    b["s"] = False


def segment_to_curve(sub, seg):
    nodes = sub["nodes"]
    a, b = nodes[seg], nodes[(seg + 1) % len(nodes)]
    if _has_out(a) or _has_in(b):
        return
    a["ox"], a["oy"] = a["x"] + (b["x"] - a["x"]) / 3.0, a["y"] + (b["y"] - a["y"]) / 3.0
    b["ix"], b["iy"] = a["x"] + 2 * (b["x"] - a["x"]) / 3.0, a["y"] + 2 * (b["y"] - a["y"]) / 3.0


def set_start(sub, i):
    """Make node ``i`` the starting point (closed paths rotate; open paths
    can only start at an end, so clicking the far end reverses the path)."""
    nodes = sub["nodes"]
    if sub.get("closed"):
        sub["nodes"] = nodes[i:] + nodes[:i]
        return True
    if i == len(nodes) - 1:
        sub["nodes"] = [{"x": nd["x"], "y": nd["y"], "ix": nd["ox"], "iy": nd["oy"],
                         "ox": nd["ix"], "oy": nd["iy"], "s": nd.get("s", False),
                         **({"sym": nd["sym"]} if "sym" in nd else {})}
                        for nd in reversed(nodes)]
        return True
    return i == 0


def break_at(sub, indices):
    """Cut a subpath open at the given nodes; returns the resulting subpaths."""
    nodes = sub["nodes"]
    n = len(nodes)
    cuts = sorted({i for i in indices if 0 <= i < n})
    if not cuts:
        return [sub]
    if sub.get("closed"):
        # open the loop at the first cut, then cut the rest as an open path
        k = cuts[0]
        start = copy.deepcopy(nodes[k])
        end = copy.deepcopy(nodes[k])
        start["ix"], start["iy"] = start["x"], start["y"]
        end["ox"], end["oy"] = end["x"], end["y"]
        start["s"] = end["s"] = False
        ring = [start] + copy.deepcopy(nodes[k + 1:] + nodes[:k]) + [end]
        rest = [(i - k) % n for i in cuts[1:]]
        return break_at({"nodes": ring, "closed": False}, rest)
    pieces = []
    prev = 0
    for k in cuts:
        if k <= prev or k >= n - 1:
            continue
        pieces.append(nodes[prev:k + 1])
        prev = k
    pieces.append(nodes[prev:])
    out = []
    for piece in pieces:
        piece = copy.deepcopy(piece)
        if len(piece) < 2:
            continue
        piece[0]["ix"], piece[0]["iy"] = piece[0]["x"], piece[0]["y"]
        piece[-1]["ox"], piece[-1]["oy"] = piece[-1]["x"], piece[-1]["y"]
        piece[0]["s"] = piece[-1]["s"] = False
        out.append({"nodes": piece, "closed": False})
    return out


def join_ends(sub_a, end_a, sub_b, end_b, tol=0.01):
    """Join an end of open ``sub_a`` to an end of open ``sub_b``.

    ``end_*`` is ``"start"`` or ``"end"``.  Matching ends closer than ``tol``
    merge into one point; otherwise a straight segment connects them.  When
    both ends belong to the same subpath it is closed.  Returns the joined
    subpath.
    """
    def oriented(sub, end, want):
        nodes = copy.deepcopy(sub["nodes"])
        if (end == "start") == (want == "end"):
            nodes = [{"x": nd["x"], "y": nd["y"], "ix": nd["ox"], "iy": nd["oy"],
                      "ox": nd["ix"], "oy": nd["iy"], "s": nd.get("s", False)}
                     for nd in reversed(nodes)]
        return nodes
    if sub_a is sub_b:
        nodes = copy.deepcopy(sub_a["nodes"])
        first, last = nodes[0], nodes[-1]
        if len(nodes) > 2 and math.hypot(first["x"] - last["x"], first["y"] - last["y"]) <= tol:
            first["ix"], first["iy"] = last["ix"], last["iy"]
            nodes.pop()
        return {"nodes": nodes, "closed": True}
    a = oriented(sub_a, end_a, "end")      # a runs towards the joint
    b = oriented(sub_b, end_b, "start")    # b runs away from it
    tail, head = a[-1], b[0]
    if math.hypot(tail["x"] - head["x"], tail["y"] - head["y"]) <= tol:
        tail["ox"], tail["oy"] = head["ox"], head["oy"]
        b = b[1:]
    return {"nodes": a + b, "closed": False}


def align_nodes(nodes, axis):
    """Line up nodes: ``"h"`` gives them one y (a horizontal row), ``"v"`` one x."""
    if len(nodes) < 2:
        return
    key = "y" if axis == "h" else "x"
    hkeys = ("iy", "oy") if axis == "h" else ("ix", "ox")
    target = sum(nd[key] for nd in nodes) / len(nodes)
    for nd in nodes:
        d = target - nd[key]
        nd[key] += d
        for h in hkeys:
            nd[h] += d


def straighten(sub, only=None, tol_deg=0.5):
    """Remove points in the middle of straight runs (collinear line points).

    ``only`` limits the check to those node indices.  Returns how many
    points were removed.
    """
    removed = 0
    changed = True
    while changed:
        changed = False
        nodes = sub["nodes"]
        n = len(nodes)
        min_nodes = 3 if sub.get("closed") else 2
        for i in range(n):
            if n <= min_nodes:
                break
            if only is not None and i not in only:
                continue
            prev_i, next_i = _neighbours(sub, i)
            if prev_i is None or next_i is None:
                continue
            p, nd, q = nodes[prev_i], nodes[i], nodes[next_i]
            if _has_in(nd) or _has_out(nd) or _has_out(p) or _has_in(q):
                continue
            a = math.atan2(nd["y"] - p["y"], nd["x"] - p["x"])
            b = math.atan2(q["y"] - nd["y"], q["x"] - nd["x"])
            diff = abs((b - a + math.pi) % (2 * math.pi) - math.pi)
            if math.degrees(diff) <= tol_deg:
                nodes.pop(i)
                removed += 1
                if only is not None:
                    only = {j - 1 if j > i else j for j in only if j != i}
                changed = True
                break
    return removed


def round_corner(sub, i, radius):
    """Replace corner ``i`` between two straight segments with a round arc.

    The radius is reduced if the neighbouring segments are too short.
    Returns True if the corner was rounded.
    """
    nodes = sub["nodes"]
    prev_i, next_i = _neighbours(sub, i)
    if prev_i is None or next_i is None or radius <= 0:
        return False
    p, c, q = nodes[prev_i], nodes[i], nodes[next_i]
    if _has_in(c) or _has_out(c) or _has_out(p) or _has_in(q):
        return False
    ux, uy = c["x"] - p["x"], c["y"] - p["y"]
    vx, vy = q["x"] - c["x"], q["y"] - c["y"]
    lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
    if lu < KAPPA_EPS or lv < KAPPA_EPS:
        return False
    ux, uy, vx, vy = ux / lu, uy / lu, vx / lv, vy / lv
    turn = math.acos(max(-1.0, min(1.0, ux * vx + uy * vy)))  # deviation angle
    if turn < math.radians(1) or turn > math.radians(179):
        return False
    d = radius * math.tan(turn / 2.0)
    d = min(d, lu / 2.0, lv / 2.0)
    r = d / math.tan(turn / 2.0)
    h = 4.0 / 3.0 * math.tan(turn / 4.0) * r
    a = node(c["x"] - ux * d, c["y"] - uy * d)
    b = node(c["x"] + vx * d, c["y"] + vy * d)
    a["ox"], a["oy"] = a["x"] + ux * h, a["y"] + uy * h
    b["ix"], b["iy"] = b["x"] - vx * h, b["y"] - vy * h
    nodes[i:i + 1] = [a, b]
    return True


def _line_intersection(p1, p2, p3, p4):
    d = (p2[0] - p1[0]) * (p4[1] - p3[1]) - (p2[1] - p1[1]) * (p4[0] - p3[0])
    if abs(d) < 1e-12:
        return None
    t = ((p3[0] - p1[0]) * (p4[1] - p3[1]) - (p3[1] - p1[1]) * (p4[0] - p3[0])) / d
    return (p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]))


def sharpen_segment(sub, seg):
    """Turn a rounded corner (segment ``seg``) back into a sharp point.

    The straight segments before and after are extended to meet, and the
    rounded segment's two points become that one corner point.
    """
    nodes = sub["nodes"]
    n = len(nodes)
    a_i, b_i = seg, (seg + 1) % n
    prev_i, _ = _neighbours(sub, a_i)
    _, next_i = _neighbours(sub, b_i)
    if prev_i is None or next_i is None or prev_i == b_i or next_i == a_i:
        return False
    p, a, b, q = nodes[prev_i], nodes[a_i], nodes[b_i], nodes[next_i]
    pa = (a["ix"], a["iy"]) if _has_in(a) else (p["x"], p["y"])
    qb = (b["ox"], b["oy"]) if _has_out(b) else (q["x"], q["y"])
    hit = _line_intersection(pa, (a["x"], a["y"]), (b["x"], b["y"]), qb)
    if hit is None:
        return False
    corner = node(*hit)
    if b_i == 0:  # the segment wraps round the end of a closed path
        nodes[a_i] = corner
        nodes.pop(0)
    else:
        nodes[a_i:b_i + 1] = [corner]
    return True


def right_angle_segment(sub, seg):
    """Replace a slanted straight segment with a horizontal + vertical pair."""
    nodes = sub["nodes"]
    a, b = nodes[seg], nodes[(seg + 1) % len(nodes)]
    if _has_out(a) or _has_in(b):
        return False
    if abs(a["x"] - b["x"]) < 1e-9 or abs(a["y"] - b["y"]) < 1e-9:
        return False
    nodes.insert(seg + 1, node(b["x"], a["y"]))
    return True


def smooth_curve(sub, only=None):
    """Fit smooth curves through points (Optimize by curve)."""
    count = 0
    for i in range(len(sub["nodes"])):
        if only is not None and i not in only:
            continue
        prev_i, next_i = _neighbours(sub, i)
        if prev_i is None or next_i is None:
            continue
        nd = sub["nodes"][i]
        nd["ix"], nd["iy"] = nd["x"], nd["y"]
        nd["ox"], nd["oy"] = nd["x"], nd["y"]
        set_point_type(sub, i, "smooth")
        count += 1
    return count


def remove_tiny(subpaths, size):
    """Drop subpaths whose bounding box is smaller than ``size`` both ways."""
    keep = []
    for sub in subpaths:
        bb = subpaths_bbox([sub])
        if bb is None:
            continue
        if bb[2] - bb[0] < size and bb[3] - bb[1] < size:
            continue
        keep.append(sub)
    return keep


# ---------------------------------------------------------------------------
# spans: the stretch of path between two points
# ---------------------------------------------------------------------------

def span(sub, a, b, longer=False):
    """``(start, end, inner)`` for the path between points ``a`` and ``b``.

    ``inner`` lists the point indices strictly between them, walking forward
    from ``start`` to ``end``.  On a closed path the shorter way round is used,
    or the longer way with ``longer``.  An open path has only one way.
    """
    n = len(sub["nodes"])
    if a == b:
        return None
    if not sub.get("closed"):
        start, end = min(a, b), max(a, b)
        return start, end, list(range(start + 1, end))
    fwd = [(a + k) % n for k in range(1, (b - a) % n)]
    back = [(b + k) % n for k in range(1, (a - b) % n)]
    if (len(fwd) <= len(back)) != bool(longer):
        return a, b, fwd
    return b, a, back


def _segment_points(sub, i, steps=24):
    nodes = sub["nodes"]
    a, b = nodes[i], nodes[(i + 1) % len(nodes)]
    p0, p1, p2, p3 = (a["x"], a["y"]), (a["ox"], a["oy"]), (b["ix"], b["iy"]), (b["x"], b["y"])
    out = []
    for k in range(1, steps + 1):
        t = k / steps
        mt = 1 - t
        out.append((mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0] + 3 * mt * t * t * p2[0] + t ** 3 * p3[0],
                    mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1] + 3 * mt * t * t * p2[1] + t ** 3 * p3[1]))
    return out


def span_points(sub, start, end):
    """Sample points along the path from ``start`` to ``end`` (inclusive)."""
    n = len(sub["nodes"])
    pts = [(sub["nodes"][start]["x"], sub["nodes"][start]["y"])]
    i = start
    while i != end:
        pts.extend(_segment_points(sub, i))
        i = (i + 1) % n
    return pts


def _remove_inner(sub, start, end, inner, new_nodes=()):
    """Delete ``inner`` points and put ``new_nodes`` between start and end."""
    nodes = sub["nodes"]
    keep_start, keep_end = nodes[start], nodes[end]
    for i in sorted(inner, reverse=True):
        nodes.pop(i)
    s = nodes.index(keep_start)
    nodes[s + 1:s + 1] = list(new_nodes)
    if sub.get("closed") and nodes.index(keep_end) < s:
        pass  # wrapped span: the new points sit after start, before index 0
    return keep_start, keep_end


def _unit(x, y):
    d = math.hypot(x, y)
    return (x / d, y / d) if d > KAPPA_EPS else (0.0, 0.0)


def fit_curve_span(sub, a, b, longer=False):
    """Optimize by Curve: replace the path between two points with one curve.

    The curve leaves ``start`` and arrives at ``end`` in the directions the
    original path had there; the handle lengths are fitted to the original
    shape by least squares.
    """
    sp = span(sub, a, b, longer)
    if sp is None:
        return False
    start, end, inner = sp
    pts = span_points(sub, start, end)
    if len(pts) < 3:
        return False
    p0, p3 = pts[0], pts[-1]
    t0 = _unit(pts[1][0] - p0[0], pts[1][1] - p0[1])
    t1 = _unit(pts[-2][0] - p3[0], pts[-2][1] - p3[1])
    # chord-length parameters
    d = [0.0]
    for q0, q1 in zip(pts, pts[1:]):
        d.append(d[-1] + math.dist(q0, q1))
    total = d[-1] or 1.0
    u = [v / total for v in d]
    c00 = c01 = c11 = x0 = x1 = 0.0
    for (px, py), t in zip(pts, u):
        b0, b1, b2, b3 = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
        a1 = (t0[0] * b1, t0[1] * b1)
        a2 = (t1[0] * b2, t1[1] * b2)
        c00 += a1[0] * a1[0] + a1[1] * a1[1]
        c01 += a1[0] * a2[0] + a1[1] * a2[1]
        c11 += a2[0] * a2[0] + a2[1] * a2[1]
        rx = px - (p0[0] * (b0 + b1) + p3[0] * (b2 + b3))
        ry = py - (p0[1] * (b0 + b1) + p3[1] * (b2 + b3))
        x0 += a1[0] * rx + a1[1] * ry
        x1 += a2[0] * rx + a2[1] * ry
    det = c00 * c11 - c01 * c01
    chord = math.dist(p0, p3)
    alpha0 = alpha1 = chord / 3.0
    if abs(det) > 1e-12:
        al0, al1 = (x0 * c11 - x1 * c01) / det, (c00 * x1 - c01 * x0) / det
        if al0 > 1e-6 and al1 > 1e-6:
            alpha0, alpha1 = al0, al1
    s_node, e_node = _remove_inner(sub, start, end, inner)
    s_node["ox"], s_node["oy"] = p0[0] + t0[0] * alpha0, p0[1] + t0[1] * alpha0
    e_node["ix"], e_node["iy"] = p3[0] + t1[0] * alpha1, p3[1] + t1[1] * alpha1
    return True


def arc_pieces(cx, cy, r, a0, sweep):
    """Cubic pieces (p0, p1, p2, p3) of a circular arc (angles in radians)."""
    n = max(1, int(math.ceil(abs(sweep) / (math.pi / 2) - 1e-9)))
    step = sweep / n
    k = 4.0 / 3.0 * math.tan(step / 4.0)
    out = []
    for i in range(n):
        t0 = a0 + step * i
        t1 = t0 + step
        p0 = (cx + r * math.cos(t0), cy + r * math.sin(t0))
        p3 = (cx + r * math.cos(t1), cy + r * math.sin(t1))
        p1 = (p0[0] - k * r * math.sin(t0), p0[1] + k * r * math.cos(t0))
        p2 = (p3[0] + k * r * math.sin(t1), p3[1] - k * r * math.cos(t1))
        out.append((p0, p1, p2, p3))
    return out


def _splice_arc(sub, start, end, inner, pieces):
    """Replace the span with the given arc pieces (which run start -> end)."""
    new_nodes = []
    for p0, p1, p2, p3 in pieces[:-1]:
        new_nodes.append(node(p3[0], p3[1]))
    s_node, e_node = _remove_inner(sub, start, end, inner, new_nodes)
    s_node["ox"], s_node["oy"] = pieces[0][1]
    for nd, (prev_piece, next_piece) in zip(new_nodes, zip(pieces, pieces[1:])):
        nd["ix"], nd["iy"] = prev_piece[2]
        nd["ox"], nd["oy"] = next_piece[1]
        nd["s"] = True
        nd["sym"] = True
    e_node["ix"], e_node["iy"] = pieces[-1][2]


def _arc_through(p0, p1, p2):
    """Centre and radius of the circle through three points (None if in line)."""
    ax, ay = p0
    bx, by = p1
    cx, cy = p2
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return None
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay)
          + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx)
          + (cx * cx + cy * cy) * (bx - ax)) / d
    return ux, uy, math.hypot(ax - ux, ay - uy)


def _sweep(cx, cy, p_start, p_end, p_via):
    """Signed sweep from p_start to p_end around (cx, cy) passing p_via."""
    a0 = math.atan2(p_start[1] - cy, p_start[0] - cx)
    a1 = math.atan2(p_end[1] - cy, p_end[0] - cx)
    av = math.atan2(p_via[1] - cy, p_via[0] - cx)
    ccw = (a1 - a0) % (2 * math.pi)
    via = (av - a0) % (2 * math.pi)
    return a0, (ccw if via <= ccw else ccw - 2 * math.pi)


def three_point_arc_span(sub, a, b, longer=False):
    """Optimize by 3-Point Arc: an arc through both points and the middle of
    the original path between them."""
    sp = span(sub, a, b, longer)
    if sp is None:
        return False
    start, end, inner = sp
    pts = span_points(sub, start, end)
    d = [0.0]
    for q0, q1 in zip(pts, pts[1:]):
        d.append(d[-1] + math.dist(q0, q1))
    mid = pts[min(range(len(d)), key=lambda k: abs(d[k] - d[-1] / 2.0))]
    circ = _arc_through(pts[0], mid, pts[-1])
    if circ is None:
        return False
    cx, cy, r = circ
    a0, sweep = _sweep(cx, cy, pts[0], pts[-1], mid)
    _splice_arc(sub, start, end, inner, arc_pieces(cx, cy, r, a0, sweep))
    return True


def smooth_arc_span(sub, a, b, longer=False):
    """Optimize by Smooth Arc: an arc from the first point to the second that
    continues smoothly from the path coming into the first point."""
    sp = span(sub, a, b, longer)
    if sp is None:
        return False
    start, end, inner = sp
    nodes = sub["nodes"]
    s, e = nodes[start], nodes[end]
    prev_i, _ = _neighbours(sub, start)
    if _has_in(s):
        tx, ty = _unit(s["x"] - s["ix"], s["y"] - s["iy"])
    elif prev_i is not None and prev_i != end:
        tx, ty = _unit(s["x"] - nodes[prev_i]["x"], s["y"] - nodes[prev_i]["y"])
    else:  # the path starts here: use the original direction away from it
        pts = span_points(sub, start, end)
        tx, ty = _unit(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
    vx, vy = e["x"] - s["x"], e["y"] - s["y"]
    nx, ny = -ty, tx
    side = vx * nx + vy * ny
    if abs(side) < 1e-9:
        return False  # the second point lies straight ahead: no arc needed
    r = (vx * vx + vy * vy) / (2.0 * side)
    cx, cy = s["x"] + nx * r, s["y"] + ny * r
    a0 = math.atan2(s["y"] - cy, s["x"] - cx)
    a1 = math.atan2(e["y"] - cy, e["x"] - cx)
    # travel in the direction of the tangent
    ccw = (a1 - a0) % (2 * math.pi)
    turning_ccw = (tx * (s["y"] - cy) - ty * (s["x"] - cx)) < 0  # y-down screen
    sweep = ccw if turning_ccw else ccw - 2 * math.pi
    _splice_arc(sub, start, end, inner, arc_pieces(cx, cy, abs(r), a0, sweep))
    return True


def arc_bulge_side(sub, seg):
    """+1 if segment ``seg`` curves to the left of its direction of travel (as
    seen on screen), -1 if to the right; straight segments count as left."""
    nodes = sub["nodes"]
    a, b = nodes[seg], nodes[(seg + 1) % len(nodes)]
    mid = _segment_points(sub, seg, steps=2)[0]
    cx, cy = (a["x"] + b["x"]) / 2.0, (a["y"] + b["y"]) / 2.0
    dx, dy = b["x"] - a["x"], b["y"] - a["y"]
    side = (mid[0] - cx) * dy + (mid[1] - cy) * -dx  # along the screen-left normal
    return -1 if side < -1e-9 else 1


def make_arc_segment(sub, seg, sagitta=None):
    """Convert to Arc: turn one segment into a circular arc on its chord.

    ``sagitta`` is how far the middle of the arc bulges from the chord: positive
    to the left of the direction of travel (as seen on screen), negative to the
    right.  Half the chord gives a half circle; more gives a bigger arc.  With
    ``None`` the segment becomes a half circle on the side it already curved
    towards (left for a straight segment).  A tiny bulge makes it straight.
    """
    nodes = sub["nodes"]
    a, b = nodes[seg], nodes[(seg + 1) % len(nodes)]
    p0, p3 = (a["x"], a["y"]), (b["x"], b["y"])
    chord = math.dist(p0, p3)
    if chord < 1e-9:
        return False
    if sagitta is None:
        sagitta = arc_bulge_side(sub, seg) * chord / 2.0
    if abs(sagitta) < chord * 1e-3:
        segment_to_line(sub, seg)
        return True
    mx, my = (p0[0] + p3[0]) / 2.0, (p0[1] + p3[1]) / 2.0
    dx, dy = (p3[0] - p0[0]) / chord, (p3[1] - p0[1]) / chord
    nx, ny = dy, -dx  # left of the direction of travel on a y-down screen
    via = (mx + nx * sagitta, my + ny * sagitta)
    circ = _arc_through(p0, via, p3)
    if circ is None:
        return False
    cx, cy, r = circ
    a0, sweep = _sweep(cx, cy, p0, p3, via)
    _splice_arc(sub, seg, (seg + 1) % len(nodes), [], arc_pieces(cx, cy, r, a0, sweep))
    return True


# ---------------------------------------------------------------------------
# lengths, angles and alignment
# ---------------------------------------------------------------------------

def segment_length_angle(sub, seg):
    """Straight-line length and angle (degrees, counter-clockwise, y up)."""
    nodes = sub["nodes"]
    a, b = nodes[seg], nodes[(seg + 1) % len(nodes)]
    dx, dy = b["x"] - a["x"], b["y"] - a["y"]
    return math.hypot(dx, dy), math.degrees(math.atan2(-dy, dx))


def apply_length_angle(sub, seg, length=None, angle=None):
    """Move the segment's end point so it has the given length and/or angle."""
    nodes = sub["nodes"]
    a, b = nodes[seg], nodes[(seg + 1) % len(nodes)]
    cur_len, cur_ang = segment_length_angle(sub, seg)
    new_len = cur_len if length is None else max(0.0, float(length))
    new_ang = math.radians(cur_ang if angle is None else float(angle))
    tx = a["x"] + new_len * math.cos(new_ang)
    ty = a["y"] - new_len * math.sin(new_ang)
    dx, dy = tx - b["x"], ty - b["y"]
    if abs(dx) < 1e-12 and abs(dy) < 1e-12:
        return False
    for kx, ky in (("x", "y"), ("ix", "iy"), ("ox", "oy")):
        b[kx] += dx
        b[ky] += dy
    return True


def align_to_line(nodes):
    """Move points onto the line through the two that are farthest apart."""
    if len(nodes) < 3:
        return False
    best = None
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            d = math.hypot(nodes[i]["x"] - nodes[j]["x"], nodes[i]["y"] - nodes[j]["y"])
            if best is None or d > best[0]:
                best = (d, i, j)
    _, i, j = best
    p, q = nodes[i], nodes[j]
    ux, uy = _unit(q["x"] - p["x"], q["y"] - p["y"])
    for nd in nodes:
        t = (nd["x"] - p["x"]) * ux + (nd["y"] - p["y"]) * uy
        dx = p["x"] + ux * t - nd["x"]
        dy = p["y"] + uy * t - nd["y"]
        for kx, ky in (("x", "y"), ("ix", "iy"), ("ox", "oy")):
            nd[kx] += dx
            nd[ky] += dy
    return True
