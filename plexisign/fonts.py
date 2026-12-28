"""Font discovery and text-to-outline conversion.

Text is shaped with HarfBuzz (kerning and glyph advances) and outlines are
read with fontTools.  Quadratic TrueType curves are converted exactly to
cubic Bezier segments.  Resulting geometry is in millimetres, y down, with
the baseline origin at (0, 0); callers translate it into place.
"""

from __future__ import annotations

import copy
import os
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

from . import geometry
from .model import node, rect_subpaths

FONT_EXTENSIONS = (".ttf", ".otf")

# Synthetic italic shear (horizontal offset per millimetre of height).
ITALIC_SHEAR = 0.21

_APP_FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"
_USER_FONT_DIRS = [
    Path.home() / ".fonts",
    Path.home() / ".local" / "share" / "fonts",
    Path("/usr/local/share/fonts"),
    Path("/usr/share/fonts"),
]

_font_index = None  # list of dicts: id, path, family, style, label


class FontError(Exception):
    pass


def font_dirs():
    dirs = []
    env = os.environ.get("PLEXISIGN_FONT_DIRS", "")
    for part in env.split(os.pathsep):
        if part:
            dirs.append(Path(part).expanduser())
    dirs.append(_APP_FONT_DIR)
    dirs.extend(_USER_FONT_DIRS)
    return [d for d in dirs if d.is_dir()]


def _read_names(path):
    family = style = None
    try:
        tt = TTFont(path, fontNumber=0, lazy=True)
        name_table = tt["name"]
        family = name_table.getDebugName(16) or name_table.getDebugName(1)
        style = name_table.getDebugName(17) or name_table.getDebugName(2)
        tt.close()
    except Exception:
        pass
    if not family:
        family = Path(path).stem
    return family, (style or "Regular")


def _scan():
    global _font_index
    if _font_index is not None:
        return _font_index
    found = {}
    for root in font_dirs():
        for dirpath, _dirnames, filenames in os.walk(root):
            for fn in filenames:
                if not fn.lower().endswith(FONT_EXTENSIONS):
                    continue
                full = os.path.join(dirpath, fn)
                if full in found:
                    continue
                family, style = _read_names(full)
                label = family if style.lower() in ("regular", "book", "normal") else f"{family} {style}"
                found[full] = {
                    "id": full,
                    "path": full,
                    "family": family,
                    "style": style,
                    "label": label,
                }
    index = sorted(found.values(), key=lambda f: f["label"].lower())
    _font_index = index
    return index


def refresh_fonts():
    global _font_index
    _font_index = None
    return _scan()


def list_fonts():
    """Return available fonts sorted by display label."""
    return [dict(f) for f in _scan()]


def font_path(font_id):
    if font_id and os.path.isfile(font_id):
        return font_id
    for f in _scan():
        if f["id"] == font_id:
            return f["path"]
    raise FontError(f"font not found: {font_id}")


# ---------------------------------------------------------------------------
# Outline pen
# ---------------------------------------------------------------------------

