"""Rectangle nesting: pack items onto a roll of fixed width.

Items are packed by their bounding boxes with a skyline / bottom-left
strategy: each item goes where its bottom edge ends up highest on the roll
(smallest y, y pointing down the roll), then furthest left.  Optionally
items may be turned 90° when that packs better.  This is the fast
"rectangular" nesting most sign software offers; true-shape nesting (fitting
parts into each other's gaps) is not attempted.
"""

from __future__ import annotations


def _place(skyline, w, width):
    """Best (y, x, index) to put an item of width ``w`` on the skyline."""
    best = None
    for i, (sx, _sy, _sw) in enumerate(skyline):
        if sx + w > width + 1e-9:
            break
        # height needed: the deepest skyline segment under [sx, sx + w)
        y = 0.0
        j = i
        while j < len(skyline) and skyline[j][0] < sx + w - 1e-9:
            y = max(y, skyline[j][1])
            j += 1
        cand = (y, sx, i)
        if best is None or cand[:2] < best[:2]:
            best = cand
    return best


def _add(skyline, x, w, bottom):
    """Raise the skyline to ``bottom`` across [x, x + w)."""
    out = []
    for sx, sy, sw in skyline:
        ex = sx + sw
        if ex <= x + 1e-9 or sx >= x + w - 1e-9:
            out.append((sx, sy, sw))
            continue
        if sx < x:
            out.append((sx, sy, x - sx))
        if ex > x + w:
            out.append((x + w, sy, ex - (x + w)))
    out.append((x, bottom, w))
    out.sort()
    merged = []
    for seg in out:
        if merged and abs(merged[-1][1] - seg[1]) < 1e-9 and \
                abs(merged[-1][0] + merged[-1][2] - seg[0]) < 1e-9:
            px, py, pw = merged[-1]
            merged[-1] = (px, py, pw + seg[2])
        else:
            merged.append(seg)
    return merged


def nest_rects(sizes, width, spacing=0.0, allow_rotate=False):
    """Pack rectangles ``sizes = [(w, h), ...]`` into a strip ``width`` wide.

    ``spacing`` is the clear gap kept between items (and from the strip
    edges).  Returns ``(placements, length)`` where each placement is
    ``(x, y, rotated)`` for the item's top-left corner in strip coordinates
    (after any 90° turn) and ``length`` is the strip length used.  Items that
    cannot fit the width even when turned get placed on their own row,
    overhanging the edge, so nothing is lost.
    """
    width = float(width)
    gap = max(0.0, float(spacing))
    inner = width - gap  # room for items + their trailing gap
    order = sorted(range(len(sizes)),
                   key=lambda k: (max(sizes[k]), sizes[k][0] * sizes[k][1]), reverse=True)
    skyline = [(0.0, 0.0, max(inner, 0.0))]
    placements = [None] * len(sizes)
    length = 0.0
    for k in order:
        w, h = float(sizes[k][0]), float(sizes[k][1])
        options = [(w, h, False)]
        if allow_rotate and abs(w - h) > 1e-9:
            options.append((h, w, True))
        best = None
        for ow, oh, rot in options:
            spot = _place(skyline, ow + gap, inner)
            if spot is None:
                continue
            y, x, _ = spot
            key = (y + oh, x)
            if best is None or key < best[0]:
                best = (key, x, y, ow, oh, rot)
        if best is None:
            # too wide for the roll: start a fresh row below everything
            ow, oh, rot = min(options, key=lambda o: o[0])
            y = max((s[1] for s in skyline), default=0.0)
            best = ((y + oh, 0.0), 0.0, y, ow, oh, rot)
            skyline = [(0.0, y + oh + gap, max(inner, ow + gap))]
        else:
            _, x, y, ow, oh, rot = best
            skyline = _add(skyline, x, ow + gap, y + oh + gap)
        _, x, y, ow, oh, rot = best
        placements[k] = (x + gap, y + gap, rot)
        length = max(length, y + oh + 2 * gap)
    return placements, length
