"""Read vector artwork from DXF, PDF / AI and EPS files.

Each reader returns ``{"shapes": [...], "notes": [...], "page": {"w", "h"} | None}``
with geometry in millimetres, y pointing down, ready to add to a document.
They are deliberately self-contained (no extra dependencies) and cover the
drawing operations typical sign / CAD / vector exporters write:

* DXF (ASCII): LINE, LWPOLYLINE and POLYLINE (with arc bulges), CIRCLE, ARC,
  ELLIPSE, SPLINE and block INSERTs, using ``$INSUNITS`` for the scale.
* PDF (and PDF-based .ai): filled / stroked paths and their colours on the
  first page, including Form XObjects, compressed streams and object streams.
* EPS / PostScript (and PostScript-based .ai): path construction, painting,
  colours and transforms, plus the small ``/name { ... } bind def`` procedure
  dictionaries most exporters define.

Text, images, gradients and clipping are not imported; the notes say so.
"""

from __future__ import annotations

import math
import re
import zlib

from . import model
from .model import make_shape, node

PT_MM = 25.4 / 72.0

VECTOR_EXTENSIONS = (".dxf", ".pdf", ".ai", ".eps", ".ps")
IMAGE_EXTENSIONS = (".png", ".webp", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff")


class ImportError_(Exception):
    """A file could not be read as the expected format."""


# ---------------------------------------------------------------------------
# shared helpers
# ---------------------------------------------------------------------------

def _hex(rgb):
    r, g, b = (max(0.0, min(1.0, float(v))) for v in rgb)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def _cmyk(c, m, y, k):
    return ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))


def _same_geometry(a, b, eps=1e-3):
    """True when two subpath lists trace the same outlines.

    Closed subpaths may start at a different node or run the other way
    (exporters often stroke from another corner, or direction, than they fill).
    """
    def same_nodes(xs, ys):
        return all(abs(na[k] - nb[k]) <= eps for na, nb in zip(xs, ys)
                   for k in ("x", "y", "ix", "iy", "ox", "oy"))
    if len(a) != len(b):
        return False
    for sa, sb in zip(a, b):
        na, nb = sa["nodes"], sb["nodes"]
        if bool(sa.get("closed")) != bool(sb.get("closed")) or len(na) != len(nb):
            return False
        if not sa.get("closed"):
            if not same_nodes(na, nb):
                return False
            continue
        rev = model.reverse_subpath(sb)["nodes"]
        if not any(same_nodes(na, cand[r:] + cand[:r])
                   for cand in (nb, rev) for r in range(len(nb))):
            return False
    return True


class _PathPainter:
    """Collects painted paths as shapes (shared by the PDF and EPS readers)."""

    def __init__(self, to_mm):
        self.to_mm = to_mm          # device (x, y) -> document mm (x, y)
        self.shapes = []
        self.subpaths = []          # current path, document mm
        self.cur = None
        self.start = None

    # path construction (points already in device space)
    def move(self, x, y):
        self._flush_open()
        mx, my = self.to_mm(x, y)
        self.subpaths.append({"nodes": [node(mx, my)], "closed": False})
        self.cur = self.start = (x, y)

    def line(self, x, y):
        if self.cur is None:
            return self.move(x, y)
        mx, my = self.to_mm(x, y)
        self.subpaths[-1]["nodes"].append(node(mx, my))
        self.cur = (x, y)

    def curve(self, x1, y1, x2, y2, x3, y3):
        if self.cur is None:
            self.move(x1, y1)
        a = self.to_mm(x1, y1)
        b = self.to_mm(x2, y2)
        e = self.to_mm(x3, y3)
        last = self.subpaths[-1]["nodes"][-1]
        last["ox"], last["oy"] = a
        self.subpaths[-1]["nodes"].append(node(e[0], e[1], ix=b[0], iy=b[1]))
        self.cur = (x3, y3)

    @staticmethod
    def _close_sub(sub):
        nodes = sub["nodes"]
        if len(nodes) > 1:
            f, l_ = nodes[0], nodes[-1]
            if abs(f["x"] - l_["x"]) < 1e-3 and abs(f["y"] - l_["y"]) < 1e-3:
                f["ix"], f["iy"] = l_["ix"], l_["iy"]
                nodes.pop()
        sub["closed"] = True

    def close(self):
        if self.subpaths and self.cur is not None:
            self._close_sub(self.subpaths[-1])
            self.cur = self.start

    def _flush_open(self):
        pass

    def clear(self):
        self.subpaths = []
        self.cur = self.start = None

    def paint(self, fill=None, stroke=None, width=0.0, evenodd=False):
        subs = [s for s in self.subpaths if len(s["nodes"]) >= 2]
        self.clear()
        if not subs:
            return
        if fill is not None:
            for sub in subs:  # filling closes every subpath implicitly
                if not sub["closed"]:
                    self._close_sub(sub)
            subs = [s for s in subs if len(s["nodes"]) >= 3 or not s["closed"]]
            if not subs:
                return
        prev = self.shapes[-1] if self.shapes else None
        # a stroke painted right after a fill of the same path is one shape
        if (fill is None and stroke is not None and prev is not None
                and prev.get("stroke") in (None, "none") and _same_geometry(prev["subpaths"], subs)):
            prev["stroke"] = stroke
            prev["stroke_width"] = float(width)
            return
        self.shapes.append(make_shape(subpaths=subs, name="Path", fill=fill,
                                      stroke=stroke, stroke_width=float(width) if stroke else 0.0))


def place_on_page(shapes, page):
    """Move shapes to the page's top-left margin if they fall outside it."""
    boxes = [b for b in (model.subpaths_bbox(s["subpaths"]) for s in shapes) if b]
    if not boxes:
        return
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[2] for b in boxes)
    y1 = max(b[3] for b in boxes)
    if x0 >= -1e-6 and y0 >= -1e-6 and x1 <= page["w"] + 1e-6 and y1 <= page["h"] + 1e-6:
        return
    for sh in shapes:
        model.translate_shape(sh, 10.0 - x0, 10.0 - y0)


# ---------------------------------------------------------------------------
# DXF
# ---------------------------------------------------------------------------

