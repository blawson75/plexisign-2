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
