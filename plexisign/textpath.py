"""Text that follows a path or runs inside a shape.

A text shape becomes path text when it carries a ``path_text`` dict::

    {
        "path": [subpath, ...],   # copy of the guide path (world mm)
        "source_id": "s_..." | None,  # shape the text is attached to
        "source_sig": "...",      # fingerprint of the source geometry
        "side": "outside" | "inside",
        "flip": bool,             # put the text on the opposite side
        "align": "left" | "center" | "right",
        "start": float,           # anchor position, fraction of path length
        "offset": float,          # gap between the path and the text (mm)
        "vertical": bool,         # upright characters stacked along the path
        "arc": {"cx", "cy", "r"} | None,  # Arc Text: the path is this circle
    }

Like FlexiSign's Path Text tool the guide geometry is stored with the text,
so the text keeps its shape even if the guide is deleted.  Closed guides are
always walked clockwise (as seen on screen).  ``side`` says which side of
the outline the letters sit on (for open paths: ``outside`` = above / left
of the direction of travel, ``inside`` = below).  ``flip`` reverses the
reading direction while keeping the side, which is what text along the
bottom of a circle or badge needs to read right way up.  Each glyph is
placed rigidly (rotated, never distorted), centred on its own arc-length
position and oriented along the chord across its advance width.  Text that
runs past the end of an open path continues along the last segment's
direction.
"""

from __future__ import annotations

import bisect
import copy
import hashlib
import json
import math

from . import fonts, model

SIDES = ("outside", "inside")
ALIGNS = ("left", "center", "right")
_ALIGN_FACTOR = {"left": 0.0, "center": 0.5, "right": 1.0}
FLATTEN_TOL = 0.03


def default_options(**overrides):
    opts = {
        "path": [],
        "source_id": None,
        "source_sig": None,
        "side": "outside",
        "flip": False,
        "align": "center",
        "start": 0.0,
        "offset": 0.0,
        "vertical": False,
        "arc": None,
    }
    opts.update(overrides)
    return opts


def arc_path(cx, cy, r):
    """The guide circle for Arc Text."""
    return model.ellipse_subpaths(float(cx), float(cy), max(0.5, float(r)), max(0.5, float(r)))


def path_signature(subpaths):
    """Stable fingerprint of a path's geometry (used to notice edits)."""
    data = json.dumps(subpaths, sort_keys=True, separators=(",", ":"))
    return hashlib.md5(data.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# path measurement
# --------------------------------------------------------------------------

def _signed_area(pts):
    a = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        a += x0 * y1 - x1 * y0
    return a / 2.0


def guide_polyline(subpaths, tol=FLATTEN_TOL):
    """Return ``(points, closed)`` for the longest subpath of a guide path.

    Closed rings repeat their first point at the end and are oriented
    clockwise on screen (y down).  Returns ``None`` if there is no usable
    subpath.
    """
    best = None
    for sub in subpaths or []:
        pts = model.dedupe_points(model.flatten_subpath(sub, tol))
        closed = bool(sub.get("closed"))
        if closed and len(pts) > 1 and math.hypot(pts[0][0] - pts[-1][0],
                                                  pts[0][1] - pts[-1][1]) < 1e-6:
            pts.pop()
        if len(pts) < 2:
            continue
        if closed and len(pts) < 3:
            closed = False
        if closed:
            pts = pts + [pts[0]]
        length = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))
        if length < 1e-9:
            continue
        if best is None or length > best[2]:
            best = (pts, closed, length)
    if best is None:
        return None
    pts, closed, _ = best
    if closed and _signed_area(pts) < 0:
        pts = list(reversed(pts))
    return pts, closed


