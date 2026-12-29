"""Colours, global stylesheet and painted vector icons."""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QImage, QColor, QFont, QIcon, QPainter, QPainterPath, QPalette,
                           QPen, QPixmap, QPolygonF)

# palette -------------------------------------------------------------------
INK = "#0f172a"
MUTED = "#64748b"
ACCENT = "#2563eb"
ACCENT_DARK = "#1d4ed8"
WORKSPACE = "#e8ecf2"
PAGE = "#ffffff"
SELECT = "#2563eb"
HANDLE_FILL = "#ffffff"
HANDLE_BORDER = "#1d4ed8"

TOOL_COLORS = ["#2563eb", "#dc2626", "#059669", "#d97706", "#7c3aed", "#0891b2", "#db2777", "#65a30d"]

_CHECK_ICON = (Path(__file__).resolve().parent.parent.parent
               / "assets" / "check.svg").as_posix().replace('"', '\\"')


STYLESHEET = """
* { font-family: "DejaVu Sans"; font-size: 12px; color: #0f172a; }
QMainWindow { background: #e8ecf2; }
QWidget#Root { background: #e8ecf2; }
QFrame#TopBar { background: #ffffff; border-bottom: 1px solid #d5dde7; }
QLabel#Brand { font-size: 20px; font-weight: 700; color: #0f172a; }
QLabel#BrandSub { font-size: 11px; color: #64748b; }
QLabel#SectionTitle { font-weight: 700; font-size: 11px; color: #475569; letter-spacing: 1px; }
QLabel#Muted { color: #64748b; font-size: 11px; }
QLabel#Stat { color: #334155; font-size: 11px; }
QFrame#Card { background: #ffffff; border: 1px solid #d5dde7; border-radius: 8px; }
QFrame#ToolRail { background: #ffffff; border-right: 1px solid #d5dde7; }
QFrame#Separator { background: #e2e8f0; max-height: 1px; min-height: 1px; border: none; }
QToolButton { border: 1px solid transparent; border-radius: 6px; padding: 4px; background: transparent; }
QToolButton:hover { background: #eef2f7; }
QToolButton:pressed { background: #dbe4ee; }
QToolButton:checked { background: #dbeafe; border-color: #93c5fd; }
QToolButton#Tool { padding: 7px; border-radius: 8px; }
QToolButton#Tool:checked { background: #2563eb; border-color: #1d4ed8; }
QToolButton#ShapesTool { padding: 7px; border-radius: 8px; }
QToolButton#ShapesTool:hover { background: #eef2f7; }
QToolButton#ShapesTool:pressed { background: #dbe4ee; }
QToolButton#ShapesTool:checked { background: #2563eb; border-color: #1d4ed8; }
QToolButton#ShapesTool::menu-button { width: 12px; border: none; }
QPushButton { background: #ffffff; border: 1px solid #cbd5e1; border-radius: 6px; padding: 5px 8px; }
QPushButton:hover { background: #f1f5f9; border-color: #94a3b8; }
QPushButton:pressed { background: #e2e8f0; }
QPushButton:disabled { color: #94a3b8; background: #f8fafc; border-color: #e2e8f0; }
QPushButton:checked { background: #dbeafe; border-color: #60a5fa; color: #1d4ed8; }
QPushButton#Accent { background: #2563eb; color: #ffffff; border: 1px solid #1d4ed8; font-weight: 600; }
QPushButton#Accent:hover { background: #1d4ed8; }
QPushButton#Accent:disabled { background: #93c5fd; border-color: #93c5fd; color: #eff6ff; }
QPushButton#Tiny { padding: 3px 2px; font-size: 11px; }
QPushButton#ColorSwatch { padding: 0px; border: 1px solid #94a3b8; border-radius: 4px; min-width: 44px; max-width: 44px; min-height: 22px; max-height: 22px; }
QCheckBox { spacing: 6px; color: #0f172a; }
QCheckBox:disabled { color: #94a3b8; }
QCheckBox::indicator {
    width: 14px; height: 14px;
    border: 1px solid #64748b; border-radius: 3px;
    background: #ffffff;
}
QCheckBox::indicator:hover { border-color: #2563eb; }
QCheckBox::indicator:unchecked:disabled { border-color: #cbd5e1; background: #f8fafc; }
QCheckBox::indicator:checked {
    border: 1px solid #1d4ed8;
    background: #2563eb;
    image: url("__CHECK_ICON__");
}
QCheckBox::indicator:checked:hover { background: #1d4ed8; }
QCheckBox::indicator:checked:disabled { border-color: #93c5fd; background: #93c5fd; }
QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: #ffffff; border: 1px solid #cbd5e1; border-radius: 5px; padding: 3px 5px;
    min-height: 20px; selection-background-color: #bfdbfe; selection-color: #0f172a;
}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border: 1px solid #2563eb; }
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled { color: #94a3b8; background: #f8fafc; }
QComboBox::drop-down { border: none; width: 16px; }
QComboBox QAbstractItemView { background: #ffffff; border: 1px solid #cbd5e1; selection-background-color: #dbeafe; selection-color: #0f172a; outline: none; }
QListWidget { background: #ffffff; border: 1px solid #cbd5e1; border-radius: 5px; outline: none; }
QListWidget::item { padding: 3px 4px; border-radius: 3px; }
QListWidget::item:selected { background: #dbeafe; color: #0f172a; }
QListWidget::item:hover { background: #f1f5f9; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #cbd5e1; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: #cbd5e1; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
QStatusBar { background: #ffffff; border-top: 1px solid #d5dde7; color: #475569; }
QStatusBar::item { border: none; }
QStatusBar QLabel { color: #475569; font-size: 11px; }
QToolTip { background: #0f172a; color: #f8fafc; border: none; padding: 4px 7px; border-radius: 4px; }
QProgressBar { border: 1px solid #cbd5e1; border-radius: 5px; background: #f1f5f9; height: 14px; text-align: center; font-size: 10px; }
QProgressBar::chunk { background: #2563eb; border-radius: 4px; }
QDialog { background: #f8fafc; }
QGroupBox { border: 1px solid #d5dde7; border-radius: 6px; margin-top: 8px; padding-top: 8px; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; color: #475569; font-weight: 600; }
""".replace("__CHECK_ICON__", _CHECK_ICON)


