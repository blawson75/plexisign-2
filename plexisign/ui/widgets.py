"""Small reusable widgets."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractScrollArea, QAbstractSpinBox, QApplication,
                               QColorDialog, QComboBox, QDoubleSpinBox, QPushButton)

# Widgets that only take the mouse wheel after being clicked.
_WHEEL_GUARDED = (QComboBox, QAbstractSpinBox)

# Common sign-vinyl colours (generic names, approximate on-screen values).
# They fill the 16 "Custom colors" slots of the colour picker.
VINYL_COLOURS = (
    ("White", "#ffffff"), ("Black", "#111111"), ("Signal red", "#c8102e"),
    ("Burgundy", "#7a1f2b"), ("Orange", "#f26522"), ("Sunflower yellow", "#ffc72c"),
    ("Lime green", "#7ac143"), ("Forest green", "#1f5d3a"), ("Sky blue", "#4fa3dc"),
    ("Royal blue", "#1d4f91"), ("Navy", "#1b2a4a"), ("Purple", "#5b2c83"),
    ("Brown", "#6b4423"), ("Light grey", "#b8bcc0"), ("Metallic silver", "#9ea2a6"),
    ("Metallic gold", "#b5964d"),
)


def install_vinyl_palette():
    """Put the vinyl colours in the colour picker's custom colour slots."""
    for i, (_name, value) in enumerate(VINYL_COLOURS[:QColorDialog.customCount()]):
        QColorDialog.setCustomColor(i, QColor(value))


class DownwardSpinBox(QDoubleSpinBox):
    """A number field whose Up arrow lowers the value and Down arrow raises it.

    Used for Y positions: the page's Y axis points down, so Up (key, arrow
    button or wheel) moves the shape up the page and Down moves it down.
    """

    def stepBy(self, steps):
        super().stepBy(-steps)

    def stepEnabled(self):
        flags = super().stepEnabled()
        up = bool(flags & QAbstractSpinBox.StepUpEnabled)
        down = bool(flags & QAbstractSpinBox.StepDownEnabled)
        out = QAbstractSpinBox.StepNone
        if down:
            out |= QAbstractSpinBox.StepUpEnabled
        if up:
            out |= QAbstractSpinBox.StepDownEnabled
        return out


class WheelGuard(QObject):
    """Stop the mouse wheel changing dropdowns and number fields not yet clicked.

    Installed once on the application.  Combo boxes and spin boxes only react
    to the wheel after they have been clicked (and so have keyboard focus);
    otherwise the wheel scrolls the panel they sit in, so scrolling the
    sidebar never changes a setting by accident.  They also stop taking focus
    from the wheel.
    """

    def eventFilter(self, obj, event):
        etype = event.type()
        if etype == QEvent.Polish and isinstance(obj, _WHEEL_GUARDED):
            obj.setFocusPolicy(Qt.StrongFocus)
        elif etype == QEvent.Wheel and isinstance(obj, _WHEEL_GUARDED) and not obj.hasFocus():
            area = obj.parentWidget()
            while area is not None and not isinstance(area, QAbstractScrollArea):
                area = area.parentWidget()
            if area is not None:
                QApplication.sendEvent(area.viewport(), event)
            return True
        return super().eventFilter(obj, event)


_wheel_guard = None


def install_wheel_guard(app=None):
    """Install :class:`WheelGuard` on the application (only once)."""
    global _wheel_guard
    app = app or QApplication.instance()
    if app is None or _wheel_guard is not None:
        return _wheel_guard
    _wheel_guard = WheelGuard(app)
    app.installEventFilter(_wheel_guard)
    return _wheel_guard


class ColorButton(QPushButton):
    """A swatch button that shows the current colour (or 'none')."""

    def __init__(self, parent=None, default="#c7d2fe"):
        super().__init__(parent)
        self.setObjectName("ColorSwatch")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self._color = None
        self.last_color = default
        self.set_color(default)

    def color(self):
        return self._color

    def set_color(self, color):
        self._color = color
        if color:
            self.last_color = color
            self.setText("")
            self.setStyleSheet(
                f"background-color: {color}; border: 1px solid #94a3b8; border-radius: 4px;")
            self.setToolTip(f"Colour {color} — click to change")
        else:
            self.setText("none")
            self.setStyleSheet(
                "background-color: #f1f5f9; color: #94a3b8; border: 1px dashed #94a3b8; "
                "border-radius: 4px; font-size: 10px; padding: 0px;")
            self.setToolTip("No colour — click to choose")
