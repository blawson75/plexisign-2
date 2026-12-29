"""Dialogs and the serial-send worker thread."""

from __future__ import annotations

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QLabel, QSlider, QSpinBox, QVBoxLayout)

from .. import serial_send, updater
from .units import UnitManager


class OffsetDialog(QDialog):
    def __init__(self, parent=None, initial=2.0):
        super().__init__(parent)
        self.setWindowTitle("Outline / Offset")
        self.setModal(True)
        self.setMinimumWidth(340)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 14)
        lay.setSpacing(10)
        info = QLabel("Grows or shrinks closed shapes by a distance. Positive values "
                      "expand the outline, negative values pull it inward.")
        info.setWordWrap(True)
        info.setObjectName("Muted")
        lay.addWidget(info)
        form = QFormLayout()
        form.setSpacing(8)
        parent_units = getattr(parent, "units", None)
        self._units = UnitManager(parent_units.system if parent_units is not None else "metric")
        self.distance = QDoubleSpinBox()
        self._units.register(self.distance, -5000.0, 5000.0, 2, 0.5, float(initial))
        self.distance.selectAll()
        form.addRow("Distance", self.distance)
        self.join = QComboBox()
        self.join.addItem("Round corners", "round")
        self.join.addItem("Miter corners", "miter")
        self.join.addItem("Bevel corners", "bevel")
        form.addRow("Corner style", self.join)
        lay.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Apply")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def values(self):
        return self._units.mm(self.distance), self.join.currentData()


def _dialog_frame(dlg, title, text):
    dlg.setWindowTitle(title)
    dlg.setModal(True)
    dlg.setMinimumWidth(360)
    lay = QVBoxLayout(dlg)
    lay.setContentsMargins(16, 16, 16, 14)
    lay.setSpacing(10)
    info = QLabel(text)
    info.setWordWrap(True)
    info.setObjectName("Muted")
    lay.addWidget(info)
    form = QFormLayout()
    form.setSpacing(8)
    lay.addLayout(form)
    parent_units = getattr(dlg.parent(), "units", None)
    units = UnitManager(parent_units.system if parent_units is not None else "metric")
    return lay, form, units


def _dialog_buttons(dlg, lay, ok_text="Apply"):
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText(ok_text)
    buttons.accepted.connect(dlg.accept)
    buttons.rejected.connect(dlg.reject)
    lay.addWidget(buttons)


class StepRepeatDialog(QDialog):
    """Grid of copies with optional automatic numbering (serialize)."""

    def __init__(self, parent=None, serialize_default=False):
        super().__init__(parent)
        lay, form, self._units = _dialog_frame(
            self, "Step and Repeat",
            "Makes a grid of copies of the selection. The gaps are the space between "
            "copies. Serialize adds to the last number in each text object, keeping "
            "leading zeros (e.g. 001, 002, 003…).")
        self.columns = QSpinBox()
        self.columns.setRange(1, 200)
        self.columns.setValue(3)
        self.rows = QSpinBox()
        self.rows.setRange(1, 200)
        self.rows.setValue(1)
        self.gap_x = QDoubleSpinBox()
        self._units.register(self.gap_x, -5000.0, 5000.0, 2, 1.0, 5.0)
        self.gap_y = QDoubleSpinBox()
        self._units.register(self.gap_y, -5000.0, 5000.0, 2, 1.0, 5.0)
        self.serialize = QCheckBox("Serialize numbers in text")
        self.serialize.setChecked(bool(serialize_default))
        self.increment = QSpinBox()
        self.increment.setRange(-1000, 1000)
        self.increment.setValue(1)
        self.increment.setEnabled(self.serialize.isChecked())
        self.serialize.toggled.connect(self.increment.setEnabled)
        form.addRow("Columns", self.columns)
        form.addRow("Rows", self.rows)
        form.addRow("Horizontal gap", self.gap_x)
        form.addRow("Vertical gap", self.gap_y)
        form.addRow(self.serialize)
        form.addRow("Increment", self.increment)
        _dialog_buttons(self, lay)

    def values(self):
        return (self.columns.value(), self.rows.value(), self._units.mm(self.gap_x),
                self._units.mm(self.gap_y), self.serialize.isChecked(), self.increment.value())