def app_palette():
    """Return the fixed light palette used regardless of desktop theme.

    PlexiSign paints its own light workspace, panels and rainbow-coloured
    tool icons, so a dark system palette leaking through on launcher-started
    processes would otherwise make unstyled widgets and dialogs illegible.
    """
    pal = QPalette()
    ink = QColor(INK)
    base = QColor("#ffffff")
    pal.setColor(QPalette.Window, QColor(WORKSPACE))
    pal.setColor(QPalette.WindowText, ink)
    pal.setColor(QPalette.Base, base)
    pal.setColor(QPalette.AlternateBase, QColor("#f1f5f9"))
    pal.setColor(QPalette.Light, QColor("#ffffff"))
    pal.setColor(QPalette.Midlight, QColor("#e2e8f0"))
    pal.setColor(QPalette.Mid, QColor("#cbd5e1"))
    pal.setColor(QPalette.Dark, QColor("#94a3b8"))
    pal.setColor(QPalette.Shadow, QColor("#64748b"))
    pal.setColor(QPalette.Text, ink)
    pal.setColor(QPalette.Button, base)
    pal.setColor(QPalette.ButtonText, ink)
    pal.setColor(QPalette.ToolTipBase, ink)
    pal.setColor(QPalette.ToolTipText, QColor("#f8fafc"))
    pal.setColor(QPalette.PlaceholderText, QColor("#94a3b8"))
    pal.setColor(QPalette.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.BrightText, QColor("#ffffff"))
    pal.setColor(QPalette.Link, QColor(ACCENT))
    pal.setColor(QPalette.LinkVisited, QColor("#7c3aed"))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor("#94a3b8"))
    pal.setColor(QPalette.Disabled, QPalette.Base, QColor("#f8fafc"))
    pal.setColor(QPalette.Disabled, QPalette.Button, QColor("#f8fafc"))
    return pal


def _pen(color, width=1.8):
    return QPen(QColor(color), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)


# --- icon colours ----------------------------------------------------------
# Icons are drawn as dark line art; in normal (unselected) state they are then
# coloured in, sign-software style: ICON_TINT recolours an icon's lines, and
# ICON_FILLS paints the closed areas inside its outline (areas are taken in
# reading order, cycling through the list, so multi-part icons get several
# colours). Selected tools (white on blue) stay plain white.
_BLUE, _LBLUE = "#2563eb", "#93c5fd"
_YELLOW, _LYELLOW = "#facc15", "#fde68a"
_ORANGE, _LORANGE = "#ea580c", "#fdba74"
_RED, _LRED = "#dc2626", "#fca5a5"
_GREEN, _LGREEN = "#16a34a", "#86efac"
_PURPLE, _LPURPLE = "#9333ea", "#d8b4fe"
_GOLD, _GREY = "#ca8a04", "#cbd5e1"

ICON_TINT = {
    "text": _BLUE, "vtext": _BLUE, "blocktext": _BLUE, "arctext": _BLUE, "pathtext": _BLUE,
    "vpathtext": _BLUE, "text-path": _BLUE, "undo": _BLUE, "redo": _BLUE, "line": _BLUE,
    "align-left": _BLUE, "align-hcenter": _BLUE, "align-right": _BLUE, "align-top": _BLUE,
    "align-vcenter": _BLUE, "align-bottom": _BLUE, "distribute-h": _BLUE, "distribute-v": _BLUE,
    "rot-cw": _ORANGE, "rot-ccw": _ORANGE, "reverse": _ORANGE, "exclude": _BLUE,
    "addpoint": _GREEN, "delpoint": _RED, "point-delete": _RED, "startpoint": _BLUE,
    "point-cusp": _BLUE, "point-smooth": _BLUE, "point-symmetric": _BLUE, "seg-line": _BLUE,
    "seg-curve": _BLUE, "seg-arc": _BLUE, "makearc": _BLUE, "seg-length-angle": _BLUE,
    "point-break": _ORANGE, "point-join": _GREEN, "point-align-h": _BLUE,
    "point-align-v": _BLUE, "point-align-line": _BLUE, "point-round": _BLUE,
    "point-sharpen": _BLUE, "point-right-angle": _BLUE, "point-straighten": _BLUE,
    "point-smooth-curve": _BLUE, "point-arc-smooth": _BLUE, "point-arc-3": _BLUE,
    "simplify": _BLUE, "to-curves": _BLUE, "close-open": _BLUE, "center": _BLUE,
    "eye": _BLUE, "eye-off": _BLUE, "layer-top": _BLUE, "layer-up": _BLUE,
    "layer-down": _BLUE, "layer-bottom": _BLUE, "handle-default": _BLUE,
    "handle-independent": _BLUE, "rhinestone": _GOLD, "nest": _BLUE, "front": _BLUE,
    "back": _BLUE, "flip-h": _BLUE, "flip-v": _BLUE, "preview": _GREEN,
}
ICON_FILLS = {
    "node": [_LBLUE], "pen": [_LBLUE], "rect": [_LBLUE], "ellipse": [_LYELLOW],
    "polygon": [_LGREEN], "star": [_YELLOW], "arrow": [_LORANGE],
    "weld": [_LBLUE], "subtract": [_LRED], "intersect": [_LBLUE, _LYELLOW],
    "exclude": [_LYELLOW], "group": [_LBLUE, _LYELLOW], "ungroup": [_LBLUE, _LYELLOW],
    "scissors": [_LRED], "measure": [_YELLOW], "knife": [_GREY], "eraser": [_LRED],
    "distort": [_LBLUE], "stripes": [_LBLUE], "nest": [_LYELLOW],
    "step-repeat": [_LBLUE, _LYELLOW, _LGREEN, _LRED, _LPURPLE, _LORANGE],
    "outline": [_LBLUE, _LORANGE], "break-apart": [_LBLUE, _LYELLOW],
    "rename": [_YELLOW], "lock": [_YELLOW], "unlock": [_YELLOW], "trash": [_LRED],
    "front": [_LYELLOW], "back": [_LYELLOW], "remove-tiny": [_LBLUE],
    "flip-h": [_LBLUE, _LORANGE], "flip-v": [_LBLUE, _LORANGE], "shadow": [_LBLUE],
    "file": [_LBLUE],
}


