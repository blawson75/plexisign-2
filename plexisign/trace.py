"""Bitmap import and auto-tracing (raster -> vector outlines).

Images are decoded with Qt (PNG, JPEG, BMP, GIF, WebP, TIFF), converted to an
ink field (dark pixels = ink, transparency composited over white), optionally
smoothed, and traced with marching squares on the thresholded field.  The
resulting iso-contours are simplified and returned as closed subpaths in
millimetres with the origin at the top-left of the traced artwork.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from .model import subpath_from_points


class TraceError(Exception):
    """Raised when an image cannot be read or yields no traceable shapes."""


@dataclass
class TraceResult:
    subpaths: list = field(default_factory=list)
    width_mm: float = 0.0
    height_mm: float = 0.0
    contours: int = 0
    nodes: int = 0
    source_px: tuple = (0, 0)
    grid_px: tuple = (0, 0)
    # (min_x, min_y, span_x, span_y, grid_w, grid_h): traced bounds in grid pixels
    ink_box: tuple = (0.0, 0.0, 1.0, 1.0, 1, 1)


# ---------------------------------------------------------------------------
# Image -> ink grid
# ---------------------------------------------------------------------------

def load_gray(path, max_dim=640):
    """Load an image and return (rows, grid_w, grid_h, (source_w, source_h)).

    ``rows`` holds ink *darkness* in 0..1 (1 = black, 0 = white), with any
    alpha channel composited over white.  Very large images are downsampled
    so the longest side is at most ``max_dim`` pixels.
    """
    img = QImage(str(path))
    if img.isNull():
        raise TraceError("Could not read this image file.")
    src_w, src_h = img.width(), img.height()
    if src_w < 1 or src_h < 1:
        raise TraceError("The image is empty.")
    scale = min(1.0, float(max_dim) / float(max(src_w, src_h)))
    if scale < 1.0:
        img = img.scaled(max(1, int(round(src_w * scale))), max(1, int(round(src_h * scale))),
                         Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    img = img.convertToFormat(QImage.Format_RGBA8888)
    w, h = img.width(), img.height()
    ptr = img.constBits()
    stride = img.bytesPerLine()
    try:
        data = bytes(memoryview(ptr)[:stride * h])
    except TypeError:  # pragma: no cover - binding differences
        data = bytes(ptr)
    rows = []
    for r in range(h):
        row = []
        base = r * stride
        for c in range(w):
            i = base + c * 4
            red, green, blue, alpha = data[i], data[i + 1], data[i + 2], data[i + 3]
            lum = 0.299 * red + 0.587 * green + 0.114 * blue
            if alpha < 255:
                lum = lum * (alpha / 255.0) + 255.0 * (1.0 - alpha / 255.0)
            row.append(1.0 - lum / 255.0)
        rows.append(row)
    return rows, w, h, (src_w, src_h)


def _box_blur(rows, w, h, passes):
    """Separable 1-2-1 blur applied ``passes`` times in place-safe copies."""
    cur = rows
    for _ in range(max(0, int(passes))):
        # horizontal
        tmp = []
        for r in range(h):
            src = cur[r]
            out = [0.0] * w
            if w == 1:
                out[0] = src[0]
            else:
                out[0] = (3.0 * src[0] + src[1]) * 0.25
                for c in range(1, w - 1):
                    out[c] = (src[c - 1] + 2.0 * src[c] + src[c + 1]) * 0.25
                out[w - 1] = (src[w - 2] + 3.0 * src[w - 1]) * 0.25
            tmp.append(out)
        # vertical
        out_rows = []
        for r in range(h):
            if h == 1:
                out_rows.append(list(tmp[0]))
                continue
            if r == 0:
                out_rows.append([(3.0 * tmp[0][c] + tmp[1][c]) * 0.25 for c in range(w)])
            elif r == h - 1:
                out_rows.append([(tmp[h - 2][c] + 3.0 * tmp[h - 1][c]) * 0.25 for c in range(w)])
            else:
                out_rows.append([(tmp[r - 1][c] + 2.0 * tmp[r][c] + tmp[r + 1][c]) * 0.25
                                 for c in range(w)])
        cur = out_rows
    return cur


# ---------------------------------------------------------------------------
# Marching squares
# ---------------------------------------------------------------------------

_H = "h"
_V = "v"


def _iso_loops(field, w, h, threshold):
    """Extract closed iso-contours of ``field >= threshold`` (marching squares).

    ``field`` is a padded (h+2) x (w+2) grid with zero (outside) on the
    border.  Returns loops as lists of (x, y) in padded grid coordinates
    shifted by -1 so interior pixel centres sit at integer positions 0..w-1.
    """
    # Each cell contributes zero, one or two boundary segments between edges.
    segments = []
    thr = float(threshold)

    def inside(r, c):
        return field[r][c] >= thr

    def edge_key(kind, r, c):
        return (kind, r, c)

    for r in range(h + 1):
        row0 = field[r]
        row1 = field[r + 1]
        for c in range(w + 1):
            va = row0[c]      # top-left
            vb = row0[c + 1]  # top-right
            vc = row1[c + 1]  # bottom-right
            vd = row1[c]      # bottom-left
            code = ((1 if va >= thr else 0) << 3) | ((1 if vb >= thr else 0) << 2) | \
                   ((1 if vc >= thr else 0) << 1) | (1 if vd >= thr else 0)
            if code == 0 or code == 15:
                continue
            top = edge_key(_H, r, c)
            bottom = edge_key(_H, r + 1, c)
            left = edge_key(_V, r, c)
            right = edge_key(_V, r, c + 1)
            if code == 1:
                segments.append((left, bottom))
            elif code == 2:
                segments.append((bottom, right))
            elif code == 3:
                segments.append((left, right))
            elif code == 4:
                segments.append((top, right))
            elif code == 5:  # top-right and bottom-left inside (saddle)
                centre_inside = (va + vb + vc + vd) * 0.25 >= thr
                if centre_inside:
                    segments.append((top, left))
                    segments.append((right, bottom))
                else:
                    segments.append((top, right))
                    segments.append((bottom, left))
            elif code == 6:
                segments.append((top, bottom))
            elif code == 7:
                segments.append((top, left))
            elif code == 8:
                segments.append((top, left))
            elif code == 9:
                segments.append((top, bottom))
            elif code == 10:  # top-left and bottom-right inside (saddle)
                centre_inside = (va + vb + vc + vd) * 0.25 >= thr
                if centre_inside:
                    segments.append((top, right))
                    segments.append((bottom, left))
                else:
                    segments.append((top, left))
                    segments.append((right, bottom))
            elif code == 11:
                segments.append((top, right))
            elif code == 12:
                segments.append((left, right))
            elif code == 13:
                segments.append((right, bottom))
            elif code == 14:
                segments.append((left, bottom))

    if not segments:
        return []

    # Chain segments (each edge key is a node of degree 2) into closed loops.
    adj = {}
    for e1, e2 in segments:
        adj.setdefault(e1, []).append(e2)
        adj.setdefault(e2, []).append(e1)

    def point(edge):
        kind, r, c = edge
        if kind == _H:
            s1, s2 = field[r][c], field[r][c + 1]
            x, y = float(c), float(r)
            if s2 != s1:
                x += (thr - s1) / (s2 - s1)
        else:
            s1, s2 = field[r][c], field[r + 1][c]
            x, y = float(c), float(r)
            if s2 != s1:
                y += (thr - s1) / (s2 - s1)
        return (x - 1.0, y - 1.0)

    used = set()
    loops = []
    for start in adj:
        if start in used:
            continue
        used.add(start)
        loop = [start]
        prev = start
        cands = [n for n in adj[start] if n != start]
        if not cands:
            continue
        cur = cands[0]
        closed = False
        while True:
            if cur in used:
                closed = cur == start
                break
            used.add(cur)
            loop.append(cur)
            nxt = [n for n in adj.get(cur, ()) if n != prev and n not in used]
            if nxt:
                prev, cur = cur, nxt[0]
                continue
            if start in adj.get(cur, ()):
                closed = True
            break
        if closed and len(loop) >= 3:
            loops.append([point(e) for e in loop])
    return loops


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def trace_image(path, threshold=128, invert=False, blur=1, simplify_mm=0.25,
                target_width_mm=100.0, max_dim=640):
    """Trace a bitmap file into closed vector subpaths.

    Parameters
    ----------
    threshold : 0-255
        Pixels darker than this are treated as ink (lighter when ``invert``).
    invert : bool
        Trace the light areas instead of the dark ones.
    blur : 0-3
        Number of smoothing passes applied before thresholding.
    simplify_mm : float
        Node-reduction tolerance in millimetres.
    target_width_mm : float
        Width the traced result is scaled to.
    """
    if target_width_mm <= 0:
        raise TraceError("Target width must be greater than zero.")
    rows, w, h, source_px = load_gray(path, max_dim=max_dim)
    rows = _box_blur(rows, w, h, blur)

    t = max(0.0, min(255.0, float(threshold))) / 255.0
    if invert:
        # inside light pixels: (1 - darkness) >= t
        field_rows = [[1.0 - v for v in row] for row in rows]
        thr = t
    else:
        # inside dark pixels: darkness >= 1 - t
        field_rows = rows
        thr = 1.0 - t
    # Pad with an outside border so every contour closes.
    pad = 0.0
    field = [[pad] * (w + 2)]
    for row in field_rows:
        field.append([pad] + list(row) + [pad])
    field.append([pad] * (w + 2))

    loops = _iso_loops(field, w, h, thr)
    if not loops:
        raise TraceError("Nothing was traced at this threshold — adjust the threshold or invert the image.")

    all_x = [p[0] for loop in loops for p in loop]
    all_y = [p[1] for loop in loops for p in loop]
    min_x, max_x = min(all_x), max(all_x)
    min_y, max_y = min(all_y), max(all_y)
    span_x = max_x - min_x
    span_y = max_y - min_y
    if span_x <= 1e-9 or span_y <= 1e-9:
        raise TraceError("The traced artwork is too small.")
    mm_per_px = float(target_width_mm) / span_x
    tol_px = max(0.0, float(simplify_mm)) / mm_per_px
    min_area_mm2 = 0.01

    import shapely
    from shapely.geometry import Polygon

    subpaths = []
    total_nodes = 0
    for loop in loops:
        try:
            poly = Polygon(loop)
            if not poly.is_valid:
                fixed = shapely.make_valid(poly)
                polys = [g for g in getattr(fixed, "geoms", [fixed]) if isinstance(g, Polygon)]
                poly = max(polys, key=lambda g: g.area) if polys else None
            if poly is None or poly.is_empty:
                continue
            if tol_px > 0:
                poly = poly.simplify(tol_px, preserve_topology=True)
            if poly.is_empty:
                continue
            if poly.area * mm_per_px * mm_per_px < min_area_mm2:
                continue
            coords = list(poly.exterior.coords)
        except Exception:
            continue
        if len(coords) > 1 and coords[0] == coords[-1]:
            coords = coords[:-1]
        pts = []
        for (px, py) in coords:
            mm = (round((px - min_x) * mm_per_px, 3), round((py - min_y) * mm_per_px, 3))
            if not pts or pts[-1] != mm:
                pts.append(mm)
        if len(pts) > 1 and pts[0] == pts[-1]:
            pts.pop()
        if len(pts) < 3:
            continue
        subpaths.append(subpath_from_points(pts, closed=True))
        total_nodes += len(pts)

    if not subpaths:
        raise TraceError("Nothing was traced at this threshold — adjust the threshold or invert the image.")

    return TraceResult(
        subpaths=subpaths,
        width_mm=round(span_x * mm_per_px, 3),
        height_mm=round(span_y * mm_per_px, 3),
        contours=len(subpaths),
        nodes=total_nodes,
        source_px=source_px,
        grid_px=(w, h),
        ink_box=(min_x, min_y, span_x, span_y, w, h),
    )