_DXF_UNITS = {0: 1.0, 1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0, 8: 0.0000254,
              9: 0.0254, 10: 914.4, 14: 100.0}
# AutoCAD colour index 1-7 (other indices fall back to black)
_ACI = {1: "#ff0000", 2: "#ffff00", 3: "#00ff00", 4: "#00ffff", 5: "#0000ff",
        6: "#ff00ff", 7: "#000000"}


def _dxf_pairs(text):
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    pairs = []
    for i in range(0, len(lines) - 1, 2):
        code = lines[i].strip()
        if not code:
            continue
        try:
            pairs.append((int(code), lines[i + 1].strip()))
        except ValueError:
            raise ImportError_("not an ASCII DXF file (binary DXF is not supported)")
    return pairs


def _dxf_entities(pairs, i, end_names):
    """Group pairs into entities until one of ``end_names``; returns (list, i)."""
    out = []
    while i < len(pairs):
        code, value = pairs[i]
        if code == 0 and value in end_names:
            return out, i
        if code == 0:
            ent = {"type": value, "codes": []}
            i += 1
            while i < len(pairs) and pairs[i][0] != 0:
                ent["codes"].append(pairs[i])
                i += 1
            out.append(ent)
            continue
        i += 1
    return out, i


def _first(ent, code, default=None, cast=float):
    for c, v in ent["codes"]:
        if c == code:
            try:
                return cast(v)
            except ValueError:
                return default
    return default


def _all(ent, code, cast=float):
    out = []
    for c, v in ent["codes"]:
        if c == code:
            try:
                out.append(cast(v))
            except ValueError:
                pass
    return out


