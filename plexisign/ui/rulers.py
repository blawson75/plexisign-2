"""Fixed canvas rulers that follow zoom, pan and the selected unit system."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

RULER_THICKNESS = 24
MIN_MAJOR_PX = 72.0
MINOR_DIVISIONS = 5


def nice_step(minimum):
    """Return the smallest 1/2/5 * 10^n step that is at least ``minimum``."""
    minimum = float(minimum)
    if not math.isfinite(minimum) or minimum <= 0.0:
        return 1.0
    exp = math.floor(math.log10(minimum))
    base = 10.0 ** exp
    for mult in (1.0, 2.0, 5.0, 10.0):
        step = mult * base
        if step >= minimum - 1e-12:
            return step
    return 10.0 * base


def _tick_label(value, step):
    if abs(value) < 1e-9:
        value = 0.0
    if step >= 1.0:
        text = f"{value:.0f}"
    else:
        decimals = max(1, int(math.ceil(-math.log10(step) - 1e-9)))
        text = f"{value:.{decimals}f}"
    if text in ("-0", "-0.0", "-0.00", "-0.000"):
        text = text.lstrip("-")
    return text


class RulerWidget(QWidget):
    """Horizontal or vertical ruler aligned to the canvas viewport."""

    def __init__(self, mw, orientation="h"):
        super().__init__(mw)
        self.mw = mw
        self.orientation = orientation
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        if orientation == "h":
            self.setFixedHeight(RULER_THICKNESS)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.setToolTip("Horizontal ruler — always visible")
        else:
            self.setFixedWidth(RULER_THICKNESS)
            self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
            self.setToolTip("Vertical ruler — always visible")
        self.setToolTip(self.toolTip() + " · drag from it onto the page to add a guide")
        self._dragging = False

    # ------------------------------------------------------------------
    # drag a guide out of the ruler
    # ------------------------------------------------------------------
    def _canvas_point(self, event):
        canvas = self.mw.canvas
        pos = canvas.mapFromGlobal(event.globalPosition().toPoint())
        return canvas, QPointF(pos)

    def _guide_value(self, canvas, pos):
        w = canvas.screen_to_world(pos)
        axis = "h" if self.orientation == "h" else "v"
        return axis, (w.y() if axis == "h" else w.x())

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._dragging = True
            self.setCursor(Qt.SplitVCursor if self.orientation == "h" else Qt.SplitHCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not self._dragging:
            return super().mouseMoveEvent(event)
        canvas, pos = self._canvas_point(event)
        if canvas.rect().contains(pos.toPoint()):
            canvas.guide_preview = self._guide_value(canvas, pos)
        else:
            canvas.guide_preview = None
        canvas.update()

    def mouseReleaseEvent(self, event):
        if not self._dragging:
            return super().mouseReleaseEvent(event)
        self._dragging = False
        self.unsetCursor()
        canvas, pos = self._canvas_point(event)
        canvas.guide_preview = None
        if canvas.rect().contains(pos.toPoint()):
            axis, value = self._guide_value(canvas, pos)
            self.mw.add_guide(axis, value)
        canvas.update()

    def _geometry(self):
        horizontal = self.orientation == "h"
        length = self.width() if horizontal else self.height()
        pan = self.mw.pan_x if horizontal else self.mw.pan_y
        zoom = max(float(self.mw.zoom), 1e-9)
        factor = float(self.mw.units.factor)
        return horizontal, float(length), float(pan), zoom, factor

    def major_step(self):
        """Major tick spacing in the currently displayed units."""
        _, _, _, zoom, factor = self._geometry()
        return nice_step(MIN_MAJOR_PX / max(zoom * factor, 1e-12))

    def paintEvent(self, event):
        p = QPainter(self)
        horizontal, length, pan, zoom, factor = self._geometry()
        thickness = RULER_THICKNESS
        p.fillRect(self.rect(), QColor("#f1f5f9"))

        major = self.major_step()
        minor = major / MINOR_DIVISIONS
        pixels_per_display = zoom * factor
        d0 = -pan / max(zoom * factor, 1e-12)
        d1 = (length - pan) / max(zoom * factor, 1e-12)

        minor_pen = QPen(QColor("#cbd5e1"), 1.0)
        major_pen = QPen(QColor("#475569"), 1.0)
        border_pen = QPen(QColor("#64748b"), 1.0)
        label_color = QColor("#334155")

        font = QFont("DejaVu Sans")
        font.setPixelSize(9)
        p.setFont(font)
        fm = p.fontMetrics()

        # Minor ticks.
        start_minor = math.floor(d0 / minor) * minor
        count_minor = int(math.floor((d1 - start_minor) / minor)) + 2
        count_minor = max(0, min(count_minor, 100000))
        p.setPen(minor_pen)
        for i in range(count_minor):
            value = start_minor + i * minor
            if abs(value / major - round(value / major)) < 1e-6:
                continue
            pos = value * pixels_per_display + pan
            if pos < -1.0 or pos > length + 1.0:
                continue
            if horizontal:
                p.drawLine(QPointF(pos, thickness - 5), QPointF(pos, thickness - 1))
            else:
                p.drawLine(QPointF(thickness - 5, pos), QPointF(thickness - 1, pos))

        # Major ticks and labels.
        start_major = math.floor(d0 / major) * major
        count_major = int(math.floor((d1 - start_major) / major)) + 2
        count_major = max(0, min(count_major, 100000))
        for i in range(count_major):
            value = start_major + i * major
            pos = value * pixels_per_display + pan
            if pos < -1.0 or pos > length + 1.0:
                continue
            label = _tick_label(value, major)
            p.setPen(major_pen)
            if horizontal:
                p.drawLine(QPointF(pos, thickness - 10), QPointF(pos, thickness - 1))
                tw = fm.horizontalAdvance(label)
                x = pos + 3.0
                if x + tw > length - 1.0:
                    x = pos - tw - 3.0
                x = max(1.0, min(x, max(1.0, length - tw - 1.0)))
                p.setPen(label_color)
                p.drawText(QRectF(x, 1.0, tw + 2.0, 11.0),
                           Qt.AlignLeft | Qt.AlignVCenter, label)
            else:
                p.drawLine(QPointF(thickness - 10, pos), QPointF(thickness - 1, pos))
                tw = fm.horizontalAdvance(label)
                p.save()
                p.translate(10.0, pos + 3.0)
                p.rotate(-90.0)
                p.setPen(label_color)
                p.drawText(QRectF(-tw - 2.0, -5.0, tw + 2.0, 10.0),
                           Qt.AlignRight | Qt.AlignVCenter, label)
                p.restore()

        p.setPen(border_pen)
        if horizontal:
            p.drawLine(QPointF(0.0, thickness - 0.5), QPointF(length, thickness - 0.5))
        else:
            p.drawLine(QPointF(thickness - 0.5, 0.0), QPointF(thickness - 0.5, length))
        p.end()
