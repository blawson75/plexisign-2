"""FlexiSIGN-style cutter preview and production-manager controls."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QFont, QPainter, QPainterPath,
                           QPen, QPolygonF)
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QMessageBox, QProgressBar, QPushButton,
                               QScrollArea, QSizePolicy, QSpinBox, QVBoxLayout,
                               QWidget)

from .. import cutters, model, serial_send
from .dialogs import SendWorker
from .rulers import nice_step
from .theme import make_icon
from .units import UnitManager

MEDIA_PRESETS = [
    ("Custom / user defined", None),
    ("Design page", "page"),
    ("A4 portrait (210 × 297 mm)", (210.0, 297.0)),
    ("A3 portrait (297 × 420 mm)", (297.0, 420.0)),
    ("Letter portrait (215.9 × 279.4 mm)", (215.9, 279.4)),
    ("12 × 12 in sheet (304.8 × 304.8 mm)", (304.8, 304.8)),
    ("24 in × 10 ft roll (609.6 × 3048 mm)", (609.6, 3048.0)),
]


class CutterPreviewWidget(QWidget):
    """Paints the substrate, job paths and overflow warnings; drag to position."""

    jobMoved = Signal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(420, 360)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.preview_data = None
        self.units = None
        self._drag = None
        self.setToolTip("Drag the job to reposition it on the substrate")
        self.setCursor(Qt.OpenHandCursor)

    def set_preview(self, preview_data, units=None):
        self.preview_data = preview_data
        if units is not None:
            self.units = units
        self.update()

    def _layout(self):
        data = self.preview_data or {}
        media = data.get("media") or {}
        mw = max(float(media.get("w", 600.0) or 600.0), 1e-6)
        mh = max(float(media.get("h", 600.0) or 600.0), 1e-6)
        left = 46.0
        top = 34.0
        right = 24.0
        bottom = 64.0
        avail_w = max(10.0, self.width() - left - right)
        avail_h = max(10.0, self.height() - top - bottom)
        scale = min(avail_w / mw, avail_h / mh)
        ox = left + (avail_w - mw * scale) / 2.0
        oy = top + (avail_h - mh * scale) / 2.0
        return ox, oy, scale, mw, mh

    def to_screen(self, x_mm, y_mm):
        ox, oy, scale, _, _ = self._layout()
        return QPointF(ox + float(x_mm) * scale, oy + float(y_mm) * scale)

    def to_world(self, px, py):
        ox, oy, scale, _, _ = self._layout()
        return (float(px) - ox) / max(scale, 1e-9), (float(py) - oy) / max(scale, 1e-9)

    def margin_rects(self):
        """Return the left and right roller/track margin bands in widget coords."""
        data = self.preview_data or {}
        margins = data.get("margins") or {}
        ox, oy, scale, mw, mh = self._layout()
        left_mm = max(0.0, float(margins.get("left", 0.0) or 0.0))
        right_mm = max(0.0, float(margins.get("right", 0.0) or 0.0))
        left_mm = min(left_mm, mw)
        right_mm = min(right_mm, max(0.0, mw - left_mm))
        left_px = left_mm * scale
        right_px = right_mm * scale
        height = mh * scale
        left_rect = QRectF(ox, oy, left_px, height)
        right_rect = QRectF(ox + mw * scale - right_px, oy, right_px, height)
        return left_rect, right_rect

    def _feed_arrow_geometry(self):
        """Return the upward feed-direction shaft and arrowhead in widget coords."""
        ox, oy, scale, _, mh = self._layout()
        x = ox + 10.0
        tip_y = oy + mh * scale + 27.0
        tail_y = oy + mh * scale + 52.0
        shaft = (QPointF(x, tail_y), QPointF(x, tip_y))
        head = QPolygonF([QPointF(x, tip_y), QPointF(x - 4.5, tip_y + 8.0),
                          QPointF(x + 4.5, tip_y + 8.0)])
        return shaft, head

    def _bbox_at(self, event):
        data = self.preview_data or {}
        bbox = (data.get("job") or {}).get("all_bbox")
        if not bbox:
            return None
        wx, wy = self.to_world(event.position().x(), event.position().y())
        eps = 2.0 / max(self._layout()[2], 1e-9)
        if (bbox[0] - eps <= wx <= bbox[2] + eps
                and bbox[1] - eps <= wy <= bbox[3] + eps):
            return bbox
        return None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._bbox_at(event) is not None:
            data = self.preview_data or {}
            job = data.get("job") or {}
            wx, wy = self.to_world(event.position().x(), event.position().y())
            self._drag = {
                "start": (wx, wy),
                "x": float(job.get("x", 0.0)),
                "y": float(job.get("y", 0.0)),
            }
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag is not None:
            wx, wy = self.to_world(event.position().x(), event.position().y())
            dx = wx - self._drag["start"][0]
            dy = wy - self._drag["start"][1]
            self.jobMoved.emit(self._drag["x"] + dx, self._drag["y"] + dy)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._drag is not None and event.button() == Qt.LeftButton:
            self._drag = None
            self.setCursor(Qt.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.fillRect(self.rect(), QColor("#eef2f7"))
        ox, oy, scale, mw, mh = self._layout()
        media_rect = QRectF(ox, oy, mw * scale, mh * scale)

        # Substrate shadow and sheet.
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(15, 23, 42, 24))
        p.drawRect(media_rect.translated(4.0, 4.0))
        p.setBrush(QColor("#ffffff"))
        p.setPen(QPen(QColor("#94a3b8"), 1.4))
        p.drawRect(media_rect)

        # Substrate grid.
        grid_step = nice_step(48.0 / max(scale, 1e-9))
        if grid_step > 0 and math.isfinite(grid_step):
            p.save()
            p.setClipRect(media_rect.adjusted(1, 1, -1, -1))
            p.setPen(QPen(QColor(203, 213, 225, 150), 1.0))
            x = 0.0
            guard = 0
            while x <= mw + 1e-6 and guard < 2000:
                sx = ox + x * scale
                p.drawLine(QPointF(sx, oy), QPointF(sx, oy + mh * scale))
                x += grid_step
                guard += 1
            y = 0.0
            guard = 0
            while y <= mh + 1e-6 and guard < 2000:
                sy = oy + y * scale
                p.drawLine(QPointF(ox, sy), QPointF(ox + mw * scale, sy))
                y += grid_step
                guard += 1
            p.restore()

            # Shade the non-cuttable roller/track margins on both edges.
            left_rect, right_rect = self.margin_rects()
            if not left_rect.isEmpty() or not right_rect.isEmpty():
                p.save()
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(100, 116, 139, 46))
                for rect in (left_rect, right_rect):
                    if not rect.isEmpty():
                        p.drawRect(rect)
                p.setBrush(QBrush(QColor(100, 116, 139, 90), Qt.BDiagPattern))
                for rect in (left_rect, right_rect):
                    if not rect.isEmpty():
                        p.drawRect(rect)
                p.setPen(QPen(QColor("#64748b"), 1.0, Qt.DashLine))
                if not left_rect.isEmpty():
                    p.drawLine(QPointF(left_rect.right(), oy),
                               QPointF(left_rect.right(), oy + mh * scale))
                if not right_rect.isEmpty():
                    p.drawLine(QPointF(right_rect.left(), oy),
                               QPointF(right_rect.left(), oy + mh * scale))
                p.restore()

        data = self.preview_data
        contours = []
        if data:
            contours = (data.get("toolpath") or {}).get("contours") or []

        if contours:
            p.save()
            p.setClipRect(media_rect.adjusted(-1, -1, 1, 1))
            for contour in contours:
                pts = contour.get("points") or []
                if len(pts) < 2:
                    continue
                path = QPainterPath()
                path.moveTo(ox + pts[0][0] * scale, oy + pts[0][1] * scale)
                for x, y in pts[1:]:
                    path.lineTo(ox + x * scale, oy + y * scale)
                closed = bool(contour.get("closed"))
                if closed:
                    path.closeSubpath()
                colour = QColor(contour.get("color") or "#2563eb")
                if not colour.isValid():
                    colour = QColor("#2563eb")
                if closed:
                    fill = QColor(colour)
                    fill.setAlpha(36)
                    p.setBrush(fill)
                else:
                    p.setBrush(Qt.NoBrush)
                pen = QPen(colour, 1.6)
                pen.setCosmetic(True)
                p.setPen(pen)
                p.drawPath(path)
            p.restore()

            job = (data or {}).get("job") or {}
            all_bbox = job.get("all_bbox")
            if all_bbox:
                jr = QRectF(ox + all_bbox[0] * scale, oy + all_bbox[1] * scale,
                            (all_bbox[2] - all_bbox[0]) * scale,
                            (all_bbox[3] - all_bbox[1]) * scale)
                pen = QPen(QColor("#1d4ed8"), 1.2, Qt.DashLine)
                pen.setCosmetic(True)
                p.setBrush(Qt.NoBrush)
                p.setPen(pen)
                p.drawRect(jr)
        else:
            p.setPen(QColor("#64748b"))
            f = QFont("DejaVu Sans")
            f.setPixelSize(12)
            p.setFont(f)
            p.drawText(media_rect.adjusted(12, 12, -12, -12),
                       Qt.AlignCenter | Qt.TextWordWrap,
                       "No visible shapes to cut")

        # Overflow warning / border.
        if data and not data.get("fits", True):
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#dc2626"), 2.0))
            p.drawRect(media_rect)
            f = QFont("DejaVu Sans")
            f.setPixelSize(11)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("#b91c1c"))
            warning = "Job extends beyond the substrate"
            if data.get("in_margin") and not data.get("outside_media"):
                warning = "Job enters the roller / track margin"
            p.drawText(QRectF(ox, oy + 4.0, mw * scale, 20.0),
                       Qt.AlignCenter, warning)

        # Substrate dimensions and feed direction.
        units = self.units
        if units is not None:
            media_label = f"{units.label(mw, 1)} × {units.label(mh, 1)}"
        else:
            media_label = f"{mw:.1f} × {mh:.1f} mm"
        f = QFont("DejaVu Sans")
        f.setPixelSize(10)
        p.setFont(f)
        p.setPen(QColor("#475569"))
        margins = (data or {}).get("margins") or {}
        margin_left = max(0.0, float(margins.get("left", 0.0) or 0.0))
        margin_right = max(0.0, float(margins.get("right", 0.0) or 0.0))
        if margin_left > 1e-9 or margin_right > 1e-9:
            if units is not None:
                margin_label = (f" · track margins L {units.label(margin_left, 1)}"
                                f" / R {units.label(margin_right, 1)}")
            else:
                margin_label = (f" · track margins L {margin_left:.1f}"
                                f" / R {margin_right:.1f} mm")
        else:
            margin_label = ""
        p.drawText(QRectF(ox, oy + mh * scale + 6.0, mw * scale, 16.0),
                   Qt.AlignHCenter | Qt.AlignTop,
                   f"Substrate {media_label}{margin_label}")

        # Upward feed-direction arrow below the bottom-left of the substrate.
        shaft, head = self._feed_arrow_geometry()
        p.setPen(QPen(QColor("#64748b"), 1.2))
        p.drawLine(shaft[0], shaft[1])
        p.setBrush(QColor("#64748b"))
        p.setPen(Qt.NoPen)
        p.drawPolygon(head)
        p.setPen(QColor("#64748b"))
        p.drawText(QRectF(shaft[1].x() + 10.0, shaft[1].y(), 140.0, 26.0),
                   Qt.AlignLeft | Qt.AlignVCenter, "Feed direction")

        p.end()


class CutterPreviewDialog(QDialog):
    """Production-manager style cutter preview and substrate layout dialog."""

    def __init__(self, parent=None, doc=None, settings=None):
        super().__init__(parent)
        self.setWindowTitle("Cutter Preview / Production Manager")
        self.setModal(True)
        self.resize(1120, 720)
        self.setMinimumSize(860, 560)

        if doc is None and parent is not None:
            doc = getattr(parent, "doc", None)
        self.doc = doc or model.new_document()
        page = self.doc.get("page") or {"w": 600.0, "h": 600.0}
        self.page = {"w": float(page.get("w", 600.0)), "h": float(page.get("h", 600.0))}
        self.shapes = list(self.doc.get("shapes") or [])
        base = dict(self.doc.get("settings") or {})
        if settings:
            base.update(settings)
        self._base_settings = {**cutters.DEFAULT_SETTINGS, **base}

        parent_units = getattr(parent, "units", None)
        self._units = UnitManager(parent_units.system if parent_units is not None else "metric")

        # Default job placement comes from the artwork bounding box.  With no
        # rotation/mirror/scale this is identical to the existing page layout.
        raw_tp = cutters.build_toolpath(self.shapes, self.page, self._base_settings)
        raw_bbox = cutters._contours_bbox(raw_tp.get("contours", []))
        base_media_w = self._base_settings.get("media_w")
        base_media_h = self._base_settings.get("media_h")
        media_w = self.page["w"] if base_media_w is None or float(base_media_w) <= 0 else float(base_media_w)
        media_h = self.page["h"] if base_media_h is None or float(base_media_h) <= 0 else float(base_media_h)
        profile = cutters.get_profile(self._base_settings.get("profile", "hpgl"))
        self._profile_margins = cutters.profile_margins(profile)
        margin_left, margin_right = cutters.side_margins(self._base_settings)
        base_job_x = self._base_settings.get("job_x")
        base_job_y = self._base_settings.get("job_y")
        job_x = (raw_bbox[0] if raw_bbox else 0.0) if base_job_x is None else float(base_job_x)
        job_y = (raw_bbox[1] if raw_bbox else 0.0) if base_job_y is None else float(base_job_y)
        self._raw_bbox = raw_bbox
        self._rotate = cutters._normalize_rotation(self._base_settings.get("job_rotate", 0))
        self._updating = True
        self.preview_data = None
        self.result = None
        self.send_worker = None
        self._send_silent = False
        self._sending_port = ""

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(14)

        left = QVBoxLayout()
        left.setSpacing(8)
        title_row = QHBoxLayout()
        title = QLabel("CUTTER PREVIEW")
        title.setObjectName("SectionTitle")
        title_row.addWidget(title)
        title_row.addStretch(1)
        self.rotation_label = QLabel("Rotation 0°")
        self.rotation_label.setObjectName("Muted")
        title_row.addWidget(self.rotation_label)
        left.addLayout(title_row)
        self.preview_widget = CutterPreviewWidget()
        left.addWidget(self.preview_widget, 1)
        hint = QLabel("Drag the job in the preview to move it on the substrate. "
                      "The ruler grid and labels follow the selected units.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        left.addWidget(hint)
        root.addLayout(left, 1)

        side_scroll = QScrollArea()
        side_scroll.setWidgetResizable(True)
        side_scroll.setFixedWidth(340)
        side_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side_inner = QWidget()
        side = QVBoxLayout(side_inner)
        side.setContentsMargins(0, 0, 6, 0)
        side.setSpacing(10)

        # ---- substrate / media -----------------------------------------
        media_card, mlay = self._section("SUBSTRATE / MEDIA")
        self.media_preset = QComboBox()
        for label, value in MEDIA_PRESETS:
            self.media_preset.addItem(label, value)
        self.media_preset.currentIndexChanged.connect(self._on_media_preset)
        mlay.addWidget(self.media_preset)
        mgrid = QGridLayout()
        mgrid.setHorizontalSpacing(6)
        mgrid.setVerticalSpacing(6)
        mw_lbl = QLabel("Media width"); mw_lbl.setObjectName("Muted")
        mh_lbl = QLabel("Media height"); mh_lbl.setObjectName("Muted")
        profile_margin_label = (
            f"{self._profile_margins[0]:g} / {self._profile_margins[1]:g} mm")
        self.media_w_spin = QDoubleSpinBox()
        self.media_h_spin = QDoubleSpinBox()
        self._units.register(self.media_w_spin, 1.0, 100000.0, 1, 10.0, media_w)
        self._units.register(self.media_h_spin, 1.0, 100000.0, 1, 10.0, media_h)
        mlgrid_lbl = QLabel("Left margin"); mlgrid_lbl.setObjectName("Muted")
        mrgrid_lbl = QLabel("Right margin"); mrgrid_lbl.setObjectName("Muted")
        self.margin_left_spin = QDoubleSpinBox()
        self.margin_right_spin = QDoubleSpinBox()
        self._units.register(self.margin_left_spin, 0.0, 100000.0, 1, 1.0, margin_left)
        self._units.register(self.margin_right_spin, 0.0, 100000.0, 1, 1.0, margin_right)
        self.margin_left_spin.setToolTip(
            "Non-cuttable roller/track margin at the left edge of the substrate")
        self.margin_right_spin.setToolTip(
            "Non-cuttable roller/track margin at the right edge of the substrate")
        mgrid.addWidget(mw_lbl, 0, 0)
        mgrid.addWidget(self.media_w_spin, 0, 1)
        mgrid.addWidget(mh_lbl, 1, 0)
        mgrid.addWidget(self.media_h_spin, 1, 1)
        mgrid.addWidget(mlgrid_lbl, 2, 0)
        mgrid.addWidget(self.margin_left_spin, 2, 1)
        mgrid.addWidget(mrgrid_lbl, 3, 0)
        mgrid.addWidget(self.margin_right_spin, 3, 1)
        mgrid.setColumnStretch(1, 1)
        mlay.addLayout(mgrid)
        self.margin_default_btn = QPushButton("Use cutter margins")
        self.margin_default_btn.setToolTip(
            f"Reset roller/track margins to the {profile['name']} defaults "
            f"({profile_margin_label})")
        self.margin_default_btn.setCursor(Qt.PointingHandCursor)
        self.margin_default_btn.clicked.connect(lambda checked=False: self.reset_margins())
        mlay.addWidget(self.margin_default_btn)
        self.poll_btn = QPushButton("Poll Size from Cutter")
        self.poll_btn.setToolTip("Query the cutter over the configured USB / serial port (HP-GL OH;)")
        self.poll_btn.setCursor(Qt.PointingHandCursor)
        self.poll_btn.clicked.connect(lambda checked=False: self.poll_size())
        mlay.addWidget(self.poll_btn)
        self.poll_status = QLabel("Media size is user defined unless polled.")
        self.poll_status.setObjectName("Muted")
        self.poll_status.setWordWrap(True)
        mlay.addWidget(self.poll_status)
        side.addWidget(media_card)

        # ---- transforms -------------------------------------------------
        xform_card, xlay = self._section("ROTATE / MIRROR / SCALE")
        rrow = QHBoxLayout()
        rrow.setSpacing(6)
        self.rotate_ccw_btn = QPushButton(" 90° CCW")
        self.rotate_ccw_btn.setIcon(make_icon("rot-ccw", size=16))
        self.rotate_ccw_btn.setToolTip("Rotate the job 90° counter-clockwise")
        self.rotate_ccw_btn.clicked.connect(lambda: self.rotate_by(-90))
        self.rotate_cw_btn = QPushButton(" 90° CW")
        self.rotate_cw_btn.setIcon(make_icon("rot-cw", size=16))
        self.rotate_cw_btn.setToolTip("Rotate the job 90° clockwise")
        self.rotate_cw_btn.clicked.connect(lambda: self.rotate_by(90))
        rrow.addWidget(self.rotate_ccw_btn)
        rrow.addWidget(self.rotate_cw_btn)
        xlay.addLayout(rrow)
        self.mirror_h_chk = QCheckBox("Mirror horizontally")
        self.mirror_h_chk.setToolTip("Flip the job left-to-right (mirror image)")
        self.mirror_v_chk = QCheckBox("Mirror vertically")
        self.mirror_v_chk.setToolTip("Flip the job top-to-bottom")
        xlay.addWidget(self.mirror_h_chk)
        xlay.addWidget(self.mirror_v_chk)
        srow = QGridLayout()
        srow.setHorizontalSpacing(6)
        srow.setVerticalSpacing(6)
        slbl = QLabel("Scale"); slbl.setObjectName("Muted")
        self.scale_spin = QDoubleSpinBox()
        self.scale_spin.setRange(1.0, 10000.0)
        self.scale_spin.setDecimals(1)
        self.scale_spin.setSingleStep(5.0)
        self.scale_spin.setSuffix(" %")
        self.scale_spin.setValue(float(self._base_settings.get("job_scale", 1.0)) * 100.0)
        self.scale_spin.setKeyboardTracking(False)
        self.fit_btn = QPushButton("Fit to media")
        self.fit_btn.setToolTip("Scale proportionally to fit the substrate and centre the job")
        self.fit_btn.clicked.connect(self.fit_to_media)
        self.reset_scale_btn = QPushButton("100%")
        self.reset_scale_btn.setToolTip("Reset scale to 100%")
        self.reset_scale_btn.clicked.connect(lambda: self.scale_spin.setValue(100.0))
        srow.addWidget(slbl, 0, 0)
        srow.addWidget(self.scale_spin, 0, 1)
        srow.addWidget(self.fit_btn, 0, 2)
        srow.addWidget(self.reset_scale_btn, 0, 3)
        srow.setColumnStretch(1, 1)
        xlay.addLayout(srow)
        jgrid = QGridLayout()
        jgrid.setHorizontalSpacing(6)
        jgrid.setVerticalSpacing(6)
        jw_lbl = QLabel("Job width"); jw_lbl.setObjectName("Muted")
        jh_lbl = QLabel("Job height"); jh_lbl.setObjectName("Muted")
        self.job_w_spin = QDoubleSpinBox()
        self.job_h_spin = QDoubleSpinBox()
        self._units.register(self.job_w_spin, 0.0, 100000.0, 1, 1.0, 100.0)
        self._units.register(self.job_h_spin, 0.0, 100000.0, 1, 1.0, 50.0)
        self.job_w_spin.setToolTip("Output width; changing it scales the job proportionally")
        self.job_h_spin.setToolTip("Output height; changing it scales the job proportionally")
        jgrid.addWidget(jw_lbl, 0, 0)
        jgrid.addWidget(self.job_w_spin, 0, 1)
        jgrid.addWidget(jh_lbl, 1, 0)
        jgrid.addWidget(self.job_h_spin, 1, 1)
        jgrid.setColumnStretch(1, 1)
        xlay.addLayout(jgrid)
        self.job_size_label = QLabel("Job: —")
        self.job_size_label.setObjectName("Stat")
        xlay.addWidget(self.job_size_label)
        side.addWidget(xform_card)

        # ---- position ---------------------------------------------------
        pos_card, play = self._section("POSITION ON SUBSTRATE")
        pgrid = QGridLayout()
        pgrid.setHorizontalSpacing(6)
        pgrid.setVerticalSpacing(6)
        xlbl = QLabel("X offset"); xlbl.setObjectName("Muted")
        ylbl = QLabel("Y offset"); ylbl.setObjectName("Muted")
        self.job_x_spin = QDoubleSpinBox()
        self.job_y_spin = QDoubleSpinBox()
        self._units.register(self.job_x_spin, -50000.0, 100000.0, 1, 1.0, job_x)
        self._units.register(self.job_y_spin, -50000.0, 100000.0, 1, 1.0, job_y)
        pgrid.addWidget(xlbl, 0, 0)
        pgrid.addWidget(self.job_x_spin, 0, 1)
        pgrid.addWidget(ylbl, 1, 0)
        pgrid.addWidget(self.job_y_spin, 1, 1)
        pgrid.setColumnStretch(1, 1)
        play.addLayout(pgrid)
        align_grid = QGridLayout()
        align_grid.setHorizontalSpacing(4)
        align_grid.setVerticalSpacing(4)
        self.pos_buttons = {}
        for mode, text, row, col in (
            ("tl", "↖", 0, 0), ("tc", "↑", 0, 1), ("tr", "↗", 0, 2),
            ("cl", "←", 1, 0), ("c", "●", 1, 1), ("cr", "→", 1, 2),
            ("bl", "↙", 2, 0), ("bc", "↓", 2, 1), ("br", "↘", 2, 2),
        ):
            b = QPushButton(text)
            b.setObjectName("Tiny")
            b.setToolTip({
                "tl": "Place at top-left of substrate",
                "tc": "Centre on leading edge",
                "tr": "Place at top-right of substrate",
                "cl": "Centre vertically on left edge",
                "c": "Centre on substrate",
                "cr": "Centre vertically on right edge",
                "bl": "Place at bottom-left of substrate",
                "bc": "Centre on trailing edge",
                "br": "Place at bottom-right of substrate",
            }[mode])
            b.clicked.connect(lambda checked=False, m=mode: self.position_job(m))
            align_grid.addWidget(b, row, col)
            self.pos_buttons[mode] = b
        play.addLayout(align_grid)
        self.center_btn = self.pos_buttons["c"]
        prow = QHBoxLayout()
        prow.setSpacing(6)
        self.reset_pos_btn = QPushButton("Design position")
        self.reset_pos_btn.setToolTip("Return the job to its original position on the design page")
        self.reset_pos_btn.clicked.connect(self.reset_position)
        self.center_media_btn = QPushButton("Centre on media")
        self.center_media_btn.setToolTip(
            "Centre the entire job (including copies) in the usable cutting area")
        self.center_media_btn.clicked.connect(lambda: self.position_job("c"))
        prow.addWidget(self.reset_pos_btn)
        prow.addWidget(self.center_media_btn)
        play.addLayout(prow)
        self.show_me_btn = QPushButton("Show Me (outline job)")
        self.show_me_btn.setToolTip("Move the cutter head around the job bounding box with the blade up")
        self.show_me_btn.setCursor(Qt.PointingHandCursor)
        self.show_me_btn.clicked.connect(lambda checked=False: self.show_me())
        play.addWidget(self.show_me_btn)
        self.action_status = QLabel("")
        self.action_status.setObjectName("Muted")
        self.action_status.setWordWrap(True)
        play.addWidget(self.action_status)
        side.addWidget(pos_card)

        # ---- copies -----------------------------------------------------
        copies_card, clay = self._section("COPIES")
        cgrid = QGridLayout()
        cgrid.setHorizontalSpacing(6)
        cgrid.setVerticalSpacing(6)
        clbl = QLabel("Copies"); clbl.setObjectName("Muted")
        self.copies_spin = QSpinBox()
        self.copies_spin.setRange(1, 999)
        self.copies_spin.setValue(max(1, int(self._base_settings.get("copies", 1) or 1)))
        sx_lbl = QLabel("X spacing"); sx_lbl.setObjectName("Muted")
        sy_lbl = QLabel("Y spacing"); sy_lbl.setObjectName("Muted")
        self.spacing_x_spin = QDoubleSpinBox()
        self.spacing_y_spin = QDoubleSpinBox()
        self._units.register(self.spacing_x_spin, 0.0, 100000.0, 1, 1.0,
                             float(self._base_settings.get("copy_spacing_x", 0.0) or 0.0))
        self._units.register(self.spacing_y_spin, 0.0, 100000.0, 1, 1.0,
                             float(self._base_settings.get("copy_spacing_y", 0.0) or 0.0))
        cgrid.addWidget(clbl, 0, 0)
        cgrid.addWidget(self.copies_spin, 0, 1)
        cgrid.addWidget(sx_lbl, 1, 0)
        cgrid.addWidget(self.spacing_x_spin, 1, 1)
        cgrid.addWidget(sy_lbl, 2, 0)
        cgrid.addWidget(self.spacing_y_spin, 2, 1)
        cgrid.setColumnStretch(1, 1)
        clay.addLayout(cgrid)
        side.addWidget(copies_card)

        # ---- tiling / panels -------------------------------------------
        tile_card, tlay = self._section("TILING / PANELS")
        bs = self._base_settings
        self.tile_chk = QCheckBox("Split into panels")
        self.tile_chk.setToolTip(
            "Cut a job that is wider (or longer) than the media as overlapping panels")
        self.tile_chk.setChecked(bool(bs.get("tile_enabled", False)))
        tlay.addWidget(self.tile_chk)
        tgrid = QGridLayout()
        tgrid.setHorizontalSpacing(6)
        tgrid.setVerticalSpacing(6)
        self.tile_w_spin = QDoubleSpinBox()
        self._units.register(self.tile_w_spin, 0.0, 100000.0, 1, 10.0,
                             float(bs.get("tile_w", 0.0) or 0.0))
        self.tile_w_spin.setSpecialValueText("Usable media width")
        self.tile_w_spin.setToolTip("Largest panel width (0 = the usable media width)")
        self.tile_h_spin = QDoubleSpinBox()
        self._units.register(self.tile_h_spin, 0.0, 100000.0, 1, 10.0,
                             float(bs.get("tile_h", 0.0) or 0.0))
        self.tile_h_spin.setSpecialValueText("No limit")
        self.tile_h_spin.setToolTip("Largest panel length along the roll (0 = no limit)")
        self.tile_overlap_spin = QDoubleSpinBox()
        self._units.register(self.tile_overlap_spin, 0.0, 1000.0, 1, 1.0,
                             float(bs.get("tile_overlap", 10.0) or 0.0))
        self.tile_overlap_spin.setToolTip("How much neighbouring panels overlap")
        self.tile_gap_spin = QDoubleSpinBox()
        self._units.register(self.tile_gap_spin, 0.0, 10000.0, 1, 5.0,
                             float(bs.get("tile_gap", 20.0) or 0.0))
        self.tile_gap_spin.setToolTip("Space between panels stacked down the roll")
        for r, (text, w) in enumerate((("Panel width", self.tile_w_spin),
                                       ("Panel length", self.tile_h_spin),
                                       ("Overlap", self.tile_overlap_spin),
                                       ("Gap", self.tile_gap_spin))):
            lbl = QLabel(text); lbl.setObjectName("Muted")
            tgrid.addWidget(lbl, r, 0)
            tgrid.addWidget(w, r, 1)
        tgrid.setColumnStretch(1, 1)
        tlay.addLayout(tgrid)
        self.tile_border_chk = QCheckBox("Cut panel edges")
        self.tile_border_chk.setToolTip(
            "Cut around each panel so it can be lifted off the roll on its own")
        self.tile_border_chk.setChecked(bool(bs.get("tile_border", True)))
        tlay.addWidget(self.tile_border_chk)
        self.tile_mode_combo = QComboBox()
        self.tile_mode_combo.addItem("All panels, stacked down the roll", "stack")
        self.tile_mode_combo.addItem("One panel at a time", "single")
        self.tile_mode_combo.setCurrentIndex(
            max(0, self.tile_mode_combo.findData(bs.get("tile_mode", "stack"))))
        tlay.addWidget(self.tile_mode_combo)
        prow2 = QHBoxLayout()
        plbl2 = QLabel("Panel"); plbl2.setObjectName("Muted")
        self.tile_index_spin = QSpinBox()
        self.tile_index_spin.setRange(1, 999)
        self.tile_index_spin.setValue(max(1, int(bs.get("tile_index", 1) or 1)))
        self.tile_index_spin.setToolTip("Which panel to cut in One panel at a time mode")
        prow2.addWidget(plbl2)
        prow2.addWidget(self.tile_index_spin, 1)
        tlay.addLayout(prow2)
        self.tile_info = QLabel("")
        self.tile_info.setObjectName("Muted")
        self.tile_info.setWordWrap(True)
        tlay.addWidget(self.tile_info)
        side.addWidget(tile_card)

        # ---- live info --------------------------------------------------
        self.info_label = QLabel("")
        self.info_label.setObjectName("Stat")
        self.info_label.setWordWrap(True)
        side.addWidget(self.info_label)
        side.addStretch(1)
        side_scroll.setWidget(side_inner)
        right_panel = QVBoxLayout()
        right_panel.setSpacing(8)
        right_panel.addWidget(side_scroll, 1)
        self.send_btn = QPushButton("Send to Cutter")
        self.send_btn.setObjectName("Accent")
        self.send_btn.setIcon(make_icon("send", color="#ffffff"))
        self.send_btn.setToolTip(
            "Send the current preview job (including rotation, scale, position "
            "and copies) to the cutter over the USB / serial port")
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setMinimumHeight(30)
        self.send_btn.clicked.connect(lambda checked=False: self.send_to_cutter())
        right_panel.addWidget(self.send_btn)
        self.send_progress = QProgressBar()
        self.send_progress.setVisible(False)
        right_panel.addWidget(self.send_progress)
        self.send_status = QLabel(
            "Uses the USB / serial port and framing from Cut / Output.")
        self.send_status.setObjectName("Muted")
        self.send_status.setWordWrap(True)
        right_panel.addWidget(self.send_status)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok_btn = self.buttons.button(QDialogButtonBox.Ok)
        self.ok_btn.setText("Use settings")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        right_panel.addWidget(self.buttons)
        root.addLayout(right_panel)

        # Signals (connect after initial values so startup does not flicker).
        self.media_w_spin.valueChanged.connect(self._on_media_edited)
        self.media_h_spin.valueChanged.connect(self._on_media_edited)
        self.margin_left_spin.valueChanged.connect(self._refresh_preview)
        self.margin_right_spin.valueChanged.connect(self._refresh_preview)
        self.job_x_spin.valueChanged.connect(self._on_job_spin_edited)
        self.job_y_spin.valueChanged.connect(self._on_job_spin_edited)
        self.spacing_x_spin.valueChanged.connect(self._refresh_preview)
        self.spacing_y_spin.valueChanged.connect(self._refresh_preview)
        self.scale_spin.valueChanged.connect(self._refresh_preview)
        self.job_w_spin.valueChanged.connect(lambda *_: self._on_job_dimension_edited("w"))
        self.job_h_spin.valueChanged.connect(lambda *_: self._on_job_dimension_edited("h"))
        self.mirror_h_chk.toggled.connect(self._refresh_preview)
        self.mirror_v_chk.toggled.connect(self._refresh_preview)
        self.copies_spin.valueChanged.connect(self._refresh_preview)
        for w in (self.tile_w_spin, self.tile_h_spin, self.tile_overlap_spin,
                  self.tile_gap_spin, self.tile_index_spin):
            w.valueChanged.connect(self._refresh_preview)
        self.tile_chk.toggled.connect(self._refresh_preview)
        self.tile_border_chk.toggled.connect(self._refresh_preview)
        self.tile_mode_combo.currentIndexChanged.connect(self._refresh_preview)
        self.preview_widget.jobMoved.connect(self._on_preview_dragged)

        self._updating = False
        self._refresh_preview()

    @staticmethod
    def _section(title):
        frame = QFrame()
        frame.setObjectName("Card")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)
        lbl = QLabel(title)
        lbl.setObjectName("SectionTitle")
        lay.addWidget(lbl)
        return frame, lay

    # ------------------------------------------------------------------
    # values / preview
    # ------------------------------------------------------------------
    def values(self):
        """Return the production settings represented by the dialog."""
        return {
            "media_w": self._units.mm(self.media_w_spin),
            "media_h": self._units.mm(self.media_h_spin),
            "media_margin_left": self._units.mm(self.margin_left_spin),
            "media_margin_right": self._units.mm(self.margin_right_spin),
            "job_x": self._units.mm(self.job_x_spin),
            "job_y": self._units.mm(self.job_y_spin),
            "job_rotate": int(self._rotate),
            "job_mirror_h": bool(self.mirror_h_chk.isChecked()),
            "job_mirror_v": bool(self.mirror_v_chk.isChecked()),
            "job_scale": float(self.scale_spin.value()) / 100.0,
            "copies": int(self.copies_spin.value()),
            "copy_spacing_x": self._units.mm(self.spacing_x_spin),
            "copy_spacing_y": self._units.mm(self.spacing_y_spin),
            "tile_enabled": bool(self.tile_chk.isChecked()),
            "tile_w": self._units.mm(self.tile_w_spin),
            "tile_h": self._units.mm(self.tile_h_spin),
            "tile_overlap": self._units.mm(self.tile_overlap_spin),
            "tile_gap": self._units.mm(self.tile_gap_spin),
            "tile_border": bool(self.tile_border_chk.isChecked()),
            "tile_mode": self.tile_mode_combo.currentData() or "stack",
            "tile_index": int(self.tile_index_spin.value()),
        }

    def preview(self):
        return self.preview_data

    def _refresh_preview(self, *_):
        if self._updating:
            return
        settings = {**self._base_settings, **self.values()}
        try:
            data = cutters.build_preview(self.shapes, self.page, settings)
        except Exception as exc:  # noqa: BLE001 - shown in the dialog
            self.preview_data = None
            self.result = None
            self.preview_widget.set_preview(None, self._units)
            self.info_label.setStyleSheet("color: #b91c1c;")
            self.info_label.setText(f"Preview error: {exc}")
            self.ok_btn.setEnabled(False)
            return
        self.ok_btn.setEnabled(True)
        self.info_label.setStyleSheet("")
        self.preview_data = data
        self.result = data
        self.preview_widget.set_preview(data, self._units)
        self._update_labels(data)

    def _update_labels(self, data):
        units = self._units
        job = data.get("job") or {}
        media = data.get("media") or {}
        stats = data.get("stats") or {}
        self.rotation_label.setText(f"Rotation {int(self._rotate)}°")
        self.job_size_label.setText(
            f"Job: {units.label(job.get('w', 0.0), 1)} × {units.label(job.get('h', 0.0), 1)}"
            f"  ·  {job.get('copies', 1)} cop{'y' if job.get('copies', 1) == 1 else 'ies'}")
        self._units.set_mm(self.job_w_spin, float(job.get("w", 0.0)))
        self._units.set_mm(self.job_h_spin, float(job.get("h", 0.0)))
        fits = bool(data.get("fits", True))
        margins = data.get("margins") or {}
        usable = data.get("usable") or {}
        lines = [
            f"Substrate: {units.label(media.get('w', 0.0), 1)} × {units.label(media.get('h', 0.0), 1)}",
            f"Track margins: L {units.label(margins.get('left', 0.0), 1)}"
            f"  ·  R {units.label(margins.get('right', 0.0), 1)}"
            f"  ·  Usable width {units.label(usable.get('w', 0.0), 1)}",
            f"Contours: {stats.get('contours', 0)}  ·  Cut: {units.label(stats.get('cut_length_mm', 0.0), 1)}",
        ]
        if not fits:
            if data.get("in_margin") and not data.get("outside_media"):
                lines.append("Warning: the job or copies enter the roller/track margin.")
            else:
                lines.append("Warning: the job or copies extend beyond the substrate.")
        self._update_tile_controls(data)
        self.info_label.setText("\n".join(lines))
        if not fits:
            self.info_label.setStyleSheet("color: #b91c1c;")
        else:
            self.info_label.setStyleSheet("")

    def _update_tile_controls(self, data):
        on = self.tile_chk.isChecked()
        single = self.tile_mode_combo.currentData() == "single"
        for w in (self.tile_w_spin, self.tile_h_spin, self.tile_overlap_spin,
                  self.tile_border_chk, self.tile_mode_combo):
            w.setEnabled(on)
        self.tile_gap_spin.setEnabled(on and not single)
        self.tile_index_spin.setEnabled(on and single)
        tiles = (data.get("toolpath") or {}).get("tiles") or []
        if not on:
            self.tile_info.setText("Off — the job is cut in one piece.")
            return
        rows = max((t["row"] for t in tiles), default=1)
        cols = max((t["col"] for t in tiles), default=1)
        self.tile_index_spin.blockSignals(True)
        self.tile_index_spin.setMaximum(max(1, len(tiles)))
        self.tile_index_spin.blockSignals(False)
        text = f"{len(tiles)} panel{'s' if len(tiles) != 1 else ''} ({cols} across × {rows} along)"
        if single and tiles:
            t = tiles[min(len(tiles), self.tile_index_spin.value()) - 1]
            text += (f" · cutting panel {t['index']} (column {t['col']}, row {t['row']}), "
                     f"{self._units.label(t['w'], 1)} × {self._units.label(t['h'], 1)}")
        self.tile_info.setText(text)

    # ------------------------------------------------------------------
    # media / presets
    # ------------------------------------------------------------------
    def _on_media_preset(self, idx):
        if self._updating:
            return
        value = self.media_preset.itemData(idx)
        if value is None:
            return
        if value == "page":
            w, h = self.page["w"], self.page["h"]
        else:
            w, h = value
        self._updating = True
        try:
            self._units.set_mm(self.media_w_spin, float(w))
            self._units.set_mm(self.media_h_spin, float(h))
        finally:
            self._updating = False
        self._refresh_preview()

    def reset_margins(self):
        """Restore the selected cutter profile's default left/right margins."""
        self._updating = True
        try:
            self._units.set_mm(self.margin_left_spin, self._profile_margins[0])
            self._units.set_mm(self.margin_right_spin, self._profile_margins[1])
        finally:
            self._updating = False
        self._refresh_preview()

    def _on_media_edited(self, *_):
        if self._updating:
            return
        # Any manual size change becomes a custom media size.
        self._updating = True
        try:
            self.media_preset.setCurrentIndex(0)
        finally:
            self._updating = False
        self._refresh_preview()

    def _on_job_spin_edited(self, *_):
        if self._updating:
            return
        self._refresh_preview()

    def _on_job_dimension_edited(self, axis):
        if self._updating:
            return
        data = self.preview_data
        if not data:
            return
        job = data.get("job") or {}
        current = float(job.get(axis, 0.0))
        spin = self.job_w_spin if axis == "w" else self.job_h_spin
        desired = self._units.mm(spin)
        if current <= 1e-9 or desired <= 1e-9:
            return
        new_scale = float(self.scale_spin.value()) * (desired / current)
        new_scale = max(self.scale_spin.minimum(),
                        min(self.scale_spin.maximum(), new_scale))
        self._updating = True
        try:
            self.scale_spin.setValue(new_scale)
        finally:
            self._updating = False
        self._refresh_preview()

    def _on_preview_dragged(self, x_mm, y_mm):
        self._updating = True
        try:
            self._units.set_mm(self.job_x_spin, float(x_mm))
            self._units.set_mm(self.job_y_spin, float(y_mm))
        finally:
            self._updating = False
        self._refresh_preview()

    # ------------------------------------------------------------------
    # transforms / positioning
    # ------------------------------------------------------------------
    def rotate_by(self, delta):
        self._rotate = (int(self._rotate) + int(delta)) % 360
        self.rotation_label.setText(f"Rotation {self._rotate}°")
        self._refresh_preview()

    def set_rotation(self, angle):
        self._rotate = cutters._normalize_rotation(angle)
        self.rotation_label.setText(f"Rotation {self._rotate}°")
        self._refresh_preview()

    def fit_to_media(self):
        media_w = self._units.mm(self.media_w_spin)
        media_h = self._units.mm(self.media_h_spin)
        if media_w <= 0 or media_h <= 0:
            return
        margin_left = self._units.mm(self.margin_left_spin)
        margin_right = self._units.mm(self.margin_right_spin)
        usable_w = media_w - margin_left - margin_right
        if usable_w <= 1e-9:
            return
        # Measure the job (including copies/spacing) with the current
        # rotation/mirroring at 100% scale anchored at the substrate origin.
        settings = {**self._base_settings, **self.values(),
                    "job_scale": 1.0, "job_x": 0.0, "job_y": 0.0}
        data = cutters.build_preview(self.shapes, self.page, settings)
        all_bbox = (data.get("job") or {}).get("all_bbox")
        if not all_bbox:
            return
        jw = float(all_bbox[2]) - float(all_bbox[0])
        jh = float(all_bbox[3]) - float(all_bbox[1])
        if jw <= 1e-9 or jh <= 1e-9:
            return
        factor = min(usable_w / jw, media_h / jh)
        # The scale field is shown to 0.1%; round down so fitting cannot creep
        # past the usable substrate edge into the margin.
        factor = math.floor(factor * 1000.0) / 1000.0
        factor = max(0.01, min(100.0, factor))
        self._updating = True
        try:
            self.scale_spin.setValue(factor * 100.0)
        finally:
            self._updating = False
        self._refresh_preview()
        self.position_job("c")

    def reset_position(self):
        if self._raw_bbox is not None:
            x, y = self._raw_bbox[0], self._raw_bbox[1]
        else:
            x, y = 0.0, 0.0
        self._updating = True
        try:
            self._units.set_mm(self.job_x_spin, x)
            self._units.set_mm(self.job_y_spin, y)
        finally:
            self._updating = False
        self._refresh_preview()

    def position_job(self, mode):
        data = self.preview_data
        if not data:
            self._refresh_preview()
            data = self.preview_data
        if not data:
            return
        all_bbox = (data.get("job") or {}).get("all_bbox")
        media = data.get("media") or {}
        if not all_bbox:
            return
        mw = float(media.get("w", 0.0))
        mh = float(media.get("h", 0.0))
        margins = data.get("margins") or {}
        margin_left = max(0.0, float(margins.get("left", 0.0) or 0.0))
        margin_right = max(0.0, float(margins.get("right", 0.0) or 0.0))
        usable_w = max(0.0, mw - margin_left - margin_right)
        bw = all_bbox[2] - all_bbox[0]
        bh = all_bbox[3] - all_bbox[1]
        x_target = {"l": margin_left,
                    "c": margin_left + (usable_w - bw) / 2.0,
                    "r": mw - margin_right - bw}
        y_target = {"t": 0.0, "c": (mh - bh) / 2.0, "b": mh - bh}
        col = {"tl": "l", "cl": "l", "bl": "l",
               "tc": "c", "c": "c", "bc": "c",
               "tr": "r", "cr": "r", "br": "r"}[mode]
        row = {"tl": "t", "tc": "t", "tr": "t",
               "cl": "c", "c": "c", "cr": "c",
               "bl": "b", "bc": "b", "br": "b"}[mode]
        cur_x = self._units.mm(self.job_x_spin)
        cur_y = self._units.mm(self.job_y_spin)
        new_x = cur_x + (x_target[col] - all_bbox[0])
        new_y = cur_y + (y_target[row] - all_bbox[1])
        self._updating = True
        try:
            self._units.set_mm(self.job_x_spin, new_x)
            self._units.set_mm(self.job_y_spin, new_y)
        finally:
            self._updating = False
        self._refresh_preview()

    # ------------------------------------------------------------------
    # cutter polling
    # ------------------------------------------------------------------
    def _serial_params(self):
        settings = self._base_settings
        parent = self.parent()
        params = {
            "port": str(settings.get("port", "") or ""),
            "baud": int(settings.get("baud", 9600) or 9600),
            "flow": settings.get("flow", "none") or "none",
            "data_bits": int(settings.get("data_bits", 8) or 8),
            "parity": settings.get("parity", "none") or "none",
            "stop_bits": float(settings.get("stop_bits", 1) or 1),
        }
        if parent is not None and hasattr(parent, "port_combo"):
            try:
                text = parent.port_combo.currentText().strip()
                if text:
                    params["port"] = text
                if hasattr(parent, "baud_combo") and parent.baud_combo.currentData() is not None:
                    params["baud"] = int(parent.baud_combo.currentData())
                if hasattr(parent, "flow_combo") and parent.flow_combo.currentData() is not None:
                    params["flow"] = parent.flow_combo.currentData()
                if hasattr(parent, "data_bits_combo") and parent.data_bits_combo.currentData() is not None:
                    params["data_bits"] = int(parent.data_bits_combo.currentData())
                if hasattr(parent, "parity_combo") and parent.parity_combo.currentData() is not None:
                    params["parity"] = parent.parity_combo.currentData()
                if hasattr(parent, "stop_bits_combo") and parent.stop_bits_combo.currentData() is not None:
                    params["stop_bits"] = float(parent.stop_bits_combo.currentData())
            except Exception:
                pass
        return params

    def poll_size(self, port=None, silent=False):
        """Query the cutter's loaded substrate size and apply it to the dialog."""
        params = self._serial_params()
        if port is not None:
            params["port"] = str(port)
        if not params["port"]:
            message = "Choose or type a USB / serial port first (use Scan in the Cut / Output panel)."
            self.poll_status.setText(message)
            if not silent:
                QMessageBox.warning(self, "Poll Size", message)
            return False
        profile = cutters.get_profile(self._base_settings.get("profile", "hpgl"))
        command = profile.get("size_query")
        if not command:
            message = f"The {profile['name']} profile does not support size polling."
            self.poll_status.setText(message)
            if not silent:
                QMessageBox.warning(self, "Poll Size", message)
            return False
        try:
            width, height = serial_send.query_cutter_size(
                params["port"], baud=params["baud"], flow=params["flow"],
                data_bits=params["data_bits"], parity=params["parity"],
                stop_bits=params["stop_bits"], command=command,
                unit_mm=float(profile.get("unit_mm", 0.025)))
        except Exception as exc:  # noqa: BLE001 - shown to the user
            message = f"Could not query the cutter: {exc}"
            self.poll_status.setStyleSheet("color: #b91c1c;")
            self.poll_status.setText(message)
            if not silent:
                QMessageBox.warning(self, "Poll Size", message)
            return False
        polled_w = float(width)
        polled_h = float(height)
        media_w = polled_w
        between_rollers = bool(profile.get("size_query_between_rollers", False))
        if between_rollers:
            # The cutter answered with the usable width between its pinch
            # rollers.  Grow the substrate by the configured track margins so
            # the preview's usable area equals that reported width instead of
            # subtracting the margins a second time.
            margin_left = max(0.0, self._units.mm(self.margin_left_spin))
            margin_right = max(0.0, self._units.mm(self.margin_right_spin))
            media_w = polled_w + margin_left + margin_right
        self._updating = True
        try:
            self._units.set_mm(self.media_w_spin, media_w)
            self._units.set_mm(self.media_h_spin, polled_h)
            self.media_preset.setCurrentIndex(0)
        finally:
            self._updating = False
        self.poll_status.setStyleSheet("")
        if between_rollers:
            self.poll_status.setText(
                f"Polled from cutter: {self._units.label(polled_w, 1)} between "
                f"rollers × {self._units.label(polled_h, 1)}; substrate "
                f"{self._units.label(media_w, 1)} with track margins.")
        else:
            self.poll_status.setText(
                f"Polled from cutter: {self._units.label(polled_w, 1)} × "
                f"{self._units.label(polled_h, 1)}")
        self._refresh_preview()
        return True

    def show_me(self, port=None, silent=False):
        """Send a pen-up bounding-box outline to the cutter for alignment."""
        params = self._serial_params()
        if port is not None:
            params["port"] = str(port)
        if not params["port"]:
            message = "Choose or type a USB / serial port first (use Scan in the Cut / Output panel)."
            self.action_status.setText(message)
            if not silent:
                QMessageBox.warning(self, "Show Me", message)
            return False
        data = self.preview_data or self._refresh_preview() or self.preview_data
        settings = {**self._base_settings, **self.values()}
        output = cutters.build_show_me_output(data, self.page, settings)
        if not output:
            message = "There is nothing to outline yet."
            self.action_status.setText(message)
            if not silent:
                QMessageBox.information(self, "Show Me", message)
            return False
        try:
            serial_send.send_bytes(
                params["port"], output, baud=params["baud"], flow=params["flow"],
                data_bits=params["data_bits"], parity=params["parity"],
                stop_bits=params["stop_bits"], chunk_delay=0.0)
        except Exception as exc:  # noqa: BLE001 - shown to the user
            message = f"Could not send Show Me outline: {exc}"
            self.action_status.setStyleSheet("color: #b91c1c;")
            self.action_status.setText(message)
            if not silent:
                QMessageBox.warning(self, "Show Me", message)
            return False
        self.action_status.setStyleSheet("")
        self.action_status.setText(f"Sent pen-up job outline to {params['port']}.")
        return True

    def _preview_settings(self):
        return {**self._base_settings, **self.values()}

    def send_to_cutter(self, port=None, silent=False):
        """Send the current preview layout to the cutter over the serial port."""
        if self.send_worker is not None and self.send_worker.isRunning():
            return False
        params = self._serial_params()
        if port is not None:
            params["port"] = str(port)
        if not params["port"]:
            message = "Choose or type a USB / serial port first (use Scan in the Cut / Output panel)."
            self.send_status.setStyleSheet("color: #b91c1c;")
            self.send_status.setText(message)
            if not silent:
                QMessageBox.warning(self, "Send to Cutter", message)
            return False
        settings = self._preview_settings()
        try:
            preview = cutters.build_preview(self.shapes, self.page, settings)
        except Exception as exc:  # noqa: BLE001 - shown to the user
            message = f"Could not prepare the cutter job: {exc}"
            self.send_status.setStyleSheet("color: #b91c1c;")
            self.send_status.setText(message)
            if not silent:
                QMessageBox.warning(self, "Send to Cutter", message)
            return False
        toolpath = preview.get("toolpath") or {}
        stats = toolpath.get("stats") or {}
        if int(stats.get("contours", 0) or 0) == 0:
            message = "There is nothing to cut yet."
            self.send_status.setStyleSheet("")
            self.send_status.setText(message)
            if not silent:
                QMessageBox.information(self, "Send to Cutter", message)
            return False
        output = cutters.generate_output(toolpath, self.page, settings)
        data = output.encode("ascii", errors="replace")
        self._sending_port = params["port"]
        self._send_silent = bool(silent)
        self.send_btn.setEnabled(False)
        self.send_btn.setText("Sending…")
        self.buttons.setEnabled(False)
        self.send_progress.setRange(0, max(1, len(data)))
        self.send_progress.setValue(0)
        self.send_progress.setFormat("%p%")
        self.send_progress.setVisible(True)
        self.send_status.setStyleSheet("")
        self.send_status.setText(
            f"Sending {len(data):,} bytes ({stats.get('contours', 0)} contours) "
            f"to {self._sending_port} at {int(params['baud'])} baud…")
        worker = SendWorker(
            self._sending_port, data, int(params["baud"]), params["flow"],
            data_bits=int(params["data_bits"]), parity=params["parity"],
            stop_bits=float(params["stop_bits"]), parent=self)
        worker.progress.connect(self._on_send_progress)
        worker.succeeded.connect(self._on_send_done)
        worker.failed.connect(self._on_send_failed)
        worker.finished.connect(self._on_send_finished)
        self.send_worker = worker
        worker.start()
        return True

    def _on_send_progress(self, sent, total):
        self.send_progress.setValue(min(sent, self.send_progress.maximum()))

    def _on_send_done(self, sent):
        self.send_status.setStyleSheet("")
        self.send_status.setText(
            f"Sent {sent:,} bytes to {self._sending_port}.")
        if not self._send_silent:
            QMessageBox.information(
                self, "Send to Cutter",
                f"Sent {sent:,} bytes to {self._sending_port}.")

    def _on_send_failed(self, message):
        self.send_status.setStyleSheet("color: #b91c1c;")
        self.send_status.setText(f"Send failed: {message}")
        if not self._send_silent:
            QMessageBox.warning(
                self, "Send to Cutter",
                f"Sending to {self._sending_port} failed:\n\n{message}\n\n"
                "Check that the correct USB / serial adapter is selected, that "
                "it is connected, and that no other program is using the port.")

    def _on_send_finished(self):
        self.send_btn.setEnabled(True)
        self.send_btn.setText("Send to Cutter")
        self.buttons.setEnabled(True)
        self.send_progress.setVisible(False)
        if self.send_worker is not None:
            self.send_worker.deleteLater()
            self.send_worker = None

    def reject(self):
        if self.send_worker is not None and self.send_worker.isRunning():
            self.send_status.setStyleSheet("color: #b91c1c;")
            self.send_status.setText(
                "Sending in progress — wait for it to finish before closing.")
            return
        super().reject()

    def closeEvent(self, event):
        if self.send_worker is not None and self.send_worker.isRunning():
            self.send_status.setStyleSheet("color: #b91c1c;")
            self.send_status.setText(
                "Sending in progress — wait for it to finish before closing.")
            event.ignore()
            return
        super().closeEvent(event)

    def accept(self):
        if self._updating:
            return
        if self.send_worker is not None and self.send_worker.isRunning():
            self.send_status.setStyleSheet("color: #b91c1c;")
            self.send_status.setText(
                "Sending in progress — wait for it to finish before closing.")
            return
        self._refresh_preview()
        super().accept()