def _bulge_points(p0, p1, bulge, max_step=math.radians(5)):
    """Points along an arc segment (excluding p0) for a polyline bulge."""
    if abs(bulge) < 1e-9:
        return [p1]
    theta = 4.0 * math.atan(bulge)
    chord = math.dist(p0, p1)
    if chord < 1e-12:
        return [p1]
    r = chord / (2.0 * math.sin(abs(theta) / 2.0))
    mx, my = (p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0
    d = math.sqrt(max(r * r - (chord / 2.0) ** 2, 0.0))
    ux, uy = (p1[0] - p0[0]) / chord, (p1[1] - p0[1]) / chord
    sign = 1.0 if (bulge > 0) == (abs(theta) < math.pi) else -1.0
    cx, cy = mx - uy * d * sign, my + ux * d * sign
    a0 = math.atan2(p0[1] - cy, p0[0] - cx)
    n = max(2, int(math.ceil(abs(theta) / max_step)))
    pts = [(cx + r * math.cos(a0 + theta * k / n), cy + r * math.sin(a0 + theta * k / n))
           for k in range(1, n)]
    return pts + [p1]


def _poly_points(verts, bulges, closed):
    if not verts:
        return []
    pts = [verts[0]]
    n = len(verts)
    last = n if closed else n - 1
    for k in range(last):
        a, b = verts[k], verts[(k + 1) % n]
        pts.extend(_bulge_points(a, b, bulges[k] if k < len(bulges) else 0.0))
    if closed and len(pts) > 1 and math.dist(pts[0], pts[-1]) < 1e-9:
        pts.pop()
    return pts


def _arc_points(cx, cy, rx, ry, rot, t0, t1, max_step=math.radians(5)):
    span = t1 - t0
    n = max(2, int(math.ceil(abs(span) / max_step)))
    c, s = math.cos(rot), math.sin(rot)
    out = []
    for k in range(n + 1):
        t = t0 + span * k / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((cx + x * c - y * s, cy + x * s + y * c))
    return out


def _bspline_points(ctrl, knots, degree, weights=None, samples=None):
    n = len(ctrl)
    if n < 2:
        return list(ctrl)
    p = max(1, min(degree, n - 1))
    if len(knots) != n + p + 1:
        knots = [0.0] * (p + 1) + [float(i) for i in range(1, n - p)] + [float(n - p)] * (p + 1)
    w = weights if weights and len(weights) == n else [1.0] * n
    lo, hi = knots[p], knots[n]
    samples = samples or max(16, n * 12)
    out = []
    for k in range(samples + 1):
        t = lo + (hi - lo) * k / samples
        if t >= hi:
            t = hi - 1e-12 * max(1.0, abs(hi))
        span = p
        while span < n - 1 and knots[span + 1] <= t:
            span += 1
        d = [(ctrl[j][0] * w[j], ctrl[j][1] * w[j], w[j]) for j in range(span - p, span + 1)]
        for r in range(1, p + 1):
            for j in range(p, r - 1, -1):
                i = span - p + j
                denom = knots[i + p - r + 1] - knots[i]
                a = 0.0 if denom == 0 else (t - knots[i]) / denom
                d[j] = tuple((1 - a) * d[j - 1][q] + a * d[j][q] for q in range(3))
        x, y, ww = d[p]
        out.append((x / ww, y / ww) if ww else (x, y))
    return out


def _islands(rings):
    """Group closed outlines into shapes: each outer outline with its holes."""
    from .geometry import point_in_ring

    def area(pts):
        return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2.0
    closed = [r + [r[0]] for r in rings]
    depth = []
    parent = []
    for i, r in enumerate(rings):
        x, y = r[0]
        containers = [j for j, ring in enumerate(closed) if j != i and point_in_ring(x, y, ring)]
        depth.append(len(containers))
        parent.append(min(containers, key=lambda j: area(rings[j])) if containers else None)
    groups = {}
    for i in range(len(rings)):
        owner = i if depth[i] % 2 == 0 else parent[i]
        groups.setdefault(owner, []).append(i)
    return [[model.subpath_from_points(rings[i], True) for i in sorted(members)]
            for _, members in sorted(groups.items(), key=lambda kv: kv[0])]


def parse_dxf(text, page_h=600.0):
    """Read an ASCII DXF; y is flipped against ``page_h`` (mm)."""
    pairs = _dxf_pairs(text)
    if not pairs:
        raise ImportError_("empty DXF file")
    notes = []
    scale = 1.0
    blocks = {}
    entities = []
    i = 0
    while i < len(pairs):
        code, value = pairs[i]
        if code == 0 and value == "SECTION" and i + 1 < len(pairs):
            name = pairs[i + 1][1]
            i += 2
            if name == "HEADER":
                while i < len(pairs) and not (pairs[i][0] == 0 and pairs[i][1] == "ENDSEC"):
                    if pairs[i] == (9, "$INSUNITS") and i + 1 < len(pairs):
                        try:
                            scale = _DXF_UNITS.get(int(pairs[i + 1][1]), 1.0)
                        except ValueError:
                            pass
                    i += 1
            elif name == "BLOCKS":
                while i < len(pairs) and not (pairs[i][0] == 0 and pairs[i][1] == "ENDSEC"):
                    if pairs[i] == (0, "BLOCK"):
                        head, i = _dxf_entities(pairs, i, ("ENDBLK", "ENDSEC"))
                        # head[0] is the BLOCK entity itself
                        blk = head[0] if head else {"codes": []}
                        bname = _first(blk, 2, "", str)
                        base = (_first(blk, 10, 0.0), _first(blk, 20, 0.0))
                        blocks[bname] = (base, head[1:])
                    i += 1
            elif name == "ENTITIES":
                entities, i = _dxf_entities(pairs, i, ("ENDSEC",))
            continue
        i += 1

    layers = {}   # layer -> {"closed": [...], "open": [...], "color": str}
    skipped = set()

    def emit(layer, color, pts, closed):
        if len(pts) < 2:
            return
        entry = layers.setdefault(layer, {"closed": [], "open": [], "color": color})
        entry["closed" if closed and len(pts) >= 3 else "open"].append((pts, closed))

    def walk(ents, xf, depth=0):
        k = 0
        while k < len(ents):
            ent = ents[k]
            t = ent["type"]
            layer = _first(ent, 8, "0", str)
            color = _ACI.get(_first(ent, 62, 0, int))
            if t == "LINE":
                emit(layer, color, [xf((_first(ent, 10, 0.0), _first(ent, 20, 0.0))),
                                    xf((_first(ent, 11, 0.0), _first(ent, 21, 0.0)))], False)
            elif t == "LWPOLYLINE":
                xs, ys = _all(ent, 10), _all(ent, 20)
                verts = list(zip(xs, ys))
                bulges = [0.0] * len(verts)
                vi = -1
                for c, v in ent["codes"]:
                    if c == 10:
                        vi += 1
                    elif c == 42 and 0 <= vi < len(bulges):
                        bulges[vi] = float(v)
                closed = bool(_first(ent, 70, 0, int) & 1)
                emit(layer, color, [xf(p) for p in _poly_points(verts, bulges, closed)], closed)
            elif t == "POLYLINE":
                flags = _first(ent, 70, 0, int)
                verts, bulges = [], []
                k += 1
                while k < len(ents) and ents[k]["type"] == "VERTEX":
                    v = ents[k]
                    if not (_first(v, 70, 0, int) & 16):  # skip spline frame points
                        verts.append((_first(v, 10, 0.0), _first(v, 20, 0.0)))
                        bulges.append(_first(v, 42, 0.0))
                    k += 1
                if flags & (16 | 64):
                    skipped.add("3-D meshes")
                else:
                    closed = bool(flags & 1)
                    emit(layer, color, [xf(p) for p in _poly_points(verts, bulges, closed)],
                         closed)
                continue  # k already points past the SEQEND / next entity
            elif t == "CIRCLE":
                cx, cy, r = _first(ent, 10, 0.0), _first(ent, 20, 0.0), _first(ent, 40, 0.0)
                emit(layer, color, [xf(p) for p in _arc_points(cx, cy, r, r, 0, 0, 2 * math.pi)][:-1],
                     True)
            elif t == "ARC":
                cx, cy, r = _first(ent, 10, 0.0), _first(ent, 20, 0.0), _first(ent, 40, 0.0)
                a0, a1 = math.radians(_first(ent, 50, 0.0)), math.radians(_first(ent, 51, 360.0))
                if a1 <= a0:
                    a1 += 2 * math.pi
                emit(layer, color, [xf(p) for p in _arc_points(cx, cy, r, r, 0, a0, a1)], False)
            elif t == "ELLIPSE":
                cx, cy = _first(ent, 10, 0.0), _first(ent, 20, 0.0)
                mx, my = _first(ent, 11, 1.0), _first(ent, 21, 0.0)
                ratio = _first(ent, 40, 1.0)
                t0, t1 = _first(ent, 41, 0.0), _first(ent, 42, 2 * math.pi)
                if t1 <= t0:
                    t1 += 2 * math.pi
                rx = math.hypot(mx, my)
                full = abs((t1 - t0) - 2 * math.pi) < 1e-6
                pts = _arc_points(cx, cy, rx, rx * ratio, math.atan2(my, mx), t0, t1)
                emit(layer, color, [xf(p) for p in (pts[:-1] if full else pts)], full)
            elif t == "SPLINE":
                degree = _first(ent, 71, 3, int)
                knots = _all(ent, 40)
                ctrl = list(zip(_all(ent, 10), _all(ent, 20)))
                weights = _all(ent, 41)
                closed = bool(_first(ent, 70, 0, int) & 1)
                if ctrl:
                    pts = _bspline_points(ctrl, knots, degree, weights)
                else:
                    pts = list(zip(_all(ent, 11), _all(ent, 21)))
                if closed and len(pts) > 2 and math.dist(pts[0], pts[-1]) < 1e-9:
                    pts = pts[:-1]
                emit(layer, color, [xf(p) for p in pts], closed)
            elif t == "INSERT" and depth < 8:
                name = _first(ent, 2, "", str)
                if name in blocks:
                    (bx, by), bents = blocks[name]
                    ix, iy = _first(ent, 10, 0.0), _first(ent, 20, 0.0)
                    sx, sy = _first(ent, 41, 1.0), _first(ent, 42, 1.0)
                    rot = math.radians(_first(ent, 50, 0.0))
                    c, s = math.cos(rot), math.sin(rot)

                    def inner(p, bx=bx, by=by, ix=ix, iy=iy, sx=sx, sy=sy, c=c, s=s):
                        x, y = (p[0] - bx) * sx, (p[1] - by) * sy
                        return xf((ix + x * c - y * s, iy + x * s + y * c))
                    walk(bents, inner, depth + 1)
            elif t in ("TEXT", "MTEXT", "DIMENSION", "HATCH", "IMAGE", "SOLID", "3DFACE",
                       "ATTRIB", "ATTDEF"):
                skipped.add(t.lower())
            k += 1

    walk(entities, lambda p: (p[0], p[1]))

    shapes = []
    for layer, entry in layers.items():
        def to_doc(pts):
            return [(x * scale, page_h - y * scale) for x, y in pts]
        if entry["closed"]:
            for subs in _islands([to_doc(p) for p, _ in entry["closed"]]):
                shapes.append(make_shape(subpaths=subs, name=f"DXF {layer}",
                                         fill=entry["color"] or model.DEFAULT_FILL,
                                         stroke=model.DEFAULT_STROKE,
                                         stroke_width=model.DEFAULT_STROKE_WIDTH))
        if entry["open"]:
            subs = [model.subpath_from_points(to_doc(p), False) for p, _ in entry["open"]]
            shapes.append(make_shape(subpaths=subs, name=f"DXF {layer} (lines)", fill=None,
                                     stroke=entry["color"] or "#0f172a", stroke_width=0.3))
    if skipped:
        notes.append("Not imported: " + ", ".join(sorted(skipped)) + ".")
    return {"shapes": shapes, "notes": notes, "page": None}


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------

class _Ref:
    __slots__ = ("num",)

    def __init__(self, num):
        self.num = num


class _Name(str):
    pass


class _Op(str):
    pass


class _Stream:
    def __init__(self, d, raw):
        self.dict = d
        self.raw = raw


_DELIMS = b"()<>[]{}/%"
_WS = b" \t\r\n\f\x00"


class _Lexer:
    def __init__(self, data, pos=0):
        self.data = data
        self.pos = pos

    def _skip(self):
        d = self.data
        while self.pos < len(d):
            ch = d[self.pos]
            if ch in _WS:
                self.pos += 1
            elif ch == 0x25:  # %
                while self.pos < len(d) and d[self.pos] not in b"\r\n":
                    self.pos += 1
            else:
                break

    def token(self):
        self._skip()
        d = self.data
        if self.pos >= len(d):
            return None
        ch = d[self.pos]
        if ch == 0x2F:  # /name
            j = self.pos + 1
            while j < len(d) and d[j] not in _WS and d[j] not in _DELIMS:
                j += 1
            name = d[self.pos + 1:j].decode("latin-1")
            name = re.sub(r"#([0-9a-fA-F]{2})", lambda m: chr(int(m.group(1), 16)), name)
            self.pos = j
            return _Name(name)
        if ch == 0x28:  # (string)
            depth, j, out = 1, self.pos + 1, bytearray()
            while j < len(d) and depth:
                c = d[j]
                if c == 0x5C and j + 1 < len(d):
                    out.append(d[j + 1])
                    j += 2
                    continue
                if c == 0x28:
                    depth += 1
                elif c == 0x29:
                    depth -= 1
                    if not depth:
                        break
                out.append(c)
                j += 1
            self.pos = j + 1
            return bytes(out)
        if ch == 0x3C:
            if d[self.pos:self.pos + 2] == b"<<":
                self.pos += 2
                return _Op("<<")
            j = d.find(b">", self.pos)
            j = len(d) if j < 0 else j
            self.pos = j + 1
            return b""
        if d[self.pos:self.pos + 2] == b">>":
            self.pos += 2
            return _Op(">>")
        if ch in b"[]{}":
            self.pos += 1
            return _Op(chr(ch))
        j = self.pos
        while j < len(d) and d[j] not in _WS and d[j] not in _DELIMS:
            j += 1
        if j == self.pos:
            self.pos += 1
            return _Op(chr(ch))
        word = d[self.pos:j].decode("latin-1")
        self.pos = j
        try:
            return float(word) if any(c in word for c in ".eE") and not word.isalpha() \
                else int(word)
        except ValueError:
            return _Op(word)


def _pdf_object(lex):
    """Parse one PDF object (dict, array, ref, number, ...) from the lexer."""
    tok = lex.token()
    if isinstance(tok, _Op):
        if tok == "<<":
            out = {}
            while True:
                key = lex.token()
                if key is None or key == ">>":
                    return out
                out[str(key)] = _pdf_object(lex)
        if tok == "[":
            items = []
            while True:
                save = lex.pos
                t = lex.token()
                if t is None or t == "]":
                    return items
                lex.pos = save
                items.append(_pdf_object(lex))
        if tok in ("true", "false"):
            return tok == "true"
        if tok == "null":
            return None
        return tok
    if isinstance(tok, int):
        save = lex.pos
        t2 = lex.token()
        t3 = lex.token()
        if isinstance(t2, int) and t3 == "R":
            return _Ref(tok)
        lex.pos = save
    return tok


def _decode_stream(stream):
    data = stream.raw
    filters = stream.dict.get("Filter")
    if filters is None:
        return data
    if not isinstance(filters, list):
        filters = [filters]
    for f in filters:
        f = str(f)
        if f in ("FlateDecode", "Fl"):
            try:
                data = zlib.decompress(data)
            except zlib.error:
                data = zlib.decompressobj().decompress(data)
        elif f in ("ASCIIHexDecode", "AHx"):
            hexs = re.sub(rb"[^0-9A-Fa-f]", b"", data.split(b">")[0])
            if len(hexs) % 2:
                hexs += b"0"
            data = bytes.fromhex(hexs.decode())
        elif f in ("ASCII85Decode", "A85"):
            import base64
            body = data.strip()
            if body.startswith(b"<~"):
                body = body[2:]
            data = base64.a85decode(body.split(b"~>")[0] + b"~>", adobe=True) \
                if body else b""
        else:
            raise ImportError_(f"unsupported PDF stream filter {f}")
    return data


class _PdfFile:
    def __init__(self, data):
        if not data.lstrip()[:5].startswith(b"%PDF"):
            raise ImportError_("not a PDF file")
        self.data = data
        self.objects = {}
        for m in re.finditer(rb"(\d+)\s+(\d+)\s+obj\b", data):
            num = int(m.group(1))
            lex = _Lexer(data, m.end())
            try:
                obj = _pdf_object(lex)
            except Exception:  # noqa: BLE001 - skip damaged objects
                continue
            save = lex.pos
            nxt = lex.token()
            if nxt == "stream" and isinstance(obj, dict):
                start = lex.pos
                if data[start:start + 2] == b"\r\n":
                    start += 2
                elif data[start:start + 1] in (b"\n", b"\r"):
                    start += 1
                length = obj.get("Length")
                raw = None
                if isinstance(length, int) and data[start + length:start + length + 20].lstrip() \
                        .startswith(b"endstream"):
                    raw = data[start:start + length]
                if raw is None:
                    end = data.find(b"endstream", start)
                    raw = data[start:end if end >= 0 else len(data)].rstrip(b"\r\n")
                obj = _Stream(obj, raw)
            else:
                lex.pos = save
            self.objects[num] = obj
        for num, obj in list(self.objects.items()):
            if isinstance(obj, _Stream) and str(obj.dict.get("Type")) == "ObjStm":
                self._unpack_objstm(obj)

    def _unpack_objstm(self, stream):
        try:
            data = _decode_stream(stream)
        except Exception:  # noqa: BLE001
            return
        n = int(stream.dict.get("N", 0))
        first = int(stream.dict.get("First", 0))
        lex = _Lexer(data)
        heads = []
        for _ in range(n):
            num, off = lex.token(), lex.token()
            if isinstance(num, int) and isinstance(off, int):
                heads.append((num, off))
        for num, off in heads:
            if num in self.objects and not isinstance(self.objects[num], _Stream):
                continue
            try:
                self.objects[num] = _pdf_object(_Lexer(data, first + off))
            except Exception:  # noqa: BLE001
                continue

    def get(self, obj):
        seen = 0
        while isinstance(obj, _Ref) and seen < 32:
            obj = self.objects.get(obj.num)
            seen += 1
        return obj

    def pages(self):
        roots = [o for o in self.objects.values()
                 if isinstance(o, dict) and str(o.get("Type")) == "Pages" and "Parent" not in o]
        out = []

        def walk(node_, inherited, depth=0):
            if depth > 32 or not isinstance(node_, dict):
                return
            inh = dict(inherited)
            for key in ("MediaBox", "Resources", "CropBox"):
                if key in node_:
                    inh[key] = node_[key]
            if str(node_.get("Type")) == "Page" or "Kids" not in node_:
                page = dict(inh)
                page.update(node_)
                out.append(page)
                return
            for kid in self.get(node_.get("Kids")) or []:
                walk(self.get(kid), inh, depth + 1)
        for root in roots[:1]:
            walk(root, {})
        if not out:
            out = [o for o in self.objects.values()
                   if isinstance(o, dict) and str(o.get("Type")) == "Page"]
        return out


def _pdf_tokens(data):
    """Content-stream tokens; inline images (BI ... ID ... EI) are skipped."""
    lex = _Lexer(data)
    while True:
        save = lex.pos
        tok = lex.token()
        if tok is None:
            return
        if tok == "[":
            lex.pos = save
            yield _pdf_object(lex)
            continue
        if tok == "<<":
            lex.pos = save
            yield _pdf_object(lex)
            continue
        if tok == "BI":
            m = re.search(rb"\sEI(?=[\s]|$)", data[lex.pos:])
            lex.pos = lex.pos + (m.end() if m else len(data))
            yield _Op("BI")
            continue
        yield tok


def _mat_mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + b1 * c2, a1 * b2 + b1 * d2, c1 * a2 + d1 * c2, c1 * b2 + d1 * d2,
            e1 * a2 + f1 * c2 + e2, e1 * b2 + f1 * d2 + f2)


