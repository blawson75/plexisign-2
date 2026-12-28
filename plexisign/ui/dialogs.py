"""Dialogs and the serial-send worker thread."""

from __future__ import annotations

import os

from PySide6.QtCore import QRectF, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QFormLayout, QHBoxLayout, QLabel, QSizePolicy, QSlider, QSpinBox,
                               QVBoxLayout, QWidget)

from .. import serial_send, trace, updater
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


class TracePreview(QWidget):
    """Shows the source bitmap dimmed with the traced contours overlaid."""

    def __init__(self, pixmap, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.pixmap = pixmap
        self.result = None
        self.error = ""

    def set_result(self, result, error=""):
        self.result = result
        self.error = error
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), QColor("#eef2f7"))
        margin = 18.0
        avail_w = max(10.0, self.width() - 2 * margin)
        avail_h = max(10.0, self.height() - 2 * margin)
        pm = self.pixmap
        res = self.result
        if res is not None and pm is not None and not pm.isNull():
            # Fit the *image* so traced contours line up with the artwork.
            iw, ih = pm.width(), pm.height()
            scale = min(avail_w / iw, avail_h / ih)
            dw, dh = iw * scale, ih * scale
            ox = (self.width() - dw) / 2.0
            oy = (self.height() - dh) / 2.0
            target = QRectF(ox, oy, dw, dh)
            p.setOpacity(0.55)
            p.drawPixmap(target, pm, QRectF(0, 0, iw, ih))
            p.setOpacity(1.0)
            p.setPen(QPen(QColor("#cbd5e1"), 1.0))
            p.setBrush(Qt.NoBrush)
            p.drawRect(target)
            min_x, min_y, span_x, span_y, gw, gh = res.ink_box
            sx = dw / max(1e-9, float(gw))
            sy = dh / max(1e-9, float(gh))

            def to_preview(x_mm, y_mm):
                gx = min_x + (x_mm / max(1e-9, res.width_mm)) * span_x
                gy = min_y + (y_mm / max(1e-9, res.height_mm)) * span_y
                return ox + (gx + 0.5) * sx, oy + (gy + 0.5) * sy

            path = QPainterPath()
            for sub in res.subpaths:
                nodes = sub.get("nodes", [])
                if not nodes:
                    continue
                x0, y0 = to_preview(nodes[0]["x"], nodes[0]["y"])
                path.moveTo(x0, y0)
                for nd in nodes[1:]:
                    path.lineTo(*to_preview(nd["x"], nd["y"]))
                if sub.get("closed"):
                    path.closeSubpath()
            path.setFillRule(Qt.OddEvenFill)
            p.setPen(QPen(QColor("#1d4ed8"), 1.5))
            p.setBrush(QColor(37, 99, 235, 70))
            p.drawPath(path)
        elif self.error:
            p.setPen(QColor("#b91c1c"))
            f = p.font()
            f.setPixelSize(12)
            p.setFont(f)
            p.drawText(self.rect().adjusted(24, 24, -24, -24),
                       Qt.AlignCenter | Qt.TextWordWrap, self.error)
        p.end()


class TraceDialog(QDialog):
    """Options and live preview for tracing a bitmap into vector outlines."""

    def __init__(self, parent=None, path="", initial_width=100.0):
        super().__init__(parent)
        self.setWindowTitle("Trace Image")
        self.setModal(True)
        self.resize(860, 580)
        self.path = path
        self.result = None
        self._error = ""

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(14)

        self.preview = TracePreview(QPixmap(path))
        root.addWidget(self.preview, 1)

        side = QVBoxLayout()
        side.setSpacing(8)
        title = QLabel("TRACE BITMAP")
        title.setObjectName("SectionTitle")
        side.addWidget(title)
        name = QLabel(os.path.basename(path))
        name.setObjectName("Muted")
        name.setWordWrap(True)
        side.addWidget(name)

        form = QFormLayout()
        form.setSpacing(8)
        self.threshold = QSpinBox()
        self.threshold.setRange(0, 255)
        self.threshold.setValue(128)
        self.threshold.setToolTip("Pixels darker than this level become filled shapes. "
                                  "Raise it to capture more detail, lower it to drop noise.")
        form.addRow("Threshold", self.threshold)
        self.invert = QCheckBox("Trace light areas")
        self.invert.setToolTip("Invert the selection: trace bright pixels instead of dark ones")
        form.addRow("", self.invert)
        self.smoothing = QSpinBox()
        self.smoothing.setRange(0, 3)
        self.smoothing.setValue(1)
        self.smoothing.setSuffix(" pass")
        self.smoothing.setToolTip("Smooths jagged edges before tracing. 0 keeps the raw pixels.")
        form.addRow("Smoothing", self.smoothing)
        parent_units = getattr(parent, "units", None)
        self._units = UnitManager(parent_units.system if parent_units is not None else "metric")
        self.simplify = QDoubleSpinBox()
        self._units.register(self.simplify, 0.0, 20.0, 2, 0.05, 0.25)
        self.simplify.setToolTip("Node reduction tolerance: larger values give fewer nodes and simpler cuts.")
        form.addRow("Simplify", self.simplify)
        self.width = QDoubleSpinBox()
        self._units.register(self.width, 1.0, 20000.0, 1, 5.0, float(initial_width))
        self.width.setToolTip("Width of the traced shape on the page (height follows the image proportions)")
        form.addRow("Width", self.width)
        side.addLayout(form)

        self.info = QLabel("Tracing…")
        self.info.setObjectName("Stat")
        self.info.setWordWrap(True)
        side.addWidget(self.info)
        side.addStretch(1)

        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok_btn = self.buttons.button(QDialogButtonBox.Ok)
        self.ok_btn.setText("Place on page")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        side.addWidget(self.buttons)

        holder = QWidget()
        holder.setFixedWidth(270)
        holder.setLayout(side)
        root.addWidget(holder)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(140)
        self._timer.timeout.connect(self._run)
        self.threshold.valueChanged.connect(self._schedule)
        self.invert.toggled.connect(self._schedule)
        self.smoothing.valueChanged.connect(self._schedule)
        self.simplify.valueChanged.connect(self._schedule)
        self.width.valueChanged.connect(self._schedule)
        self._run()

    def _schedule(self, *_):
        self._timer.start()

    def _run(self):
        try:
            res = trace.trace_image(
                self.path,
                threshold=int(self.threshold.value()),
                invert=bool(self.invert.isChecked()),
                blur=int(self.smoothing.value()),
                simplify_mm=self._units.mm(self.simplify),
                target_width_mm=self._units.mm(self.width),
            )
        except Exception as exc:  # noqa: BLE001 - shown to the user in the dialog
            self.result = None
            self._error = str(exc)
            self.info.setText(self._error)
            self.info.setStyleSheet("color: #b91c1c;")
            self.ok_btn.setEnabled(False)
            self.preview.set_result(None, self._error)
            return
        self.result = res
        self._error = ""
        self.info.setStyleSheet("")
        self.info.setText(
            f"{res.contours} contour{'s' if res.contours != 1 else ''} · {res.nodes} nodes\n"
            f"{self._units.label(res.width_mm, 1)} × {self._units.label(res.height_mm, 1)} on the page\n"
            f"Source {res.source_px[0]} × {res.source_px[1]} px (traced at {res.grid_px[0]} × {res.grid_px[1]})")
        self.ok_btn.setEnabled(True)
        self.preview.set_result(res, "")

    def accept(self):
        if self._timer.isActive():
            self._timer.stop()
            self._run()
        if self.result is not None:
            super().accept()

    def values(self):
        return self.result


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