class ShadowDialog(QDialog):
    """Drop or block (extruded) shadow settings."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay, form, self._units = _dialog_frame(
            self, "Shadow",
            "Adds a shadow shape behind the selection in its own colour. Drop moves a "
            "copy of the outline; Block extrudes it into a solid 3-D shadow. Cut out "
            "removes the part hidden under the artwork so the vinyl layers don't overlap.")
        self.style = QComboBox()
        self.style.addItem("Drop shadow", "drop")
        self.style.addItem("Block shadow (3-D)", "block")
        self.dx = QDoubleSpinBox()
        self._units.register(self.dx, -1000.0, 1000.0, 2, 0.5, 2.0)
        self.dy = QDoubleSpinBox()
        self._units.register(self.dy, -1000.0, 1000.0, 2, 0.5, 2.0)
        self.color = QComboBox()
        for name, value in (("Slate grey", "#475569"), ("Black", "#000000"),
                            ("White", "#ffffff"), ("Red", "#dc2626"), ("Blue", "#2563eb"),
                            ("Gold", "#ca8a04"), ("Green", "#16a34a")):
            self.color.addItem(name, value)
        self.knockout = QCheckBox("Cut out under the artwork")
        self.knockout.setChecked(True)
        form.addRow("Style", self.style)
        form.addRow("Offset X", self.dx)
        form.addRow("Offset Y", self.dy)
        form.addRow("Colour", self.color)
        form.addRow(self.knockout)
        _dialog_buttons(self, lay, "Add shadow")

    def values(self):
        return (self.style.currentData(), self._units.mm(self.dx), self._units.mm(self.dy),
                self.color.currentData(), self.knockout.isChecked())


class NestDialog(QDialog):
    """Rectangular nesting onto a roll width."""

    def __init__(self, parent=None, width=600.0):
        super().__init__(parent)
        lay, form, self._units = _dialog_frame(
            self, "Nest",
            "Packs the selected artwork (or everything, if nothing is selected) as "
            "tightly as possible across the roll width, starting at the top-left of "
            "the page, to save vinyl. Groups stay together.")
        self.width = QDoubleSpinBox()
        self._units.register(self.width, 10.0, 100000.0, 1, 10.0, float(width))
        self.width.setToolTip("Usable roll / media width to pack into")
        self.spacing = QDoubleSpinBox()
        self._units.register(self.spacing, 0.0, 1000.0, 2, 0.5, 3.0)
        self.spacing.setToolTip("Clear space kept between items and from the edges")
        self.rotate = QCheckBox("Allow 90° rotation")
        self.rotate.setToolTip("Turn items sideways when that uses less material "
                               "(turned text is converted to curves)")
        form.addRow("Roll width", self.width)
        form.addRow("Spacing", self.spacing)
        form.addRow(self.rotate)
        _dialog_buttons(self, lay, "Nest")

    def values(self):
        return (self._units.mm(self.width), self._units.mm(self.spacing),
                self.rotate.isChecked())


class DistortDialog(QDialog):
    """Envelope distortion presets with a live preview on the canvas."""

    changed = Signal(str, float)

    STYLES = (("Arch", "arch"), ("Bulge", "bulge"), ("Pinch", "pinch"), ("Wave", "wave"),
              ("Flag", "flag"), ("Perspective", "perspective"))

    def __init__(self, parent=None):
        super().__init__(parent)
        lay, form, self._units = _dialog_frame(
            self, "Distort",
            "Bends the selection with an envelope. The canvas previews the result as "
            "you change it; negative amounts bend the other way. Text is converted "
            "to curves when you apply.")
        self.style = QComboBox()
        for label, value in self.STYLES:
            self.style.addItem(label, value)
        self.amount = QSpinBox()
        self.amount.setRange(-100, 100)
        self.amount.setValue(30)
        self.amount.setSuffix(" %")
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(-100, 100)
        self.slider.setValue(30)
        self.slider.valueChanged.connect(self.amount.setValue)
        self.amount.valueChanged.connect(self.slider.setValue)
        form.addRow("Style", self.style)
        form.addRow("Amount", self.amount)
        form.addRow("", self.slider)
        self.style.currentIndexChanged.connect(self._emit)
        self.amount.valueChanged.connect(self._emit)
        _dialog_buttons(self, lay)

    def _emit(self, *_):
        self.changed.emit(*self.values())

    def values(self):
        return self.style.currentData(), self.amount.value() / 100.0


class StripesDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay, form, self._units = _dialog_frame(
            self, "Stripes",
            "Cuts the selected shapes into parallel stripes. Set the stripe width, the "
            "gap between stripes and the angle (0° = horizontal).")
        self.stripe = QDoubleSpinBox()
        self._units.register(self.stripe, 0.1, 1000.0, 2, 0.5, 3.0)
        self.gap = QDoubleSpinBox()
        self._units.register(self.gap, 0.0, 1000.0, 2, 0.5, 2.0)
        self.angle = QDoubleSpinBox()
        self.angle.setRange(-180.0, 180.0)
        self.angle.setDecimals(1)
        self.angle.setSuffix(" °")
        form.addRow("Stripe width", self.stripe)
        form.addRow("Gap", self.gap)
        form.addRow("Angle", self.angle)
        _dialog_buttons(self, lay)

    def values(self):
        return self._units.mm(self.stripe), self._units.mm(self.gap), self.angle.value()


class RhinestoneDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        from ..geometry import RHINESTONE_SIZES
        lay, form, self._units = _dialog_frame(
            self, "Rhinestone Template",
            "Lays out stones along the outline and/or packed inside the selected shapes "
            "and adds them as holes to cut in template material. Holes are made a little "
            "larger than the stones by the clearance.")
        self.size = QComboBox()
        for name, mm in RHINESTONE_SIZES:
            self.size.addItem(f"{name} — {mm:g} mm", mm)
        self.size.setCurrentIndex(1)
        self.gap = QDoubleSpinBox()
        self._units.register(self.gap, 0.0, 50.0, 2, 0.1, 0.6)
        self.clearance = QDoubleSpinBox()
        self._units.register(self.clearance, 0.0, 5.0, 2, 0.05, 0.2)
        self.mode = QComboBox()
        self.mode.addItem("Outline", "outline")
        self.mode.addItem("Fill", "fill")
        self.mode.addItem("Outline and fill", "both")
        form.addRow("Stone size", self.size)
        form.addRow("Gap between stones", self.gap)
        form.addRow("Hole clearance", self.clearance)
        form.addRow("Layout", self.mode)
        _dialog_buttons(self, lay, "Create template")

    def values(self):
        return (float(self.size.currentData()), self._units.mm(self.gap),
                self.mode.currentData(), self._units.mm(self.clearance))


class LengthAngleDialog(QDialog):
    """Apply Length and Angle to segments."""

    def __init__(self, parent=None, length=10.0, angle=0.0):
        super().__init__(parent)
        lay, form, self._units = _dialog_frame(
            self, "Apply Length and Angle",
            "Sets the straight-line length and/or angle of the selected segments by moving "
            "each segment's end point. Angles are counter-clockwise from the right "
            "(0° → right, 90° → up). The fields start with the first segment's values.")
        self.use_length = QCheckBox("Length")
        self.use_length.setChecked(True)
        self.length = QDoubleSpinBox()
        self._units.register(self.length, 0.0, 100000.0, 2, 1.0, float(length))
        self.use_angle = QCheckBox("Angle")
        self.use_angle.setChecked(True)
        self.angle = QDoubleSpinBox()
        self.angle.setRange(-360.0, 360.0)
        self.angle.setDecimals(2)
        self.angle.setSuffix(" °")
        self.angle.setValue(float(angle))
        self.use_length.toggled.connect(self.length.setEnabled)
        self.use_angle.toggled.connect(self.angle.setEnabled)
        form.addRow(self.use_length, self.length)
        form.addRow(self.use_angle, self.angle)
        _dialog_buttons(self, lay)

    def values(self):
        return (self._units.mm(self.length) if self.use_length.isChecked() else None,
                self.angle.value() if self.use_angle.isChecked() else None)


class SimplifyDialog(QDialog):
    def __init__(self, parent=None, initial=0.2):
        super().__init__(parent)
        self.setWindowTitle("Simplify Paths")
        self.setModal(True)
        self.setMinimumWidth(340)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 14)
        lay.setSpacing(10)
        info = QLabel("Reduces the number of nodes while keeping the outline within the "
                      "given tolerance. Curves become straight segments.")
        info.setWordWrap(True)
        info.setObjectName("Muted")
        lay.addWidget(info)
        form = QFormLayout()
        form.setSpacing(8)
        parent_units = getattr(parent, "units", None)
        self._units = UnitManager(parent_units.system if parent_units is not None else "metric")
        self.tolerance = QDoubleSpinBox()
        self._units.register(self.tolerance, 0.01, 100.0, 2, 0.05, float(initial))
        self.tolerance.selectAll()
        form.addRow("Tolerance", self.tolerance)
        lay.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Simplify")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def value(self):
        return self._units.mm(self.tolerance)


class UpdateWorker(QThread):
    """Check for, download and install an update without blocking the UI."""

    status = Signal(str)
    progress = Signal(int, int)
    up_to_date = Signal(object)
    installed = Signal(object)
    failed = Signal(str)

    def __init__(self, root=None, parent=None):
        super().__init__(parent)
        self.root = root

    def run(self):
        try:
            info = updater.check_for_update(self.root)
            if not info.available:
                self.up_to_date.emit(info)
                return
            label = info.short_latest
            if info.message:
                label += f" — {info.message}"
            self.status.emit(f"Downloading update {label}…")
            updated = updater.install_update(
                info, root=self.root,
                progress=lambda done, total: self.progress.emit(done, total))
            self.installed.emit(updated)
        except Exception as exc:  # noqa: BLE001 - report any failure to the UI
            self.failed.emit(str(exc))


class SendWorker(QThread):
    progress = Signal(int, int)
    succeeded = Signal(int)
    failed = Signal(str)

    def __init__(self, port, data, baud, flow, data_bits=8, parity="none",
                 stop_bits=1, parent=None):
        super().__init__(parent)
        self.port = port
        self.data = data
        self.baud = int(baud)
        self.flow = flow
        self.data_bits = int(data_bits)
        self.parity = parity
        self.stop_bits = float(stop_bits)

    def run(self):
        try:
            sent = serial_send.send_bytes(
                self.port, self.data, baud=self.baud, flow=self.flow,
                data_bits=self.data_bits, parity=self.parity,
                stop_bits=self.stop_bits,
                progress=lambda s, t: self.progress.emit(s, t))
            self.succeeded.emit(sent)
        except Exception as exc:  # noqa: BLE001 - report any failure to the UI
            self.failed.emit(str(exc))