def _apply(m, x, y):
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


def _color_from(ops):
    nums = [float(v) for v in ops if isinstance(v, (int, float))]
    if len(nums) == 1:
        return (nums[0],) * 3
    if len(nums) == 3:
        return tuple(nums)
    if len(nums) == 4:
        return _cmyk(*nums)
    return None


class _PdfRenderer:
    def __init__(self, pdf, painter):
        self.pdf = pdf
        self.p = painter
        self.notes = set()

    def run(self, data, resources, ctm, depth=0):
        pdf, p = self.pdf, self.p
        resources = pdf.get(resources) or {}
        gs = {"ctm": ctm, "fill": (0.0, 0.0, 0.0), "stroke": (0.0, 0.0, 0.0), "lw": 1.0}
        stack = []
        ops = []
        last = (0.0, 0.0)
        for tok in _pdf_tokens(data):
            if not isinstance(tok, _Op) or tok in ("true", "false", "null"):
                ops.append(tok)
                continue
            n = [v for v in ops if isinstance(v, (int, float))]
            m = gs["ctm"]
            try:
                if tok == "q":
                    stack.append(dict(gs))
                elif tok == "Q":
                    if stack:
                        gs = stack.pop()
                elif tok == "cm" and len(n) >= 6:
                    gs["ctm"] = _mat_mul(tuple(n[-6:]), gs["ctm"])
                elif tok == "m" and len(n) >= 2:
                    last = (n[-2], n[-1])
                    p.move(*_apply(m, *last))
                elif tok == "l" and len(n) >= 2:
                    last = (n[-2], n[-1])
                    p.line(*_apply(m, *last))
                elif tok == "c" and len(n) >= 6:
                    x1, y1, x2, y2, x3, y3 = n[-6:]
                    p.curve(*_apply(m, x1, y1), *_apply(m, x2, y2), *_apply(m, x3, y3))
                    last = (x3, y3)
                elif tok == "v" and len(n) >= 4:
                    x2, y2, x3, y3 = n[-4:]
                    p.curve(*_apply(m, *last), *_apply(m, x2, y2), *_apply(m, x3, y3))
                    last = (x3, y3)
                elif tok == "y" and len(n) >= 4:
                    x1, y1, x3, y3 = n[-4:]
                    p.curve(*_apply(m, x1, y1), *_apply(m, x3, y3), *_apply(m, x3, y3))
                    last = (x3, y3)
                elif tok == "h":
                    p.close()
                elif tok == "re" and len(n) >= 4:
                    x, y, w, h = n[-4:]
                    p.move(*_apply(m, x, y))
                    p.line(*_apply(m, x + w, y))
                    p.line(*_apply(m, x + w, y + h))
                    p.line(*_apply(m, x, y + h))
                    p.close()
                    last = (x, y)
                elif tok in ("f", "F", "f*", "B", "B*", "b", "b*", "S", "s"):
                    if tok in ("b", "b*", "s"):
                        p.close()
                    fill = _hex(gs["fill"]) if tok[0] in "fFBb" else None
                    stroke = _hex(gs["stroke"]) if tok[0] in "BbSs" else None
                    scale = math.sqrt(abs(m[0] * m[3] - m[1] * m[2])) or 1.0
                    p.paint(fill, stroke, gs["lw"] * scale * PT_MM, evenodd="*" in tok)
                elif tok == "n":
                    p.clear()
                elif tok == "w" and n:
                    gs["lw"] = float(n[-1])
                elif tok in ("g", "rg", "k", "sc", "scn"):
                    col = _color_from(ops)
                    if col is not None:
                        gs["fill"] = col
                elif tok in ("G", "RG", "K", "SC", "SCN"):
                    col = _color_from(ops)
                    if col is not None:
                        gs["stroke"] = col
                elif tok == "Do" and ops and isinstance(ops[-1], _Name):
                    xobjs = pdf.get(resources.get("XObject")) or {}
                    xo = pdf.get(xobjs.get(str(ops[-1])))
                    if isinstance(xo, _Stream):
                        sub = str(xo.dict.get("Subtype"))
                        if sub == "Form" and depth < 12:
                            mat = xo.dict.get("Matrix") or [1, 0, 0, 1, 0, 0]
                            mat = tuple(float(v) for v in pdf.get(mat))
                            self.run(_decode_stream(xo),
                                     xo.dict.get("Resources") or resources,
                                     _mat_mul(mat, gs["ctm"]), depth + 1)
                        elif sub == "Image":
                            self.notes.add("images")
                elif tok == "BT":
                    self.notes.add("text")
                elif tok == "BI":
                    self.notes.add("images")
                elif tok == "sh":
                    self.notes.add("gradients")
            except Exception:  # noqa: BLE001 - keep going on odd operators
                pass
            ops = []