class _OutlinePen(BasePen):
    def __init__(self, glyph_set, transform):
        super().__init__(glyph_set)
        self._transform = transform
        self.subpaths = []
        self._nodes = None

    def _pt(self, p):
        return self._transform(p[0], p[1])

    def _moveTo(self, pt):
        self._finish(False)
        x, y = self._pt(pt)
        self._nodes = [node(x, y)]

    def _lineTo(self, pt):
        if self._nodes is None:
            return
        x, y = self._pt(pt)
        self._nodes.append(node(x, y))

    def _curveToOne(self, p1, p2, p3):
        if self._nodes is None:
            return
        x1, y1 = self._pt(p1)
        x2, y2 = self._pt(p2)
        x3, y3 = self._pt(p3)
        self._nodes[-1]["ox"], self._nodes[-1]["oy"] = x1, y1
        self._nodes.append(node(x3, y3, ix=x2, iy=y2))

    def _qCurveToOne(self, p1, p2):
        if self._nodes is None:
            return
        p0 = self._getCurrentPoint()
        c1 = (p0[0] + (2.0 / 3.0) * (p1[0] - p0[0]), p0[1] + (2.0 / 3.0) * (p1[1] - p0[1]))
        c2 = (p2[0] + (2.0 / 3.0) * (p1[0] - p2[0]), p2[1] + (2.0 / 3.0) * (p1[1] - p2[1]))
        self._curveToOne(c1, c2, p2)

    def _closePath(self):
        self._finish(True)

    def _endPath(self):
        self._finish(False)

    def _finish(self, closed):
        nodes = self._nodes
        self._nodes = None
        if not nodes:
            return
        if closed and len(nodes) > 1:
            first, last = nodes[0], nodes[-1]
            if abs(first["x"] - last["x"]) < 1e-6 and abs(first["y"] - last["y"]) < 1e-6:
                first["ix"], first["iy"] = last["ix"], last["iy"]
                nodes.pop()
        if len(nodes) < 2:
            return
        # mark smooth nodes (colinear handles on opposite sides)
        n = len(nodes)
        for i, nd in enumerate(nodes):
            has_in = abs(nd["ix"] - nd["x"]) > 1e-9 or abs(nd["iy"] - nd["y"]) > 1e-9
            has_out = abs(nd["ox"] - nd["x"]) > 1e-9 or abs(nd["oy"] - nd["y"]) > 1e-9
            if not (has_in and has_out):
                continue
            ax, ay = nd["ix"] - nd["x"], nd["iy"] - nd["y"]
            bx, by = nd["ox"] - nd["x"], nd["oy"] - nd["y"]
            la, lb = (ax * ax + ay * ay) ** 0.5, (bx * bx + by * by) ** 0.5
            if la < 1e-9 or lb < 1e-9:
                continue
            cross = abs(ax * by - ay * bx) / (la * lb)
            dot = (ax * bx + ay * by) / (la * lb)
            if cross < 0.03 and dot < -0.9:
                nd["s"] = True
        self.subpaths.append({"nodes": nodes, "closed": closed})


# ---------------------------------------------------------------------------
# Shaping
# ---------------------------------------------------------------------------

_hb_cache = {}
_outline_cache = {}


class _FontHandle:
    def __init__(self, path):
        self.path = path
        self.tt = TTFont(path, fontNumber=0)
        self.upem = self.tt["head"].unitsPerEm
        self.glyph_order = self.tt.getGlyphOrder()
        self.glyph_set = self.tt.getGlyphSet()
        blob = hb.Blob.from_file_path(path)
        self.face = hb.Face(blob)
        self.hb_font = hb.Font(self.face)
        self.hb_font.scale = (self.upem, self.upem)


def _handle(path):
    h = _hb_cache.get(path)
    if h is None:
        h = _FontHandle(path)
        _hb_cache[path] = h
    return h


def _glyph_subpaths(h, gid, ox, oy, scale, width, italic, bold_mm):
    """Outline one shaped glyph with its origin placed at (ox, oy)."""
    if not 0 <= gid < len(h.glyph_order):
        return []
    glyph_name = h.glyph_order[gid]

    def transform(x, y):
        gx = x * scale * width
        gy = -y * scale
        if italic:
            gx -= ITALIC_SHEAR * gy
        return (ox + gx, oy + gy)

    pen = _OutlinePen(h.glyph_set, transform)
    try:
        h.glyph_set[glyph_name].draw(pen)
    except Exception:
        pass
    pen._finish(False)
    if bold_mm:
        return geometry.offset_subpaths(pen.subpaths, bold_mm, join="round")
    return pen.subpaths


def _shape_line(h, line):
    buf = hb.Buffer()
    buf.add_str(line)
    buf.guess_segment_properties()
    hb.shape(h.hb_font, buf, {
        "kern": True, "liga": False, "clig": False, "dlig": False, "calt": False,
    })
    return buf


def cap_height(font_id, size):
    """Height of capital letters in mm for ``font_id`` at ``size``."""
    h = _handle(font_path(font_id))
    cap = 0
    try:
        cap = int(getattr(h.tt["OS/2"], "sCapHeight", 0) or 0)
    except Exception:  # noqa: BLE001
        cap = 0
    if cap <= 0:
        cap = int(h.upem * 0.7)
    return float(size) * cap / h.upem


def measure_line(text, font_id, size, tracking=0.0, width=1.0):
    """Advance width (mm) of one line of text, without outlining it."""
    if not text:
        return 0.0
    h = _handle(font_path(font_id))
    scale = float(size) / h.upem
    buf = _shape_line(h, text)
    total = sum(pos.x_advance for pos in buf.glyph_positions) * scale * float(width)
    n = len(buf.glyph_positions)
    return max(0.0, total + float(tracking) * (n - 1))


