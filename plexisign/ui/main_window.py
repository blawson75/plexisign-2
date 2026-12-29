"""Main application window: toolbar, tool rail, panels and document logic."""

from __future__ import annotations

import copy
import json
import math
import os
import subprocess

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QKeySequence, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QColorDialog,
                               QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSplitter,
                               QSpinBox, QStatusBar, QToolButton, QVBoxLayout, QWidget)

from .. import (APP_NAME, __version__, bitmaps, cutters, fonts, formats, geometry, importers,
               model, pathedit, preferences, serial_send, textpath, updater)
from . import theme
from .canvas import CanvasWidget
from .cutter_preview import CutterPreviewDialog
from .dialogs import OffsetDialog, SendWorker, SimplifyDialog, UpdateWorker
from .rulers import RULER_THICKNESS, RulerWidget
from .theme import checked_icon, make_icon
from .units import SYSTEMS, UnitManager
from .widgets import ColorButton, DownwardSpinBox, install_vinyl_palette, install_wheel_guard

TOOL_DEFS = [
    ("select", "Select", "Select and transform (V)"),
    ("node", "Select Point", "Select Point — select and drag points, segments and curve "
     "handles (A)"),
    ("addpoint", "Add Point", "Add Point — click a path to add a point there"),
    ("delpoint", "Delete Point", "Delete Point — click a point to remove it"),
    ("scissors", "Scissors", "Scissors — click a point or a path to cut it open there"),
    ("startpoint", "Change Start Point", "Change Start Point — click a point to make the "
     "path start (and the cutter begin) there"),
    ("makearc", "Make Arc", "Make Arc — drag a segment to bend it into an arc; hold Shift for "
     "a half circle"),
    ("knife", "Cleaver", "Cleaver / Knife — drag a line across shapes to cut them apart (K)"),
    ("pen", "Pen", "Pen tool — click for corners, drag for curves (P)"),
    ("eraser", "Eraser", "Vector eraser — drag to erase parts of shapes (X)"),
    ("rect", "Rectangle", "Draw rectangles (R)"),
    ("ellipse", "Ellipse", "Draw ellipses (E)"),
    ("polygon", "Polygon", "Draw a regular polygon (G)"),
    ("star", "Star", "Draw a star (S)"),
    ("arrow", "Arrow", "Draw a block arrow — drag left or right to set its direction (W)"),
    ("line", "Line", "Draw lines (L)"),
    ("text", "Text", "Place text — click to type, or drag a box for block text (T)"),
    ("vtext", "Vertical Text", "Place vertical text — characters stacked top to bottom"),
    ("blocktext", "Block Text", "Block text — drag a box; the text wraps inside its width"),
    ("arctext", "Arc Text", "Arc text — click to place text around a circle (set the radius "
     "in the Shape panel)"),
    ("pathtext", "Path Text",
     "Path text — click a shape or path to run text along it or inside it (Shift+T)"),
    ("vpathtext", "Vertical Path Text",
     "Vertical path text — click a shape or path to stack upright characters along it"),
    ("measure", "Measure", "Measure distances and angles (M)"),
    ("autotrace", "Autotrace", "Autotrace — click an object in a bitmap, drag a box, or "
     "Ctrl+click to trace everything"),
    ("colortrace", "Color Trace", "Color Trace — reduce a bitmap to a few colours and trace "
     "each one as a filled shape"),
    ("centertrace", "Centerline Trace", "Centerline Trace — one line down the middle of "
     "strokes, for engraving, routing and neon"),
    ("picturecut", "Picture Cut", "Picture Cut — turn a photo into cuttable stripes"),
]

SHAPE_TOOLS = ("rect", "ellipse", "polygon", "star", "arrow")
SHAPE_TOOL_DEFS = [d for d in TOOL_DEFS if d[0] in SHAPE_TOOLS]
TOOL_LABELS = {key: label for key, label, _tip in TOOL_DEFS}
SHAPE_SHORTCUTS = {"rect": "R", "ellipse": "E", "polygon": "G", "star": "S", "arrow": "W"}
TEXT_TOOLS = ("text", "vtext", "blocktext", "arctext", "pathtext", "vpathtext")
TRACE_TOOLS = ("autotrace", "colortrace", "centertrace", "picturecut")
TRACE_TOOL_DEFS = [d for d in TOOL_DEFS if d[0] in TRACE_TOOLS]
PATH_EDIT_TOOLS = ("node", "addpoint", "delpoint", "scissors", "startpoint", "makearc",
                   "knife")
# Path Edit tools that show and work on points (everything but the Cleaver)
POINT_TOOLS = ("node", "addpoint", "delpoint", "scissors", "startpoint", "makearc")
PATH_EDIT_DEFS = [d for d in TOOL_DEFS if d[0] in PATH_EDIT_TOOLS]
PATH_EDIT_SHORTCUTS = {"node": "A", "knife": "K"}
# Point commands: (key, icon, label, tooltip, method name, needs selected points)
POINT_COMMANDS = [
    ("cusp", "point-cusp", "Cusp", "Cusp point: the two direction handles move "
     "independently", "node_point_cusp", True),
    ("smooth", "point-smooth", "Smooth", "Smooth point: handles stay in line but keep their "
     "own lengths", "node_point_smooth", True),
    ("symmetric", "point-symmetric", "Symmetric", "Symmetric point: handles stay in line and "
     "the same length", "node_point_symmetric", True),
    ("to-line", "seg-line", "To Line", "Make the selected segments straight lines",
     "node_segments_to_line", True),
    ("to-curve", "seg-curve", "To Curve", "Make the selected segments curves (adds handles)",
     "node_segments_to_curve", True),
    ("delete-point", "point-delete", "Delete Points", "Delete the selected points (Delete)",
     "delete_selected_nodes", True),
    ("break", "point-break", "Break Path", "Break the path apart at the selected points",
     "node_break", True),
    ("join", "point-join", "Join Points", "Join two selected end points (closes a path when "
     "both ends are on it)", "node_join", True),
    ("align-h", "point-align-h", "Align Points Horizontally", "Line the selected points up "
     "in a horizontal row", "node_align_h", True),
    ("align-v", "point-align-v", "Align Points Vertically", "Line the selected points up in "
     "a vertical column", "node_align_v", True),
    ("round", "point-round", "Round Corners…", "Round the selected corner points with a "
     "radius", "node_round_corners", True),
    ("sharpen", "point-sharpen", "Sharpen Corners", "Turn the selected rounded corners back "
     "into sharp points", "node_sharpen", True),
    ("right-angle", "point-right-angle", "Convert to Right Angle", "Replace the selected "
     "slanted segments with a horizontal and a vertical one", "node_right_angle", True),
    ("align-line", "point-align-line", "Align Points on a Line", "Line the selected points "
     "up along the slanted line through the two farthest apart", "node_align_line", True),
    ("length-angle", "seg-length-angle", "Apply Length and Angle…", "Set the length and/or "
     "angle of the selected segments (the end point moves)", "node_length_angle", True),
    ("make-arc", "seg-arc", "Convert to Arc", "Turn the selected segments into half circles",
     "node_make_arc", True),
    ("smooth-arc", "point-arc-smooth", "Optimize by Smooth Arc", "Select two points: the path "
     "between them becomes an arc that flows on from the path before the first point",
     "node_smooth_arc", True),
    ("three-point-arc", "point-arc-3", "Optimize by 3-Point Arc", "Select two points: the path "
     "between them becomes an arc through both and the middle of the old path",
     "node_three_point_arc", True),
    ("straighten", "point-straighten", "Straighten Points", "Remove points that sit in the "
     "middle of straight lines (the selected points, or whole selected shapes)",
     "node_straighten", False),
    ("smooth-curve", "point-smooth-curve", "Optimize by Curve", "Select two points: the path "
     "between them becomes one fitted curve. With other selections, runs smooth curves "
     "through the points (or whole selected shapes)", "node_smooth_curve", False),
    ("remove-tiny", "remove-tiny", "Remove Tiny Objects…", "Delete specks smaller than a "
     "size from the selection (or the whole design)", "remove_tiny_objects", False),
]
TEXT_TOOL_DEFS = [d for d in TOOL_DEFS if d[0] in TEXT_TOOLS]
TEXT_SHORTCUTS = {"text": "T", "pathtext": "Shift+T"}
# tools whose Tool options show the path-text side / alignment settings
PATH_TEXT_TOOLS = ("pathtext", "vpathtext", "arctext")

TOOL_HINTS = {
    "select": "Select: click to pick · Shift+click to add · drag to move · handles resize/rotate · double-click edits nodes or text",
    "addpoint": "Add Point: click on a path to add a point there",
    "delpoint": "Delete Point: click a point to remove it",
    "scissors": "Scissors: click a point, or anywhere on a path, to cut the path open there",
    "makearc": "Make Arc: drag a segment sideways to bend it into an arc of any depth, on either side · hold Shift for a half circle · Esc cancels",
    "startpoint": "Change Start Point: click a point to make the path (and the cut) start there; an open path can only start at an end",
    "node": "Select Point: drag anchors and handles · Shift+click adds nodes · double-click a segment to insert a node · Alt+drag breaks a handle",
    "pen": "Pen: click for corners, click-drag for curves · click the first node to close · Enter or double-click finishes · Esc cancels",
    "knife": "Knife: drag a line right across the shapes to cut them into pieces · acts on the selection, or on every shape the line crosses when nothing is selected · Shift snaps to 45°",
    "eraser": "Eraser: drag over shapes to erase with a round brush (set its size in Tool options) · acts on the selection, or on every shape you touch when nothing is selected",
    "autotrace": "Autotrace: click an object in a bitmap to trace it · drag a box to trace part (Shift: square) · Ctrl+click traces everything · settings in Tool options",
    "colortrace": "Color Trace: click, drag a box or Ctrl+click a bitmap to find its colours · switch colours off or merge them in Tool options · then Apply",
    "centertrace": "Centerline Trace: click, drag a box or Ctrl+click a bitmap to trace single lines down the middle of its strokes",
    "picturecut": "Picture Cut: the preview shows the cut over the photo; drag a box over part of it, Ctrl+click or press Cut whole picture",
    "measure": "Measure: drag between two points to read the distance, ΔX, ΔY and angle · Shift snaps to 45° · the result stays until you measure again or change tool",
    "rect": "Rectangle: drag to draw · Shift for a square · set Corner radius in Tool options before drawing or in the Shape panel after",
    "ellipse": "Ellipse: drag to draw · hold Shift for a circle",
    "polygon": "Polygon: drag out the size · set sides in Tool options before drawing or in the Shape panel after",
    "star": "Star: drag out the size · set points and inner radius in Tool options or the Shape panel",
    "line": "Line: drag to draw · hold Shift to snap to 45°",
    "arrow": "Arrow: drag out the arrow's box — it points the way you drag (left or right); rotate it afterwards for other directions",
    "text": "Text: click the page to place text · click existing text to edit its wording or spacing in the Shape panel",
    "vtext": "Vertical Text: click the page to place text whose characters are stacked top to bottom",
    "blocktext": "Block Text: drag a box on the page — the text wraps to its width (a click makes a 100 mm block)",
    "arctext": "Arc Text: click where the top of the arc should be · set the radius, side and flip in the Shape panel · drag the ◆ handle to slide the text round",
    "vpathtext": "Vertical Path Text: click a shape or path to stack upright characters along it · drag the text to slide it",
    "pathtext": "Path Text: click a shape or path to run text along it (choose Outside or Inside in Tool options) · drag path text to slide it along the path",
}

# Properties that only live text has; dropped when text becomes curves.
TEXT_ONLY_KEYS = ("text", "font", "size", "tracking", "line_spacing", "x", "y", "width",
                  "bold", "italic", "underline", "path_text", "align", "block_width",
                  "vertical", "kerning")

# File types that can be opened or imported (the same set the app exports).
_IMAGE_GLOBS = "*.png *.webp *.jpg *.jpeg *.bmp *.gif *.tif *.tiff"
OPEN_FILTERS = ";;".join([
    f"All supported files (*.plexisign *.svg *.dxf *.pdf *.ai *.eps *.ps {_IMAGE_GLOBS})",
    "PlexiSign projects (*.plexisign)",
    "SVG artwork (*.svg)",
    "DXF drawings (*.dxf)",
    "PDF documents (*.pdf)",
    "Adobe Illustrator (*.ai)",
    "EPS / PostScript (*.eps *.ps)",
    f"Images / bitmaps ({_IMAGE_GLOBS})",
    "All files (*)",
])

FLOW_LABELS = [("none", "None"), ("xonxoff", "XON/XOFF"), ("rtscts", "RTS/CTS"), ("dsrdtr", "DSR/DTR")]
PARITY_LABELS = [("none", "None"), ("even", "Even"), ("odd", "Odd"),
                 ("mark", "Mark"), ("space", "Space")]