def parse_pdf(data):
    """Read vector paths from the first page of a PDF (or PDF-based .ai)."""
    pdf = _PdfFile(data)
    pages = pdf.pages()
    if not pages:
        raise ImportError_("no pages found in the PDF")
    page = pages[0]
    box = pdf.get(page.get("CropBox") or page.get("MediaBox")) or [0, 0, 612, 792]
    box = [float(pdf.get(v)) for v in box]
    x0, y0, x1, y1 = min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3])
    page_mm = {"w": (x1 - x0) * PT_MM, "h": (y1 - y0) * PT_MM}
    painter = _PathPainter(lambda x, y: ((x - x0) * PT_MM, (y1 - y) * PT_MM))
    renderer = _PdfRenderer(pdf, painter)
    contents = pdf.get(page.get("Contents"))
    if not isinstance(contents, list):
        contents = [contents]
    data_parts = []
    for c in contents:
        c = pdf.get(c)
        if isinstance(c, _Stream):
            data_parts.append(_decode_stream(c))
    renderer.run(b"\n".join(data_parts), page.get("Resources"), (1, 0, 0, 1, 0, 0))
    shapes = _drop_page_background(painter.shapes, page_mm)
    notes = []
    if len(pages) > 1:
        notes.append(f"Only the first of {len(pages)} pages was imported.")
    if renderer.notes:
        notes.append("Not imported: " + ", ".join(sorted(renderer.notes))
                     + " (convert text to outlines before exporting).")
    return {"shapes": shapes, "notes": notes, "page": page_mm}


