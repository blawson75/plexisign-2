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

from .model import node

FONT_EXTENSIONS = (".ttf", ".otf")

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


def outline_text(text, font_id, size, tracking=0.0, line_spacing=1.2):
    """Return subpaths (mm, y down) for ``text`` with baseline origin at 0,0.

    Multiple lines are laid out downwards using ``line_spacing`` (a multiple
    of the font size).
    """
    path = font_path(font_id)
    key = (path, text, round(float(size), 5), round(float(tracking), 5), round(float(line_spacing), 5))
    cached = _outline_cache.get(key)
    if cached is not None:
        return copy.deepcopy(cached)

    h = _handle(path)
    upem = h.upem
    scale = float(size) / upem
    subpaths = []
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for line_no, line in enumerate(lines):
        if not line:
            continue
        buf = hb.Buffer()
        buf.add_str(line)
        buf.guess_segment_properties()
        hb.shape(h.hb_font, buf, {
            "kern": True, "liga": False, "clig": False, "dlig": False, "calt": False,
        })
        cursor_x = 0.0
        base_y = line_no * float(size) * float(line_spacing)
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            gid = info.codepoint
            if 0 <= gid < len(h.glyph_order):
                glyph_name = h.glyph_order[gid]
                ox = cursor_x + pos.x_offset * scale
                oy = base_y - pos.y_offset * scale

                def transform(x, y, ox=ox, oy=oy):
                    return (ox + x * scale, oy - y * scale)

                pen = _OutlinePen(h.glyph_set, transform)
                try:
                    h.glyph_set[glyph_name].draw(pen)
                except Exception:
                    pass
                pen._finish(False)
                subpaths.extend(pen.subpaths)
            cursor_x += pos.x_advance * scale + float(tracking)
    if len(_outline_cache) > 256:
        _outline_cache.clear()
    _outline_cache[key] = copy.deepcopy(subpaths)
    return subpaths