# File formats offered by the Save dialog. The first entry is the native
# project format; the rest export the current design without changing it.
SAVE_FORMAT_FILTERS = [
    ("PlexiSign project (*.plexisign)", ".plexisign"),
    ("SVG artwork (*.svg)", ".svg"),
    ("DXF cut paths (*.dxf)", ".dxf"),
    ("PNG image (*.png)", ".png"),
    ("WebP image (*.webp)", ".webp"),
    ("PDF document (*.pdf)", ".pdf"),
    ("EPS vector file (*.eps)", ".eps"),
    ("Adobe Illustrator (*.ai)", ".ai"),
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        install_wheel_guard()
        install_vinyl_palette()
        self.setWindowTitle(APP_NAME)
        self.setMinimumSize(1120, 700)
        self.resize(1440, 900)
        self.updating = True
        self.prefs = preferences.load_preferences()
        self.default_profile = preferences.profile_from(self.prefs)
        self.units = UnitManager(preferences.units_from(self.prefs))
        self.doc = model.new_document()
        preferences.apply_to_settings(self.doc["settings"], self.prefs.get("settings"))
        self.selection: list[str] = []
        self.sel_nodes: set = set()
        self.tool = "select"
        self._shape_tool = "rect"
        self._text_tool = "text"
        self._path_tool = "node"
        self._trace_tool = "autotrace"
        self._trace_cache = {}
        self._color_post = None      # posterized bitmap waiting for Apply
        self._color_pending = None   # (image id, region) for Color Trace
        self._trace_colors = {}      # palette index -> output colour chosen by the user
        self.trace_overlay = None    # (image id, QImage, scale): posterized preview on canvas
        self.pcut_overlay = None     # (image id, QPainterPath, scale, colour): Picture Cut preview
        self._last_trace_image = None
        self.handle_mode = "default"
        self._last_corner_radius = 5.0
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.undo_stack: list[str] = []
        self.redo_stack: list[str] = []
        self.grid_on = preferences.grid_from(self.prefs)
        self.proportional = preferences.proportional_from(self.prefs)
        self.snap_on = preferences.snap_from(self.prefs)
        self.sidebar_width = preferences.sidebar_width_from(self.prefs)
        self.preview_on = False
        self.toolpath = None
        self.current_path = None
        self.dirty = False
        self.worker = None
        self.fonts = fonts.list_fonts()
        self._status_override = None
        self._text_undo_pushed = False
        self._sending_port = None
        self._fit_pending = True
        self.update_worker = None
        self._pending_update = None
        self._update_manual = False
        self._restarting = False

        self.text_timer = QTimer(self)
        self.text_timer.setSingleShot(True)
        self.text_timer.setInterval(280)
        self.text_timer.timeout.connect(self._apply_text_edit)

        self._build_ui()
        self._build_actions()
        self._connect_signals()

        self.updating = False
        self.file_label = QLabel("No file open")
        self._sync_document_panel()
        self._sync_cut_panel()
        self._sync_shape_panel()
        self._sync_layers()
        self.refresh_ports(initial=True)
        self.set_tool("select")
        self._update_title()
        self._update_undo_buttons()
        self._update_sel_label()
        QTimer.singleShot(0, self._finish_initial_fit)

    # ==================================================================
    # UI construction
    # ==================================================================
    def _build_ui(self):
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_top_bar())

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._build_tool_rail())

        canvas_frame = QFrame()
        cf = QGridLayout(canvas_frame)
        cf.setContentsMargins(0, 0, 0, 0)
        cf.setSpacing(0)
        self.ruler_corner = QLabel("mm")
        self.ruler_corner.setAlignment(Qt.AlignCenter)
        self.ruler_corner.setFixedSize(RULER_THICKNESS, RULER_THICKNESS)
        self.ruler_corner.setStyleSheet(
            "background: #f1f5f9; color: #334155; font-size: 9px; font-weight: 600; "
            "border-right: 1px solid #64748b; border-bottom: 1px solid #64748b;")
        self.h_ruler = RulerWidget(self, "h")
        self.v_ruler = RulerWidget(self, "v")
        self.canvas = CanvasWidget(self)
        cf.addWidget(self.ruler_corner, 0, 0)
        cf.addWidget(self.h_ruler, 0, 1)
        cf.addWidget(self.v_ruler, 1, 0)
        cf.addWidget(self.canvas, 1, 1)

        # Canvas | panel, with a draggable divider so the panel can be made
        # narrower (more canvas), wider, or hidden by dragging it to the edge.
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setObjectName("SidebarSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(6)
        self.splitter.addWidget(canvas_frame)
        self.splitter.addWidget(self._build_sidebar())
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, True)
        self.splitter.handle(1).setToolTip(
            "Drag to resize the panel — drag it to the right edge to hide it")
        self.splitter.handle(1).setCursor(Qt.SplitHCursor)
        self.splitter.setStyleSheet(
            "QSplitter#SidebarSplitter::handle { background: #d5dde7; }"
            "QSplitter#SidebarSplitter::handle:hover { background: #93c5fd; }")
        self._sidebar_save_timer = QTimer(self)
        self._sidebar_save_timer.setSingleShot(True)
        self._sidebar_save_timer.setInterval(400)
        self._sidebar_save_timer.timeout.connect(self._save_preferences)
        self.splitter.splitterMoved.connect(self._on_sidebar_resized)
        body.addWidget(self.splitter, 1)
        outer.addLayout(body, 1)

        sb = QStatusBar()
        sb.setSizeGripEnabled(True)
        self.setStatusBar(sb)
        self.hint_label = QLabel("")
        self.hint_label.setTextInteractionFlags(Qt.NoTextInteraction)
        sb.addWidget(self.hint_label, 1)
        self.cursor_label = QLabel("X —   Y —")
        self.sel_label = QLabel("No selection")
        self.zoom_status_label = QLabel("100%")
        sb.addPermanentWidget(self.cursor_label)
        sb.addPermanentWidget(self._sb_sep())
        sb.addPermanentWidget(self.sel_label)
        sb.addPermanentWidget(self._sb_sep())
        sb.addPermanentWidget(self.zoom_status_label)

    @staticmethod
    def _sb_sep():
        lbl = QLabel("│")
        lbl.setStyleSheet("color: #cbd5e1;")
        return lbl

    @staticmethod
    def _vsep():
        f = QFrame()
        f.setFixedWidth(1)
        f.setStyleSheet("background: #e2e8f0;")
        return f

    def _no_focus(self, widget):
        widget.setFocusPolicy(Qt.NoFocus)
        return widget

    def _toolbar_button(self, text, tip, slot):
        b = QPushButton(text)
        b.setToolTip(tip)
        b.setCursor(Qt.PointingHandCursor)
        self._no_focus(b)
        b.clicked.connect(slot)
        return b

    def _icon_tool_button(self, icon_name, tip, slot, size=18):
        b = QToolButton()
        b.setIcon(make_icon(icon_name))
        b.setIconSize(QSize(size, size))
        b.setToolTip(tip)
        b.setAccessibleName(tip)
        b.setCursor(Qt.PointingHandCursor)
        self._no_focus(b)
        b.clicked.connect(lambda checked=False: slot())
        return b

    def _build_top_bar(self):
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(54)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 6, 12, 6)
        lay.setSpacing(5)

        brand_box = QVBoxLayout()
        brand_box.setSpacing(-2)
        brand_box.setContentsMargins(0, 0, 6, 0)
        brand = QLabel("PlexiSign")
        brand.setObjectName("Brand")
        sub = QLabel("vector sign studio")
        sub.setObjectName("BrandSub")
        brand_box.addWidget(brand)
        brand_box.addWidget(sub)
        lay.addLayout(brand_box)
        lay.addSpacing(4)
        lay.addWidget(self._vsep())
        lay.addSpacing(4)

        lay.addWidget(self._toolbar_button("New", "New design (Ctrl+N)", self.new_document))
        lay.addWidget(self._toolbar_button("Open", "Open project (Ctrl+O)", self.open_project))
        lay.addWidget(self._toolbar_button(
            "Import", "Add artwork from a file to this design: PlexiSign, SVG, DXF, PDF, AI, "
            "EPS, or an image (PNG, WebP, JPG…) to trace", self.import_file))
        lay.addWidget(self._toolbar_button(
            "Trace Image", "Place a bitmap (PNG, JPG…) on the page and trace it into cut "
            "lines with Autotrace, Color Trace, Centerline Trace or Picture Cut",
            self.trace_image_dialog))
        save_btn = self._toolbar_button(
            "Save", "Save project or choose the file format (Ctrl+S)", self.save_project)
        save_menu = QMenu(save_btn)
        save_as_act = save_menu.addAction("Save As / Export…")
        save_as_act.triggered.connect(lambda: self.save_project(save_as=True))
        save_btn.setMenu(save_menu)
        lay.addWidget(save_btn)
        lay.addSpacing(4)
        lay.addWidget(self._vsep())
        lay.addSpacing(2)

        self.undo_btn = QToolButton()
        self.undo_btn.setIcon(make_icon("undo"))
        self.undo_btn.setIconSize(QSize(20, 20))
        self.undo_btn.setToolTip("Undo (Ctrl+Z)")
        self.undo_btn.clicked.connect(self.undo)
        self._no_focus(self.undo_btn)
        self.redo_btn = QToolButton()
        self.redo_btn.setIcon(make_icon("redo"))
        self.redo_btn.setIconSize(QSize(20, 20))
        self.redo_btn.setToolTip("Redo (Ctrl+Shift+Z)")
        self.redo_btn.clicked.connect(self.redo)
        self._no_focus(self.redo_btn)
        lay.addWidget(self.undo_btn)
        lay.addWidget(self.redo_btn)

        lay.addStretch(1)

        self.update_btn = self._toolbar_button(
            "Updates", "Check for updates (downloads and installs automatically)",
            self._on_update_button)
        lay.addWidget(self.update_btn)

        fit_btn = QToolButton()
        fit_btn.setIcon(make_icon("fit"))
        fit_btn.setIconSize(QSize(17, 17))
        fit_btn.setText(" Fit")
        fit_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        fit_btn.setToolTip("Fit page to window (F)")
        fit_btn.clicked.connect(self.fit_view)
        self._no_focus(fit_btn)
        lay.addWidget(fit_btn)

        zoom_out = QToolButton()
        zoom_out.setIcon(make_icon("minus"))
        zoom_out.setToolTip("Zoom out")
        zoom_out.clicked.connect(lambda: self.zoom_step(1 / 1.25))
        self._no_focus(zoom_out)
        self.zoom_label = QLabel("100%")
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.zoom_label.setMinimumWidth(52)
        zoom_in = QToolButton()
        zoom_in.setIcon(make_icon("plus"))
        zoom_in.setToolTip("Zoom in")
        zoom_in.clicked.connect(lambda: self.zoom_step(1.25))
        self._no_focus(zoom_in)
        lay.addWidget(zoom_out)
        lay.addWidget(self.zoom_label)
        lay.addWidget(zoom_in)
        return bar

    def _build_tool_rail(self):
        rail = QFrame()
        rail.setObjectName("ToolRail")
        rail.setFixedWidth(58)
        lay = QVBoxLayout(rail)
        lay.setContentsMargins(8, 12, 8, 12)
        lay.setSpacing(7)
        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)
        self.tool_buttons = {}
        self.shape_actions = {}
        self.text_actions = {}
        self.path_edit_actions = {}
        self.trace_actions = {}
        trace_added = False
        shapes_added = False
        text_added = False
        path_added = False
        for key, label, tip in TOOL_DEFS:
            if key in PATH_EDIT_TOOLS:
                if not path_added:
                    self._build_path_edit_tool(lay)
                    path_added = True
                continue
            if key in TRACE_TOOLS:
                if not trace_added:
                    self._build_trace_tool(lay)
                    trace_added = True
                continue
            if key in SHAPE_TOOLS:
                if not shapes_added:
                    self._build_shapes_tool(lay)
                    shapes_added = True
                continue
            if key in TEXT_TOOLS:
                if not text_added:
                    self._build_text_tool(lay)
                    text_added = True
                continue
            b = QToolButton()
            b.setObjectName("Tool")
            b.setCheckable(True)
            b.setIcon(checked_icon(key))
            b.setIconSize(QSize(22, 22))
            b.setFixedSize(42, 42)
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda checked=False, k=key: self.set_tool(k))
            self.tool_group.addButton(b)
            self.tool_buttons[key] = b
            lay.addWidget(b)
        self._sync_tool_buttons()
        lay.addStretch(1)
        return rail

    def _build_shapes_tool(self, lay):
        """Build the Shapes dropdown tool button and its menu."""
        btn = QToolButton()
        btn.setObjectName("ShapesTool")
        btn.setCheckable(True)
        btn.setIconSize(QSize(22, 22))
        btn.setFixedSize(42, 42)
        btn.setPopupMode(QToolButton.MenuButtonPopup)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFocusPolicy(Qt.NoFocus)
        btn.setAutoRaise(False)
        menu = QMenu(btn)
        menu.setObjectName("ShapesMenu")
        menu.setToolTipsVisible(True)
        group = QActionGroup(menu)
        group.setExclusive(True)
        for key, label, tip in SHAPE_TOOL_DEFS:
            act = QAction(make_icon(key), f"{label}\t{SHAPE_SHORTCUTS[key]}", menu)
            act.setCheckable(True)
            act.setToolTip(tip)
            act.triggered.connect(lambda checked=False, k=key: self._choose_shape_tool(k))
            group.addAction(act)
            menu.addAction(act)
            self.shape_actions[key] = act
        btn.setMenu(menu)
        btn.clicked.connect(lambda checked=False: self._choose_shape_tool(self._shape_tool))
        self.shape_menu = menu
        self.shape_tool_btn = btn
        self.tool_group.addButton(btn)
        lay.addWidget(btn)

    def _build_text_tool(self, lay):
        """Build the Text dropdown tool button (Flexi-style family of text tools)."""
        btn = QToolButton()
        btn.setObjectName("ShapesTool")
        btn.setCheckable(True)
        btn.setIconSize(QSize(22, 22))
        btn.setFixedSize(42, 42)
        btn.setPopupMode(QToolButton.MenuButtonPopup)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFocusPolicy(Qt.NoFocus)
        menu = QMenu(btn)
        menu.setObjectName("ShapesMenu")
        menu.setToolTipsVisible(True)
        group = QActionGroup(menu)
        group.setExclusive(True)
        for key, label, tip in TEXT_TOOL_DEFS:
            shortcut = TEXT_SHORTCUTS.get(key)
            act = QAction(make_icon(key), f"{label}\t{shortcut}" if shortcut else label, menu)
            act.setCheckable(True)
            act.setToolTip(tip)
            act.triggered.connect(lambda checked=False, k=key: self._choose_text_tool(k))
            group.addAction(act)
            menu.addAction(act)
            self.text_actions[key] = act
        btn.setMenu(menu)
        btn.clicked.connect(lambda checked=False: self._choose_text_tool(self._text_tool))
        self.text_menu = menu
        self.text_tool_btn = btn
        self.tool_group.addButton(btn)
        lay.addWidget(btn)

    def _build_path_edit_tool(self, lay):
        """Build the Path Edit dropdown: point tools, then point commands."""
        btn = QToolButton()
        btn.setObjectName("ShapesTool")
        btn.setCheckable(True)
        btn.setIconSize(QSize(22, 22))
        btn.setFixedSize(42, 42)
        btn.setPopupMode(QToolButton.MenuButtonPopup)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFocusPolicy(Qt.NoFocus)
        menu = QMenu(btn)
        menu.setObjectName("ShapesMenu")
        menu.setToolTipsVisible(True)
        group = QActionGroup(menu)
        group.setExclusive(True)
        for key, label, tip in PATH_EDIT_DEFS:
            shortcut = PATH_EDIT_SHORTCUTS.get(key)
            act = QAction(make_icon(key), f"{label}\t{shortcut}" if shortcut else label, menu)
            act.setCheckable(True)
            act.setToolTip(tip)
            act.triggered.connect(lambda checked=False, k=key: self._choose_path_edit_tool(k))
            group.addAction(act)
            menu.addAction(act)
            self.path_edit_actions[key] = act
        menu.addSeparator()
        self.point_command_actions = {}
        for key, icon_name, label, tip, method, _needs in POINT_COMMANDS:
            act = QAction(make_icon(icon_name), label, menu)
            act.setToolTip(tip)
            act.triggered.connect(lambda checked=False, m=method: getattr(self, m)())
            menu.addAction(act)
            self.point_command_actions[key] = act
        btn.setMenu(menu)
        btn.clicked.connect(lambda checked=False: self._choose_path_edit_tool(self._path_tool))
        self.path_edit_menu = menu
        self.path_edit_btn = btn
        self.tool_group.addButton(btn)
        lay.addWidget(btn)

    def _build_trace_tool(self, lay):
        """Build the Trace dropdown (Autotrace, Color Trace, Centerline, Picture Cut)."""
        btn = QToolButton()
        btn.setObjectName("ShapesTool")
        btn.setCheckable(True)
        btn.setIconSize(QSize(22, 22))
        btn.setFixedSize(42, 42)
        btn.setPopupMode(QToolButton.MenuButtonPopup)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFocusPolicy(Qt.NoFocus)
        menu = QMenu(btn)
        menu.setObjectName("ShapesMenu")
        menu.setToolTipsVisible(True)
        group = QActionGroup(menu)
        group.setExclusive(True)
        for key, label, tip in TRACE_TOOL_DEFS:
            act = QAction(make_icon(key), label, menu)
            act.setCheckable(True)
            act.setToolTip(tip)
            act.triggered.connect(lambda checked=False, k=key: self._choose_trace_tool(k))
            group.addAction(act)
            menu.addAction(act)
            self.trace_actions[key] = act
        btn.setMenu(menu)
        btn.clicked.connect(lambda checked=False: self._choose_trace_tool(self._trace_tool))
        self.trace_menu = menu
        self.trace_tool_btn = btn
        self.tool_group.addButton(btn)
        lay.addWidget(btn)

    def _choose_trace_tool(self, key):
        if key in TRACE_TOOLS:
            self._trace_tool = key
            self.set_tool(key)

    def _choose_path_edit_tool(self, key):
        if key not in PATH_EDIT_TOOLS:
            return
        self._path_tool = key
        self.set_tool(key)

    def _choose_text_tool(self, key):
        if key not in TEXT_TOOLS:
            return
        self._text_tool = key
        self.set_tool(key)

    def _choose_shape_tool(self, key):
        if key not in SHAPE_TOOLS:
            return
        self._shape_tool = key
        self.set_tool(key)

    def _sync_tool_buttons(self):
        if not hasattr(self, "shape_tool_btn"):
            return
        is_shape = self.tool in SHAPE_TOOLS
        if is_shape:
            self.shape_tool_btn.setChecked(True)
        for key, btn in self.tool_buttons.items():
            btn.setChecked(key == self.tool)
        self.shape_tool_btn.setChecked(is_shape)
        label = TOOL_LABELS.get(self._shape_tool, "Rectangle")
        shortcut = SHAPE_SHORTCUTS.get(self._shape_tool, "")
        self.shape_tool_btn.setIcon(checked_icon(self._shape_tool))
        self.shape_tool_btn.setToolTip(
            f"Shapes: {label} ({shortcut}) — click to draw; "
            "use the arrow to choose another shape")
        for key, act in self.shape_actions.items():
            act.setChecked(key == self._shape_tool)
        if hasattr(self, "trace_tool_btn"):
            self.trace_tool_btn.setChecked(self.tool in TRACE_TOOLS)
            self.trace_tool_btn.setIcon(checked_icon(self._trace_tool))
            self.trace_tool_btn.setToolTip(
                f"Trace: {TOOL_LABELS.get(self._trace_tool, 'Autotrace')} — click to use; the "
                "arrow lists Autotrace, Color Trace, Centerline Trace and Picture Cut")
            for key, act in self.trace_actions.items():
                act.setChecked(key == self._trace_tool)
        if hasattr(self, "path_edit_btn"):
            self.path_edit_btn.setChecked(self.tool in PATH_EDIT_TOOLS)
            plabel = TOOL_LABELS.get(self._path_tool, "Select Point")
            self.path_edit_btn.setIcon(checked_icon(self._path_tool))
            self.path_edit_btn.setToolTip(
                f"Path edit: {plabel} — click to use; the arrow lists Add / Delete Point, "
                "Scissors, Start Point, Cleaver and the point commands")
            for key, act in self.path_edit_actions.items():
                act.setChecked(key == self._path_tool)
        if hasattr(self, "text_tool_btn"):
            is_text = self.tool in TEXT_TOOLS
            self.text_tool_btn.setChecked(is_text)
            tlabel = TOOL_LABELS.get(self._text_tool, "Text")
            self.text_tool_btn.setIcon(checked_icon(self._text_tool))
            self.text_tool_btn.setToolTip(
                f"Text tools: {tlabel} — click to use; use the arrow for Vertical, Block, "
                "Arc and Path text")
            for key, act in self.text_actions.items():
                act.setChecked(key == self._text_tool)

    # ------------------------------------------------------------------
    # sidebar cards
    # ------------------------------------------------------------------
    def _card(self, title):
        frame = QFrame()
        frame.setObjectName("Card")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)
        if title:
            lbl = QLabel(title.upper())
            lbl.setObjectName("SectionTitle")
            lay.addWidget(lbl)
        return frame, lay

    @staticmethod
    def _muted(text):
        lbl = QLabel(text)
        lbl.setObjectName("Muted")
        lbl.setWordWrap(True)
        return lbl

    @staticmethod
    def _mm_spin(lo, hi, decimals=2, step=1.0, suffix=" mm", value=0.0, cls=QDoubleSpinBox):
        sp = cls()
        sp.setRange(lo, hi)
        sp.setDecimals(decimals)
        sp.setSingleStep(step)
        sp.setSuffix(suffix)
        sp.setValue(value)
        sp.setKeyboardTracking(False)
        sp.setMinimumWidth(72)
        sp.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        sp.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        return sp

    @staticmethod
    def _path_side_combo():
        cb = QComboBox()
        cb.addItem("Outside / above", "outside")
        cb.addItem("Inside / below", "inside")
        cb.setToolTip("Outside: letters sit outside the shape (above an open path). "
                      "Inside: letters sit inside the shape (below an open path).")
        return cb

    @staticmethod
    def _path_align_combo():
        cb = QComboBox()
        cb.addItem("Left", "left")
        cb.addItem("Center", "center")
        cb.addItem("Right", "right")
        cb.setCurrentIndex(1)
        cb.setToolTip("Which part of the text sits at the position point on the path")
        return cb

    def _build_sidebar(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        # narrower than its contents? scroll sideways rather than clip
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setMinimumWidth(preferences.SIDEBAR_MIN_WIDTH)
        scroll.setMaximumWidth(preferences.SIDEBAR_MAX_WIDTH)
        scroll.setStyleSheet("QScrollArea { background: #edf0f5; border-left: 1px solid #d5dde7; }")
        inner = QWidget()
        inner.setObjectName("SidebarInner")
        inner.setStyleSheet("#SidebarInner { background: #edf0f5; }")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(10, 10, 10, 16)
        lay.setSpacing(10)
        lay.addWidget(self._build_document_card())
        lay.addWidget(self._build_shape_card())
        lay.addWidget(self._build_arrange_card())
        lay.addWidget(self._build_layers_card())
        lay.addWidget(self._build_cut_card())
        lay.addStretch(1)
        scroll.setWidget(inner)
        self.sidebar_scroll = scroll
        return scroll

    def _build_document_card(self):
        card, lay = self._card("Document")
        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        l1 = QLabel("Width"); l1.setObjectName("Muted")
        l2 = QLabel("Height"); l2.setObjectName("Muted")
        l3 = QLabel("Units"); l3.setObjectName("Muted")
        self.page_w = self._mm_spin(1, 100000, 1, 10, value=600)
        self.page_h = self._mm_spin(1, 100000, 1, 10, value=600)
        self.unit_combo = QComboBox()
        for key, label in SYSTEMS:
            self.unit_combo.addItem(label, key)
        grid.addWidget(l1, 0, 0)
        grid.addWidget(self.page_w, 0, 1, 1, 3)
        grid.addWidget(l2, 1, 0)
        grid.addWidget(self.page_h, 1, 1, 1, 3)
        grid.addWidget(l3, 2, 0)
        grid.addWidget(self.unit_combo, 2, 1, 1, 3)
        grid.setColumnStretch(1, 1)
        grid.setColumnMinimumWidth(0, 48)
        lay.addLayout(grid)
        self.units.register(self.page_w, 1, 100000, 1, 10, 600)
        self.units.register(self.page_h, 1, 100000, 1, 10, 600)
        self.grid_chk = QCheckBox("Show cutting grid")
        self.grid_chk.setChecked(True)
        lay.addWidget(self.grid_chk)
        snap_row = QHBoxLayout()
        snap_row.setSpacing(6)
        self.snap_chk = QCheckBox("Snap to nodes, guides && grid")
        self.snap_chk.setChecked(self.snap_on)
        self.snap_chk.setToolTip(
            "While drawing, moving and editing nodes, snap to other shapes' nodes, to "
            "guides and (when the grid is shown) to the 10 mm grid lines. Drag from a ruler "
            "to add a guide; drag a guide back onto the ruler to remove it.")
        self.clear_guides_btn = QPushButton("Clear guides")
        self.clear_guides_btn.setObjectName("Tiny")
        self.clear_guides_btn.setToolTip("Remove every guide from the page")
        self._no_focus(self.clear_guides_btn)
        snap_row.addWidget(self.snap_chk)
        snap_row.addStretch(1)
        snap_row.addWidget(self.clear_guides_btn)
        lay.addLayout(snap_row)
        return card

    def _build_shape_card(self):
        card, lay = self._card("Shape")
        self.shape_empty_lbl = self._muted("Nothing selected.\nPick a shape on the canvas, or choose a drawing tool on the left to create one.")
        lay.addWidget(self.shape_empty_lbl)

        self.tool_options_box = QWidget()
        tob = QVBoxLayout(self.tool_options_box)
        tob.setContentsMargins(0, 0, 0, 0)
        tob.setSpacing(6)
        tolbl = QLabel("TOOL OPTIONS")
        tolbl.setObjectName("SectionTitle")
        tob.addWidget(tolbl)

        self.rect_tool_box = QWidget()
        rtb = QGridLayout(self.rect_tool_box)
        rtb.setContentsMargins(0, 0, 0, 0)
        rtb.setHorizontalSpacing(6)
        rtb.setVerticalSpacing(6)
        self.rect_radius_chk = QCheckBox("Corner radius")
        self.rect_radius_chk.setToolTip(
            "Round the corners of newly drawn rectangles and squares")
        self.rect_radius_spin = self._mm_spin(0, 100000, 2, 0.5, value=5.0)
        self.units.register(self.rect_radius_spin, 0, 100000, 2, 0.5, 5.0)
        self.rect_radius_spin.setToolTip(
            "Corner radius for newly drawn rectangles and squares")
        self.rect_radius_spin.setEnabled(False)
        rtb.addWidget(self.rect_radius_chk, 0, 0)
        rtb.addWidget(self.rect_radius_spin, 0, 1)
        rtb.setColumnStretch(1, 1)
        tob.addWidget(self.rect_tool_box)

        self.polygon_tool_box = QWidget()
        ptb = QGridLayout(self.polygon_tool_box)
        ptb.setContentsMargins(0, 0, 0, 0)
        ptb.setHorizontalSpacing(6)
        ptb.setVerticalSpacing(6)
        plbl = QLabel("Sides")
        plbl.setObjectName("Muted")
        self.polygon_sides_spin = QSpinBox()
        self.polygon_sides_spin.setRange(3, 64)
        self.polygon_sides_spin.setValue(6)
        self.polygon_sides_spin.setToolTip("Number of sides for new polygons")
        ptb.addWidget(plbl, 0, 0)
        ptb.addWidget(self.polygon_sides_spin, 0, 1)
        ptb.setColumnStretch(1, 1)
        tob.addWidget(self.polygon_tool_box)

        self.star_tool_box = QWidget()
        stb = QGridLayout(self.star_tool_box)
        stb.setContentsMargins(0, 0, 0, 0)
        stb.setHorizontalSpacing(6)
        stb.setVerticalSpacing(6)
        splbl = QLabel("Points")
        splbl.setObjectName("Muted")
        self.star_points_spin = QSpinBox()
        self.star_points_spin.setRange(3, 64)
        self.star_points_spin.setValue(5)
        self.star_points_spin.setToolTip("Number of points for new stars")
        srlbl = QLabel("Inner radius")
        srlbl.setObjectName("Muted")
        self.star_inner_spin = QDoubleSpinBox()
        self.star_inner_spin.setRange(5, 95)
        self.star_inner_spin.setDecimals(0)
        self.star_inner_spin.setSingleStep(5)
        self.star_inner_spin.setSuffix(" %")
        self.star_inner_spin.setValue(50)
        self.star_inner_spin.setKeyboardTracking(False)
        self.star_inner_spin.setToolTip("Inner radius as a percentage of the outer radius")
        stb.addWidget(splbl, 0, 0)
        stb.addWidget(self.star_points_spin, 0, 1)
        stb.addWidget(srlbl, 1, 0)
        stb.addWidget(self.star_inner_spin, 1, 1)
        stb.setColumnStretch(1, 1)
        tob.addWidget(self.star_tool_box)

        self.pathtext_tool_box = QWidget()
        pttb = QGridLayout(self.pathtext_tool_box)
        pttb.setContentsMargins(0, 0, 0, 0)
        pttb.setHorizontalSpacing(6)
        pttb.setVerticalSpacing(6)
        self.pt_tool_side = self._path_side_combo()
        self.pt_tool_align = self._path_align_combo()
        for r, (text, w) in enumerate((("Side", self.pt_tool_side),
                                       ("Align", self.pt_tool_align))):
            lbl = QLabel(text)
            lbl.setObjectName("Muted")
            pttb.addWidget(lbl, r, 0)
            pttb.addWidget(w, r, 1)
        pttb.addWidget(self._muted(
            "Click a shape or path to put text on it. The click point sets "
            "where the text sits; drag the text later to slide it."), 2, 0, 1, 2)
        pttb.setColumnStretch(1, 1)
        tob.addWidget(self.pathtext_tool_box)

        self.eraser_tool_box = QWidget()
        etb = QGridLayout(self.eraser_tool_box)
        etb.setContentsMargins(0, 0, 0, 0)
        etb.setHorizontalSpacing(6)
        elbl = QLabel("Eraser size")
        elbl.setObjectName("Muted")
        self.eraser_size_spin = self._mm_spin(0.1, 500, 2, 0.5, value=4.0)
        self.units.register(self.eraser_size_spin, 0.1, 500, 2, 0.5, 4.0)
        self.eraser_size_spin.setToolTip("Width of the eraser brush")
        etb.addWidget(elbl, 0, 0)
        etb.addWidget(self.eraser_size_spin, 0, 1)
        etb.setColumnStretch(1, 1)
        tob.addWidget(self.eraser_tool_box)
        self._build_trace_options(tob)
        self.tool_options_box.setVisible(False)
        lay.addWidget(self.tool_options_box)

        self.shape_box = QWidget()
        vb = QVBoxLayout(self.shape_box)
        vb.setContentsMargins(0, 0, 0, 0)
        vb.setSpacing(8)

        # geometry
        geo = QGridLayout()
        geo.setHorizontalSpacing(6)
        geo.setVerticalSpacing(6)
        self.spin_x = self._mm_spin(-100000, 100000, 2, 1.0)
        self.spin_y = self._mm_spin(-100000, 100000, 2, 1.0, cls=DownwardSpinBox)
        self.spin_y.setToolTip("Top edge position — Up moves the selection up the page, "
                               "Down moves it down")
        self.spin_w = self._mm_spin(0.01, 100000, 2, 1.0)
        self.spin_h = self._mm_spin(0.01, 100000, 2, 1.0)
        self.units.register(self.spin_x, -100000, 100000, 2, 1.0)
        self.units.register(self.spin_y, -100000, 100000, 2, 1.0)
        self.units.register(self.spin_w, 0.01, 100000, 2, 1.0)
        self.units.register(self.spin_h, 0.01, 100000, 2, 1.0)
        for i, (text, sp) in enumerate((("X", self.spin_x), ("Y", self.spin_y), ("W", self.spin_w), ("H", self.spin_h))):
            lbl = QLabel(text)
            lbl.setObjectName("Muted")
            geo.addWidget(lbl, i // 2, (i % 2) * 2)
            geo.addWidget(sp, i // 2, (i % 2) * 2 + 1)
        geo.setColumnStretch(1, 1)
        geo.setColumnStretch(3, 1)
        vb.addLayout(geo)

        self.corner_box = QWidget()
        cb = QHBoxLayout(self.corner_box)
        cb.setContentsMargins(0, 0, 0, 0)
        cb.setSpacing(6)
        self.corner_radius_chk = QCheckBox("Corner radius")
        self.corner_radius_chk.setToolTip(
            "Turn rounded corners on or off for the selected rectangle")
        self.corner_radius_spin = self._mm_spin(0, 100000, 2, 0.5, value=5.0)
        self.units.register(self.corner_radius_spin, 0, 100000, 2, 0.5, 5.0)
        self.corner_radius_spin.setToolTip(
            "Corner radius (maximum is half the shorter side); "
            "drag the corner dots on the canvas to adjust interactively")
        self.corner_radius_spin.setEnabled(False)
        cb.addWidget(self.corner_radius_chk)
        cb.addStretch(1)
        cb.addWidget(self.corner_radius_spin)
        vb.addWidget(self.corner_box)

        self.poly_box = QWidget()
        pb = QGridLayout(self.poly_box)
        pb.setContentsMargins(0, 0, 0, 0)
        pb.setHorizontalSpacing(6)
        pb.setVerticalSpacing(6)
        self.poly_count_lbl = QLabel("Sides")
        self.poly_count_lbl.setObjectName("Muted")
        self.poly_count_spin = QSpinBox()
        self.poly_count_spin.setRange(3, 64)
        self.poly_count_spin.setValue(6)
        self.poly_ratio_lbl = QLabel("Inner radius")
        self.poly_ratio_lbl.setObjectName("Muted")
        self.poly_ratio_spin = QDoubleSpinBox()
        self.poly_ratio_spin.setRange(5, 95)
        self.poly_ratio_spin.setDecimals(0)
        self.poly_ratio_spin.setSingleStep(5)
        self.poly_ratio_spin.setSuffix(" %")
        self.poly_ratio_spin.setValue(50)
        self.poly_ratio_spin.setKeyboardTracking(False)
        pb.addWidget(self.poly_count_lbl, 0, 0)
        pb.addWidget(self.poly_count_spin, 0, 1)
        pb.addWidget(self.poly_ratio_lbl, 1, 0)
        pb.addWidget(self.poly_ratio_spin, 1, 1)
        pb.setColumnStretch(1, 1)
        vb.addWidget(self.poly_box)

        self.proportional_chk = QCheckBox("Proportional")
        self.proportional_chk.setChecked(self.proportional)
        self.proportional_chk.setToolTip(
            "Keep width and height in proportion when resizing with handles or the W/H fields")
        vb.addWidget(self.proportional_chk)
        self.sel_size_lbl = QLabel("")
        self.sel_size_lbl.setObjectName("Stat")
        self.sel_size_lbl.setToolTip("Bounding-box size of the current selection")
        vb.addWidget(self.sel_size_lbl)

        # appearance
        app = QGridLayout()
        app.setHorizontalSpacing(6)
        app.setVerticalSpacing(6)
        self.fill_chk = QCheckBox("Fill")
        self.fill_btn = ColorButton(default="#c7d2fe")
        self.stroke_chk = QCheckBox("Stroke")
        self.stroke_btn = ColorButton(default="#1e293b")
        self.stroke_w = self._mm_spin(0.05, 100, 2, 0.05, value=0.3)
        self.units.register(self.stroke_w, 0.05, 100, 2, 0.05, 0.3)
        self.stroke_w.setToolTip("Stroke width")
        app.addWidget(self.fill_chk, 0, 0)
        app.addWidget(self.fill_btn, 0, 1)
        app.addWidget(self.stroke_chk, 1, 0)
        app.addWidget(self.stroke_btn, 1, 1)
        app.addWidget(self.stroke_w, 1, 2)
        app.setColumnStretch(2, 1)
        vb.addLayout(app)

        # text properties
        self.text_box = QWidget()
        tb = QVBoxLayout(self.text_box)
        tb.setContentsMargins(0, 2, 0, 0)
        tb.setSpacing(6)
        tlbl = QLabel("TEXT")
        tlbl.setObjectName("SectionTitle")
        tb.addWidget(tlbl)
        self.text_edit = QPlainTextEdit()
        self.text_edit.setFixedHeight(58)
        self.text_edit.setTabChangesFocus(True)
        self.text_edit.setPlaceholderText("Type your text…")
        self.text_edit.installEventFilter(self)
        tb.addWidget(self.text_edit)
        tg = QGridLayout()
        tg.setHorizontalSpacing(6)
        tg.setVerticalSpacing(6)
        flbl = QLabel("Font"); flbl.setObjectName("Muted")
        self.font_combo = QComboBox()
        self.font_combo.setMaxVisibleItems(20)
        self.font_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.font_combo.setMinimumContentsLength(14)
        for f in self.fonts:
            self.font_combo.addItem(f["label"], f["id"])
        if not self.fonts:
            self.font_combo.addItem("No fonts found", None)
            self.font_combo.setEnabled(False)
        tg.addWidget(flbl, 0, 0)
        tg.addWidget(self.font_combo, 0, 1, 1, 3)
        slbl = QLabel("Size"); slbl.setObjectName("Muted")
        klbl = QLabel("Spacing"); klbl.setObjectName("Muted")
        wlbl = QLabel("Width"); wlbl.setObjectName("Muted")
        self.size_spin = self._mm_spin(1, 3000, 1, 1.0, value=25.4)
        self.tracking_spin = self._mm_spin(-50, 500, 2, 0.1, value=0.0)
        self.tracking_spin.setToolTip("Extra space between characters (tracking)")
        self.width_spin = QDoubleSpinBox()
        self.width_spin.setRange(10, 500)
        self.width_spin.setDecimals(0)
        self.width_spin.setSingleStep(5)
        self.width_spin.setSuffix(" %")
        self.width_spin.setValue(100)
        self.width_spin.setKeyboardTracking(False)
        self.width_spin.setMinimumWidth(72)
        self.width_spin.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.width_spin.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.width_spin.setToolTip("Character width as a percentage of normal")
        self.units.register(self.size_spin, 1, 3000, 1, 1.0, 25.4)
        self.units.register(self.tracking_spin, -50, 500, 2, 0.1, 0.0)
        tg.addWidget(slbl, 1, 0)
        tg.addWidget(self.size_spin, 1, 1)
        tg.addWidget(klbl, 1, 2)
        tg.addWidget(self.tracking_spin, 1, 3)
        tg.addWidget(wlbl, 2, 0)
        tg.addWidget(self.width_spin, 2, 1)
        tg.setColumnStretch(1, 1)
        tg.setColumnStretch(3, 1)
        tb.addLayout(tg)
        style_row = QHBoxLayout()
        style_row.setSpacing(10)
        self.bold_chk = QCheckBox("Bold")
        self.italic_chk = QCheckBox("Italic")
        self.underline_chk = QCheckBox("Underline")
        for chk in (self.bold_chk, self.italic_chk, self.underline_chk):
            style_row.addWidget(chk)
        style_row.addStretch(1)
        tb.addLayout(style_row)
        case_row = QHBoxLayout()
        case_row.setSpacing(6)
        clbl = QLabel("Case"); clbl.setObjectName("Muted")
        case_row.addWidget(clbl)
        self.case_buttons = {}
        for mode, label, tip in (("upper", "UPPER", "Change the text to UPPER CASE"),
                                 ("lower", "lower", "Change the text to lower case"),
                                 ("title", "Title", "Capitalise Each Word")):
            b = QPushButton(label)
            b.setObjectName("Tiny")
            b.setToolTip(tip)
            self._no_focus(b)
            b.clicked.connect(lambda checked=False, m=mode: self.change_case(m))
            self.case_buttons[mode] = b
            case_row.addWidget(b)
        case_row.addStretch(1)
        self.reset_kern_btn = QPushButton("Reset kerning")
        self.reset_kern_btn.setObjectName("Tiny")
        self.reset_kern_btn.setToolTip(
            "Remove manual kerning. With the Text tool, drag the small squares under the "
            "characters to adjust the space before each one.")
        self._no_focus(self.reset_kern_btn)
        self.reset_kern_btn.clicked.connect(self.reset_kerning)
        case_row.addWidget(self.reset_kern_btn)
        tb.addLayout(case_row)
        self.paragraph_box = QWidget()
        pgl = QGridLayout(self.paragraph_box)
        pgl.setContentsMargins(0, 0, 0, 0)
        pgl.setHorizontalSpacing(6)
        pgl.setVerticalSpacing(6)
        albl = QLabel("Align"); albl.setObjectName("Muted")
        self.text_align_combo = QComboBox()
        for label, value in (("Left", "left"), ("Center", "center"), ("Right", "right"),
                             ("Justify", "justify")):
            self.text_align_combo.addItem(label, value)
        self.text_align_combo.setToolTip("Line alignment for multi-line and block text")
        bwl = QLabel("Block"); bwl.setObjectName("Muted")
        self.block_width_spin = self._mm_spin(0, 100000, 1, 5.0, value=0.0)
        self.units.register(self.block_width_spin, 0, 100000, 1, 5.0, 0.0)
        self.block_width_spin.setSpecialValueText("Off")
        self.block_width_spin.setToolTip(
            "Block text: wrap lines to this width (Off = break lines only where you press "
            "Enter). Drag a box with the Text tool to create block text.")
        self.vertical_chk = QCheckBox("Vertical")
        self.vertical_chk.setToolTip("Stack the characters top to bottom")
        pgl.addWidget(albl, 0, 0)
        pgl.addWidget(self.text_align_combo, 0, 1)
        pgl.addWidget(bwl, 0, 2)
        pgl.addWidget(self.block_width_spin, 0, 3)
        pgl.addWidget(self.vertical_chk, 1, 0, 1, 4)
        pgl.setColumnStretch(1, 1)
        pgl.setColumnStretch(3, 1)
        tb.addWidget(self.paragraph_box)

        # path text (text on a path / inside a shape)
        self.path_text_box = QWidget()
        ptb2 = QVBoxLayout(self.path_text_box)
        ptb2.setContentsMargins(0, 4, 0, 0)
        ptb2.setSpacing(6)
        ptl = QLabel("PATH TEXT")
        ptl.setObjectName("SectionTitle")
        ptb2.addWidget(ptl)
        pg = QGridLayout()
        pg.setHorizontalSpacing(6)
        pg.setVerticalSpacing(6)
        self.pt_side_combo = self._path_side_combo()
        self.pt_align_combo = self._path_align_combo()
        self.pt_pos_spin = QDoubleSpinBox()
        self.pt_pos_spin.setRange(0, 100)
        self.pt_pos_spin.setDecimals(1)
        self.pt_pos_spin.setSingleStep(1.0)
        self.pt_pos_spin.setSuffix(" %")
        self.pt_pos_spin.setKeyboardTracking(False)
        self.pt_pos_spin.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.pt_pos_spin.setToolTip(
            "Where the text sits along the path (percent of the path length); "
            "you can also drag the ◆ handle or the text itself on the canvas")
        self.pt_offset_spin = self._mm_spin(-1000, 1000, 2, 0.5, value=0.0)
        self.units.register(self.pt_offset_spin, -1000, 1000, 2, 0.5, 0.0)
        self.pt_offset_spin.setToolTip("Distance between the path and the text")
        self.pt_radius_spin = self._mm_spin(1, 100000, 1, 1.0, value=50.0)
        self.units.register(self.pt_radius_spin, 1, 100000, 1, 1.0, 50.0)
        self.pt_radius_spin.setToolTip("Arc text radius — the top of the arc stays in place")
        self.pt_radius_lbl = QLabel("Radius")
        self.pt_radius_lbl.setObjectName("Muted")
        rows = (("Side", self.pt_side_combo, "Align", self.pt_align_combo),
                ("Position", self.pt_pos_spin, "Distance", self.pt_offset_spin))
        for r, (l1, w1, l2, w2) in enumerate(rows):
            a = QLabel(l1); a.setObjectName("Muted")
            b = QLabel(l2); b.setObjectName("Muted")
            pg.addWidget(a, r, 0)
            pg.addWidget(w1, r, 1)
            pg.addWidget(b, r, 2)
            pg.addWidget(w2, r, 3)
        pg.addWidget(self.pt_radius_lbl, 2, 0)
        pg.addWidget(self.pt_radius_spin, 2, 1)
        pg.setColumnStretch(1, 1)
        pg.setColumnStretch(3, 1)
        ptb2.addLayout(pg)
        prow = QHBoxLayout()
        prow.setSpacing(6)
        self.pt_flip_chk = QCheckBox("Flip")
        self.pt_flip_chk.setToolTip(
            "Reverse the reading direction — use it for text along the bottom of a "
            "circle or shape so it reads right way up")
        self.pt_detach_btn = QPushButton("Straighten")
        self.pt_detach_btn.setObjectName("Tiny")
        self.pt_detach_btn.setToolTip("Take the text off its path and make it straight again")
        self._no_focus(self.pt_detach_btn)
        self.pt_vertical_chk = QCheckBox("Vertical")
        self.pt_vertical_chk.setToolTip(
            "Stack upright characters along the path (Vertical Path Text)")
        prow.addWidget(self.pt_flip_chk)
        prow.addWidget(self.pt_vertical_chk)
        prow.addStretch(1)
        prow.addWidget(self.pt_detach_btn)
        ptb2.addLayout(prow)
        self.pt_info = self._muted(
            "Drag the ◆ handle on the path to slide the text along it.")
        ptb2.addWidget(self.pt_info)
        tb.addWidget(self.path_text_box)
        vb.addWidget(self.text_box)

        # node actions
        self.node_box = QWidget()
        nb = QVBoxLayout(self.node_box)
        nb.setContentsMargins(0, 2, 0, 0)
        nb.setSpacing(6)
        nlbl = QLabel("NODES")
        nlbl.setObjectName("SectionTitle")
        nb.addWidget(nlbl)
        ngrid = QGridLayout()
        ngrid.setHorizontalSpacing(3)
        ngrid.setVerticalSpacing(3)
        self.point_buttons = {}
        for i, (key, icon_name, label, tip, method, _needs) in enumerate(POINT_COMMANDS):
            b = self._icon_tool_button(icon_name, f"{label} — {tip}",
                                       lambda m=method: getattr(self, m)(), size=18)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setMinimumHeight(26)
            ngrid.addWidget(b, i // 6, i % 6)
            self.point_buttons[key] = b
        nb.addLayout(ngrid)
        self.btn_smooth = self.point_buttons["smooth"]
        self.btn_corner = self.point_buttons["cusp"]
        self.btn_del_node = self.point_buttons["delete-point"]
        self.node_info = self._muted("Drag anchors and handles. Double-click a segment to add a node.")
        nb.addWidget(self.node_info)
        vb.addWidget(self.node_box)

        lay.addWidget(self.shape_box)
        self._sync_shape_panel()
        return card

    def _build_arrange_card(self):
        card, lay = self._card("Arrange & Modify")
        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        self.arrange_buttons = {}
        ops = [
            ("weld", "Weld selected shapes into one outline (union)",
             lambda: self._apply_boolean("weld")),
            ("subtract", "Subtract: topmost selected shape minus the shapes below it",
             lambda: self._apply_boolean("subtract")),
            ("intersect", "Intersect: keep only the overlapping area of selected shapes",
             lambda: self._apply_boolean("intersect")),
            ("exclude", "Exclude: keep the areas covered by only one shape and cut away "
             "where they overlap", lambda: self._apply_boolean("exclude")),
            ("outline", "Outline / Offset: grow or shrink closed shapes by a distance",
             self.outline_selection),
            ("simplify", "Simplify: reduce nodes within a tolerance",
             self.simplify_selection),
            ("to-curves", "To Curves: convert selected text into editable vector curves",
             self.convert_selection_to_curves),
            ("break-apart", "Break Apart: split compound paths into separate shapes",
             self.break_apart),
            ("close-open", "Close / Open: toggle closed state of selected paths",
             self.toggle_closed),
            ("reverse", "Reverse: reverse the cut direction of selected paths",
             self.reverse_selection),
            ("text-path", "Text on Path: run the selected text along the outline of the "
             "other selected shape (select one text object and one shape)",
             self.fit_text_to_path),
            ("group", "Group (Ctrl+G): select, move and size the selected shapes as one",
             self.group_selection),
            ("ungroup", "Ungroup (Ctrl+Shift+G): split the selected groups back into "
             "separate shapes", self.ungroup_selection),
            ("shadow", "Shadow: add a drop or block (3-D) shadow behind the selection, "
             "cut as its own colour", self.add_shadow),
            ("step-repeat", "Step and Repeat: make a grid of copies, optionally numbering "
             "text automatically (serialize)", self.step_and_repeat),
            ("distort", "Distort: bend the selection with Arch, Bulge, Pinch, Wave, Flag or "
             "Perspective, previewed live", self.distort_selection),
            ("stripes", "Stripes: cut the selected shapes into parallel stripes",
             self.stripe_selection),
            ("rhinestone", "Rhinestone: lay out stones along / inside the selection as a "
             "template of holes to cut", self.rhinestone_selection),
            ("nest", "Nest: pack the selection (or all artwork) tightly across the roll "
             "width to save vinyl", self.nest_selection),
        ]
        for i, (icon_name, tip, slot) in enumerate(ops):
            b = self._icon_tool_button(icon_name, tip, slot, size=20)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setMinimumHeight(30)
            self.arrange_buttons[icon_name] = b
            grid.addWidget(b, i // 3, i % 3)
        for c in range(3):
            grid.setColumnStretch(c, 1)
        lay.addLayout(grid)

        handle_row = QHBoxLayout()
        handle_row.setSpacing(6)
        self.handle_mode_group = QButtonGroup(self)
        self.handle_mode_group.setExclusive(True)
        self.handle_default_btn = self._icon_tool_button(
            "handle-default",
            "Default handles: smooth node handles stay collinear and mirrored",
            lambda: self._set_handle_mode("default"), size=20)
        self.handle_independent_btn = self._icon_tool_button(
            "handle-independent",
            "Independent handles: move each handle on a node separately",
            lambda: self._set_handle_mode("independent"), size=20)
        for i, b in enumerate((self.handle_default_btn,
                               self.handle_independent_btn)):
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setMinimumHeight(30)
            self.handle_mode_group.addButton(b, i)
            handle_row.addWidget(b)
        self.handle_default_btn.setChecked(True)
        lay.addLayout(handle_row)

        sep = QFrame(); sep.setObjectName("Separator"); sep.setFixedHeight(1)
        lay.addWidget(sep)

        align_row = QHBoxLayout()
        align_row.setSpacing(3)
        self.align_buttons = {}
        align_icons = [
            ("align-left", "Align left edges", "left"),
            ("align-hcenter", "Align horizontal centres", "hcenter"),
            ("align-right", "Align right edges", "right"),
            ("align-top", "Align top edges", "top"),
            ("align-vcenter", "Align vertical centres", "vcenter"),
            ("align-bottom", "Align bottom edges", "bottom"),
            ("distribute-h", "Distribute horizontally: equal gaps between three or more "
             "shapes, left to right", "dist-h"),
            ("distribute-v", "Distribute vertically: equal gaps between three or more "
             "shapes, top to bottom", "dist-v"),
        ]
        for icon_name, tip, mode in align_icons:
            b = self._icon_tool_button(
                icon_name, tip, lambda m=mode: self.align_selection(m))
            self.align_buttons[mode] = b
            align_row.addWidget(b)
        align_row.addStretch(1)
        lay.addLayout(align_row)

        xform_row = QHBoxLayout()
        xform_row.setSpacing(3)
        self.transform_buttons = {}
        xforms = [
            ("flip-h", "Flip horizontally", self.flip_h),
            ("flip-v", "Flip vertically", self.flip_v),
            ("rot-ccw", "Rotate 90° counter-clockwise",
             lambda: self.rotate_selection(-90)),
            ("rot-cw", "Rotate 90° clockwise", lambda: self.rotate_selection(90)),
            ("front", "Bring to front", lambda: self.reorder_selection("front")),
            ("back", "Send to back", lambda: self.reorder_selection("back")),
        ]
        for icon_name, tip, slot in xforms:
            b = self._icon_tool_button(icon_name, tip, slot)
            self.transform_buttons[icon_name] = b
            xform_row.addWidget(b)
        xform_row.addStretch(1)
        center_btn = self._icon_tool_button(
            "center", "Center on page: move the selection to the centre of the media",
            self.center_on_page)
        self.transform_buttons["center"] = center_btn
        xform_row.addWidget(center_btn)
        lay.addLayout(xform_row)
        return card

    def _build_layers_card(self):
        card, lay = self._card("Layers")
        self.layers = QListWidget()
        self.layers.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.layers.setMinimumHeight(140)
        self.layers.setMaximumHeight(190)
        self.layers.setToolTip("Top of the list = front-most shape")
        lay.addWidget(self.layers)
        row = QHBoxLayout()
        row.setSpacing(3)
        buttons = [
            ("Top", "layer-top", "Move to top: bring the selected layers in front of "
             "everything else", self.move_layers_to_top),
            ("Up", "layer-up", "Move up one: bring the selected layer forward one step",
             lambda: self._move_layer(1)),
            ("Down", "layer-down", "Move down one: send the selected layer back one step",
             lambda: self._move_layer(-1)),
            ("Bottom", "layer-bottom", "Move to bottom: send the selected layers behind "
             "everything else", self.move_layers_to_bottom),
            ("Rename", "rename", "Rename the selected layer", self.rename_layer),
            ("Lock", "lock", "Lock / unlock the selected layers", self.toggle_lock_layers),
            ("Delete", "trash", "Delete the selected layers", self.delete_selected),
        ]
        self.layer_buttons = {}
        for name, icon_name, tip, slot in buttons:
            b = self._icon_tool_button(icon_name, tip, slot, size=18)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setMinimumHeight(28)
            row.addWidget(b)
            self.layer_buttons[name] = b
        lay.addLayout(row)
        return card

    def _build_cut_card(self):
        card, lay = self._card("Cut / Output")
        plbl = QLabel("Cutter / language"); plbl.setObjectName("Muted")
        lay.addWidget(plbl)
        self.profile_combo = QComboBox()
        for key, prof in cutters.PROFILES.items():
            self.profile_combo.addItem(prof["name"], key)
        lay.addWidget(self.profile_combo)
        self.make_default_chk = QCheckBox("Make Default")
        self.make_default_chk.setToolTip(
            "Save the selected cutter / language as the startup default for "
            "new windows and documents")
        lay.addWidget(self.make_default_chk)
        self.profile_note = self._muted("")
        lay.addWidget(self.profile_note)

        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        self.speed_spin = self._mm_spin(1, 60, 1, 1.0, suffix=" cm/s", value=25)
        self.force_spin = self._mm_spin(1, 38, 1, 1.0, suffix="", value=4)
        self.overcut_spin = self._mm_spin(0, 50, 2, 0.1, value=0.0)
        self.ox_spin = self._mm_spin(-10000, 10000, 2, 1.0, value=0.0)
        self.oy_spin = self._mm_spin(-10000, 10000, 2, 1.0, value=0.0)
        self.units.register(self.overcut_spin, 0, 50, 2, 0.1, 0.0)
        self.units.register(self.ox_spin, -10000, 10000, 2, 1.0, 0.0)
        self.units.register(self.oy_spin, -10000, 10000, 2, 1.0, 0.0)
        self.blade_spin = self._mm_spin(0, 5, 3, 0.05, value=0.0)
        self.units.register(self.blade_spin, 0, 5, 3, 0.05, 0.0)
        self.blade_spin.setSpecialValueText("Off")
        self.blade_spin.setToolTip(
            "Drag-knife blade offset compensation (typically 0.25 mm for a 45° blade, "
            "0.5 mm for 60°). Leave Off when the cutter compensates itself.")
        items = [
            ("Speed", self.speed_spin, "Force", self.force_spin),
            ("Overcut", self.overcut_spin, "Origin X", self.ox_spin),
            ("Origin Y", self.oy_spin, "Blade", self.blade_spin),
        ]
        for r, (l1, w1, l2, w2) in enumerate(items):
            a = QLabel(l1); a.setObjectName("Muted")
            grid.addWidget(a, r, 0)
            grid.addWidget(w1, r, 1)
            if w2 is not None:
                b = QLabel(l2); b.setObjectName("Muted")
                grid.addWidget(b, r, 2)
                grid.addWidget(w2, r, 3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        lay.addLayout(grid)

        self.sort_chk = QCheckBox("Sort contours (shortest travel)")
        self.sort_chk.setChecked(True)
        self.unify_chk = QCheckBox("Unify cut direction (holes opposite)")
        self.unify_chk.setChecked(True)
        self.color_chk = QCheckBox("Separate passes by colour")
        self.color_chk.setToolTip(
            "Groups contours into one pass per cut colour (fill colour, or stroke colour when "
            "there is no fill). HP-GL output selects the matching pen (SP), G-code pauses with M0 "
            "between passes so the vinyl or pen can be changed.")
        lay.addWidget(self.sort_chk)
        lay.addWidget(self.unify_chk)
        lay.addWidget(self.color_chk)

        weed_title = QLabel("WEEDING & PASSES")
        weed_title.setObjectName("SectionTitle")
        lay.addWidget(weed_title)
        wg = QGridLayout()
        wg.setHorizontalSpacing(6)
        wg.setVerticalSpacing(6)
        self.weed_border_chk = QCheckBox("Weed border")
        self.weed_border_chk.setToolTip(
            "Cut a rectangle around the artwork (per colour when separating passes) "
            "so the waste vinyl peels away cleanly")
        self.weed_margin_spin = self._mm_spin(0, 500, 2, 0.5, value=5.0)
        self.units.register(self.weed_margin_spin, 0, 500, 2, 0.5, 5.0)
        self.weed_margin_spin.setToolTip("Distance between the artwork and the weed border")
        self.weed_h_chk = QCheckBox("Horizontal weed lines")
        self.weed_h_chk.setToolTip(
            "Cut lines between rows of text or objects wherever a line can run right "
            "across the job without touching the artwork")
        self.weed_v_chk = QCheckBox("Vertical weed lines")
        self.weed_v_chk.setToolTip(
            "Cut lines between characters or objects wherever a line can run from top "
            "to bottom without touching the artwork")
        plbl = QLabel("Passes"); plbl.setObjectName("Muted")
        self.passes_spin = QSpinBox()
        self.passes_spin.setRange(1, 10)
        self.passes_spin.setValue(1)
        self.passes_spin.setToolTip(
            "Cut every contour this many times — for thick or hard media "
            "that won't cut through in one pass")
        wg.addWidget(self.weed_border_chk, 0, 0)
        wg.addWidget(self.weed_margin_spin, 0, 1)
        wg.addWidget(self.weed_h_chk, 1, 0, 1, 2)
        wg.addWidget(self.weed_v_chk, 2, 0, 1, 2)
        wg.addWidget(plbl, 3, 0)
        wg.addWidget(self.passes_spin, 3, 1)
        wg.setColumnStretch(1, 1)
        lay.addLayout(wg)

        self.cutter_preview_btn = QPushButton(" Cutter preview / Production Manager…")
        self.cutter_preview_btn.setIcon(make_icon("preview"))
        self.cutter_preview_btn.setToolTip(
            "Preview and lay out the job on the cutter substrate: media size, "
            "poll size from cutter, rotate, mirror, scale, position and copies")
        self.cutter_preview_btn.setCursor(Qt.PointingHandCursor)
        self._no_focus(self.cutter_preview_btn)
        lay.addWidget(self.cutter_preview_btn)

        self.preview_btn = QPushButton(" Toolpath preview")
        self.preview_btn.setCheckable(True)
        self.preview_btn.setIcon(make_icon("preview"))
        self.preview_btn.setToolTip("Overlay the computed cut order, direction and travel moves on the canvas")
        self.preview_btn.setCursor(Qt.PointingHandCursor)
        self._no_focus(self.preview_btn)
        lay.addWidget(self.preview_btn)
        self.preview_stats = self._muted("Turn on preview to inspect cut order and travel.")
        self.preview_stats.setObjectName("Stat")
        self.preview_stats.setWordWrap(True)
        lay.addWidget(self.preview_stats)

        self.save_cut_btn = QPushButton("Save cutter file…")
        self.save_cut_btn.setToolTip("Write the plotter / G-code file to disk")
        self.save_cut_btn.setCursor(Qt.PointingHandCursor)
        self._no_focus(self.save_cut_btn)
        lay.addWidget(self.save_cut_btn)

        sep = QFrame(); sep.setObjectName("Separator"); sep.setFixedHeight(1)
        lay.addWidget(sep)
        send_title = QLabel("SEND TO CUTTER (USB / SERIAL)")
        send_title.setObjectName("SectionTitle")
        lay.addWidget(send_title)

        port_row = QHBoxLayout()
        port_row.setSpacing(6)
        self.port_combo = QComboBox()
        self.port_combo.setEditable(True)
        self.port_combo.setMinimumWidth(150)
        line_edit = self.port_combo.lineEdit()
        if line_edit is not None:
            line_edit.setPlaceholderText("/dev/ttyUSB0 or COM3")
        port_row.addWidget(self.port_combo, 1)
        self.scan_btn = QPushButton("Scan")
        self.scan_btn.setObjectName("Tiny")
        self.scan_btn.setToolTip("Scan for USB / serial ports")
        self._no_focus(self.scan_btn)
        port_row.addWidget(self.scan_btn)
        lay.addLayout(port_row)
        self.show_all_ports_chk = QCheckBox("Show all ports")
        self.show_all_ports_chk.setToolTip(
            "Include built-in and legacy serial ports (for example COM1 or "
            "/dev/ttyS0) in the list. USB adapters such as Keyspan, FTDI, "
            "Prolific or CH340 are always shown first.")
        self.show_all_ports_chk.toggled.connect(lambda checked: self.refresh_ports())
        lay.addWidget(self.show_all_ports_chk)

        sg = QGridLayout()
        sg.setHorizontalSpacing(6)
        sg.setVerticalSpacing(6)
        blbl = QLabel("Baud"); blbl.setObjectName("Muted")
        dblbl = QLabel("Data bits"); dblbl.setObjectName("Muted")
        plbl = QLabel("Parity"); plbl.setObjectName("Muted")
        slbl = QLabel("Stop bits"); slbl.setObjectName("Muted")
        glbl = QLabel("Flow"); glbl.setObjectName("Muted")
        self.baud_combo = QComboBox()
        for b in serial_send.BAUD_RATES:
            self.baud_combo.addItem(str(b), b)
        self.flow_combo = QComboBox()
        for val, label in FLOW_LABELS:
            self.flow_combo.addItem(label, val)
        self.data_bits_combo = QComboBox()
        for bits in serial_send.DATA_BITS:
            self.data_bits_combo.addItem(str(bits), bits)
        self.parity_combo = QComboBox()
        for val, label in PARITY_LABELS:
            self.parity_combo.addItem(label, val)
        self.stop_bits_combo = QComboBox()
        for bits in serial_send.STOP_BITS:
            self.stop_bits_combo.addItem(str(bits), bits)
        sg.addWidget(blbl, 0, 0)
        sg.addWidget(self.baud_combo, 0, 1)
        sg.addWidget(dblbl, 0, 2)
        sg.addWidget(self.data_bits_combo, 0, 3)
        sg.addWidget(plbl, 1, 0)
        sg.addWidget(self.parity_combo, 1, 1)
        sg.addWidget(slbl, 1, 2)
        sg.addWidget(self.stop_bits_combo, 1, 3)
        sg.addWidget(glbl, 2, 0)
        sg.addWidget(self.flow_combo, 2, 1, 1, 3)
        sg.setColumnStretch(1, 1)
        sg.setColumnStretch(3, 1)
        lay.addLayout(sg)

        self.send_btn = QPushButton(" Send to cutter")
        self.send_btn.setObjectName("Accent")
        self.send_btn.setIcon(make_icon("send", color="#ffffff"))
        self.send_btn.setToolTip("Send the cutter file directly to the selected USB / serial port")
        self.send_btn.setCursor(Qt.PointingHandCursor)
        self.send_btn.setMinimumHeight(30)
        self._no_focus(self.send_btn)
        lay.addWidget(self.send_btn)
        self.send_progress = QProgressBar()
        self.send_progress.setVisible(False)
        lay.addWidget(self.send_progress)
        return card

    # ==================================================================
    # actions & signals
    # ==================================================================
    def _action(self, name, shortcut, slot):
        act = QAction(name, self)
        if shortcut:
            act.setShortcut(QKeySequence(shortcut))
        act.triggered.connect(slot)
        self.addAction(act)
        return act

    def _build_actions(self):
        self._action("New", "Ctrl+N", self.new_document)
        self._action("Open", "Ctrl+O", self.open_project)
        self._action("Save", "Ctrl+S", self.save_project)
        self._action("Save As", "Ctrl+Shift+S", lambda: self.save_project(save_as=True))
        self._action("Undo", "Ctrl+Z", self.undo)
        self._action("Redo", "Ctrl+Shift+Z", self.redo)
        self._action("Redo Alt", "Ctrl+Y", self.redo)
        # Single-letter shortcuts (tools, F to fit) live on the canvas so that
        # typing in the text editor is never intercepted.

    def _connect_signals(self):
        self.page_w.valueChanged.connect(lambda v: self._on_page_changed("w", self.units.mm(self.page_w)))
        self.page_h.valueChanged.connect(lambda v: self._on_page_changed("h", self.units.mm(self.page_h)))
        self.unit_combo.currentIndexChanged.connect(self._on_units_changed)
        self.grid_chk.toggled.connect(self._on_grid_toggled)
        self.snap_chk.toggled.connect(self._on_snap_toggled)
        self.clear_guides_btn.clicked.connect(self.clear_guides)
        self.proportional_chk.toggled.connect(self._on_proportional_toggled)

        self.spin_x.valueChanged.connect(lambda v: self._on_geom_edited("x"))
        self.spin_y.valueChanged.connect(lambda v: self._on_geom_edited("y"))
        self.spin_w.valueChanged.connect(lambda v: self._on_geom_edited("w"))
        self.spin_h.valueChanged.connect(lambda v: self._on_geom_edited("h"))
        self.rect_radius_chk.toggled.connect(self._on_rect_rounding_toggled)
        self.corner_radius_chk.toggled.connect(self._on_corner_rounding_toggled)
        self.corner_radius_spin.valueChanged.connect(lambda v: self._on_corner_radius_edited())
        self.poly_count_spin.valueChanged.connect(lambda v: self._on_poly_shape_changed())
        self.poly_ratio_spin.valueChanged.connect(lambda v: self._on_poly_shape_changed())
        self.fill_chk.toggled.connect(self._on_fill_toggled)
        self.fill_btn.clicked.connect(self._on_fill_color)
        self.stroke_chk.toggled.connect(self._on_stroke_toggled)
        self.stroke_btn.clicked.connect(self._on_stroke_color)
        self.stroke_w.valueChanged.connect(
            lambda v: self._on_stroke_width(self.units.mm(self.stroke_w)))

        self.text_edit.textChanged.connect(self._on_text_edited)
        self.font_combo.currentIndexChanged.connect(self._on_text_prop_changed)
        self.size_spin.valueChanged.connect(self._on_text_prop_changed)
        self.tracking_spin.valueChanged.connect(self._on_text_prop_changed)
        self.width_spin.valueChanged.connect(self._on_text_prop_changed)
        self.bold_chk.toggled.connect(self._on_text_prop_changed)
        self.italic_chk.toggled.connect(self._on_text_prop_changed)
        self.underline_chk.toggled.connect(self._on_text_prop_changed)
        self.pt_side_combo.currentIndexChanged.connect(self._on_path_text_prop_changed)
        self.pt_align_combo.currentIndexChanged.connect(self._on_path_text_prop_changed)
        self.pt_pos_spin.valueChanged.connect(self._on_path_text_prop_changed)
        self.pt_offset_spin.valueChanged.connect(self._on_path_text_prop_changed)
        self.pt_flip_chk.toggled.connect(self._on_path_text_prop_changed)
        self.pt_vertical_chk.toggled.connect(self._on_path_text_prop_changed)
        self.pt_radius_spin.valueChanged.connect(self._on_path_text_prop_changed)
        self.pt_detach_btn.clicked.connect(self.detach_path_text)
        self.text_align_combo.currentIndexChanged.connect(self._on_paragraph_changed)
        self.block_width_spin.valueChanged.connect(self._on_paragraph_changed)
        self.vertical_chk.toggled.connect(self._on_paragraph_changed)

        self.layers.itemSelectionChanged.connect(self._on_layers_selection)
        self.layers.itemChanged.connect(self._on_layer_item_changed)
        self.layers.itemDoubleClicked.connect(lambda item: self.rename_layer())

        self.profile_combo.currentIndexChanged.connect(self._on_profile_changed)
        self.make_default_chk.toggled.connect(self._on_make_default_toggled)
        self.speed_spin.valueChanged.connect(lambda v: self._on_setting_edited("speed", float(v)))
        self.force_spin.valueChanged.connect(lambda v: self._on_setting_edited("force", float(v)))
        self.overcut_spin.valueChanged.connect(
            lambda v: self._on_setting_edited("overcut", self.units.mm(self.overcut_spin)))
        self.ox_spin.valueChanged.connect(
            lambda v: self._on_setting_edited("origin_x", self.units.mm(self.ox_spin)))
        self.oy_spin.valueChanged.connect(
            lambda v: self._on_setting_edited("origin_y", self.units.mm(self.oy_spin)))
        self.blade_spin.valueChanged.connect(
            lambda v: self._on_setting_edited("blade_offset", self.units.mm(self.blade_spin)))
        self.sort_chk.toggled.connect(lambda c: self._on_setting_edited("sort", bool(c)))
        self.unify_chk.toggled.connect(lambda c: self._on_setting_edited("unify", bool(c)))
        self.color_chk.toggled.connect(lambda c: self._on_setting_edited("by_color", bool(c)))
        self.weed_border_chk.toggled.connect(
            lambda c: self._on_setting_edited("weed_border", bool(c)))
        self.weed_margin_spin.valueChanged.connect(
            lambda v: self._on_setting_edited("weed_margin", self.units.mm(self.weed_margin_spin)))
        self.weed_h_chk.toggled.connect(lambda c: self._on_setting_edited("weed_lines_h", bool(c)))
        self.weed_v_chk.toggled.connect(lambda c: self._on_setting_edited("weed_lines_v", bool(c)))
        self.passes_spin.valueChanged.connect(
            lambda v: self._on_setting_edited("cut_passes", int(v)))
        self.cutter_preview_btn.clicked.connect(self.open_cutter_preview)
        self.preview_btn.toggled.connect(self.toggle_preview)
        self.save_cut_btn.clicked.connect(self.save_cutter_file)
        self.scan_btn.clicked.connect(lambda: self.refresh_ports())
        self.port_combo.currentTextChanged.connect(self._on_port_text)
        self.baud_combo.currentIndexChanged.connect(
            lambda i: self._on_combo_setting("baud", self.baud_combo, i, int))
        self.flow_combo.currentIndexChanged.connect(
            lambda i: self._on_combo_setting("flow", self.flow_combo, i))
        self.data_bits_combo.currentIndexChanged.connect(
            lambda i: self._on_combo_setting("data_bits", self.data_bits_combo, i, int))
        self.parity_combo.currentIndexChanged.connect(
            lambda i: self._on_combo_setting("parity", self.parity_combo, i))
        self.stop_bits_combo.currentIndexChanged.connect(
            lambda i: self._on_combo_setting("stop_bits", self.stop_bits_combo, i, float))
        self.send_btn.clicked.connect(self.send_to_cutter)

    # ==================================================================
    # basic state helpers
    # ==================================================================
    def shape_by_id(self, sid):
        for s in self.doc["shapes"]:
            if s["id"] == sid:
                return s
        return None

    def selected_shapes(self):
        ids = set(self.selection)
        return [s for s in self.doc["shapes"] if s["id"] in ids]

    def show_status(self, msg):
        self.hint_label.setText(msg)

    def set_status_override(self, text):
        self._status_override = text
        if text:
            self.hint_label.setText(text)
        else:
            self.hint_label.setText(TOOL_HINTS.get(self.tool, ""))

    def on_cursor_moved(self, x, y):
        u = self.units
        self.cursor_label.setText(
            f"X {u.display(x):.1f}   Y {u.display(y):.1f} {u.suffix().strip()}")

    def on_cursor_left(self):
        self.cursor_label.setText("X —   Y —")

    def set_tool(self, tool):
        if tool in SHAPE_TOOLS:
            self._shape_tool = tool
        if tool in TEXT_TOOLS:
            self._text_tool = tool
        if tool in PATH_EDIT_TOOLS:
            self._path_tool = tool
        if tool in TRACE_TOOLS:
            self._trace_tool = tool
        if tool == self.tool:
            self._sync_tool_buttons()
            return
        if self.tool == "pen" and self.canvas.pen is not None:
            self.canvas.finish_pen()
        self.tool = tool
        self.canvas.measurement = None
        if tool not in PATH_EDIT_TOOLS:
            self.sel_nodes = set()
        self._last_span = None
        self._sync_tool_buttons()
        self._status_override = None
        self.hint_label.setText(TOOL_HINTS.get(tool, ""))
        self._sync_shape_panel()
        self.canvas.update()
        self.canvas.setFocus(Qt.OtherFocusReason)

    def group_members(self, sid):
        """Ids of every shape in ``sid``'s group (just ``[sid]`` if ungrouped)."""
        sh = self.shape_by_id(sid)
        gid = sh.get("group") if sh else None
        if not gid:
            return [sid]
        return [s["id"] for s in self.doc["shapes"] if s.get("group") == gid]

    def set_selection(self, ids):
        wanted = set(ids)
        groups = {s.get("group") for s in self.doc["shapes"] if s["id"] in wanted} - {None}
        if groups:
            # Picking any member of a group picks the whole group.
            wanted |= {s["id"] for s in self.doc["shapes"] if s.get("group") in groups}
        self.selection = [s["id"] for s in self.doc["shapes"] if s["id"] in wanted]
        allowed = set(self.selection)
        self.sel_nodes = {n for n in self.sel_nodes if n[0] in allowed}
        self._text_undo_pushed = False
        if self.text_timer.isActive():
            self.text_timer.stop()
        self._sync_shape_panel()
        self._sync_layers()
        self._update_sel_label()
        self.canvas.update()
        if any(bitmaps.is_image(s) for s in self.selected_shapes()):
            self._queue_pcut_preview()

    def _prune_selection(self):
        ids = {s["id"] for s in self.doc["shapes"]}
        self.selection = [i for i in self.selection if i in ids]
        self.sel_nodes = {n for n in self.sel_nodes if n[0] in ids}

    def _update_sel_label(self):
        shapes = self.selected_shapes()
        if not shapes:
            txt = "No selection"
            if self.preview_on and self.toolpath:
                txt = f"{self.toolpath['stats']['contours']} cut contours"
            self.sel_label.setText(txt)
            return
        boxes = [model.subpaths_bbox(s.get("subpaths", [])) for s in shapes]
        boxes = [b for b in boxes if b]
        bb = ((min(b[0] for b in boxes), min(b[1] for b in boxes),
               max(b[2] for b in boxes), max(b[3] for b in boxes)) if boxes else None)
        if len(shapes) == 1:
            sh = shapes[0]
            if bb:
                self.sel_label.setText(
                    f"{sh.get('name', 'Shape')[:24]} · "
                    f"{self.units.label(bb[2] - bb[0], 1)} × {self.units.label(bb[3] - bb[1], 1)}")
            else:
                self.sel_label.setText(sh.get("name", "Shape"))
        else:
            if bb:
                self.sel_label.setText(
                    f"{len(shapes)} shapes · "
                    f"{self.units.label(bb[2] - bb[0], 1)} × {self.units.label(bb[3] - bb[1], 1)}")
            else:
                self.sel_label.setText(f"{len(shapes)} shapes selected")

    def _update_title(self):
        name = os.path.basename(self.current_path) if self.current_path else "Untitled"
        self.setWindowTitle(f"{APP_NAME} — {name}{' •' if self.dirty else ''}")

    def _update_undo_buttons(self):
        self.undo_btn.setEnabled(bool(self.undo_stack))
        self.redo_btn.setEnabled(bool(self.redo_stack))

    def doc_changed(self):
        """Called after any committed document change."""
        self.dirty = True
        self._prune_selection()
        self._sync_path_texts()
        if self.preview_on:
            self._refresh_preview()
        self._sync_shape_panel()
        self._sync_layers()
        self._update_title()
        self._update_sel_label()
        self._update_undo_buttons()
        self.canvas.update()

    def on_live_change(self):
        """Called continuously during drags / typing; lighter than doc_changed."""
        self.dirty = True
        self._sync_path_texts()
        if self.preview_on:
            self._refresh_preview()
        self._sync_shape_panel()
        self._update_title()
        self._update_sel_label()
        self.canvas.update()

    # ==================================================================
    # undo / redo
    # ==================================================================
    @staticmethod
    def _snap(doc):
        # pictures never change once placed, so undo snapshots leave them out
        return json.dumps({k: v for k, v in doc.items() if k != "images"},
                          separators=(",", ":"))

    def push_undo(self, clear_redo=True):
        snap = self._snap(self.doc)
        if not self.undo_stack or self.undo_stack[-1] != snap:
            self.undo_stack.append(snap)
            if len(self.undo_stack) > 80:
                self.undo_stack.pop(0)
        if clear_redo:
            self.redo_stack.clear()
        self._update_undo_buttons()

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append(self._snap(self.doc))
        self._restore(self.undo_stack.pop())
        self.show_status("Undo.")

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append(self._snap(self.doc))
        self._restore(self.redo_stack.pop())
        self.show_status("Redo.")

    def _restore(self, snap):
        images = self.doc.get("images")
        self.doc = json.loads(snap)
        if images:
            self.doc["images"] = images
        self.canvas.drag = None
        self.canvas.pen = None
        self._prune_selection()
        self._sync_document_panel()
        self._sync_cut_panel()
        self._sync_shape_panel()
        self._sync_layers()
        if self.preview_on:
            self._refresh_preview()
        self._update_title()
        self._update_sel_label()
        self._update_undo_buttons()
        self.canvas.update()

    # ==================================================================
    # panels sync
    # ==================================================================
    def _sync_shape_panel(self):
        prev = self.updating
        self.updating = True
        try:
            shapes = self.selected_shapes()
            n = len(shapes)
            editing_path_text = n == 1 and bool(shapes[0].get("path_text"))
            show_tool_opts = (self.tool in ("rect", "polygon", "star", "eraser") + TRACE_TOOLS
                              or (self.tool in PATH_TEXT_TOOLS and not editing_path_text))
            self.tool_options_box.setVisible(show_tool_opts)
            self.rect_tool_box.setVisible(self.tool == "rect")
            self.polygon_tool_box.setVisible(self.tool == "polygon")
            self.star_tool_box.setVisible(self.tool == "star")
            self.pathtext_tool_box.setVisible(self.tool in PATH_TEXT_TOOLS)
            self.eraser_tool_box.setVisible(self.tool == "eraser")
            self._sync_trace_options()
            self.shape_empty_lbl.setVisible(n == 0 and not show_tool_opts)
            # the new / selected shape's properties show under the tool options
            self.shape_box.setVisible(n > 0)
            self.node_box.setVisible(n > 0 and self.tool in POINT_TOOLS)
            if n == 0:
                self.sel_size_lbl.setText("")
                return
            boxes = [model.subpaths_bbox(s.get("subpaths", [])) for s in shapes]
            boxes = [b for b in boxes if b]
            single = shapes[0] if n == 1 else None
            if boxes:
                bb = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                      max(b[2] for b in boxes), max(b[3] for b in boxes))
                self.sel_size_lbl.setText(
                    f"Actual size: {self.units.label(bb[2] - bb[0], 1)} × "
                    f"{self.units.label(bb[3] - bb[1], 1)}")
                self.units.set_mm(self.spin_x, bb[0])
                self.units.set_mm(self.spin_y, bb[1])
                self.units.set_mm(self.spin_w, max(0.01, bb[2] - bb[0]))
                self.units.set_mm(self.spin_h, max(0.01, bb[3] - bb[1]))
            self.spin_x.setEnabled(True)
            self.spin_y.setEnabled(True)
            self.spin_w.setEnabled(n == 1)
            self.spin_h.setEnabled(n == 1)
            rep = shapes[0]
            fill_on = rep.get("fill") not in (None, "none", "")
            self.fill_chk.setChecked(fill_on)
            self.fill_btn.set_color(rep.get("fill") if fill_on else None)
            stroke = rep.get("stroke")
            sw = float(rep.get("stroke_width") or 0.0)
            stroke_on = stroke not in (None, "none", "") and sw > 0
            self.stroke_chk.setChecked(stroke_on)
            self.stroke_btn.set_color(stroke if stroke_on else None)
            self.units.set_mm(self.stroke_w, max(0.05, sw if sw > 0 else 0.3))

            is_text = single is not None and single.get("type") == "text"
            self.text_box.setVisible(is_text)
            is_rect = (single is not None and not is_text and not bitmaps.is_image(single)
                       and model.rect_corners(single.get("subpaths", [])) is not None)
            self.corner_box.setVisible(is_rect)
            if is_rect:
                radius = model.rect_corner_radius(single.get("subpaths", []))
                rounded = radius > 1e-6
                if rounded:
                    self._last_corner_radius = radius
                    self.units.set_mm(self.corner_radius_spin, radius)
                else:
                    fallback = self._last_corner_radius
                    self.units.set_mm(self.corner_radius_spin,
                                      fallback if fallback > 1e-6 else 5.0)
                self.corner_radius_chk.setChecked(rounded)
                self.corner_radius_spin.setEnabled(rounded)
            kind = single.get("shape_kind") if single is not None else None
            is_poly_shape = kind in ("polygon", "star")
            self.poly_box.setVisible(is_poly_shape)
            if is_poly_shape:
                is_star = kind == "star"
                self.poly_count_lbl.setText("Points" if is_star else "Sides")
                nodes = (single.get("subpaths") or [{}])[0].get("nodes", [])
                if is_star:
                    count = int(single.get("points", max(3, len(nodes) // 2)))
                    ratio = float(single.get("inner_ratio", 0.5))
                else:
                    count = int(single.get("sides", max(3, len(nodes))))
                    ratio = 0.5
                self.poly_count_spin.setValue(count)
                self.poly_ratio_lbl.setVisible(is_star)
                self.poly_ratio_spin.setVisible(is_star)
                if is_star:
                    self.poly_ratio_spin.setValue(max(5.0, min(95.0, ratio * 100.0)))
            if is_text:
                if self.text_edit.toPlainText() != single.get("text", "") and not self.text_edit.hasFocus():
                    self.text_edit.setPlainText(single.get("text", ""))
                idx = self.font_combo.findData(single.get("font"))
                if idx >= 0 and self.font_combo.currentIndex() != idx:
                    self.font_combo.setCurrentIndex(idx)
                self.units.set_mm(self.size_spin, float(single.get("size", 25.4)))
                self.units.set_mm(self.tracking_spin, float(single.get("tracking", 0.0)))
                self.width_spin.setValue(float(single.get("width", 1.0)) * 100.0)
                self.bold_chk.setChecked(bool(single.get("bold", False)))
                self.italic_chk.setChecked(bool(single.get("italic", False)))
                self.underline_chk.setChecked(bool(single.get("underline", False)))
            pt = single.get("path_text") if is_text else None
            self.path_text_box.setVisible(bool(pt))
            self.paragraph_box.setVisible(is_text and not pt)
            if is_text:
                self.reset_kern_btn.setEnabled(bool(single.get("kerning")))
            if is_text and not pt:
                self.text_align_combo.setCurrentIndex(
                    max(0, self.text_align_combo.findData(single.get("align", "left"))))
                self.units.set_mm(self.block_width_spin,
                                  float(single.get("block_width", 0.0) or 0.0))
                self.vertical_chk.setChecked(bool(single.get("vertical", False)))
            if pt:
                self.pt_side_combo.setCurrentIndex(
                    max(0, self.pt_side_combo.findData(pt.get("side", "outside"))))
                self.pt_align_combo.setCurrentIndex(
                    max(0, self.pt_align_combo.findData(pt.get("align", "center"))))
                self.pt_pos_spin.setValue(float(pt.get("start", 0.0)) * 100.0)
                self.units.set_mm(self.pt_offset_spin, float(pt.get("offset", 0.0)))
                self.pt_flip_chk.setChecked(bool(pt.get("flip", False)))
                self.pt_vertical_chk.setChecked(bool(pt.get("vertical", False)))
                arc = pt.get("arc")
                self.pt_radius_lbl.setVisible(bool(arc))
                self.pt_radius_spin.setVisible(bool(arc))
                if arc:
                    self.units.set_mm(self.pt_radius_spin, float(arc["r"]))
                src = self.shape_by_id(pt.get("source_id")) if pt.get("source_id") else None
                self.pt_info.setText(
                    f"On “{src.get('name', 'Shape')}”. Drag the ◆ handle or the text "
                    "to slide it; editing the shape reshapes the text." if src else
                    "Drag the ◆ handle or the text to slide it along its path.")
            has_nodes = bool(self.sel_nodes)
            for key, _icon, _label, _tip, _method, needs in POINT_COMMANDS:
                self.point_buttons[key].setEnabled(has_nodes or not needs)
            self.node_info.setText(
                f"{len(self.sel_nodes)} point(s) selected." if has_nodes
                else "Drag points and handles. Click a segment to select it; double-click "
                     "a segment to add a point.")
        finally:
            self.updating = prev

    def _sync_layers(self):
        prev_guard = getattr(self, "_layers_guard", False)
        self._layers_guard = True
        try:
            self.layers.blockSignals(True)
            self.layers.clear()
            for sh in reversed(self.doc["shapes"]):
                text = sh.get("name") or "Shape"
                if sh.get("group"):
                    text += "   · grouped"
                if sh.get("locked"):
                    text += "   · locked"
                if not sh.get("visible", True):
                    text += "   · hidden"
                item = QListWidgetItem(text)
                item.setData(Qt.UserRole, sh["id"])
                item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked if sh.get("visible", True) else Qt.Unchecked)
                self.layers.addItem(item)
                if sh["id"] in self.selection:
                    item.setSelected(True)
        finally:
            self.layers.blockSignals(False)
            self._layers_guard = prev_guard

    def _sync_document_panel(self):
        prev = self.updating
        self.updating = True
        try:
            page = self.doc["page"]
            self.units.set_mm(self.page_w, float(page["w"]))
            self.units.set_mm(self.page_h, float(page["h"]))
            uidx = self.unit_combo.findData(self.units.system)
            if uidx >= 0:
                self.unit_combo.setCurrentIndex(uidx)
            self.ruler_corner.setText(self.units.suffix().strip())
            self.grid_chk.setChecked(bool(self.grid_on))
        finally:
            self.updating = prev

    def _sync_cut_panel(self):
        prev = self.updating
        self.updating = True
        try:
            s = self.doc["settings"]
            key = s.get("profile", "hpgl")
            prof = cutters.get_profile(key)
            idx = self.profile_combo.findData(key)
            if idx >= 0:
                self.profile_combo.setCurrentIndex(idx)
            self.make_default_chk.setChecked(key == self.default_profile)
            self.profile_note.setText(prof["note"])
            sr, fr = prof["speed_range"], prof["force_range"]
            self.speed_spin.setRange(float(sr[0]), float(sr[1]))
            self.force_spin.setRange(float(fr[0]), float(fr[1]))
            self.speed_spin.setSuffix(" " + prof["speed_hint"])
            force_hint = prof.get("force_hint")
            self.force_spin.setSuffix((" " + force_hint) if force_hint else "")
            self.speed_spin.setValue(float(s.get("speed", 25)))
            self.force_spin.setValue(float(s.get("force", 4)))
            self.units.set_mm(self.overcut_spin, float(s.get("overcut", 0.0)))
            self.units.set_mm(self.ox_spin, float(s.get("origin_x", 0.0)))
            self.units.set_mm(self.oy_spin, float(s.get("origin_y", 0.0)))
            self.units.set_mm(self.blade_spin, float(s.get("blade_offset", 0.0) or 0.0))
            self.sort_chk.setChecked(bool(s.get("sort", True)))
            self.unify_chk.setChecked(bool(s.get("unify", True)))
            self.color_chk.setChecked(bool(s.get("by_color", False)))
            self.weed_border_chk.setChecked(bool(s.get("weed_border", False)))
            self.units.set_mm(self.weed_margin_spin, float(s.get("weed_margin", 5.0)))
            self.weed_h_chk.setChecked(bool(s.get("weed_lines_h", False)))
            self.weed_v_chk.setChecked(bool(s.get("weed_lines_v", False)))
            self.passes_spin.setValue(max(1, int(s.get("cut_passes", 1) or 1)))
            bidx = self.baud_combo.findData(int(s.get("baud", 9600)))
            self.baud_combo.setCurrentIndex(bidx if bidx >= 0 else 0)
            fidx = self.flow_combo.findData(s.get("flow", "none"))
            self.flow_combo.setCurrentIndex(fidx if fidx >= 0 else 0)
            didx = self.data_bits_combo.findData(int(s.get("data_bits", 8)))
            default_didx = self.data_bits_combo.findData(8)
            self.data_bits_combo.setCurrentIndex(didx if didx >= 0 else default_didx)
            pidx = self.parity_combo.findData(s.get("parity", "none"))
            self.parity_combo.setCurrentIndex(pidx if pidx >= 0 else 0)
            sbidx = self.stop_bits_combo.findData(float(s.get("stop_bits", 1)))
            self.stop_bits_combo.setCurrentIndex(sbidx if sbidx >= 0 else 0)
            if s.get("port") and self.port_combo.currentText() != s["port"]:
                self.port_combo.setEditText(s["port"])
            self.save_cut_btn.setText(f"Save cutter file (.{prof['ext']})…")
        finally:
            self.updating = prev

    # ==================================================================
    # document settings handlers
    # ==================================================================
    def _on_page_changed(self, which, value):
        if self.updating:
            return
        page = self.doc["page"]
        if abs(page[which] - float(value)) < 1e-9:
            return
        self.push_undo()
        page[which] = float(value)
        self.dirty = True
        if self.preview_on:
            self._refresh_preview()
        self._update_title()
        self._update_sel_label()
        self.canvas.update()

    def _on_grid_toggled(self, checked):
        if self.updating:
            return
        self.grid_on = bool(checked)
        self.canvas.update()
        self._save_preferences()

    def set_sidebar_width(self, width):
        """Resize the right panel (0 hides it); the canvas gets the rest."""
        width = preferences.sidebar_width_from({"sidebar_width": width})
        total = sum(self.splitter.sizes()) or max(self.splitter.width(), width + 400)
        self.splitter.setSizes([max(1, total - width), width])
        self.sidebar_width = width
        self.canvas.update()

    def _on_sidebar_resized(self, *_):
        sizes = self.splitter.sizes()
        if len(sizes) == 2:
            self.sidebar_width = int(sizes[1])
            self._sidebar_save_timer.start()
        self.canvas.update()

    def _on_snap_toggled(self, checked):
        self.snap_on = bool(checked)
        self._save_preferences()

    # ------------------------------------------------------------------
    # guides
    # ------------------------------------------------------------------
    def guides(self, axis):
        return list((self.doc.get("guides") or {}).get(axis) or [])

    def add_guide(self, axis, value):
        self.push_undo()
        g = self.doc.setdefault("guides", {"h": [], "v": []})
        g.setdefault(axis, []).append(float(value))
        self.doc_changed()
        u = self.units
        self.show_status(f"{'Horizontal' if axis == 'h' else 'Vertical'} guide at "
                         f"{u.label(float(value), 1)}. Drag it to move; drag it onto a ruler "
                         "to remove it.")

    def clear_guides(self):
        if not (self.guides("h") or self.guides("v")):
            return
        self.push_undo()
        self.doc["guides"] = {"h": [], "v": []}
        self.doc_changed()
        self.show_status("Guides cleared.")

    def _on_proportional_toggled(self, checked):
        if self.updating:
            return
        self.proportional = bool(checked)
        self._save_preferences()

    def _on_units_changed(self, idx=None):
        if self.updating:
            return
        idx = self.unit_combo.currentIndex() if idx is None else idx
        system = self.unit_combo.itemData(idx) if idx >= 0 else None
        if not system:
            return
        self.units.set_system(system)
        self._sync_document_panel()
        self._sync_shape_panel()
        self._sync_cut_panel()
        self._update_sel_label()
        self.on_cursor_left()
        self.ruler_corner.setText(self.units.suffix().strip())
        self.canvas.update()
        self.h_ruler.update()
        self.v_ruler.update()
        self._save_preferences()

    def _preferences_payload(self):
        settings = dict(self.doc.get("settings") or {})
        if hasattr(self, "port_combo"):
            settings["port"] = self.port_combo.currentText().strip()
        # The startup cutter default changes only when "Make Default" is set,
        # not merely because a project uses a different cutter.
        settings["profile"] = self.default_profile
        return preferences.build_preferences(
            settings, self.units.system, self.grid_on,
            self.proportional_chk.isChecked(), getattr(self, "snap_on", False),
            getattr(self, "sidebar_width", preferences.SIDEBAR_DEFAULT_WIDTH))

    def _save_preferences(self):
        """Persist current cutter/preview/UI choices as startup defaults."""
        try:
            self.prefs = self._preferences_payload()
            preferences.save_preferences(self.prefs)
        except Exception:
            pass

    def _apply_saved_preferences(self, doc):
        saved = preferences.load_preferences()
        preferences.apply_to_settings(doc["settings"], saved.get("settings"))
        return doc

    def _on_setting_edited(self, key, value):
        if self.updating:
            return
        s = self.doc["settings"]
        cur = s.get(key)
        if isinstance(value, float) and isinstance(cur, (int, float)) and abs(float(cur) - value) < 1e-9:
            return
        if cur == value:
            return
        self.push_undo()
        s[key] = value
        self._settings_changed()
        self._save_preferences()

    def _on_combo_setting(self, key, combo, idx, convert=None):
        """Store combo data without trying to convert an invalid Qt index."""
        if self.updating or idx < 0:
            return
        value = combo.itemData(idx)
        if value is None:
            return
        self._on_setting_edited(key, convert(value) if convert else value)

    def _settings_changed(self):
        self.dirty = True
        if self.preview_on:
            self._refresh_preview()
        self._update_title()
        self.canvas.update()

    def _on_profile_changed(self, idx):
        if self.updating:
            return
        key = self.profile_combo.itemData(idx)
        if not key or self.doc["settings"].get("profile") == key:
            return
        prof = cutters.get_profile(key)
        s = self.doc["settings"]
        old_prof = cutters.get_profile(s.get("profile", "hpgl"))
        old_left, old_right = cutters.profile_margins(old_prof)
        cur_left, cur_right = cutters.side_margins(s)
        self.push_undo()
        s["profile"] = key
        # Margins left on the previous profile defaults follow the new cutter;
        # custom left/right margins stay as the user set them.
        if s.get("media_margin_left") is None or abs(cur_left - old_left) < 1e-9:
            s["media_margin_left"] = None
        if s.get("media_margin_right") is None or abs(cur_right - old_right) < 1e-9:
            s["media_margin_right"] = None
        defaults = {"hpgl": (25.0, 4.0), "lynx_s60": (20.0, 80.0),
                    "roland": (25.0, 4.0), "graphtec": (20.0, 10.0),
                    "summa": (25.0, 4.0), "gcode": (1200.0, 0.0)}
        ds, df = defaults.get(key, (25.0, 4.0))
        sr, fr = prof["speed_range"], prof["force_range"]
        s["speed"] = float(min(max(ds, sr[0]), sr[1]))
        s["force"] = float(min(max(df, fr[0]), fr[1]))
        s.update(prof.get("serial_defaults", {}))
        self._sync_cut_panel()
        self._settings_changed()
        self._save_preferences()
        self.show_status(f"Cutter profile set to {prof['name']}.")

    def _on_make_default_toggled(self, checked):
        if self.updating:
            return
        key = self.doc["settings"].get("profile", "hpgl")
        prof = cutters.get_profile(key)
        if checked:
            self.default_profile = key
            self._save_preferences()
            self.show_status(f"{prof['name']} saved as the default cutter.")
            return
        if key == "hpgl":
            # Generic HP-GL is the built-in factory fallback and cannot be
            # unset; keep the checkbox reflecting that default.
            self.updating = True
            try:
                self.make_default_chk.setChecked(True)
            finally:
                self.updating = False
            self.show_status("Generic HP-GL is the factory default cutter.")
            return
        self.default_profile = "hpgl"
        self._save_preferences()
        self.show_status(
            f"{prof['name']} is no longer the default; reset to Generic HP-GL.")

    # ==================================================================
    # shape panel handlers
    # ==================================================================
    def _on_geom_edited(self, which):
        if self.updating:
            return
        shapes = self.selected_shapes()
        if not shapes:
            return
        boxes = [model.subpaths_bbox(s.get("subpaths", [])) for s in shapes]
        boxes = [b for b in boxes if b]
        if not boxes:
            return
        bb = (min(b[0] for b in boxes), min(b[1] for b in boxes),
              max(b[2] for b in boxes), max(b[3] for b in boxes))
        if which in ("x", "y"):
            target = (self.units.mm(self.spin_x) if which == "x"
                      else self.units.mm(self.spin_y))
            cur = bb[0] if which == "x" else bb[1]
            delta = target - cur
            if abs(delta) < 1e-7:
                return
            self.push_undo()
            dx, dy = (delta, 0.0) if which == "x" else (0.0, delta)
            for sh in shapes:
                model.translate_shape(sh, dx, dy)
            self.doc_changed()
        elif which in ("w", "h") and len(shapes) == 1:
            sh = shapes[0]
            old_w, old_h = bb[2] - bb[0], bb[3] - bb[1]
            if old_w < 1e-9 or old_h < 1e-9:
                return
            target = (self.units.mm(self.spin_w) if which == "w"
                      else self.units.mm(self.spin_h))
            proportional = self.proportional_chk.isChecked()
            if which == "w":
                sx = target / old_w
                sy = sx if proportional else 1.0
            else:
                sy = target / old_h
                sx = sy if proportional else 1.0
            if abs(sx - 1.0) < 1e-9 and abs(sy - 1.0) < 1e-9:
                return
            self.push_undo()
            self.bake_text_in_selection()
            sh = self.shape_by_id(sh["id"])
            if sh is None:
                return
            sh["subpaths"] = model.scale_subpaths(sh["subpaths"], sx, sy, bb[0], bb[1])
            self.doc_changed()
            if which == "w" or which == "h":
                self.show_status("Text was converted to curves so it can be scaled freely.") \
                    if any(s.get("name", "").endswith("(curves)") for s in shapes) else None

    def _on_rect_rounding_toggled(self, checked):
        self.rect_radius_spin.setEnabled(bool(checked))
        if checked and self.units.mm(self.rect_radius_spin) <= 1e-9:
            self.units.set_mm(self.rect_radius_spin, 5.0)

    def rect_default_radius(self):
        if not self.rect_radius_chk.isChecked():
            return 0.0
        return max(0.0, self.units.mm(self.rect_radius_spin))

    def polygon_default_sides(self):
        return int(self.polygon_sides_spin.value())

    def star_default_points(self):
        return int(self.star_points_spin.value())

    def star_default_inner_ratio(self):
        return float(self.star_inner_spin.value()) / 100.0

    @staticmethod
    def _rect_max_radius(corners):
        edge_lengths = [
            math.hypot(corners[(i + 1) % 4][0] - corners[i][0],
                       corners[(i + 1) % 4][1] - corners[i][1])
            for i in range(4)
        ]
        return min(edge_lengths) / 2.0

    def _apply_selected_corner_radius(self, sh, radius):
        corners = model.rect_corners(sh.get("subpaths", []))
        if corners is None:
            return False
        r = max(0.0, min(float(radius), self._rect_max_radius(corners)))
        current = model.rect_corner_radius(sh.get("subpaths", []))
        if abs(r - current) < 1e-9:
            return False
        self.push_undo()
        sh["subpaths"] = model.rounded_rect_from_corners(corners, r)
        sh["corner_radius"] = r
        self.doc_changed()
        return True

    def _set_corner_rounding_enabled(self, enabled):
        shapes = self.selected_shapes()
        if len(shapes) != 1:
            return
        sh = shapes[0]
        corners = model.rect_corners(sh.get("subpaths", []))
        if corners is None:
            return
        if enabled:
            r = self.units.mm(self.corner_radius_spin)
            if r <= 1e-9:
                r = self._last_corner_radius if self._last_corner_radius > 1e-6 else 5.0
                self.units.set_mm(self.corner_radius_spin, r)
            if self._apply_selected_corner_radius(sh, r):
                self.show_status(
                    f"Corner radius set to {self.units.label(
                        model.rect_corner_radius(sh['subpaths']), 1)}.")
            else:
                self._sync_shape_panel()
        else:
            self._apply_selected_corner_radius(sh, 0.0)
            self.show_status("Corner rounding turned off.")
        self.canvas.update()

    def _on_corner_rounding_toggled(self, checked):
        if self.updating:
            return
        self.corner_radius_spin.setEnabled(bool(checked))
        if checked:
            self._set_corner_rounding_enabled(True)
        else:
            self._set_corner_rounding_enabled(False)

    def _on_corner_radius_edited(self, *_):
        if self.updating:
            return
        shapes = self.selected_shapes()
        if len(shapes) != 1:
            return
        sh = shapes[0]
        corners = model.rect_corners(sh.get("subpaths", []))
        if corners is None:
            return
        if not self.corner_radius_chk.isChecked():
            return
        r = max(0.0, min(self.units.mm(self.corner_radius_spin),
                         self._rect_max_radius(corners)))
        if r > 1e-9:
            self._last_corner_radius = r
        if self._apply_selected_corner_radius(sh, r):
            self.show_status(f"Corner radius set to {self.units.label(r, 1)}.")
        else:
            self._sync_shape_panel()

    @staticmethod
    def _polygon_frame(shape):
        subpaths = shape.get("subpaths") or []
        if not subpaths:
            return None
        nodes = subpaths[0].get("nodes") or []
        if not nodes:
            return None
        outer = nodes[::2] if shape.get("shape_kind") == "star" else nodes
        if not outer:
            outer = nodes
        cx = sum(nd["x"] for nd in outer) / len(outer)
        cy = sum(nd["y"] for nd in outer) / len(outer)
        radii = [math.hypot(nd["x"] - cx, nd["y"] - cy) for nd in outer]
        radius = sum(radii) / len(radii)
        rotation = math.degrees(math.atan2(outer[0]["y"] - cy, outer[0]["x"] - cx))
        return cx, cy, radius, rotation

    def _on_poly_shape_changed(self, *_):
        if self.updating:
            return
        shapes = self.selected_shapes()
        if len(shapes) != 1:
            return
        sh = shapes[0]
        kind = sh.get("shape_kind")
        if kind not in ("polygon", "star"):
            return
        frame = self._polygon_frame(sh)
        if frame is None:
            return
        cx, cy, radius, rotation = frame
        count = int(self.poly_count_spin.value())
        if kind == "polygon":
            if sh.get("sides") == count:
                return
            new_subpaths = model.polygon_subpaths(
                cx, cy, radius, count, rotation=rotation)
            self.push_undo()
            sh["subpaths"] = new_subpaths
            sh["sides"] = count
            label = f"Polygon sides set to {count}."
        else:
            ratio = max(0.05, min(0.95, float(self.poly_ratio_spin.value()) / 100.0))
            if sh.get("points") == count and \
                    abs(float(sh.get("inner_ratio", 0.5)) - ratio) < 1e-9:
                return
            new_subpaths = model.star_subpaths(
                cx, cy, radius, count, inner_ratio=ratio, rotation=rotation)
            self.push_undo()
            sh["subpaths"] = new_subpaths
            sh["points"] = count
            sh["inner_ratio"] = ratio
            label = f"Star points set to {count}."
        self.doc_changed()
        self.show_status(label)

    def _pick_color(self, current, fallback, title):
        start = QColor(current or fallback)
        if not start.isValid():
            start = QColor(fallback)
        c = QColorDialog.getColor(start, self, title)
        if not c.isValid():
            return None
        return c.name()

    def _on_fill_toggled(self, checked):
        if self.updating:
            return
        shapes = self.selected_shapes()
        if not shapes:
            return
        self.push_undo()
        for sh in shapes:
            if checked:
                sh["fill"] = self.fill_btn.last_color or model.DEFAULT_FILL
            else:
                sh["fill"] = None
        self.doc_changed()

    def _on_fill_color(self):
        if self.updating:
            return
        shapes = self.selected_shapes()
        if not shapes:
            return
        color = self._pick_color(self.fill_btn.color(), self.fill_btn.last_color or model.DEFAULT_FILL, "Fill colour")
        if color is None:
            return
        self.push_undo()
        for sh in shapes:
            sh["fill"] = color
            if not sh.get("stroke") or sh.get("stroke") == "none":
                pass
        self.doc_changed()

    def _on_stroke_toggled(self, checked):
        if self.updating:
            return
        shapes = self.selected_shapes()
        if not shapes:
            return
        self.push_undo()
        for sh in shapes:
            if checked:
                sh["stroke"] = self.stroke_btn.last_color or model.DEFAULT_STROKE
                if float(sh.get("stroke_width") or 0.0) <= 0:
                    sh["stroke_width"] = 0.3
            else:
                sh["stroke"] = None
        self.doc_changed()

    def _on_stroke_color(self):
        if self.updating:
            return
        shapes = self.selected_shapes()
        if not shapes:
            return
        color = self._pick_color(self.stroke_btn.color(), self.stroke_btn.last_color or model.DEFAULT_STROKE, "Stroke colour")
        if color is None:
            return
        self.push_undo()
        for sh in shapes:
            sh["stroke"] = color
            if float(sh.get("stroke_width") or 0.0) <= 0:
                sh["stroke_width"] = 0.3
        self.doc_changed()

    def _on_stroke_width(self, value):
        if self.updating:
            return
        shapes = self.selected_shapes()
        if not shapes:
            return
        if all(abs(float(s.get("stroke_width") or 0.0) - float(value)) < 1e-9 for s in shapes):
            return
        self.push_undo()
        for sh in shapes:
            sh["stroke_width"] = float(value)
        self.doc_changed()

    # ------------------------------------------------------------------
    # text
    # ------------------------------------------------------------------
    def current_font_id(self):
        idx = self.font_combo.currentIndex()
        data = self.font_combo.itemData(idx) if idx >= 0 else None
        if data:
            return data
        return self.fonts[0]["id"] if self.fonts else None

    def text_style(self):
        return {
            "size": self.units.mm(self.size_spin),
            "tracking": self.units.mm(self.tracking_spin),
            "width": float(self.width_spin.value()) / 100.0,
            "bold": self.bold_chk.isChecked(),
            "italic": self.italic_chk.isChecked(),
            "underline": self.underline_chk.isChecked(),
        }

    def _reoutline_text(self, sh):
        try:
            subpaths = textpath.text_shape_subpaths(sh)
        except Exception as exc:  # noqa: BLE001
            self.show_status(f"Text error: {exc}")
            return False
        sh["subpaths"] = subpaths
        textpath.sync_anchor(sh)
        lines = sh["text"].splitlines()
        first = lines[0][:24] if lines else ""
        sh["name"] = ("Text: " + first) if first.strip() else "Text"
        return True

    def _on_text_edited(self):
        if self.updating:
            return
        self.text_timer.start()

    def _apply_text_edit(self):
        if self.updating:
            return
        shapes = self.selected_shapes()
        if len(shapes) != 1 or shapes[0].get("type") != "text":
            return
        sh = shapes[0]
        txt = self.text_edit.toPlainText()
        if txt == sh.get("text", ""):
            return
        old = sh.get("text", "")
        if not self._text_undo_pushed:
            self.push_undo()
            self._text_undo_pushed = True
        sh["text"] = txt
        if not self._reoutline_text(sh):
            sh["text"] = old
            self._reoutline_text(sh)
            return
        self.on_live_change()

    def _on_text_prop_changed(self, *_):
        if self.updating:
            return
        shapes = self.selected_shapes()
        if len(shapes) != 1 or shapes[0].get("type") != "text":
            return
        sh = shapes[0]
        font_id = self.current_font_id()
        style = self.text_style()
        size = style["size"]
        tracking = style["tracking"]
        width = style["width"]
        if (sh.get("font") == font_id and abs(float(sh.get("size", 0)) - size) < 1e-9
                and abs(float(sh.get("tracking", 0)) - tracking) < 1e-9
                and abs(float(sh.get("width", 1.0)) - width) < 1e-9
                and bool(sh.get("bold", False)) == style["bold"]
                and bool(sh.get("italic", False)) == style["italic"]
                and bool(sh.get("underline", False)) == style["underline"]):
            return
        self.push_undo()
        sh["font"] = font_id
        sh["size"] = size
        sh["tracking"] = tracking
        sh["width"] = width
        sh["bold"] = style["bold"]
        sh["italic"] = style["italic"]
        sh["underline"] = style["underline"]
        if self._reoutline_text(sh):
            self.doc_changed()
        else:
            self._sync_shape_panel()

    def focus_text_edit(self, select_all=False):
        shapes = self.selected_shapes()
        if len(shapes) != 1 or shapes[0].get("type") != "text":
            return
        self._sync_shape_panel()
        self.text_edit.setFocus(Qt.OtherFocusReason)
        if select_all:
            QTimer.singleShot(0, self.text_edit.selectAll)

    def eventFilter(self, obj, event):
        if obj is self.text_edit and event.type() == QEvent.FocusOut:
            if self.text_timer.isActive():
                self.text_timer.stop()
                self._apply_text_edit()
            self._text_undo_pushed = False
        return super().eventFilter(obj, event)

    def bake_text_in_selection(self):
        """Convert selected text shapes to paths in place (no undo push)."""
        changed = False
        for sh in self.selected_shapes():
            if sh.get("type") == "text":
                sh["type"] = "path"
                for k in TEXT_ONLY_KEYS:
                    sh.pop(k, None)
                base = sh.get("name") or "Text"
                if not base.endswith("(curves)"):
                    sh["name"] = base + " (curves)"
                changed = True
        return changed

    # ------------------------------------------------------------------
    # path text (text on a path / inside a shape)
    # ------------------------------------------------------------------
    def path_tool_options(self):
        return {"side": self.pt_tool_side.currentData() or "outside",
                "align": self.pt_tool_align.currentData() or "center"}

    def _sync_path_texts(self):
        """Re-flow path text whose source shape has been edited."""
        shapes = self.doc.get("shapes", [])
        if not any(s.get("path_text") for s in shapes):
            return
        by_id = {s["id"]: s for s in shapes}
        for sh in shapes:
            pt = sh.get("path_text")
            if not pt or sh.get("type") != "text" or not pt.get("source_id"):
                continue
            src = by_id.get(pt["source_id"])
            if src is None or src.get("type") == "text":
                continue  # guide deleted: the text keeps its stored path
            sig = textpath.path_signature(src.get("subpaths", []))
            if sig == pt.get("source_sig"):
                continue
            pt["path"] = copy.deepcopy(src.get("subpaths", []))
            pt["source_sig"] = sig
            self._reoutline_text(sh)

    def make_arc_text(self, top, radius=None, text="Text"):
        """Create Arc Text centred at ``top`` (the top of its circle) and select it."""
        font_id = self.current_font_id()
        if not font_id:
            self.show_status("No fonts available. Add .ttf or .otf files to the fonts folder.")
            return None
        opts = self.path_tool_options()
        style = self.text_style()
        r = float(radius) if radius else max(20.0, style["size"] * 3.0)
        arc = {"cx": float(top[0]), "cy": float(top[1]) + r, "r": r}
        sh = model.make_text_shape(
            text, font_id, style["size"], 0.0, 0.0, [],
            tracking=style["tracking"], width=style["width"], bold=style["bold"],
            italic=style["italic"], underline=style["underline"])
        textpath.attach(sh, textpath.arc_path(arc["cx"], arc["cy"], r), source_id=None,
                        side=opts["side"], align="center", arc=arc)
        if not self._reoutline_text(sh):
            return None
        self.push_undo()
        self.doc["shapes"].append(sh)
        self.set_selection([sh["id"]])
        self.doc_changed()
        return sh

    def make_path_text(self, guide, at=None, side=None, align=None, text="Text",
                       vertical=False):
        """Create a new path text object on ``guide`` (a shape) and select it."""
        font_id = self.current_font_id()
        if not font_id:
            self.show_status("No fonts available. Add .ttf or .otf files to the fonts folder.")
            return None
        opts = self.path_tool_options()
        style = self.text_style()
        sh = model.make_text_shape(
            text, font_id, style["size"], 0.0, 0.0, [],
            tracking=style["tracking"], width=style["width"], bold=style["bold"],
            italic=style["italic"], underline=style["underline"])
        textpath.attach(sh, guide.get("subpaths", []), source_id=guide["id"],
                        side=side or opts["side"], align=align or opts["align"], at=at,
                        vertical=vertical)
        if not self._reoutline_text(sh):
            return None
        self.push_undo()
        self.doc["shapes"].append(sh)
        self.set_selection([sh["id"]])
        self.doc_changed()
        return sh

    def fit_text_to_path(self):
        """Put the selected text on the outline of the other selected shape."""
        shapes = self.selected_shapes()
        texts = [s for s in shapes if s.get("type") == "text"]
        guides = [s for s in shapes if s.get("type") not in ("text", "image")]
        if len(texts) != 1 or len(guides) != 1:
            self.show_status("Select one text object and one shape or path, then choose Text on Path.")
            return
        sh, guide = texts[0], guides[0]
        if textpath.PathMeasure.from_subpaths(guide.get("subpaths", [])) is None:
            self.show_status("That shape has no outline to put text on.")
            return
        self.push_undo()
        old = copy.deepcopy(sh)
        prev = sh.get("path_text") or {}
        textpath.attach(sh, guide.get("subpaths", []), source_id=guide["id"],
                        side=prev.get("side", "outside"), align="center",
                        offset=prev.get("offset", 0.0))
        if not self._reoutline_text(sh):
            sh.clear()
            sh.update(old)
            self.undo_stack.pop()
            return
        self.set_selection([sh["id"]])
        self.doc_changed()
        self.show_status("Text now follows the shape. Drag the ◆ handle to slide it; "
                         "use Side and Flip in the Shape panel to move it inside or under.")

    def detach_path_text(self):
        shapes = self.selected_shapes()
        if len(shapes) != 1 or not shapes[0].get("path_text"):
            return
        sh = shapes[0]
        bb = model.subpaths_bbox(sh.get("subpaths", []))
        self.push_undo()
        sh.pop("path_text", None)
        if bb:
            sh["x"] = bb[0]
            sh["y"] = (bb[1] + bb[3]) / 2.0 + float(sh.get("size", 10.0)) * 0.35
        self._reoutline_text(sh)
        self.doc_changed()
        self.show_status("Text taken off its path.")

    def _on_path_text_prop_changed(self, *_):
        if self.updating:
            return
        shapes = self.selected_shapes()
        if len(shapes) != 1 or not shapes[0].get("path_text"):
            return
        sh = shapes[0]
        pt = sh["path_text"]
        new = {
            "side": self.pt_side_combo.currentData() or "outside",
            "align": self.pt_align_combo.currentData() or "center",
            "start": self.pt_pos_spin.value() / 100.0,
            "offset": self.units.mm(self.pt_offset_spin),
            "flip": self.pt_flip_chk.isChecked(),
            "vertical": self.pt_vertical_chk.isChecked(),
        }
        arc = pt.get("arc")
        radius = self.units.mm(self.pt_radius_spin) if arc else None
        radius_changed = bool(arc) and abs(radius - float(arc["r"])) > 1e-6
        if (new["side"] == pt.get("side") and new["align"] == pt.get("align")
                and abs(new["start"] - float(pt.get("start", 0.0))) < 1e-6
                and abs(new["offset"] - float(pt.get("offset", 0.0))) < 1e-9
                and new["flip"] == bool(pt.get("flip", False))
                and new["vertical"] == bool(pt.get("vertical", False))
                and not radius_changed):
            return
        self.push_undo()
        old = copy.deepcopy(pt)
        pt.update(new)
        if radius_changed:
            top_y = float(arc["cy"]) - float(arc["r"])  # keep the top of the arc in place
            pt["arc"] = {"cx": float(arc["cx"]), "cy": top_y + radius, "r": radius}
            pt["path"] = textpath.arc_path(pt["arc"]["cx"], pt["arc"]["cy"], radius)
        if self._reoutline_text(sh):
            self.doc_changed()
        else:
            pt.clear()
            pt.update(old)
            self._sync_shape_panel()

    def reset_kerning(self):
        texts = [s for s in self.selected_shapes() if s.get("type") == "text" and s.get("kerning")]
        if not texts:
            return
        self.push_undo()
        for sh in texts:
            sh.pop("kerning", None)
            self._reoutline_text(sh)
        self.doc_changed()
        self.show_status("Manual kerning removed.")

    def _on_paragraph_changed(self, *_):
        if self.updating:
            return
        shapes = self.selected_shapes()
        if len(shapes) != 1 or shapes[0].get("type") != "text" or shapes[0].get("path_text"):
            return
        sh = shapes[0]
        new = {"align": self.text_align_combo.currentData() or "left",
               "block_width": self.units.mm(self.block_width_spin),
               "vertical": self.vertical_chk.isChecked()}
        if (new["align"] == sh.get("align", "left")
                and abs(new["block_width"] - float(sh.get("block_width", 0.0) or 0.0)) < 1e-9
                and new["vertical"] == bool(sh.get("vertical", False))):
            return
        self.push_undo()
        old = {k: sh.get(k) for k in new}
        sh.update(new)
        if self._reoutline_text(sh):
            self.doc_changed()
        else:
            for k, v in old.items():
                if v is None:
                    sh.pop(k, None)
                else:
                    sh[k] = v
            self._sync_shape_panel()

    def slide_path_text(self, sh, start):
        """Set the anchor of path text ``sh`` (fraction of its path) without undo."""
        pt = sh.get("path_text")
        if not pt:
            return
        pm = textpath.PathMeasure.from_subpaths(pt.get("path"))
        closed = pm.closed if pm is not None else False
        pt["start"] = textpath.clamp_start(start, closed)
        self._reoutline_text(sh)

    # ==================================================================
    # node operations
    # ==================================================================
    def refresh_node_buttons(self):
        has_nodes = bool(self.sel_nodes)
        for key, _icon, _label, _tip, _method, needs in POINT_COMMANDS:
            self.point_buttons[key].setEnabled(has_nodes or not needs)
        self.node_info.setText(
            f"{len(self.sel_nodes)} point(s) selected." if has_nodes
            else "Drag points and handles. Click a segment to select it; double-click "
                 "a segment to add a point.")

    def _node_targets(self):
        out = []
        for (sid, si, ni) in sorted(self.sel_nodes):
            sh = self.shape_by_id(sid)
            if sh is None or si >= len(sh["subpaths"]):
                continue
            if ni < len(sh["subpaths"][si]["nodes"]):
                out.append((sh, si, ni))
        return out

    def _sync_handle_mode_buttons(self, mode):
        self.handle_mode = mode if mode in ("default", "independent") else "default"
        if hasattr(self, "handle_default_btn"):
            btn = (self.handle_default_btn if self.handle_mode == "default"
                   else self.handle_independent_btn)
            if not btn.isChecked():
                btn.setChecked(True)

    def _set_handle_mode(self, mode):
        if mode == "independent":
            if self.sel_nodes:
                self.corner_nodes()
            else:
                self._sync_handle_mode_buttons("independent")
                self.show_status(
                    "Independent handles: drag each handle on a node separately.")
        else:
            if self.sel_nodes:
                self.smooth_nodes()
            else:
                self._sync_handle_mode_buttons("default")
                self.show_status(
                    "Default handles: smooth node handles stay mirrored.")

    def smooth_nodes(self):
        targets = self._node_targets()
        if not targets:
            return
        self.push_undo()
        for sh, si, ni in targets:
            self.canvas._auto_smooth_node(sh["subpaths"][si], ni)
        self._sync_handle_mode_buttons("default")
        self.doc_changed()
        self.show_status(f"Smoothed {len(targets)} node(s).")

    def corner_nodes(self):
        targets = self._node_targets()
        if not targets:
            return
        self.push_undo()
        for sh, si, ni in targets:
            sh["subpaths"][si]["nodes"][ni]["s"] = False
        self._sync_handle_mode_buttons("independent")
        self.doc_changed()
        self.show_status(
            "Independent handles: drag each handle on the selected node(s) separately.")

    def delete_selected_nodes(self):
        targets = self._node_targets()
        if not targets:
            return
        self.push_undo()
        by_shape: dict[str, dict[int, list[int]]] = {}
        for sh, si, ni in targets:
            by_shape.setdefault(sh["id"], {}).setdefault(si, []).append(ni)
        for sid, subs in by_shape.items():
            sh = self.shape_by_id(sid)
            if sh is None:
                continue
            for si in sorted(subs.keys(), reverse=True):
                if si >= len(sh["subpaths"]):
                    continue
                sub = sh["subpaths"][si]
                for ni in sorted(set(subs[si]), reverse=True):
                    if ni < len(sub["nodes"]):
                        sub["nodes"].pop(ni)
                if len(sub["nodes"]) < 2:
                    sh["subpaths"].pop(si)
                elif sub.get("closed") and len(sub["nodes"]) < 3:
                    sub["closed"] = False
            if not sh["subpaths"]:
                self.doc["shapes"] = [s for s in self.doc["shapes"] if s["id"] != sid]
        self.sel_nodes = set()
        self._prune_selection()
        self.doc_changed()
        self.show_status(f"Deleted {len(targets)} node(s).")

    # ------------------------------------------------------------------
    # Path Edit point commands
    # ------------------------------------------------------------------
    def _selected_by_subpath(self):
        """``{(shape, si): sorted node indices}`` for the selected points."""
        out = {}
        for sh, si, ni in self._node_targets():
            out.setdefault((sh["id"], si), []).append(ni)
        result = {}
        for (sid, si), idx in out.items():
            sh = self.shape_by_id(sid)
            if sh is not None:
                result[(sid, si)] = (sh, sorted(set(idx)))
        return result

    def _need_points(self, what="points"):
        if not self.sel_nodes:
            self.show_status(f"Select {what} first with the Select Point tool (A).")
            return False
        return True

    def _finish_point_edit(self, message, changed=True, keep_selection=False):
        if not keep_selection:
            self.sel_nodes = set()
        if changed:
            self.doc_changed()
        self.refresh_node_buttons()
        self.show_status(message)

    def _prepare_path(self, sh):
        """Live text / parametric shapes become plain paths before point edits."""
        self._make_path_in_place(sh)
        sh.pop("shape_kind", None)
        sh.pop("corner_radius", None)

    def _set_point_type(self, kind):
        if not self._need_points():
            return
        self.push_undo()
        for sh, si, ni in self._node_targets():
            self._prepare_path(sh)
            pathedit.set_point_type(sh["subpaths"][si], ni, kind)
        self._sync_handle_mode_buttons("independent" if kind == "cusp" else "default")
        self._finish_point_edit(f"{len(self.sel_nodes)} point(s) made {kind}.",
                                keep_selection=True)

    def node_point_cusp(self):
        self._set_point_type("cusp")

    def node_point_smooth(self):
        self._set_point_type("smooth")

    def node_point_symmetric(self):
        self._set_point_type("symmetric")

    def _segment_command(self, fn, done):
        if not self._need_points("points or segments"):
            return
        groups = self._selected_by_subpath()
        self.push_undo()
        count = 0
        for (sid, si), (sh, idx) in groups.items():
            self._prepare_path(sh)
            sub = sh["subpaths"][si]
            for seg in sorted(pathedit.segment_indices(sub, idx), reverse=True):
                if fn(sub, seg) is not False:
                    count += 1
        if not count:
            self.undo_stack.pop()
        self._finish_point_edit(f"{done}: {count} segment(s).", changed=bool(count))

    def node_segments_to_line(self):
        self._segment_command(pathedit.segment_to_line, "Made straight")

    def node_segments_to_curve(self):
        self._segment_command(pathedit.segment_to_curve, "Made curves")

    def node_sharpen(self):
        self._segment_command(pathedit.sharpen_segment, "Sharpened corners")

    def node_right_angle(self):
        self._segment_command(pathedit.right_angle_segment, "Converted to right angles")

    def node_round_corners(self, radius=None):
        if not self._need_points("corner points"):
            return
        if radius is None:
            value, ok = QInputDialog.getDouble(
                self, "Round Corners", f"Radius ({self.units.suffix().strip()}):",
                self.units.display(3.0), 0.01, 100000.0, 2)
            if not ok:
                return
            radius = value * 25.4 if self.units.imperial else value
        groups = self._selected_by_subpath()
        self.push_undo()
        count = 0
        for (sid, si), (sh, idx) in groups.items():
            self._prepare_path(sh)
            sub = sh["subpaths"][si]
            for ni in sorted(idx, reverse=True):
                count += bool(pathedit.round_corner(sub, ni, float(radius)))
        if not count:
            self.undo_stack.pop()
            self.show_status("Round Corners works on corner points between two straight "
                             "segments.")
            return
        self._finish_point_edit(f"Rounded {count} corner(s).")

    def node_break(self):
        if not self._need_points():
            return
        groups = self._selected_by_subpath()
        self.push_undo()
        pieces_total = 0
        for (sid, si), (sh, idx) in sorted(groups.items(), key=lambda kv: -kv[0][1]):
            self._prepare_path(sh)
            pieces = pathedit.break_at(sh["subpaths"][si], idx)
            sh["subpaths"][si:si + 1] = pieces
            pieces_total += len(pieces)
        self._finish_point_edit(f"Broke the path into {pieces_total} open piece(s). "
                                "Use Break Apart to make them separate shapes.")

    def node_join(self):
        targets = self._node_targets()
        if len(targets) != 2:
            self.show_status("Select exactly two end points to join.")
            return
        ends = []
        for sh, si, ni in targets:
            sub = sh["subpaths"][si]
            if sub.get("closed") or ni not in (0, len(sub["nodes"]) - 1):
                self.show_status("Join needs the end points of open paths.")
                return
            ends.append((sh, si, "start" if ni == 0 else "end"))
        (sh_a, si_a, end_a), (sh_b, si_b, end_b) = ends
        self.push_undo()
        self._prepare_path(sh_a)
        self._prepare_path(sh_b)
        sub_a, sub_b = sh_a["subpaths"][si_a], sh_b["subpaths"][si_b]
        joined = pathedit.join_ends(sub_a, end_a, sub_b, end_b)
        sh_a["subpaths"][si_a] = joined
        if sub_b is not sub_a:
            sh_b["subpaths"].pop(si_b)  # its points now live in the joined path
            if sh_b is not sh_a:
                if not sh_b["subpaths"]:
                    self.doc["shapes"] = [s for s in self.doc["shapes"] if s["id"] != sh_b["id"]]
                self.selection = [sh_a["id"]]
        self._finish_point_edit("Closed the path." if joined["closed"] else "Joined the paths.")

    def _align_points(self, axis):
        targets = self._node_targets()
        if len(targets) < 2:
            self.show_status("Select two or more points to align.")
            return
        self.push_undo()
        for sh, _si, _ni in targets:
            self._prepare_path(sh)
        pathedit.align_nodes([sh["subpaths"][si]["nodes"][ni] for sh, si, ni in targets], axis)
        self._finish_point_edit(f"Aligned {len(targets)} points "
                                f"{'horizontally' if axis == 'h' else 'vertically'}.",
                                keep_selection=True)

    def node_align_h(self):
        self._align_points("h")

    def node_align_v(self):
        self._align_points("v")

    def _whole_or_points(self, fn, done):
        """Run ``fn(sub, only)`` on selected points, or on whole selected shapes."""
        if self.sel_nodes:
            work = [(sh, si, set(idx)) for (sid, si), (sh, idx)
                    in self._selected_by_subpath().items()]
        else:
            work = [(sh, si, None) for sh in self.selected_shapes() if not sh.get("locked")
                    for si in range(len(sh.get("subpaths", [])))]
        if not work:
            self.show_status("Select shapes, or points with the Select Point tool, first.")
            return
        self.push_undo()
        count = 0
        for sh, si, only in work:
            self._prepare_path(sh)
            count += fn(sh["subpaths"][si], only)
        if not count:
            self.undo_stack.pop()
        self._finish_point_edit(f"{done}: {count} point(s).", changed=bool(count))

    def _two_points(self):
        """The two selected points, which must be on the same path."""
        targets = self._node_targets()
        if len(targets) != 2 or targets[0][0] is not targets[1][0] \
                or targets[0][1] != targets[1][1]:
            return None
        sh, si, a = targets[0]
        return sh, si, a, targets[1][2]

    def _span_command(self, fn, done, longer=None):
        pair = self._two_points()
        if pair is None:
            self.show_status("Select two points on the same path (Shift+click the second).")
            return
        if longer is None:  # Shift+click the command to go the longer way round
            longer = bool(QApplication.keyboardModifiers() & Qt.ShiftModifier)
        sh, si, a, b = pair
        self._apply_span(fn, done, sh["id"], si, a, b, longer)

    def _apply_span(self, fn, done, sid, si, a, b, longer):
        sh = self.shape_by_id(sid)
        sub = sh["subpaths"][si]
        self.push_undo()
        self._prepare_path(sh)
        if not fn(sh["subpaths"][si], a, b, longer):
            self.undo_stack.pop()
            self._last_span = None
            self.show_status(f"{done}: nothing to change between those points.")
            return
        closed = bool(sub.get("closed"))
        self._finish_point_edit(
            f"{done} between the two points"
            + (f" ({'longer' if longer else 'shorter'} way round) — press Tab to use the "
               "other side." if closed else "."))
        # remember it so Tab can redo it the other way round
        self._last_span = {"fn": fn, "done": done, "sid": sid, "si": si, "a": a, "b": b,
                           "longer": longer, "closed": closed, "after": self._snap(self.doc)}

    def can_swap_span_side(self):
        last = getattr(self, "_last_span", None)
        return bool(last) and last["after"] == self._snap(self.doc)

    def swap_span_side(self):
        """Redo the last curve / arc replacement the other way round the path."""
        if not self.can_swap_span_side():
            return False
        last = self._last_span
        if not last["closed"]:
            self.show_status("An open path has only one way between two points.")
            return True
        self.undo()
        self._apply_span(last["fn"], last["done"], last["sid"], last["si"], last["a"],
                         last["b"], not last["longer"])
        return True

    def node_smooth_arc(self):
        self._span_command(pathedit.smooth_arc_span, "Smooth arc")

    def node_three_point_arc(self):
        self._span_command(pathedit.three_point_arc_span, "3-point arc")

    def node_make_arc(self):
        self._segment_command(pathedit.make_arc_segment, "Converted to arcs")

    def node_align_line(self):
        targets = self._node_targets()
        if len(targets) < 3:
            self.show_status("Select three or more points: the two farthest apart set the line.")
            return
        self.push_undo()
        for sh, _si, _ni in targets:
            self._prepare_path(sh)
        pathedit.align_to_line([sh["subpaths"][si]["nodes"][ni] for sh, si, ni in targets])
        self._finish_point_edit(f"Aligned {len(targets)} points on a line.",
                                keep_selection=True)

    def node_length_angle(self, length=None, angle=None):
        if not self._need_points("points or segments"):
            return
        groups = self._selected_by_subpath()
        work = []
        for (sid, si), (sh, idx) in groups.items():
            for seg in pathedit.segment_indices(sh["subpaths"][si], idx):
                work.append((sh, si, seg))
        if not work:
            self.show_status("Select the points at both ends of a segment.")
            return
        if length is None and angle is None:
            from .dialogs import LengthAngleDialog
            sh, si, seg = work[0]
            cur_len, cur_ang = pathedit.segment_length_angle(sh["subpaths"][si], seg)
            dlg = LengthAngleDialog(self, cur_len, cur_ang)
            if dlg.exec() != QDialog.Accepted:
                return
            length, angle = dlg.values()
            if length is None and angle is None:
                return
        self.push_undo()
        count = 0
        for sh, si, seg in work:
            self._prepare_path(sh)
            count += bool(pathedit.apply_length_angle(sh["subpaths"][si], seg, length, angle))
        if not count:
            self.undo_stack.pop()
        self._finish_point_edit(f"Applied to {count} segment(s).", changed=bool(count),
                                keep_selection=True)

    def node_straighten(self):
        self._whole_or_points(pathedit.straighten, "Straightened, removed")

    def node_smooth_curve(self):
        if self._two_points() is not None:
            self._span_command(pathedit.fit_curve_span, "Replaced with one curve")
            return
        self._whole_or_points(pathedit.smooth_curve, "Smoothed")

    def remove_tiny_objects(self, size=None):
        shapes = [s for s in (self.selected_shapes() or self.doc["shapes"])
                  if not s.get("locked") and s.get("visible", True)]
        if not shapes:
            self.show_status("Nothing to clean up.")
            return
        if size is None:
            value, ok = QInputDialog.getDouble(
                self, "Remove Tiny Objects",
                f"Remove pieces smaller than ({self.units.suffix().strip()}):",
                self.units.display(1.0), 0.01, 10000.0, 2)
            if not ok:
                return
            size = value * 25.4 if self.units.imperial else value
        removed = 0
        changes = []
        for sh in shapes:
            keep = pathedit.remove_tiny(sh.get("subpaths", []), float(size))
            if len(keep) != len(sh.get("subpaths", [])):
                changes.append((sh, keep))
                removed += len(sh["subpaths"]) - len(keep)
        if not changes:
            self.show_status("No tiny objects found.")
            return
        self.push_undo()
        gone = set()
        for sh, keep in changes:
            if keep:
                self._prepare_path(sh)
                sh["subpaths"] = keep
            else:
                gone.add(sh["id"])
        if gone:
            self.doc["shapes"] = [s for s in self.doc["shapes"] if s["id"] not in gone]
        self.sel_nodes = set()
        self.doc_changed()
        self.show_status(f"Removed {removed} tiny piece(s).")

    # click tools ---------------------------------------------------------
    def path_add_point(self, sid, si, seg, t):
        sh = self.shape_by_id(sid)
        if sh is None:
            return
        self.push_undo()
        self._prepare_path(sh)
        new_ni = self.canvas._split_segment(sh["subpaths"][si], seg, t)
        self.sel_nodes = {(sid, si, new_ni)}
        self._finish_point_edit("Point added.", keep_selection=True)

    def path_delete_point(self, sid, si, ni):
        self.sel_nodes = {(sid, si, ni)}
        self.delete_selected_nodes()

    def path_cut_at(self, sid, si, ni):
        sh = self.shape_by_id(sid)
        if sh is None:
            return
        self.push_undo()
        self._prepare_path(sh)
        pieces = pathedit.break_at(sh["subpaths"][si], [ni])
        sh["subpaths"][si:si + 1] = pieces
        self._finish_point_edit("Cut the path open." if len(pieces) == 1
                                else "Cut the path in two.")

    def path_set_start(self, sid, si, ni):
        sh = self.shape_by_id(sid)
        if sh is None:
            return
        sub = sh["subpaths"][si]
        if not sub.get("closed") and ni not in (0, len(sub["nodes"]) - 1):
            self.show_status("An open path can only start at one of its ends.")
            return
        self.push_undo()
        self._prepare_path(sh)
        pathedit.set_start(sh["subpaths"][si], ni)
        self.sel_nodes = {(sid, si, 0)}
        self._finish_point_edit("Start point changed — the cut begins here.",
                                keep_selection=True)

    # ==================================================================
    # modify / arrange operations
    # ==================================================================
    def _apply_boolean(self, op):
        shapes = bitmaps.vector_only(self.selected_shapes())
        if len(shapes) < 2:
            self.show_status("Select at least two shapes for this operation (Shift+click or drag a box around them).")
            return
        idx_map = {s["id"]: i for i, s in enumerate(self.doc["shapes"])}
        ordered = sorted(shapes, key=lambda s: idx_map[s["id"]], reverse=True)  # topmost first
        top = ordered[0]
        insert_orig_idx = idx_map[top["id"]]
        self.push_undo()
        subs = geometry.boolean_op(op, [s["subpaths"] for s in ordered])
        removed = {s["id"] for s in shapes}
        before = sum(1 for s in self.doc["shapes"][:insert_orig_idx] if s["id"] in removed)
        remaining = [s for s in self.doc["shapes"] if s["id"] not in removed]
        names = {"weld": "Weld", "subtract": "Subtract", "intersect": "Intersect",
                 "exclude": "Exclude"}
        if subs:
            fill = top.get("fill")
            stroke = top.get("stroke")
            if fill in (None, "none", "") and stroke in (None, "none", ""):
                fill = model.DEFAULT_FILL
            new_shape = model.make_shape(subpaths=subs, name=names[op], fill=fill, stroke=stroke,
                                         stroke_width=float(top.get("stroke_width") or 0.0))
            remaining.insert(min(insert_orig_idx - before, len(remaining)), new_shape)
            self.doc["shapes"] = remaining
            self.selection = [new_shape["id"]]
            self.show_status(f"{names[op]}: {len(subs)} contour(s) created.")
        else:
            self.doc["shapes"] = remaining
            self.selection = []
            self.show_status(f"{names[op]} produced an empty result — the shapes were completely cut away.")
        self.sel_nodes = set()
        self._text_undo_pushed = False
        self.doc_changed()

    def outline_selection(self):
        shapes = bitmaps.vector_only(self.selected_shapes())
        if not shapes:
            self.show_status("Select one or more closed shapes to outline.")
            return
        dlg = OffsetDialog(self, initial=2.0)
        if dlg.exec() != QDialog.Accepted:
            return
        dist, join = dlg.values()
        self.push_undo()
        removed = set()
        for sh in shapes:
            subs = geometry.offset_subpaths(sh["subpaths"], dist, join=join)
            if subs:
                self._make_path_in_place(sh)
                sh["subpaths"] = subs
            else:
                removed.add(sh["id"])
        if removed:
            self.doc["shapes"] = [s for s in self.doc["shapes"] if s["id"] not in removed]
            self.selection = [i for i in self.selection if i not in removed]
        self.sel_nodes = set()
        self.doc_changed()
        self.show_status(
            f"Outlined {len(shapes) - len(removed)} shape(s) by "
            f"{self.units.display(dist):+.2f} {self.units.suffix().strip()}.")

    def simplify_selection(self):
        shapes = bitmaps.vector_only(self.selected_shapes())
        if not shapes:
            self.show_status("Select one or more shapes to simplify.")
            return
        dlg = SimplifyDialog(self, initial=0.2)
        if dlg.exec() != QDialog.Accepted:
            return
        tol = dlg.value()
        self.push_undo()
        for sh in shapes:
            subs = geometry.simplify_subpaths(sh["subpaths"], tol)
            if subs:
                self._make_path_in_place(sh)
                sh["subpaths"] = subs
        self.sel_nodes = set()
        self.doc_changed()
        self.show_status(
            f"Simplified {len(shapes)} shape(s) with tolerance {self.units.label(tol, 2)}.")

    @staticmethod
    def _make_path_in_place(sh):
        if sh.get("type") == "text":
            sh["type"] = "path"
            for k in TEXT_ONLY_KEYS:
                sh.pop(k, None)
            base = sh.get("name") or "Text"
            if not base.endswith("(curves)"):
                sh["name"] = base + " (curves)"

    def convert_selection_to_curves(self):
        shapes = self.selected_shapes()
        if not any(s.get("type") == "text" for s in shapes):
            self.show_status("Select a text object to convert it to curves.")
            return
        self.push_undo()
        n = sum(1 for s in shapes if s.get("type") == "text")
        self.bake_text_in_selection()
        self.doc_changed()
        self.show_status(f"Converted {n} text object(s) to editable curves.")

    def break_apart(self):
        if not self.selected_shapes():
            self.show_status("Select a shape to break apart.")
            return
        self.push_undo()
        self.bake_text_in_selection()
        sel_ids = set(self.selection)
        new_shapes = []
        new_sel = []
        changed = False
        for sh in self.doc["shapes"]:
            if sh["id"] in sel_ids and len(sh.get("subpaths", [])) > 1:
                changed = True
                base_name = sh.get("name") or "Path"
                for k, sub in enumerate(sh["subpaths"]):
                    part = copy.deepcopy(sh)
                    part["id"] = model.new_id()
                    part["subpaths"] = [sub]
                    part["name"] = f"{base_name} {k + 1}"
                    new_shapes.append(part)
                    new_sel.append(part["id"])
            else:
                new_shapes.append(sh)
        self.doc["shapes"] = new_shapes
        if changed:
            self.selection = new_sel
            self.sel_nodes = set()
            self._text_undo_pushed = False
            self.show_status(f"Broke apart into {len(new_sel)} shapes.")
        else:
            self.show_status("Nothing to break apart — selected shapes each have a single contour.")
        self.doc_changed()

    def toggle_closed(self):
        shapes = bitmaps.vector_only(self.selected_shapes())
        if not shapes:
            self.show_status("Select a path to close or open.")
            return
        target_subs = []
        if self.sel_nodes:
            seen = set()
            for (sid, si, _ni) in self.sel_nodes:
                sh = self.shape_by_id(sid)
                if sh and 0 <= si < len(sh["subpaths"]) and (sid, si) not in seen:
                    seen.add((sid, si))
                    target_subs.append(sh["subpaths"][si])
        else:
            for sh in shapes:
                target_subs.extend([sub for sub in sh["subpaths"] if len(sub["nodes"]) >= 2])
        if not target_subs:
            self.show_status("No paths with enough nodes to close or open.")
            return
        self.push_undo()
        for sub in target_subs:
            sub["closed"] = not bool(sub.get("closed"))
        self.doc_changed()
        self.show_status(f"Toggled {len(target_subs)} path(s).")

    def reverse_selection(self):
        shapes = bitmaps.vector_only(self.selected_shapes())
        if not shapes:
            self.show_status("Select a path to reverse.")
            return
        self.push_undo()
        for sh in shapes:
            sh["subpaths"] = [model.reverse_subpath(sub) for sub in sh["subpaths"]]
        self.doc_changed()
        self.show_status("Reversed cut direction of selected path(s).")

    def _selection_units(self):
        """Selected shapes bundled per group: ``[(shapes, bbox), ...]``."""
        units = {}
        order = []
        for sh in self.selected_shapes():
            key = sh.get("group") or sh["id"]
            if key not in units:
                units[key] = []
                order.append(key)
            units[key].append(sh)
        out = []
        for key in order:
            boxes = [b for b in (model.subpaths_bbox(s.get("subpaths", []))
                                 for s in units[key]) if b]
            if boxes:
                out.append((units[key], (min(b[0] for b in boxes), min(b[1] for b in boxes),
                                         max(b[2] for b in boxes), max(b[3] for b in boxes))))
        return out

    def distribute_selection(self, axis):
        """Equal gaps between three or more shapes (groups count as one)."""
        units = self._selection_units()
        if len(units) < 3:
            self.show_status("Select three or more shapes to distribute them.")
            return
        lo, hi = (0, 2) if axis == "h" else (1, 3)
        units.sort(key=lambda u: (u[1][lo] + u[1][hi]) / 2.0)
        span = units[-1][1][hi] - units[0][1][lo]
        total = sum(u[1][hi] - u[1][lo] for u in units)
        gap = (span - total) / (len(units) - 1)
        self.push_undo()
        pos = units[0][1][lo]
        for shapes, bb in units:
            delta = pos - bb[lo]
            if abs(delta) > 1e-9:
                for sh in shapes:
                    model.translate_shape(sh, delta if axis == "h" else 0.0,
                                          delta if axis == "v" else 0.0)
            pos += (bb[hi] - bb[lo]) + gap
        self.doc_changed()
        self.show_status(f"Distributed {len(units)} items with "
                         f"{self.units.label(gap, 2)} gaps.")

    def align_selection(self, mode):
        if mode in ("dist-h", "dist-v"):
            self.distribute_selection(mode[-1])
            return
        units = self._selection_units()
        if len(units) < 2:
            self.show_status("Select two or more shapes to align them.")
            return
        items = units
        ux0 = min(b[0] for _, b in items)
        uy0 = min(b[1] for _, b in items)
        ux1 = max(b[2] for _, b in items)
        uy1 = max(b[3] for _, b in items)
        self.push_undo()
        for group_shapes, bb in items:
            dx = dy = 0.0
            if mode == "left":
                dx = ux0 - bb[0]
            elif mode == "right":
                dx = ux1 - bb[2]
            elif mode == "hcenter":
                dx = (ux0 + ux1) / 2.0 - (bb[0] + bb[2]) / 2.0
            elif mode == "top":
                dy = uy0 - bb[1]
            elif mode == "bottom":
                dy = uy1 - bb[3]
            elif mode == "vcenter":
                dy = (uy0 + uy1) / 2.0 - (bb[1] + bb[3]) / 2.0
            if dx or dy:
                for sh in group_shapes:
                    model.translate_shape(sh, dx, dy)
        self.doc_changed()

    def center_on_page(self):
        shapes = self.selected_shapes()
        if not shapes:
            self.show_status("Select one or more shapes to centre on the page.")
            return
        boxes = [model.subpaths_bbox(s.get("subpaths", [])) for s in shapes]
        boxes = [b for b in boxes if b]
        if not boxes:
            return
        bb = (min(b[0] for b in boxes), min(b[1] for b in boxes),
              max(b[2] for b in boxes), max(b[3] for b in boxes))
        page = self.doc["page"]
        dx = page["w"] / 2.0 - (bb[0] + bb[2]) / 2.0
        dy = page["h"] / 2.0 - (bb[1] + bb[3]) / 2.0
        self.push_undo()
        for sh in shapes:
            model.translate_shape(sh, dx, dy)
        self.doc_changed()
        self.show_status("Centred selection on the page.")

    def _selection_bbox(self):
        boxes = [model.subpaths_bbox(s.get("subpaths", [])) for s in self.selected_shapes()]
        boxes = [b for b in boxes if b]
        if not boxes:
            return None
        return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))

    def flip_h(self):
        if not self.selected_shapes():
            return
        bb = self._selection_bbox()
        if not bb:
            return
        self.push_undo()
        self.bake_text_in_selection()
        cx = (bb[0] + bb[2]) / 2.0
        for sh in self.selected_shapes():
            sh["subpaths"] = model.map_subpaths(sh["subpaths"], lambda x, y: (2 * cx - x, y))
        self.sel_nodes = set()
        self.doc_changed()
        self.show_status("Flipped horizontally.")

    def flip_v(self):
        if not self.selected_shapes():
            return
        bb = self._selection_bbox()
        if not bb:
            return
        self.push_undo()
        self.bake_text_in_selection()
        cy = (bb[1] + bb[3]) / 2.0
        for sh in self.selected_shapes():
            sh["subpaths"] = model.map_subpaths(sh["subpaths"], lambda x, y: (x, 2 * cy - y))
        self.sel_nodes = set()
        self.doc_changed()
        self.show_status("Flipped vertically.")

    def rotate_selection(self, angle):
        if not self.selected_shapes():
            return
        bb = self._selection_bbox()
        if not bb:
            return
        self.push_undo()
        self.bake_text_in_selection()
        cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
        for sh in self.selected_shapes():
            sh["subpaths"] = model.rotate_subpaths(sh["subpaths"], angle, cx, cy)
        self.sel_nodes = set()
        self.doc_changed()
        self.show_status(f"Rotated {angle:+d}°.")

    def move_layers_to_top(self):
        """Layers panel: bring the selected layers to the top of the stack."""
        shapes = self.selected_shapes()
        if not shapes:
            self.show_status("Select one or more layers to move to the top.")
            return
        ids = {s["id"] for s in shapes}
        if {s["id"] for s in self.doc["shapes"][-len(ids):]} == ids:
            self.show_status("Already at the top.")
            return
        self.reorder_selection("front")
        self.show_status(f"Moved {len(ids)} layer(s) to the top.")

    def move_layers_to_bottom(self):
        """Layers panel: send the selected layers to the bottom of the stack."""
        shapes = self.selected_shapes()
        if not shapes:
            self.show_status("Select one or more layers to move to the bottom.")
            return
        ids = {s["id"] for s in shapes}
        if {s["id"] for s in self.doc["shapes"][:len(ids)]} == ids:
            self.show_status("Already at the bottom.")
            return
        self.reorder_selection("back")
        self.show_status(f"Moved {len(ids)} layer(s) to the bottom.")

    def reorder_selection(self, where):
        shapes = self.selected_shapes()
        if not shapes:
            return
        if len(shapes) == len(self.doc["shapes"]):
            return
        self.push_undo()
        sel_ids = set(self.selection)
        picked = [s for s in self.doc["shapes"] if s["id"] in sel_ids]
        rest = [s for s in self.doc["shapes"] if s["id"] not in sel_ids]
        self.doc["shapes"] = rest + picked if where == "front" else picked + rest
        self.doc_changed()
        self.show_status("Brought to front." if where == "front" else "Sent to back.")

    # ==================================================================
    # selection-level commands (keyboard / layers)
    # ==================================================================
    def delete_selected(self):
        shapes = self.selected_shapes()
        deletable = [s for s in shapes if not s.get("locked")]
        if not deletable:
            if shapes:
                self.show_status("Selected layers are locked. Unlock them before deleting.")
            return
        self.push_undo()
        ids = {s["id"] for s in deletable}
        self.doc["shapes"] = [s for s in self.doc["shapes"] if s["id"] not in ids]
        self.selection = [i for i in self.selection if i not in ids]
        self.sel_nodes = {n for n in self.sel_nodes if n[0] not in ids}
        self.doc_changed()
        self.show_status(f"Deleted {len(deletable)} shape(s).")

    def duplicate_selection(self):
        shapes = self.selected_shapes()
        if not shapes:
            self.show_status("Select something to duplicate.")
            return
        self.push_undo()
        new_ids = []
        regroup = {}
        for sh in shapes:
            dup = model.clone_shape(sh, new_ids=True)
            dup["locked"] = False
            self._regroup(dup, regroup)
            model.translate_shape(dup, 5.0, 5.0)
            self.doc["shapes"].append(dup)
            new_ids.append(dup["id"])
        self.selection = new_ids
        self.sel_nodes = set()
        self._text_undo_pushed = False
        self.doc_changed()
        self.show_status(
            f"Duplicated {len(new_ids)} shape(s) (+{self.units.label(5.0, 1)} offset).")

    @staticmethod
    def _regroup(shape, mapping):
        """Give a copied shape a fresh group id (shared by copies of one group)."""
        gid = shape.get("group")
        if gid:
            if gid not in mapping:
                mapping[gid] = model.new_id("g")
            shape["group"] = mapping[gid]

    # ------------------------------------------------------------------
    # group / ungroup
    # ------------------------------------------------------------------
    def group_selection(self):
        shapes = self.selected_shapes()
        if len(shapes) < 2:
            self.show_status("Select two or more shapes to group them.")
            return
        self.push_undo()
        gid = model.new_id("g")
        ids = {s["id"] for s in shapes}
        for sh in shapes:
            sh["group"] = gid
        # Members become neighbours in the stacking order, at the level of
        # the front-most member (as in other sign software).
        doc_shapes = self.doc["shapes"]
        top = max(i for i, s in enumerate(doc_shapes) if s["id"] in ids)
        members = [s for s in doc_shapes if s["id"] in ids]
        below = [s for s in doc_shapes[:top + 1] if s["id"] not in ids]
        above = doc_shapes[top + 1:]
        self.doc["shapes"] = below + members + above
        self.doc_changed()
        self.show_status(f"Grouped {len(shapes)} shapes. Click any of them to select the group; "
                         "Ungroup (Ctrl+Shift+G) splits it again.")

    def ungroup_selection(self):
        shapes = [s for s in self.selected_shapes() if s.get("group")]
        if not shapes:
            self.show_status("The selection has no groups to ungroup.")
            return
        self.push_undo()
        n = len({s["group"] for s in shapes})
        for sh in shapes:
            sh.pop("group", None)
        self.doc_changed()
        self.show_status(f"Ungrouped {n} group(s).")

    # ------------------------------------------------------------------
    # step and repeat / serialize
    # ------------------------------------------------------------------
    @staticmethod
    def serialize_text(text, offset):
        """Add ``offset`` to the last number in ``text``, keeping zero padding."""
        import re
        matches = list(re.finditer(r"\d+", text))
        if not matches:
            return text
        m = matches[-1]
        digits = m.group(0)
        value = max(0, int(digits) + int(offset))
        new = str(value).zfill(len(digits)) if digits.startswith("0") else str(value)
        return text[:m.start()] + new + text[m.end():]

    def step_and_repeat(self, columns=None, rows=None, gap_x=None, gap_y=None,
                        serialize=None, increment=1):
        shapes = self.selected_shapes()
        if not shapes:
            self.show_status("Select something to step and repeat.")
            return
        if columns is None:
            from .dialogs import StepRepeatDialog
            has_number = any(s.get("type") == "text" and any(ch.isdigit() for ch in s.get("text", ""))
                             for s in shapes)
            dlg = StepRepeatDialog(self, serialize_default=has_number)
            if dlg.exec() != QDialog.Accepted:
                return
            columns, rows, gap_x, gap_y, serialize, increment = dlg.values()
        columns, rows = max(1, int(columns)), max(1, int(rows))
        gap_x, gap_y = float(gap_x or 0.0), float(gap_y or 0.0)
        if columns * rows < 2:
            self.show_status("Step and Repeat needs at least two copies (columns × rows).")
            return
        bb = self._selection_bbox()
        if bb is None:
            return
        step_x = (bb[2] - bb[0]) + gap_x
        step_y = (bb[3] - bb[1]) + gap_y
        self.push_undo()
        new_ids = [s["id"] for s in shapes]
        numbered = 0
        index = 0
        for r in range(rows):
            for c in range(columns):
                if r == 0 and c == 0:
                    continue
                index += 1
                regroup = {}
                for sh in shapes:
                    dup = model.clone_shape(sh, new_ids=True)
                    dup["locked"] = False
                    self._regroup(dup, regroup)
                    model.translate_shape(dup, c * step_x, r * step_y)
                    if serialize and dup.get("type") == "text":
                        new_text = self.serialize_text(dup.get("text", ""), index * increment)
                        if new_text != dup.get("text"):
                            dup["text"] = new_text
                            self._reoutline_text(dup)
                            numbered += 1
                    self.doc["shapes"].append(dup)
                    new_ids.append(dup["id"])
        self.selection = new_ids
        self.sel_nodes = set()
        self._text_undo_pushed = False
        self.doc_changed()
        msg = f"Step and Repeat: {columns} × {rows} = {columns * rows} copies."
        if serialize:
            msg += f" Numbered {numbered} text object(s)." if numbered else \
                " No numbers found in the selected text to serialize."
        self.show_status(msg)

    # ------------------------------------------------------------------
    # knife / eraser
    # ------------------------------------------------------------------
    def _edit_targets(self):
        shapes = self.selected_shapes()
        if shapes:
            return [s for s in bitmaps.vector_only(shapes) if not s.get("locked")]
        return [s for s in bitmaps.vector_only(self.doc["shapes"])
                if s.get("visible", True) and not s.get("locked")]

    def knife_cut(self, p0, p1):
        """Cut shapes along the segment p0–p1 into separate pieces."""
        results = []
        for sh in self._edit_targets():
            pieces = geometry.knife_subpaths(sh.get("subpaths", []), p0, p1)
            if pieces:
                results.append((sh, pieces))
        if not results:
            self.show_status("The knife line must cross right over a shape (or a path) to cut it.")
            return 0
        self.push_undo()
        new_ids = []
        for sh, pieces in results:
            idx = self.doc["shapes"].index(sh)
            base = copy.deepcopy(sh)
            self._make_path_in_place(base)
            base.pop("shape_kind", None)
            base.pop("corner_radius", None)
            name = base.get("name") or "Path"
            made = []
            for k, subs in enumerate(pieces, start=1):
                part = copy.deepcopy(base)
                part["id"] = model.new_id()
                part["subpaths"] = subs
                part["name"] = f"{name} {k}"
                made.append(part)
                new_ids.append(part["id"])
            self.doc["shapes"][idx:idx + 1] = made
        self.selection = new_ids
        self.sel_nodes = set()
        self.doc_changed()
        self.show_status(f"Knife: cut {len(results)} shape(s) into {len(new_ids)} pieces.")
        return len(new_ids)

    def erase_stroke(self, points, width=None):
        """Erase a round brush stroke from the shapes it touches."""
        if width is None:
            width = self.units.mm(self.eraser_size_spin)
        changed = []
        for sh in self._edit_targets():
            rest = geometry.erase_subpaths(sh.get("subpaths", []), points, width)
            if rest is not None:
                changed.append((sh, rest))
        if not changed:
            return 0
        self.push_undo()
        removed = set()
        for sh, rest in changed:
            if rest:
                self._make_path_in_place(sh)
                sh.pop("shape_kind", None)
                sh.pop("corner_radius", None)
                sh["subpaths"] = rest
            else:
                removed.add(sh["id"])
        if removed:
            self.doc["shapes"] = [s for s in self.doc["shapes"] if s["id"] not in removed]
            self.selection = [i for i in self.selection if i not in removed]
        self.sel_nodes = set()
        self.doc_changed()
        self.show_status(f"Erased from {len(changed)} shape(s)"
                         + (f"; {len(removed)} erased completely." if removed else "."))
        return len(changed)

    # ------------------------------------------------------------------
    # distort / envelope
    # ------------------------------------------------------------------
    def distort_selection(self, style=None, amount=None):
        shapes = bitmaps.vector_only(self.selected_shapes())
        if not shapes:
            self.show_status("Select the artwork or text to distort.")
            return
        pairs = [(sh, copy.deepcopy(sh)) for sh in shapes]
        bb = self._selection_bbox()

        def restore():
            for sh, original in pairs:
                sh.clear()
                sh.update(copy.deepcopy(original))

        def apply(st, am):
            restore()
            if abs(am) < 1e-9:
                return
            for sh, _ in pairs:
                self._make_path_in_place(sh)
                sh.pop("shape_kind", None)
                sh.pop("corner_radius", None)
                sh["subpaths"] = geometry.distort_subpaths(sh["subpaths"], st, am, bbox=bb)

        if style is None:
            from .dialogs import DistortDialog
            dlg = DistortDialog(self)

            def preview(st, am):
                apply(st, am)
                self.canvas.update()
            dlg.changed.connect(preview)
            preview(*dlg.values())
            accepted = dlg.exec() == QDialog.Accepted
            style, amount = dlg.values()
            restore()  # back to the original before recording undo
            if not accepted:
                self.canvas.update()
                return
        if abs(float(amount)) < 1e-9:
            return
        self.push_undo()
        apply(style, float(amount))
        self.sel_nodes = set()
        self.doc_changed()
        self.show_status(f"Distorted {len(shapes)} shape(s): {style} {amount * 100:+.0f}%.")

    # ------------------------------------------------------------------
    # stripes / rhinestones
    # ------------------------------------------------------------------
    def stripe_selection(self, stripe=None, gap=None, angle=0.0):
        shapes = [s for s in bitmaps.vector_only(self.selected_shapes()) if not s.get("locked")]
        if not shapes:
            self.show_status("Select closed shapes or text to stripe.")
            return
        if stripe is None:
            from .dialogs import StripesDialog
            dlg = StripesDialog(self)
            if dlg.exec() != QDialog.Accepted:
                return
            stripe, gap, angle = dlg.values()
        results = [(sh, geometry.stripe_subpaths(sh.get("subpaths", []), stripe, gap, angle))
                   for sh in shapes]
        results = [(sh, subs) for sh, subs in results if subs]
        if not results:
            self.show_status("Stripes need closed shapes with some area.")
            return
        self.push_undo()
        for sh, subs in results:
            self._make_path_in_place(sh)
            sh.pop("shape_kind", None)
            sh.pop("corner_radius", None)
            sh["subpaths"] = subs
        self.sel_nodes = set()
        self.doc_changed()
        self.show_status(f"Striped {len(results)} shape(s): {self.units.label(stripe, 2)} "
                         f"stripes, {self.units.label(gap, 2)} gaps at {angle:g}°.")

    def rhinestone_selection(self, stone=None, gap=None, mode="outline", clearance=0.2):
        shapes = bitmaps.vector_only(self.selected_shapes())
        if not shapes:
            self.show_status("Select the artwork or text to turn into a rhinestone template.")
            return
        if stone is None:
            from .dialogs import RhinestoneDialog
            dlg = RhinestoneDialog(self)
            if dlg.exec() != QDialog.Accepted:
                return
            stone, gap, mode, clearance = dlg.values()
        centers = []
        for sh in shapes:
            centers.extend(geometry.rhinestone_centers(sh.get("subpaths", []), stone, gap, mode))
        if not centers:
            self.show_status("No room for stones — use smaller stones or larger artwork.")
            return
        hole = (float(stone) + float(clearance)) / 2.0
        subs = []
        for x, y in centers:
            subs.extend(model.ellipse_subpaths(x, y, hole, hole))
        self.push_undo()
        template = model.make_shape(subpaths=subs, name=f"Rhinestones ({len(centers)})",
                                    fill="#f59e0b", stroke=None, stroke_width=0.0)
        self.doc["shapes"].append(template)
        self.selection = [template["id"]]
        self.sel_nodes = set()
        self.doc_changed()
        self.show_status(f"Rhinestone template: {len(centers)} stones of {stone:g} mm "
                         f"(holes {self.units.label(hole * 2, 2)}). Hide or delete the "
                         "artwork before cutting the template.")

    # ------------------------------------------------------------------
    # nesting
    # ------------------------------------------------------------------
    def nest_width_default(self):
        """Roll width to nest into: usable media width, else the page width."""
        s = self.doc["settings"]
        media_w = s.get("media_w")
        if media_w:
            left, right = cutters.side_margins(s)
            return max(10.0, float(media_w) - left - right)
        return float(self.doc["page"]["w"])

    def nest_selection(self, width=None, spacing=None, allow_rotate=None):
        """Pack the selection (or every unlocked shape) to use the least vinyl."""
        from .. import nesting
        if not self.selected_shapes():
            ids = [s["id"] for s in self.doc["shapes"]
                   if s.get("visible", True) and not s.get("locked")]
            self.selection = ids
        units = self._selection_units()
        if len(units) < 1:
            self.show_status("Nothing to nest — draw or import some artwork first.")
            return
        if width is None:
            from .dialogs import NestDialog
            dlg = NestDialog(self, width=self.nest_width_default())
            if dlg.exec() != QDialog.Accepted:
                self._sync_shape_panel()
                return
            width, spacing, allow_rotate = dlg.values()
        spacing = float(spacing or 0.0)
        sizes = [(bb[2] - bb[0], bb[3] - bb[1]) for _, bb in units]
        before = max(bb[3] for _, bb in units) - min(bb[1] for _, bb in units)
        placements, length = nesting.nest_rects(sizes, float(width), spacing, bool(allow_rotate))
        self.push_undo()
        turned = 0
        for (shapes, bb), (x, y, rot) in zip(units, placements):
            if rot:
                turned += 1
                cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
                for sh in shapes:
                    self._make_path_in_place(sh)
                    sh["subpaths"] = model.rotate_subpaths(sh["subpaths"], 90, cx, cy)
                hw, hh = (bb[3] - bb[1]) / 2.0, (bb[2] - bb[0]) / 2.0
                bb = (cx - hw, cy - hh, cx + hw, cy + hh)
            for sh in shapes:
                model.translate_shape(sh, x - bb[0], y - bb[1])
        self.sel_nodes = set()
        self.doc_changed()
        msg = (f"Nested {len(units)} item(s) into {self.units.label(float(width), 1)} width: "
               f"{self.units.label(length, 1)} of material used")
        if before > 0:
            msg += f" (artwork spanned {self.units.label(before, 1)} before)"
        if turned:
            msg += f"; {turned} turned 90°"
        self.show_status(msg + ".")

    # ------------------------------------------------------------------
    # shadow
    # ------------------------------------------------------------------
    def add_shadow(self, style=None, dx=None, dy=None, color=None, knockout=True):
        shapes = bitmaps.vector_only(self.selected_shapes())
        if not shapes:
            self.show_status("Select the shapes or text to add a shadow to.")
            return
        if style is None:
            from .dialogs import ShadowDialog
            dlg = ShadowDialog(self)
            if dlg.exec() != QDialog.Accepted:
                return
            style, dx, dy, color, knockout = dlg.values()
        subs = geometry.shadow_subpaths([s.get("subpaths", []) for s in shapes],
                                        float(dx), float(dy), style=style, knockout=knockout)
        if not subs:
            self.show_status("The shadow came out empty — try a larger offset or turn off Cut out.")
            return
        self.push_undo()
        shadow = model.make_shape(subpaths=subs, name="Block shadow" if style == "block"
                                  else "Drop shadow", fill=color or "#475569", stroke=None,
                                  stroke_width=0.0)
        ids = {s["id"] for s in shapes}
        lowest = min(i for i, s in enumerate(self.doc["shapes"]) if s["id"] in ids)
        self.doc["shapes"].insert(lowest, shadow)
        self.selection = [shadow["id"]]
        self.sel_nodes = set()
        self.doc_changed()
        self.show_status(f"{shadow['name']} added behind the selection as a separate colour "
                         "(turn on Separate passes by colour to cut it as its own pass).")

    # ------------------------------------------------------------------
    # text case
    # ------------------------------------------------------------------
    def change_case(self, mode):
        texts = [s for s in self.selected_shapes() if s.get("type") == "text"]
        if not texts:
            self.show_status("Select text to change its case.")
            return
        if self.text_timer.isActive():
            # commit any typing still waiting to be applied first
            self.text_timer.stop()
            self._apply_text_edit()
            texts = [s for s in self.selected_shapes() if s.get("type") == "text"]
        if self.text_edit.hasFocus():
            self.canvas.setFocus(Qt.OtherFocusReason)
        conv = {"upper": str.upper, "lower": str.lower, "title": str.title}[mode]
        changed = [s for s in texts if conv(s.get("text", "")) != s.get("text", "")]
        if not changed:
            return
        self.push_undo()
        for sh in changed:
            sh["text"] = conv(sh.get("text", ""))
            self._reoutline_text(sh)
        self.doc_changed()

    def select_all(self):
        ids = [s["id"] for s in self.doc["shapes"] if s.get("visible", True) and not s.get("locked")]
        self.set_selection(ids)
        self.show_status(f"Selected {len(ids)} shape(s).")

    def nudge_selection(self, dx, dy):
        shapes = [s for s in self.selected_shapes() if not s.get("locked")]
        if not shapes:
            return
        self.push_undo()
        for sh in shapes:
            model.translate_shape(sh, dx, dy)
        self.doc_changed()

    # ------------------------------------------------------------------
    # layers panel
    # ------------------------------------------------------------------
    def _on_layers_selection(self):
        if getattr(self, "_layers_guard", False) or self.updating:
            return
        ids = [it.data(Qt.UserRole) for it in self.layers.selectedItems()]
        if set(ids) != set(self.selection):
            self.set_selection(ids)

    def _on_layer_item_changed(self, item):
        if getattr(self, "_layers_guard", False) or self.updating:
            return
        sid = item.data(Qt.UserRole)
        sh = self.shape_by_id(sid)
        if sh is None:
            return
        visible = item.checkState() == Qt.Checked
        if bool(sh.get("visible", True)) == visible:
            return
        self.push_undo()
        sh["visible"] = visible
        self.doc_changed()

    def _selected_layer_ids(self):
        ids = [it.data(Qt.UserRole) for it in self.layers.selectedItems() if it.isSelected()]
        return ids or list(self.selection)

    def _move_layer(self, direction):
        ids = self._selected_layer_ids()
        if len(ids) != 1:
            self.show_status("Select one layer to reorder.")
            return
        sid = ids[0]
        shapes = self.doc["shapes"]
        idx = next((i for i, s in enumerate(shapes) if s["id"] == sid), None)
        if idx is None:
            return
        new_idx = idx + direction
        if new_idx < 0 or new_idx >= len(shapes):
            return
        self.push_undo()
        sh = shapes.pop(idx)
        shapes.insert(new_idx, sh)
        self.doc_changed()
        self.show_status("Moved layer forward." if direction > 0 else "Moved layer backward.")

    def rename_layer(self):
        ids = self._selected_layer_ids()
        if len(ids) != 1:
            return
        sh = self.shape_by_id(ids[0])
        if sh is None:
            return
        name, ok = QInputDialog.getText(self, "Rename layer", "Layer name:", text=sh.get("name", "Shape"))
        if not ok or not name.strip():
            return
        self.push_undo()
        sh["name"] = name.strip()
        self.doc_changed()

    def toggle_lock_layers(self):
        shapes = self.selected_shapes()
        if not shapes:
            self.show_status("Select a layer to lock or unlock.")
            return
        self.push_undo()
        target = not all(s.get("locked") for s in shapes)
        for sh in shapes:
            sh["locked"] = target
        self.doc_changed()
        self.show_status("Locked selected layer(s)." if target else "Unlocked selected layer(s).")

    # ==================================================================
    # cut / output
    # ==================================================================
    def _refresh_preview(self, verbose=False):
        settings = self.doc["settings"]
        self.toolpath = cutters.build_toolpath(self.doc["shapes"], self.doc["page"], settings)
        st = self.toolpath["stats"]
        if st["contours"] == 0:
            self.preview_stats.setText("Nothing to cut yet — draw or import a shape, or check layer visibility.")
        else:
            m, s = divmod(int(round(st["estimated_seconds"])), 60)
            passes = int(st.get("passes", 1) or 1)
            head = f"{st['contours']} contours · {st['points']} points"
            if settings.get("by_color") and passes > 1:
                head = f"{st['contours']} contours · {passes} colour passes · {st['points']} points"
            text = (f"{head}\n"
                    f"Cut {self.units.label(st['cut_length_mm'], 1)} · "
                    f"Travel {self.units.label(st['travel_length_mm'], 1)}\n"
                    f"Estimated time {m}:{s:02d}")
            colors = st.get("colors") or []
            if settings.get("by_color") and len(colors) > 1:
                parts = []
                for c in colors[:5]:
                    parts.append(f"P{c['pass']} {c['color']} ×{c['contours']}")
                if len(colors) > 5:
                    parts.append(f"+{len(colors) - 5} more")
                text += "\n" + " · ".join(parts)
            self.preview_stats.setText(text)
            if verbose:
                extra = f" in {passes} colour passes" if settings.get("by_color") and passes > 1 else ""
                self.show_status(
                    f"Toolpath ready: {st['contours']} contours{extra}, "
                    f"{self.units.label(st['cut_length_mm'], 1)} to cut. "
                    "Coloured numbers show the cut order; dashed lines are pen-up travel.")
        self.canvas.update()
        self._update_sel_label()

    def toggle_preview(self, checked=None):
        on = self.preview_btn.isChecked() if checked is None else bool(checked)
        if self.preview_on == on:
            return
        self.preview_on = on
        if self.preview_btn.isChecked() != on:
            self.preview_btn.blockSignals(True)
            self.preview_btn.setChecked(on)
            self.preview_btn.blockSignals(False)
        if on:
            self._refresh_preview(verbose=True)
        else:
            self.toolpath = None
            self.preview_stats.setText("Turn on preview to inspect cut order and travel.")
            self.show_status("Toolpath preview off.")
            self.canvas.update()
            self._update_sel_label()

    def refresh_ports(self, initial=False):
        current = self.port_combo.currentText().strip()
        all_ports = serial_send.list_serial_ports()
        show_all = (self.show_all_ports_chk.isChecked()
                    if hasattr(self, "show_all_ports_chk") else False)
        ports = all_ports if show_all else [p for p in all_ports if p.get("is_usb")]
        shown_devices = {p.get("device") for p in ports}
        hidden_devices = {p.get("device") for p in all_ports} - shown_devices
        hidden = len(all_ports) - len(ports)
        # Ignore a stale hidden legacy selection (for example /dev/ttyS31
        # carried over from an earlier scan) when real USB adapters are shown,
        # so Scan selects the Keyspan/FTDI/etc. adapter instead.
        stale_hidden = bool(current) and current in hidden_devices
        prev = self.updating
        self.updating = True
        try:
            self.port_combo.clear()
            for p in ports:
                self.port_combo.addItem(p["device"], p["device"])
                desc = p.get("description") or ""
                hwid = p.get("hwid") or ""
                tip = " · ".join(part for part in (desc, hwid) if part)
                if tip:
                    self.port_combo.setItemData(
                        self.port_combo.count() - 1, tip, Qt.ToolTipRole)
            if current and not stale_hidden:
                self.port_combo.setEditText(current)
            elif ports:
                self.port_combo.setCurrentIndex(0)
            elif current:
                # No visible replacements: keep a manually used legacy port.
                self.port_combo.setEditText(current)
            elif self.doc["settings"].get("port"):
                self.port_combo.setEditText(self.doc["settings"]["port"])
        finally:
            self.updating = prev
        if not initial:
            if ports:
                labels = []
                for p in ports:
                    desc = (p.get("description") or "").strip()
                    if desc and desc.lower() not in ("n/a", "none"):
                        labels.append(f"{p['device']} ({desc})")
                    else:
                        labels.append(p["device"])
                suffix = (f" · {hidden} other port(s) hidden — tick Show all ports"
                          if hidden > 0 else "")
                self.show_status(
                    f"Found {len(ports)} USB / serial port(s): "
                    + ", ".join(labels) + suffix)
            elif hidden > 0:
                self.show_status(
                    f"No USB serial adapters detected ({hidden} legacy port(s) "
                    "hidden — tick Show all ports, or type its device path).")
            else:
                self.show_status("No USB / serial ports detected. Connect the cutter and press Scan, or type its device path.")

    def _on_port_text(self, text):
        if self.updating:
            return
        self._pending_port = text.strip()
        self._save_preferences()

    def open_cutter_preview(self):
        """Open the production-manager cutter preview and apply its settings."""
        dlg = CutterPreviewDialog(self, self.doc)
        if dlg.exec() != QDialog.Accepted:
            return False
        values = dlg.values()
        old = self.doc["settings"]
        changed = False
        for key, value in values.items():
            cur = old.get(key)
            if isinstance(value, bool) or isinstance(cur, bool):
                if bool(cur) != bool(value):
                    changed = True
                    break
            elif isinstance(value, (int, float)) and isinstance(cur, (int, float)):
                if abs(float(cur) - float(value)) > 1e-9:
                    changed = True
                    break
            elif cur != value:
                changed = True
                break
        if changed:
            self.push_undo()
            self.doc["settings"].update(values)
            self._settings_changed()
        self._save_preferences()
        preview = cutters.build_preview(self.doc["shapes"], self.doc["page"],
                                        self.doc["settings"])
        job = preview.get("job") or {}
        media = preview.get("media") or {}
        if preview.get("fits", True):
            fit_txt = "fits"
        elif preview.get("in_margin") and not preview.get("outside_media"):
            fit_txt = "enters roller/track margin"
        else:
            fit_txt = "extends beyond substrate"
        self.show_status(
            f"Cutter preview: {job.get('copies', 1)} × "
            f"{self.units.label(job.get('w', 0.0), 1)} × {self.units.label(job.get('h', 0.0), 1)} "
            f"job on {self.units.label(media.get('w', 0.0), 1)} × "
            f"{self.units.label(media.get('h', 0.0), 1)} substrate — {fit_txt}.")
        self.canvas.update()
        return True

    def _build_cutter_output(self):
        settings = self.doc["settings"]
        preview = cutters.build_preview(self.doc["shapes"], self.doc["page"], settings)
        tp = preview["toolpath"]
        if tp["stats"]["contours"] == 0:
            return None, None
        out = cutters.generate_output(tp, self.doc["page"], settings)
        return tp, out

    def save_cutter_file(self):
        settings = self.doc["settings"]
        tp, out = self._build_cutter_output()
        if tp is None:
            self.show_status("Nothing to cut — add a visible shape first.")
            return
        prof = cutters.get_profile(settings.get("profile", "hpgl"))
        ext = prof["ext"]
        base_dir = os.path.dirname(self.current_path) if self.current_path else os.path.expanduser("~")
        default = os.path.join(base_dir, cutters.suggested_filename(settings))
        path, _ = QFileDialog.getSaveFileName(self, "Save cutter file", default,
                                             f"Cutter output (*.{ext});;All files (*)")
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += "." + ext
        try:
            with open(path, "w", encoding="ascii", errors="replace", newline="") as fh:
                fh.write(out)
        except OSError as exc:
            QMessageBox.critical(self, "Save failed", f"Could not write {path}:\n{exc}")
            return
        self.show_status(f"Saved {path} — {len(out):,} bytes, {tp['stats']['contours']} contours.")

    def send_to_cutter(self):
        if self.worker is not None and self.worker.isRunning():
            return
        port = self.port_combo.currentText().strip()
        if not port:
            QMessageBox.warning(self, "Send to cutter",
                                "Choose or type a USB / serial port first (use Scan to look for connected cutters).")
            return
        tp, out = self._build_cutter_output()
        if tp is None:
            QMessageBox.information(self, "Send to cutter", "There is nothing to cut yet.")
            return
        baud = int(self.baud_combo.currentData())
        flow = self.flow_combo.currentData()
        data_bits = int(self.data_bits_combo.currentData())
        parity = self.parity_combo.currentData()
        stop_bits = float(self.stop_bits_combo.currentData())
        data = out.encode("ascii", errors="replace")
        if self.doc["settings"].get("port") != port:
            self.doc["settings"]["port"] = port
            self.dirty = True
            self._update_title()
        self._save_preferences()
        self._sending_port = port
        self._sending_bytes = len(data)
        self.send_btn.setEnabled(False)
        self.send_btn.setText(" Sending…")
        self.send_progress.setRange(0, max(1, len(data)))
        self.send_progress.setValue(0)
        self.send_progress.setFormat("%p%")
        self.send_progress.setVisible(True)
        self.worker = SendWorker(port, data, baud, flow, data_bits, parity,
                                 stop_bits, self)
        self.worker.progress.connect(self._on_send_progress)
        self.worker.succeeded.connect(self._on_send_done)
        self.worker.failed.connect(self._on_send_failed)
        self.worker.finished.connect(self._on_send_finished)
        self.worker.start()
        parity_short = {"none": "N", "even": "E", "odd": "O",
                        "mark": "M", "space": "S"}.get(parity, parity)
        framing = f"{data_bits}{parity_short}{stop_bits:g}"
        self.show_status(f"Sending {len(data):,} bytes ({tp['stats']['contours']} contours) to {port} at {baud} baud, {framing}…")

    def _on_send_progress(self, sent, total):
        self.send_progress.setValue(min(sent, self.send_progress.maximum()))

    def _on_send_done(self, sent):
        self.show_status(f"Sent {sent:,} bytes to {self._sending_port}.")
        QMessageBox.information(self, "Send to cutter",
                                f"Sent {sent:,} bytes to {self._sending_port}.")

    def _on_send_failed(self, message):
        self.show_status(f"Send failed: {message}")
        QMessageBox.warning(
            self, "Send to cutter",
            f"Sending to {self._sending_port} failed:\n\n{message}\n\n"
            "Check that the correct USB / serial adapter is selected, that it "
            "is connected, and that no other program is using the port.")

    def _on_send_finished(self):
        self.send_btn.setEnabled(True)
        self.send_btn.setText(" Send to cutter")
        self.send_progress.setVisible(False)
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None

    # ==================================================================
    # view
    # ==================================================================
    def canvas_view_changed(self):
        pct = f"{self.zoom * 100:.0f}%" if self.zoom >= 0.1 else f"{self.zoom * 100:.1f}%"
        self.zoom_label.setText(pct)
        self.zoom_status_label.setText(pct)
        self.canvas.update()

    def fit_view(self):
        cw = max(120, self.canvas.width())
        ch = max(120, self.canvas.height())
        pw = float(self.doc["page"]["w"])
        ph = float(self.doc["page"]["h"])
        margin = 56.0
        self.zoom = max(0.005, min((cw - margin * 2) / max(pw, 1e-6), (ch - margin * 2) / max(ph, 1e-6)))
        self.pan_x = (cw - pw * self.zoom) / 2.0
        self.pan_y = (ch - ph * self.zoom) / 2.0
        self.canvas_view_changed()

    def zoom_step(self, factor):
        from PySide6.QtCore import QPointF
        center = QPointF(self.canvas.width() / 2.0, self.canvas.height() / 2.0)
        self.zoom_at(center, factor)

    def zoom_at(self, pos, factor):
        if pos is None:
            return
        world_x = (pos.x() - self.pan_x) / self.zoom
        world_y = (pos.y() - self.pan_y) / self.zoom
        new_zoom = max(0.005, min(500.0, self.zoom * factor))
        if abs(new_zoom - self.zoom) < 1e-12:
            return
        self.zoom = new_zoom
        self.pan_x = pos.x() - world_x * self.zoom
        self.pan_y = pos.y() - world_y * self.zoom
        self.canvas_view_changed()

    def _finish_initial_fit(self):
        """Fit the page once the window and canvas have their real layout."""
        if not self._fit_pending or not self.isVisible():
            return
        if not self.canvas.isVisible() or self.canvas.width() < 120 or self.canvas.height() < 120:
            QTimer.singleShot(25, self._finish_initial_fit)
            return
        self._fit_pending = False
        self.fit_view()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._fit_pending:
            QTimer.singleShot(0, self._finish_initial_fit)
            return
        # keep the page in view proportionally on resize
        self.canvas.update()

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_sidebar_applied", False):
            self._sidebar_applied = True
            self.set_sidebar_width(self.sidebar_width)
        if self._fit_pending:
            QTimer.singleShot(0, self._finish_initial_fit)

    # ==================================================================
    # file actions
    # ==================================================================
    def _has_unsaved_content(self):
        """True only when the canvas has shapes and unsaved changes."""
        return bool(self.doc.get("shapes")) and bool(self.dirty)

    def _maybe_save(self):
        if not self._has_unsaved_content():
            return True
        ret = QMessageBox.question(
            self, APP_NAME, "Save changes to the current design?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if ret == QMessageBox.Save:
            return self.save_project()
        return ret == QMessageBox.Discard

    def _reset_editor_state(self):
        self.selection = []
        self.sel_nodes = set()
        self.undo_stack = []
        self.redo_stack = []
        self._text_undo_pushed = False
        self.text_timer.stop()
        self.canvas.drag = None
        self.canvas.pen = None
        self._prune_selection()
        self._sync_document_panel()
        self._sync_cut_panel()
        self._sync_shape_panel()
        self._sync_layers()
        if self.preview_on:
            self._refresh_preview()
        else:
            self.preview_stats.setText("Turn on preview to inspect cut order and travel.")
        self._update_title()
        self._update_undo_buttons()
        self._update_sel_label()
        self.canvas.update()
        self.fit_view()

    def new_document(self):
        if not self._maybe_save():
            return
        self.doc = self._apply_saved_preferences(model.new_document())
        self.current_path = None
        self.dirty = False
        self._reset_editor_state()
        self.set_tool("select")
        self.show_status("New design started.")

    def open_project(self, path=None):
        if not self._maybe_save():
            return
        if not path:
            start_dir = os.path.dirname(self.current_path) if self.current_path else os.path.expanduser("~")
            path, _ = QFileDialog.getOpenFileName(self, "Open", start_dir, OPEN_FILTERS)
            if not path:
                return
        self.open_path(path)

    def open_path(self, path):
        """Open a project, or any importable file as a new untitled document."""
        ext = os.path.splitext(path)[1].lower()
        if ext and ext != ".plexisign":
            return self._open_as_new_document(path)
        try:
            doc = formats.load_project(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Open failed", f"Could not open {path}:\n{exc}")
            return False
        self.doc = doc
        self.current_path = path
        self.dirty = False
        self._reset_editor_state()
        self.set_tool("select")
        self.show_status(f"Opened {path} — {len(doc['shapes'])} shape(s).")
        return True

    def _normalise_save_path(self, path, selected_filter=""):
        """Resolve the format from the chosen filter and typed extension."""
        ext = os.path.splitext(path)[1].lower()
        filter_ext = None
        for label, suffix in SAVE_FORMAT_FILTERS:
            if selected_filter == label:
                filter_ext = suffix
                break
        if not ext:
            path += filter_ext or ".plexisign"
            ext = filter_ext or ".plexisign"
        elif ext == ".plexisign" and filter_ext and filter_ext != ".plexisign":
            path = os.path.splitext(path)[0] + filter_ext
            ext = filter_ext
        return path, ext

    def _export_to(self, path, ext):
        """Write the current design in the format implied by ``ext``."""
        try:
            if ext == ".svg":
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(formats.export_svg(self.doc))
                label = "SVG artwork"
            elif ext == ".dxf":
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(formats.export_dxf(self.doc))
                label = "DXF cut paths"
            elif ext == ".png":
                formats.export_png(self.doc, path)
                label = "PNG image"
            elif ext == ".webp":
                formats.export_webp(self.doc, path)
                label = "WebP image"
            elif ext == ".pdf":
                formats.export_pdf(self.doc, path)
                label = "PDF artwork"
            elif ext == ".eps":
                formats.export_eps(self.doc, path)
                label = "EPS artwork"
            elif ext == ".ai":
                formats.export_ai(self.doc, path)
                label = "AI artwork"
            else:
                QMessageBox.critical(self, "Export failed",
                                     f"Unsupported file format: {ext or '(none)'}")
                return False
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Export failed", f"Could not write {path}:\n{exc}")
            return False
        self.show_status(f"Exported {label} to {path}.")
        return True

    def save_project(self, save_as=False):
        path = self.current_path
        if save_as or not path:
            base_dir = os.path.dirname(path) if path else os.path.expanduser("~")
            default = path if path else os.path.join(base_dir, "untitled.plexisign")
            filters = ";;".join(label for label, _ in SAVE_FORMAT_FILTERS)
            filters += ";;All files (*)"
            path, selected = QFileDialog.getSaveFileName(
                self, "Save As / Export", default, filters)
            if not path:
                return False
            path, ext = self._normalise_save_path(path, selected)
            if ext != ".plexisign":
                return self._export_to(path, ext)
        try:
            formats.save_project(self.doc, path)
        except OSError as exc:
            QMessageBox.critical(self, "Save failed", f"Could not save {path}:\n{exc}")
            return False
        self.current_path = path
        self.dirty = False
        if self.doc["settings"].get("port"):
            pass
        self._update_title()
        self.show_status(f"Saved {path}.")
        return True

    def _open_as_new_document(self, path):
        """Start a new document from an SVG / DXF / PDF / AI / EPS file or image."""
        ext = os.path.splitext(path)[1].lower()
        page = None
        res = None
        if ext in importers.IMAGE_EXTENSIONS:
            if QPixmap(path).isNull():
                QMessageBox.critical(self, "Open failed", f"Could not read {path} as an image.")
                return False
        elif ext != ".svg":
            try:
                res = importers.load_vector_file(path, page_h=float(self.doc["page"]["h"]))
            except Exception as exc:  # noqa: BLE001
                QMessageBox.critical(self, "Open failed", f"Could not open {path}:\n{exc}")
                return False
            if not res["shapes"]:
                msg = "No drawable shapes were found in this file."
                if res.get("notes"):
                    msg += "\n\n" + "\n".join(res["notes"][:3])
                QMessageBox.information(self, "Open", msg)
                return False
            page = res.get("page")
        keep_page = dict(self.doc["page"])
        doc = self._apply_saved_preferences(model.new_document())
        doc["page"] = ({"w": max(1.0, round(page["w"], 3)), "h": max(1.0, round(page["h"], 3))}
                       if page else keep_page)
        self.doc = doc
        self.current_path = None
        self._reset_editor_state()
        self.set_tool("select")
        if ext in importers.IMAGE_EXTENSIONS:
            ok = self.place_image(path) is not None
        elif ext == ".svg":
            ok = self.import_svg_path(path)
        else:
            ok = self._add_imported(res, path)
        # the file is the starting point of the new document, not an undo step
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._update_undo_buttons()
        self.dirty = bool(self.doc["shapes"])
        self._update_title()
        return ok

    def import_file(self):
        start_dir = os.path.dirname(self.current_path) if self.current_path else os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, "Import", start_dir, OPEN_FILTERS)
        if not path:
            return
        self.import_path(path)

    def import_path(self, path):
        """Add the artwork in ``path`` to the current design."""
        ext = os.path.splitext(path)[1].lower()
        if ext == ".svg":
            return self.import_svg_path(path)
        if ext in importers.IMAGE_EXTENSIONS:
            return self.place_image(path) is not None
        if ext == ".plexisign":
            try:
                other = formats.load_project(path)
            except Exception as exc:  # noqa: BLE001
                QMessageBox.critical(self, "Import failed", f"Could not import {path}:\n{exc}")
                return False
            regroup = {}
            shapes = []
            for sh in other["shapes"]:
                dup = model.clone_shape(sh, new_ids=True)
                self._regroup(dup, regroup)
                shapes.append(dup)
            return self._add_imported({"shapes": shapes, "notes": []}, path)
        try:
            res = importers.load_vector_file(path, page_h=float(self.doc["page"]["h"]))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Import failed", f"Could not import {path}:\n{exc}")
            return False
        return self._add_imported(res, path)

    def _add_imported(self, res, path):
        shapes = res["shapes"]
        if not shapes:
            msg = "No drawable shapes were found in this file."
            if res.get("notes"):
                msg += "\n\n" + "\n".join(res["notes"][:3])
            QMessageBox.information(self, "Import", msg)
            return False
        importers.place_on_page(shapes, self.doc["page"])
        self.push_undo()
        self.doc["shapes"].extend(shapes)
        self.selection = [s["id"] for s in shapes]
        self.sel_nodes = set()
        self._text_undo_pushed = False
        self.doc_changed()
        self.fit_view()
        msg = f"Imported {len(shapes)} shape(s) from {os.path.basename(path)}."
        if res.get("notes"):
            msg += " Note: " + res["notes"][0]
        self.show_status(msg)
        return True

    def import_svg(self):
        start_dir = os.path.dirname(self.current_path) if self.current_path else os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(self, "Import SVG", start_dir, "SVG files (*.svg);;All files (*)")
        if not path:
            return
        self.import_svg_path(path)

    def import_svg_path(self, path):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as fh:
                data = fh.read()
            res = formats.parse_svg(data)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Import failed", f"Could not import {path}:\n{exc}")
            return False
        shapes = res["shapes"]
        if not shapes:
            msg = "No drawable shapes were found in this SVG."
            if res.get("notes"):
                msg += "\n\n" + "\n".join(res["notes"][:3])
            QMessageBox.information(self, "Import SVG", msg)
            return False
        self.push_undo()
        self.doc["shapes"].extend(shapes)
        self.selection = [s["id"] for s in shapes]
        self.sel_nodes = set()
        self._text_undo_pushed = False
        self.doc_changed()
        self.fit_view()
        msg = f"Imported {len(shapes)} shape(s) from {os.path.basename(path)}."
        if res.get("notes"):
            msg += " Note: " + res["notes"][0]
        self.show_status(msg)
        return True

    # ------------------------------------------------------------------
    # bitmap tracing
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # Flexi-style trace tools
    # ------------------------------------------------------------------
    def _build_trace_options(self, tob):
        self.trace_box = QWidget()
        tl = QVBoxLayout(self.trace_box)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(6)

        def combo(items, current, tip):
            cb = QComboBox()
            for label, value in items:
                cb.addItem(label, value)
            cb.setCurrentIndex(max(0, cb.findData(current)))
            cb.setToolTip(tip)
            return cb

        def row_grid(rows):
            box = QWidget()
            g = QGridLayout(box)
            g.setContentsMargins(0, 0, 0, 0)
            g.setHorizontalSpacing(6)
            g.setVerticalSpacing(6)
            for r, (text, w) in enumerate(rows):
                if text is None:
                    g.addWidget(w, r, 0, 1, 2)
                    continue
                lbl = QLabel(text)
                lbl.setObjectName("Muted")
                g.addWidget(lbl, r, 0)
                g.addWidget(w, r, 1)
            g.setColumnStretch(1, 1)
            return box

        levels = [("None", "none"), ("Less", "less"), ("More", "more"), ("Most", "most")]
        self.trace_threshold = QSpinBox()
        self.trace_threshold.setRange(1, 254)
        self.trace_threshold.setValue(128)
        self.trace_threshold.setToolTip("Pixels darker than this are traced (lighter when "
                                        "Reverse image is ticked)")
        self.trace_noise = combo(levels, "less", "How much speckle and dust is ignored")
        self.trace_corners = combo(levels, "more", "How strongly sharp corners are kept "
                                   "(None: everything becomes smooth curves)")
        self.trace_tolerance = QSpinBox()
        self.trace_tolerance.setRange(0, 100)
        self.trace_tolerance.setValue(30)
        self.trace_tolerance.setSuffix(" %")
        self.trace_tolerance.setToolTip("Low: follow the bitmap closely (more points). "
                                        "High: smoother curves, fewer points")
        self.trace_basic_box = row_grid([("Threshold", self.trace_threshold),
                                         ("Noise reduction", self.trace_noise),
                                         ("Corners", self.trace_corners),
                                         ("Tolerance", self.trace_tolerance)])
        tl.addWidget(self.trace_basic_box)
        self.trace_resolution = combo([("Optimal", "optimal"), ("Full", "full"), ("1/2", "1/2"),
                                       ("1/4", "1/4"), ("1/8", "1/8")], "optimal",
                                      "Resolution the bitmap is traced at — lower is quicker "
                                      "with fewer points")
        self.trace_color_btn = ColorButton(default="#000000")
        self.trace_color_btn.setToolTip("Colour of the traced shapes")
        self.trace_color_btn.clicked.connect(self._on_trace_color)
        self.trace_reverse = QCheckBox("Reverse image")
        self.trace_reverse.setToolTip("Trace the light areas instead of the dark ones")
        tl.addWidget(row_grid([("Resolution", self.trace_resolution)]))
        self.trace_color_row = row_grid([("Colour", self.trace_color_btn)])
        tl.addWidget(self.trace_color_row)
        tl.addWidget(row_grid([(None, self.trace_reverse)]))

        # Color Trace
        self.trace_colors_spin = QSpinBox()
        self.trace_colors_spin.setRange(2, 16)
        self.trace_colors_spin.setValue(6)
        self.trace_colors_spin.setToolTip("Number of colours to reduce the bitmap to — use one "
                                          "or two more than you need to keep every colour")
        self.trace_edge = combo(levels, "less", "How much noise is removed while reducing "
                                "the colours")
        self.trace_color_list = QListWidget()
        self.trace_color_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.trace_color_list.setMaximumHeight(150)
        self.trace_color_list.setToolTip(
            "Ticked colours are traced (the background is skipped). Select colours and press "
            "Merge to trace them as the current (highlighted) colour")
        self.trace_merge_btn = QPushButton("Merge into current")
        self.trace_merge_btn.setObjectName("Tiny")
        self.trace_merge_btn.clicked.connect(self.merge_trace_colors)
        self.trace_unmerge_btn = QPushButton("Undo merge")
        self.trace_unmerge_btn.setObjectName("Tiny")
        self.trace_unmerge_btn.clicked.connect(self.unmerge_trace_colors)
        self.trace_recolor_btn = QPushButton("Change colour…")
        self.trace_recolor_btn.setObjectName("Tiny")
        self.trace_recolor_btn.setToolTip("Choose the colour the current colour's shapes get "
                                          "(you can also double-click a colour)")
        self.trace_recolor_btn.clicked.connect(self.recolor_trace_color)
        self.trace_color_list.itemDoubleClicked.connect(
            lambda it: self.recolor_trace_color(it.data(Qt.UserRole)))
        self.trace_color_list.itemChanged.connect(lambda *_: self._update_trace_preview())
        self.trace_preview_chk = QCheckBox("Preview on the bitmap")
        self.trace_preview_chk.setChecked(True)
        self.trace_preview_chk.setToolTip("Show the reduced colours on the canvas; colours that "
                                          "won't be traced show as white")
        self.trace_preview_chk.toggled.connect(lambda *_: self._update_trace_preview())
        self.trace_preview_lbl = QLabel()
        self.trace_preview_lbl.setAlignment(Qt.AlignCenter)
        self.trace_preview_lbl.setStyleSheet("background: #ffffff; border: 1px solid #cbd5e1;")
        self.trace_preview_lbl.setVisible(False)
        self.trace_apply_btn = QPushButton("Apply")
        self.trace_apply_btn.setObjectName("Accent")
        self.trace_apply_btn.clicked.connect(self.apply_color_trace)
        for b in (self.trace_merge_btn, self.trace_unmerge_btn, self.trace_apply_btn,
                  self.trace_recolor_btn):
            self._no_focus(b)
        mrow = QWidget()
        mr = QHBoxLayout(mrow)
        mr.setContentsMargins(0, 0, 0, 0)
        mr.setSpacing(4)
        mr.addWidget(self.trace_merge_btn)
        mr.addWidget(self.trace_unmerge_btn)
        self.trace_color_box = row_grid([("Colours", self.trace_colors_spin),
                                         ("Edge filter", self.trace_edge),
                                         (None, self.trace_preview_lbl),
                                         (None, self.trace_color_list), (None, mrow),
                                         (None, self.trace_recolor_btn),
                                         (None, self.trace_preview_chk),
                                         (None, self.trace_apply_btn)])
        tl.addWidget(self.trace_color_box)

        # Centerline Trace
        self.trace_min_len = self._mm_spin(0, 1000, 1, 0.5, value=2.0)
        self.units.register(self.trace_min_len, 0, 1000, 1, 0.5, 2.0)
        self.trace_min_len.setToolTip("Lines shorter than this are left out")
        self.trace_close = QCheckBox("Close paths")
        self.trace_close.setChecked(True)
        self.trace_close.setToolTip("Lines that go all the way round become closed paths")
        self.trace_outline_wide = QCheckBox("Outline large objects")
        self.trace_outline_wide.setToolTip("Objects wider than the width below are outlined "
                                           "instead of getting a centre line")
        self.trace_max_width = self._mm_spin(0.1, 1000, 1, 0.5, value=3.0)
        self.units.register(self.trace_max_width, 0.1, 1000, 1, 0.5, 3.0)
        self.trace_center_box = row_grid([("Minimum length", self.trace_min_len),
                                          (None, self.trace_close),
                                          (None, self.trace_outline_wide),
                                          ("Wider than", self.trace_max_width)])
        tl.addWidget(self.trace_center_box)

        # Picture Cut
        self.trace_stripes = QSpinBox()
        self.trace_stripes.setRange(4, 400)
        self.trace_stripes.setValue(40)
        self.trace_stripes.setToolTip("Number of rows of stripes (or dots) across the picture")
        self.trace_pattern = combo([("Straight lines", "lines"), ("Wavy lines", "waves"),
                                    ("Dots (halftone)", "dots")], "lines",
                                   "Lines and wavy lines vary in thickness with the picture; "
                                   "dots vary in size")
        self.trace_angle = QSpinBox()
        self.trace_angle.setRange(-90, 90)
        self.trace_angle.setSuffix("°")
        self.trace_angle.setToolTip("Direction of the stripes or dot rows: 0° horizontal, "
                                    "90° vertical, anything between for angled lines")
        self.trace_wave = QSpinBox()
        self.trace_wave.setRange(10, 400)
        self.trace_wave.setValue(100)
        self.trace_wave.setSuffix(" %")
        self.trace_wave.setToolTip("Height of the waves, as a percentage of the spacing "
                                   "between stripes")
        self.trace_wavelength = QDoubleSpinBox()
        self.trace_wavelength.setRange(2, 100)
        self.trace_wavelength.setDecimals(1)
        self.trace_wavelength.setValue(10)
        self.trace_wavelength.setSuffix(" ×")
        self.trace_wavelength.setToolTip("Length of one wave, in multiples of the spacing "
                                         "between stripes")
        self.trace_brightness = QSpinBox()
        self.trace_brightness.setRange(-80, 80)
        self.trace_brightness.setSuffix(" %")
        self.trace_brightness.setToolTip("Lighter or darker finished picture")
        self.trace_enhance = QCheckBox("Enhance image")
        self.trace_enhance.setChecked(True)
        self.trace_enhance.setToolTip("Stretch the contrast before cutting the stripes")
        self.trace_group = QSpinBox()
        self.trace_group.setRange(1, 100)
        self.trace_group.setValue(8)
        self.trace_group.setToolTip("Stripes joined by one weeding tab")
        self.trace_min_stripe = self._mm_spin(0, 50, 2, 0.1, value=0.3)
        self.units.register(self.trace_min_stripe, 0, 50, 2, 0.1, 0.3)
        self.trace_min_stripe.setToolTip("Thinnest a stripe gets in the lightest areas — keep "
                                         "it thick enough for your vinyl to weed")
        self.trace_min_gap = self._mm_spin(0, 50, 2, 0.1, value=0.3)
        self.units.register(self.trace_min_gap, 0, 50, 2, 0.1, 0.3)
        self.trace_min_gap.setToolTip("Narrowest gap left between stripes in the darkest areas, "
                                      "so neighbouring stripes never touch")
        self.trace_both_tabs = QCheckBox("Tabs at both ends")
        self.trace_both_tabs.setToolTip("Hold every group of stripes at both ends, so long "
                                        "thin stripes don't stretch when weeding")
        self.pcut_preview_chk = QCheckBox("Preview on the bitmap")
        self.pcut_preview_chk.setChecked(True)
        self.pcut_preview_chk.setToolTip("Show what will be cut over the picture (the selected "
                                         "bitmap, or the last one used) as you change settings")
        self.pcut_apply_btn = QPushButton("Cut whole picture")
        self.pcut_apply_btn.setObjectName("Accent")
        self.pcut_apply_btn.setToolTip("Picture Cut the previewed bitmap (or drag a box over "
                                       "part of it on the canvas)")
        self.pcut_apply_btn.clicked.connect(self.apply_picture_cut)
        self._no_focus(self.pcut_apply_btn)
        self.trace_pcut_box = QWidget()
        pv = QVBoxLayout(self.trace_pcut_box)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(6)
        pv.addWidget(row_grid([("Pattern", self.trace_pattern),
                               ("Rows", self.trace_stripes),
                               ("Angle", self.trace_angle)]))
        self.pcut_wave_box = row_grid([("Wave height", self.trace_wave),
                                       ("Wave length", self.trace_wavelength)])
        pv.addWidget(self.pcut_wave_box)
        pv.addWidget(row_grid([("Brightness", self.trace_brightness),
                               (None, self.trace_enhance),
                               ("Thinnest", self.trace_min_stripe),
                               ("Smallest gap", self.trace_min_gap)]))
        self.pcut_tab_box = row_grid([("Stripes per tab", self.trace_group),
                                      (None, self.trace_both_tabs)])
        pv.addWidget(self.pcut_tab_box)
        pv.addWidget(row_grid([(None, self.pcut_preview_chk), (None, self.pcut_apply_btn)]))
        tl.addWidget(self.trace_pcut_box)
        self.pcut_timer = QTimer(self)
        self.pcut_timer.setSingleShot(True)
        self.pcut_timer.setInterval(200)
        self.pcut_timer.timeout.connect(self.update_pcut_preview)
        for sig in (self.trace_stripes.valueChanged, self.trace_pattern.currentIndexChanged,
                    self.trace_angle.valueChanged, self.trace_wave.valueChanged,
                    self.trace_wavelength.valueChanged, self.trace_brightness.valueChanged,
                    self.trace_enhance.toggled, self.trace_min_stripe.valueChanged,
                    self.trace_min_gap.valueChanged, self.trace_group.valueChanged,
                    self.trace_both_tabs.toggled, self.pcut_preview_chk.toggled,
                    self.trace_reverse.toggled, self.trace_resolution.currentIndexChanged):
            sig.connect(self._queue_pcut_preview)
        self.trace_info = self._muted("")
        tl.addWidget(self.trace_info)
        self.trace_colors_spin.valueChanged.connect(self._reposterize)
        self.trace_edge.currentIndexChanged.connect(self._reposterize)
        self.trace_resolution.currentIndexChanged.connect(self._reposterize)
        tob.addWidget(self.trace_box)

    def _sync_trace_options(self):
        tool = self.tool
        on = tool in TRACE_TOOLS
        self.trace_box.setVisible(on)
        if (self.trace_overlay is not None) != (tool == "colortrace" and
                                                 self._color_post is not None):
            self._update_trace_preview()
        if tool == "picturecut":
            self._queue_pcut_preview()
        elif self.pcut_overlay is not None:
            self.pcut_overlay = None
            self.canvas.update()
        if not on:
            return
        self.trace_basic_box.setVisible(tool != "picturecut")
        self.trace_color_box.setVisible(tool == "colortrace")
        self.trace_center_box.setVisible(tool == "centertrace")
        self.trace_pcut_box.setVisible(tool == "picturecut")
        self.trace_color_row.setVisible(tool != "colortrace")
        pattern = self.trace_pattern.currentData()
        self.pcut_wave_box.setVisible(pattern == "waves")
        self.pcut_tab_box.setVisible(pattern != "dots")
        ready = self._color_post is not None
        for w in (self.trace_merge_btn, self.trace_unmerge_btn, self.trace_apply_btn,
                  self.trace_recolor_btn):
            w.setEnabled(ready)
        if not self.trace_info.text():
            self.trace_info.setText(TOOL_HINTS.get(tool, ""))

    def _on_trace_color(self):
        c = self._pick_color(self.trace_color_btn.color(), "#000000", "Trace colour")
        if c:
            self.trace_color_btn.set_color(c)
            self._queue_pcut_preview()

    def trace_options(self):
        return {
            "threshold": self.trace_threshold.value(),
            "noise": self.trace_noise.currentData(),
            "corners": self.trace_corners.currentData(),
            "tolerance": self.trace_tolerance.value(),
            "resolution": self.trace_resolution.currentData(),
            "reverse": self.trace_reverse.isChecked(),
            "color": self.trace_color_btn.color() or "#000000",
        }

    def _trace_pixels(self, sh):
        """``(rgb, factor)`` for an image shape at the chosen resolution (cached)."""
        from .. import tracing
        img = bitmaps.qimage(self.doc, sh.get("image"))
        if img is None:
            raise tracing.TraceError("The picture data for this bitmap is missing.")
        factor = tracing.resolution_factor(self.trace_resolution.currentData(),
                                           img.width(), img.height())
        key = (sh.get("image"), factor)
        rgb = self._trace_cache.get(key)
        if rgb is None:
            rgb = tracing.downsample(tracing.qimage_to_rgb(img), factor)
            self._trace_cache = {key: rgb}  # keep just the picture in use
        return rgb, factor

    def _trace_region(self, sh, region, factor):
        """Page-space region -> traced-pixel region for the engine."""
        if region is None or region[0] == "all":
            return ("all",)
        if region[0] == "point":
            px = bitmaps.page_to_pixel(sh, region[1], region[2])
            return ("point", px[0] / factor - 0.5, px[1] / factor - 0.5)
        x0, y0, x1, y1 = region[1:]
        pts = [bitmaps.page_to_pixel(sh, x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1),
                                                             (x0, y1))]
        xs = [p[0] / factor for p in pts]
        ys = [p[1] / factor for p in pts]
        return ("rect", min(xs), min(ys), max(xs), max(ys))

    def _mm_per_traced_px(self, sh, factor):
        corners = bitmaps.frame_corners(sh)
        width_mm = math.dist(corners[0], corners[1])
        return width_mm / (sh["px"][0] / float(factor))

    def run_trace(self, sh, region=None, tool=None):
        """Trace image shape ``sh`` with ``tool`` over a page-space ``region``.

        ``region``: None / ("all",) / ("point", x, y) / ("rect", x0, y0, x1, y1).
        Returns the new shapes (Color Trace only analyses; see apply_color_trace).
        """
        from .. import tracing
        tool = tool or (self.tool if self.tool in TRACE_TOOLS else "autotrace")
        self._last_trace_image = sh["id"]
        try:
            rgb, factor = self._trace_pixels(sh)
            reg = self._trace_region(sh, region, factor)
            o = self.trace_options()
            if tool == "colortrace":
                self._color_pending = (sh["id"], region)
                self._reposterize()
                return []
            if tool == "autotrace":
                outs = tracing.autotrace(rgb, reg, o["threshold"], o["reverse"], o["noise"],
                                         o["corners"], o["tolerance"], o["color"])
            elif tool == "centertrace":
                mm = self._mm_per_traced_px(sh, factor)
                outs = tracing.centerline_trace(
                    rgb, reg, o["threshold"], o["reverse"], o["noise"], o["tolerance"],
                    min_length=self.units.mm(self.trace_min_len) / mm,
                    outline_wide=self.trace_outline_wide.isChecked(),
                    max_width=self.units.mm(self.trace_max_width) / mm,
                    close_paths=self.trace_close.isChecked(), corners=o["corners"],
                    color=o["color"])
            else:
                outs = tracing.picture_cut(rgb, reg, **self._picture_cut_args(sh, factor))
        except tracing.TraceError as exc:
            self.show_status(str(exc))
            return []
        return self._add_trace_outputs(sh, outs, factor, TOOL_LABELS[tool])

    def _picture_cut_args(self, sh, factor):
        mm = self._mm_per_traced_px(sh, factor)
        return dict(stripes=self.trace_stripes.value(), angle=self.trace_angle.value(),
                    brightness=self.trace_brightness.value(),
                    enhance=self.trace_enhance.isChecked(),
                    reverse=self.trace_reverse.isChecked(), group=self.trace_group.value(),
                    color=self.trace_color_btn.color() or "#000000",
                    min_width=self.units.mm(self.trace_min_stripe) / mm,
                    min_gap=self.units.mm(self.trace_min_gap) / mm,
                    both_tabs=self.trace_both_tabs.isChecked(),
                    pattern=self.trace_pattern.currentData(),
                    wave=self.trace_wave.value() / 100.0,
                    wavelength=self.trace_wavelength.value())

    # Picture Cut: live preview over the bitmap
    def _pcut_target(self):
        """The bitmap Picture Cut previews: selected, else last used, else the top one."""
        for sh in self.selected_shapes():
            if bitmaps.is_image(sh):
                return sh
        last = self.shape_by_id(self._last_trace_image) if self._last_trace_image else None
        if last is not None and bitmaps.is_image(last):
            return last
        for sh in reversed(self.doc["shapes"]):
            if bitmaps.is_image(sh) and sh.get("visible", True):
                return sh
        return None

    def _queue_pcut_preview(self, *_):
        if self.tool == "picturecut":
            if hasattr(self, "pcut_wave_box"):
                pattern = self.trace_pattern.currentData()
                self.pcut_wave_box.setVisible(pattern == "waves")
                self.pcut_tab_box.setVisible(pattern != "dots")
            self.pcut_timer.start()

    def update_pcut_preview(self):
        """Work out the Picture Cut for the target bitmap and draw it over the picture."""
        from .. import tracing
        from PySide6.QtGui import QPainterPath
        from .canvas import subpaths_to_qpath
        self.pcut_timer.stop()
        old = self.pcut_overlay
        self.pcut_overlay = None
        sh = self._pcut_target() if self.tool == "picturecut" else None
        self.pcut_apply_btn.setEnabled(sh is not None)
        if sh is not None and self.pcut_preview_chk.isChecked():
            try:
                rgb, factor = self._trace_pixels(sh)
                outs = tracing.picture_cut(rgb, ("all",), **self._picture_cut_args(sh, factor))
            except tracing.TraceError as exc:
                self.trace_info.setText(str(exc))
                outs, factor = [], 1.0
            path = QPainterPath()
            path.setFillRule(Qt.OddEvenFill)
            pieces = 0
            for o in outs:
                path.addPath(subpaths_to_qpath(o.subpaths))
                pieces += len(o.subpaths)
            if outs:
                self.pcut_overlay = (sh["id"], path, factor,
                                     self.trace_color_btn.color() or "#000000")
                self.trace_info.setText(f"Preview: {len(outs)} group(s), {pieces} piece(s). "
                                        "Press Cut whole picture, or drag a box over part "
                                        "of it.")
        if old is not None or self.pcut_overlay is not None:
            self.canvas.update()

    def apply_picture_cut(self):
        sh = self._pcut_target()
        if sh is None:
            self.show_status("Place a bitmap first (Trace Image).")
            return []
        return self.run_trace(sh, None, "picturecut")

    def _add_trace_outputs(self, sh, outs, factor, label):
        to_page = bitmaps.pixel_to_page_fn(sh, scale=factor)

        def conv(x, y):
            return to_page(x + 0.5, y + 0.5)  # traced pixel centres sit on integers
        base = sh.get("name", "Bitmap").replace("Bitmap: ", "")
        shapes = []
        for o in outs:
            subs = model.map_subpaths(o.subpaths, conv)
            if not subs:
                continue
            if o.filled:
                new = model.make_shape(subpaths=subs, name=f"{label}: {base}", fill=o.color,
                                       stroke=None, stroke_width=0.0)
            else:
                new = model.make_shape(subpaths=subs, name=f"{label}: {base}", fill=None,
                                       stroke=o.color, stroke_width=0.3)
            shapes.append(new)
        if not shapes:
            self.show_status("Nothing was traced.")
            return []
        if len(shapes) > 1:
            gid = model.new_id("g")
            for new in shapes:
                new["group"] = gid
        self.push_undo()
        self.doc["shapes"].extend(shapes)
        self.selection = [s["id"] for s in shapes]
        self.sel_nodes = set()
        self.doc_changed()
        nodes = sum(len(sp["nodes"]) for s in shapes for sp in s["subpaths"])
        contours = sum(len(s["subpaths"]) for s in shapes)
        msg = (f"{label}: {contours} contour(s), {nodes} points"
               + (f" in {len(shapes)} colours" if label == "Color Trace" else "")
               + ". Hide or delete the bitmap before cutting if it's in the way.")
        self.show_status(msg)
        self.trace_info.setText(msg)
        return shapes

    # Color Trace: analyse -> adjust colours -> Apply
    def _reposterize(self, *_):
        from .. import tracing
        if self._color_pending is None:
            return
        sh = self.shape_by_id(self._color_pending[0])
        if sh is None:
            self._color_pending = None
            return
        rgb, factor = self._trace_pixels(sh)
        self._color_post = tracing.posterize(rgb, self.trace_colors_spin.value(),
                                             self.trace_edge.currentData(), scale=factor)
        self._merge_history = []
        self._trace_colors = {}
        self._fill_trace_colors()
        self._sync_trace_options()
        self.show_status("Color Trace: untick colours to skip them, merge similar ones, "
                         "double-click one to change its colour, then press Apply.")

    def _fill_trace_colors(self):
        from PySide6.QtGui import QIcon
        post = self._color_post
        lst = self.trace_color_list
        lst.blockSignals(True)
        lst.clear()
        if post is None:
            lst.blockSignals(False)
            return
        total = float(sum(post.counts)) or 1.0
        old_checks = getattr(self, "_trace_checks", {})
        for i, (rgb, count) in enumerate(zip(post.palette, post.counts)):
            hexc = "#%02x%02x%02x" % rgb
            out = self._trace_colors.get(i)
            pm = QPixmap(16, 16)
            pm.fill(QColor(out or hexc))
            target = post.mapping[i]
            text = f"{hexc}   {count / total * 100:.1f}%"
            if out:
                text += f"   cut as {out}"
            if i == post.background:
                text += "   (background)"
            if target != i:
                text += f"   → {'#%02x%02x%02x' % post.palette[target]}"
            item = QListWidgetItem(QIcon(pm), text)
            item.setData(Qt.UserRole, i)
            flags = item.flags() | Qt.ItemIsUserCheckable
            item.setFlags(flags)
            checked = old_checks.get(i, i != post.background)
            item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
            if target != i:
                item.setFlags(flags & ~Qt.ItemIsEnabled)
            lst.addItem(item)
        lst.blockSignals(False)
        self._update_trace_preview()

    def _enabled_trace_colors(self):
        lst = self.trace_color_list
        return [lst.item(r).data(Qt.UserRole) for r in range(lst.count())
                if lst.item(r).checkState() == Qt.Checked]

    def _update_trace_preview(self):
        """Show the posterized picture (as it will be traced) in the panel and on the canvas."""
        import numpy as np
        from .. import tracing
        from PySide6.QtGui import QImage, QPainter
        post = self._color_post
        lst = self.trace_color_list
        self._trace_checks = {lst.item(r).data(Qt.UserRole): lst.item(r).checkState() == Qt.Checked
                              for r in range(lst.count())}
        old = self.trace_overlay
        if post is None or self._color_pending is None or self.shape_by_id(
                self._color_pending[0]) is None:
            self.trace_overlay = None
            self.trace_preview_lbl.setVisible(False)
        else:
            rgba = tracing.posterized_rgba(post, self._enabled_trace_colors(), self._trace_colors)
            rgba = np.ascontiguousarray(rgba)
            h, w = rgba.shape[:2]
            img = QImage(rgba.data, w, h, 4 * w, QImage.Format_RGBA8888).copy()
            thumb = QPixmap(img.size())
            thumb.fill(QColor("#ffffff"))
            tp = QPainter(thumb)
            tp.drawImage(0, 0, img)
            tp.end()
            self.trace_preview_lbl.setPixmap(thumb.scaled(220, 120, Qt.KeepAspectRatio,
                                                          Qt.SmoothTransformation))
            self.trace_preview_lbl.setVisible(True)
            show = self.trace_preview_chk.isChecked() and self.tool == "colortrace"
            self.trace_overlay = (self._color_pending[0], img, post.scale) if show else None
        if old is not None or self.trace_overlay is not None:
            self.canvas.update()

    def clear_trace_preview(self):
        self._color_post = None
        self._color_pending = None
        self._trace_colors = {}
        self._fill_trace_colors()
        self._update_trace_preview()

    def recolor_trace_color(self, index=None):
        post = self._color_post
        if post is None:
            return None
        if index is None or isinstance(index, bool):
            cur = self.trace_color_list.currentItem()
            if cur is None:
                self.show_status("Pick a colour in the list first.")
                return None
            index = cur.data(Qt.UserRole)
        index = post.mapping[index]
        start = self._trace_colors.get(index) or "#%02x%02x%02x" % post.palette[index]
        c = self._pick_color(start, start, "Colour to cut")
        if not c:
            return None
        self._trace_colors[index] = c
        self._fill_trace_colors()
        return c

    def merge_trace_colors(self):
        post = self._color_post
        cur = self.trace_color_list.currentItem()
        if post is None or cur is None:
            return
        active = cur.data(Qt.UserRole)
        picked = [it.data(Qt.UserRole) for it in self.trace_color_list.selectedItems()
                  if it.data(Qt.UserRole) != active]
        if not picked:
            self.show_status("Select the colours to merge, then the one to merge them into last.")
            return
        self._merge_history.append(list(post.mapping))
        for i in picked:
            for j, t in enumerate(post.mapping):
                if t == i:
                    post.mapping[j] = active
        self._fill_trace_colors()
        self.show_status(f"Merged {len(picked)} colour(s).")

    def unmerge_trace_colors(self):
        if self._color_post is not None and getattr(self, "_merge_history", None):
            self._color_post.mapping = self._merge_history.pop()
            self._fill_trace_colors()

    def apply_color_trace(self):
        from .. import tracing
        post = self._color_post
        if post is None or self._color_pending is None:
            self.show_status("Click a bitmap with Color Trace first.")
            return []
        sh = self.shape_by_id(self._color_pending[0])
        if sh is None:
            return []
        enabled = self._enabled_trace_colors()
        reg = self._trace_region(sh, self._color_pending[1], post.scale)
        o = self.trace_options()
        try:
            outs = tracing.color_trace(post, reg, enabled, o["tolerance"], o["corners"],
                                       o["noise"], trace_colors=self._trace_colors)
        except tracing.TraceError as exc:
            self.show_status(str(exc))
            return []
        return self._add_trace_outputs(sh, outs, post.scale, "Color Trace")

    def image_at(self, x, y):
        """Topmost visible bitmap whose frame contains page point (x, y)."""
        from PySide6.QtCore import QPointF
        from .canvas import subpaths_to_qpath
        for sh in reversed(self.doc["shapes"]):
            if bitmaps.is_image(sh) and sh.get("visible", True) and \
                    subpaths_to_qpath(sh["subpaths"]).contains(QPointF(x, y)):
                return sh
        return None

    def image_in_box(self, x0, y0, x1, y1):
        for sh in reversed(self.doc["shapes"]):
            if not (bitmaps.is_image(sh) and sh.get("visible", True)):
                continue
            bb = model.subpaths_bbox(sh["subpaths"])
            if bb and not (bb[2] < min(x0, x1) or bb[0] > max(x0, x1)
                           or bb[3] < min(y0, y1) or bb[1] > max(y0, y1)):
                return sh
        return None

    def place_image(self, path, width_mm=None):
        """Put a picture on the page as a bitmap object (for tracing / reference)."""
        try:
            key, b64, pw, ph, dpi = bitmaps.load_image_file(path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Place image", f"Could not read {path} as an image:\n{exc}")
            return None
        page = self.doc["page"]
        if width_mm is None:
            width_mm = pw / (dpi or bitmaps.DEFAULT_DPI) * 25.4
            # keep it to a comfortable size on the page
            fit = min(float(page["w"]) * 0.8 / width_mm,
                      float(page["h"]) * 0.8 / (width_mm * ph / pw), 1.0)
            width_mm *= fit
        height_mm = width_mm * ph / pw
        x = (float(page["w"]) - width_mm) / 2.0
        y = (float(page["h"]) - height_mm) / 2.0
        sh = bitmaps.make_image_shape(key, pw, ph, x, y, width_mm,
                                      name=f"Bitmap: {os.path.basename(path)}")
        self.push_undo()
        self.doc.setdefault("images", {})[key] = b64
        self.doc["shapes"].append(sh)
        self.selection = [sh["id"]]
        self._last_trace_image = sh["id"]
        self.sel_nodes = set()
        self.doc_changed()
        self.show_status(
            f"Placed {os.path.basename(path)} ({pw} × {ph} px, "
            f"{self.units.label(width_mm, 1)} × {self.units.label(height_mm, 1)}). "
            "Bitmaps are never cut — trace them to make cut lines.")
        return sh

    def trace_image_dialog(self):
        start_dir = os.path.dirname(self.current_path) if self.current_path else os.path.expanduser("~")
        path, _ = QFileDialog.getOpenFileName(
            self, "Trace Image", start_dir,
            "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff);;All files (*)")
        if not path:
            return
        self.trace_image_path(path)

    def trace_image_path(self, path, width_mm=None):
        """Place a picture and pick up the trace tools, ready to trace it."""
        sh = self.place_image(path, width_mm)
        if sh is None:
            return False
        self.set_tool(self._trace_tool)
        self.show_status(
            f"Placed {os.path.basename(path)} — click an object in it to trace that object, "
            "drag a box to trace part of it, or Ctrl+click to trace everything. Change the "
            "trace type with the Trace button on the left.")
        return True

    def export_svg(self):
        path = self._choose_export_path(
            "Export SVG", "plexisign-artwork.svg", ".svg",
            "SVG files (*.svg);;All files (*)")
        if path:
            self._export_to(path, ".svg")

    def export_dxf(self):
        path = self._choose_export_path(
            "Export DXF", "plexisign-cut.dxf", ".dxf",
            "DXF files (*.dxf);;All files (*)")
        if path:
            self._export_to(path, ".dxf")

    def _choose_export_path(self, title, default_name, ext, file_filter):
        base_dir = os.path.dirname(self.current_path) if self.current_path else os.path.expanduser("~")
        default = os.path.join(base_dir, default_name)
        path, _ = QFileDialog.getSaveFileName(self, title, default, file_filter)
        if not path:
            return None
        if not os.path.splitext(path)[1]:
            path += ext
        return path

    def export_png(self):
        path = self._choose_export_path(
            "Export PNG", "plexisign-artwork.png", ".png",
            "PNG images (*.png);;All files (*)")
        if path:
            self._export_to(path, ".png")

    def export_webp(self):
        path = self._choose_export_path(
            "Export WebP", "plexisign-artwork.webp", ".webp",
            "WebP images (*.webp);;All files (*)")
        if path:
            self._export_to(path, ".webp")

    def export_pdf(self):
        path = self._choose_export_path(
            "Export PDF", "plexisign-artwork.pdf", ".pdf",
            "PDF documents (*.pdf);;All files (*)")
        if path:
            self._export_to(path, ".pdf")

    def export_eps(self):
        path = self._choose_export_path(
            "Export EPS", "plexisign-artwork.eps", ".eps",
            "EPS files (*.eps);;All files (*)")
        if path:
            self._export_to(path, ".eps")

    def export_ai(self):
        path = self._choose_export_path(
            "Export AI", "plexisign-artwork.ai", ".ai",
            "Adobe Illustrator files (*.ai);;All files (*)")
        if path:
            self._export_to(path, ".ai")

    # ==================================================================
    # updates
    # ==================================================================
    def _on_update_button(self):
        if self._pending_update is not None:
            self._prompt_restart_after_update(self._pending_update)
            return
        self.check_for_updates(manual=True)

    def check_for_updates(self, manual=True):
        """Check for updates in the background, install any update found."""
        if self._pending_update is not None:
            if manual:
                self._prompt_restart_after_update(self._pending_update)
            return
        if self.update_worker is not None and self.update_worker.isRunning():
            return
        self._update_manual = bool(manual)
        self.update_btn.setEnabled(False)
        self.update_btn.setText("Checking…")
        self.show_status("Checking for updates…")
        self.update_worker = UpdateWorker(root=updater.app_root(), parent=self)
        self.update_worker.status.connect(self._on_update_status)
        self.update_worker.progress.connect(self._on_update_progress)
        self.update_worker.up_to_date.connect(self._on_update_up_to_date)
        self.update_worker.installed.connect(self._on_update_installed)
        self.update_worker.failed.connect(self._on_update_failed)
        self.update_worker.finished.connect(self._on_update_finished)
        self.update_worker.start()

    def _on_update_status(self, message):
        self.update_btn.setText("Downloading…")
        self.show_status(message)

    def _on_update_progress(self, done, total):
        if total:
            pct = min(100, int(done * 100 / total))
            self.show_status(f"Downloading update… {pct}%")
        else:
            self.show_status(f"Downloading update… {done / 1024:.0f} KB")

    def _on_update_up_to_date(self, info):
        label = info.short_current
        self.show_status(f"PlexiSign is up to date ({label}).")
        if self._update_manual:
            QMessageBox.information(
                self, "Check for updates",
                f"PlexiSign is up to date.\n\nInstalled revision: {label}")
        self._update_manual = False

    def _on_update_failed(self, message):
        self.show_status(f"Update check failed: {message}")
        if self._update_manual:
            QMessageBox.warning(
                self, "Check for updates",
                f"Could not check for or install updates:\n\n{message}")
        self._update_manual = False

    def _on_update_installed(self, info):
        self._pending_update = info
        self.show_status(
            f"Update {info.short_latest} installed — restart PlexiSign to use it.")
        self._update_manual = False
        self._prompt_restart_after_update(info)

    def _on_update_finished(self):
        if self.update_worker is not None:
            self.update_worker.deleteLater()
            self.update_worker = None
        if self._pending_update is not None:
            self.update_btn.setText("Restart to Update")
        else:
            self.update_btn.setText("Updates")
        self.update_btn.setEnabled(True)

    def _ask_restart_after_update(self, info):
        """Ask whether to save and restart now, discard, or restart later."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle("Update installed")
        details = f"PlexiSign update {info.short_latest} has been downloaded and installed."
        unsaved = self._has_unsaved_content()
        if unsaved:
            box.setText(
                details + "\n\nThe current design has unsaved changes. Save it before "
                "restarting, or restart without saving?")
            save_btn = box.addButton("Save && Restart", QMessageBox.AcceptRole)
            discard_btn = box.addButton("Restart Without Saving", QMessageBox.DestructiveRole)
            later_btn = box.addButton("Restart Later", QMessageBox.RejectRole)
            box.setDefaultButton(save_btn)
            box.setEscapeButton(later_btn)
        else:
            box.setText(details + "\n\nRestart PlexiSign now to use the new version?")
            restart_btn = box.addButton("Restart Now", QMessageBox.AcceptRole)
            later_btn = box.addButton("Restart Later", QMessageBox.RejectRole)
            box.setDefaultButton(restart_btn)
            box.setEscapeButton(later_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked is later_btn or clicked is None:
            return "later"
        if unsaved:
            if clicked is save_btn:
                return "save_restart"
            if clicked is discard_btn:
                return "restart_without_saving"
            return "later"
        return "restart" if clicked is restart_btn else "later"

    def _prompt_restart_after_update(self, info):
        action = self._ask_restart_after_update(info)
        if action == "save_restart":
            if not self.save_project():
                self.show_status(
                    "Update installed — save cancelled; restart later when ready.")
                return
            self._restart_application()
        elif action in ("restart", "restart_without_saving"):
            self._restart_application()

    def _restart_application(self):
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.warning(
                self, APP_NAME,
                "A cutter transfer is still in progress. Finish it before restarting.")
            return False
        try:
            command = updater.restart_command(open_path=self.current_path)
            kwargs = {"cwd": updater.app_root(), "close_fds": True}
            if os.name == "nt":
                kwargs["creationflags"] = getattr(
                    subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            else:
                kwargs["start_new_session"] = True
            subprocess.Popen(command, **kwargs)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(
                self, "Restart failed",
                f"Could not restart PlexiSign:\n{exc}\n\n"
                "Close and reopen the app to use the update.")
            return False
        self._restarting = True
        self.close()
        return True

    def closeEvent(self, event):
        if self._restarting:
            event.accept()
            return
        if self.worker is not None and self.worker.isRunning():
            ret = QMessageBox.question(self, APP_NAME, "A cutter transfer is still in progress. Close anyway?",
                                       QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ret != QMessageBox.Yes:
                event.ignore()
                return
        if self.update_worker is not None and self.update_worker.isRunning():
            self.show_status("Waiting for update to finish…")
            if not self.update_worker.wait(5000):
                QMessageBox.information(
                    self, APP_NAME,
                    "An update is still being checked or installed. Please wait a "
                    "moment and try closing again.")
                event.ignore()
                return
        if not self._maybe_save():
            event.ignore()
            return
        event.accept()