def _drop_page_background(shapes, page):
    """Remove a plain white rectangle covering the whole page (a background)."""
    out = []
    for sh in shapes:
        bb = model.subpaths_bbox(sh["subpaths"])
        if (bb and sh.get("fill") in ("#ffffff",) and not sh.get("stroke")
                and len(sh["subpaths"]) == 1 and len(sh["subpaths"][0]["nodes"]) <= 5
                and bb[0] <= 0.5 and bb[1] <= 0.5
                and bb[2] >= page["w"] - 0.5 and bb[3] >= page["h"] - 0.5):
            continue
        out.append(sh)
    return out


# ---------------------------------------------------------------------------
# EPS / PostScript
# ---------------------------------------------------------------------------

class _PsProc(list):
    pass


_MARK = object()


def _ps_tokens(data):
    lex = _Lexer(data)
    out = []
    stack = [out]
    while True:
        tok = lex.token()
        if tok is None:
            break
        if tok == "{":
            proc = _PsProc()
            stack[-1].append(proc)
            stack.append(proc)
        elif tok == "}":
            if len(stack) > 1:
                stack.pop()
        else:
            stack[-1].append(tok)
    return out


class _PsMachine:
    MAX_OPS = 2_000_000

    def __init__(self, painter):
        self.p = painter
        self.stack = []
        self.dicts = [{}]
        self.gs = {"ctm": (1, 0, 0, 1, 0, 0), "fill": (0, 0, 0), "lw": 1.0}
        self.gstack = []
        self.cur = None
        self.notes = set()
        self.count = 0

    def pop_num(self):
        v = self.stack.pop()
        if not isinstance(v, (int, float)):
            raise ValueError("number expected")
        return float(v)

    def run(self, tokens):
        for tok in tokens:
            self.count += 1
            if self.count > self.MAX_OPS:
                raise ImportError_("PostScript program too complex")
            if isinstance(tok, _PsProc) or not isinstance(tok, _Op):
                self.stack.append(tok)
                continue
            try:
                self.execute(str(tok))
            except ImportError_:
                raise
            except Exception:  # noqa: BLE001 - skip operators we can't run
                pass

    def lookup(self, name):
        for d in reversed(self.dicts):
            if name in d:
                return d[name]
        return None

    def _xy(self, x, y):
        return _apply(self.gs["ctm"], x, y)

    def execute(self, op):
        user = self.lookup(op)
        if user is not None:
            if isinstance(user, _PsProc):
                self.run(user)
            else:
                self.stack.append(user)
            return
        st, p, gs = self.stack, self.p, self.gs
        if op in ("[", "<<", "mark"):
            st.append(_MARK)
            return
        if op in ("]", ">>"):
            items = []
            while st and st[-1] is not _MARK:
                items.append(st.pop())
            if st:
                st.pop()
            items.reverse()
            st.append(items if op == "]" else {})
            return
        if op in ("moveto", "lineto", "rmoveto", "rlineto"):
            y, x = self.pop_num(), self.pop_num()
            if op.startswith("r"):
                if self.cur is None:
                    return
                ux, uy = self._inverse_cur()
                x, y = ux + x, uy + y
            self.cur = (x, y)
            (p.move if "move" in op else p.line)(*self._xy(x, y))
        elif op in ("curveto", "rcurveto"):
            y3, x3, y2, x2, y1, x1 = (self.pop_num() for _ in range(6))
            if op == "rcurveto":
                ux, uy = self._inverse_cur()
                x1, y1, x2, y2, x3, y3 = x1 + ux, y1 + uy, x2 + ux, y2 + uy, x3 + ux, y3 + uy
            p.curve(*self._xy(x1, y1), *self._xy(x2, y2), *self._xy(x3, y3))
            self.cur = (x3, y3)
        elif op == "closepath":
            p.close()
        elif op == "newpath":
            p.clear()
            self.cur = None
        elif op in ("fill", "eofill"):
            p.paint(_hex(gs["fill"]), None, 0.0, evenodd=op == "eofill")
            self.cur = None
        elif op == "stroke":
            m = gs["ctm"]
            scale = math.sqrt(abs(m[0] * m[3] - m[1] * m[2])) or 1.0
            p.paint(None, _hex(gs["fill"]), gs["lw"] * scale * PT_MM)
            self.cur = None
        elif op in ("clip", "eoclip", "rectclip"):
            if op == "rectclip":
                del st[-4:]
        elif op == "setrgbcolor":
            b, g, r = self.pop_num(), self.pop_num(), self.pop_num()
            gs["fill"] = (r, g, b)
        elif op == "setgray":
            v = self.pop_num()
            gs["fill"] = (v, v, v)
        elif op == "setcmykcolor":
            k, y, m_, c = (self.pop_num() for _ in range(4))
            gs["fill"] = _cmyk(c, m_, y, k)
        elif op == "setlinewidth":
            gs["lw"] = self.pop_num()
        elif op in ("gsave", "save"):
            self.gstack.append(dict(gs))
            if op == "save":
                st.append(_Op("save"))
        elif op in ("grestore", "restore"):
            if op == "restore" and st:
                st.pop()
            if self.gstack:
                self.gs = self.gstack.pop()
        elif op == "concat":
            mat = st.pop()
            gs["ctm"] = _mat_mul(tuple(float(v) for v in mat), gs["ctm"])
        elif op == "translate":
            ty, tx = self.pop_num(), self.pop_num()
            gs["ctm"] = _mat_mul((1, 0, 0, 1, tx, ty), gs["ctm"])
        elif op == "scale":
            sy, sx = self.pop_num(), self.pop_num()
            gs["ctm"] = _mat_mul((sx, 0, 0, sy, 0, 0), gs["ctm"])
        elif op == "rotate":
            a = math.radians(self.pop_num())
            gs["ctm"] = _mat_mul((math.cos(a), math.sin(a), -math.sin(a), math.cos(a), 0, 0),
                                 gs["ctm"])
        elif op == "rectfill" or op == "rectstroke":
            h, w, y, x = (self.pop_num() for _ in range(4))
            p.move(*self._xy(x, y))
            p.line(*self._xy(x + w, y))
            p.line(*self._xy(x + w, y + h))
            p.line(*self._xy(x, y + h))
            p.close()
            self.execute("fill" if op == "rectfill" else "stroke")
        elif op == "arc" or op == "arcn":
            a2, a1, r, y, x = (self.pop_num() for _ in range(5))
            if op == "arc":
                while a2 < a1:
                    a2 += 360
            else:
                while a2 > a1:
                    a2 -= 360
            pts = _arc_points(x, y, r, r, 0, math.radians(a1), math.radians(a2))
            if self.cur is None:
                p.move(*self._xy(*pts[0]))
            else:
                p.line(*self._xy(*pts[0]))
            for q in pts[1:]:
                p.line(*self._xy(*q))
            self.cur = pts[-1]
        # --- stack and dictionary operators used by procedure prologs ---
        elif op == "def":
            value, key = st.pop(), st.pop()
            self.dicts[-1][str(key)] = value
        elif op in ("bind", "readonly", "executeonly", "noaccess"):
            pass
        elif op == "load":
            key = st.pop()
            v = self.lookup(str(key))
            st.append(v if v is not None else _Op(str(key)))
        elif op == "exch":
            st[-1], st[-2] = st[-2], st[-1]
        elif op == "dup":
            st.append(st[-1])
        elif op == "pop":
            st.pop()
        elif op == "copy":
            n = int(self.pop_num())
            if n > 0:
                st.extend(st[-n:])
        elif op == "index":
            n = int(self.pop_num())
            st.append(st[-1 - n])
        elif op == "roll":
            j, n = int(self.pop_num()), int(self.pop_num())
            if n > 0:
                items = st[-n:]
                j %= n
                st[-n:] = items[-j:] + items[:-j] if j else items
        elif op in ("add", "sub", "mul", "div"):
            b, a = self.pop_num(), self.pop_num()
            st.append({"add": a + b, "sub": a - b, "mul": a * b,
                       "div": a / b if b else 0.0}[op])
        elif op == "neg":
            st.append(-self.pop_num())
        elif op == "array":
            st.append([None] * int(self.pop_num()))
        elif op == "astore":
            arr = st.pop()
            n = len(arr)
            vals = st[-n:] if n else []
            if n:
                del st[-n:]
            st.append(list(vals))
        elif op in ("dict", "begin"):
            if op == "dict":
                self.pop_num()
                st.append({})
            else:
                d = st.pop()
                self.dicts.append(d if isinstance(d, dict) else {})
        elif op == "end":
            if len(self.dicts) > 1:
                self.dicts.pop()
        elif op in ("exec",):
            proc = st.pop()
            if isinstance(proc, _PsProc):
                self.run(proc)
        elif op == "if":
            proc, cond = st.pop(), st.pop()
            if cond is True and isinstance(proc, _PsProc):
                self.run(proc)
        elif op == "ifelse":
            p2, p1, cond = st.pop(), st.pop(), st.pop()
            chosen = p1 if cond is True else p2
            if isinstance(chosen, _PsProc):
                self.run(chosen)
        elif op in ("true", "false"):
            st.append(op == "true")
        elif op in ("known", "where"):
            key = st.pop()
            if op == "known":
                st.pop()
                st.append(False)
            else:
                st.append(False)
            del key
        elif op in ("setdash",):
            st.pop()
            st.pop()
        elif op in ("setlinejoin", "setlinecap", "setmiterlimit", "setflat",
                    "setoverprint", "setstrokeadjust"):
            st.pop()
        elif op in ("show", "ashow", "widthshow", "awidthshow", "xshow", "yshow", "xyshow",
                    "kshow", "glyphshow", "findfont", "selectfont"):
            self.notes.add("text")
        elif op in ("image", "imagemask", "colorimage"):
            self.notes.add("images")
        elif op in ("showpage", "currentpoint", "setpagedevice"):
            pass

    def _inverse_cur(self):
        return self.cur