class PathMeasure:
    """Arc-length parameterisation of a polyline."""

    def __init__(self, pts, closed):
        self.pts = list(pts)
        self.closed = bool(closed)
        self.cum = [0.0]
        for a, b in zip(self.pts, self.pts[1:]):
            self.cum.append(self.cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
        self.length = self.cum[-1]

    @classmethod
    def from_subpaths(cls, subpaths):
        g = guide_polyline(subpaths)
        return None if g is None else cls(*g)

    def reversed(self):
        return PathMeasure(list(reversed(self.pts)), self.closed)

    def _segment(self, i):
        a, b = self.pts[i], self.pts[i + 1]
        dx, dy = b[0] - a[0], b[1] - a[1]
        d = math.hypot(dx, dy) or 1.0
        return a, dx / d, dy / d

    def point_at(self, s):
        """Return ``(x, y, tx, ty)`` at arc length ``s``.

        Closed paths wrap around; open paths are extended straight beyond
        both ends along their end segments.
        """
        n = len(self.pts)
        L = self.length
        if n < 2 or L < 1e-12:
            x, y = self.pts[0] if self.pts else (0.0, 0.0)
            return x, y, 1.0, 0.0
        if self.closed:
            s %= L
        if s <= 0.0 and not self.closed:
            (x, y), tx, ty = self._segment(0)
            return x + tx * s, y + ty * s, tx, ty
        if s >= L and not self.closed:
            a, tx, ty = self._segment(n - 2)
            b = self.pts[-1]
            e = s - L
            return b[0] + tx * e, b[1] + ty * e, tx, ty
        i = bisect.bisect_right(self.cum, s) - 1
        i = max(0, min(i, n - 2))
        (ax, ay), tx, ty = self._segment(i)
        t = s - self.cum[i]
        return ax + tx * t, ay + ty * t, tx, ty

    def project(self, x, y):
        """Arc length of the point on the path closest to ``(x, y)``."""
        best_d2, best_s = None, 0.0
        for i in range(len(self.pts) - 1):
            ax, ay = self.pts[i]
            bx, by = self.pts[i + 1]
            vx, vy = bx - ax, by - ay
            l2 = vx * vx + vy * vy
            if l2 < 1e-18:
                continue
            t = max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / l2))
            px, py = ax + vx * t, ay + vy * t
            d2 = (x - px) ** 2 + (y - py) ** 2
            if best_d2 is None or d2 < best_d2:
                best_d2, best_s = d2, self.cum[i] + t * math.sqrt(l2)
        return best_s

    def topmost(self):
        """Arc length of the top-centre of the path (middle of a flat top edge)."""
        xs = [p[0] for p in self.pts]
        top = min(p[1] for p in self.pts)
        return self.project((min(xs) + max(xs)) / 2.0, top)


def clamp_start(start, closed):
    start = float(start)
    if closed:
        return start % 1.0
    return max(0.0, min(1.0, start))


def anchor_point(path_text):
    """World point and tangent of the anchor (the slide handle)."""
    pm = PathMeasure.from_subpaths(path_text.get("path"))
    if pm is None:
        return None
    s = clamp_start(path_text.get("start", 0.0), pm.closed) * pm.length
    return pm.point_at(s)


def default_start(subpaths, at=None):
    """Start fraction: projection of ``at`` or the top of a closed path / middle of an open one."""
    pm = PathMeasure.from_subpaths(subpaths)
    if pm is None or pm.length < 1e-9:
        return 0.0
    if at is not None:
        return clamp_start(pm.project(at[0], at[1]) / pm.length, pm.closed)
    if pm.closed:
        return clamp_start(pm.topmost() / pm.length, True)
    return 0.5


# --------------------------------------------------------------------------
# layout
# --------------------------------------------------------------------------

def layout_on_path(layout, opts, line_spacing=1.2):
    """Place glyphs from :func:`fonts.layout_glyphs` along ``opts['path']``."""
    pm = PathMeasure.from_subpaths(opts.get("path"))
    if pm is None:
        return []
    L = pm.length
    anchor = clamp_start(opts.get("start", 0.0), pm.closed) * L
    if opts.get("flip"):
        pm = pm.reversed()
        anchor = L - anchor
    size = float(layout["size"])
    cap = float(layout.get("cap_height") or size * 0.7)
    gap = float(opts.get("offset", 0.0))
    # Letters "hang" (tops touching the path) when they must sit on the
    # right-hand side of the direction of travel: inside a clockwise outline,
    # or outside it once the direction has been flipped.
    inside = (opts.get("side") == "inside") != bool(opts.get("flip"))
    align = _ALIGN_FACTOR.get(opts.get("align", "center"), 0.5)
    lines = layout["lines"]
    n_lines = len(lines)
    step = size * float(line_spacing)
    underline = layout.get("underline")
    out = []
    if opts.get("vertical"):
        return _layout_vertical_on_path(layout, pm, anchor, cap, gap, align, step)
    for k, line in enumerate(lines):
        # v is measured downwards from the path (y-down glyph space).
        if inside:
            v_line = cap + gap + k * step
        else:
            v_line = -gap - (n_lines - 1 - k) * step
        line_start = anchor - align * line["width"]
        for g in line["glyphs"]:
            adv = g["advance"]
            s0 = line_start + g["x"]
            s1 = s0 + adv
            px, py, tx, ty = pm.point_at((s0 + s1) / 2.0)
            if adv > 1e-6:
                ax, ay, _, _ = pm.point_at(s0)
                bx, by, _, _ = pm.point_at(s1)
                cx, cy = bx - ax, by - ay
                cl = math.hypot(cx, cy)
                if cl > 1e-9:
                    tx, ty = cx / cl, cy / cl
            cu = g["x"] + adv / 2.0

            def place(x, y, px=px, py=py, tx=tx, ty=ty, cu=cu):
                u = x - cu
                v = y + v_line
                return (px + u * tx - v * ty, py + u * ty + v * tx)

            if g["subpaths"]:
                out.extend(model.map_subpaths(g["subpaths"], place))
            if underline and adv > 1e-6:
                uy, uh = underline
                rect = model.rect_subpaths(g["x"], uy, adv, uh)
                out.extend(model.map_subpaths(rect, place))
    return out


