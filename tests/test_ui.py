"""Offscreen UI tests: drive the real canvas with synthetic mouse/key events."""

import math
import os
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import (QCoreApplication, QEvent, QItemSelectionModel, QPoint, QPointF,  # noqa: E402
                            QRectF, Qt, QTimer)
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QMessageBox  # noqa: E402

app = QApplication.instance() or QApplication([])

from plexisign import cutters, model, updater  # noqa: E402
from plexisign.ui import theme  # noqa: E402
from plexisign.ui.main_window import MainWindow, TOOL_LABELS  # noqa: E402


class UITestCase(unittest.TestCase):
    def setUp(self):
        self._prefs_tmp = tempfile.TemporaryDirectory()
        self._prefs_env = mock.patch.dict(os.environ, {
            "PLEXISIGN_PREFS_PATH": os.path.join(self._prefs_tmp.name, "preferences.json"),
            "PLEXISIGN_UPDATE_STATE_PATH": os.path.join(self._prefs_tmp.name, "update_state.json"),
        })
        self._prefs_env.start()
        app.setStyle("Fusion")
        app.setStyleSheet(theme.STYLESHEET)
        self.win = MainWindow()
        self.win.resize(1440, 900)
        self.win.show()
        app.processEvents()
        self.win.fit_view()
        app.processEvents()
        self.c = self.win.canvas
        self.c.setFocus()

    def tearDown(self):
        self.win.dirty = False
        self.win.close()
        self.win.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()
        self._prefs_env.stop()
        self._prefs_tmp.cleanup()

    # helpers -----------------------------------------------------------
    def pt(self, x, y):
        p = self.c.world_to_screen(x, y)
        return QPoint(int(round(p.x())), int(round(p.y())))

    def click(self, x, y, mods=Qt.NoModifier):
        QTest.mouseClick(self.c, Qt.LeftButton, mods, self.pt(x, y))
        app.processEvents()

    def dclick(self, x, y, mods=Qt.NoModifier):
        QTest.mouseDClick(self.c, Qt.LeftButton, mods, self.pt(x, y))
        app.processEvents()

    def press(self, x, y, mods=Qt.NoModifier):
        QTest.mousePress(self.c, Qt.LeftButton, mods, self.pt(x, y))
        app.processEvents()

    def move(self, x, y, mods=Qt.NoModifier):
        QTest.mouseMove(self.c, self.pt(x, y))
        app.processEvents()

    def release(self, x, y, mods=Qt.NoModifier):
        QTest.mouseRelease(self.c, Qt.LeftButton, mods, self.pt(x, y))
        app.processEvents()

    def drag(self, x0, y0, x1, y1, mods=Qt.NoModifier, steps=4):
        self.press(x0, y0, mods)
        for i in range(1, steps + 1):
            t = i / steps
            self.move(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, mods)
        self.release(x1, y1, mods)

    def make_rect(self, x0=50, y0=50, x1=150, y1=100):
        """Draw a rectangle, then return to the Select tool (drawing tools stay
        active after use, so test setup switches back explicitly)."""
        self.win.set_tool("rect")
        self.drag(x0, y0, x1, y1)
        shapes = self.win.doc["shapes"]
        self.assertTrue(shapes)
        self.win.set_tool("select")
        return shapes[-1]

    def bbox(self, shape):
        return model.subpaths_bbox(shape["subpaths"])

    def assertBBoxAlmost(self, got, want, delta=0.9):
        for g, w in zip(got, want):
            self.assertAlmostEqual(g, w, delta=delta, msg=f"bbox {got} != {want}")

    # tests -------------------------------------------------------------
    def test_window_starts_empty(self):
        self.assertEqual(self.win.doc["shapes"], [])
        self.assertEqual(self.win.tool, "select")
        self.assertEqual(len(self.win.fonts) > 0, True)
        self.assertTrue(self.win.h_ruler.isVisible())
        self.assertTrue(self.win.v_ruler.isVisible())
        self.assertGreaterEqual(self.win.canvas.width(), 120)
        self.assertGreaterEqual(self.win.canvas.height(), 120)
        pal = theme.app_palette()
        self.assertEqual(pal.window().color().name(), theme.WORKSPACE)
        self.assertEqual(pal.windowText().color().name(), theme.INK)
        self.assertEqual(pal.dark().color().name(), "#94a3b8")

    def test_checkbox_indicators_show_checked_state(self):
        cb = self.win.grid_chk
        original = cb.isChecked()
        try:
            cb.setChecked(True)
            app.processEvents()
            im = cb.grab().toImage()
            checked = {im.pixelColor(x, y).name()
                       for y in range(min(im.height(), 18))
                       for x in range(min(im.width(), 18))}
            self.assertIn("#2563eb", checked)
            cb.setChecked(False)
            app.processEvents()
            im = cb.grab().toImage()
            unchecked = {im.pixelColor(x, y).name()
                         for y in range(min(im.height(), 18))
                         for x in range(min(im.width(), 18))}
            self.assertNotIn("#2563eb", unchecked)
            self.assertIn("#ffffff", unchecked)
        finally:
            cb.setChecked(original)
            app.processEvents()

    def test_draw_rectangle_and_select(self):
        self.win.set_tool("rect")
        self.drag(50, 50, 150, 100)
        sh = self.win.doc["shapes"][-1]
        self.assertEqual(sh["type"], "path")
        self.assertEqual(sh["name"], "Rectangle")
        self.assertBBoxAlmost(self.bbox(sh), (50, 50, 150, 100))
        # the tool stays active so another can be drawn straight away
        self.assertEqual(self.win.tool, "rect")
        self.assertEqual(self.win.selection, [sh["id"]])
        self.assertTrue(self.win.shape_box.isVisible())      # its properties...
        self.assertTrue(self.win.tool_options_box.isVisible())  # ...and the tool options
        self.drag(200, 50, 260, 100)
        self.assertEqual(len(self.win.doc["shapes"]), 2)
        self.assertEqual(self.win.tool, "rect")
        # Esc clears the selection first, then returns to the Select tool
        QTest.keyClick(self.c, Qt.Key_Escape)
        self.assertEqual((self.win.tool, self.win.selection), ("rect", []))
        QTest.keyClick(self.c, Qt.Key_Escape)
        self.assertEqual(self.win.tool, "select")

    def test_rounded_rectangle_tool_and_corner_radius_panel(self):
        self.win.set_tool("rect")
        self.assertFalse(self.win.rect_radius_chk.isChecked())
        self.assertFalse(self.win.rect_radius_spin.isEnabled())
        self.win.rect_radius_chk.setChecked(True)
        self.assertTrue(self.win.rect_radius_spin.isEnabled())
        self.win.rect_radius_spin.setValue(12.0)
        self.drag(50, 50, 150, 110)
        sh = self.win.doc["shapes"][-1]
        self.assertEqual(sh["type"], "path")
        self.assertEqual(sh["name"], "Rectangle")
        self.assertEqual(len(sh["subpaths"][0]["nodes"]), 8)
        self.assertAlmostEqual(model.rect_corner_radius(sh["subpaths"]), 12, delta=0.6)
        self.assertTrue(self.win.corner_box.isVisible())
        self.assertTrue(self.win.corner_radius_chk.isChecked())
        self.assertTrue(self.win.corner_radius_spin.isEnabled())
        # Adjusting the panel value re-rounds the shape and is undoable.
        self.win.corner_radius_spin.setValue(20.0)
        app.processEvents()
        self.assertAlmostEqual(model.rect_corner_radius(sh["subpaths"]), 20, delta=0.2)
        self.assertAlmostEqual(sh.get("corner_radius"), 20, delta=0.2)
        self.win.undo()
        app.processEvents()
        self.assertAlmostEqual(model.rect_corner_radius(
            self.win.doc["shapes"][-1]["subpaths"]), 12, delta=0.6)
        self.win.set_selection([self.win.doc["shapes"][-1]["id"]])
        # Radius is clamped to half the shorter side.
        self.win.corner_radius_spin.setValue(500.0)
        app.processEvents()
        self.assertAlmostEqual(model.rect_corner_radius(
            self.win.doc["shapes"][-1]["subpaths"]), 30, delta=0.5)
        # Unchecking turns rounding off, makes the corners sharp and grays out
        # the radius field; re-checking rounds again with the stored radius.
        self.win.corner_radius_chk.setChecked(False)
        app.processEvents()
        sharpened = self.win.doc["shapes"][-1]
        self.assertEqual(len(sharpened["subpaths"][0]["nodes"]), 4)
        self.assertFalse(self.win.corner_radius_spin.isEnabled())
        self.assertAlmostEqual(self.win.corner_radius_spin.value(), 30, delta=0.5)
        self.assertIsNone(self.win.canvas._corner_handle_info())
        self.win.corner_radius_chk.setChecked(True)
        app.processEvents()
        rounded_again = self.win.doc["shapes"][-1]
        self.assertEqual(len(rounded_again["subpaths"][0]["nodes"]), 8)
        self.assertAlmostEqual(model.rect_corner_radius(rounded_again["subpaths"]), 30, delta=0.5)
        self.assertTrue(self.win.corner_radius_spin.isEnabled())
        # Sharp rectangles created with the checkbox off can be rounded after
        # selection via the Shape panel checkbox.
        self.win.doc["shapes"].clear()
        self.win.set_tool("rect")
        self.win.rect_radius_chk.setChecked(False)
        self.assertEqual(self.win.rect_default_radius(), 0.0)
        self.drag(50, 50, 150, 110)
        sharp = self.win.doc["shapes"][-1]
        self.assertEqual(len(sharp["subpaths"][0]["nodes"]), 4)
        self.assertFalse(self.win.corner_radius_chk.isChecked())
        self.assertFalse(self.win.corner_radius_spin.isEnabled())
        self.win.corner_radius_chk.setChecked(True)
        app.processEvents()
        self.assertEqual(len(sharp["subpaths"][0]["nodes"]), 8)
        self.assertTrue(self.win.corner_radius_spin.isEnabled())
        self.win.corner_radius_spin.setValue(10.0)
        app.processEvents()
        self.assertAlmostEqual(model.rect_corner_radius(sharp["subpaths"]), 10, delta=0.2)

    def test_corner_radius_apex_handle_drag(self):
        self.win.set_tool("rect")
        self.win.rect_radius_chk.setChecked(True)
        self.win.rect_radius_spin.setValue(12.0)
        self.drag(50, 50, 150, 110)
        sh = self.win.doc["shapes"][-1]
        sid = sh["id"]
        self.assertAlmostEqual(model.rect_corner_radius(sh["subpaths"]), 12, delta=0.6)
        self.win.set_tool("select")
        self.win.set_selection([sid])
        app.processEvents()
        info = self.win.canvas._corner_handle_info()
        self.assertIsNotNone(info)
        self.assertEqual(len(info["corners"]), 4)
        # Drag the top-left apex inward along the corner bisector: radius
        # increases and the shape stays a rounded rectangle.
        self.drag(50, 50, 56, 56)
        sh = self.win.shape_by_id(sid)
        radius = model.rect_corner_radius(sh["subpaths"])
        self.assertAlmostEqual(radius, 12 + 6 * math.sqrt(2), delta=1.5)
        self.assertEqual(len(sh["subpaths"][0]["nodes"]), 8)
        self.assertAlmostEqual(sh.get("corner_radius"), radius, delta=0.2)
        # The drag is a single undo step.
        self.win.undo()
        app.processEvents()
        sh = self.win.shape_by_id(self.win.doc["shapes"][-1]["id"])
        self.assertAlmostEqual(model.rect_corner_radius(sh["subpaths"]), 12, delta=0.6)
        # Dragging outward toward the apex shrinks the radius.
        self.win.set_tool("select")
        self.win.set_selection([sh["id"]])
        app.processEvents()
        self.drag(50, 50, 45, 45)
        sh = self.win.shape_by_id(sh["id"])
        self.assertAlmostEqual(model.rect_corner_radius(sh["subpaths"]),
                               12 - 5 * math.sqrt(2), delta=1.5)
        # Dragging far inward clamps at half the shorter side.
        self.win.set_tool("select")
        self.win.set_selection([sh["id"]])
        app.processEvents()
        self.drag(50, 50, 130, 130)
        sh = self.win.shape_by_id(sh["id"])
        self.assertAlmostEqual(model.rect_corner_radius(sh["subpaths"]), 30, delta=0.6)
        # A rotated rounded rectangle's apex handles still work.
        rounded12 = model.rounded_rect_from_corners(
            model.rect_corners(sh["subpaths"]), 12)
        sh["subpaths"] = model.rotate_subpaths(rounded12, 30, 100, 80)
        self.win.doc_changed()
        self.win.set_tool("select")
        self.win.set_selection([sh["id"]])
        app.processEvents()
        info = self.win.canvas._corner_handle_info()
        self.assertIsNotNone(info)
        apex = info["corners"][0]
        cx = sum(p[0] for p in info["corners"]) / 4.0
        cy = sum(p[1] for p in info["corners"]) / 4.0
        vx, vy = cx - apex[0], cy - apex[1]
        length = math.hypot(vx, vy)
        move = 5.0
        self.drag(apex[0], apex[1], apex[0] + vx / length * move,
                  apex[1] + vy / length * move)
        sh = self.win.shape_by_id(sh["id"])
        self.assertAlmostEqual(model.rect_corner_radius(sh["subpaths"]), 17, delta=1.6)

    def test_polygon_and_star_tools_and_adjustment(self):
        self.win.set_tool("polygon")
        self.assertTrue(self.win.tool_options_box.isVisible())
        self.win.polygon_sides_spin.setValue(7)
        self.drag(50, 40, 150, 120)
        poly = self.win.doc["shapes"][-1]
        self.assertEqual(poly["name"], "Polygon")
        self.assertEqual(len(poly["subpaths"][0]["nodes"]), 7)
        self.assertTrue(self.win.poly_box.isVisible())
        self.assertFalse(self.win.poly_ratio_spin.isVisible())
        self.win.poly_count_spin.setValue(9)
        app.processEvents()
        self.assertEqual(len(poly["subpaths"][0]["nodes"]), 9)
        self.win.undo()
        app.processEvents()
        self.assertEqual(len(self.win.doc["shapes"][-1]["subpaths"][0]["nodes"]), 7)

        self.win.set_tool("star")
        self.assertTrue(self.win.star_tool_box.isVisible())
        self.win.star_points_spin.setValue(6)
        self.win.star_inner_spin.setValue(40)
        self.drag(60, 30, 140, 110)
        star = self.win.doc["shapes"][-1]
        self.assertEqual(star["name"], "Star")
        self.assertEqual(len(star["subpaths"][0]["nodes"]), 12)
        self.assertAlmostEqual(star["inner_ratio"], 0.4)
        self.assertTrue(self.win.poly_ratio_spin.isVisible())
        self.win.poly_count_spin.setValue(5)
        app.processEvents()
        self.assertEqual(len(self.win.doc["shapes"][-1]["subpaths"][0]["nodes"]), 10)
        self.assertAlmostEqual(self.win.doc["shapes"][-1]["inner_ratio"], 0.4)
        self.win.poly_ratio_spin.setValue(25)
        app.processEvents()
        self.assertAlmostEqual(self.win.doc["shapes"][-1]["inner_ratio"], 0.25)
        self.win.undo()
        app.processEvents()
        self.assertAlmostEqual(self.win.doc["shapes"][-1]["inner_ratio"], 0.4)
        # Keyboard shortcuts select the new tools.
        self.win.set_tool("select")
        QTest.keyClick(self.c, Qt.Key_G)
        self.assertEqual(self.win.tool, "polygon")
        QTest.keyClick(self.c, Qt.Key_S)
        self.assertEqual(self.win.tool, "star")

    def test_shapes_dropdown_shows_current_shape_icon(self):
        btn = self.win.shape_tool_btn
        actions = self.win.shape_actions
        self.assertEqual(list(actions), ["rect", "ellipse", "polygon", "star", "arrow"])
        self.assertEqual([a.text().split("\t")[0] for a in actions.values()],
                         ["Rectangle", "Ellipse", "Polygon", "Star", "Arrow"])
        # The individual shape tools are grouped in the dropdown; line and
        # text are their own tools.
        self.assertEqual(set(self.win.tool_buttons),
                         {"select", "pen", "eraser", "line", "measure"})
        self.assertFalse(btn.isChecked())
        self.assertIn("Shapes: Rectangle", btn.toolTip())
        for key, action in actions.items():
            action.trigger()
            app.processEvents()
            self.assertEqual(self.win.tool, key)
            self.assertTrue(btn.isChecked())
            self.assertIn(TOOL_LABELS[key], btn.toolTip())
            self.assertEqual(
                btn.icon().pixmap(22, 22).toImage(),
                theme.checked_icon(key).pixmap(22, 22).toImage())
            for other, act in actions.items():
                self.assertEqual(act.isChecked(), other == key)
        # Switching to a non-shape tool (including the separate Line tool)
        # unchecks the dropdown but keeps the last chosen shape as its icon.
        self.win.set_tool("line")
        self.assertEqual(self.win.tool, "line")
        self.assertTrue(self.win.tool_buttons["line"].isChecked())
        self.assertFalse(btn.isChecked())
        self.assertIn("Shapes: Arrow", btn.toolTip())
        self.assertEqual(
            btn.icon().pixmap(22, 22).toImage(),
            theme.checked_icon("arrow").pixmap(22, 22).toImage())
        self.win.set_tool("select")
        self.assertFalse(btn.isChecked())
        self.assertIn("Shapes: Arrow", btn.toolTip())
        # Keyboard shortcuts also update the dropdown icon.
        QTest.keyClick(self.c, Qt.Key_E)
        self.assertEqual(self.win.tool, "ellipse")
        self.assertTrue(btn.isChecked())
        self.assertIn("Shapes: Ellipse", btn.toolTip())
        self.assertTrue(actions["ellipse"].isChecked())
        self.assertEqual(
            btn.icon().pixmap(22, 22).toImage(),
            theme.checked_icon("ellipse").pixmap(22, 22).toImage())
        # Clicking the main button activates the current shape tool.
        self.win.set_tool("select")
        btn.click()
        app.processEvents()
        self.assertEqual(self.win.tool, "ellipse")

    def test_draw_ellipse_square_line(self):
        self.win.set_tool("ellipse")
        self.drag(100, 100, 160, 140, mods=Qt.ShiftModifier)
        ell = self.win.doc["shapes"][-1]
        bb = self.bbox(ell)
        self.assertAlmostEqual(bb[2] - bb[0], bb[3] - bb[1], delta=0.9)
        self.assertAlmostEqual(bb[2] - bb[0], 60, delta=1.0)
        self.win.set_tool("line")
        self.drag(200, 200, 260, 230)
        line = self.win.doc["shapes"][-1]
        self.assertEqual(line["closed_hint"], True)
        self.assertFalse(line["subpaths"][0]["closed"])
        self.assertEqual(len(line["subpaths"][0]["nodes"]), 2)

    def test_select_move_undo_redo(self):
        sh = self.make_rect()
        self.win.set_tool("select")
        self.drag(100, 75, 120, 85)
        self.assertBBoxAlmost(self.bbox(sh), (70, 60, 170, 110))
        self.win.undo()
        self.assertBBoxAlmost(self.bbox(self.win.doc["shapes"][0]), (50, 50, 150, 100))
        self.win.redo()
        self.assertBBoxAlmost(self.bbox(self.win.doc["shapes"][0]), (70, 60, 170, 110))

    def test_scale_and_rotate_handles(self):
        sh = self.make_rect(50, 50, 150, 100)
        self.win.set_tool("select")
        # Proportional sizing is on by default, so the 2:1 ratio is preserved.
        self.assertTrue(self.win.proportional_chk.isChecked())
        bb = self.bbox(sh)
        self.drag(bb[2], bb[3], 200, 130)
        nb = self.bbox(self.win.doc["shapes"][0])
        self.assertAlmostEqual(nb[0], 50, delta=0.8)
        self.assertAlmostEqual(nb[1], 50, delta=0.8)
        self.assertAlmostEqual(nb[2] - nb[0], 160, delta=1.2)
        self.assertAlmostEqual(nb[3] - nb[1], 80, delta=1.2)
        self.assertAlmostEqual((nb[2] - nb[0]) / (nb[3] - nb[1]), 2.0, delta=0.05)
        # Shrink via north-west handle: ratio stays locked and SE corner stays put.
        self.drag(nb[0], nb[1], 100, 80)
        nb2 = self.bbox(self.win.doc["shapes"][0])
        self.assertAlmostEqual(nb2[2], nb[2], delta=0.8)
        self.assertAlmostEqual(nb2[3], nb[3], delta=0.8)
        self.assertAlmostEqual((nb2[2] - nb2[0]) / (nb2[3] - nb2[1]), 2.0, delta=0.05)
        # Turning Proportional off allows independent width/height resizing.
        self.win.proportional_chk.setChecked(False)
        app.processEvents()
        self.drag(nb2[2], nb2[3], nb2[2] + 40, nb2[3] + 30)
        nb3 = self.bbox(self.win.doc["shapes"][0])
        self.assertAlmostEqual(nb3[2] - nb3[0], (nb2[2] - nb2[0]) + 40, delta=1.2)
        self.assertAlmostEqual(nb3[3] - nb3[1], (nb2[3] - nb2[1]) + 30, delta=1.2)
        # Shift still constrains proportions while the checkbox is off.
        ratio3 = (nb3[2] - nb3[0]) / (nb3[3] - nb3[1])
        self.drag(nb3[2], nb3[3], nb3[2] + 40, nb3[3] + 20, mods=Qt.ShiftModifier)
        nb4 = self.bbox(self.win.doc["shapes"][0])
        self.assertAlmostEqual((nb4[2] - nb4[0]) / (nb4[3] - nb4[1]), ratio3, delta=0.05)
        # Rotate with the rotate handle: from straight up to the right of centre
        w0, h0 = nb4[2] - nb4[0], nb4[3] - nb4[1]
        cx, cy = (nb4[0] + nb4[2]) / 2, (nb4[1] + nb4[3]) / 2
        rc = self.c.rotate_handle_point(nb4)
        self.press(rc[0], rc[1])
        self.move(cx + 80, cy)
        self.release(cx + 80, cy)
        nb = self.bbox(self.win.doc["shapes"][0])
        self.assertAlmostEqual(nb[2] - nb[0], h0, delta=1.5)   # width/height swapped
        self.assertAlmostEqual(nb[3] - nb[1], w0, delta=1.5)

    def test_shift_resizes_sides_and_corners_proportionally(self):
        sh = self.make_rect(50, 50, 150, 100)
        self.win.set_tool("select")
        self.win.set_selection([sh["id"]])
        self.win.proportional_chk.setChecked(False)
        app.processEvents()
        QTest.keyPress(self.c, Qt.Key_Shift)
        app.processEvents()
        try:
            # East side handle: width follows the pointer, height scales to match.
            bb = self.bbox(sh)
            ratio = (bb[2] - bb[0]) / (bb[3] - bb[1])
            self.drag(bb[2], (bb[1] + bb[3]) / 2, bb[2] + 30, (bb[1] + bb[3]) / 2 + 12)
            nb = self.bbox(sh)
            self.assertAlmostEqual((nb[2] - nb[0]) / (nb[3] - nb[1]), ratio, delta=0.05)
            self.assertAlmostEqual(nb[0], bb[0], delta=0.8)
            # South side handle: height follows the pointer, width scales to match.
            ratio = (nb[2] - nb[0]) / (nb[3] - nb[1])
            self.drag((nb[0] + nb[2]) / 2, nb[3], (nb[0] + nb[2]) / 2 + 8, nb[3] + 25)
            nb2 = self.bbox(sh)
            self.assertAlmostEqual((nb2[2] - nb2[0]) / (nb2[3] - nb2[1]), ratio, delta=0.05)
            self.assertAlmostEqual(nb2[1], nb[1], delta=0.8)
            # Corner handle keeps the ratio anchored at the opposite corner.
            ratio = (nb2[2] - nb2[0]) / (nb2[3] - nb2[1])
            self.drag(nb2[2], nb2[3], nb2[2] + 25, nb2[3] + 10)
            nb3 = self.bbox(sh)
            self.assertAlmostEqual((nb3[2] - nb3[0]) / (nb3[3] - nb3[1]), ratio, delta=0.05)
            self.assertAlmostEqual(nb3[0], nb2[0], delta=0.8)
            self.assertAlmostEqual(nb3[1], nb2[1], delta=0.8)
        finally:
            QTest.keyRelease(self.c, Qt.Key_Shift)
            app.processEvents()
        # Releasing Shift returns to free resizing.
        bb = self.bbox(sh)
        ratio = (bb[2] - bb[0]) / (bb[3] - bb[1])
        self.drag(bb[2], bb[3], bb[2] + 45, bb[3] + 10)
        nb = self.bbox(sh)
        self.assertNotAlmostEqual((nb[2] - nb[0]) / (nb[3] - nb[1]), ratio, delta=0.05)

    def test_text_tool_click_existing_text_edits_in_panel(self):
        self.win.set_tool("text")
        self.click(100, 100)
        sh = self.win.doc["shapes"][0]
        self.win.text_edit.setPlainText("CUT")
        self.win.text_timer.stop()
        self.win._apply_text_edit()
        app.processEvents()
        bb = self.bbox(sh)

        # Clicking off with the Select tool clears the selection and panel.
        self.win.set_tool("select")
        self.click(400, 300)
        self.assertEqual(self.win.selection, [])
        self.assertFalse(self.win.shape_box.isVisible())

        # With the Text tool active, clicking existing text edits it instead
        # of placing another text object.
        self.win.set_tool("text")
        self.click((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)
        app.processEvents()
        self.assertEqual(len(self.win.doc["shapes"]), 1)
        self.assertEqual(self.win.selection, [sh["id"]])
        self.assertEqual(self.win.tool, "text")
        self.assertTrue(self.win.text_box.isVisible())
        self.assertTrue(self.win.text_edit.hasFocus())
        self.assertEqual(self.win.text_edit.toPlainText(), "CUT")

        # Wording and spacing controls update the selected text object.
        self.win.text_edit.setPlainText("CUT ")
        self.win.text_timer.stop()
        self.win._apply_text_edit()
        self.win.tracking_spin.setValue(3.0)
        app.processEvents()
        edited = self.win.shape_by_id(sh["id"])
        self.assertEqual(edited["text"], "CUT ")
        self.assertAlmostEqual(edited["tracking"], 3.0)

        # Blank canvas clicks with the Text tool still place new text.
        self.click(400, 300)
        app.processEvents()
        self.assertEqual(len(self.win.doc["shapes"]), 2)

    def test_text_place_edit_font_and_curves(self):
        self.win.set_tool("text")
        self.click(100, 100)
        shapes = self.win.doc["shapes"]
        self.assertEqual(len(shapes), 1)
        sh = shapes[0]
        self.assertEqual(sh["type"], "text")
        self.assertEqual(sh["text"], "Text")
        self.assertTrue(len(sh["subpaths"]) >= 4)
        bb1 = self.bbox(sh)

        self.win.text_edit.setPlainText("CUT")
        self.win.text_timer.stop()
        self.win._apply_text_edit()
        app.processEvents()
        sh = self.win.doc["shapes"][0]
        self.assertEqual(sh["text"], "CUT")
        self.assertEqual(sh["name"], "Text: CUT")
        self.assertTrue(len(sh["subpaths"]) >= 3)

        # font change
        old_font = sh["font"]
        other_idx = next(i for i, f in enumerate(self.win.fonts) if f["id"] != old_font)
        self.win.font_combo.setCurrentIndex(other_idx)
        app.processEvents()
        self.assertNotEqual(self.win.doc["shapes"][0]["font"], old_font)
        # size change
        self.win.size_spin.setValue(60.0)
        app.processEvents()
        self.assertEqual(self.win.doc["shapes"][0]["size"], 60.0)
        bb2 = self.bbox(self.win.doc["shapes"][0])
        self.assertGreater(bb2[2] - bb2[0], (bb1[2] - bb1[0]) * 1.5)

        # text still cuts as paths before conversion
        tp = cutters.build_toolpath(self.win.doc["shapes"], self.win.doc["page"], self.win.doc["settings"])
        self.assertGreaterEqual(tp["stats"]["contours"], 3)
        self.assertGreater(tp["stats"]["cut_length_mm"], 50)

        # convert to curves
        self.win.convert_selection_to_curves()
        sh = self.win.doc["shapes"][0]
        self.assertEqual(sh["type"], "path")
        self.assertTrue(sh["name"].endswith("(curves)"))
        self.assertNotIn("text", sh)
        # undo restores editable text
        self.win.undo()
        self.assertEqual(self.win.doc["shapes"][0]["type"], "text")
        self.assertEqual(self.win.doc["shapes"][0]["text"], "CUT")

    def test_selection_actual_size_readout(self):
        sh = self.make_rect(50, 50, 150, 100)
        bb = self.bbox(sh)
        expected = (f"Actual size: {self.win.units.label(bb[2] - bb[0], 1)} × "
                    f"{self.win.units.label(bb[3] - bb[1], 1)}")
        self.assertEqual(self.win.sel_size_lbl.text(), expected)
        self.assertIn("Actual size", self.win.sel_size_lbl.text())
        self.assertIn(self.win.units.label(bb[2] - bb[0], 1), self.win.sel_label.text())
        self.assertIn(self.win.units.label(bb[3] - bb[1], 1), self.win.sel_label.text())

        sh2 = self.make_rect(200, 150, 260, 220)
        self.win.set_selection([sh["id"], sh2["id"]])
        app.processEvents()
        boxes = [self.bbox(sh), self.bbox(sh2)]
        bw = max(b[2] for b in boxes) - min(b[0] for b in boxes)
        bh = max(b[3] for b in boxes) - min(b[1] for b in boxes)
        self.assertIn("2 shapes", self.win.sel_label.text())
        self.assertIn(self.win.units.label(bw, 1), self.win.sel_label.text())
        self.assertIn(self.win.units.label(bh, 1), self.win.sel_label.text())
        self.assertEqual(
            self.win.sel_size_lbl.text(),
            f"Actual size: {self.win.units.label(bw, 1)} × {self.win.units.label(bh, 1)}")

        idx = self.win.unit_combo.findData("imperial")
        self.win.unit_combo.setCurrentIndex(idx)
        app.processEvents()
        self.assertIn(" in", self.win.sel_size_lbl.text())
        self.assertIn(" in", self.win.sel_label.text())

    def test_arrange_modify_controls_use_icons_with_tooltips(self):
        expected = {
            "weld", "subtract", "intersect", "outline", "simplify",
            "to-curves", "break-apart", "close-open", "reverse", "text-path",
            "exclude", "group", "ungroup", "shadow", "step-repeat", "nest", "distort",
            "stripes", "rhinestone",
        }
        self.assertEqual(set(self.win.arrange_buttons), expected)
        for key, b in self.win.arrange_buttons.items():
            self.assertEqual(b.text(), "")
            self.assertFalse(b.icon().isNull(), key)
            self.assertTrue(b.toolTip(), key)
            self.assertTrue(b.accessibleName(), key)
        for group in (self.win.align_buttons, self.win.transform_buttons):
            self.assertTrue(group)
            for key, b in group.items():
                self.assertEqual(b.text(), "")
                self.assertFalse(b.icon().isNull(), key)
                self.assertTrue(b.toolTip(), key)
                right = b.mapTo(self.win.sidebar_scroll.viewport(), b.rect().topRight()).x()
                self.assertLessEqual(right, self.win.sidebar_scroll.viewport().width(), key)
        self.assertIn("union", self.win.arrange_buttons["weld"].toolTip().lower())
        self.assertIn("centre of the media",
                      self.win.transform_buttons["center"].toolTip().lower())
        # The sidebar content (including all three arrange columns) fits its viewport.
        viewport = self.win.sidebar_scroll.viewport()
        self.assertLessEqual(self.win.sidebar_scroll.widget().width(), viewport.width())
        for key in ("intersect", "to-curves", "reverse", "step-repeat"):
            b = self.win.arrange_buttons[key]
            right = b.mapTo(viewport, b.rect().topRight()).x()
            self.assertLessEqual(right, viewport.width(), key)

    def test_rulers_stay_visible_and_adapt_to_zoom_and_units(self):
        self.assertTrue(self.win.h_ruler.isVisible())
        self.assertTrue(self.win.v_ruler.isVisible())
        self.assertEqual(self.win.h_ruler.height(), 24)
        self.assertEqual(self.win.v_ruler.width(), 24)
        self.assertEqual(self.win.ruler_corner.text(), "mm")

        def assert_rulers_on_canvas_edges():
            canvas = self.win.canvas
            h_ruler = self.win.h_ruler
            v_ruler = self.win.v_ruler
            self.assertTrue(h_ruler.isVisible())
            self.assertTrue(v_ruler.isVisible())
            c0 = canvas.mapTo(self.win, QPoint(0, 0))
            h0 = h_ruler.mapTo(self.win, QPoint(0, 0))
            v0 = v_ruler.mapTo(self.win, QPoint(0, 0))
            self.assertEqual(h0.x(), c0.x())
            self.assertEqual(h0.x() + h_ruler.width(), c0.x() + canvas.width())
            self.assertEqual(h0.y() + h_ruler.height(), c0.y())
            self.assertEqual(v0.y(), c0.y())
            self.assertEqual(v0.y() + v_ruler.height(), c0.y() + canvas.height())
            self.assertEqual(v0.x() + v_ruler.width(), c0.x())
            corner = self.win.ruler_corner
            corner_br = corner.mapTo(self.win, QPoint(corner.width(), corner.height()))
            self.assertEqual(corner_br.x(), h0.x())
            self.assertEqual(corner_br.y(), v0.y())

        assert_rulers_on_canvas_edges()
        step = self.win.h_ruler.major_step()
        self.win.zoom_at(QPoint(self.c.width() // 2, self.c.height() // 2), 4.0)
        app.processEvents()
        assert_rulers_on_canvas_edges()
        self.assertTrue(self.win.h_ruler.isVisible())
        self.assertLess(self.win.h_ruler.major_step(), step)

        # Resizing the window keeps both rulers attached to the canvas edges.
        self.win.resize(1280, 820)
        app.processEvents()
        assert_rulers_on_canvas_edges()

        # Even extreme zoom levels keep both rulers visible and paintable.
        for zoom in (0.005, 500.0):
            self.win.zoom = zoom
            self.win.canvas_view_changed()
            app.processEvents()
            self.assertTrue(self.win.h_ruler.isVisible())
            self.assertTrue(self.win.v_ruler.isVisible())
            img = self.win.h_ruler.grab().toImage()
            self.assertFalse(img.isNull())
            vimg = self.win.v_ruler.grab().toImage()
            self.assertFalse(vimg.isNull())

        idx = self.win.unit_combo.findData("imperial")
        self.win.unit_combo.setCurrentIndex(idx)
        app.processEvents()
        self.assertEqual(self.win.ruler_corner.text(), "in")
        assert_rulers_on_canvas_edges()

    def test_text_formatting_controls_geometry_and_persist(self):
        self.win.set_tool("text")
        self.click(100, 100)
        sh = self.win.doc["shapes"][0]
        self.win.text_edit.setPlainText("AB")
        self.win.text_timer.stop()
        self.win._apply_text_edit()
        app.processEvents()
        sh = self.win.doc["shapes"][0]
        base_bb = self.bbox(sh)
        base_count = len(sh["subpaths"])

        self.win.width_spin.setValue(150.0)
        app.processEvents()
        sh = self.win.doc["shapes"][0]
        self.assertAlmostEqual(sh["width"], 1.5)
        wide_bb = self.bbox(sh)
        self.assertAlmostEqual((wide_bb[2] - wide_bb[0]) / (base_bb[2] - base_bb[0]),
                               1.5, delta=0.05)

        self.win.tracking_spin.setValue(4.0)
        app.processEvents()
        sh = self.win.doc["shapes"][0]
        self.assertAlmostEqual(sh["tracking"], 4.0)
        self.assertGreater(self.bbox(sh)[2] - self.bbox(sh)[0],
                           wide_bb[2] - wide_bb[0])

        for chk, key in ((self.win.bold_chk, "bold"),
                         (self.win.italic_chk, "italic"),
                         (self.win.underline_chk, "underline")):
            chk.setChecked(True)
            app.processEvents()
            self.assertTrue(self.win.doc["shapes"][0][key])
        sh = self.win.doc["shapes"][0]
        self.assertGreater(len(sh["subpaths"]), base_count)
        styled_bb = self.bbox(sh)
        self.assertGreater(styled_bb[3], 0.0)

        tp = cutters.build_toolpath(self.win.doc["shapes"], self.win.doc["page"],
                                    self.win.doc["settings"])
        self.assertGreaterEqual(tp["stats"]["contours"], 4)
        self.assertGreater(tp["stats"]["cut_length_mm"], 50)
        out = cutters.generate_output(
            tp, self.win.doc["page"], {**self.win.doc["settings"], "profile": "lynx_s60"})
        self.assertIn("IN;", out)
        self.assertIn("PD", out)

        self.win.duplicate_selection()
        app.processEvents()
        dup = self.win.doc["shapes"][-1]
        for key in ("width", "bold", "italic", "underline", "tracking"):
            self.assertEqual(dup[key], sh[key])
        self.win.set_selection([sh["id"]])
        app.processEvents()
        self.assertAlmostEqual(self.win.width_spin.value(), 150.0)
        self.assertTrue(self.win.bold_chk.isChecked())
        self.assertTrue(self.win.italic_chk.isChecked())
        self.assertTrue(self.win.underline_chk.isChecked())

        self.win.convert_selection_to_curves()
        curves = self.win.shape_by_id(sh["id"])
        self.assertEqual(curves["type"], "path")
        for key in ("width", "bold", "italic", "underline"):
            self.assertNotIn(key, curves)
        self.win.undo()
        restored = self.win.shape_by_id(sh["id"])
        self.assertEqual(restored["type"], "text")
        self.assertTrue(restored["bold"])
        self.assertTrue(restored["italic"])
        self.assertTrue(restored["underline"])

    def test_units_switch_converts_length_controls_only(self):
        rect = self.make_rect(50, 50, 150, 100)
        self.win.set_tool("text")
        self.click(300, 200)
        text_id = self.win.doc["shapes"][-1]["id"]
        self.win.size_spin.setValue(25.4)
        self.win.tracking_spin.setValue(1.0)
        app.processEvents()

        self.win.set_selection([rect["id"]])
        app.processEvents()
        undo_len = len(self.win.undo_stack)
        idx = self.win.unit_combo.findData("imperial")
        self.assertGreaterEqual(idx, 0)
        rect_bb = self.bbox(rect)
        self.win.unit_combo.setCurrentIndex(idx)
        app.processEvents()
        self.assertTrue(self.win.units.imperial)
        self.assertEqual(self.win.page_w.suffix(), " in")
        self.assertAlmostEqual(self.win.page_w.value(), 600.0 / 25.4, places=2)
        self.assertAlmostEqual(self.win.spin_x.value(), rect_bb[0] / 25.4, places=3)
        self.assertAlmostEqual(self.win.spin_w.value(),
                               (rect_bb[2] - rect_bb[0]) / 25.4, places=3)
        self.assertAlmostEqual(self.win.stroke_w.value(), 0.3 / 25.4, places=3)
        self.assertEqual(len(self.win.undo_stack), undo_len)
        self.assertEqual(self.win.doc["page"]["w"], 600.0)
        # Non-length cutter settings keep their own units.
        self.assertIn("cm/s", self.win.speed_spin.suffix())
        self.assertNotIn("in", self.win.speed_spin.suffix())
        self.assertNotIn("in", self.win.force_spin.suffix())

        self.win.spin_x.setValue(2.0)
        app.processEvents()
        self.assertAlmostEqual(self.bbox(self.win.doc["shapes"][0])[0], 50.8, delta=0.05)
        self.win.spin_w.setValue(4.0)
        app.processEvents()
        self.assertAlmostEqual(self.bbox(self.win.doc["shapes"][0])[2]
                               - self.bbox(self.win.doc["shapes"][0])[0], 101.6, delta=0.1)
        self.assertAlmostEqual(self.win.doc["shapes"][0]["stroke_width"], 0.3, delta=0.01)
        self.win.stroke_w.setValue(0.05)
        app.processEvents()
        self.assertAlmostEqual(self.win.doc["shapes"][0]["stroke_width"], 1.27, places=3)
        self.win.overcut_spin.setValue(0.1)
        app.processEvents()
        self.assertAlmostEqual(self.win.doc["settings"]["overcut"], 2.54, places=3)
        self.win.ox_spin.setValue(1.0)
        self.win.oy_spin.setValue(-0.5)
        app.processEvents()
        self.assertAlmostEqual(self.win.doc["settings"]["origin_x"], 25.4, places=3)
        self.assertAlmostEqual(self.win.doc["settings"]["origin_y"], -12.7, places=3)
        self.win.page_w.setValue(10.0)
        app.processEvents()
        self.assertAlmostEqual(self.win.doc["page"]["w"], 254.0, places=3)
        self.win.speed_spin.setValue(30.0)
        app.processEvents()
        self.assertAlmostEqual(self.win.doc["settings"]["speed"], 30.0)

        from plexisign.ui.dialogs import OffsetDialog, SimplifyDialog
        offset_dlg = OffsetDialog(self.win, initial=25.4)
        self.assertEqual(offset_dlg.distance.suffix(), " in")
        self.assertAlmostEqual(offset_dlg.distance.value(), 1.0, places=3)
        offset_dlg.distance.setValue(0.5)
        self.assertAlmostEqual(offset_dlg.values()[0], 12.7, places=3)
        simplify_dlg = SimplifyDialog(self.win, initial=2.54)
        self.assertEqual(simplify_dlg.tolerance.suffix(), " in")
        self.assertAlmostEqual(simplify_dlg.tolerance.value(), 0.1, places=3)
        simplify_dlg.tolerance.setValue(0.2)
        self.assertAlmostEqual(simplify_dlg.value(), 5.08, places=3)

        self.win.set_selection([text_id])
        app.processEvents()
        self.assertEqual(self.win.size_spin.suffix(), " in")
        self.assertAlmostEqual(self.win.size_spin.value(), 1.0, places=3)
        self.win.size_spin.setValue(2.0)
        self.win.tracking_spin.setValue(0.1)
        app.processEvents()
        text = self.win.shape_by_id(text_id)
        self.assertAlmostEqual(text["size"], 50.8, places=3)
        self.assertAlmostEqual(text["tracking"], 2.54, places=3)

        # Switching back and forth is lossless.
        midx = self.win.unit_combo.findData("metric")
        for _ in range(4):
            self.win.unit_combo.setCurrentIndex(idx)
            app.processEvents()
            self.win.unit_combo.setCurrentIndex(midx)
            app.processEvents()
        self.assertEqual(self.win.page_w.suffix(), " mm")
        self.assertAlmostEqual(self.win.page_w.value(), 254.0, places=3)
        self.assertAlmostEqual(self.win.doc["page"]["w"], 254.0, places=3)
        text = self.win.shape_by_id(text_id)
        self.assertAlmostEqual(text["size"], 50.8, places=3)
        self.assertAlmostEqual(text["tracking"], 2.54, places=3)
        self.win.set_selection([rect["id"]])
        app.processEvents()
        self.assertAlmostEqual(self.win.stroke_w.value(), 1.27, places=3)
        self.assertAlmostEqual(self.win.overcut_spin.value(), 2.54, places=3)
        self.assertAlmostEqual(self.win.ox_spin.value(), 25.4, places=3)

    def test_double_click_text_focuses_editor(self):
        self.win.set_tool("text")
        self.click(100, 100)
        sh = self.win.doc["shapes"][0]
        bb = self.bbox(sh)
        self.win.set_selection([])
        self.win.set_tool("select")
        self.dclick((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)
        app.processEvents()
        self.assertEqual(self.win.tool, "select")
        self.assertEqual(len(self.win.selection), 1)
        self.assertTrue(self.win.text_edit.hasFocus())
        self.assertTrue(self.win.text_box.isVisible())


    # path text ------------------------------------------------------------
    def make_circle(self, cx=150, cy=150, r=60):
        self.win.set_tool("ellipse")
        self.drag(cx - r, cy - r, cx + r, cy + r)
        return self.win.doc["shapes"][-1]

    def _radii(self, sh, cx, cy):
        return [math.hypot(nd["x"] - cx, nd["y"] - cy)
                for sub in sh["subpaths"] for nd in sub["nodes"]]

    def _set_text(self, txt):
        self.win.text_edit.setPlainText(txt)
        self.win.text_timer.stop()
        self.win._apply_text_edit()
        app.processEvents()

    def test_path_text_tool_puts_text_around_a_shape(self):
        circle = self.make_circle()
        self.win.size_spin.setValue(12.0)
        QTest.keyClick(self.c, Qt.Key_T, Qt.ShiftModifier)
        self.assertEqual(self.win.tool, "pathtext")
        self.assertTrue(self.win.pathtext_tool_box.isVisible())
        self.click(150, 90)  # top of the circle outline
        sh = self.win.doc["shapes"][-1]
        self.assertEqual(len(self.win.doc["shapes"]), 2)
        self.assertEqual(sh["type"], "text")
        self.assertEqual(sh["path_text"]["source_id"], circle["id"])
        self.assertEqual(self.win.tool, "pathtext")  # stays active for the next one
        self.assertEqual(self.win.selection, [sh["id"]])
        self.assertTrue(self.win.text_edit.hasFocus())
        self.assertTrue(self.win.path_text_box.isVisible())
        self._set_text("ROUND BADGE")
        sh = self.win.doc["shapes"][-1]
        self.assertEqual(sh["text"], "ROUND BADGE")
        self.assertGreaterEqual(min(self._radii(sh, 150, 150)), 59.0)
        bb = self.bbox(sh)
        self.assertLess(bb[3], 150)
        self.assertAlmostEqual((bb[0] + bb[2]) / 2, 150, delta=4)  # centred on the click
        # Inside: the letters move inside the outline.
        self.win.pt_side_combo.setCurrentIndex(self.win.pt_side_combo.findData("inside"))
        app.processEvents()
        sh = self.win.doc["shapes"][-1]
        self.assertEqual(sh["path_text"]["side"], "inside")
        self.assertLessEqual(max(self._radii(sh, 150, 150)), 61.0)
        # Flip + position 50% puts it along the bottom, reading upright.
        self.win.pt_flip_chk.setChecked(True)
        self.win.pt_pos_spin.setValue(self.win.pt_pos_spin.value() + 50.0
                                      if self.win.pt_pos_spin.value() < 50 else
                                      self.win.pt_pos_spin.value() - 50.0)
        app.processEvents()
        sh = self.win.doc["shapes"][-1]
        self.assertGreater(self.bbox(sh)[1], 150)
        self.assertLessEqual(max(self._radii(sh, 150, 150)), 61.0)
        # Distance moves the text away from the outline; undo restores it.
        before = max(self._radii(sh, 150, 150))
        self.win.pt_offset_spin.setValue(5.0)
        app.processEvents()
        sh = self.win.doc["shapes"][-1]
        self.assertAlmostEqual(before - max(self._radii(sh, 150, 150)), 5.0, delta=0.4)
        self.win.undo()
        app.processEvents()
        sh = self.win.doc["shapes"][-1]
        self.assertAlmostEqual(sh["path_text"]["offset"], 0.0)
        # Clicking empty page with the tool does nothing.
        self.win.set_tool("pathtext")
        n = len(self.win.doc["shapes"])
        self.click(450, 450)
        self.assertEqual(len(self.win.doc["shapes"]), n)
        self.assertIn("Click on a shape", self.win.hint_label.text())

    def test_drag_handle_slides_path_text_and_undo(self):
        from plexisign import textpath
        self.make_circle()
        self.win.set_tool("pathtext")
        self.click(150, 90)
        sh = self.win.doc["shapes"][-1]
        self.win.set_selection([sh["id"]])
        self.c.setFocus()
        start = sh["path_text"]["start"]
        bb0 = self.bbox(sh)
        ax, ay, _, _ = textpath.anchor_point(sh["path_text"])
        # drag the diamond handle a quarter turn clockwise (top -> right side)
        self.press(ax, ay)
        self.assertEqual(self.c.drag["kind"], "path-text-slide")
        for k in range(1, 9):
            a = -math.pi / 2 + (math.pi / 2) * k / 8
            self.move(150 + 60 * math.cos(a), 150 + 60 * math.sin(a))
        self.release(210, 150)
        sh = self.win.shape_by_id(sh["id"])
        self.assertAlmostEqual((sh["path_text"]["start"] - start) % 1.0, 0.25, delta=0.02)
        bb1 = self.bbox(sh)
        self.assertGreater((bb1[0] + bb1[2]) / 2, (bb0[0] + bb0[2]) / 2 + 30)
        ax2, ay2, _, _ = textpath.anchor_point(sh["path_text"])
        self.assertAlmostEqual(ax2, 210, delta=1.5)
        self.assertAlmostEqual(ay2, 150, delta=1.5)
        self.win.undo()
        app.processEvents()
        sh = self.win.shape_by_id(sh["id"])
        self.assertAlmostEqual(sh["path_text"]["start"], start, places=6)
        # The Path Text tool slides by dragging the text itself; Esc cancels.
        self.win.set_tool("pathtext")
        bb = self.bbox(sh)
        undo_len = len(self.win.undo_stack)
        hit = next((nd["x"], nd["y"]) for sub in sh["subpaths"] for nd in sub["nodes"])
        self.press(*hit)
        self.assertEqual(self.c.drag["kind"], "path-text-slide")
        self.move(hit[0] + 20, hit[1] + 6)
        self.assertNotAlmostEqual(self.win.shape_by_id(sh["id"])["path_text"]["start"],
                                  start, places=3)
        QTest.keyClick(self.c, Qt.Key_Escape)
        app.processEvents()
        self.release(hit[0] + 20, hit[1] + 6)
        sh = self.win.shape_by_id(sh["id"])
        self.assertAlmostEqual(sh["path_text"]["start"], start, places=6)
        self.assertEqual(len(self.win.undo_stack), undo_len)
        self.assertBBoxAlmost(self.bbox(sh), bb, delta=0.01)

    def test_path_text_follows_its_shape_and_survives_save_and_curves(self):
        circle = self.make_circle()
        self.win.set_tool("pathtext")
        self.click(150, 90)
        sh = self.win.doc["shapes"][-1]
        sid = sh["id"]
        # Editing the source shape re-flows the text around it.
        self.win.set_selection([circle["id"]])
        self.win.nudge_selection(40, 0)
        app.processEvents()
        moved = self.win.shape_by_id(sid)
        self.assertGreaterEqual(min(self._radii(moved, 190, 150)), 59.0)
        moved_top = self.bbox(moved)[1]
        # Moving the text on its own carries its path along.
        self.win.set_selection([sid])
        self.win.nudge_selection(0, 10)
        app.processEvents()
        alone = self.win.shape_by_id(sid)
        self.assertAlmostEqual(self.bbox(alone)[1], moved_top + 10, delta=0.01)
        self.assertAlmostEqual(model.subpaths_bbox(alone["path_text"]["path"])[1], 100.0,
                               delta=0.2)
        # Save / load keeps live path text.
        path = os.path.join(self._prefs_tmp.name, "pt.plexisign")
        from plexisign import formats
        formats.save_project(self.win.doc, path)
        loaded = formats.load_project(path)
        lt = next(s for s in loaded["shapes"] if s["id"] == sid)
        self.assertEqual(lt["path_text"], alone["path_text"])
        # Deleting the guide leaves the text with its remembered path.
        self.win.set_selection([circle["id"]])
        self.win.delete_selected()
        app.processEvents()
        self.assertIsNotNone(self.win.shape_by_id(sid).get("path_text"))
        # Duplicate keeps it live; To Curves bakes it; undo restores.
        self.win.set_selection([sid])
        self.win.duplicate_selection()
        dup = self.win.doc["shapes"][-1]
        self.assertIn("path_text", dup)
        self.assertAlmostEqual(self.bbox(dup)[0], self.bbox(self.win.shape_by_id(sid))[0] + 5,
                               delta=0.01)
        self.win.set_selection([sid])
        self.win.convert_selection_to_curves()
        baked = self.win.shape_by_id(sid)
        self.assertEqual(baked["type"], "path")
        self.assertNotIn("path_text", baked)
        self.win.undo()
        self.assertIn("path_text", self.win.shape_by_id(sid))
        # Straighten takes the text off its path.
        self.win.set_selection([sid])
        self.win.pt_detach_btn.click()
        app.processEvents()
        flat = self.win.shape_by_id(sid)
        self.assertNotIn("path_text", flat)
        self.assertEqual(flat["type"], "text")
        self.assertFalse(self.win.path_text_box.isVisible())

    def test_text_on_path_command_fits_existing_text(self):
        rect = self.make_rect(50, 50, 250, 150)
        self.win.set_tool("text")
        self.click(300, 300)
        txt = self.win.doc["shapes"][-1]
        self._set_text("SIGN")
        self.win.set_selection([rect["id"], txt["id"]])
        self.win.arrange_buttons["text-path"].click()
        app.processEvents()
        txt = self.win.shape_by_id(txt["id"])
        self.assertEqual(txt["path_text"]["source_id"], rect["id"])
        bb = self.bbox(txt)
        self.assertLessEqual(bb[3], 50.5)   # standing on the top edge
        self.assertAlmostEqual((bb[0] + bb[2]) / 2, 150, delta=3)
        self.assertEqual(self.win.selection, [txt["id"]])
        self.win.undo()
        self.assertNotIn("path_text", self.win.shape_by_id(txt["id"]))
        # Needs exactly one text and one shape.
        self.win.set_selection([rect["id"]])
        self.win.fit_text_to_path()
        self.assertIn("Select one text object", self.win.hint_label.text())

    # FlexiSign-style arrange / production tools --------------------------------
    def test_group_and_ungroup_select_and_move_together(self):
        a = self.make_rect(50, 50, 100, 100)
        b = self.make_rect(150, 50, 200, 100)
        c = self.make_rect(250, 50, 300, 100)
        self.win.set_selection([a["id"], b["id"]])
        QTest.keyClick(self.c, Qt.Key_G, Qt.ControlModifier)
        app.processEvents()
        gid = self.win.shape_by_id(a["id"])["group"]
        self.assertTrue(gid)
        self.assertEqual(self.win.shape_by_id(b["id"])["group"], gid)
        # grouped shapes sit next to each other in the stacking order
        ids = [s["id"] for s in self.win.doc["shapes"]]
        self.assertEqual(abs(ids.index(a["id"]) - ids.index(b["id"])), 1)
        self.assertIn("grouped", self.win.layers.item(0).text() + self.win.layers.item(1).text()
                      + self.win.layers.item(2).text())
        # clicking one member selects the group; dragging moves both
        self.win.set_selection([])
        self.click(75, 75)
        self.assertEqual(set(self.win.selection), {a["id"], b["id"]})
        self.drag(75, 75, 75, 95)
        self.assertBBoxAlmost(self.bbox(self.win.shape_by_id(b["id"])), (150, 70, 200, 120))
        self.assertBBoxAlmost(self.bbox(self.win.shape_by_id(c["id"])), (250, 50, 300, 100))
        # Shift+click removes the whole group from the selection
        self.click(275, 75, Qt.ShiftModifier)
        self.assertEqual(len(self.win.selection), 3)
        self.click(175, 95, Qt.ShiftModifier)
        self.assertEqual(self.win.selection, [c["id"]])
        # duplicates form their own new group
        self.win.set_selection([a["id"]])
        self.win.duplicate_selection()
        dups = [self.win.shape_by_id(i) for i in self.win.selection]
        self.assertEqual(len(dups), 2)
        self.assertEqual(dups[0]["group"], dups[1]["group"])
        self.assertNotEqual(dups[0]["group"], gid)
        # ungroup
        self.win.set_selection([a["id"]])
        QTest.keyClick(self.c, Qt.Key_G, Qt.ControlModifier | Qt.ShiftModifier)
        app.processEvents()
        self.assertNotIn("group", self.win.shape_by_id(a["id"]))
        self.win.set_selection([a["id"]])
        self.assertEqual(self.win.selection, [a["id"]])
        self.win.undo()
        self.assertEqual(self.win.shape_by_id(a["id"])["group"], gid)

    def test_distribute_and_align_treat_groups_as_units(self):
        a = self.make_rect(10, 50, 30, 70)
        b = self.make_rect(40, 50, 50, 70)
        c = self.make_rect(150, 50, 190, 70)
        left, right = self.bbox(a)[0], self.bbox(c)[2]
        self.win.set_selection([a["id"], b["id"], c["id"]])
        self.win.align_buttons["dist-h"].click()
        app.processEvents()
        boxes = sorted(self.bbox(self.win.shape_by_id(s["id"])) for s in (a, b, c))
        gaps = [boxes[1][0] - boxes[0][2], boxes[2][0] - boxes[1][2]]
        self.assertAlmostEqual(gaps[0], gaps[1], delta=0.01)
        self.assertAlmostEqual(boxes[0][0], left, delta=0.01)
        self.assertAlmostEqual(boxes[2][2], right, delta=0.01)
        self.win.set_selection([a["id"]])
        self.win.distribute_selection("v")
        self.assertIn("three or more", self.win.hint_label.text())
        # a group aligns as one block
        self.win.set_selection([a["id"], b["id"]])
        self.win.group_selection()
        d = self.make_rect(60, 120, 80, 160)
        self.win.set_selection([a["id"], d["id"]])
        top = min(self.bbox(a)[1], self.bbox(b)[1])
        self.win.align_selection("top")
        self.assertAlmostEqual(self.bbox(self.win.shape_by_id(d["id"]))[1], top, delta=0.01)
        self.assertAlmostEqual(min(self.bbox(self.win.shape_by_id(a["id"]))[1],
                                   self.bbox(self.win.shape_by_id(b["id"]))[1]), top, delta=0.01)

    def test_step_and_repeat_with_serial_numbers(self):
        self.win.set_tool("text")
        self.click(50, 50)
        self._set_text("No. 008")
        src = self.win.doc["shapes"][-1]
        bb = self.bbox(src)
        self.win.step_and_repeat(columns=3, rows=2, gap_x=4, gap_y=6, serialize=True)
        texts = [s for s in self.win.doc["shapes"] if s.get("type") == "text"]
        self.assertEqual(len(texts), 6)
        self.assertEqual([t["text"] for t in texts],
                         ["No. 008", "No. 009", "No. 010", "No. 011", "No. 012", "No. 013"])
        self.assertEqual(len(self.win.selection), 6)
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        last = self.bbox(texts[-1])  # row 2, column 3 — re-outlined, so compare its anchor
        self.assertAlmostEqual(texts[-1]["x"], src["x"] + 2 * (w + 4), delta=0.01)
        self.assertAlmostEqual(texts[-1]["y"], src["y"] + (h + 6), delta=0.01)
        self.assertGreater(last[0], bb[2])
        self.assertEqual(MainWindow.serialize_text("A9", 1), "A10")
        self.assertEqual(MainWindow.serialize_text("PART-0099B", 1), "PART-0100B")
        self.assertEqual(MainWindow.serialize_text("none", 5), "none")
        self.win.undo()
        self.assertEqual(len(self.win.doc["shapes"]), 1)
        # the dialog path
        from plexisign.ui.dialogs import StepRepeatDialog
        self.win.set_selection([self.win.doc["shapes"][0]["id"]])
        with mock.patch.object(StepRepeatDialog, "exec", return_value=QDialog.Accepted):
            self.win.arrange_buttons["step-repeat"].click()
        app.processEvents()
        self.assertEqual(len(self.win.doc["shapes"]), 3)  # default 3 × 1
        self.assertEqual(self.win.doc["shapes"][-1]["text"], "No. 010")

    def test_shadow_and_exclude(self):
        a = self.make_rect(50, 50, 100, 100)
        self.win.set_selection([a["id"]])
        self.win.add_shadow(style="block", dx=5, dy=5, color="#000000", knockout=True)
        shadow = self.win.shape_by_id(self.win.selection[0])
        self.assertEqual(shadow["name"], "Block shadow")
        self.assertEqual(shadow["fill"], "#000000")
        self.assertEqual(self.win.doc["shapes"].index(shadow), 0)  # behind the artwork
        ab = self.bbox(a)
        self.assertBBoxAlmost(self.bbox(shadow), (ab[0], ab[1], ab[2] + 5, ab[3] + 5),
                              delta=0.01)
        from plexisign.ui.dialogs import ShadowDialog
        self.win.set_selection([a["id"]])
        with mock.patch.object(ShadowDialog, "exec", return_value=QDialog.Accepted):
            self.win.arrange_buttons["shadow"].click()
        drop = self.win.shape_by_id(self.win.selection[0])
        self.assertEqual(drop["name"], "Drop shadow")
        self.win.undo()
        self.win.undo()
        self.assertEqual(len(self.win.doc["shapes"]), 1)
        b = self.make_rect(75, 50, 125, 100)
        self.win.set_selection([a["id"], b["id"]])
        self.win.arrange_buttons["exclude"].click()
        app.processEvents()
        self.assertEqual(len(self.win.doc["shapes"]), 1)
        ex = self.win.doc["shapes"][0]
        self.assertEqual(ex["name"], "Exclude")
        self.assertEqual(len(ex["subpaths"]), 2)

    def test_arrow_tool_and_change_case(self):
        QTest.keyClick(self.c, Qt.Key_W)
        self.assertEqual(self.win.tool, "arrow")
        self.drag(200, 100, 100, 140)  # dragged leftwards -> points left
        arrow = self.win.doc["shapes"][-1]
        self.assertEqual(arrow["name"], "Arrow")
        self.assertEqual(arrow["shape_kind"], "arrow")
        tip = min(arrow["subpaths"][0]["nodes"], key=lambda n: n["x"])
        self.assertAlmostEqual(tip["x"], 100, delta=0.6)
        self.assertAlmostEqual(tip["y"], 120, delta=0.6)
        self.win.set_tool("text")
        self.click(50, 250)
        self._set_text("open now")
        self.win.case_buttons["upper"].click()
        sh = self.win.doc["shapes"][-1]
        self.assertEqual(sh["text"], "OPEN NOW")
        self.win.case_buttons["title"].click()
        self.assertEqual(self.win.doc["shapes"][-1]["text"], "Open Now")
        self.win.undo()
        self.assertEqual(self.win.doc["shapes"][-1]["text"], "OPEN NOW")
        # pending typing is committed before the case change, not lost
        self.win.set_selection([sh["id"]])
        self.win.focus_text_edit()
        self.win.text_edit.setPlainText("Typed")
        self.assertTrue(self.win.text_timer.isActive())
        self.win.case_buttons["lower"].click()
        self.assertEqual(self.win.shape_by_id(sh["id"])["text"], "typed")

    def test_weeding_and_passes_controls(self):
        self.make_rect(50, 50, 100, 80)
        self.make_rect(50, 100, 100, 130)
        self.win.weed_border_chk.setChecked(True)
        self.win.weed_margin_spin.setValue(3.0)
        self.win.weed_h_chk.setChecked(True)
        self.win.passes_spin.setValue(2)
        self.assertEqual(self.win.blade_spin.text(), "Off")
        self.win.blade_spin.setValue(0.25)
        app.processEvents()
        s = self.win.doc["settings"]
        self.assertAlmostEqual(s["blade_offset"], 0.25)
        self.assertTrue(s["weed_border"])
        self.assertAlmostEqual(s["weed_margin"], 3.0)
        self.assertTrue(s["weed_lines_h"])
        self.assertEqual(s["cut_passes"], 2)
        self.win.toggle_preview(True)
        app.processEvents()
        # 2 rectangles + 1 weed line + border, each cut twice
        self.assertEqual(self.win.toolpath["stats"]["contours"], 8)
        self.win.undo()  # blade offset
        app.processEvents()
        self.assertAlmostEqual(self.win.doc["settings"]["blade_offset"], 0.0)
        self.win.undo()  # passes
        app.processEvents()
        self.assertEqual(self.win.doc["settings"]["cut_passes"], 1)
        self.assertEqual(self.win.passes_spin.value(), 1)

    def test_production_manager_tiling_panels(self):
        from plexisign.ui.cutter_preview import CutterPreviewDialog
        self.make_rect(20, 20, 520, 120)
        self.win.doc["settings"].update({"media_w": 300.0, "media_h": 3000.0,
                                         "media_margin_left": 0.0, "media_margin_right": 0.0})
        dlg = CutterPreviewDialog(self.win, self.win.doc)
        try:
            self.assertFalse(dlg.preview()["fits"])
            self.assertFalse(dlg.tile_w_spin.isEnabled())
            self.assertIn("one piece", dlg.tile_info.text())
            dlg.tile_chk.setChecked(True)
            app.processEvents()
            data = dlg.preview()
            self.assertTrue(data["fits"])
            self.assertEqual(len(data["toolpath"]["tiles"]), 2)
            self.assertIn("2 panels", dlg.tile_info.text())
            self.assertEqual(dlg.tile_w_spin.text(), "Usable media width")
            self.assertFalse(dlg.tile_index_spin.isEnabled())
            dlg.tile_mode_combo.setCurrentIndex(dlg.tile_mode_combo.findData("single"))
            dlg.tile_index_spin.setValue(2)
            app.processEvents()
            self.assertTrue(dlg.tile_index_spin.isEnabled())
            self.assertIn("cutting panel 2", dlg.tile_info.text())
            self.assertEqual(dlg.tile_index_spin.maximum(), 2)
            vals = dlg.values()
            self.assertTrue(vals["tile_enabled"])
            self.assertEqual(vals["tile_mode"], "single")
            self.assertEqual(vals["tile_index"], 2)
            self.assertAlmostEqual(vals["tile_overlap"], 10.0)
        finally:
            dlg.deleteLater()
        # accepted settings drive the saved cutter file
        self.win.doc["settings"].update(vals)
        tp, out = self.win._build_cutter_output()
        self.assertTrue(all(c["tile"] == 2 for c in tp["contours"]))
        self.assertIn("PD", out)

    def test_nest_packs_artwork_on_the_roll(self):
        a = self.make_rect(300, 300, 400, 350)
        b = self.make_rect(50, 420, 90, 520)
        c = self.make_rect(450, 100, 500, 130)
        self.win.set_selection([a["id"], c["id"]])
        self.win.group_selection()
        self.win.set_selection([])

        def centre(bb):
            return ((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)
        apart = math.dist(centre(self.bbox(a)), centre(self.bbox(c)))
        # nothing selected -> nests everything
        self.win.nest_selection(width=300, spacing=2, allow_rotate=True)
        boxes = {s["id"]: self.bbox(self.win.shape_by_id(s["id"])) for s in (a, b, c)}
        for bb in boxes.values():
            self.assertGreaterEqual(bb[0], 2 - 1e-6)
            self.assertLessEqual(bb[2], 298 + 1e-6)
            self.assertGreaterEqual(bb[1], 2 - 1e-6)
        # the group moved as one rigid block (members keep their distance)
        ab, cb = boxes[a["id"]], boxes[c["id"]]
        self.assertAlmostEqual(math.dist(centre(ab), centre(cb)), apart, delta=0.01)
        self.assertIn("Nested 2 item(s) into 300", self.win.hint_label.text())
        self.win.undo()
        self.assertBBoxAlmost(self.bbox(self.win.shape_by_id(b["id"])), (50, 420, 90, 520))
        # dialog path uses the usable media width by default
        from plexisign.ui.dialogs import NestDialog
        self.win.doc["settings"].update({"media_w": 250.0, "media_margin_left": 10.0,
                                         "media_margin_right": 15.0})
        self.assertAlmostEqual(self.win.nest_width_default(), 225.0)
        self.win.set_selection([b["id"]])
        with mock.patch.object(NestDialog, "exec", return_value=QDialog.Accepted):
            self.win.arrange_buttons["nest"].click()
        self.assertAlmostEqual(self.bbox(self.win.shape_by_id(b["id"]))[0], 3.0, delta=0.01)

    def test_knife_cuts_shapes_apart(self):
        a = self.make_rect(50, 50, 150, 100)
        b = self.make_rect(200, 50, 260, 100)
        self.win.set_selection([])
        QTest.keyClick(self.c, Qt.Key_K)
        self.assertEqual(self.win.tool, "knife")
        self.drag(100, 30, 100, 120)  # straight down through the first rectangle
        pieces = [self.win.shape_by_id(i) for i in self.win.selection]
        self.assertEqual(len(pieces), 2)
        self.assertEqual(len(self.win.doc["shapes"]), 3)
        boxes = sorted(self.bbox(p) for p in pieces)
        self.assertAlmostEqual(boxes[0][2], boxes[1][0], delta=0.6)
        self.assertTrue(all(p["name"].startswith("Rectangle ") for p in pieces))
        self.assertIsNotNone(self.win.shape_by_id(b["id"]))  # untouched
        # a line that does not cross completely does nothing
        n = len(self.win.doc["shapes"])
        self.drag(230, 30, 230, 70)
        self.assertEqual(len(self.win.doc["shapes"]), n)
        self.assertIn("must cross", self.win.hint_label.text())
        self.win.undo()
        self.assertEqual(len(self.win.doc["shapes"]), 2)
        self.assertIsNotNone(self.win.shape_by_id(a["id"]))
        # text is converted to curves and cut
        self.win.set_tool("text")
        self.click(300, 200)
        self._set_text("II")
        t = self.win.doc["shapes"][-1]
        bb = self.bbox(t)
        self.win.set_selection([t["id"]])
        midy = (bb[1] + bb[3]) / 2
        self.assertGreater(self.win.knife_cut((bb[0] - 5, midy), (bb[2] + 5, midy)), 1)
        self.assertTrue(all(self.win.shape_by_id(i)["type"] == "path"
                            for i in self.win.selection))

    def test_eraser_removes_a_brush_stroke(self):
        a = self.make_rect(50, 50, 150, 100)
        self.win.set_selection([])
        QTest.keyClick(self.c, Qt.Key_X)
        self.assertEqual(self.win.tool, "eraser")
        self.assertTrue(self.win.eraser_tool_box.isVisible())
        self.win.eraser_size_spin.setValue(10.0)
        self.drag(100, 30, 100, 120, steps=10)
        sh = self.win.shape_by_id(a["id"])
        self.assertEqual(len(sh["subpaths"]), 2)  # split into two halves
        from plexisign import geometry
        g = geometry.evenodd_geometry(sh["subpaths"])
        full = (self.bbox(sh)[2] - self.bbox(sh)[0]) * (self.bbox(sh)[3] - self.bbox(sh)[1])
        self.assertAlmostEqual(full - g.area, 10 * (self.bbox(sh)[3] - self.bbox(sh)[1]),
                               delta=15)
        # erasing all of a small shape deletes it
        tiny = self.make_rect(300, 300, 304, 304)
        self.win.set_selection([])
        self.win.set_tool("eraser")
        self.win.eraser_size_spin.setValue(20.0)
        self.click(302, 302)
        self.assertIsNone(self.win.shape_by_id(tiny["id"]))
        self.win.undo()
        self.assertIsNotNone(self.win.shape_by_id(tiny["id"]))
        # strokes in empty space change nothing and add no undo step
        n = len(self.win.undo_stack)
        self.drag(450, 450, 480, 480)
        self.assertEqual(len(self.win.undo_stack), n)

    def test_block_text_alignment_and_vertical(self):
        self.win.set_tool("text")
        self.drag(50, 50, 150, 60)  # a 100 mm wide text box
        sh = self.win.doc["shapes"][-1]
        self.assertEqual(sh["type"], "text")
        self.assertAlmostEqual(sh["block_width"], 100, delta=0.6)
        self.assertAlmostEqual(self.win.block_width_spin.value(), sh["block_width"], delta=0.05)
        self._set_text("The quick brown fox jumps over the lazy dog again and again")
        sh = self.win.doc["shapes"][-1]
        bb = self.bbox(sh)
        self.assertLessEqual(bb[2] - bb[0], 101)
        self.assertGreater(bb[3] - bb[1], 2 * float(sh["size"]))  # wrapped to several lines
        self.win.text_align_combo.setCurrentIndex(self.win.text_align_combo.findData("justify"))
        app.processEvents()
        self.assertEqual(self.win.doc["shapes"][-1]["align"], "justify")
        self.win.block_width_spin.setValue(0)
        app.processEvents()
        self.assertEqual(self.win.block_width_spin.text(), "Off")
        one_line = self.bbox(self.win.doc["shapes"][-1])
        self.assertGreater(one_line[2] - one_line[0], 200)
        self.win.vertical_chk.setChecked(True)
        app.processEvents()
        vb = self.bbox(self.win.doc["shapes"][-1])
        self.assertGreater(vb[3] - vb[1], vb[2] - vb[0])
        self.win.undo()
        self.assertFalse(self.win.doc["shapes"][-1].get("vertical"))
        self.win.convert_selection_to_curves()
        curves = self.win.doc["shapes"][-1]
        for key in ("align", "block_width", "vertical"):
            self.assertNotIn(key, curves)
        # a plain click still places ordinary text
        self.win.set_tool("text")
        self.click(300, 300)
        self.assertNotIn("block_width", self.win.doc["shapes"][-1])

    def test_guides_from_rulers_and_snapping(self):
        ruler = self.win.h_ruler
        target = self.c.mapTo(self.win, self.pt(0, 120))
        start = ruler.mapFrom(self.win, target)
        start.setY(ruler.height() // 2)
        QTest.mousePress(ruler, Qt.LeftButton, Qt.NoModifier, start)
        # drag down onto the canvas at y = 120 mm
        canvas_pt = self.pt(100, 120)
        ev_pos = ruler.mapFromGlobal(self.c.mapToGlobal(canvas_pt))
        QTest.mouseMove(ruler, ev_pos)
        app.processEvents()
        self.assertIsNotNone(self.c.guide_preview)
        QTest.mouseRelease(ruler, Qt.LeftButton, Qt.NoModifier, ev_pos)
        app.processEvents()
        self.assertEqual(len(self.win.guides("h")), 1)
        self.assertAlmostEqual(self.win.guides("h")[0], 120, delta=1.0)
        self.assertIsNone(self.c.guide_preview)
        self.win.add_guide("v", 75.0)
        # snapping off: shapes go exactly where dragged
        self.win.snap_chk.setChecked(False)
        sh = self.make_rect(72, 50, 150, 100)
        self.assertAlmostEqual(self.bbox(sh)[0], 72, delta=0.6)
        # snapping on: drawing and moving snap to guides / grid
        self.win.snap_chk.setChecked(True)
        self.assertTrue(self.win.snap_on)
        sh2 = self.make_rect(73, 152, 128, 199)
        bb = self.bbox(sh2)
        self.assertAlmostEqual(bb[0], 75.0, places=6)     # vertical guide
        self.assertAlmostEqual(bb[3], 200.0, places=6)    # 10 mm grid line
        # with the grid hidden only guides snap: drag the top edge near 120
        self.win.grid_chk.setChecked(False)
        top = bb[1]
        self.drag(100, 175, 100, 175 - (top - 118))
        bb2 = self.bbox(self.win.shape_by_id(sh2["id"]))
        self.assertAlmostEqual(bb2[1], self.win.guides("h")[0], places=6)
        self.win.grid_chk.setChecked(True)
        # guides are saved with the document and undoable
        from plexisign import formats
        path = os.path.join(self._prefs_tmp.name, "g.plexisign")
        formats.save_project(self.win.doc, path)
        self.assertEqual(formats.load_project(path)["guides"]["v"], [75.0])
        # dragging a guide back onto the ruler removes it
        self.win.set_selection([])
        self.press(75, 300)
        self.assertEqual(self.c.drag["kind"], "guide")
        QTest.mouseMove(self.c, QPoint(self.pt(75, 300).x(), -5))
        QTest.mouseRelease(self.c, Qt.LeftButton, Qt.NoModifier, QPoint(self.pt(75, 300).x(), -5))
        app.processEvents()
        self.assertEqual(self.win.guides("v"), [])
        self.win.undo()
        self.assertEqual(self.win.guides("v"), [75.0])
        self.win.clear_guides()
        self.assertEqual(self.win.guides("h") + self.win.guides("v"), [])

    def test_measure_tool_reports_distance(self):
        QTest.keyClick(self.c, Qt.Key_M)
        self.assertEqual(self.win.tool, "measure")
        n = len(self.win.undo_stack)
        self.win.snap_chk.setChecked(False)
        self.drag(100, 100, 130, 140)
        self.assertIn("Distance", self.win.hint_label.text())
        a, b = self.c.measurement
        self.assertAlmostEqual(math.dist(a, b), 50, delta=1.0)
        self.assertEqual(len(self.win.undo_stack), n)  # measuring never edits
        self.assertEqual(self.win.doc["shapes"], [])
        text = self.c.measure_text((0, 0), (10, -10))
        self.assertIn("Angle 45.0°", text)
        self.win.set_tool("select")
        self.assertIsNone(self.c.measurement)

    def test_distort_with_live_preview(self):
        from plexisign.ui.dialogs import DistortDialog
        a = self.make_rect(50, 50, 250, 90)
        self.win.set_tool("text")
        self.click(60, 150)
        self._set_text("ARCH")
        t = self.win.doc["shapes"][-1]
        self.win.set_selection([a["id"], t["id"]])
        before_a = self.bbox(a)
        seen = {}

        def fake_exec(dlg):
            # the canvas previews while the dialog is open
            dlg.style.setCurrentIndex(dlg.style.findData("arch"))
            dlg.amount.setValue(40)
            seen["preview"] = self.bbox(self.win.shape_by_id(a["id"]))
            return QDialog.Rejected
        with mock.patch.object(DistortDialog, "exec", fake_exec):
            self.win.arrange_buttons["distort"].click()
        self.assertLess(seen["preview"][1], before_a[1] - 5)
        # cancel restores everything, including live text, with no undo step
        self.assertBBoxAlmost(self.bbox(self.win.shape_by_id(a["id"])), before_a, delta=1e-6)
        self.assertEqual(self.win.shape_by_id(t["id"])["type"], "text")
        n = len(self.win.undo_stack)

        def accept_exec(dlg):
            dlg.style.setCurrentIndex(dlg.style.findData("arch"))
            dlg.amount.setValue(40)
            return QDialog.Accepted
        with mock.patch.object(DistortDialog, "exec", accept_exec):
            self.win.arrange_buttons["distort"].click()
        self.assertEqual(len(self.win.undo_stack), n + 1)
        arched = self.win.shape_by_id(a["id"])
        self.assertGreater(len(arched["subpaths"][0]["nodes"]), 20)
        self.assertLess(self.bbox(arched)[1], before_a[1] - 5)
        self.assertEqual(self.win.shape_by_id(t["id"])["type"], "path")  # text baked
        self.win.undo()
        self.assertEqual(self.win.shape_by_id(t["id"])["type"], "text")
        self.assertBBoxAlmost(self.bbox(self.win.shape_by_id(a["id"])), before_a, delta=1e-6)
        # direct call with every preset
        from plexisign import geometry
        for st in geometry.DISTORT_STYLES:
            self.win.set_selection([a["id"]])
            self.win.distort_selection(st, 0.3)
        self.assertGreater(len(self.win.undo_stack), n)

    def test_stripes_and_rhinestone_template(self):
        from plexisign import geometry
        from plexisign.ui.dialogs import RhinestoneDialog, StripesDialog
        a = self.make_rect(50, 50, 150, 100)
        area0 = geometry.evenodd_geometry(a["subpaths"]).area
        self.win.set_selection([a["id"]])
        with mock.patch.object(StripesDialog, "exec", return_value=QDialog.Accepted):
            self.win.arrange_buttons["stripes"].click()  # defaults: 3 mm / 2 mm, 0°
        striped = self.win.shape_by_id(a["id"])
        self.assertGreater(len(striped["subpaths"]), 5)
        self.assertAlmostEqual(geometry.evenodd_geometry(striped["subpaths"]).area / area0,
                               0.6, delta=0.05)
        self.win.undo()
        self.assertEqual(len(self.win.shape_by_id(a["id"])["subpaths"]), 1)
        # rhinestones: a new template shape of holes on top, artwork kept
        self.win.set_selection([a["id"]])
        with mock.patch.object(RhinestoneDialog, "exec", return_value=QDialog.Accepted):
            self.win.arrange_buttons["rhinestone"].click()
        tmpl = self.win.shape_by_id(self.win.selection[0])
        self.assertTrue(tmpl["name"].startswith("Rhinestones ("))
        self.assertIsNotNone(self.win.shape_by_id(a["id"]))
        holes = tmpl["subpaths"]
        self.assertGreater(len(holes), 20)
        hb = model.subpaths_bbox(holes[:1])
        self.assertAlmostEqual(hb[2] - hb[0], 2.8 + 0.2, delta=0.01)  # SS10 + clearance
        self.win.set_selection([a["id"]])
        self.win.rhinestone_selection(2.8, 0.5, "both", 0.2)
        both = self.win.shape_by_id(self.win.selection[0])
        self.assertGreater(len(both["subpaths"]), len(holes))
        tiny = self.make_rect(400, 400, 401, 401)
        self.win.set_selection([tiny["id"]])
        self.win.rhinestone_selection(6.4, 0.5, "outline", 0.2)
        self.assertEqual(len(self.win.shape_by_id(self.win.selection[0])["subpaths"]), 1)

    def test_on_canvas_kerning_with_text_tool(self):
        from plexisign import textpath
        self.win.set_tool("text")
        self.click(100, 100)
        self._set_text("WAVE")
        sh = self.win.doc["shapes"][-1]
        width0 = self.bbox(sh)[2] - self.bbox(sh)[0]
        self.win.set_tool("text")
        self.win.set_selection([sh["id"]])
        handles = self.c._kern_handles()[1]
        self.assertEqual(len(handles), 3)  # one per gap: W|A, A|V, V|E
        x, y, prev = handles[0]
        self.assertEqual(prev, 0)
        n = len(self.win.undo_stack)
        self.drag(x, y, x - 4, y)  # tighten the W-A gap by about 4 mm
        sh = self.win.shape_by_id(sh["id"])
        self.assertAlmostEqual(float(sh["kerning"]["0"]), -4.0, delta=0.6)
        self.assertEqual(len(self.win.doc["shapes"]), 1)   # no new text placed
        self.assertEqual(len(self.win.undo_stack), n + 1)
        self.assertAlmostEqual(self.bbox(sh)[2] - self.bbox(sh)[0],
                               width0 + float(sh["kerning"]["0"]), delta=0.05)
        self.assertTrue(self.win.reset_kern_btn.isEnabled())
        # kerning survives editing other properties and is undoable
        self.win.size_spin.setValue(30.0)
        app.processEvents()
        self.assertIn("kerning", self.win.shape_by_id(sh["id"]))
        self.win.reset_kern_btn.click()
        self.assertNotIn("kerning", self.win.shape_by_id(sh["id"]))
        self.win.undo()
        self.assertIn("kerning", self.win.shape_by_id(sh["id"]))
        # no handles outside the Text tool
        self.win.set_tool("select")
        self.assertEqual(self.c._kern_handles()[1], [])
        self.assertEqual(textpath.text_kerning({"kerning": {"x": 1, "2": "bad", "3": 0}}), {})

    def test_wheel_does_not_change_dropdowns_or_numbers_until_clicked(self):
        from PySide6.QtCore import QPointF as _P
        from PySide6.QtGui import QWheelEvent
        combo = self.win.profile_combo
        scroll = self.win.sidebar_scroll.verticalScrollBar()
        self.win.sidebar_scroll.ensureWidgetVisible(combo)
        app.processEvents()
        self.assertEqual(combo.focusPolicy(), Qt.StrongFocus)

        def wheel(widget, steps=-1):
            centre = _P(widget.width() / 2, widget.height() / 2)
            ev = QWheelEvent(centre, _P(widget.mapToGlobal(centre.toPoint())), QPoint(0, 0),
                             QPoint(0, 120 * steps), Qt.NoButton, Qt.NoModifier,
                             Qt.NoScrollPhase, False)
            QApplication.sendEvent(widget, ev)
            app.processEvents()

        self.c.setFocus()
        idx = combo.currentIndex()
        scroll.setValue(max(0, scroll.value() - 200))
        before = scroll.value()
        wheel(combo, -1)
        self.assertEqual(combo.currentIndex(), idx)           # unchanged
        self.assertFalse(combo.hasFocus())                    # wheel doesn't focus it
        self.assertGreater(scroll.value(), before)            # the panel scrolled instead
        # once clicked (focused), the wheel works as usual
        combo.setFocus(Qt.MouseFocusReason)
        app.processEvents()
        wheel(combo, -1)
        self.assertNotEqual(combo.currentIndex(), idx)
        # number fields behave the same way
        spin = self.win.speed_spin
        self.assertEqual(spin.focusPolicy(), Qt.StrongFocus)
        self.c.setFocus()
        app.processEvents()
        value = spin.value()
        scroll.setValue(max(0, scroll.value() - 200))
        before = scroll.value()
        wheel(spin, 1)
        self.assertEqual(spin.value(), value)
        self.assertFalse(spin.hasFocus())
        self.assertLess(scroll.value(), before + 1)
        spin.setFocus(Qt.MouseFocusReason)
        app.processEvents()
        wheel(spin, 1)
        self.assertNotEqual(spin.value(), value)

    def test_snap_to_nodes_and_vinyl_palette(self):
        from PySide6.QtWidgets import QColorDialog
        from plexisign.ui.widgets import VINYL_COLOURS
        self.assertEqual(QColorDialog.customColor(2).name(), VINYL_COLOURS[2][1])
        a = self.make_rect(50, 50, 150, 100)
        corner = (a["subpaths"][0]["nodes"][2]["x"], a["subpaths"][0]["nodes"][2]["y"])
        self.win.grid_chk.setChecked(False)
        self.win.snap_chk.setChecked(True)
        # a new line starting near the rectangle's corner starts exactly on it
        self.win.set_tool("line")
        self.drag(corner[0] + 2, corner[1] + 2, 250, 160)
        line = self.win.doc["shapes"][-1]
        start = line["subpaths"][0]["nodes"][0]
        self.assertAlmostEqual(start["x"], corner[0], places=6)
        self.assertAlmostEqual(start["y"], corner[1], places=6)
        # node dragging snaps onto another shape's node but never onto itself
        end = line["subpaths"][0]["nodes"][1]
        self.win.set_selection([line["id"]])
        self.win.set_tool("node")
        target = a["subpaths"][0]["nodes"][1]
        self.drag(end["x"], end["y"], target["x"] + 2, target["y"] - 2)
        end = self.win.shape_by_id(line["id"])["subpaths"][0]["nodes"][1]
        self.assertAlmostEqual(end["x"], target["x"], places=6)
        self.assertAlmostEqual(end["y"], target["y"], places=6)
        self.win.snap_chk.setChecked(False)
        self.win.set_tool("line")
        self.drag(corner[0] + 2, corner[1] + 2, 250, 200)
        start = self.win.doc["shapes"][-1]["subpaths"][0]["nodes"][0]
        self.assertGreater(abs(start["x"] - corner[0]), 1.0)

    def test_y_field_up_arrow_moves_selection_up(self):
        sh = self.make_rect(50, 100, 150, 150)
        self.win.set_selection([sh["id"]])
        top = self.bbox(sh)[1]
        y = self.win.spin_y
        self.assertAlmostEqual(y.value(), top, places=2)
        y.setFocus()
        app.processEvents()
        QTest.keyClick(y, Qt.Key_Up)
        app.processEvents()
        self.assertAlmostEqual(self.bbox(self.win.shape_by_id(sh["id"]))[1], top - 1.0, places=2)
        self.assertAlmostEqual(y.value(), top - 1.0, places=2)
        QTest.keyClick(y, Qt.Key_Down)
        QTest.keyClick(y, Qt.Key_Down)
        app.processEvents()
        self.assertAlmostEqual(self.bbox(self.win.shape_by_id(sh["id"]))[1], top + 1.0, places=2)
        # the X field is unchanged: Up still increases X
        x = self.win.spin_x
        left = self.bbox(self.win.shape_by_id(sh["id"]))[0]
        x.setFocus()
        QTest.keyClick(x, Qt.Key_Up)
        app.processEvents()
        self.assertAlmostEqual(self.bbox(self.win.shape_by_id(sh["id"]))[0], left + 1.0, places=2)
        # buttons stay usable at the limits, mirrored: at the minimum only Up is blocked
        y.setValue(y.minimum())
        from PySide6.QtWidgets import QAbstractSpinBox
        flags = y.stepEnabled()
        self.assertFalse(flags & QAbstractSpinBox.StepUpEnabled)
        self.assertTrue(flags & QAbstractSpinBox.StepDownEnabled)

    def test_layers_icons_move_to_top_and_bottom(self):
        a = self.make_rect(10, 10, 40, 40)
        b = self.make_rect(50, 10, 80, 40)
        c = self.make_rect(90, 10, 120, 40)
        self.assertEqual(list(self.win.layer_buttons),
                         ["Top", "Up", "Down", "Bottom", "Rename", "Lock", "Delete"])
        for name, btn in self.win.layer_buttons.items():
            self.assertEqual(btn.text(), "", name)          # icons, not text
            self.assertFalse(btn.icon().isNull(), name)
            self.assertTrue(btn.toolTip(), name)
        self.win.set_selection([c["id"]])
        self.win.layer_buttons["Bottom"].click()
        app.processEvents()
        self.assertEqual([s["id"] for s in self.win.doc["shapes"]], [c["id"], a["id"], b["id"]])
        # the layers list shows front-most at the top, so it is now last
        last = self.win.layers.item(self.win.layers.count() - 1)
        self.assertEqual(last.data(Qt.UserRole), c["id"])
        self.assertEqual(self.win.selection, [c["id"]])
        self.assertIn("bottom", self.win.hint_label.text())
        n = len(self.win.undo_stack)
        self.win.layer_buttons["Bottom"].click()  # already there: no change, no undo step
        self.assertEqual(len(self.win.undo_stack), n)
        self.assertIn("Already", self.win.hint_label.text())
        # several layers keep their order among themselves
        self.win.set_selection([a["id"], b["id"]])
        self.win.layer_buttons["Bottom"].click()
        self.assertEqual([s["id"] for s in self.win.doc["shapes"]], [a["id"], b["id"], c["id"]])
        self.win.undo()
        self.assertEqual([s["id"] for s in self.win.doc["shapes"]], [c["id"], a["id"], b["id"]])
        # Top brings layers to the front
        self.win.set_selection([c["id"]])
        self.win.layer_buttons["Top"].click()
        self.assertEqual([s["id"] for s in self.win.doc["shapes"]], [a["id"], b["id"], c["id"]])
        self.assertEqual(self.win.layers.item(0).data(Qt.UserRole), c["id"])
        self.assertIn("top", self.win.hint_label.text())
        n = len(self.win.undo_stack)
        self.win.layer_buttons["Top"].click()
        self.assertEqual(len(self.win.undo_stack), n)
        self.assertIn("Already", self.win.hint_label.text())
        # all seven icons fit inside the panel
        viewport = self.win.sidebar_scroll.viewport()
        self.win.sidebar_scroll.ensureWidgetVisible(self.win.layer_buttons["Delete"])
        app.processEvents()
        for name, btn in self.win.layer_buttons.items():
            right = btn.mapTo(viewport, btn.rect().topRight()).x()
            self.assertLessEqual(right, viewport.width(), name)
            self.assertGreaterEqual(btn.width(), btn.iconSize().width(), name)

    def test_open_and_import_every_exported_format(self):
        from plexisign import formats
        from plexisign.ui import main_window as mwmod
        for ext in (".plexisign", ".svg", ".dxf", ".pdf", ".ai", ".eps", ".png", ".webp"):
            self.assertIn("*" + ext, mwmod.OPEN_FILTERS)
        src = model.new_document(320, 210)
        src["shapes"] = [model.make_shape(subpaths=model.rect_subpaths(20, 30, 100, 50),
                                          fill="#ff0000", stroke=None, stroke_width=0.0),
                         model.make_shape(subpaths=model.ellipse_subpaths(200, 100, 40, 30),
                                          fill="#0000ff", stroke=None, stroke_width=0.0)]
        d = self._prefs_tmp.name
        paths = {}
        for ext, writer in ((".pdf", formats.export_pdf), (".ai", formats.export_ai),
                            (".eps", formats.export_eps)):
            paths[ext] = os.path.join(d, "art" + ext)
            writer(src, paths[ext])
        paths[".dxf"] = os.path.join(d, "art.dxf")
        with open(paths[".dxf"], "w") as fh:
            fh.write(formats.export_dxf(src))
        paths[".svg"] = os.path.join(d, "art.svg")
        with open(paths[".svg"], "w") as fh:
            fh.write(formats.export_svg(src))
        paths[".plexisign"] = os.path.join(d, "art.plexisign")
        formats.save_project(src, paths[".plexisign"])
        # Open: a new untitled document with the file's page size
        for ext in (".pdf", ".ai", ".eps"):
            self.win.dirty = False
            self.assertTrue(self.win.open_path(paths[ext]), ext)
            self.assertIsNone(self.win.current_path)
            self.assertAlmostEqual(self.win.doc["page"]["w"], 320, delta=0.5)
            self.assertEqual(len(self.win.doc["shapes"]), 2, ext)
            self.assertBBoxAlmost(self.bbox(self.win.doc["shapes"][0]), (20, 30, 120, 80),
                                  delta=0.01)
            self.assertEqual(self.win.doc["shapes"][1]["fill"], "#0000ff")
            self.assertEqual(self.win.undo_stack, [])  # undo doesn't empty the new document
            self.assertTrue(self.win.dirty)
        self.win.dirty = False
        self.win.doc["page"]["h"] = 210.0
        self.assertTrue(self.win.open_path(paths[".dxf"]))
        boxes = sorted(tuple(round(v, 2) for v in self.bbox(s)) for s in self.win.doc["shapes"])
        self.assertEqual(boxes[0], (20.0, 30.0, 120.0, 80.0))
        # Import adds into the current design (undoable), from every format
        self.win.dirty = False
        self.win.new_document()
        for ext in (".pdf", ".ai", ".eps", ".dxf", ".svg", ".plexisign"):
            before = len(self.win.doc["shapes"])
            self.assertTrue(self.win.import_path(paths[ext]), ext)
            self.assertEqual(len(self.win.doc["shapes"]), before + 2, ext)
        ids = [s["id"] for s in self.win.doc["shapes"]]
        self.assertEqual(len(ids), len(set(ids)))  # imported projects get fresh ids
        n = len(self.win.doc["shapes"])
        self.win.undo()
        self.assertEqual(len(self.win.doc["shapes"]), n - 2)
        # images are placed on the page as bitmaps (both Open and Import)
        img = os.path.join(d, "logo.png")
        from PySide6.QtGui import QImage
        im = QImage(64, 64, QImage.Format_RGB32)
        im.fill(QColor("#ffffff"))
        im.save(img)
        before = len(self.win.doc["shapes"])
        self.assertTrue(self.win.import_path(img))
        placed = self.win.doc["shapes"][-1]
        self.assertEqual(len(self.win.doc["shapes"]), before + 1)
        self.assertEqual(placed["type"], "image")
        self.win.dirty = False
        self.assertTrue(self.win.open_path(img))
        self.assertEqual([s["type"] for s in self.win.doc["shapes"]], ["image"])
        # broken files report an error instead of crashing
        bad = os.path.join(d, "broken.pdf")
        with open(bad, "wb") as fh:
            fh.write(b"not really a pdf")
        with mock.patch.object(QMessageBox, "critical") as crit:
            self.assertFalse(self.win.import_path(bad))
            self.assertTrue(crit.called)

    def test_text_tools_dropdown_and_each_text_tool(self):
        from plexisign import textpath
        from plexisign.ui.main_window import TEXT_TOOLS
        btn = self.win.text_tool_btn
        self.assertEqual(list(self.win.text_actions), list(TEXT_TOOLS))
        self.assertEqual([a.text().split("\t")[0] for a in self.win.text_actions.values()],
                         ["Text", "Vertical Text", "Block Text", "Arc Text", "Path Text",
                          "Vertical Path Text"])
        for key, act in self.win.text_actions.items():
            act.trigger()
            app.processEvents()
            self.assertEqual(self.win.tool, key)
            self.assertTrue(btn.isChecked())
            self.assertIn(TOOL_LABELS[key], btn.toolTip())
        self.win.set_tool("select")
        self.assertFalse(btn.isChecked())
        QTest.keyClick(self.c, Qt.Key_T)
        self.assertEqual(self.win.tool, "text")
        QTest.keyClick(self.c, Qt.Key_T, Qt.ShiftModifier)
        self.assertEqual(self.win.tool, "pathtext")
        # Vertical Text
        self.win.set_tool("vtext")
        self.click(40, 40)
        v = self.win.doc["shapes"][-1]
        self.assertTrue(v["vertical"])
        self._set_text("ABC")
        vb = self.bbox(self.win.doc["shapes"][-1])
        self.assertGreater(vb[3] - vb[1], 2 * (vb[2] - vb[0]))
        # Block Text: a click gives a 100 mm block, a drag sets the width
        self.win.set_tool("blocktext")
        self.click(100, 200)
        self.assertAlmostEqual(self.win.doc["shapes"][-1]["block_width"], 100.0)
        self.win.set_tool("blocktext")
        self.drag(100, 300, 180, 320)
        self.assertAlmostEqual(self.win.doc["shapes"][-1]["block_width"], 80, delta=1.0)
        # Arc Text: placed with its top at the click; radius keeps the top fixed
        self.win.set_tool("arctext")
        self.assertTrue(self.win.pathtext_tool_box.isVisible())
        self.click(300, 100)
        arc_sh = self.win.doc["shapes"][-1]
        arc = arc_sh["path_text"]["arc"]
        self.assertAlmostEqual(arc["cy"] - arc["r"], 100, delta=0.6)
        self.assertIsNone(arc_sh["path_text"]["source_id"])
        self.assertTrue(self.win.pt_radius_spin.isVisible())
        self._set_text("ROUND")
        r0 = self.win.shape_by_id(arc_sh["id"])["path_text"]["arc"]["r"]
        top_before = arc["cy"] - arc["r"]
        self.win.pt_radius_spin.setValue(80.0)
        app.processEvents()
        arc = self.win.shape_by_id(arc_sh["id"])["path_text"]["arc"]
        self.assertAlmostEqual(arc["r"], 80.0)
        self.assertAlmostEqual(arc["cy"] - arc["r"], top_before, places=6)
        bb = self.bbox(self.win.shape_by_id(arc_sh["id"]))
        self.assertLess(bb[1], top_before)          # stands on top of the arc
        self.win.nudge_selection(10, 0)
        moved = self.win.shape_by_id(arc_sh["id"])["path_text"]["arc"]
        self.assertAlmostEqual(moved["cx"], arc["cx"] + 10)
        self.win.undo()  # nudge
        self.win.undo()  # radius
        self.assertAlmostEqual(self.win.shape_by_id(arc_sh["id"])["path_text"]["arc"]["r"], r0)
        # Vertical Path Text on a rectangle edge
        rect = self.make_rect(400, 100, 440, 300)
        self.win.set_tool("vpathtext")
        self.click(400, 200)
        vp = self.win.doc["shapes"][-1]
        self.assertTrue(vp["path_text"]["vertical"])
        self.assertEqual(vp["path_text"]["source_id"], rect["id"])
        self.assertTrue(self.win.pt_vertical_chk.isChecked())
        self.win.pt_vertical_chk.setChecked(False)
        app.processEvents()
        self.assertFalse(self.win.shape_by_id(vp["id"])["path_text"]["vertical"])
        self.assertFalse(textpath.kerning_supported(vp))

    def test_path_edit_dropdown_tools_and_point_commands(self):
        from plexisign import pathedit
        from plexisign.ui.main_window import PATH_EDIT_TOOLS, POINT_COMMANDS
        btn = self.win.path_edit_btn
        self.assertEqual(list(self.win.path_edit_actions), list(PATH_EDIT_TOOLS))
        self.assertEqual(self.win.path_edit_actions["node"].text().split("\t")[0],
                         "Select Point")
        self.assertEqual(set(self.win.point_command_actions), {c[0] for c in POINT_COMMANDS})
        for key, act in self.win.path_edit_actions.items():
            act.trigger()
            self.assertEqual(self.win.tool, key)
            self.assertTrue(btn.isChecked())
        QTest.keyClick(self.c, Qt.Key_A)
        self.assertEqual(self.win.tool, "node")
        # Add Point: click the middle of the top edge of a rectangle
        rect = self.make_rect(50, 50, 150, 100)
        self.win.set_selection([rect["id"]])
        self.win.set_tool("addpoint")
        self.click(100, 50)
        sh = self.win.shape_by_id(rect["id"])
        self.assertEqual(len(sh["subpaths"][0]["nodes"]), 5)
        new_pt = next(iter(self.win.sel_nodes))
        nd = sh["subpaths"][0]["nodes"][new_pt[2]]
        self.assertAlmostEqual(nd["x"], 100, delta=1.0)
        # Delete Point removes it again
        self.win.set_tool("delpoint")
        self.click(nd["x"], nd["y"])
        self.assertEqual(len(self.win.shape_by_id(rect["id"])["subpaths"][0]["nodes"]), 4)
        # Change Start Point: click the bottom-right corner
        self.win.set_tool("startpoint")
        corner = max(self.win.shape_by_id(rect["id"])["subpaths"][0]["nodes"],
                     key=lambda n: n["x"] + n["y"])
        self.click(corner["x"], corner["y"])
        first = self.win.shape_by_id(rect["id"])["subpaths"][0]["nodes"][0]
        self.assertEqual((first["x"], first["y"]), (corner["x"], corner["y"]))
        # Scissors on a segment cuts the closed rectangle open
        self.win.set_tool("scissors")
        self.click(100, 100)
        sub = self.win.shape_by_id(rect["id"])["subpaths"][0]
        self.assertFalse(sub["closed"])
        self.win.undo()
        self.assertTrue(self.win.shape_by_id(rect["id"])["subpaths"][0]["closed"])
        # commands from the NODES panel act on the selected points
        self.win.set_tool("node")
        self.win.set_selection([rect["id"]])
        sh = self.win.shape_by_id(rect["id"])
        self.win.sel_nodes = {(rect["id"], 0, i) for i in range(4)}
        self.win.refresh_node_buttons()
        self.assertTrue(self.win.node_box.isVisible())
        self.assertTrue(all(b.isEnabled() for b in self.win.point_buttons.values()))
        with mock.patch.object(QInputDialog, "getDouble", return_value=(5.0, True)):
            self.win.point_buttons["round"].click()
        self.assertEqual(len(self.win.shape_by_id(rect["id"])["subpaths"][0]["nodes"]), 8)
        self.win.undo()
        self.win.sel_nodes = {(rect["id"], 0, 0), (rect["id"], 0, 1)}
        self.win.refresh_node_buttons()
        self.win.point_buttons["to-curve"].click()
        nodes = self.win.shape_by_id(rect["id"])["subpaths"][0]["nodes"]
        self.assertTrue(pathedit._has_out(nodes[0]))
        self.win.sel_nodes = {(rect["id"], 0, 1)}
        self.win.refresh_node_buttons()
        self.win.point_buttons["symmetric"].click()
        self.assertEqual(pathedit.point_type(
            self.win.shape_by_id(rect["id"])["subpaths"][0]["nodes"][1]), "symmetric")
        # Join two end points of two open lines
        self.win.set_tool("line")
        self.drag(200, 200, 260, 200)
        l1 = self.win.doc["shapes"][-1]
        self.drag(260, 200, 260, 260)
        l2 = self.win.doc["shapes"][-1]
        self.win.set_tool("node")
        self.win.set_selection([l1["id"], l2["id"]])
        self.win.sel_nodes = {(l1["id"], 0, 1), (l2["id"], 0, 0)}
        self.win.refresh_node_buttons()
        self.win.point_buttons["join"].click()
        left = [self.win.shape_by_id(i) for i in (l1["id"], l2["id"])]
        left = [s for s in left if s is not None]
        self.assertEqual(len(left), 1)          # the two lines became one
        self.assertEqual(len(left[0]["subpaths"][0]["nodes"]), 3)
        # Remove Tiny Objects
        speck = self.make_rect(300, 300, 301, 301)
        with mock.patch.object(QInputDialog, "getDouble", return_value=(2.0, True)):
            self.win.set_selection([speck["id"]])
            self.win.point_buttons["remove-tiny"].click()
        self.assertIsNone(self.win.shape_by_id(speck["id"]))
        # commands needing points explain themselves when none are selected
        self.win.sel_nodes = set()
        self.win.node_break()
        self.assertIn("Select points first", self.win.hint_label.text())

    def test_right_panel_is_resizable_and_remembered(self):
        from plexisign import preferences
        sp = self.win.splitter
        side = self.win.sidebar_scroll
        self.assertIs(sp.widget(1), side)
        self.assertEqual(sp.sizes()[1], preferences.SIDEBAR_DEFAULT_WIDTH)
        canvas_w = self.c.width()
        # narrower panel -> wider canvas
        self.win.set_sidebar_width(260)
        app.processEvents()
        self.assertEqual(sp.sizes()[1], 260)
        self.assertGreater(self.c.width(), canvas_w + 60)
        # dragging the divider updates and saves the width
        sp.moveSplitter(sp.width() - 500, 1)
        app.processEvents()
        self.assertEqual(self.win.sidebar_width, sp.sizes()[1])
        self.assertGreater(self.win.sidebar_width, 260)
        self.win._sidebar_save_timer.timeout.emit()
        self.assertEqual(preferences.load_preferences()["sidebar_width"], self.win.sidebar_width)
        # limits: never wider than the maximum; 0 hides the panel completely
        self.win.set_sidebar_width(5000)
        self.assertEqual(sp.sizes()[1], preferences.SIDEBAR_MAX_WIDTH)
        self.win.set_sidebar_width(0)
        app.processEvents()
        self.assertEqual(sp.sizes()[1], 0)
        self.assertTrue(sp.isCollapsible(1))
        self.assertFalse(sp.isCollapsible(0))
        self.assertEqual(preferences.sidebar_width_from({"sidebar_width": 100}),
                         preferences.SIDEBAR_MIN_WIDTH)
        self.assertEqual(preferences.sidebar_width_from({"sidebar_width": "x"}),
                         preferences.SIDEBAR_DEFAULT_WIDTH)
        # a narrow panel scrolls sideways instead of clipping its contents
        self.assertEqual(side.horizontalScrollBarPolicy(), Qt.ScrollBarAsNeeded)
        self.win.set_sidebar_width(preferences.SIDEBAR_DEFAULT_WIDTH)
        # a new window starts with the remembered width
        self.win.set_sidebar_width(300)
        self.win._save_preferences()
        win2 = MainWindow()
        try:
            win2.resize(1440, 900)
            win2.show()
            app.processEvents()
            self.assertEqual(win2.splitter.sizes()[1], 300)
        finally:
            win2.dirty = False
            win2.close()
            win2.deleteLater()

    def test_point_selection_box_tab_and_more_point_commands(self):
        from plexisign import pathedit
        from plexisign.ui.dialogs import LengthAngleDialog
        rect = self.make_rect(50, 50, 150, 100)
        self.win.set_selection([rect["id"]])
        self.win.set_tool("node")
        # drag a box around the two top corners
        self.drag(40, 40, 160, 60)
        self.assertEqual({k[2] for k in self.win.sel_nodes}, {0, 1})
        # Tab / Shift+Tab step along the path
        self.win.sel_nodes = {(rect["id"], 0, 0)}
        QTest.keyClick(self.c, Qt.Key_Tab)
        self.assertEqual(self.win.sel_nodes, {(rect["id"], 0, 1)})
        QTest.keyClick(self.c, Qt.Key_Backtab)
        QTest.keyClick(self.c, Qt.Key_Backtab)
        self.assertEqual(self.win.sel_nodes, {(rect["id"], 0, 3)})
        self.assertIn("Point 4 of 4", self.win.hint_label.text())
        # slanted box: Ctrl+press starts one; its edge, then its width, define it
        self.win.sel_nodes = set()
        self.press(300, 300, Qt.ControlModifier)
        self.assertEqual(self.c.drag["kind"], "point-rubber")
        self.assertTrue(self.c.drag["incline"])
        self.release(300, 300)
        self.win.set_selection([rect["id"]])
        # a strip just below the bottom-left -> top-right diagonal of the rectangle
        start, edge = (46.9, 108.5), (156.9, 48.5)
        d = {"start": start, "edge": edge, "cur": (153.07, 41.48), "incline": True,
             "additive": False}
        self.assertEqual(len(self.c._point_rubber_polygon(d)), 4)
        self.c._finish_point_rubber(d)
        self.assertEqual({k[2] for k in self.win.sel_nodes}, {1, 3})  # (150,50) and (50,100)
        # a click in empty space clears everything
        self.click(400, 400)
        self.assertEqual(self.win.selection, [])
        # Convert to Arc, Apply Length and Angle, Align on a line
        self.win.set_selection([rect["id"]])
        self.win.sel_nodes = {(rect["id"], 0, 0), (rect["id"], 0, 1)}
        self.win.refresh_node_buttons()
        self.win.point_buttons["make-arc"].click()
        sh = self.win.shape_by_id(rect["id"])
        self.assertGreater(len(sh["subpaths"][0]["nodes"]), 4)
        self.assertAlmostEqual(self.bbox(sh)[1], 50 - 50, delta=1.0)   # 100 mm chord, r = 50
        self.win.undo()
        self.win.sel_nodes = {(rect["id"], 0, 0), (rect["id"], 0, 1)}
        self.win.refresh_node_buttons()

        def accept(dlg):
            self.assertAlmostEqual(dlg.length.value(), 100, delta=1.0)
            dlg.length.setValue(60)
            dlg.use_angle.setChecked(False)
            return QDialog.Accepted
        with mock.patch.object(LengthAngleDialog, "exec", accept):
            self.win.point_buttons["length-angle"].click()
        sub = self.win.shape_by_id(rect["id"])["subpaths"][0]
        self.assertAlmostEqual(pathedit.segment_length_angle(sub, 0)[0], 60, places=6)
        # Optimize by Curve / arcs need exactly two points on one path
        self.win.sel_nodes = {(rect["id"], 0, 0)}
        self.win.refresh_node_buttons()
        self.win.point_buttons["three-point-arc"].click()
        self.assertIn("Select two points", self.win.hint_label.text())
        self.win.sel_nodes = {(rect["id"], 0, 0), (rect["id"], 0, 2)}
        self.win.refresh_node_buttons()
        self.win.point_buttons["smooth-curve"].click()
        self.assertEqual(len(self.win.shape_by_id(rect["id"])["subpaths"][0]["nodes"]), 3)

    def test_make_arc_tool_and_tab_swaps_side(self):
        from plexisign.ui.main_window import PATH_EDIT_TOOLS
        self.assertIn("makearc", PATH_EDIT_TOOLS)
        rect = self.make_rect(50, 50, 150, 100)
        top0 = self.bbox(rect)[1]
        self.win.set_selection([rect["id"]])
        self.win.set_tool("makearc")
        # drag the top edge up by 12 mm: a shallow arc, not a half circle
        self.press(100, 50)
        self.move(100, 44)
        self.move(100, 38)
        self.assertIn("Make Arc: arc", self.win.hint_label.text())
        self.release(100, 38)
        bb = self.bbox(self.win.shape_by_id(rect["id"]))
        self.assertAlmostEqual(bb[1], 38, delta=1.0)
        self.assertGreater(bb[0], 49)                       # stays within the old width
        self.win.undo()
        self.assertAlmostEqual(self.bbox(self.win.shape_by_id(rect["id"]))[1], top0, places=6)
        # Shift snaps to a half circle; Esc cancels a drag
        self.press(100, 50)
        QTest.keyPress(self.c, Qt.Key_Shift)
        self.move(100, 40)
        QTest.keyRelease(self.c, Qt.Key_Shift)
        self.release(100, 40)
        self.assertAlmostEqual(self.bbox(self.win.shape_by_id(rect["id"]))[1], 0, delta=1.0)
        self.win.undo()
        self.press(100, 50)
        self.move(100, 30)
        QTest.keyClick(self.c, Qt.Key_Escape)
        self.release(100, 30)
        self.assertAlmostEqual(self.bbox(self.win.shape_by_id(rect["id"]))[1], top0, places=6)
        # Tab after a 3-point arc redoes it the other way round
        self.win.set_tool("node")
        self.win.set_selection([rect["id"]])
        self.win.sel_nodes = {(rect["id"], 0, 0), (rect["id"], 0, 2)}
        self.win.refresh_node_buttons()
        self.win.point_buttons["three-point-arc"].click()
        self.assertIn("press Tab", self.win.hint_label.text())
        short = self.win.shape_by_id(rect["id"])["subpaths"][0]
        short_nodes = len(short["nodes"])
        undo_len = len(self.win.undo_stack)
        QTest.keyClick(self.c, Qt.Key_Tab)
        longer = self.win.shape_by_id(rect["id"])["subpaths"][0]
        self.assertIn("longer way round", self.win.hint_label.text())
        self.assertEqual(len(self.win.undo_stack), undo_len)   # replaced, not stacked
        self.assertNotEqual([(nd["x"], nd["y"]) for nd in longer["nodes"]],
                            [(nd["x"], nd["y"]) for nd in short["nodes"]][:short_nodes])
        QTest.keyClick(self.c, Qt.Key_Tab)
        self.assertIn("shorter way round", self.win.hint_label.text())
        # Shift+click the command starts with the longer way
        self.win.undo()
        self.win.sel_nodes = {(rect["id"], 0, 0), (rect["id"], 0, 2)}
        self.win.refresh_node_buttons()
        with mock.patch.object(QApplication, "keyboardModifiers", return_value=Qt.ShiftModifier):
            self.win.point_buttons["smooth-curve"].click()
        self.assertIn("longer way round", self.win.hint_label.text())
        # after another edit, Tab goes back to stepping through points
        self.win.nudge_selection(1, 0)
        self.assertFalse(self.win.can_swap_span_side())

    def test_bitmap_objects_on_the_page(self):
        from PySide6.QtGui import QImage
        from plexisign import bitmaps, cutters, formats
        path = os.path.join(self._prefs_tmp.name, "logo.png")
        im = QImage(200, 100, QImage.Format_RGB32)
        im.fill(QColor("#ffffff"))
        p = QPainter(im)
        p.fillRect(20, 20, 60, 60, QColor("#000000"))
        p.end()
        im.setDotsPerMeterX(int(100 / 0.0254))   # 100 dpi -> 50.8 mm wide
        im.setDotsPerMeterY(int(100 / 0.0254))
        im.save(path)
        rect = self.make_rect(10, 10, 40, 40)
        sh = self.win.place_image(path)
        self.assertEqual(sh["type"], "image")
        self.assertEqual(sh["px"], [200, 100])
        bb = self.bbox(sh)
        self.assertAlmostEqual(bb[2] - bb[0], 50.8, delta=0.1)
        self.assertAlmostEqual(bb[3] - bb[1], 25.4, delta=0.1)
        self.assertIn(sh["image"], self.win.doc["images"])
        self.assertFalse(self.win.corner_box.isVisible())
        # drawn on the canvas, selectable by clicking it, never cut
        img = self.c.grab().toImage()
        centre = self.pt(bb[0] + 8, bb[1] + 8)
        self.assertEqual(img.pixelColor(centre).name(), "#000000")
        self.win.set_selection([])
        self.click((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)
        self.assertEqual(self.win.selection, [sh["id"]])
        tp = cutters.build_toolpath(self.win.doc["shapes"], self.win.doc["page"],
                                    self.win.doc["settings"])
        self.assertEqual(tp["stats"]["contours"], 1)     # just the rectangle
        self.assertNotIn("logo", formats.export_dxf(self.win.doc))
        self.assertEqual(formats.export_dxf(self.win.doc).count("POLYLINE"), 1)
        # move / scale work through the frame; undo snapshots skip the pixels
        self.win.nudge_selection(5, 0)
        self.assertAlmostEqual(self.bbox(self.win.shape_by_id(sh["id"]))[0], bb[0] + 5)
        pixels = self.win.doc["images"][sh["image"]]
        self.assertNotIn(pixels[:60], self.win.undo_stack[-1])  # the pixel data isn't copied
        self.win.undo()
        self.assertIn(sh["image"], self.win.doc["images"])
        # geometry tools leave bitmaps alone
        rect2 = self.make_rect(30, 30, 60, 60)
        self.win.set_selection([sh["id"], rect["id"], rect2["id"]])
        self.win._apply_boolean("weld")
        self.assertEqual(self.win.shape_by_id(sh["id"])["type"], "image")
        self.assertIsNone(self.win.shape_by_id(rect["id"]))     # the rectangles welded
        self.win.undo()
        # saved and reopened with the picture embedded; unused pictures pruned
        proj = os.path.join(self._prefs_tmp.name, "with-image.plexisign")
        self.win.doc.setdefault("images", {})["img_unused"] = "AAAA"
        formats.save_project(self.win.doc, proj)
        loaded = formats.load_project(proj)
        self.assertEqual(set(loaded["images"]), {sh["image"]})
        bitmaps._qimage_cache.clear()
        self.assertFalse(bitmaps.qimage(loaded, sh["image"]).isNull())
        # page <-> pixel mapping follows the frame
        s2 = self.win.shape_by_id(sh["id"])
        b2 = self.bbox(s2)
        px = bitmaps.page_to_pixel(s2, b2[0] + (b2[2] - b2[0]) / 2, b2[1])
        self.assertAlmostEqual(px[0], 100, delta=0.01)
        self.assertAlmostEqual(px[1], 0, delta=0.01)
        back = bitmaps.pixel_to_page_fn(s2)(200, 100)
        self.assertAlmostEqual(back[0], b2[2], places=6)
        self.assertAlmostEqual(back[1], b2[3], places=6)

    def test_double_click_shape_switches_to_node_tool(self):
        sh = self.make_rect(50, 50, 150, 100)
        self.win.set_selection([])
        self.win.set_tool("select")
        self.dclick(100, 75)
        app.processEvents()
        self.assertEqual(self.win.tool, "node")
        self.assertEqual(self.win.selection, [sh["id"]])

    def test_node_editing_add_move_smooth_delete(self):
        sh = self.make_rect(50, 50, 150, 100)
        sid = sh["id"]
        self.win.set_tool("node")
        # double click top edge midpoint inserts a node
        self.dclick(100, 50)
        sh = self.win.shape_by_id(sid)
        self.assertEqual(len(sh["subpaths"][0]["nodes"]), 5)
        self.assertEqual(len(self.win.sel_nodes), 1)
        # drag the new node upward
        self.drag(100, 50, 100, 25)
        sh = self.win.shape_by_id(sid)
        ys = [n["y"] for n in sh["subpaths"][0]["nodes"]]
        self.assertAlmostEqual(min(ys), 25, delta=1.0)
        # smooth it -> handles become real
        self.win.smooth_nodes()
        sh = self.win.shape_by_id(sid)
        new_ni = next(i for i, n in enumerate(sh["subpaths"][0]["nodes"]) if n["y"] < 30)
        nd = sh["subpaths"][0]["nodes"][new_ni]
        self.assertTrue(nd["s"])
        self.assertTrue(abs(nd["ox"] - nd["x"]) > 1e-6)
        # drag out handle; in handle mirrors
        self.drag(nd["ox"], nd["oy"], nd["x"] + 25, nd["y"] - 15)
        sh = self.win.shape_by_id(sid)
        nd = sh["subpaths"][0]["nodes"][new_ni]
        self.assertAlmostEqual(nd["ox"], nd["x"] + 25, delta=1.2)
        self.assertAlmostEqual(nd["ix"], nd["x"] - 25, delta=1.2)
        self.assertAlmostEqual(nd["iy"], nd["y"] + 15, delta=1.2)
        # corner and delete
        self.win.corner_nodes()
        self.assertFalse(self.win.shape_by_id(sid)["subpaths"][0]["nodes"][new_ni]["s"])
        self.win.delete_selected_nodes()
        sh = self.win.shape_by_id(sid)
        self.assertEqual(len(sh["subpaths"][0]["nodes"]), 4)
        self.assertEqual(self.win.sel_nodes, set())

    def test_node_drag_moves_anchor_and_handles(self):
        self.win.set_tool("ellipse")
        self.drag(100, 100, 200, 160)
        ell = self.win.doc["shapes"][0]
        self.win.set_tool("node")
        self.click(150, 100)  # top anchor
        self.assertEqual(len(self.win.sel_nodes), 1)
        self.drag(150, 100, 150, 80)
        nd = self.win.doc["shapes"][0]["subpaths"][0]["nodes"][0]
        self.assertAlmostEqual(nd["y"], 80, delta=1.0)
        self.assertAlmostEqual(nd["oy"], 80, delta=1.0)  # handle moved with anchor

    def test_pen_tool_closed_and_open(self):
        self.win.set_tool("pen")
        self.click(50, 50)
        self.click(150, 50)
        self.click(100, 120)
        self.click(50, 50)  # close
        shapes = self.win.doc["shapes"]
        self.assertEqual(len(shapes), 1)
        sub = shapes[0]["subpaths"][0]
        self.assertTrue(sub["closed"])
        self.assertEqual(len(sub["nodes"]), 3)
        self.assertIsNone(self.c.pen)
        # open path finished with Enter
        self.win.set_tool("pen")
        self.click(200, 200)
        self.click(260, 200)
        self.drag(300, 240, 320, 260)  # smooth node
        QTest.keyClick(self.c, Qt.Key_Return)
        app.processEvents()
        self.assertEqual(len(self.win.doc["shapes"]), 2)
        sub2 = self.win.doc["shapes"][1]["subpaths"][0]
        self.assertFalse(sub2["closed"])
        self.assertEqual(len(sub2["nodes"]), 3)
        self.assertIsNone(self.c.pen)

    def test_pen_tool_shows_and_drags_curve_handles(self):
        self.win.set_tool("pen")
        self.assertEqual(TOOL_LABELS["pen"], "Pen")
        self.assertNotIn("Bezier", self.win.tool_buttons["pen"].toolTip())
        self.click(50, 50)
        self.click(150, 50)
        self.drag(200, 120, 230, 90)  # smooth node with tangent handles
        sh = self.win.doc["shapes"][0]
        nd = sh["subpaths"][0]["nodes"][-1]
        self.assertTrue(nd["s"])
        self.assertAlmostEqual(nd["ox"], 230, delta=0.8)
        self.assertAlmostEqual(nd["oy"], 90, delta=0.8)
        self.assertAlmostEqual(nd["ix"], 2 * nd["x"] - nd["ox"], delta=1e-6)
        self.assertAlmostEqual(nd["iy"], 2 * nd["y"] - nd["oy"], delta=1e-6)
        self.assertLess(nd["ix"], nd["x"])
        self.assertGreater(nd["iy"], nd["y"])
        # The point handle is shown while drawing.
        self.assertIsNotNone(self.c._pen_handle_at(QPointF(nd["ox"], nd["oy"])))
        self.assertEqual(len(self.c._pen_edit_shapes()), 1)
        app.processEvents()
        im = self.c.grab().toImage()
        sp = self.c.world_to_screen(nd["ox"], nd["oy"])
        nearby = [im.pixelColor(int(sp.x()) + dx, int(sp.y()) + dy)
                  for dx in range(-5, 6) for dy in range(-5, 6)]
        self.assertTrue(any(c.blue() - c.red() > 80 and c.blue() > 150
                            for c in nearby),
                        "curve handle should be painted")
        # Dragging the handle reshapes the curve without adding a node.
        self.drag(nd["ox"], nd["oy"], 250, 70)
        sh = self.win.doc["shapes"][0]
        self.assertEqual(len(sh["subpaths"][0]["nodes"]), 3)
        nd = sh["subpaths"][0]["nodes"][-1]
        self.assertAlmostEqual(nd["ox"], 250, delta=1.0)
        self.assertAlmostEqual(nd["oy"], 70, delta=1.0)
        self.assertAlmostEqual(nd["ix"], 2 * nd["x"] - nd["ox"], delta=1e-6)
        self.assertAlmostEqual(nd["iy"], 2 * nd["y"] - nd["oy"], delta=1e-6)
        self.assertLess(nd["ix"], nd["x"])
        self.assertGreater(nd["iy"], nd["y"])
        # Handle edits are undoable.
        self.win.undo()
        app.processEvents()
        nd = self.win.doc["shapes"][0]["subpaths"][0]["nodes"][-1]
        self.assertAlmostEqual(nd["ox"], 230, delta=0.8)
        # Finish the path; handles remain shown and draggable with the Pen
        # tool while the path stays selected.
        QTest.keyClick(self.c, Qt.Key_Return)
        app.processEvents()
        self.assertIsNone(self.c.pen)
        self.assertEqual(self.win.tool, "pen")
        sh = self.win.doc["shapes"][0]
        self.win.set_selection([sh["id"]])
        app.processEvents()
        self.assertIsNotNone(self.c._pen_handle_at(QPointF(230, 90)))
        self.drag(230, 90, 240, 80)
        nd = self.win.doc["shapes"][0]["subpaths"][0]["nodes"][-1]
        self.assertAlmostEqual(nd["ox"], 240, delta=1.0)
        self.assertAlmostEqual(nd["oy"], 80, delta=1.0)

    def test_arrange_handle_mode_icons_default_and_independent(self):
        self.assertEqual(self.win.handle_mode, "default")
        self.assertTrue(self.win.handle_default_btn.isCheckable())
        self.assertTrue(self.win.handle_independent_btn.isCheckable())
        self.assertTrue(self.win.handle_default_btn.isChecked())
        self.assertFalse(self.win.handle_independent_btn.isChecked())
        self.assertFalse(self.win.handle_default_btn.icon().isNull())
        self.assertFalse(self.win.handle_independent_btn.icon().isNull())
        self.assertIs(self.win.handle_default_btn.parentWidget(),
                      self.win.handle_independent_btn.parentWidget())
        # Make an ellipse with smooth nodes and select its top node.
        self.win.set_tool("ellipse")
        self.drag(100, 100, 200, 160)
        sh = self.win.doc["shapes"][0]
        self.win.set_tool("node")
        self.click(150, 100)
        self.assertEqual(len(self.win.sel_nodes), 1)
        nd = sh["subpaths"][0]["nodes"][0]
        self.assertTrue(nd["s"])
        # Default handle type mirrors the opposite handle while dragging.
        old_in = (nd["ix"], nd["iy"])
        self.drag(nd["ox"], nd["oy"], nd["ox"] + 12, nd["oy"] + 8)
        nd = sh["subpaths"][0]["nodes"][0]
        self.assertAlmostEqual(nd["ix"], 2 * nd["x"] - nd["ox"], delta=1e-6)
        self.assertAlmostEqual(nd["iy"], 2 * nd["y"] - nd["oy"], delta=1e-6)
        self.assertNotAlmostEqual(nd["ix"], old_in[0], delta=1.0)
        # Clicking the independent icon breaks the handles on the node.
        self.win.handle_independent_btn.click()
        app.processEvents()
        self.assertEqual(self.win.handle_mode, "independent")
        self.assertTrue(self.win.handle_independent_btn.isChecked())
        self.assertFalse(self.win.handle_default_btn.isChecked())
        nd = sh["subpaths"][0]["nodes"][0]
        self.assertFalse(nd["s"])
        old_in = (nd["ix"], nd["iy"])
        old_ox = (nd["ox"], nd["oy"])
        self.drag(nd["ox"], nd["oy"], nd["ox"] + 15, nd["oy"] - 10)
        nd = sh["subpaths"][0]["nodes"][0]
        self.assertGreater(abs(nd["ox"] - old_ox[0]) + abs(nd["oy"] - old_ox[1]), 5)
        self.assertAlmostEqual(nd["ix"], old_in[0], delta=1e-6)
        self.assertAlmostEqual(nd["iy"], old_in[1], delta=1e-6)
        # Clicking the default icon restores mirrored handles.
        self.win.handle_default_btn.click()
        app.processEvents()
        self.assertEqual(self.win.handle_mode, "default")
        self.assertTrue(self.win.handle_default_btn.isChecked())
        self.assertFalse(self.win.handle_independent_btn.isChecked())
        nd = sh["subpaths"][0]["nodes"][0]
        self.assertTrue(nd["s"])
        self.drag(nd["ox"], nd["oy"], nd["ox"] + 10, nd["oy"] + 12)
        nd = sh["subpaths"][0]["nodes"][0]
        self.assertAlmostEqual(nd["ix"], 2 * nd["x"] - nd["ox"], delta=1e-6)
        self.assertAlmostEqual(nd["iy"], 2 * nd["y"] - nd["oy"], delta=1e-6)
        # The independent mode also works without a pre-selected node.
        self.win.sel_nodes = set()
        self.win.handle_independent_btn.click()
        app.processEvents()
        self.assertEqual(self.win.handle_mode, "independent")
        self.click(150, 100)
        nd = sh["subpaths"][0]["nodes"][0]
        old_in = (nd["ix"], nd["iy"])
        self.drag(nd["ox"], nd["oy"], nd["ox"] + 9, nd["oy"] + 5)
        nd = sh["subpaths"][0]["nodes"][0]
        self.assertAlmostEqual(nd["ix"], old_in[0], delta=1e-6)
        self.assertAlmostEqual(nd["iy"], old_in[1], delta=1e-6)

    def test_pen_single_click_escape_removes_shape(self):
        self.win.set_tool("pen")
        self.click(50, 50)
        self.assertEqual(len(self.win.doc["shapes"]), 1)
        QTest.keyClick(self.c, Qt.Key_Escape)
        app.processEvents()
        self.assertEqual(len(self.win.doc["shapes"]), 0)
        self.assertEqual(len(self.win.undo_stack), 0)

    def test_weld_subtract_intersect(self):
        a = self.make_rect(50, 50, 150, 100)
        b = self.make_rect(100, 50, 200, 100)
        self.win.set_selection([a["id"], b["id"]])
        self.win._apply_boolean("weld")
        shapes = self.win.doc["shapes"]
        self.assertEqual(len(shapes), 1)
        self.assertBBoxAlmost(self.bbox(shapes[0]), (50, 50, 200, 100), delta=1.2)
        self.win.undo()
        self.assertEqual(len(self.win.doc["shapes"]), 2)
        # subtract: topmost (B) minus A leaves 150..200
        self.win.set_selection([s["id"] for s in self.win.doc["shapes"]])
        self.win._apply_boolean("subtract")
        shapes = self.win.doc["shapes"]
        self.assertEqual(len(shapes), 1)
        self.assertBBoxAlmost(self.bbox(shapes[0]), (150, 50, 200, 100), delta=1.2)
        self.win.undo()
        # intersect leaves 100..150
        self.win.set_selection([s["id"] for s in self.win.doc["shapes"]])
        self.win._apply_boolean("intersect")
        shapes = self.win.doc["shapes"]
        self.assertEqual(len(shapes), 1)
        self.assertBBoxAlmost(self.bbox(shapes[0]), (100, 50, 150, 100), delta=1.2)

    def test_outline_dialog_applies_offset(self):
        sh = self.make_rect(100, 100, 200, 150)

        class FakeDlg:
            def __init__(self, *a, **k):
                pass

            def exec(self):
                return QDialog.Accepted

            def values(self):
                return (5.0, "miter")

        with mock.patch("plexisign.ui.main_window.OffsetDialog", FakeDlg):
            self.win.outline_selection()
        bb = self.bbox(self.win.doc["shapes"][0])
        self.assertBBoxAlmost(bb, (95, 95, 205, 155), delta=1.2)

    def test_break_apart_close_reverse_flip_align(self):
        # a ring compound: topmost outer rectangle minus the inner one -> 2 contours
        b = self.make_rect(80, 80, 170, 120)   # inner (below)
        a = self.make_rect(50, 50, 200, 150)   # outer (topmost)
        self.win.set_selection([a["id"], b["id"]])
        self.win._apply_boolean("subtract")
        self.assertEqual(len(self.win.doc["shapes"][0]["subpaths"]), 2)
        self.win.break_apart()
        self.assertEqual(len(self.win.doc["shapes"]), 2)
        # reverse changes direction
        self.win.set_selection([self.win.doc["shapes"][0]["id"]])
        before = [dict(n) for n in self.win.doc["shapes"][0]["subpaths"][0]["nodes"]]
        self.win.reverse_selection()
        after = self.win.doc["shapes"][0]["subpaths"][0]["nodes"]
        self.assertEqual((before[0]["x"], before[0]["y"]), (after[-1]["x"], after[-1]["y"]))
        # close/open toggle
        self.win.set_tool("line")
        self.drag(300, 300, 350, 320)
        line = self.win.doc["shapes"][-1]
        self.win.set_selection([line["id"]])
        self.win.toggle_closed()
        self.assertTrue(self.win.shape_by_id(line["id"])["subpaths"][0]["closed"])
        self.win.toggle_closed()
        self.assertFalse(self.win.shape_by_id(line["id"])["subpaths"][0]["closed"])
        # flip horizontal around bbox
        self.win.set_selection([line["id"]])
        bb0 = self.bbox(self.win.shape_by_id(line["id"]))
        self.win.flip_h()
        bb1 = self.bbox(self.win.shape_by_id(line["id"]))
        self.assertAlmostEqual(bb0[0], bb1[0], delta=0.4)
        self.assertAlmostEqual(bb0[2], bb1[2], delta=0.4)
        # align two rectangles
        r1 = self.make_rect(50, 300, 100, 340)
        self.win.set_selection([])
        r2 = self.make_rect(120, 380, 180, 420)
        self.win.set_selection([r1["id"], r2["id"]])
        self.win.align_selection("left")
        self.assertAlmostEqual(self.bbox(self.win.shape_by_id(r1["id"]))[0],
                               self.bbox(self.win.shape_by_id(r2["id"]))[0], delta=0.5)
        self.win.align_selection("top")
        self.assertAlmostEqual(self.bbox(self.win.shape_by_id(r1["id"]))[1],
                               self.bbox(self.win.shape_by_id(r2["id"]))[1], delta=0.5)

    def test_duplicate_select_all_nudge_delete_layers(self):
        a = self.make_rect(50, 50, 100, 100)
        self.win.duplicate_selection()
        self.assertEqual(len(self.win.doc["shapes"]), 2)
        dup = self.win.doc["shapes"][1]
        self.assertBBoxAlmost(self.bbox(dup), (55, 55, 105, 105))
        self.win.select_all()
        self.assertEqual(len(self.win.selection), 2)
        x_before = self.bbox(self.win.doc["shapes"][0])[0]
        self.win.nudge_selection(2.0, 0.0)
        self.assertAlmostEqual(self.bbox(self.win.doc["shapes"][0])[0], x_before + 2.0, delta=0.01)
        # layers list mirrors doc (topmost first)
        self.assertEqual(self.win.layers.count(), 2)
        first_item_id = self.win.layers.item(0).data(Qt.UserRole)
        self.assertEqual(first_item_id, dup["id"])
        # move layer down
        self.win.set_selection([dup["id"]])
        self.win._move_layer(-1)
        self.assertEqual(self.win.doc["shapes"][0]["id"], dup["id"])
        # hide second layer via item check box
        item = self.win.layers.item(0)
        item.setCheckState(Qt.Unchecked)
        app.processEvents()
        self.assertFalse(self.win.doc["shapes"][1]["visible"])
        # lock & delete protection
        self.win.set_selection([a["id"]])
        self.win.toggle_lock_layers()
        self.assertTrue(self.win.shape_by_id(a["id"])["locked"])
        self.win.delete_selected()
        self.assertEqual(len(self.win.doc["shapes"]), 2)
        self.win.toggle_lock_layers()
        self.win.delete_selected()
        self.assertEqual(len(self.win.doc["shapes"]), 1)

    def test_property_panel_edits(self):
        sh = self.make_rect(50, 50, 150, 100)
        self.win.set_tool("select")
        self.win.set_selection([sh["id"]])
        # move via X field
        self.win.spin_x.setValue(80.0)
        app.processEvents()
        self.assertAlmostEqual(self.bbox(self.win.doc["shapes"][0])[0], 80, delta=0.2)
        # resize via W field keeps the original aspect ratio by default
        bb0 = self.bbox(self.win.doc["shapes"][0])
        ratio0 = (bb0[2] - bb0[0]) / (bb0[3] - bb0[1])
        self.win.spin_w.setValue(200.0)
        app.processEvents()
        bb = self.bbox(self.win.doc["shapes"][0])
        self.assertAlmostEqual(bb[2] - bb[0], 200, delta=0.5)
        self.assertAlmostEqual(bb[3] - bb[1], 200 / ratio0, delta=0.5)
        # resizing H also scales W while Proportional is checked
        self.win.spin_h.setValue(40.0)
        app.processEvents()
        bb = self.bbox(self.win.doc["shapes"][0])
        self.assertAlmostEqual(bb[2] - bb[0], 40 * ratio0, delta=0.5)
        self.assertAlmostEqual(bb[3] - bb[1], 40, delta=0.5)
        # unchecking allows the W and H fields to resize independently
        self.win.proportional_chk.setChecked(False)
        self.win.spin_w.setValue(200.0)
        self.win.spin_h.setValue(80.0)
        app.processEvents()
        bb = self.bbox(self.win.doc["shapes"][0])
        self.assertAlmostEqual(bb[2] - bb[0], 200, delta=0.5)
        self.assertAlmostEqual(bb[3] - bb[1], 80, delta=0.5)
        # fill off/on
        self.win.fill_chk.setChecked(False)
        app.processEvents()
        self.assertIsNone(self.win.doc["shapes"][0]["fill"])
        self.win.fill_chk.setChecked(True)
        app.processEvents()
        self.assertEqual(self.win.doc["shapes"][0]["fill"], model.DEFAULT_FILL)
        # stroke width
        self.win.stroke_w.setValue(1.5)
        app.processEvents()
        self.assertAlmostEqual(self.win.doc["shapes"][0]["stroke_width"], 1.5)

    def test_preview_and_gcode_profile(self):
        self.make_rect(50, 50, 150, 100)
        self.win.preview_btn.setChecked(True)
        app.processEvents()
        self.assertTrue(self.win.preview_on)
        self.assertIsNotNone(self.win.toolpath)
        self.assertEqual(self.win.toolpath["stats"]["contours"], 1)
        self.assertIn("contours", self.win.preview_stats.text())
        # switching to G-code updates ranges & output
        idx = self.win.profile_combo.findData("gcode")
        self.win.profile_combo.setCurrentIndex(idx)
        app.processEvents()
        self.assertEqual(self.win.doc["settings"]["profile"], "gcode")
        self.assertEqual(self.win.speed_spin.value(), 1200.0)
        tp, out = self.win._build_cutter_output()
        self.assertIn("G21", out)
        self.assertEqual(tp["stats"]["contours"], 1)
        # overcut setting triggers preview refresh
        self.win.overcut_spin.setValue(1.0)
        app.processEvents()
        self.assertEqual(self.win.doc["settings"]["overcut"], 1.0)
        _, out = self.win._build_cutter_output()
        self.assertIn("G1 Z-0.500", out)
        self.win.preview_btn.setChecked(False)
        app.processEvents()
        self.assertFalse(self.win.preview_on)
        self.assertIsNone(self.win.toolpath)

    def test_lynx_profile_defaults_are_applied_and_editable(self):
        idx = self.win.profile_combo.findData("lynx_s60")
        self.assertGreaterEqual(idx, 0)
        self.win.profile_combo.setCurrentIndex(idx)
        app.processEvents()
        settings = self.win.doc["settings"]
        self.assertEqual(settings["profile"], "lynx_s60")
        self.assertEqual(self.win.baud_combo.currentData(), 9600)
        self.assertEqual(self.win.data_bits_combo.currentData(), 8)
        self.assertEqual(self.win.parity_combo.currentData(), "none")
        self.assertEqual(self.win.stop_bits_combo.currentData(), 1)
        self.assertEqual(self.win.flow_combo.currentData(), "none")
        self.assertIn("HP-GL/HP-GL/2", self.win.profile_note.text())

        self.win.baud_combo.setCurrentIndex(self.win.baud_combo.findData(19200))
        self.win.data_bits_combo.setCurrentIndex(self.win.data_bits_combo.findData(7))
        self.win.parity_combo.setCurrentIndex(self.win.parity_combo.findData("even"))
        self.win.stop_bits_combo.setCurrentIndex(self.win.stop_bits_combo.findData(2))
        self.win.flow_combo.setCurrentIndex(self.win.flow_combo.findData("rtscts"))
        app.processEvents()
        self.assertEqual(settings["baud"], 19200)
        self.assertEqual(settings["data_bits"], 7)
        self.assertEqual(settings["parity"], "even")
        self.assertEqual(settings["stop_bits"], 2.0)
        self.assertEqual(settings["flow"], "rtscts")

    def test_invalid_serial_combo_index_is_ignored(self):
        previous = dict(self.win.doc["settings"])
        self.win._on_combo_setting("data_bits", self.win.data_bits_combo, -1, int)
        self.assertEqual(self.win.doc["settings"], previous)

    def test_import_svg_and_project_roundtrip(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="200mm" height="100mm" viewBox="0 0 200 100">'
               '<path id="star" d="M20 20 L60 20 L60 60 L20 60 Z" fill="#ff8800" stroke="#000000" stroke-width="1"/>'
               '<circle cx="120" cy="50" r="20" fill="none" stroke="#0000ff" stroke-width="0.5"/></svg>')
        with tempfile.TemporaryDirectory() as td:
            svg_path = os.path.join(td, "art.svg")
            with open(svg_path, "w") as fh:
                fh.write(svg)
            self.assertTrue(self.win.import_svg_path(svg_path))
            self.assertEqual(len(self.win.doc["shapes"]), 2)
            self.assertEqual(len(self.win.selection), 2)
            self.assertEqual(self.win.doc["shapes"][1]["stroke"], "#0000ff")
            # save project and reload into a second window
            proj = os.path.join(td, "job.plexisign")
            self.win.current_path = proj
            self.assertTrue(self.win.save_project())
            self.assertFalse(self.win.dirty)
            win2 = MainWindow()
            win2.show()
            app.processEvents()
            self.assertTrue(win2.open_path(proj))
            self.assertEqual(len(win2.doc["shapes"]), 2)
            self.assertIn("job.plexisign", win2.windowTitle())
            win2.dirty = False
            win2.close()
            win2.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            app.processEvents()

    def test_zoom_and_pan(self):
        z0 = self.win.zoom
        px0 = self.win.pan_x
        self.win.zoom_at(self.c.world_to_screen(100, 100), 1.25)
        self.assertAlmostEqual(self.win.zoom, z0 * 1.25, places=5)
        # world point under cursor unchanged
        w = self.c.screen_to_world(self.c.world_to_screen(100, 100))
        self.assertAlmostEqual(w.x(), 100, places=3)
        # space-drag pans
        QTest.keyPress(self.c, Qt.Key_Space)
        self.c.drag = {"kind": "pan", "start": self.c.world_to_screen(0, 0), "pan": (self.win.pan_x, self.win.pan_y)}
        target = self.c.world_to_screen(10, 10)
        QTest.mouseMove(self.c, QPoint(int(target.x()), int(target.y())))
        self.c.drag = None
        QTest.keyRelease(self.c, Qt.Key_Space)
        self.assertNotAlmostEqual(self.win.pan_x, px0)

    def test_tool_shortcuts_and_delete(self):
        sh = self.make_rect()
        QTest.keyClick(self.c, Qt.Key_V)
        self.assertEqual(self.win.tool, "select")
        QTest.keyClick(self.c, Qt.Key_P)
        self.assertEqual(self.win.tool, "pen")
        QTest.keyClick(self.c, Qt.Key_Escape)
        self.win.set_tool("select")
        self.win.set_selection([sh["id"]])
        self.c.setFocus()
        QTest.keyClick(self.c, Qt.Key_Delete)
        app.processEvents()
        self.assertEqual(len(self.win.doc["shapes"]), 0)

    def test_f_key_fits_only_from_canvas_and_typing_letter_in_editor_is_safe(self):
        self.win.zoom = 9.0
        self.c.setFocus()
        QTest.keyClick(self.c, Qt.Key_F)
        app.processEvents()
        self.assertLess(self.win.zoom, 9.0)
        # Typing 'f' inside the text editor must not trigger Fit or a tool change.
        self.win.set_tool("text")
        self.click(100, 100)
        z = self.win.zoom
        self.win.font_combo.setFocus()
        QTest.keyClick(self.win.text_edit, Qt.Key_F)
        QTest.keyClick(self.win.text_edit, Qt.Key_V)
        app.processEvents()
        self.assertEqual(self.win.zoom, z)
        self.assertEqual(self.win.tool, "text")  # typing didn't switch tools

    @staticmethod
    def _make_trace_png(path):
        img = QImage(240, 180, QImage.Format_RGB32)
        img.fill(QColor("#ffffff"))
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#000000"))
        p.drawEllipse(QRectF(20, 20, 100, 120))
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(50, 55, 40, 50))
        p.setBrush(QColor("#000000"))
        p.drawRect(QRectF(150, 40, 60, 90))
        p.end()
        img.save(path)

    def _placed_trace_png(self, colors=False):
        path = os.path.join(self._prefs_tmp.name, "logo.png")
        self._make_trace_png(path)
        if colors:  # recolour the rectangle red
            im = QImage(path)
            p = QPainter(im)
            p.fillRect(QRectF(150, 40, 60, 90), QColor("#dd0000"))
            p.end()
            im.save(path)
        sh = self.win.place_image(path, width_mm=120.0)
        return sh

    def test_import_image_places_bitmap_and_trace_tools(self):
        from plexisign.ui.main_window import TRACE_TOOLS
        with mock.patch.object(QFileDialog, "getOpenFileName",
                               return_value=(os.path.join(self._prefs_tmp.name, "logo.png"), "")):
            self._make_trace_png(os.path.join(self._prefs_tmp.name, "logo.png"))
            self.win.import_file()
        self.assertEqual(self.win.doc["shapes"][-1]["type"], "image")
        self.assertIn("Trace button", self.win.hint_label.text())
        from PySide6.QtWidgets import QAbstractButton
        buttons = [b.text() for b in self.win.findChildren(QAbstractButton)]
        self.assertNotIn("Trace Image", buttons)
        self.win.set_tool("autotrace")
        self.assertEqual(self.win.tool, "autotrace")
        self.assertTrue(self.win.trace_box.isVisible())
        self.assertIn("Ctrl+click", self.win.hint_label.text())
        self.assertEqual(list(self.win.trace_actions), list(TRACE_TOOLS))
        for key, act in self.win.trace_actions.items():
            act.trigger()
            self.assertEqual(self.win.tool, key)
            self.assertTrue(self.win.trace_tool_btn.isChecked())
        self.win.set_tool("colortrace")
        self.assertTrue(self.win.trace_color_box.isVisible())
        self.assertFalse(self.win.trace_center_box.isVisible())
        self.win.set_tool("picturecut")
        self.assertTrue(self.win.trace_pcut_box.isVisible())
        self.assertFalse(self.win.trace_basic_box.isVisible())

    def test_autotrace_click_box_and_ctrl_click(self):
        img = self._placed_trace_png()
        bb = self.bbox(img)
        mm = (bb[2] - bb[0]) / 240.0          # 0.5 mm per pixel
        def at(px, py):
            return bb[0] + px * mm, bb[1] + py * mm
        self.win.set_tool("autotrace")
        self.click(*at(180, 85))                # click the rectangle -> just that object
        traced = self.win.doc["shapes"][-1]
        self.assertEqual(traced["type"], "path")
        self.assertTrue(traced["name"].startswith("Autotrace: logo.png"))
        self.assertEqual(len(traced["subpaths"]), 1)
        tb = self.bbox(traced)
        self.assertBBoxAlmost(tb, (*at(150, 40), *at(210, 130)), delta=1.0)  # on the bitmap
        self.assertEqual(self.win.tool, "autotrace")                          # stays active
        self.win.undo()
        self.assertEqual(self.win.doc["shapes"][-1]["id"], img["id"])
        # Ctrl+click: everything (ring with its hole + rectangle)
        QTest.mouseClick(self.c, Qt.LeftButton, Qt.ControlModifier, self.pt(*at(5, 5)))
        app.processEvents()
        everything = self.win.doc["shapes"][-1]
        self.assertEqual(len(everything["subpaths"]), 3)
        self.win.undo()
        # drag a box around the ring only
        self.drag(*at(10, 10), *at(130, 150))
        ring = self.win.doc["shapes"][-1]
        self.assertEqual(len(ring["subpaths"]), 2)
        self.assertLess(self.bbox(ring)[2], at(140, 0)[0])
        # the trace colour setting is used
        self.win.undo()
        self.win.trace_color_btn.set_color("#00aa00")
        self.click(*at(180, 85))
        self.assertEqual(self.win.doc["shapes"][-1]["fill"], "#00aa00")
        # clicking off the bitmap explains what to do
        n = len(self.win.doc["shapes"])
        self.click(500, 500)
        self.assertEqual(len(self.win.doc["shapes"]), n)
        self.assertIn("Click on a bitmap", self.win.hint_label.text())

    def test_color_centerline_and_picture_cut_tools(self):
        img = self._placed_trace_png(colors=True)
        bb = self.bbox(img)
        mm = (bb[2] - bb[0]) / 240.0
        def at(px, py):
            return bb[0] + px * mm, bb[1] + py * mm
        # Color Trace: analyse, then Apply
        self.win.set_tool("colortrace")
        self.win.trace_colors_spin.setValue(3)
        QTest.mouseClick(self.c, Qt.LeftButton, Qt.ControlModifier, self.pt(*at(5, 5)))
        app.processEvents()
        lst = self.win.trace_color_list
        self.assertEqual(lst.count(), 3)
        self.assertTrue(self.win.trace_apply_btn.isEnabled())
        bg = [lst.item(r) for r in range(lst.count()) if "background" in lst.item(r).text()]
        self.assertEqual(len(bg), 1)
        self.assertEqual(bg[0].checkState(), Qt.Unchecked)
        self.win.trace_apply_btn.click()
        made = [s for s in self.win.doc["shapes"] if s["name"].startswith("Color Trace")]
        self.assertEqual(len(made), 2)              # black and red, grouped
        self.assertEqual(made[0]["group"], made[1]["group"])
        fills = sorted(s["fill"] for s in made)
        self.assertTrue(fills[0].startswith("#0") and fills[1].startswith("#d"))
        # merge red into black -> one colour
        self.win.undo()
        black = next(r for r in range(lst.count()) if lst.item(r).text().startswith("#0"))
        red = next(r for r in range(lst.count()) if lst.item(r).text().startswith("#d"))
        lst.item(red).setSelected(True)
        lst.setCurrentRow(black, QItemSelectionModel.Select)
        self.win.merge_trace_colors()
        self.assertIn("→", lst.item(red).text())
        self.win.trace_apply_btn.click()
        made = [s for s in self.win.doc["shapes"] if s["name"].startswith("Color Trace")]
        self.assertEqual(len(made), 1)
        self.win.unmerge_trace_colors()
        self.assertNotIn("→", lst.item(red).text())
        # live preview on the canvas and in the panel; unticked colours drop out of it
        self.assertIsNotNone(self.win.trace_overlay)
        self.assertEqual(self.win.trace_overlay[0], img["id"])
        self.assertFalse(self.win.trace_preview_lbl.pixmap().isNull())
        ov = self.win.trace_overlay[1]
        lst.item(red).setCheckState(Qt.Unchecked)
        self.assertNotEqual(self.win.trace_overlay[1], ov)
        lst.item(red).setCheckState(Qt.Checked)
        # recolour: red is cut as green
        with mock.patch.object(self.win, "_pick_color", return_value="#00ff00"):
            self.assertEqual(self.win.recolor_trace_color(lst.item(red).data(Qt.UserRole)),
                             "#00ff00")
        self.assertIn("cut as #00ff00", lst.item(red).text())
        self.win.trace_apply_btn.click()
        made = [s for s in self.win.doc["shapes"] if s["name"].startswith("Color Trace")]
        self.assertIn("#00ff00", [s["fill"] for s in made])
        self.win.trace_preview_chk.setChecked(False)
        self.assertIsNone(self.win.trace_overlay)
        self.win.trace_preview_chk.setChecked(True)
        # Centerline Trace: open strokes, no fill
        self.win.set_tool("centertrace")
        QTest.mouseClick(self.c, Qt.LeftButton, Qt.ControlModifier, self.pt(*at(5, 5)))
        app.processEvents()
        self.assertIsNone(self.win.trace_overlay)   # preview only while Color Trace is on
        cl = self.win.doc["shapes"][-1]
        self.assertIsNone(cl["fill"])
        self.assertTrue(cl["stroke"])
        # Picture Cut on a box: stripe groups with tabs
        self.win.set_tool("picturecut")
        self.win.trace_stripes.setValue(12)
        self.win.trace_group.setValue(6)
        self.drag(*at(0, 0), *at(240, 180))
        cuts = [s for s in self.win.doc["shapes"] if s["name"].startswith("Picture Cut")]
        self.assertEqual(len(cuts), 2)
        self.win.undo()
        self.win.trace_both_tabs.setChecked(True)
        self.drag(*at(0, 0), *at(240, 180))
        cuts = [s for s in self.win.doc["shapes"] if s["name"].startswith("Picture Cut")]
        self.assertEqual(len(cuts), 2)
        self.assertGreater(self.bbox(cuts[0])[2], bb[2])   # second tab past the right edge
        # traced shapes cut; the bitmap doesn't
        from plexisign import cutters
        tp = cutters.build_toolpath(self.win.doc["shapes"], self.win.doc["page"],
                                    self.win.doc["settings"])
        self.assertGreater(tp["stats"]["contours"], 2)

    def test_picture_cut_preview_patterns_and_apply(self):
        img = self._placed_trace_png(colors=True)
        bb = self.bbox(img)
        self.win.set_selection([])
        self.win.set_tool("picturecut")
        self.win.update_pcut_preview()
        ov = self.win.pcut_overlay
        self.assertIsNotNone(ov)                      # last placed bitmap is previewed
        self.assertEqual(ov[0], img["id"])
        n = len(self.win.doc["shapes"])
        self.assertEqual(n, 1)                        # preview adds nothing to the page
        # changing a setting re-queues the preview
        self.win.trace_stripes.setValue(10)
        self.assertTrue(self.win.pcut_timer.isActive())
        self.win.update_pcut_preview()
        self.assertIsNot(self.win.pcut_overlay[1], ov[1])
        # wave controls only for waves; tab controls hidden for dots
        self.win.trace_pattern.setCurrentIndex(self.win.trace_pattern.findData("waves"))
        self.assertTrue(self.win.pcut_wave_box.isVisible())
        self.win.trace_pattern.setCurrentIndex(self.win.trace_pattern.findData("dots"))
        self.assertFalse(self.win.pcut_wave_box.isVisible())
        self.assertFalse(self.win.pcut_tab_box.isVisible())
        made = self.win.apply_picture_cut()
        self.assertTrue(made)
        self.assertGreater(sum(len(s["subpaths"]) for s in made), 20)   # lots of dots
        self.win.undo()
        # angled straight lines, cut from the button
        self.win.trace_pattern.setCurrentIndex(self.win.trace_pattern.findData("lines"))
        self.win.trace_angle.setValue(30)
        self.win.pcut_apply_btn.click()
        cuts = [s for s in self.win.doc["shapes"] if s["name"].startswith("Picture Cut")]
        self.assertTrue(cuts)
        for c in cuts:
            cb = self.bbox(c)
            self.assertGreater(cb[0], bb[0] - 5)
            self.assertLess(cb[2], bb[2] + 5)
        # preview switches off with the checkbox and when leaving the tool
        self.win.pcut_preview_chk.setChecked(False)
        self.win.update_pcut_preview()
        self.assertIsNone(self.win.pcut_overlay)
        self.win.pcut_preview_chk.setChecked(True)
        self.win.update_pcut_preview()
        self.assertIsNotNone(self.win.pcut_overlay)
        self.win.set_tool("select")
        self.assertIsNone(self.win.pcut_overlay)
        self.c.grab()                                 # paints without error

    def test_trace_bad_image_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            bogus = os.path.join(td, "not_an_image.png")
            with open(bogus, "wb") as fh:
                fh.write(b"not a png")
            with mock.patch("plexisign.ui.main_window.QMessageBox.warning") as warn:
                self.assertFalse(self.win.import_path(bogus))
            warn.assert_called_once()
            self.assertEqual(self.win.doc["shapes"], [])
            self.assertEqual(self.win.tool, "select")

    def test_color_separation_checkbox_preview_and_output(self):
        a = self.make_rect(50, 50, 120, 100)
        a["fill"] = "#ef4444"
        b = self.make_rect(200, 50, 270, 100)
        b["fill"] = "#2563eb"
        c = self.make_rect(120, 200, 190, 250)
        c["fill"] = "#ef4444"
        self.win.set_selection([])
        self.win.doc_changed()
        self.win.preview_btn.setChecked(True)
        app.processEvents()
        self.assertEqual(self.win.toolpath["stats"]["passes"], 1)
        self.assertFalse(self.win.color_chk.isChecked())
        # switch colour separation on
        self.win.color_chk.setChecked(True)
        app.processEvents()
        self.assertTrue(self.win.doc["settings"]["by_color"])
        tp = self.win.toolpath
        self.assertEqual(tp["stats"]["passes"], 2)
        self.assertEqual([c["pass"] for c in tp["contours"]], [1, 1, 2])
        self.assertEqual([c["color"] for c in tp["contours"]], ["#ef4444", "#ef4444", "#2563eb"])
        self.assertIn("2 colour passes", self.win.preview_stats.text())
        self.assertIn("P2 #2563eb", self.win.preview_stats.text())
        _, hpgl = self.win._build_cutter_output()
        self.assertIn("SP2;", hpgl)
        idx = self.win.profile_combo.findData("gcode")
        self.win.profile_combo.setCurrentIndex(idx)
        app.processEvents()
        # colour separation survives the profile switch
        self.assertTrue(self.win.doc["settings"]["by_color"])
        _, gcode = self.win._build_cutter_output()
        self.assertIn("M0 ; change to colour #2563eb", gcode)
        # off again -> single pass
        self.win.color_chk.setChecked(False)
        app.processEvents()
        self.assertEqual(self.win.toolpath["stats"]["passes"], 1)
        self.assertNotIn("colour passes", self.win.preview_stats.text())
        self.win.preview_btn.setChecked(False)
        app.processEvents()

    def test_send_to_cutter_worker_over_pty(self):
        import pty
        import select
        import time
        self.make_rect(50, 50, 150, 100)
        master, slave = pty.openpty()
        name = os.ttyname(slave)
        _, expected = self.win._build_cutter_output()
        self.assertTrue(expected.startswith("IN;"))
        self.win.port_combo.setEditText(name)
        got = bytearray()
        try:
            with mock.patch("plexisign.ui.main_window.QMessageBox.information") as info, \
                 mock.patch("plexisign.ui.main_window.QMessageBox.warning") as warn:
                self.win.send_to_cutter()
                deadline = time.time() + 10.0
                while time.time() < deadline:
                    app.processEvents()
                    r, _, _ = select.select([master], [], [], 0.02)
                    if r:
                        got.extend(os.read(master, 65536))
                    if self.win.worker is None and len(got) >= len(expected):
                        break
                app.processEvents()
            self.assertIsNone(self.win.worker)
            self.assertEqual(bytes(got), expected.encode("ascii"))
            self.assertEqual(self.win.doc["settings"]["port"], name)
            self.assertTrue(self.win.dirty)
            info.assert_called_once()
            warn.assert_not_called()
            self.assertIn("Sent", self.win.hint_label.text())
            self.assertTrue(self.win.send_btn.isEnabled())
        finally:
            os.close(master)
            os.close(slave)


    def test_port_scan_filters_legacy_ports_and_surfaces_keyspan_adapter(self):
        from plexisign import serial_send
        legacy = [
            {"device": f"/dev/ttyS{i}", "description": "n/a",
             "hwid": "PNP0501", "is_usb": False}
            for i in range(32)
        ]
        keyspan = {"device": "/dev/ttyUSB0",
                   "description": "Keyspan USB Serial Adapter",
                   "hwid": "USB VID:PID=06cd:0118", "is_usb": True}
        with mock.patch.object(serial_send, "list_serial_ports",
                               return_value=[*legacy, keyspan]):
            self.win.refresh_ports()
        app.processEvents()
        self.assertFalse(self.win.show_all_ports_chk.isChecked())
        self.assertEqual(self.win.port_combo.count(), 1)
        self.assertEqual(self.win.port_combo.currentText(), "/dev/ttyUSB0")
        self.assertIn("Keyspan USB Serial Adapter", self.win.hint_label.text())
        self.assertIn("32 other port(s) hidden", self.win.hint_label.text())
        tip = self.win.port_combo.itemData(0, Qt.ToolTipRole)
        self.assertIn("Keyspan", tip)

        # A stale hidden legacy port saved from an older scan is replaced by
        # the visible USB adapter instead of remaining selected accidentally.
        self.win.port_combo.setEditText("/dev/ttyS31")
        with mock.patch.object(serial_send, "list_serial_ports",
                               return_value=[*legacy, keyspan]):
            self.win.refresh_ports()
        app.processEvents()
        self.assertEqual(self.win.port_combo.count(), 1)
        self.assertEqual(self.win.port_combo.currentText(), "/dev/ttyUSB0")

        with mock.patch.object(serial_send, "list_serial_ports",
                               return_value=[*legacy, keyspan]):
            self.win.show_all_ports_chk.setChecked(True)
        app.processEvents()
        self.assertEqual(self.win.port_combo.count(), 33)
        self.assertEqual(self.win.port_combo.currentText(), "/dev/ttyUSB0")
        self.assertIn("Found 33 USB / serial port(s)", self.win.hint_label.text())
        self.assertFalse(self.win.show_all_ports_chk.toolTip() == "")

        # A manually typed device path survives rescans and filtering.
        self.win.port_combo.setEditText("/dev/custom-adapter")
        with mock.patch.object(serial_send, "list_serial_ports",
                               return_value=[*legacy, keyspan]):
            self.win.show_all_ports_chk.setChecked(False)
        app.processEvents()
        self.assertEqual(self.win.port_combo.count(), 1)
        self.assertEqual(self.win.port_combo.currentText(), "/dev/custom-adapter")

        # With no USB adapters found, the message points to Show all ports.
        with mock.patch.object(serial_send, "list_serial_ports",
                               return_value=legacy):
            self.win.refresh_ports()
        app.processEvents()
        self.assertEqual(self.win.port_combo.count(), 0)
        self.assertIn("No USB serial adapters detected", self.win.hint_label.text())
        self.assertIn("Show all ports", self.win.hint_label.text())

    def test_cutter_preview_dialog_layout_transforms_and_position(self):
        from plexisign.ui.cutter_preview import CutterPreviewDialog
        self.make_rect(50, 50, 150, 100)
        shape = self.win.doc["shapes"][0]
        sb = self.bbox(shape)
        sw, sh = sb[2] - sb[0], sb[3] - sb[1]
        dlg = CutterPreviewDialog(self.win, self.win.doc)
        try:
            data = dlg.preview()
            self.assertEqual(data["media"], {"w": 600.0, "h": 600.0})
            self.assertAlmostEqual(data["job"]["w"], sw, delta=0.05)
            self.assertAlmostEqual(data["job"]["h"], sh, delta=0.05)
            self.assertAlmostEqual(data["job"]["x"], sb[0], delta=0.05)
            self.assertAlmostEqual(data["job"]["y"], sb[1], delta=0.05)
            self.assertTrue(data["fits"])

            dlg.rotate_cw_btn.click()
            app.processEvents()
            self.assertEqual(dlg.values()["job_rotate"], 90)
            self.assertAlmostEqual(dlg.preview()["job"]["w"], sh, delta=0.05)
            self.assertAlmostEqual(dlg.preview()["job"]["h"], sw, delta=0.05)
            self.assertIn("90", dlg.rotation_label.text())

            dlg.mirror_h_chk.setChecked(True)
            dlg.mirror_v_chk.setChecked(True)
            app.processEvents()
            self.assertTrue(dlg.values()["job_mirror_h"])
            self.assertTrue(dlg.values()["job_mirror_v"])

            dlg.scale_spin.setValue(50.0)
            app.processEvents()
            self.assertAlmostEqual(dlg.values()["job_scale"], 0.5, places=3)
            self.assertAlmostEqual(dlg.preview()["job"]["w"], sh * 0.5, delta=0.05)
            # Editing a job dimension scales proportionally.
            dlg.job_w_spin.setValue(50.0)
            app.processEvents()
            self.assertAlmostEqual(dlg.preview()["job"]["w"], 50.0, delta=0.05)
            self.assertAlmostEqual(dlg.values()["job_scale"],
                                   50.0 / sh, delta=0.01)

            dlg.job_x_spin.setValue(20.0)
            dlg.job_y_spin.setValue(30.0)
            app.processEvents()
            self.assertAlmostEqual(dlg.values()["job_x"], 20.0, places=2)
            self.assertAlmostEqual(dlg.values()["job_y"], 30.0, places=2)
            self.assertAlmostEqual(dlg.preview()["job"]["x"], 20.0, places=2)
            self.assertAlmostEqual(dlg.preview()["job"]["y"], 30.0, places=2)

            dlg.copies_spin.setValue(3)
            dlg.spacing_x_spin.setValue(5.0)
            app.processEvents()
            self.assertEqual(dlg.preview()["stats"]["contours"], 3)
            self.assertAlmostEqual(dlg.preview()["job"]["w"], 50.0, delta=0.05)
            self.assertGreater(dlg.preview()["job"]["all_bbox"][2], 100.0)

            dlg.fit_btn.click()
            app.processEvents()
            self.assertTrue(dlg.preview()["fits"])
            dlg.center_media_btn.click()
            app.processEvents()
            self.assertTrue(dlg.preview()["fits"])
            bb = dlg.preview()["job"]["all_bbox"]
            self.assertAlmostEqual((bb[0] + bb[2]) / 2.0, 300.0, delta=0.5)
            self.assertAlmostEqual((bb[1] + bb[3]) / 2.0, 300.0, delta=0.5)

            # Dragging in the preview updates the offset controls.
            dlg.preview_widget.jobMoved.emit(12.0, 34.0)
            app.processEvents()
            self.assertAlmostEqual(dlg.values()["job_x"], 12.0, places=2)
            self.assertAlmostEqual(dlg.values()["job_y"], 34.0, places=2)

            # Media presets and manual media edits update the preview substrate.
            idx = dlg.media_preset.findText("A4 portrait (210 × 297 mm)")
            self.assertGreaterEqual(idx, 0)
            dlg.media_preset.setCurrentIndex(idx)
            app.processEvents()
            self.assertAlmostEqual(dlg.values()["media_w"], 210.0, places=2)
            self.assertAlmostEqual(dlg.values()["media_h"], 297.0, places=2)
            dlg.media_w_spin.setValue(400.0)
            dlg.media_h_spin.setValue(350.0)
            app.processEvents()
            self.assertEqual(dlg.values()["media_w"], 400.0)
            self.assertEqual(dlg.values()["media_h"], 350.0)
            self.assertEqual(dlg.media_preset.currentIndex(), 0)
        finally:
            dlg.deleteLater()
            app.processEvents()

    def test_cutter_preview_track_margins_profile_controls_and_usable_area(self):
        from plexisign.ui.cutter_preview import CutterPreviewDialog
        self.make_rect(0, 50, 100, 100)
        idx = self.win.profile_combo.findData("lynx_s60")
        self.win.profile_combo.setCurrentIndex(idx)
        app.processEvents()
        self.assertEqual(cutters.side_margins(self.win.doc["settings"]),
                         (15.0, 15.0))
        dlg = CutterPreviewDialog(self.win, self.win.doc)
        try:
            dlg.resize(1120, 720)
            dlg.show()
            app.processEvents()
            values = dlg.values()
            self.assertAlmostEqual(values["media_margin_left"], 15.0, places=2)
            self.assertAlmostEqual(values["media_margin_right"], 15.0, places=2)
            data = dlg.preview()
            self.assertEqual(data["margins"], {"left": 15.0, "right": 15.0})
            self.assertEqual(data["usable"]["x"], 15.0)
            self.assertEqual(data["usable"]["w"], 570.0)
            self.assertTrue(data["in_margin"])
            self.assertFalse(data["outside_media"])
            self.assertFalse(data["fits"])
            self.assertIn("Track margins", dlg.info_label.text())
            self.assertIn("roller/track margin", dlg.info_label.text())
            left_rect, right_rect = dlg.preview_widget.margin_rects()
            self.assertGreater(left_rect.width(), 0.0)
            self.assertGreater(right_rect.width(), 0.0)
            self.assertAlmostEqual(left_rect.width(), right_rect.width(), places=2)
            self.assertLess(left_rect.right(), right_rect.left())

            # Margins are editable and reset to the cutter profile default.
            dlg.margin_left_spin.setValue(0.0)
            dlg.margin_right_spin.setValue(0.0)
            app.processEvents()
            self.assertEqual(dlg.values()["media_margin_left"], 0.0)
            self.assertEqual(dlg.values()["media_margin_right"], 0.0)
            self.assertTrue(dlg.preview()["fits"])
            dlg.reset_margins()
            app.processEvents()
            self.assertAlmostEqual(dlg.values()["media_margin_left"], 15.0, places=2)
            self.assertAlmostEqual(dlg.values()["media_margin_right"], 15.0, places=2)
            self.assertFalse(dlg.preview()["fits"])

            # Fit and centre use the usable area between asymmetric margins.
            dlg.margin_left_spin.setValue(60.0)
            dlg.margin_right_spin.setValue(20.0)
            dlg.media_w_spin.setValue(400.0)
            dlg.media_h_spin.setValue(300.0)
            app.processEvents()
            dlg.fit_btn.click()
            app.processEvents()
            bb = dlg.preview()["job"]["all_bbox"]
            self.assertTrue(dlg.preview()["fits"])
            self.assertGreaterEqual(bb[0], 60.0 - 1e-3)
            self.assertLessEqual(bb[2], 380.0 + 1e-3)
            dlg.center_media_btn.click()
            app.processEvents()
            bb = dlg.preview()["job"]["all_bbox"]
            self.assertAlmostEqual((bb[0] + bb[2]) / 2.0, 220.0, delta=0.1)
            self.assertAlmostEqual((bb[1] + bb[3]) / 2.0, 150.0, delta=0.1)
        finally:
            dlg.deleteLater()
            app.processEvents()

    def test_cutter_preview_margins_persist_and_follow_profile_switch(self):
        from plexisign.ui.cutter_preview import CutterPreviewDialog
        self.make_rect(50, 50, 150, 100)
        idx = self.win.profile_combo.findData("graphtec")
        self.win.profile_combo.setCurrentIndex(idx)
        app.processEvents()
        self.assertEqual(cutters.side_margins(self.win.doc["settings"]),
                         (15.0, 15.0))
        values = {
            "media_w": 600.0, "media_h": 600.0,
            "media_margin_left": 20.0, "media_margin_right": 10.0,
            "job_x": 20.0, "job_y": 30.0,
        }
        with mock.patch.object(CutterPreviewDialog, "exec", return_value=QDialog.Accepted), \
             mock.patch.object(CutterPreviewDialog, "values", return_value=values):
            self.assertTrue(self.win.open_cutter_preview())
        app.processEvents()
        self.assertEqual(self.win.doc["settings"]["media_margin_left"], 20.0)
        self.assertEqual(self.win.doc["settings"]["media_margin_right"], 10.0)

        # Custom margins survive a profile switch; inherited defaults follow it.
        self.win.profile_combo.setCurrentIndex(self.win.profile_combo.findData("summa"))
        app.processEvents()
        self.assertEqual(cutters.side_margins(self.win.doc["settings"]),
                         (20.0, 10.0))
        self.win.doc["settings"]["media_margin_left"] = None
        self.win.doc["settings"]["media_margin_right"] = None
        self.win.profile_combo.setCurrentIndex(self.win.profile_combo.findData("lynx_s60"))
        app.processEvents()
        self.assertEqual(cutters.side_margins(self.win.doc["settings"]),
                         (15.0, 15.0))

    def test_lynx_poll_size_between_rollers_adds_track_margins_to_preview(self):
        from plexisign.ui.cutter_preview import CutterPreviewDialog
        from plexisign import serial_send
        self.make_rect(50, 50, 150, 100)
        self.win.profile_combo.setCurrentIndex(
            self.win.profile_combo.findData("lynx_s60"))
        app.processEvents()
        self.win.doc["settings"]["media_margin_left"] = None
        self.win.doc["settings"]["media_margin_right"] = None
        dlg = CutterPreviewDialog(self.win, self.win.doc)
        try:
            dlg.resize(1120, 720)
            dlg.show()
            app.processEvents()
            self.assertAlmostEqual(dlg.values()["media_margin_left"], 15.0, places=2)
            self.assertAlmostEqual(dlg.values()["media_margin_right"], 15.0, places=2)
            # A 24 in (609.6 mm) roll has 579.6 mm between its pinch rollers;
            # the 15 mm margins on each side reconstruct the full substrate.
            with mock.patch.object(serial_send, "query_cutter_size",
                                   return_value=(579.6, 1524.0)) as query:
                self.assertTrue(dlg.poll_size(port="/dev/fake-cutter", silent=True))
            query.assert_called_once()
            values = dlg.values()
            self.assertAlmostEqual(values["media_w"], 609.6, places=2)
            self.assertAlmostEqual(values["media_h"], 1524.0, places=2)
            data = dlg.preview()
            self.assertEqual(data["margins"], {"left": 15.0, "right": 15.0})
            self.assertAlmostEqual(data["usable"]["w"], 579.6, places=2)
            self.assertAlmostEqual(data["media"]["w"], 609.6, places=2)
            self.assertIn("between rollers", dlg.poll_status.text())
            self.assertIn("substrate", dlg.poll_status.text().lower())

            # Custom asymmetrical margins are also added around the polled
            # usable width, in whichever unit system is active.
            dlg.margin_left_spin.setValue(10.0)
            dlg.margin_right_spin.setValue(25.0)
            app.processEvents()
            self.win.unit_combo.setCurrentIndex(self.win.unit_combo.findData("imperial"))
            app.processEvents()
            with mock.patch.object(serial_send, "query_cutter_size",
                                   return_value=(500.0, 1000.0)):
                self.assertTrue(dlg.poll_size(port="/dev/fake-cutter", silent=True))
            values = dlg.values()
            self.assertAlmostEqual(values["media_w"], 535.0, places=2)
            self.assertAlmostEqual(values["media_margin_left"], 10.0, places=2)
            self.assertAlmostEqual(values["media_margin_right"], 25.0, places=2)
            self.assertAlmostEqual(dlg.preview()["usable"]["w"], 500.0, places=2)
        finally:
            dlg.deleteLater()
            app.processEvents()

    def test_cutter_preview_feed_direction_points_up(self):
        from plexisign.ui.cutter_preview import CutterPreviewWidget
        widget = CutterPreviewWidget()
        try:
            widget.resize(600, 420)
            shaft, head = widget._feed_arrow_geometry()
            tail, tip = shaft
            self.assertAlmostEqual(tip.x(), tail.x(), places=6)
            self.assertLess(tip.y(), tail.y())
            # Arrowhead sits on the shaft tip and widens below it.
            self.assertAlmostEqual(head[0].x(), tip.x(), places=6)
            self.assertAlmostEqual(head[0].y(), tip.y(), places=6)
            self.assertLess(head[1].x(), tip.x())
            self.assertGreater(head[2].x(), tip.x())
            self.assertGreater(head[1].y(), tip.y())
            self.assertLessEqual(max(p.y() for p in head), tail.y())
        finally:
            widget.deleteLater()
            app.processEvents()

    def test_cutter_preview_units_poll_show_me_and_failure(self):
        from plexisign.ui.cutter_preview import CutterPreviewDialog
        from plexisign import serial_send
        self.make_rect(50, 50, 150, 100)
        sb = self.bbox(self.win.doc["shapes"][0])
        idx = self.win.unit_combo.findData("imperial")
        self.win.unit_combo.setCurrentIndex(idx)
        app.processEvents()
        dlg = CutterPreviewDialog(self.win, self.win.doc)
        try:
            for spin in (dlg.media_w_spin, dlg.media_h_spin,
                         dlg.margin_left_spin, dlg.margin_right_spin,
                         dlg.job_x_spin, dlg.job_y_spin, dlg.job_w_spin,
                         dlg.job_h_spin, dlg.spacing_x_spin, dlg.spacing_y_spin):
                self.assertEqual(spin.suffix(), " in")
            self.assertAlmostEqual(dlg.media_w_spin.value(), 600.0 / 25.4, places=2)
            self.assertAlmostEqual(dlg.values()["job_x"], sb[0], delta=0.1)
            self.assertAlmostEqual(dlg.job_x_spin.value(), sb[0] / 25.4, places=2)
            self.assertEqual(dlg.scale_spin.suffix(), " %")

            dlg.media_w_spin.setValue(10.0)
            dlg.media_h_spin.setValue(20.0)
            dlg.margin_left_spin.setValue(0.5)
            dlg.margin_right_spin.setValue(0.25)
            dlg.job_x_spin.setValue(1.0)
            dlg.job_y_spin.setValue(0.5)
            dlg.spacing_x_spin.setValue(0.25)
            dlg.spacing_y_spin.setValue(0.5)
            app.processEvents()
            values = dlg.values()
            self.assertAlmostEqual(values["media_w"], 254.0, places=2)
            self.assertAlmostEqual(values["media_h"], 508.0, places=2)
            self.assertAlmostEqual(values["media_margin_left"], 12.7, places=2)
            self.assertAlmostEqual(values["media_margin_right"], 6.35, places=2)
            self.assertAlmostEqual(values["job_x"], 25.4, places=2)
            self.assertAlmostEqual(values["job_y"], 12.7, places=2)
            self.assertAlmostEqual(values["copy_spacing_x"], 6.35, places=2)
            self.assertAlmostEqual(values["copy_spacing_y"], 12.7, places=2)

            with mock.patch.object(serial_send, "query_cutter_size",
                                   return_value=(609.6, 1524.0)) as query:
                self.assertTrue(dlg.poll_size(port="/dev/fake-cutter", silent=True))
            query.assert_called_once()
            self.assertAlmostEqual(dlg.media_w_spin.value(), 24.0, places=2)
            self.assertAlmostEqual(dlg.media_h_spin.value(), 60.0, places=2)
            self.assertAlmostEqual(dlg.preview()["media"]["w"], 609.6, places=1)
            self.assertIn("Polled from cutter", dlg.poll_status.text())

            with mock.patch.object(serial_send, "send_bytes", return_value=10) as send:
                self.assertTrue(dlg.show_me(port="/dev/fake-cutter", silent=True))
            send.assert_called_once()
            sent = send.call_args.args[1]
            self.assertIn("PU", sent)
            self.assertNotIn("PD", sent)
            self.assertIn("Sent pen-up job outline", dlg.action_status.text())

            with mock.patch.object(serial_send, "query_cutter_size",
                                   side_effect=serial_send.SerialSendError("no reply")):
                self.assertFalse(dlg.poll_size(port="/dev/fake-cutter", silent=True))
            self.assertIn("no reply", dlg.poll_status.text())
            self.assertIn("Could not query", dlg.poll_status.text())
        finally:
            dlg.deleteLater()
            app.processEvents()

    def test_cutter_preview_send_to_cutter_button_sends_current_layout(self):
        from plexisign.ui.cutter_preview import CutterPreviewDialog
        from plexisign import serial_send
        self.make_rect(50, 50, 150, 100)
        self.win.port_combo.setEditText("/dev/fake-cutter")
        dlg = CutterPreviewDialog(self.win, self.win.doc)
        try:
            dlg.resize(1120, 720)
            dlg.show()
            app.processEvents()
            self.assertEqual(dlg.send_btn.text(), "Send to Cutter")
            self.assertTrue(dlg.send_btn.isEnabled())
            # Sending must use the current preview layout, not stale document
            # settings (two copies and the edited margin here).
            dlg.copies_spin.setValue(2)
            dlg.margin_left_spin.setValue(10.0)
            app.processEvents()
            settings = {**dlg._base_settings, **dlg.values()}
            preview = cutters.build_preview(dlg.shapes, dlg.page, settings)
            expected = cutters.generate_output(
                preview["toolpath"], dlg.page, settings).encode("ascii")
            self.assertGreater(len(expected), 0)
            with mock.patch.object(serial_send, "send_bytes",
                                   return_value=len(expected)) as send, \
                 mock.patch("plexisign.ui.cutter_preview.QMessageBox.information") as info:
                dlg.send_btn.click()
                deadline = time.time() + 5.0
                while dlg.send_worker is not None and time.time() < deadline:
                    app.processEvents()
                    QTest.qWait(5)
                app.processEvents()
            self.assertIsNone(dlg.send_worker)
            send.assert_called_once()
            args, kwargs = send.call_args
            self.assertEqual(args[0], "/dev/fake-cutter")
            self.assertEqual(args[1], expected)
            self.assertEqual(kwargs["baud"], 9600)
            self.assertTrue(dlg.send_btn.isEnabled())
            self.assertEqual(dlg.send_btn.text(), "Send to Cutter")
            self.assertTrue(dlg.buttons.isEnabled())
            self.assertFalse(dlg.send_progress.isVisible())
            self.assertIn("Sent", dlg.send_status.text())
            info.assert_called_once()

            # Without a port the dialog explains what to do instead of sending.
            self.win.port_combo.setEditText("")
            dlg._base_settings["port"] = ""
            with mock.patch("plexisign.ui.cutter_preview.QMessageBox.warning") as warn:
                self.assertFalse(dlg.send_to_cutter(silent=False))
            warn.assert_called_once()
            self.assertIn("USB / serial port", dlg.send_status.text())
        finally:
            dlg.deleteLater()
            app.processEvents()

    def test_cutter_preview_settings_apply_to_window_output_and_undo(self):
        from plexisign.ui.cutter_preview import CutterPreviewDialog
        self.make_rect(50, 50, 150, 100)
        new_values = {
            "media_w": 400.0, "media_h": 300.0,
            "media_margin_left": 12.0, "media_margin_right": 8.0,
            "job_rotate": 90, "job_mirror_h": True, "job_mirror_v": False,
            "job_scale": 0.5, "job_x": 20.0, "job_y": 30.0,
            "copies": 2, "copy_spacing_x": 5.0, "copy_spacing_y": 0.0,
        }
        undo_len = len(self.win.undo_stack)
        with mock.patch.object(CutterPreviewDialog, "exec", return_value=QDialog.Accepted), \
             mock.patch.object(CutterPreviewDialog, "values", return_value=new_values):
            self.assertTrue(self.win.open_cutter_preview())
        app.processEvents()
        self.assertEqual(len(self.win.undo_stack), undo_len + 1)
        for key, value in new_values.items():
            self.assertEqual(self.win.doc["settings"][key], value)
        self.assertIn("Cutter preview:", self.win.hint_label.text())
        tp, out = self.win._build_cutter_output()
        self.assertTrue(tp.get("_job_applied"))
        self.assertEqual(tp["stats"]["contours"], 2)
        self.assertEqual(tp["job"]["rotate"], 90)
        self.assertEqual(tp["job"]["copies"], 2)
        self.assertAlmostEqual(tp["job"]["w"], 25.0, delta=0.5)
        self.assertAlmostEqual(tp["job"]["h"], 50.0, delta=0.5)
        self.assertIn("PU", out)
        self.assertIn("PD", out)
        # The second copy is placed to the right of the first.
        starts = [c["points"][0] for c in tp["contours"]]
        self.assertGreater(starts[1][0], starts[0][0] + 20.0)
        self.win.undo()
        app.processEvents()
        self.assertIsNone(self.win.doc["settings"].get("media_w"))
        self.assertIsNone(self.win.doc["settings"].get("media_margin_left"))
        self.assertEqual(self.win.doc["settings"]["copies"], 1)

    def test_make_default_checkbox_saves_selected_cutter_as_startup_default(self):
        from plexisign import preferences
        # Generic HP-GL is the factory fallback and starts marked as default.
        self.assertTrue(self.win.make_default_chk.isChecked())
        self.assertEqual(self.win.default_profile, "hpgl")
        self.assertEqual(self.win.make_default_chk.text(), "Make Default")

        # Selecting another cutter does not silently replace the saved default.
        idx = self.win.profile_combo.findData("lynx_s60")
        self.win.profile_combo.setCurrentIndex(idx)
        app.processEvents()
        self.assertEqual(self.win.doc["settings"]["profile"], "lynx_s60")
        self.assertFalse(self.win.make_default_chk.isChecked())
        self.assertEqual(preferences.profile_from(preferences.load_preferences()), "hpgl")
        self.assertEqual(self.win.default_profile, "hpgl")

        # Ticking Make Default persists this cutter as the startup default.
        self.win.make_default_chk.setChecked(True)
        app.processEvents()
        self.assertTrue(self.win.make_default_chk.isChecked())
        self.assertEqual(self.win.default_profile, "lynx_s60")
        self.assertEqual(preferences.profile_from(preferences.load_preferences()), "lynx_s60")
        self.assertIn("Lynx S-60", self.win.hint_label.text())
        self.assertIn("default cutter", self.win.hint_label.text())

        # Switching away unticks it and leaves the saved default unchanged;
        # selecting the saved cutter again ticks it automatically.
        idx2 = self.win.profile_combo.findData("graphtec")
        self.win.profile_combo.setCurrentIndex(idx2)
        app.processEvents()
        self.assertFalse(self.win.make_default_chk.isChecked())
        self.assertEqual(preferences.profile_from(preferences.load_preferences()), "lynx_s60")
        self.win.profile_combo.setCurrentIndex(idx)
        app.processEvents()
        self.assertTrue(self.win.make_default_chk.isChecked())

        # A new window starts on the marked default, including the checkbox.
        win2 = MainWindow()
        win2.show()
        app.processEvents()
        try:
            self.assertEqual(win2.doc["settings"]["profile"], "lynx_s60")
            self.assertEqual(win2.default_profile, "lynx_s60")
            self.assertTrue(win2.make_default_chk.isChecked())

            # Opening a project with another profile keeps that project's
            # cutter, shows the box unticked, and does not overwrite the default.
            with tempfile.TemporaryDirectory() as td:
                proj = os.path.join(td, "other.plexisign")
                doc = model.new_document(300, 200)
                doc["settings"]["profile"] = "hpgl"
                from plexisign import formats
                formats.save_project(doc, proj)
                self.assertTrue(win2.open_path(proj))
                app.processEvents()
                self.assertEqual(win2.doc["settings"]["profile"], "hpgl")
                self.assertFalse(win2.make_default_chk.isChecked())
                self.assertEqual(preferences.profile_from(preferences.load_preferences()),
                                 "lynx_s60")
                win2.new_document()
                app.processEvents()
                self.assertEqual(win2.doc["settings"]["profile"], "lynx_s60")
                self.assertTrue(win2.make_default_chk.isChecked())

            # Unticking the saved default resets the startup default to HP-GL;
            # the current document's selection is left alone.
            win2.profile_combo.setCurrentIndex(win2.profile_combo.findData("graphtec"))
            app.processEvents()
            win2.make_default_chk.setChecked(True)
            app.processEvents()
            self.assertEqual(win2.default_profile, "graphtec")
            win2.make_default_chk.setChecked(False)
            app.processEvents()
            self.assertFalse(win2.make_default_chk.isChecked())
            self.assertEqual(win2.default_profile, "hpgl")
            self.assertEqual(win2.doc["settings"]["profile"], "graphtec")
            self.assertEqual(preferences.profile_from(preferences.load_preferences()), "hpgl")
            self.assertIn("no longer the default", win2.hint_label.text())
        finally:
            win2.dirty = False
            win2.close()
            win2.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            app.processEvents()

    def test_startup_preferences_persist_across_windows_and_new_documents(self):
        from plexisign.ui.cutter_preview import CutterPreviewDialog
        self.make_rect(50, 50, 150, 100)
        idx = self.win.profile_combo.findData("lynx_s60")
        self.win.profile_combo.setCurrentIndex(idx)
        app.processEvents()
        self.assertFalse(self.win.make_default_chk.isChecked())
        self.win.make_default_chk.setChecked(True)
        app.processEvents()
        self.assertTrue(self.win.make_default_chk.isChecked())
        self.win.speed_spin.setValue(33.0)
        self.win.force_spin.setValue(85.0)
        self.win.overcut_spin.setValue(0.4)
        self.win.ox_spin.setValue(1.5)
        self.win.oy_spin.setValue(-2.0)
        self.win.sort_chk.setChecked(False)
        self.win.color_chk.setChecked(True)
        self.win.baud_combo.setCurrentIndex(self.win.baud_combo.findData(19200))
        self.win.data_bits_combo.setCurrentIndex(self.win.data_bits_combo.findData(7))
        self.win.parity_combo.setCurrentIndex(self.win.parity_combo.findData("even"))
        self.win.stop_bits_combo.setCurrentIndex(self.win.stop_bits_combo.findData(2))
        self.win.flow_combo.setCurrentIndex(self.win.flow_combo.findData("rtscts"))
        self.win.port_combo.setEditText("/dev/ttyTEST")
        app.processEvents()

        job_values = {
            "media_w": 400.0, "media_h": 300.0,
            "media_margin_left": 12.0, "media_margin_right": 8.0,
            "job_rotate": 90, "job_mirror_h": True, "job_mirror_v": False,
            "job_scale": 0.75, "job_x": 20.0, "job_y": 30.0,
            "copies": 2, "copy_spacing_x": 5.0, "copy_spacing_y": 6.0,
        }
        with mock.patch.object(CutterPreviewDialog, "exec", return_value=QDialog.Accepted), \
             mock.patch.object(CutterPreviewDialog, "values", return_value=job_values):
            self.assertTrue(self.win.open_cutter_preview())
        app.processEvents()
        self.win.unit_combo.setCurrentIndex(self.win.unit_combo.findData("imperial"))
        app.processEvents()
        self.win.grid_chk.setChecked(False)
        self.win.proportional_chk.setChecked(False)
        app.processEvents()

        win2 = MainWindow()
        win2.show()
        app.processEvents()
        try:
            s = win2.doc["settings"]
            self.assertEqual(s["profile"], "lynx_s60")
            self.assertTrue(win2.make_default_chk.isChecked())
            self.assertEqual(s["speed"], 33.0)
            self.assertEqual(s["force"], 85.0)
            self.assertAlmostEqual(s["overcut"], 0.4)
            self.assertAlmostEqual(s["origin_x"], 1.5)
            self.assertAlmostEqual(s["origin_y"], -2.0)
            self.assertFalse(s["sort"])
            self.assertTrue(s["by_color"])
            self.assertEqual(s["baud"], 19200)
            self.assertEqual(s["data_bits"], 7)
            self.assertEqual(s["parity"], "even")
            self.assertEqual(s["stop_bits"], 2.0)
            self.assertEqual(s["flow"], "rtscts")
            self.assertEqual(s["port"], "/dev/ttyTEST")
            for key, value in job_values.items():
                self.assertEqual(s[key], value)
            self.assertEqual(win2.units.system, "imperial")
            self.assertEqual(win2.unit_combo.currentData(), "imperial")
            self.assertEqual(win2.page_w.suffix(), " in")
            self.assertFalse(win2.grid_chk.isChecked())
            self.assertFalse(win2.proportional_chk.isChecked())

            # A new document inherits the saved startup options too.
            win2.new_document()
            app.processEvents()
            self.assertEqual(win2.doc["settings"]["profile"], "lynx_s60")
            self.assertEqual(win2.doc["settings"]["media_w"], 400.0)
            self.assertEqual(win2.doc["settings"]["copies"], 2)
            self.assertEqual(win2.doc["settings"]["port"], "/dev/ttyTEST")

            # Opening a saved project keeps that project's own settings.
            with tempfile.TemporaryDirectory() as td:
                proj = os.path.join(td, "legacy.plexisign")
                doc = model.new_document(300, 200)
                doc["settings"]["profile"] = "hpgl"
                doc["settings"]["media_w"] = 250.0
                doc["settings"]["copies"] = 1
                from plexisign import formats
                formats.save_project(doc, proj)
                self.assertTrue(win2.open_path(proj))
                self.assertEqual(win2.doc["settings"]["profile"], "hpgl")
                self.assertEqual(win2.doc["settings"]["media_w"], 250.0)
                self.assertEqual(win2.doc["settings"]["copies"], 1)
        finally:
            win2.dirty = False
            win2.close()
            win2.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            app.processEvents()


    def _wait_for_update_worker(self, timeout=5.0):
        deadline = time.time() + timeout
        while self.win.update_worker is not None and time.time() < deadline:
            app.processEvents()
            QTest.qWait(5)
        app.processEvents()
        self.assertIsNone(self.win.update_worker, "update worker did not finish")

    def test_manual_update_installs_and_prompts_restart(self):
        self.make_rect(50, 50, 150, 100)
        available = updater.UpdateInfo(
            True, "a" * 40, "b" * 40, source="git", message="New features")
        prompts = []

        def fake_ask(_info):
            prompts.append(self.win.dirty)
            return "later"

        with mock.patch.object(updater, "check_for_update", return_value=available), \
             mock.patch.object(updater, "install_update", return_value=available), \
             mock.patch.object(self.win, "_ask_restart_after_update",
                               side_effect=fake_ask):
            self.win.update_btn.click()
            self._wait_for_update_worker()
        self.assertEqual(prompts, [True])
        self.assertIs(self.win._pending_update, available)
        self.assertEqual(self.win.update_btn.text(), "Restart to Update")
        self.assertTrue(self.win.update_btn.isEnabled())
        self.assertIn("restart", self.win.hint_label.text().lower())

    def test_update_restart_saves_before_restarting_or_restarts_later(self):
        self.make_rect(50, 50, 150, 100)
        info = updater.UpdateInfo(True, "a" * 40, "b" * 40, source="git")
        with mock.patch.object(self.win, "_ask_restart_after_update",
                               return_value="save_restart"), \
             mock.patch.object(self.win, "save_project", return_value=True) as save, \
             mock.patch.object(self.win, "_restart_application") as restart:
            self.win._prompt_restart_after_update(info)
        save.assert_called_once_with()
        restart.assert_called_once_with()

        # Cancelling the Save dialog keeps the app open and the update pending.
        with mock.patch.object(self.win, "_ask_restart_after_update",
                               return_value="save_restart"), \
             mock.patch.object(self.win, "save_project", return_value=False) as save, \
             mock.patch.object(self.win, "_restart_application") as restart:
            self.win._prompt_restart_after_update(info)
        save.assert_called_once_with()
        restart.assert_not_called()

        # Restart Later neither saves nor restarts.
        with mock.patch.object(self.win, "_ask_restart_after_update",
                               return_value="later"), \
             mock.patch.object(self.win, "save_project") as save, \
             mock.patch.object(self.win, "_restart_application") as restart:
            self.win._prompt_restart_after_update(info)
        save.assert_not_called()
        restart.assert_not_called()

        # Restart Without Saving restarts without saving.
        with mock.patch.object(self.win, "_ask_restart_after_update",
                               return_value="restart_without_saving"), \
             mock.patch.object(self.win, "save_project") as save, \
             mock.patch.object(self.win, "_restart_application") as restart:
            self.win._prompt_restart_after_update(info)
        save.assert_not_called()
        restart.assert_called_once_with()

    def test_empty_canvas_is_not_prompted_for_save(self):
        self.win.dirty = True
        self.assertFalse(self.win._has_unsaved_content())
        with mock.patch("plexisign.ui.main_window.QMessageBox.question") as question:
            self.assertTrue(self.win._maybe_save())
            question.assert_not_called()

        # A non-empty dirty canvas prompts before exiting.
        self.make_rect(50, 50, 150, 100)
        self.assertTrue(self.win._has_unsaved_content())
        with mock.patch("plexisign.ui.main_window.QMessageBox.question",
                        return_value=QMessageBox.Discard) as question:
            self.assertTrue(self.win._maybe_save())
            question.assert_called_once()

        # A saved/clean non-empty canvas exits without prompting.
        self.win.dirty = False
        self.assertFalse(self.win._has_unsaved_content())
        with mock.patch("plexisign.ui.main_window.QMessageBox.question") as question:
            self.assertTrue(self.win._maybe_save())
            question.assert_not_called()

    def test_restart_application_launches_new_process_with_project(self):
        with tempfile.TemporaryDirectory() as td:
            project = os.path.join(td, "saved.plexisign")
            with open(project, "w", encoding="utf-8") as fh:
                fh.write("{}")
            self.win.current_path = project
            with mock.patch("plexisign.ui.main_window.subprocess.Popen") as popen, \
                 mock.patch.object(self.win, "close") as close:
                self.assertTrue(self.win._restart_application())
        cmd = popen.call_args.args[0]
        self.assertIn("run.py", cmd[1])
        self.assertEqual(cmd[-1], project)
        close.assert_called_once_with()

    def test_manual_update_check_reports_up_to_date_and_errors(self):
        up_to_date = updater.UpdateInfo(False, "abc1234", "abc1234", source="git")
        with mock.patch.object(updater, "check_for_update", return_value=up_to_date), \
             mock.patch("plexisign.ui.main_window.QMessageBox.information") as info_box:
            self.win.update_btn.click()
            self._wait_for_update_worker()
        info_box.assert_called_once()
        self.assertIn("up to date", info_box.call_args.args[2].lower())

        with mock.patch.object(updater, "check_for_update",
                               side_effect=updater.UpdateError("network offline")), \
             mock.patch("plexisign.ui.main_window.QMessageBox.warning") as warn:
            self.win.check_for_updates(manual=True)
            self._wait_for_update_worker()
        warn.assert_called_once()
        self.assertIn("network offline", warn.call_args.args[2])


if __name__ == "__main__":
    unittest.main()
