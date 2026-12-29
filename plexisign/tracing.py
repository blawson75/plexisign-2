"""Flexi-style bitmap tracing: Autotrace, Color Trace, Centerline and Picture Cut.

All four work on an RGB pixel array (``numpy`` uint8, shape h x w x 3) and an
optional region, and return ``TraceOutput`` items whose subpaths are in
*image pixel* coordinates (0, 0 = top-left corner of the picture).  The caller
maps them onto the page with :func:`plexisign.bitmaps.pixel_to_page_fn`.

* **Autotrace** — one outline around every dark (or, reversed, light) object,
  with noise reduction, corner recovery and a tolerance that trades
  closeness for smooth Bezier curves.
* **Color Trace** — posterize to N colours (k-means), skip the background
  colour, and trace each remaining colour as a filled shape of that colour.
* **Centerline** — one line down the middle of strokes (engraving, neon,
  routing), optionally outlining objects wider than a set width.
* **Picture Cut** — slice a photo into horizontal or vertical stripes whose
  width follows the image darkness, joined into groups by weeding tabs.

Regions: trace everything, a rectangle, or the single object under a point.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .model import node, subpath_from_points

NOISE_LEVELS = ("none", "less", "more", "most")
CORNER_LEVELS = ("none", "less", "more", "most")
RESOLUTIONS = ("optimal", "full", "1/2", "1/4", "1/8")


class TraceError(Exception):
    pass


@dataclass
class TraceOutput:
    subpaths: list
    color: str = "#000000"
    name: str = "Trace"
    filled: bool = True


@dataclass
class Posterized:
    palette: list                    # [(r, g, b), ...] sorted by pixel count
    labels: object                   # h x w int array of palette indices
    counts: list
    background: int | None = None    # palette index of the background colour
    scale: float = 1.0               # stored pixels per traced pixel
    mapping: list = field(default_factory=list)  # merges: index -> index


# ---------------------------------------------------------------------------
# pixels
# ---------------------------------------------------------------------------

def qimage_to_rgb(img):
    """QImage -> h x w x 3 uint8 array, transparency composited over white."""
    from PySide6.QtGui import QImage
    img = img.convertToFormat(QImage.Format_RGBA8888)
    w, h = img.width(), img.height()
    buf = np.frombuffer(img.constBits(), dtype=np.uint8, count=img.bytesPerLine() * h)
    arr = buf.reshape(h, img.bytesPerLine())[:, :w * 4].reshape(h, w, 4).astype(np.float32)
    alpha = arr[:, :, 3:4] / 255.0
    rgb = arr[:, :, :3] * alpha + 255.0 * (1.0 - alpha)
    return np.clip(rgb + 0.5, 0, 255).astype(np.uint8)


def resolution_factor(resolution, w, h):
    """How many stored pixels each traced pixel covers."""
    if resolution == "full":
        return 1
    if resolution in ("1/2", "1/4", "1/8"):
        return int(resolution[2:])
    longest = max(w, h)
    f = 1
    while longest / f > 1200:
        f *= 2
    return f


def downsample(rgb, factor):
    if factor <= 1:
        return rgb
    h, w = rgb.shape[:2]
    h2, w2 = max(1, h // factor), max(1, w // factor)
    a = rgb[:h2 * factor, :w2 * factor].astype(np.float32)
    a = a.reshape(h2, factor, w2, factor, 3).mean(axis=(1, 3))
    return np.clip(a + 0.5, 0, 255).astype(np.uint8)


def darkness(rgb):
    """0 (white) .. 1 (black) per pixel."""
    lum = rgb[:, :, 0] * 0.299 + rgb[:, :, 1] * 0.587 + rgb[:, :, 2] * 0.114
    return 1.0 - lum.astype(np.float32) / 255.0


def box_blur(a, passes=1):
    """1-2-1 blur (repeated); edges are clamped."""
    a = a.astype(np.float32)
    for _ in range(max(0, int(passes))):
        p = np.pad(a, [(1, 1), (1, 1)] + [(0, 0)] * (a.ndim - 2), mode="edge")
        a = (p[1:-1, :-2] + 2 * p[1:-1, 1:-1] + p[1:-1, 2:]) * 0.25
        p = np.pad(a, [(1, 1), (1, 1)] + [(0, 0)] * (a.ndim - 2), mode="edge")
        a = (p[:-2, 1:-1] + 2 * p[1:-1, 1:-1] + p[2:, 1:-1]) * 0.25
    return a


def erode(mask, steps=1):
    m = mask.copy()
    for _ in range(max(0, int(steps))):
        p = np.pad(m, 1, constant_values=False)
        out = p[1:-1, 1:-1].copy()
        for dy in (0, 1, 2):
            for dx in (0, 1, 2):
                out &= p[dy:dy + m.shape[0], dx:dx + m.shape[1]]
        m = out
    return m


# ---------------------------------------------------------------------------
# connected components (8-connected), run-length union-find
# ---------------------------------------------------------------------------

def label_components(mask):
    """Return ``(labels, sizes)``: labels 1..n (0 = background), sizes[i]."""
    h, w = mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    parent = [0]

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    runs_prev = []
    all_runs = []
    for r in range(h):
        row = mask[r]
        if not row.any():
            runs_prev = []
            continue
        d = np.diff(np.concatenate(([0], row.view(np.int8), [0])))
        starts = np.flatnonzero(d == 1)
        ends = np.flatnonzero(d == -1) - 1
        runs = []
        j = 0
        for s, e in zip(starts.tolist(), ends.tolist()):
            lab = len(parent)
            parent.append(lab)
            while j < len(runs_prev) and runs_prev[j][1] < s - 1:
                j += 1
            k = j
            while k < len(runs_prev) and runs_prev[k][0] <= e + 1:
                a, b = find(lab), find(runs_prev[k][2])
                if a != b:
                    parent[max(a, b)] = min(a, b)
                k += 1
            runs.append((s, e, lab))
            all_runs.append((r, s, e, lab))
        runs_prev = runs
    remap = {}
    sizes = [0]
    for r, s, e, lab in all_runs:
        root = find(lab)
        if root not in remap:
            remap[root] = len(sizes)
            sizes.append(0)
        idx = remap[root]
        labels[r, s:e + 1] = idx
        sizes[idx] += e - s + 1
    return labels, sizes


def remove_specks(mask, min_area):
    """Drop ink specks and fill pinholes smaller than ``min_area`` pixels."""
    if min_area <= 0:
        return mask
    labels, sizes = label_components(mask)
    small = np.array([s < min_area for s in sizes])
    small[0] = False
    mask = mask & ~small[labels]
    holes, hsizes = label_components(~mask)
    border = set(np.unique(np.concatenate(
        [holes[0], holes[-1], holes[:, 0], holes[:, -1]])).tolist())
    fill = np.array([s < min_area and i not in border for i, s in enumerate(hsizes)])
    fill[0] = False
    return mask | fill[holes]


# ---------------------------------------------------------------------------
# regions
# ---------------------------------------------------------------------------

def region_mask(shape, region):
    """``region``: None / ("all",) / ("rect", x0, y0, x1, y1) / ("point", x, y).

    Coordinates are in traced pixels.  Point regions are resolved later
    (they need the ink mask), so only all / rect are handled here.
    """
    h, w = shape
    m = np.ones((h, w), dtype=bool)
    if region and region[0] == "rect":
        x0, y0, x1, y1 = region[1:]
        xa, xb = sorted((int(math.floor(x0)), int(math.ceil(x1))))
        ya, yb = sorted((int(math.floor(y0)), int(math.ceil(y1))))
        m[:] = False
        m[max(0, ya):max(0, min(h, yb)), max(0, xa):max(0, min(w, xb))] = True
    return m


def object_at(mask, x, y):
    """The connected object of ``mask`` under traced pixel (x, y), with its holes."""
    h, w = mask.shape
    c, r = int(x), int(y)
    if not (0 <= r < h and 0 <= c < w):
        return None
    labels, _ = label_components(mask)
    lab = labels[r, c]
    if lab == 0:
        # clicked a hole or the background: take the object enclosing the click
        ray = labels[r, :c][::-1]
        hits = ray[ray > 0]
        if not hits.size:
            return None
        lab = hits[0]
    return labels == lab


# ---------------------------------------------------------------------------
# contours (marching squares on a smoothed mask) and curve fitting
# ---------------------------------------------------------------------------

def mask_loops(mask, smooth=1):
    """Closed outlines of ``mask`` as point lists in traced pixel coordinates."""
    h, w = mask.shape
    f = box_blur(mask.astype(np.float32), smooth) if smooth else mask.astype(np.float32)
    f = np.pad(f, 1)
    inside = f >= 0.5
    code = (inside[:-1, :-1].astype(np.uint8) << 3) | (inside[:-1, 1:].astype(np.uint8) << 2) \
        | (inside[1:, 1:].astype(np.uint8) << 1) | inside[1:, :-1].astype(np.uint8)
    cells = np.argwhere((code != 0) & (code != 15))
    table = {1: (("l", "b"),), 2: (("b", "r"),), 3: (("l", "r"),), 4: (("t", "r"),),
             6: (("t", "b"),), 7: (("t", "l"),), 8: (("t", "l"),), 9: (("t", "b"),),
             11: (("t", "r"),), 12: (("l", "r"),), 13: (("r", "b"),), 14: (("l", "b"),)}
    adj = {}

    def key(edge, r, c):
        if edge == "t":
            return ("h", r, c)
        if edge == "b":
            return ("h", r + 1, c)
        if edge == "l":
            return ("v", r, c)
        return ("v", r, c + 1)

    for r, c in cells.tolist():
        cd = int(code[r, c])
        if cd in (5, 10):
            centre = (f[r, c] + f[r, c + 1] + f[r + 1, c] + f[r + 1, c + 1]) * 0.25 >= 0.5
            if cd == 5:
                segs = (("t", "l"), ("r", "b")) if centre else (("t", "r"), ("b", "l"))
            else:
                segs = (("t", "r"), ("b", "l")) if centre else (("t", "l"), ("r", "b"))
        else:
            segs = table[cd]
        for e1, e2 in segs:
            k1, k2 = key(e1, r, c), key(e2, r, c)
            adj.setdefault(k1, []).append(k2)
            adj.setdefault(k2, []).append(k1)

    def point(k):
        kind, r, c = k
        if kind == "h":
            s1, s2 = f[r, c], f[r, c + 1]
            x = c + ((0.5 - s1) / (s2 - s1) if s2 != s1 else 0.5)
            return (x - 1.0, r - 1.0)
        s1, s2 = f[r, c], f[r + 1, c]
        y = r + ((0.5 - s1) / (s2 - s1) if s2 != s1 else 0.5)
        return (c - 1.0, y - 1.0)

    used = set()
    loops = []
    for start in adj:
        if start in used:
            continue
        used.add(start)
        loop = [start]
        prev, cur = start, adj[start][0]
        while cur not in used:
            used.add(cur)
            loop.append(cur)
            nxt = [n for n in adj[cur] if n != prev and n not in used]
            if not nxt:
                break
            prev, cur = cur, nxt[0]
        if len(loop) >= 3:
            loops.append([point(k) for k in loop])
    return loops


def _simplify(pts, tol, closed):
    from shapely.geometry import LineString
    if len(pts) < 3 or tol <= 0:
        return list(pts)
    ring = list(pts) + ([pts[0]] if closed else [])
    out = list(LineString(ring).simplify(tol, preserve_topology=False).coords)
    if closed and len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return out


_CORNER_DEG = {"none": 999.0, "less": 75.0, "more": 50.0, "most": 32.0}


def curve_subpath(pts, closed, corners="more", curves=True):
    """Bezier subpath through ``pts``: corners stay sharp, the rest is smooth."""
    n = len(pts)
    if not curves or n < 3:
        return subpath_from_points(pts, closed)
    limit = math.radians(_CORNER_DEG.get(corners, 50.0))
    nodes = []
    for i, (x, y) in enumerate(pts):
        has_prev = closed or i > 0
        has_next = closed or i < n - 1
        nd = node(x, y)
        if not (has_prev and has_next):
            nodes.append(nd)
            continue
        px, py = pts[(i - 1) % n]
        qx, qy = pts[(i + 1) % n]
        a1 = math.atan2(y - py, x - px)
        a2 = math.atan2(qy - y, qx - x)
        turn = abs((a2 - a1 + math.pi) % (2 * math.pi) - math.pi)
        if turn >= limit:
            nodes.append(nd)       # corner point
            continue
        tx, ty = qx - px, qy - py
        tl = math.hypot(tx, ty) or 1.0
        tx, ty = tx / tl, ty / tl
        li = math.hypot(x - px, y - py) / 3.0
        lo = math.hypot(qx - x, qy - y) / 3.0
        nd["ix"], nd["iy"] = x - tx * li, y - ty * li
        nd["ox"], nd["oy"] = x + tx * lo, y + ty * lo
        nd["s"] = True
        nd["sym"] = False
        nodes.append(nd)
    return {"nodes": nodes, "closed": bool(closed)}


def _tolerance_px(tolerance):
    """0..100 % -> simplification tolerance in traced pixels."""
    return 0.3 + max(0.0, min(100.0, float(tolerance))) / 100.0 * 3.2


def _loops_to_subpaths(loops, tolerance, corners, min_area):
    from shapely.geometry import Polygon
    out = []
    tol = _tolerance_px(tolerance)
    for loop in loops:
        if len(loop) < 3:
            continue
        try:
            if abs(Polygon(loop).area) < max(min_area, 0.5):
                continue
        except Exception:  # noqa: BLE001 - degenerate loop
            continue
        pts = _simplify(loop, tol, True)
        if len(pts) >= 3:
            out.append(curve_subpath(pts, True, corners))
    return out


_NOISE = {"none": (0, 0), "less": (1, 4), "more": (1, 12), "most": (2, 30)}


def ink_mask(rgb, threshold=128, reverse=False, noise="less"):
    blur, speck = _NOISE.get(noise, (1, 4))
    dark = box_blur(darkness(rgb), blur)
    t = max(0.0, min(255.0, float(threshold))) / 255.0
    mask = dark < (1.0 - t) if reverse else dark >= (1.0 - t)
    return remove_specks(mask, speck)


def _apply_region(mask, region):
    if region and region[0] == "point":
        obj = object_at(mask, region[1], region[2])
        if obj is None:
            raise TraceError("There is no object under that point — click on the artwork, "
                             "drag a box, or Ctrl+click to trace everything.")
        return obj
    return mask & region_mask(mask.shape, region)


# ---------------------------------------------------------------------------
# public traces
# ---------------------------------------------------------------------------

def autotrace(rgb, region=None, threshold=128, reverse=False, noise="less", corners="more",
              tolerance=30, color="#000000"):
    mask = _apply_region(ink_mask(rgb, threshold, reverse, noise), region)
    subs = _loops_to_subpaths(mask_loops(mask), tolerance, corners, _NOISE[noise][1])
    if not subs:
        raise TraceError("Nothing to trace here — adjust the threshold, or reverse the image.")
    return [TraceOutput(subs, color, "Autotrace")]


def posterize(rgb, colors=6, edge_filter="less", seed=7, scale=1.0):
    """Reduce the picture to ``colors`` colours with k-means."""
    passes = {"none": 0, "less": 1, "more": 2, "most": 3}.get(edge_filter, 1)
    img = box_blur(rgb.astype(np.float32), passes)
    h, w = img.shape[:2]
    pix = img.reshape(-1, 3)
    k = max(2, min(32, int(colors)))
    rng = np.random.default_rng(seed)
    sample = pix[rng.choice(len(pix), size=min(len(pix), 20000), replace=False)]
    centres = [sample[rng.integers(len(sample))]]
    for _ in range(1, k):  # k-means++ seeding
        d = np.min(((sample[:, None, :] - np.array(centres)[None]) ** 2).sum(-1), axis=1)
        if d.sum() <= 0:
            break
        centres.append(sample[rng.choice(len(sample), p=d / d.sum())])
    c = np.array(centres, dtype=np.float32)
    for _ in range(15):
        lab = ((sample[:, None, :] - c[None]) ** 2).sum(-1).argmin(1)
        new = np.array([sample[lab == i].mean(0) if np.any(lab == i) else c[i]
                        for i in range(len(c))], dtype=np.float32)
        if np.allclose(new, c, atol=0.5):
            c = new
            break
        c = new
    labels = np.empty(len(pix), dtype=np.int32)
    for s in range(0, len(pix), 262144):
        chunk = pix[s:s + 262144]
        labels[s:s + 262144] = ((chunk[:, None, :] - c[None]) ** 2).sum(-1).argmin(1)
    counts = np.bincount(labels, minlength=len(c))
    order = np.argsort(-counts)
    rank = np.empty_like(order)
    rank[order] = np.arange(len(order))
    labels = rank[labels].reshape(h, w)
    palette = [tuple(int(round(v)) for v in c[i]) for i in order]
    counts = [int(counts[i]) for i in order]
    edge = np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]])
    background = int(np.bincount(edge, minlength=len(palette)).argmax())
    return Posterized(palette, labels, counts, background, scale, list(range(len(palette))))


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(int(v) for v in rgb)


def colour_table(post, trace_colors=None):
    """Final colour of every palette entry, after merges and colour changes."""
    trace_colors = trace_colors or {}
    mapping = post.mapping or list(range(len(post.palette)))
    out = []
    for i in range(len(post.palette)):
        target = mapping[i]
        out.append(trace_colors.get(target) or _hex(post.palette[target]))
    return out


def posterized_rgba(post, enabled=None, trace_colors=None, show_hidden=False):
    """h x w x 4 preview of the posterized bitmap.

    Colours that are switched off (and the background) are transparent unless
    ``show_hidden``; merged colours show as the colour they merge into.
    """
    mapping = np.asarray(post.mapping or list(range(len(post.palette))), dtype=np.int32)
    table = colour_table(post, trace_colors)
    rgba = np.zeros((len(table), 4), dtype=np.uint8)
    on = set(range(len(table))) if enabled is None else set(enabled)
    for i, hexc in enumerate(table):
        rgba[i, :3] = [int(hexc[k:k + 2], 16) for k in (1, 3, 5)]
        target = int(mapping[i])
        visible = show_hidden or (target in on and target != post.background)
        rgba[i, 3] = 255 if visible else 0
    return rgba[post.labels]


def color_trace(post, region=None, enabled=None, tolerance=30, corners="more",
                noise="less", trace_colors=None):
    """Trace each enabled posterized colour (after merges) as a filled shape.

    ``trace_colors`` maps a palette index to the colour its shapes get
    (default: the colour found in the picture).
    """
    mapping = post.mapping or list(range(len(post.palette)))
    labels = np.asarray(mapping, dtype=np.int32)[post.labels]
    enabled = set(range(len(post.palette))) if enabled is None else set(enabled)
    enabled.discard(post.background)
    speck = _NOISE.get(noise, (1, 4))[1]
    reg = None
    if region and region[0] == "point":
        x, y = int(region[1]), int(region[2])
        h, w = labels.shape
        if not (0 <= y < h and 0 <= x < w) or labels[y, x] == post.background:
            raise TraceError("Click on a coloured object (not the background), drag a box, "
                             "or Ctrl+click to trace everything.")
        reg = object_at(labels != post.background, x, y)
    else:
        reg = region_mask(labels.shape, region)
    outs = []
    for idx in sorted(enabled, key=lambda i: -post.counts[i]):
        if mapping[idx] != idx:
            continue  # merged into another colour
        mask = remove_specks((labels == idx) & reg, speck)
        if not mask.any():
            continue
        subs = _loops_to_subpaths(mask_loops(mask), tolerance, corners, speck)
        if subs:
            colour = (trace_colors or {}).get(idx) or _hex(post.palette[idx])
            outs.append(TraceOutput(subs, colour, f"Color trace {colour}"))
    if not outs:
        raise TraceError("Nothing to trace — every colour in that area is the background or "
                         "switched off.")
    return outs


def thin(mask):
    """Zhang-Suen thinning to a one-pixel-wide skeleton."""
    m = np.pad(mask.astype(np.uint8), 1)
    changed = True
    while changed:
        changed = False
        for step in (0, 1):
            p2, p3, p4 = m[:-2, 1:-1], m[:-2, 2:], m[1:-1, 2:]
            p5, p6, p7 = m[2:, 2:], m[2:, 1:-1], m[2:, :-2]
            p8, p9 = m[1:-1, :-2], m[:-2, :-2]
            nbrs = [p2, p3, p4, p5, p6, p7, p8, p9]
            b = sum(n.astype(np.int16) for n in nbrs)
            a = sum(((nbrs[i] == 0) & (nbrs[(i + 1) % 8] == 1)).astype(np.int16)
                    for i in range(8))
            if step == 0:
                c1, c2 = p2 * p4 * p6, p4 * p6 * p8
            else:
                c1, c2 = p2 * p4 * p8, p2 * p6 * p8
            centre = m[1:-1, 1:-1]
            drop = (centre == 1) & (b >= 2) & (b <= 6) & (a == 1) & (c1 == 0) & (c2 == 0)
            if drop.any():
                centre[drop] = 0
                changed = True
    return m[1:-1, 1:-1].astype(bool)


_N8 = ((-1, 0), (0, 1), (1, 0), (0, -1), (-1, 1), (1, 1), (1, -1), (-1, -1))


def skeleton_paths(skel):
    """Polylines along a skeleton: ``[(points, closed), ...]`` in (x, y)."""
    pts = set(map(tuple, np.argwhere(skel).tolist()))

    def nbrs(p):
        # 4-neighbours, plus diagonals only where no 4-neighbour already links
        # the two pixels (so staircase steps don't look like junctions)
        r, c = p
        out = []
        for dr, dc in _N8:
            q = (r + dr, c + dc)
            if q not in pts:
                continue
            if dr and dc and ((r + dr, c) in pts or (r, c + dc) in pts):
                continue
            out.append(q)
        return out
    deg = {p: len(nbrs(p)) for p in pts}
    visited = set()  # undirected pixel-to-pixel steps
    paths = []

    def walk(start, first):
        path = [start, first]
        visited.add(frozenset((start, first)))
        prev, cur = start, first
        while deg[cur] == 2:
            nxt = [q for q in nbrs(cur) if q != prev and frozenset((cur, q)) not in visited]
            if not nxt:
                break
            visited.add(frozenset((cur, nxt[0])))
            prev, cur = cur, nxt[0]
            path.append(cur)
        return path

    for p in sorted(pts):
        if deg[p] != 2:
            for q in nbrs(p):
                if frozenset((p, q)) not in visited:
                    paths.append((walk(p, q), False))
    for p in sorted(pts):  # loops with no ends
        for q in nbrs(p):
            if frozenset((p, q)) not in visited:
                path = walk(p, q)
                closed = path[-1] in nbrs(path[0]) and len(path) > 3
                paths.append((path, closed))
    out = []
    for path, closed in paths:
        out.append(([(c, r) for r, c in path], closed))
    for p in pts:
        if deg[p] == 0:
            out.append(([(p[1], p[0])], False))
    return out


def centerline_trace(rgb, region=None, threshold=128, reverse=False, noise="less",
                     tolerance=30, min_length=4, outline_wide=False, max_width=8.0,
                     close_paths=True, corners="more", color="#000000"):
    mask = _apply_region(ink_mask(rgb, threshold, reverse, noise), region)
    if not mask.any():
        raise TraceError("Nothing to trace here — adjust the threshold, or reverse the image.")
    outs = []
    if outline_wide:
        labels, _ = label_components(mask)
        survivors = erode(mask, max(1, int(round(float(max_width) / 2.0))))
        wide_ids = np.unique(labels[survivors])
        wide_ids = wide_ids[wide_ids > 0]
        wide = np.isin(labels, wide_ids)
        if wide.any():
            subs = _loops_to_subpaths(mask_loops(wide), tolerance, corners, 4)
            if subs:
                outs.append(TraceOutput(subs, color, "Centerline outlines"))
        mask = mask & ~wide
    subs = []
    tol = _tolerance_px(tolerance) * 0.8
    for pts, closed in skeleton_paths(thin(mask)) if mask.any() else []:
        if len(pts) < 2:
            continue
        length = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
        if length < float(min_length):
            continue
        closed = closed and close_paths
        simple = _simplify(pts, tol, closed)
        if len(simple) >= 2:
            subs.append(curve_subpath(simple, closed and len(simple) >= 3, corners))
    if subs:
        outs.append(TraceOutput(subs, color, "Centerline", filled=False))
    if not outs:
        raise TraceError("Nothing to trace here — adjust the threshold or the minimum length.")
    return outs


PICTURE_CUT_PATTERNS = ("lines", "waves", "dots")


def _area_mean(a, r):
    """Mean over a (2r+1)-pixel square around every pixel (edges clamped)."""
    r = int(max(0, r))
    if r == 0:
        return a.astype(np.float32)
    p = np.pad(a.astype(np.float64), r + 1, mode="edge")
    c = p.cumsum(0).cumsum(1)
    k = 2 * r + 1
    s = c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]
    return (s[:a.shape[0], :a.shape[1]] / float(k * k)).astype(np.float32)


def _sample(a, xs, ys):
    """Nearest-pixel lookup of ``a`` at float coordinates (clamped to the edges)."""
    h, w = a.shape
    xi = np.clip(np.floor(xs).astype(np.int64), 0, w - 1)
    yi = np.clip(np.floor(ys).astype(np.int64), 0, h - 1)
    return a[yi, xi]


def _circle_subpath(cx, cy, r):
    k = 0.5522847498 * r
    pts = [(cx + r, cy, 0, k), (cx, cy + r, -k, 0), (cx - r, cy, 0, -k), (cx, cy - r, k, 0)]
    return {"nodes": [node(x, y, x - dx, y - dy, x + dx, y + dy, smooth=True)
                      for x, y, dx, dy in pts], "closed": True}


def picture_cut(rgb, region=None, stripes=40, horizontal=True, brightness=0,
                enhance=True, reverse=False, group=8, color="#000000", min_width=None,
                min_gap=None, both_tabs=False, pattern="lines", angle=None, wave=1.0,
                wavelength=10.0):
    """Turn a photo into cuttable vinyl whose amount follows the picture's darkness.

    ``pattern``: ``"lines"`` (stripes whose thickness varies), ``"waves"``
    (the same along sine curves) or ``"dots"`` (a halftone grid of circles).
    ``angle`` is the stripe direction in degrees (0 = horizontal, 90 =
    vertical; default from ``horizontal``). ``stripes`` is the number of rows
    across the picture. ``wave`` / ``wavelength`` are the wave height and
    length in multiples of the row spacing.

    ``min_width`` / ``min_gap`` (traced pixels) keep every stripe thick enough
    to weed and every gap open enough to cut (for dots: the smallest dot and
    the gap between dots). Stripes in a group are held together by a weeding
    tab along the picture's edge where they start; ``both_tabs`` adds one at
    the far end too. Dots are loose pieces, so they get no tabs.
    """
    from shapely.geometry import LineString, Point, Polygon, box
    from shapely.ops import substring, unary_union
    from .geometry import geometry_to_subpaths
    if pattern not in PICTURE_CUT_PATTERNS:
        raise TraceError(f"Unknown Picture Cut pattern: {pattern}")
    dark = darkness(rgb)
    ox = oy = 0.0
    if region and region[0] == "rect":
        m = region_mask(dark.shape, region)
        ys, xs = np.nonzero(m)
        if not len(ys):
            raise TraceError("That box doesn't cover the picture.")
        dark = dark[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        ox, oy = float(xs.min()), float(ys.min())
    if enhance:
        lo, hi = np.percentile(dark, 2), np.percentile(dark, 98)
        if hi - lo > 1e-6:
            dark = np.clip((dark - lo) / (hi - lo), 0, 1)
    dark = np.clip(dark - float(brightness) / 100.0, 0, 1)
    if reverse:
        dark = 1.0 - dark
    h, w = dark.shape
    theta = math.radians((0.0 if horizontal else 90.0) if angle is None else float(angle))
    ux, uy = math.cos(theta), math.sin(theta)        # along the stripes
    nx, ny = -uy, ux                                 # across them
    corners = [(0, 0), (w, 0), (w, h), (0, h)]
    ss = [x * ux + y * uy for x, y in corners]
    vs = [x * nx + y * ny for x, y in corners]
    s0, s1, v0, v1 = min(ss), max(ss), min(vs), max(vs)
    n = max(2, min(400, int(stripes)))
    band = (v1 - v0) / float(n)
    if band <= 0:
        raise TraceError("The picture is too small to cut.")
    avg = _area_mean(dark, band / 2.0)
    gap = band * 0.08 if min_gap is None else max(0.0, float(min_gap))
    min_half = band * 0.04 if min_width is None else max(0.0, float(min_width) / 2.0)
    frame = box(0, 0, w, h)
    group = max(1, int(group))

    def finish(subs):
        if ox or oy:
            subs = [{"nodes": [dict(nd, x=nd["x"] + ox, y=nd["y"] + oy, ix=nd["ix"] + ox,
                                    iy=nd["iy"] + oy, ox=nd["ox"] + ox, oy=nd["oy"] + oy)
                               for nd in sp["nodes"]], "closed": sp["closed"]} for sp in subs]
        return subs

    if pattern == "dots":
        max_r = max(band * 0.05, (band - min(gap, band * 0.9)) / 2.0)
        cols = int(math.ceil((s1 - s0) / band))
        if n * cols > 120000:
            raise TraceError("Too many dots — use fewer rows or a box around part of "
                             "the picture.")
        sc = s0 + (np.arange(cols) + 0.5) * band
        outs = []
        for g in range(0, n, group):
            subs = []
            for k in range(g, min(n, g + group)):
                vc = v0 + (k + 0.5) * band
                px, py = sc * ux + vc * nx, sc * uy + vc * ny
                inside = (px >= 0) & (px <= w) & (py >= 0) & (py <= h)
                d = np.clip(_sample(avg, px, py), 0, 1)
                rr = np.minimum(band * np.sqrt(d / math.pi), max_r)   # area ~ darkness
                rr = np.minimum(rr, np.minimum(np.minimum(px, w - px),
                                               np.minimum(py, h - py)))  # stay on the picture
                for x, y, r, ok in zip(px, py, rr, inside):
                    if ok and r >= max(min_half, band * 0.04):
                        subs.append(_circle_subpath(float(x), float(y), float(r)))
            if subs:
                outs.append(TraceOutput(finish(subs), color,
                                        f"Picture cut {g // group + 1}"))
        return outs

    steps = max(16, min(600, int(math.ceil((s1 - s0) / max(1.0, band / 3.0)))))
    sv = np.linspace(s0, s1, steps + 1)
    amp = band * float(wave) if pattern == "waves" else 0.0
    lam = band * max(1.0, float(wavelength))
    off = amp * np.sin(2 * math.pi * (sv - s0) / lam)
    slope = amp * 2 * math.pi / lam * np.cos(2 * math.pi * (sv - s0) / lam)
    norm = np.sqrt(1.0 + slope ** 2)
    # local normal of the (wavy) centre line
    lnx = (nx - slope * ux) / norm
    lny = (ny - slope * uy) / norm
    # parallel wavy lines get closer where they are steep: keep the gap there too
    room = band / norm
    max_half = np.maximum(band * 0.05, (room - np.minimum(gap, room * 0.9)) / 2.0)
    lo_half = np.minimum(min_half, max_half)
    extra = int(math.ceil(amp / band)) if amp else 0   # waves: rows to fill the edges
    polys, ends = [], []
    for k in range(-extra, n + extra):
        vc = v0 + (k + 0.5) * band + off
        cx, cy = sv * ux + vc * nx, sv * uy + vc * ny
        d = np.clip(_sample(avg, cx, cy), 0, 1)
        d = np.convolve(np.pad(d, 2, mode="edge"), np.ones(5) / 5.0, mode="valid")
        hh = lo_half + d * (max_half - lo_half)
        top = list(zip((cx + lnx * hh).tolist(), (cy + lny * hh).tolist()))
        bot = list(zip((cx - lnx * hh).tolist(), (cy - lny * hh).tolist()))
        poly = Polygon(top + bot[::-1])
        if not poly.is_valid:
            poly = poly.buffer(0)
        poly = poly.intersection(frame)
        if extra:   # drop crests that only just poke over the edge
            poly = unary_union([q for q in getattr(poly, "geoms", [poly])
                                if q.geom_type == "Polygon" and q.area >= band * band * 0.25])
        polys.append(poly)
        centre = LineString(list(zip(cx.tolist(), cy.tolist()))).intersection(frame)
        pts = [q for part in getattr(centre, "geoms", [centre]) if not part.is_empty
               and part.geom_type == "LineString" for q in (part.coords[0], part.coords[-1])]
        pts.sort(key=lambda q: q[0] * ux + q[1] * uy)
        ends.append((pts[0], pts[-1]) if pts else None)
    tab_w = max(1.0, max(w, h) * 0.012)
    sides = [((0, 0), (w, 0), (0, -1)), ((w, 0), (w, h), (1, 0)),
             ((w, h), (0, h), (0, 1)), ((0, h), (0, 0), (-1, 0))]

    def edge_line(start_side):
        """The picture edges the stripes enter through (or leave through)."""
        sign = -1 if start_side else 1
        idx = [i for i, (_, _, nv) in enumerate(sides)
               if sign * (nv[0] * ux + nv[1] * uy) > 1e-9]
        if idx == [0, 3]:
            idx = [3, 0]
        pts = [sides[idx[0]][0]] + [sides[i][1] for i in idx]
        return LineString(pts)

    edges = [(0, edge_line(True))] + ([(1, edge_line(False))] if both_tabs else [])
    eps = 1e-6 * max(w, h, 1.0)
    outs = []
    rows = len(polys)
    for g in range(0, rows, group):
        members = [p for p in polys[g:g + group] if not p.is_empty]
        if not members:
            continue
        geom = unary_union(members)
        for side, line in edges:
            pos = []
            for e in ends[g:g + group]:
                if e is not None:
                    pt = Point(e[side])
                    if line.distance(pt) < eps:
                        pos.append(line.project(pt))
            if len(pos) >= 2 and max(pos) - min(pos) > 1e-6:
                run = substring(line, min(pos), max(pos))
                geom = unary_union([geom, run.buffer(tab_w * 0.6, cap_style="flat",
                                                     join_style="mitre")])
        geom = geom.simplify(band * 0.02, preserve_topology=True)
        subs = geometry_to_subpaths(geom)
        if subs:
            outs.append(TraceOutput(finish(subs), color, f"Picture cut {g // group + 1}"))
    return outs
