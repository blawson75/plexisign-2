"""Small reusable widgets."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton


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
