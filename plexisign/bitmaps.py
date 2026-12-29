"""Bitmap (raster image) objects placed on the page.

An image shape is ``{"type": "image", "image": key, "px": [w, h], "subpaths":
[frame]}`` where ``frame`` is a closed 4-node subpath giving the image's
top-left, top-right, bottom-right and bottom-left corners on the page.  Keeping
the frame as ordinary geometry means move, scale, rotate, flip, align and
nest all work unchanged; the picture is drawn mapped onto the frame.

The pixels live once per document in ``doc["images"][key]`` as base64 PNG
(``key`` is a hash of the data), so duplicating an image or taking undo
snapshots never copies them.  Images are reference art only: they are never
cut, and DXF / EPS / cutter output leave them out.
"""

from __future__ import annotations

import base64
import hashlib

from .model import make_shape, node

MAX_STORED_DIM = 3000   # larger pictures are scaled down when placed
DEFAULT_DPI = 150.0     # used to size a picture that has no DPI of its own

_qimage_cache = {}


def is_image(shape):
    return isinstance(shape, dict) and shape.get("type") == "image"


def vector_only(shapes):
    return [s for s in shapes if not is_image(s)]


def _encode_png(img):
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(data)


def load_image_file(path):
    """Read a picture file; returns ``(key, b64_png, width_px, height_px, dpi)``."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage
    img = QImage(str(path))
    if img.isNull():
        raise ValueError(f"could not read {path} as an image")
    dpi = img.dotsPerMeterX() * 0.0254 if img.dotsPerMeterX() > 0 else 0.0
    if max(img.width(), img.height()) > MAX_STORED_DIM:
        img = img.scaled(MAX_STORED_DIM, MAX_STORED_DIM, Qt.KeepAspectRatio,
                         Qt.SmoothTransformation)
        dpi = 0.0
    if img.hasAlphaChannel():
        img = img.convertToFormat(QImage.Format_ARGB32)
    else:
        img = img.convertToFormat(QImage.Format_RGB32)
    png = _encode_png(img)
    key = "img_" + hashlib.sha1(png).hexdigest()[:16]
    b64 = base64.b64encode(png).decode("ascii")
    _qimage_cache[key] = img
    return key, b64, img.width(), img.height(), (dpi if 30 <= dpi <= 2400 else 0.0)


def make_image_shape(key, px_w, px_h, x, y, width_mm, name="Bitmap"):
    """An image shape ``width_mm`` wide with its top-left at (x, y)."""
    h_mm = width_mm * px_h / float(px_w)
    frame = {"nodes": [node(x, y), node(x + width_mm, y), node(x + width_mm, y + h_mm),
                       node(x, y + h_mm)], "closed": True}
    return make_shape(kind="image", subpaths=[frame], name=name, fill=None, stroke=None,
                      stroke_width=0.0, image=key, px=[int(px_w), int(px_h)])


def qimage(doc, key):
    """The decoded QImage for ``key`` (cached), or None."""
    img = _qimage_cache.get(key)
    if img is not None:
        return img
    b64 = (doc.get("images") or {}).get(key)
    if not b64:
        return None
    from PySide6.QtGui import QImage
    img = QImage()
    if not img.loadFromData(base64.b64decode(b64), "PNG"):
        return None
    _qimage_cache[key] = img
    return img


def frame_corners(shape):
    """The four frame corners [(x, y) TL, TR, BR, BL]."""
    nodes = shape["subpaths"][0]["nodes"]
    return [(n["x"], n["y"]) for n in nodes[:4]]


def image_transform(shape):
    """QTransform mapping image pixels onto the shape's frame on the page."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPolygonF, QTransform
    w, h = shape.get("px", [1, 1])
    src = QPolygonF([QPointF(0, 0), QPointF(w, 0), QPointF(w, h), QPointF(0, h)])
    dst = QPolygonF([QPointF(x, y) for x, y in frame_corners(shape)])
    t = QTransform()
    if not QTransform.quadToQuad(src, dst, t):
        return None
    return t


def paint_image(painter, doc, shape):
    img = qimage(doc, shape.get("image"))
    t = image_transform(shape)
    if img is None or t is None:
        return False
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainter
    painter.save()
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    painter.setTransform(t, True)
    painter.drawImage(QPointF(0, 0), img)
    painter.restore()
    return True


def page_to_pixel(shape, x, y):
    """Map a page point to image pixel coordinates (None if outside / degenerate)."""
    t = image_transform(shape)
    if t is None:
        return None
    inv, ok = t.inverted()
    if not ok:
        return None
    p = inv.map(_qpoint(x, y))
    return p.x(), p.y()


def pixel_to_page_fn(shape, scale=1.0):
    """Function mapping (traced) pixel coordinates back onto the page.

    ``scale`` is how many stored pixels one traced pixel spans (when the
    picture was traced at reduced resolution).
    """
    t = image_transform(shape)
    m = (t.m11(), t.m12(), t.m21(), t.m22(), t.dx(), t.dy(), t.m13(), t.m23(), t.m33())

    def fn(px, py):
        x, y = px * scale, py * scale
        a, b, c, d, e, f, g, h, i = m
        wz = g * x + h * y + i
        return ((a * x + c * y + e) / wz, (b * x + d * y + f) / wz)
    return fn


def _qpoint(x, y):
    from PySide6.QtCore import QPointF
    return QPointF(float(x), float(y))


def prune_images(doc):
    """Drop stored pictures no shape uses any more (before saving)."""
    used = {s.get("image") for s in doc.get("shapes", []) if is_image(s)}
    images = doc.get("images") or {}
    for key in list(images):
        if key not in used:
            images.pop(key)