def _fill_regions(pm, colors, min_pixels=6):
    """Paint the transparent areas fully enclosed by the icon's lines."""
    img = pm.toImage().convertToFormat(QImage.Format_ARGB32)
    w, h = img.width(), img.height()
    alpha = [[img.pixelColor(x, y).alpha() < 70 for x in range(w)] for y in range(h)]
    seen = [[False] * w for _ in range(h)]

    def flood(x0, y0):
        stack, out = [(x0, y0)], []
        seen[y0][x0] = True
        touches_edge = False
        while stack:
            x, y = stack.pop()
            out.append((x, y))
            if x in (0, w - 1) or y in (0, h - 1):
                touches_edge = True
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= nx < w and 0 <= ny < h and alpha[ny][nx] and not seen[ny][nx]:
                    seen[ny][nx] = True
                    stack.append((nx, ny))
        return out, touches_edge

    regions = []
    for y in range(h):
        for x in range(w):
            if alpha[y][x] and not seen[y][x]:
                pts, edge = flood(x, y)
                if not edge and len(pts) >= min_pixels:
                    regions.append(pts)
    if not regions:
        return pm
    for k, pts in enumerate(regions):
        fill = QColor(colors[k % len(colors)])
        for x, y in pts:
            old = img.pixelColor(x, y)
            a = old.alphaF()
            img.setPixelColor(x, y, QColor.fromRgbF(
                old.redF() * a + fill.redF() * (1 - a), old.greenF() * a + fill.greenF() * (1 - a),
                old.blueF() * a + fill.blueF() * (1 - a), 1.0))
    out = QPixmap.fromImage(img)
    out.setDevicePixelRatio(pm.devicePixelRatio())
    return out