def parse_eps(data):
    """Read vector paths from an EPS / PostScript (or PostScript-based .ai) file."""
    if isinstance(data, bytes):
        # skip a DOS EPS binary header (TIFF/WMF preview) if present
        if data[:4] == b"\xc5\xd0\xd3\xc6":
            start = int.from_bytes(data[4:8], "little")
            length = int.from_bytes(data[8:12], "little")
            data = data[start:start + length]
        text = data
    else:
        text = data.encode("latin-1", "replace")
    if not text.lstrip().startswith(b"%!"):
        raise ImportError_("not a PostScript / EPS file")
    bbox = None
    m = re.search(rb"%%HiResBoundingBox:\s*([-\d.eE]+)\s+([-\d.eE]+)\s+([-\d.eE]+)\s+([-\d.eE]+)",
                  text)
    if m is None:
        m = re.search(rb"%%BoundingBox:\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)", text)
    if m is not None:
        bbox = [float(v) for v in m.groups()]
    llx, lly, urx, ury = bbox if bbox else (0.0, 0.0, 612.0, 792.0)
    painter = _PathPainter(lambda x, y: ((x - llx) * PT_MM, (ury - y) * PT_MM))
    machine = _PsMachine(painter)
    machine.run(_ps_tokens(text))
    notes = []
    if machine.notes:
        notes.append("Not imported: " + ", ".join(sorted(machine.notes))
                     + " (convert text to outlines before exporting).")
    page = {"w": (urx - llx) * PT_MM, "h": (ury - lly) * PT_MM} if bbox else None
    return {"shapes": painter.shapes, "notes": notes, "page": page}