def layout_glyphs(text, font_id, size, tracking=0.0, width=1.0, bold=False,
                  italic=False, underline=False, kerning=None):
    """Shape ``text`` and return each glyph's outline separately.

    Used for text that follows a path, where every glyph is placed and
    rotated on its own.  Returns ``{"lines": [...], "cap_height", "size",
    "underline"}``; each line is ``{"glyphs": [...], "width"}`` and each glyph
    ``{"x", "advance", "subpaths"}`` with subpaths in line coordinates (the
    baseline at y = 0, the line starting at x = 0).  ``underline`` is
    ``(y_offset, thickness)`` when underlining is on, otherwise ``None``.
    ``kerning`` maps a character index in ``text`` to extra space (mm) added
    after that character; each glyph also reports its character ``index``.
    """
    path = font_path(font_id)
    size = float(size)
    tracking = float(tracking)
    width = float(width)
    h = _handle(path)
    scale = size / h.upem
    bold_mm = max(size * 0.03, 0.12) if bold else 0.0
    kerning = kerning or {}
    out_lines = []
    line_start = 0
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        glyphs = []
        cursor_x = 0.0
        if line:
            buf = _shape_line(h, line)
            for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
                adv = pos.x_advance * scale * width
                subs = _glyph_subpaths(h, info.codepoint,
                                       cursor_x + pos.x_offset * scale * width,
                                       -pos.y_offset * scale, scale, width,
                                       bool(italic), bold_mm)
                index = line_start + info.cluster
                glyphs.append({"x": cursor_x, "advance": adv, "subpaths": subs,
                               "char": line[info.cluster] if info.cluster < len(line) else "",
                               "index": index})
                cursor_x += adv + tracking + float(kerning.get(index, 0.0))
        last_kern = float(kerning.get(glyphs[-1]["index"], 0.0)) if glyphs else 0.0
        out_lines.append({"glyphs": glyphs,
                          "width": max(cursor_x - tracking - last_kern, 0.0) if glyphs else 0.0})
        line_start += len(line) + 1
    return {
        "lines": out_lines,
        "size": size,
        "cap_height": cap_height(font_id, size),
        "underline": (size * 0.12, max(size * 0.06, 0.2)) if underline else None,
    }


def outline_text(text, font_id, size, tracking=0.0, line_spacing=1.2,
                 width=1.0, bold=False, italic=False, underline=False):
    """Return subpaths (mm, y down) for ``text`` with baseline origin at 0,0.

    Multiple lines are laid out downwards using ``line_spacing`` (a multiple
    of the font size).  ``tracking`` adds space between characters in
    millimetres, ``width`` scales character widths horizontally (1.0 is
    normal), and ``bold``, ``italic`` and ``underline`` apply synthetic
    styling to the generated outlines so every style remains cuttable.
    """
    path = font_path(font_id)
    size = float(size)
    tracking = float(tracking)
    line_spacing = float(line_spacing)
    width = float(width)
    bold = bool(bold)
    italic = bool(italic)
    underline = bool(underline)
    key = (path, text, round(size, 5), round(tracking, 5), round(line_spacing, 5),
           round(width, 5), bold, italic, underline)
    cached = _outline_cache.get(key)
    if cached is not None:
        return copy.deepcopy(cached)

    h = _handle(path)
    upem = h.upem
    scale = size / upem
    bold_mm = max(size * 0.03, 0.12) if bold else 0.0
    underline_mm = max(size * 0.06, 0.2) if underline else 0.0
    subpaths = []
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for line_no, line in enumerate(lines):
        if not line:
            continue
        buf = _shape_line(h, line)
        cursor_x = 0.0
        base_y = line_no * size * line_spacing
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            ox = cursor_x + pos.x_offset * scale * width
            oy = base_y - pos.y_offset * scale
            subpaths.extend(_glyph_subpaths(h, info.codepoint, ox, oy, scale, width,
                                            italic, bold_mm))
            cursor_x += pos.x_advance * scale * width + tracking
        if underline_mm:
            line_width = max(cursor_x - tracking, 0.0)
            if line_width > 1e-6:
                y0 = base_y + size * 0.12
                subpaths.extend(rect_subpaths(0.0, y0, line_width, underline_mm))
    if len(_outline_cache) > 256:
        _outline_cache.clear()
    _outline_cache[key] = copy.deepcopy(subpaths)
    return subpaths