TEXT_ALIGNS = ("left", "center", "right", "justify")


def wrap_text(text, font_id, size, tracking=0.0, width=1.0, block_width=0.0):
    """Split text into display lines: ``[(line, ends_paragraph), ...]``.

    With ``block_width`` > 0 words wrap to fit it (a single word wider than
    the block keeps a line of its own).
    """
    out = []
    for para in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if block_width <= 0:
            out.append((para, True))
            continue
        cur = ""
        for word in para.split(" "):
            cand = word if not cur else cur + " " + word
            if cur and fonts.measure_line(cand, font_id, size, tracking, width) > block_width + 1e-6:
                out.append((cur, False))
                cur = word
            else:
                cur = cand
        out.append((cur, True))
    return out


def text_kerning(sh):
    """Per-character extra spacing ``{index: mm}`` (JSON stores keys as text)."""
    out = {}
    for k, v in (sh.get("kerning") or {}).items():
        try:
            if abs(float(v)) > 1e-9:
                out[int(k)] = float(v)
        except (TypeError, ValueError):
            continue
    return out


def kerning_supported(sh):
    """Manual kerning applies to straight, unwrapped, horizontal text."""
    return (sh.get("type") == "text" and not sh.get("path_text") and not sh.get("vertical")
            and float(sh.get("block_width", 0.0) or 0.0) <= 0)


def glyph_positions(sh):
    """World positions of each character of straight text, for kerning handles.

    Returns ``[{"index", "x", "y", "advance"}, ...]`` where (x, y) is the
    centre of the character's advance on its baseline.
    """
    if not kerning_supported(sh):
        return []
    size = float(sh["size"])
    spacing = float(sh.get("line_spacing", 1.2))
    layout = fonts.layout_glyphs(sh["text"], sh["font"], size, float(sh.get("tracking", 0.0)),
                                 width=float(sh.get("width", 1.0)), kerning=text_kerning(sh))
    align = sh.get("align", "left")
    box_w = max((ln["width"] for ln in layout["lines"]), default=0.0)
    out = []
    for i, line in enumerate(layout["lines"]):
        extra = box_w - line["width"]
        start = {"center": extra / 2.0, "right": extra}.get(align, 0.0)
        for g in line["glyphs"]:
            out.append({"index": g["index"], "advance": g["advance"],
                        "x": sh["x"] + start + g["x"] + g["advance"] / 2.0,
                        "y": sh["y"] + i * size * spacing})
    return out