# ---------------------------------------------------------------------------
# dispatch
# ---------------------------------------------------------------------------

def ghostscript_path():
    """The Ghostscript executable, if one is installed."""
    import shutil
    for name in ("gs", "gswin64c", "gswin32c"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _via_ghostscript(path, timeout=90):
    """Convert a PostScript / EPS / PDF file to a plain PDF with Ghostscript."""
    import os
    import subprocess
    import tempfile
    gs = ghostscript_path()
    if gs is None:
        return None
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "converted.pdf")
        cmd = [gs, "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-dEPSCrop",
               "-dNoOutputFonts", "-sDEVICE=pdfwrite", "-dCompressPages=false",
               "-sOutputFile=" + out, path]
        try:
            subprocess.run(cmd, check=True, timeout=timeout, capture_output=True)
            with open(out, "rb") as fh:
                return fh.read()
        except (OSError, subprocess.SubprocessError):
            return None


def load_vector_file(path, page_h=600.0):
    """Read a DXF / PDF / AI / EPS file by extension (with content sniffing).

    PostScript, EPS, PostScript-based AI and PDF files the built-in readers
    cannot get any artwork from are converted with Ghostscript when it is
    installed (complex PostScript programs, encrypted or unusual PDFs).
    """
    ext = path.lower().rsplit(".", 1)[-1] if "." in path else ""
    with open(path, "rb") as fh:
        data = fh.read()
    head = data.lstrip()[:16]
    if ext == "dxf":
        return parse_dxf(data.decode("utf-8", errors="replace"), page_h)
    if head.startswith(b"%PDF"):
        reader = parse_pdf
    elif head.startswith(b"%!") or data[:4] == b"\xc5\xd0\xd3\xc6":
        reader = parse_eps
    else:
        raise ImportError_(f"{path} is not a supported DXF, PDF, AI or EPS file")
    error = None
    try:
        res = reader(data)
        if res["shapes"]:
            return res
    except ImportError_ as exc:
        error = exc
        res = None
    converted = _via_ghostscript(path)
    if converted:
        try:
            alt = parse_pdf(converted)
        except ImportError_:
            alt = None
        if alt is not None and alt["shapes"]:
            alt["notes"] = alt["notes"] + ["Converted with Ghostscript."]
            if reader is parse_eps and res is not None and res.get("page") and not alt.get("page"):
                alt["page"] = res["page"]
            return alt
    if res is not None:
        if reader is parse_eps and ghostscript_path() is None:
            res["notes"] = res["notes"] + [
                "This PostScript file may need Ghostscript (gs) installed to import."]
        return res
    raise error