def make_icon(name, color="#334155", size=20, checked_color="#ffffff"):
    """Paint a simple 24x24 grid icon into a QIcon (coloured unless selected)."""
    mono = color.lower() in ("#ffffff", checked_color.lower())
    if not mono and name in ICON_TINT:
        color = ICON_TINT[name]
    dpr = 2.0
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.scale(size / 24.0, size / 24.0)
    pen = _pen(color)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)

    def line(x1, y1, x2, y2):
        p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    def poly(points, fill=False, close=True):
        pp = QPainterPath()
        pp.moveTo(*points[0])
        for q in points[1:]:
            pp.lineTo(*q)
        if close:
            pp.closeSubpath()
        if fill:
            p.fillPath(pp, QColor(color))
        else:
            p.drawPath(pp)

    def arrow_head(tip, frm, length=4.5, spread=0.62):
        dx, dy = tip[0] - frm[0], tip[1] - frm[1]
        d = math.hypot(dx, dy) or 1.0
        ux, uy = dx / d, dy / d
        for sgn in (-1, 1):
            ang = sgn * spread
            rx = ux * math.cos(ang) - uy * math.sin(ang)
            ry = ux * math.sin(ang) + uy * math.cos(ang)
            line(tip[0], tip[1], tip[0] - rx * length, tip[1] - ry * length)

    if name == "select":
        poly([(6, 3), (6, 19.5), (10.6, 15.2), (13.8, 21.5), (16.4, 20.2), (13.2, 14.2), (19.5, 14.0)], fill=True)
    elif name == "node":
        # Hollow pointer arrow for selecting and editing nodes.
        path = QPainterPath()
        for i, (x, y) in enumerate(((5.5, 3),
                                    (5.5, 19.2),
                                    (9.9, 15.1),
                                    (12.9, 21.2),
                                    (15.4, 20.0),
                                    (12.4, 13.9),
                                    (18.4, 13.7))):
            if i == 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
        path.closeSubpath()
        p.setBrush(Qt.NoBrush)
        p.setPen(_pen(color, 1.6))
        p.drawPath(path)
    elif name == "handle-default":
        # Default handle type: mirrored handles stay collinear through the node.
        line(5.5, 18.5, 18.5, 5.5)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(5.5, 18.5), 2.2, 2.2)
        p.drawEllipse(QPointF(18.5, 5.5), 2.2, 2.2)
        p.setPen(_pen(color, 1.5))
        p.setBrush(QColor("#ffffff"))
        p.drawRect(QRectF(9.7, 9.7, 4.6, 4.6))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(12, 12), 1.1, 1.1)
    elif name == "handle-independent":
        # Independent handles: each handle can point in its own direction.
        line(12, 12, 4.5, 6.5)
        line(12, 12, 19.5, 14)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(4.5, 6.5), 2.2, 2.2)
        p.drawEllipse(QPointF(19.5, 14), 2.2, 2.2)
        p.setPen(_pen(color, 1.5))
        p.setBrush(QColor("#ffffff"))
        p.drawRect(QRectF(9.7, 9.7, 4.6, 4.6))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(12, 12), 1.1, 1.1)
    elif name == "pen":
        poly([(12, 2.5), (18.5, 9), (15, 21), (12, 16.5), (9, 21), (5.5, 9)])
        line(12, 10, 12, 16.5)
        p.drawEllipse(QPointF(12, 10), 1.5, 1.5)
    elif name == "rect":
        p.drawRoundedRect(QRectF(4, 6, 16, 12), 2, 2)
    elif name == "ellipse":
        p.drawEllipse(QRectF(4, 6, 16, 12))
    elif name == "polygon":
        pts = []
        for i in range(6):
            a = math.radians(-90 + i * 60)
            pts.append((12 + 8.2 * math.cos(a), 12 + 8.2 * math.sin(a)))
        poly(pts)
    elif name == "star":
        pts = []
        for i in range(10):
            a = math.radians(-90 + i * 36)
            r = 9.2 if i % 2 == 0 else 4.0
            pts.append((12 + r * math.cos(a), 12 + r * math.sin(a)))
        poly(pts)
    elif name == "line":
        line(5.5, 18.5, 18.5, 5.5)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(5.5, 18.5), 2.2, 2.2)
        p.drawEllipse(QPointF(18.5, 5.5), 2.2, 2.2)
    elif name == "text":
        f = QFont("DejaVu Sans", 1)
        f.setPixelSize(19)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(QRectF(0, 0, 24, 24), Qt.AlignCenter, "T")
    elif name in ("vtext", "blocktext", "arctext", "pathtext", "vpathtext"):
        # The text tool family: a bold "T" plus a small cue for each mode.
        def tee(cx, cy, px, angle=0):
            f = QFont("DejaVu Sans", 1)
            f.setPixelSize(px)
            f.setBold(True)
            p.save()
            p.translate(cx, cy)
            p.rotate(angle)
            p.setFont(f)
            p.setPen(QColor(color))
            p.drawText(QRectF(-px, -px, 2 * px, 2 * px), Qt.AlignCenter, "T")
            p.restore()
            p.setPen(_pen(color))
        if name == "vtext":
            tee(9, 11.5, 17)
            line(19.5, 4, 19.5, 19.5)
            arrow_head((19.5, 20.5), (19.5, 4), length=4.5, spread=0.6)
        elif name == "blocktext":
            p.setPen(QPen(QColor(color), 1.1, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawRect(QRectF(2.5, 2.5, 19, 19))
            tee(12, 12, 14)
        elif name == "arctext":
            tee(12, 6.5, 12)
            arc = QPainterPath()
            arc.moveTo(3, 22)
            arc.quadTo(12, 13, 21, 22)
            p.drawPath(arc)
        elif name == "pathtext":
            tee(12, 6.5, 12)
            wave = QPainterPath()
            wave.moveTo(2.5, 20)
            wave.cubicTo(7, 15, 10, 15, 12, 18.5)
            wave.cubicTo(14, 22, 17, 22, 21.5, 17)
            p.drawPath(wave)
        else:  # vertical path text: a sideways T beside a vertical wavy path
            tee(7, 12, 12, angle=90)
            wave = QPainterPath()
            wave.moveTo(20, 2.5)
            wave.cubicTo(15, 7, 15, 10, 18.5, 12)
            wave.cubicTo(22, 14, 22, 17, 17, 21.5)
            p.drawPath(wave)
    elif name == "text-path":
        # Letters standing on a curved path (Arrange > Text on Path).
        curve = QPainterPath()
        curve.moveTo(3, 20.5)
        curve.quadTo(12, 7.5, 21, 20.5)
        p.drawPath(curve)
        f = QFont("DejaVu Sans", 1)
        f.setPixelSize(9)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(color))
        for x, y, ang, ch in ((6.2, 12.6, -42, "A"), (12, 9.2, 0, "B"), (17.8, 12.6, 42, "C")):
            p.save()
            p.translate(x, y)
            p.rotate(ang)
            p.drawText(QRectF(-4.5, -6, 9, 9), Qt.AlignCenter, ch)
            p.restore()
    elif name in ("undo", "redo"):
        p.save()
        if name == "redo":
            p.translate(24, 0)
            p.scale(-1, 1)
        path = QPainterPath()
        path.moveTo(5, 11)
        path.lineTo(14, 11)
        path.cubicTo(18, 11, 20, 13.5, 20, 16)
        path.cubicTo(20, 18.5, 18, 20.5, 14.5, 20.5)
        path.lineTo(10, 20.5)
        p.drawPath(path)
        line(5, 11, 9.2, 7)
        line(5, 11, 9.2, 15)
        p.restore()
    elif name == "align-left":
        line(4, 4, 4, 20)
        p.setBrush(QColor(color)); p.setPen(Qt.NoPen)
        p.drawRect(QRectF(7, 6.5, 11, 4)); p.drawRect(QRectF(7, 13.5, 6.5, 4))
    elif name == "align-hcenter":
        line(12, 3.5, 12, 20.5)
        p.setBrush(QColor(color)); p.setPen(Qt.NoPen)
        p.drawRect(QRectF(5, 6.5, 14, 4)); p.drawRect(QRectF(8, 13.5, 8, 4))
    elif name == "align-right":
        line(20, 4, 20, 20)
        p.setBrush(QColor(color)); p.setPen(Qt.NoPen)
        p.drawRect(QRectF(6, 6.5, 11, 4)); p.drawRect(QRectF(10.5, 13.5, 6.5, 4))
    elif name == "align-top":
        line(4, 4, 20, 4)
        p.setBrush(QColor(color)); p.setPen(Qt.NoPen)
        p.drawRect(QRectF(6.5, 7, 4, 11)); p.drawRect(QRectF(13.5, 7, 4, 6.5))
    elif name == "align-vcenter":
        line(3.5, 12, 20.5, 12)
        p.setBrush(QColor(color)); p.setPen(Qt.NoPen)
        p.drawRect(QRectF(6.5, 5, 4, 14)); p.drawRect(QRectF(13.5, 8, 4, 8))
    elif name == "align-bottom":
        line(4, 20, 20, 20)
        p.setBrush(QColor(color)); p.setPen(Qt.NoPen)
        p.drawRect(QRectF(6.5, 6, 4, 11)); p.drawRect(QRectF(13.5, 10.5, 4, 6.5))
    elif name == "flip-h":
        p.setPen(_pen(color, 1.4))
        line(12, 4, 12, 20)
        poly([(9.5, 6), (4, 12), (9.5, 18)])
        poly([(14.5, 6), (20, 12), (14.5, 18)])
    elif name == "flip-v":
        p.setPen(_pen(color, 1.4))
        line(4, 12, 20, 12)
        poly([(6, 9.5), (12, 4), (18, 9.5)])
        poly([(6, 14.5), (12, 20), (18, 14.5)])
    elif name in ("rot-cw", "rot-ccw"):
        p.save()
        if name == "rot-ccw":
            p.translate(24, 0); p.scale(-1, 1)
        path = QPainterPath()
        rect = QRectF(5, 5, 14, 14)
        path.arcMoveTo(rect, 60)
        path.arcTo(rect, 60, -290)
        p.drawPath(path)
        arrow_head((17.2, 5.9), (13.5, 6.5), 4.5, 0.65)
        p.restore()
    elif name == "weld":
        a = QPainterPath()
        a.addRoundedRect(QRectF(4, 5.5, 11, 12), 1.8, 1.8)
        b = QPainterPath()
        b.addRoundedRect(QRectF(9, 7, 11, 12), 1.8, 1.8)
        p.drawPath(a.united(b))
    elif name == "subtract":
        a = QPainterPath()
        a.addRoundedRect(QRectF(4, 5, 11.5, 12), 1.8, 1.8)
        b = QPainterPath()
        b.addRoundedRect(QRectF(9, 8.5, 11.5, 12), 1.8, 1.8)
        p.drawPath(a.subtracted(b))
        p.setPen(QPen(QColor(color), 1.2, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(b)
    elif name == "intersect":
        a = QPainterPath()
        a.addRoundedRect(QRectF(4, 5, 11.5, 12), 1.8, 1.8)
        b = QPainterPath()
        b.addRoundedRect(QRectF(9, 8.5, 11.5, 12), 1.8, 1.8)
        p.setPen(_pen(color, 1.4))
        p.drawPath(a)
        p.drawPath(b)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawPath(a.intersected(b))
    elif name == "exclude":
        a = QPainterPath()
        a.addRoundedRect(QRectF(4, 5, 11.5, 12), 1.8, 1.8)
        b = QPainterPath()
        b.addRoundedRect(QRectF(9, 8.5, 11.5, 12), 1.8, 1.8)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawPath(a.united(b).subtracted(a.intersected(b)))
        p.setBrush(Qt.NoBrush)
        p.setPen(_pen(color, 1.2))
        p.drawPath(a.intersected(b))
    elif name in ("group", "ungroup"):
        if name == "group":
            p.setPen(QPen(QColor(color), 1.2, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawRect(QRectF(2.5, 2.5, 19, 19))
            p.setPen(_pen(color))
            p.drawRect(QRectF(5.5, 5.5, 7, 7))
            p.drawEllipse(QRectF(11.5, 11.5, 7, 7))
        else:
            p.drawRect(QRectF(3, 3, 8, 8))
            p.drawEllipse(QRectF(13, 13, 8, 8))
            p.setPen(QPen(QColor(color), 1.2, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawRect(QRectF(1.5, 1.5, 11, 11))
            p.drawRect(QRectF(11.5, 11.5, 11, 11))
    elif name == "shadow":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.setOpacity(0.45)
        p.drawRoundedRect(QRectF(8, 8, 12, 12), 1.5, 1.5)
        p.setOpacity(1.0)
        p.setBrush(QColor(checked_color) if color == checked_color else QColor("#ffffff"))
        p.setPen(_pen(color))
        p.drawRoundedRect(QRectF(4, 4, 12, 12), 1.5, 1.5)
    elif name in ("addpoint", "delpoint", "scissors", "startpoint", "point-cusp",
                  "point-smooth", "point-symmetric", "seg-line", "seg-curve", "point-delete",
                  "point-break", "point-join", "point-align-h", "point-align-v",
                  "point-round", "point-sharpen", "point-right-angle", "point-straighten",
                  "point-smooth-curve", "remove-tiny", "point-align-line", "seg-length-angle",
                  "seg-arc", "point-arc-smooth", "point-arc-3", "makearc"):
        # Point-editing icons: squares are points, small circles are handles.
        def pt(x, y, r=2.2, filled=False):
            p.save()
            p.setPen(_pen(color, 1.4))
            p.setBrush(QColor(color) if filled else QColor(checked_color)
                       if color == checked_color else QColor("#ffffff"))
            p.drawRect(QRectF(x - r, y - r, 2 * r, 2 * r))
            p.restore()

        def handle(x0, y0, x1, y1):
            p.save()
            p.setPen(_pen(color, 1.1))
            line(x0, y0, x1, y1)
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(x1, y1), 1.6, 1.6)
            p.restore()

        def curve(*pts):
            path = QPainterPath()
            path.moveTo(*pts[0])
            if len(pts) == 3:
                path.quadTo(*pts[1], *pts[2])
            else:
                path.cubicTo(*pts[1], *pts[2], *pts[3])
            p.drawPath(path)

        if name in ("addpoint", "delpoint"):
            curve((3, 18), (10, 4), (21, 14))
            pt(11.5, 10.5)
            p.setPen(_pen(color, 2.0))
            line(15, 20, 21, 20)
            if name == "addpoint":
                line(18, 17, 18, 23)
        elif name == "scissors":
            p.drawEllipse(QPointF(6.5, 17.5), 3.2, 3.2)
            p.drawEllipse(QPointF(17.5, 17.5), 3.2, 3.2)
            line(8.6, 15, 18, 3.5)
            line(15.4, 15, 6, 3.5)
        elif name == "startpoint":
            curve((6, 17), (12, 4), (21, 9))
            pt(6, 17)
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(1.5, 12.5, 9, 9))
            arrow_head((15.5, 7.4), (12.5, 9.5), length=4, spread=0.7)
        elif name in ("point-cusp", "point-smooth", "point-symmetric"):
            curve((3, 20), (8, 12), (12, 12))
            curve((12, 12), (16, 12), (21, 20))
            if name == "point-cusp":
                handle(12, 12, 6.5, 5)
                handle(12, 12, 18.5, 6)
            elif name == "point-smooth":   # in line, different lengths
                handle(12, 12, 2.5, 12)
                handle(12, 12, 16, 12)
            else:                           # in line, the same length
                handle(12, 12, 5, 12)
                handle(12, 12, 19, 12)
            pt(12, 12)
        elif name == "seg-line":
            line(4, 19, 20, 5)
            pt(4, 19)
            pt(20, 5)
        elif name == "seg-curve":
            curve((4, 19), (4, 6), (20, 18), (20, 5))
            pt(4, 19)
            pt(20, 5)
        elif name == "point-delete":
            curve((3, 18), (12, 6), (21, 18))
            pt(12, 12)
            p.setPen(_pen(color, 1.8))
            line(16, 3, 22, 9)
            line(22, 3, 16, 9)
        elif name == "point-break":
            curve((2.5, 18), (6, 10), (10, 11))
            curve((14, 11), (18, 10), (21.5, 18))
            pt(9.5, 11)
            pt(14.5, 11)
            p.setPen(_pen(color, 1.1))
            line(12, 3, 12, 7)
            line(12, 15, 12, 19)
        elif name == "point-join":
            curve((2.5, 18), (6, 10), (10, 11))
            curve((14, 11), (18, 10), (21.5, 18))
            pt(12, 11, filled=True)
            arrow_head((10.5, 5), (6, 5), length=3, spread=0.7)
            arrow_head((13.5, 5), (18, 5), length=3, spread=0.7)
            line(6, 5, 10.5, 5)
            line(18, 5, 13.5, 5)
        elif name in ("point-align-h", "point-align-v"):
            p.setPen(QPen(QColor(color), 1.1, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
            if name == "point-align-h":
                line(2, 12, 22, 12)
                p.setPen(_pen(color))
                for x in (5, 12, 19):
                    pt(x, 12)
            else:
                line(12, 2, 12, 22)
                p.setPen(_pen(color))
                for y in (5, 12, 19):
                    pt(12, y)
        elif name == "point-round":
            path = QPainterPath()
            path.moveTo(4, 21)
            path.lineTo(4, 11)
            path.quadTo(4, 4, 11, 4)
            path.lineTo(21, 4)
            p.drawPath(path)
            pt(4, 11)
            pt(11, 4)
        elif name == "point-sharpen":
            p.setPen(QPen(QColor(color), 1.1, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
            curve((4, 12), (4, 4), (12, 4))
            p.setPen(_pen(color))
            poly([(4, 21), (4, 4), (21, 4)], close=False)
            pt(4, 4, filled=True)
        elif name == "point-right-angle":
            p.setPen(QPen(QColor(color), 1.1, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
            line(4, 20, 20, 4)
            p.setPen(_pen(color))
            poly([(4, 20), (20, 20), (20, 4)], close=False)
            pt(4, 20)
            pt(20, 4)
            pt(20, 20, filled=True)
        elif name == "point-straighten":
            line(3, 12, 21, 12)
            pt(4, 12)
            pt(20, 12)
            p.setPen(_pen(color, 1.6))
            line(9.5, 6, 14.5, 11)
            line(14.5, 6, 9.5, 11)
        elif name == "point-smooth-curve":
            p.setPen(QPen(QColor(color), 1.1, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
            poly([(3, 19), (8, 7), (14, 17), (21, 5)], close=False)
            p.setPen(_pen(color))
            curve((3, 19), (6, 4), (16, 21), (21, 5))
        elif name == "point-align-line":
            p.setPen(QPen(QColor(color), 1.1, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
            line(2, 21, 22, 3)
            p.setPen(_pen(color))
            for x, y in ((4.5, 19), (12, 12), (19.5, 5)):
                pt(x, y)
        elif name == "seg-length-angle":
            line(4, 20, 19, 6)
            line(4, 20, 21, 20)
            arc = QPainterPath()
            arc.arcMoveTo(QRectF(-4, 12, 16, 16), 0)
            arc.arcTo(QRectF(-4, 12, 16, 16), 0, 43)
            p.setPen(_pen(color, 1.2))
            p.drawPath(arc)
            pt(4, 20)
            pt(19, 6)
        elif name == "makearc":
            # a segment being pulled into an arc
            p.setPen(QPen(QColor(color), 1.1, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
            line(3, 19, 21, 19)
            p.setPen(_pen(color))
            curve((3, 19), (12, 7), (21, 19))
            pt(3, 19)
            pt(21, 19)
            arrow_head((12, 4), (12, 11), length=3.5, spread=0.7)
            line(12, 11, 12, 4.5)
        elif name == "seg-arc":
            p.setPen(QPen(QColor(color), 1.1, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
            line(3, 18, 21, 18)
            p.setPen(_pen(color))
            arc = QPainterPath()
            arc.arcMoveTo(QRectF(3, 9, 18, 18), 180)
            arc.arcTo(QRectF(3, 9, 18, 18), 180, -180)
            p.drawPath(arc)
            pt(3, 18)
            pt(21, 18)
        elif name == "point-arc-smooth":
            line(2, 19, 9, 19)
            arc = QPainterPath()
            arc.moveTo(9, 19)
            arc.cubicTo(15, 19, 20, 14, 20, 6)
            p.drawPath(arc)
            pt(9, 19)
            pt(20, 6)
        elif name == "point-arc-3":
            arc = QPainterPath()
            arc.arcMoveTo(QRectF(3, 6, 18, 18), 180)
            arc.arcTo(QRectF(3, 6, 18, 18), 180, -180)
            p.drawPath(arc)
            pt(3, 15)
            pt(21, 15)
            pt(12, 6, filled=True)
        else:  # remove-tiny
            p.drawRect(QRectF(3, 6, 11, 11))
            p.setBrush(QColor(color))
            for x, y in ((18, 6), (20, 11), (17.5, 16), (21, 19)):
                p.drawEllipse(QPointF(x, y), 1.0, 1.0)
            p.setBrush(Qt.NoBrush)
    elif name in ("autotrace", "colortrace", "centertrace", "picturecut"):
        # a little "photo" (mountains under a sun) with what the trace makes of it
        mono = color == checked_color
        frame = QColor(color)
        p.setPen(_pen(color, 1.3))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(2.5, 3.5, 13, 11))
        sky = QPainterPath()
        sky.moveTo(3.5, 13.5)
        sky.lineTo(7.5, 8)
        sky.lineTo(10, 10.5)
        sky.lineTo(12, 8.5)
        sky.lineTo(14.5, 13.5)
        sky.closeSubpath()
        p.fillPath(sky, frame if mono else QColor("#16a34a"))
        p.setPen(Qt.NoPen)
        p.setBrush(frame if mono else QColor("#f59e0b"))
        p.drawEllipse(QPointF(12.2, 6.3), 1.4, 1.4)
        if name == "autotrace":
            # a traced outline with nodes
            p.setPen(_pen(color if mono else "#2563eb", 1.6))
            p.setBrush(Qt.NoBrush)
            poly([(11, 21), (15.5, 13.5), (18, 17), (20, 14.5), (22.5, 21)])
            p.setBrush(QColor("#ffffff"))
            for x, y in ((15.5, 13.5), (20, 14.5)):
                p.drawRect(QRectF(x - 1.2, y - 1.2, 2.4, 2.4))
        elif name == "colortrace":
            for i, c in enumerate(("#dc2626", "#2563eb", "#facc15")):
                p.setPen(_pen(color, 0.9))
                p.setBrush(frame if mono else QColor(c))
                p.drawRect(QRectF(11.5 + i * 3.8, 16.5, 3.2, 5.5))
        elif name == "centertrace":
            p.setPen(_pen(color if mono else "#2563eb", 1.8))
            p.setBrush(Qt.NoBrush)
            path = QPainterPath()
            path.moveTo(11, 21.5)
            path.cubicTo(13, 14, 17, 22, 19, 15.5)
            path.lineTo(22.5, 14.5)
            p.drawPath(path)
        else:  # picturecut: stripes of varying width
            p.setPen(Qt.NoPen)
            p.setBrush(frame if mono else QColor("#111827"))
            for i, wdt in enumerate((1.0, 2.2, 1.6)):
                y = 15.5 + i * 2.8
                p.drawRoundedRect(QRectF(10.5, y - wdt / 2, 12, wdt), 0.6, 0.6)
    elif name == "measure":
        # a ruler laid diagonally
        p.save()
        p.translate(12, 12)
        p.rotate(-45)
        p.drawRect(QRectF(-10, -3.5, 20, 7))
        for k in range(-7, 8, 3):
            p.drawLine(QPointF(k, -3.5), QPointF(k, -0.5 if k % 2 else 0.5))
        p.restore()
    elif name == "knife":
        # craft-knife blade over a dashed cut line
        poly([(4, 20), (15.5, 8.5), (19.5, 4.5), (17.5, 11), (7, 21.5)])
        line(15.5, 8.5, 17.5, 11)
        p.setPen(QPen(QColor(color), 1.2, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
        line(2.5, 13, 9, 6.5)
    elif name == "eraser":
        p.save()
        p.translate(12, 12)
        p.rotate(-40)
        p.drawRoundedRect(QRectF(-8.5, -4.5, 17, 9), 1.8, 1.8)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(-8.5, -4.5, 6.5, 9), 1.8, 1.8)
        p.restore()
        line(5, 21, 19, 21)
    elif name == "distort":
        top = QPainterPath()
        top.moveTo(3, 10)
        top.quadTo(12, 1, 21, 10)
        bottom = QPainterPath()
        bottom.moveTo(3, 20)
        bottom.quadTo(12, 13, 21, 20)
        p.drawPath(top)
        p.drawPath(bottom)
        line(3, 10, 3, 20)
        line(21, 10, 21, 20)
    elif name == "stripes":
        clip = QPainterPath()
        clip.addEllipse(QRectF(3, 3, 18, 18))
        p.drawPath(clip)
        p.save()
        p.setClipPath(clip)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        for y in (5, 10, 15):
            p.drawRect(QRectF(2, y, 20, 2.6))
        p.restore()
    elif name == "rhinestone":
        p.setBrush(QColor(color))
        for k in range(8):
            a = 2 * math.pi * k / 8
            p.drawEllipse(QPointF(12 + 8 * math.cos(a), 12 + 8 * math.sin(a)), 1.7, 1.7)
        p.drawEllipse(QPointF(12, 12), 1.7, 1.7)
    elif name == "nest":
        p.drawRect(QRectF(3, 3, 18, 18))
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        p.drawRect(QRectF(5.5, 5.5, 7, 5)); p.drawRect(QRectF(14, 5.5, 4.5, 8))
        p.drawRect(QRectF(5.5, 12, 7, 6.5)); p.drawRect(QRectF(14, 15, 4.5, 3.5))
    elif name == "step-repeat":
        for r in range(2):
            for c in range(3):
                p.drawRect(QRectF(3 + c * 6.5, 6 + r * 7, 4.5, 5))
    elif name in ("distribute-h", "distribute-v"):
        p.save()
        if name == "distribute-v":
            p.translate(24, 0)
            p.rotate(90)
        line(3.5, 4, 3.5, 20)
        line(20.5, 4, 20.5, 20)
        p.setBrush(QColor(color)); p.setPen(Qt.NoPen)
        p.drawRect(QRectF(6, 8, 3.5, 8)); p.drawRect(QRectF(10.25, 6, 3.5, 12))
        p.drawRect(QRectF(14.5, 9, 3.5, 6))
        p.restore()
    elif name == "arrow":
        poly([(3, 9.5), (13, 9.5), (13, 5), (21, 12), (13, 19), (13, 14.5), (3, 14.5)])
    elif name == "outline":
        p.drawRoundedRect(QRectF(4, 4, 16, 16), 2.5, 2.5)
        p.setPen(_pen(color, 1.5))
        p.drawRoundedRect(QRectF(8, 8, 8, 8), 1.5, 1.5)
    elif name == "simplify":
        p.setPen(QPen(QColor(color), 1.1, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
        poly([(4, 17), (8, 7), (12, 17), (16, 7), (20, 17)], close=False)
        p.setPen(_pen(color, 1.8))
        path = QPainterPath()
        path.moveTo(4, 17)
        path.cubicTo(7, 7, 9, 7, 12, 12)
        path.cubicTo(15, 17, 17, 17, 20, 17)
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        for x, y in ((4, 17), (12, 12), (20, 17)):
            p.drawEllipse(QPointF(x, y), 1.4, 1.4)
    elif name == "to-curves":
        p.drawEllipse(QRectF(5, 5, 14, 14))
        p.setPen(_pen(color, 1.2))
        p.setBrush(QColor(color))
        for x, y in ((12, 5), (19, 12), (12, 19), (5, 12)):
            p.drawRect(QRectF(x - 2, y - 2, 4, 4))
    elif name == "break-apart":
        poly([(4, 6.5), (9.5, 8), (9.5, 16), (4, 17.5)])
        poly([(14.5, 8), (20, 6.5), (20, 17.5), (14.5, 16)])
        p.setPen(_pen(color, 1.3))
        line(12, 5, 12, 19)
    elif name == "close-open":
        path = QPainterPath()
        path.moveTo(6, 17)
        path.lineTo(6, 8)
        path.cubicTo(6, 4, 18, 4, 18, 8)
        path.lineTo(18, 17)
        p.drawPath(path)
        p.setPen(QPen(QColor(color), 1.3, Qt.DashLine, Qt.RoundCap, Qt.RoundJoin))
        line(6, 17, 18, 17)
        p.setPen(_pen(color, 1.2))
        p.setBrush(QColor(color))
        for x, y in ((6, 17), (18, 17)):
            p.drawRect(QRectF(x - 2, y - 2, 4, 4))
    elif name == "reverse":
        line(5, 8, 19, 8)
        arrow_head((19, 8), (15, 8))
        line(19, 16, 5, 16)
        arrow_head((5, 16), (9, 16))
    elif name == "center":
        p.drawRoundedRect(QRectF(4, 4, 16, 16), 2, 2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(9, 9, 6, 6), 1, 1)
        p.setPen(_pen(color, 1.2))
        line(12, 1.5, 12, 4)
        line(12, 20, 12, 22.5)
        line(1.5, 12, 4, 12)
        line(20, 12, 22.5, 12)
    elif name in ("eye", "eye-off"):
        path = QPainterPath()
        path.moveTo(2.5, 12)
        path.cubicTo(6, 5.5, 18, 5.5, 21.5, 12)
        path.cubicTo(18, 18.5, 6, 18.5, 2.5, 12)
        p.drawPath(path)
        p.drawEllipse(QPointF(12, 12), 3.0, 3.0)
        if name == "eye-off":
            line(4, 4, 20, 20)
    elif name in ("layer-top", "layer-up", "layer-down", "layer-bottom"):
        # arrows for the stacking order; Top / Bottom stop against a bar
        up = name in ("layer-top", "layer-up")
        tip, tail = ((12, 6.5), (12, 20)) if up else ((12, 17.5), (12, 4))
        if name == "layer-top":
            line(5, 3.5, 19, 3.5)
        elif name == "layer-bottom":
            line(5, 20.5, 19, 20.5)
        else:
            tip, tail = ((12, 4), (12, 20)) if up else ((12, 20), (12, 4))
        line(tail[0], tail[1], tip[0], tip[1])
        arrow_head(tip, tail, length=6, spread=0.7)
    elif name == "rename":
        # pencil
        poly([(5, 19), (6, 15), (16.5, 4.5), (19.5, 7.5), (9, 18)])
        line(14.5, 6.5, 17.5, 9.5)
        line(5, 19, 6, 15)
        line(5, 21, 19, 21)
    elif name in ("lock", "unlock"):
        p.drawRoundedRect(QRectF(5.5, 11, 13, 9), 1.5, 1.5)
        path = QPainterPath()
        if name == "lock":
            path.moveTo(8.5, 11); path.lineTo(8.5, 8)
            path.cubicTo(8.5, 4, 15.5, 4, 15.5, 8); path.lineTo(15.5, 11)
        else:
            path.moveTo(8.5, 11); path.lineTo(8.5, 7)
            path.cubicTo(8.5, 3, 15.5, 3, 15.5, 7)
        p.drawPath(path)
    elif name == "trash":
        line(4.5, 6.5, 19.5, 6.5)
        line(9.5, 6.5, 10, 4.5); line(10, 4.5, 14, 4.5); line(14, 4.5, 14.5, 6.5)
        poly([(6.5, 6.5), (7.5, 20), (16.5, 20), (17.5, 6.5)], close=False)
        line(10, 10, 10, 17); line(14, 10, 14, 17)
    elif name in ("front", "back"):
        if name == "front":
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(4, 4, 11, 11))
            p.setBrush(QColor(color))
            p.drawRect(QRectF(9, 9, 11, 11))
        else:
            p.setBrush(QColor(color))
            p.drawRect(QRectF(4, 4, 11, 11))
            p.setBrush(QColor("#ffffff"))
            p.drawRect(QRectF(9, 9, 11, 11))
    elif name == "preview":
        poly([(7, 4.5), (19, 12), (7, 19.5)], fill=True)
    elif name == "send":
        poly([(3, 11), (21, 3.5), (14, 21), (11, 13.5)], close=True)
        line(11, 13.5, 21, 3.5)
    elif name == "fit":
        for (x1, y1, x2, y2) in ((4, 9, 4, 4), (4, 4, 9, 4), (15, 4, 20, 4), (20, 4, 20, 9),
                                 (20, 15, 20, 20), (20, 20, 15, 20), (9, 20, 4, 20), (4, 20, 4, 15)):
            line(x1, y1, x2, y2)
    elif name == "plus":
        line(12, 5, 12, 19); line(5, 12, 19, 12)
    elif name == "minus":
        line(5, 12, 19, 12)
    elif name == "file":
        poly([(6, 3), (14, 3), (19, 8), (19, 21), (6, 21)])
        poly([(14, 3), (14, 8), (19, 8)], close=False)
    elif name == "chevron-up":
        poly([(5, 15), (12, 8), (19, 15)], close=False)
    elif name == "chevron-down":
        poly([(5, 9), (12, 16), (19, 9)], close=False)
    p.end()
    if not mono and name in ICON_FILLS:
        pm = _fill_regions(pm, ICON_FILLS[name])
    icon = QIcon(pm)
    return icon


def checked_icon(name, size=20, normal="#334155", active="#ffffff"):
    """Return an icon that switches colour when the parent button is checked."""
    icon = QIcon()
    icon.addPixmap(make_icon(name, normal, size).pixmap(size, size), QIcon.Normal, QIcon.Off)
    icon.addPixmap(make_icon(name, active, size).pixmap(size, size), QIcon.Normal, QIcon.On)
    return icon