def straight_text_subpaths(sh):
    """Local subpaths (baseline origin) for straight text with paragraph options."""
    size = float(sh["size"])
    tracking = float(sh.get("tracking", 0.0))
    spacing = float(sh.get("line_spacing", 1.2))
    style = dict(width=float(sh.get("width", 1.0)), bold=bool(sh.get("bold", False)),
                 italic=bool(sh.get("italic", False)),
                 underline=bool(sh.get("underline", False)))
    align = sh.get("align", "left")
    if align not in TEXT_ALIGNS:
        align = "left"
    block = max(0.0, float(sh.get("block_width", 0.0) or 0.0))
    vertical = bool(sh.get("vertical", False))
    kerning = text_kerning(sh) if kerning_supported(sh) else {}
    if align == "left" and block <= 0 and not vertical and not kerning:
        return fonts.outline_text(sh["text"], sh["font"], size, tracking, spacing, **style)
    lines = wrap_text(sh["text"], sh["font"], size, tracking, style["width"],
                      0.0 if vertical else block)
    layout = fonts.layout_glyphs("\n".join(t for t, _ in lines), sh["font"], size, tracking,
                                 kerning=kerning, **style)
    out = []
    if vertical:
        # Upright characters stacked top to bottom; lines become columns.
        step = layout["cap_height"] * 1.35 + tracking
        for col, line in enumerate(layout["lines"]):
            cx = col * size * spacing + size * 0.5
            for k, g in enumerate(line["glyphs"]):
                dx = cx - (g["x"] + g["advance"] / 2.0)
                out.extend(model.translate_subpaths(g["subpaths"], dx, k * step))
        return out
    box_w = block if block > 0 else max((ln["width"] for ln in layout["lines"]), default=0.0)
    underline = layout.get("underline")
    for i, (line, (_, para_end)) in enumerate(zip(layout["lines"], lines)):
        base_y = i * size * spacing
        extra = box_w - line["width"]
        glyphs = line["glyphs"]
        spaces = [k for k, g in enumerate(glyphs) if g.get("char") == " "]
        if align == "justify" and not para_end and extra > 0 and spaces:
            per = extra / len(spaces)
            shift = 0.0
            for k, g in enumerate(glyphs):
                out.extend(model.translate_subpaths(g["subpaths"], shift, base_y))
                if k in spaces:
                    shift += per
            start, extent = 0.0, box_w
        else:
            start = {"center": extra / 2.0, "right": extra}.get(align, 0.0)
            for g in glyphs:
                out.extend(model.translate_subpaths(g["subpaths"], start, base_y))
            extent = line["width"]
        if underline and extent > 1e-6:
            out.extend(model.rect_subpaths(start, base_y + underline[0], extent, underline[1]))
    return out


def _layout_vertical_on_path(layout, pm, anchor, cap, gap, align, col_step):
    """Upright characters stacked along the path (Vertical Path Text).

    Each character's top points back along the path and its baseline runs
    across it, so on a path drawn top to bottom the text reads downwards
    with upright letters.  Extra lines become neighbouring columns.
    """
    out = []
    char_step = cap * 1.35
    for k, line in enumerate(layout["lines"]):
        glyphs = line["glyphs"]
        length = char_step * len(glyphs)
        start = anchor - align * length
        across = gap + k * col_step  # columns to the right of the path
        for i, g in enumerate(glyphs):
            px, py, tx, ty = pm.point_at(start + (i + 0.5) * char_step)
            rx, ry = ty, -tx          # glyph "right" across the path
            cu = g["x"] + g["advance"] / 2.0

            def place(x, y, px=px, py=py, tx=tx, ty=ty, rx=rx, ry=ry, cu=cu):
                u = x - cu + across
                v = y + cap / 2.0      # centre the cap height on the path
                return (px + u * rx + v * tx, py + u * ry + v * ty)

            if g["subpaths"]:
                out.extend(model.map_subpaths(g["subpaths"], place))
    return out


def text_shape_subpaths(sh):
    """World subpaths for a live text shape (straight or on a path)."""
    style = dict(
        width=float(sh.get("width", 1.0)),
        bold=bool(sh.get("bold", False)),
        italic=bool(sh.get("italic", False)),
        underline=bool(sh.get("underline", False)),
    )
    pt = sh.get("path_text")
    if not pt:
        return model.translate_subpaths(straight_text_subpaths(sh), sh["x"], sh["y"])
    layout = fonts.layout_glyphs(sh["text"], sh["font"], float(sh["size"]),
                                 float(sh.get("tracking", 0.0)), kerning=text_kerning(sh),
                                 **style)
    return layout_on_path(layout, pt, float(sh.get("line_spacing", 1.2)))


def attach(sh, guide_subpaths, source_id=None, side="outside", align="center",
           start=None, at=None, flip=False, offset=0.0, source_sig=None, vertical=False,
           arc=None):
    """Turn text shape ``sh`` into path text on ``guide_subpaths`` (in place)."""
    guide = copy.deepcopy(guide_subpaths)
    if start is None:
        start = default_start(guide, at)
    sh["path_text"] = default_options(
        path=guide, source_id=source_id,
        source_sig=source_sig if source_sig is not None else path_signature(guide),
        side=side if side in SIDES else "outside",
        align=align if align in ALIGNS else "center",
        start=float(start), flip=bool(flip), offset=float(offset),
        vertical=bool(vertical), arc=dict(arc) if arc else None)
    sync_anchor(sh)
    return sh


def sync_anchor(sh):
    """Keep the text's x/y at its anchor point so translations stay consistent."""
    pt = sh.get("path_text")
    if not pt:
        return
    ap = anchor_point(pt)
    if ap is not None:
        sh["x"], sh["y"] = float(ap[0]), float(ap[1])
