"""Backend tests for PlexiSign geometry, fonts, cutters and formats."""

import math
import os
import re
import unittest
from types import SimpleNamespace
from unittest import mock

from plexisign import cutters, desktop, fonts, formats, geometry, model, preferences, updater
from plexisign.model import (ellipse_subpaths, make_shape, make_text_shape,
                             new_document, rect_subpaths, subpaths_bbox)


def rect_shape(x, y, w, h, **kw):
    return make_shape(subpaths=rect_subpaths(x, y, w, h), name="Rect", **kw)


class GeometryTests(unittest.TestCase):
    def test_ellipse_bbox(self):
        subs = ellipse_subpaths(100, 100, 50, 20)
        bb = subpaths_bbox(subs, 0.01)
        for got, want in zip(bb, (50, 80, 150, 120)):
            self.assertAlmostEqual(got, want, places=3)

    def test_rounded_rect_geometry_and_clamp(self):
        subs = model.rounded_rect_subpaths(10, 20, 100, 60, 10)
        self.assertEqual(len(subs[0]["nodes"]), 8)
        bb = subpaths_bbox(subs)
        for got, want in zip(bb, (10, 20, 110, 80)):
            self.assertAlmostEqual(got, want, places=6)
        self.assertAlmostEqual(model.rect_corner_radius(subs), 10, places=6)
        corners = model.rect_corners(subs)
        self.assertIsNotNone(corners)
        self.assertAlmostEqual(corners[0][0], 10, places=6)
        self.assertAlmostEqual(corners[0][1], 20, places=6)
        # Adjusting radius from an already rounded rectangle works.
        again = model.round_rect_subpaths(subs, 20)
        self.assertAlmostEqual(model.rect_corner_radius(again), 20, places=6)
        # Radius clamps to half the shorter side.
        clamped = model.rounded_rect_subpaths(0, 0, 40, 20, 100)
        self.assertAlmostEqual(model.rect_corner_radius(clamped), 10, places=6)
        # Sharp rectangles remain 4-node paths.
        sharp = rect_subpaths(0, 0, 40, 20)
        self.assertEqual(len(sharp[0]["nodes"]), 4)
        self.assertIsNotNone(model.rect_corners(sharp))
        # A rotated rounded rectangle is still detected and adjustable.
        rot = model.round_rect_subpaths(
            model.rotate_subpaths(rect_subpaths(10, 10, 100, 60), 25, 60, 40), 8)
        self.assertIsNotNone(model.rect_corners(rot))
        self.assertAlmostEqual(model.rect_corner_radius(rot), 8, places=6)
        # Exported SVG uses cubic curves for the rounded corners.
        doc = new_document(200, 100)
        doc["shapes"].append(make_shape(subpaths=subs))
        self.assertIn(" C ", formats.export_svg(doc))

    def test_polygon_and_star_subpaths(self):
        poly = model.polygon_subpaths(50, 50, 30, 6)
        self.assertEqual(len(poly[0]["nodes"]), 6)
        self.assertTrue(poly[0]["closed"])
        star = model.star_subpaths(50, 50, 40, 5, inner_ratio=0.5)
        self.assertEqual(len(star[0]["nodes"]), 10)
        outer = star[0]["nodes"][0]
        inner = star[0]["nodes"][1]
        self.assertAlmostEqual(math.hypot(outer["x"] - 50, outer["y"] - 50), 40, places=6)
        self.assertAlmostEqual(math.hypot(inner["x"] - 50, inner["y"] - 50), 20, places=6)

    def test_weld_overlapping(self):
        a = rect_subpaths(0, 0, 20, 20)
        b = rect_subpaths(10, 0, 20, 20)
        out = geometry.boolean_op("weld", [a, b])
        self.assertEqual(len(out), 1)
        bb = subpaths_bbox(out)
        self.assertAlmostEqual(bb[0], 0, places=2)
        self.assertAlmostEqual(bb[2], 30, places=2)
        # area of result ring
        pts = [(n["x"], n["y"]) for n in out[0]["nodes"]]
        self.assertAlmostEqual(abs(geometry.signed_area(pts)), 600, places=1)

    def test_subtract_creates_hole(self):
        base = rect_subpaths(0, 0, 40, 40)
        cut = rect_subpaths(10, 10, 20, 20)
        out = geometry.boolean_op("subtract", [base, cut])
        # outer ring + hole ring (hole comes from difference -> polygon with interior)
        self.assertEqual(len(out), 2)
        areas = sorted(abs(geometry.signed_area([(n["x"], n["y"]) for n in s["nodes"]])) for s in out)
        self.assertAlmostEqual(areas[0], 400, places=1)    # hole ring
        self.assertAlmostEqual(areas[1], 1600, places=1)   # outer ring

    def test_intersect(self):
        a = rect_subpaths(0, 0, 20, 20)
        b = rect_subpaths(10, 10, 20, 20)
        out = geometry.boolean_op("intersect", [a, b])
        pts = [(n["x"], n["y"]) for n in out[0]["nodes"]]
        self.assertAlmostEqual(abs(geometry.signed_area(pts)), 100, places=1)

    def test_evenodd_hole(self):
        # ring made of two nested same-direction squares -> hole
        outer = rect_subpaths(0, 0, 40, 40)[0]
        inner = rect_subpaths(10, 10, 20, 20)[0]
        g = geometry.evenodd_geometry([outer, inner])
        self.assertAlmostEqual(g.area, 1200, places=1)
        self.assertEqual(len(g.interiors), 1)

    def test_offset_outward_and_inward(self):
        sub = rect_subpaths(10, 10, 20, 20)
        grown = geometry.offset_subpaths(sub, 5, join="miter")
        bb = subpaths_bbox(grown)
        self.assertAlmostEqual(bb[0], 5, places=1)
        self.assertAlmostEqual(bb[2], 35, places=1)
        shrunk = geometry.offset_subpaths(sub, -3, join="miter")
        bb = subpaths_bbox(shrunk)
        self.assertAlmostEqual(bb[0], 13, places=1)
        self.assertAlmostEqual(bb[2], 27, places=1)

    def test_simplify_circle(self):
        subs = ellipse_subpaths(50, 50, 20, 20)
        simple = geometry.simplify_subpaths(subs, 0.5)
        self.assertEqual(len(simple), 1)
        self.assertLess(len(simple[0]["nodes"]), 30)
        bb = subpaths_bbox(simple)
        self.assertAlmostEqual(bb[2] - bb[0], 40, delta=1.0)


class FontTests(unittest.TestCase):
    def test_list_fonts(self):
        lst = fonts.list_fonts()
        self.assertGreater(len(lst), 0)
        self.assertIn("label", lst[0])

    def test_outline_text(self):
        f = fonts.list_fonts()[0]["id"]
        subs = fonts.outline_text("OPEN", f, 25.4)
        self.assertGreater(len(subs), 0)
        bb = subpaths_bbox(subs)
        self.assertGreater(bb[2] - bb[0], 40)
        self.assertGreater(bb[3] - bb[1], 10)
        # baseline origin at 0,0: text sits above baseline (negative y)
        self.assertLess(bb[1], 0)

    def test_multiline_and_tracking(self):
        f = fonts.list_fonts()[0]["id"]
        one = subpaths_bbox(fonts.outline_text("AB", f, 20))
        tracked = subpaths_bbox(fonts.outline_text("AB", f, 20, tracking=5))
        self.assertGreater(tracked[2] - tracked[0], one[2] - one[0] + 4)
        two = subpaths_bbox(fonts.outline_text("A\nB", f, 20))
        self.assertGreater(two[3] - two[1], (one[3] - one[1]) + 10)
        # The original positional form still works.
        positional = subpaths_bbox(fonts.outline_text("A\nB", f, 20, 0.0, 2.0))
        self.assertGreater(positional[3] - positional[1], two[3] - two[1] + 15)

    def test_text_width_bold_italic_underline_geometry(self):
        f = fonts.list_fonts()[0]["id"]
        base = fonts.outline_text("AB", f, 25.4)
        bb = subpaths_bbox(base)

        wide = fonts.outline_text("AB", f, 25.4, width=1.5)
        wbb = subpaths_bbox(wide)
        self.assertAlmostEqual((wbb[2] - wbb[0]) / (bb[2] - bb[0]), 1.5, places=2)
        self.assertAlmostEqual(wbb[3] - wbb[1], bb[3] - bb[1], places=2)

        bold = fonts.outline_text("AB", f, 25.4, bold=True)
        bbb = subpaths_bbox(bold)
        self.assertGreater(bbb[2] - bbb[0], bb[2] - bb[0])
        self.assertGreater(bbb[3] - bbb[1], bb[3] - bb[1])
        self.assertGreater(len(bold), 0)

        italic = fonts.outline_text("AB", f, 25.4, italic=True)
        ibb = subpaths_bbox(italic)
        self.assertGreater(ibb[2], bb[2] + 0.5)

        underlined = fonts.outline_text("AB", f, 25.4, underline=True)
        ubb = subpaths_bbox(underlined)
        self.assertEqual(len(underlined), len(base) + 1)
        self.assertGreater(ubb[3], 0.0)
        self.assertGreater(ubb[3], bb[3] + 1.0)

        styled = fonts.outline_text(
            "AB", f, 25.4, tracking=1.5, width=1.25,
            bold=True, italic=True, underline=True)
        self.assertGreater(len(styled), 0)
        sbb = subpaths_bbox(styled)
        self.assertGreater(sbb[2] - sbb[0], bb[2] - bb[0])
        # Cache entries distinguish formatting options.
        self.assertNotEqual(styled, base)

    def test_formatted_text_cuts_as_valid_geometry(self):
        f = fonts.list_fonts()[0]["id"]
        local = fonts.outline_text(
            "CUT", f, 30, tracking=2.0, width=1.2,
            bold=True, italic=True, underline=True)
        doc = new_document(300, 200)
        sh = make_text_shape("CUT", f, 30, 20, 100, local,
                             tracking=2.0, width=1.2, bold=True,
                             italic=True, underline=True)
        doc["shapes"].append(sh)
        settings = {"profile": "lynx_s60", "speed": 20, "force": 80}
        tp = cutters.build_toolpath(doc["shapes"], doc["page"], settings)
        self.assertGreaterEqual(tp["stats"]["contours"], 4)
        self.assertGreater(tp["stats"]["cut_length_mm"], 50)
        out = cutters.generate_output(tp, doc["page"], settings)
        self.assertEqual(out.splitlines()[:5], ["IN;", "PA;", "SP0;", "VS20;", "FS80;"])
        self.assertIn("PU", out)
        self.assertIn("PD", out)
        self.assertTrue(out.rstrip().endswith("SP0;"))


class ProductionPreviewTests(unittest.TestCase):
    def test_job_transform_rotate_mirror_scale_position_and_media(self):
        doc = new_document(300, 200)
        rect = rect_shape(50, 50, 100, 50)
        doc["shapes"].append(rect)

        base = cutters.build_preview(doc["shapes"], doc["page"], doc["settings"])
        self.assertEqual(base["media"], {"w": 300.0, "h": 200.0})
        self.assertAlmostEqual(base["job"]["x"], 50.0)
        self.assertAlmostEqual(base["job"]["y"], 50.0)
        self.assertAlmostEqual(base["job"]["w"], 100.0)
        self.assertAlmostEqual(base["job"]["h"], 50.0)
        self.assertTrue(base["fits"])
        self.assertFalse(base["overflow"])

        # 90-degree rotation swaps the job's width and height.
        s90 = {**doc["settings"], "job_rotate": 90}
        p90 = cutters.build_preview(doc["shapes"], doc["page"], s90)
        self.assertEqual(p90["job"]["rotate"], 90)
        self.assertAlmostEqual(p90["job"]["w"], 50.0)
        self.assertAlmostEqual(p90["job"]["h"], 100.0)
        self.assertAlmostEqual(p90["job"]["x"], 50.0)
        self.assertAlmostEqual(p90["job"]["y"], 50.0)
        bb = p90["job"]["all_bbox"]
        self.assertAlmostEqual(bb[2] - bb[0], 50.0)
        self.assertAlmostEqual(bb[3] - bb[1], 100.0)
        out90 = cutters.generate_output(
            cutters.build_toolpath(doc["shapes"], doc["page"], s90), doc["page"], s90)
        # The 50x100 rotated job sits at x=50..100, y=50..150 on 300x200 media.
        self.assertIn("PU4000,6000;", out90)
        self.assertIn("PD4000,2000,2000,2000,2000,6000;", out90)

        # Horizontal and vertical mirroring reflect the geometry.
        line = make_shape(subpaths=model.line_subpaths(50, 50, 150, 80), name="Line")
        p_mh = cutters.build_preview([line], doc["page"],
                                     {**doc["settings"], "job_mirror_h": True})
        pts_mh = p_mh["toolpath"]["contours"][0]["points"]
        # Horizontal mirroring around the line's bbox centre swaps the endpoints.
        self.assertEqual({tuple(round(v, 3) for v in p) for p in pts_mh},
                         {(150.0, 50.0), (50.0, 80.0)})
        self.assertTrue(all(p_mh["job"]["x"] == 50.0 for _ in [0]))
        # A triangle is asymmetric, so mirroring changes the point positions.
        tri = make_shape(subpaths=[model.subpath_from_points([(50, 50), (150, 50), (50, 100)], True)])
        p_base = cutters.build_preview([tri], doc["page"], doc["settings"])
        p_mir = cutters.build_preview([tri], doc["page"],
                                      {**doc["settings"], "job_mirror_h": True})
        base_pts = {tuple(round(v, 2) for v in p) for p in p_base["toolpath"]["contours"][0]["points"]}
        mir_pts = {tuple(round(v, 2) for v in p) for p in p_mir["toolpath"]["contours"][0]["points"]}
        self.assertNotEqual(base_pts, mir_pts)
        p_mv = cutters.build_preview([tri], doc["page"],
                                     {**doc["settings"], "job_mirror_v": True})
        mv_pts = {tuple(round(v, 2) for v in p) for p in p_mv["toolpath"]["contours"][0]["points"]}
        self.assertNotEqual(base_pts, mv_pts)

        # Scaling keeps the top-left anchor and scales both dimensions.
        sscale = {**doc["settings"], "job_scale": 0.5}
        pscale = cutters.build_preview(doc["shapes"], doc["page"], sscale)
        self.assertAlmostEqual(pscale["job"]["w"], 50.0)
        self.assertAlmostEqual(pscale["job"]["h"], 25.0)
        self.assertAlmostEqual(pscale["job"]["x"], 50.0)

        # Substrate size and job offsets are reflected in preview and output.
        smedia = {**doc["settings"], "media_w": 400, "media_h": 300,
                  "job_x": 20, "job_y": 30}
        pmedia = cutters.build_preview(doc["shapes"], doc["page"], smedia)
        self.assertEqual(pmedia["media"], {"w": 400.0, "h": 300.0})
        self.assertAlmostEqual(pmedia["job"]["x"], 20.0)
        self.assertAlmostEqual(pmedia["job"]["y"], 30.0)
        out = cutters.generate_output(
            cutters.build_toolpath(doc["shapes"], doc["page"], smedia), doc["page"], smedia)
        self.assertIn("PU800,10800;", out)  # (20, 30) on 400x300 substrate -> (800, 10800)
        # The raw page dimensions are not used for the output Y flip.
        self.assertNotIn("PU800,6800;", out)

        # An oversized job reports overflow.
        pover = cutters.build_preview(doc["shapes"], doc["page"],
                                      {**doc["settings"], "media_w": 80, "media_h": 80})
        self.assertFalse(pover["fits"])
        self.assertTrue(pover["overflow"])

    def test_profile_track_margins_and_configurable_side_margins(self):
        self.assertEqual(cutters.profile_margins("hpgl"), (0.0, 0.0))
        self.assertEqual(cutters.profile_margins("gcode"), (0.0, 0.0))
        self.assertEqual(cutters.profile_margins("lynx_s60"), (15.0, 15.0))
        self.assertTrue(cutters.get_profile("lynx_s60").get("size_query_between_rollers"))
        self.assertFalse(cutters.get_profile("hpgl").get("size_query_between_rollers"))
        self.assertEqual(cutters.profile_margins("roland"), (13.0, 13.0))
        self.assertEqual(cutters.profile_margins("graphtec"), (15.0, 15.0))
        self.assertEqual(cutters.profile_margins("summa"), (25.0, 25.0))

        doc = new_document(300, 200)
        doc["shapes"].append(rect_shape(5, 50, 50, 20))
        lynx = {**doc["settings"], "profile": "lynx_s60"}
        preview = cutters.build_preview(doc["shapes"], doc["page"], lynx)
        self.assertEqual(preview["margins"], {"left": 15.0, "right": 15.0})
        self.assertEqual(preview["usable"], {"x": 15.0, "y": 0.0,
                                             "w": 270.0, "h": 200.0})
        self.assertTrue(preview["in_margin"])
        self.assertFalse(preview["outside_media"])
        self.assertFalse(preview["fits"])
        self.assertTrue(preview["overflow"])

        # Explicit side margins override the selected cutter profile.
        custom = {**lynx, "media_margin_left": 0.0, "media_margin_right": 0.0}
        preview2 = cutters.build_preview(doc["shapes"], doc["page"], custom)
        self.assertEqual(preview2["margins"], {"left": 0.0, "right": 0.0})
        self.assertEqual(preview2["usable"]["w"], 300.0)
        self.assertTrue(preview2["fits"])
        self.assertFalse(preview2["overflow"])

        # Asymmetric right margin catches a job inside the media but in the track.
        doc["shapes"] = [rect_shape(260, 50, 20, 20)]
        asymmetric = {**lynx, "media_margin_right": 25.0}
        preview3 = cutters.build_preview(doc["shapes"], doc["page"], asymmetric)
        self.assertEqual(preview3["margins"], {"left": 15.0, "right": 25.0})
        self.assertEqual(preview3["usable"]["w"], 260.0)
        self.assertFalse(preview3["outside_media"])
        self.assertTrue(preview3["in_margin"])
        self.assertFalse(preview3["fits"])

        # A generic profile with no documented roller margin leaves edges usable.
        edge = new_document(100, 100)
        edge["shapes"].append(rect_shape(0, 0, 10, 10))
        hpgl = cutters.build_preview(edge["shapes"], edge["page"], edge["settings"])
        self.assertEqual(hpgl["margins"], {"left": 0.0, "right": 0.0})
        self.assertTrue(hpgl["fits"])

    def test_job_copies_spacing_and_show_me_output(self):
        doc = new_document(200, 200)
        doc["shapes"].append(rect_shape(0, 0, 10, 10))
        s = {**doc["settings"], "media_w": 200, "media_h": 200,
             "copies": 3, "copy_spacing_x": 5, "copy_spacing_y": 5}
        p = cutters.build_preview(doc["shapes"], doc["page"], s)
        self.assertEqual(p["stats"]["contours"], 3)
        self.assertAlmostEqual(p["stats"]["cut_length_mm"], 120.0, places=2)
        self.assertEqual(p["job"]["copies"], 3)
        bb = p["job"]["all_bbox"]
        self.assertAlmostEqual(bb[0], 0.0)
        self.assertAlmostEqual(bb[2], 40.0)  # 3 copies across (10 + 5 spacing)
        self.assertAlmostEqual(bb[3], 10.0)
        self.assertTrue(p["fits"])
        out = cutters.generate_output(
            cutters.build_toolpath(doc["shapes"], doc["page"], s), doc["page"], s)
        self.assertEqual(sum(1 for line in out.splitlines()
                             if line.startswith("PU") and "," in line), 3)

        show = cutters.build_show_me_output(p, doc["page"], s)
        self.assertIn("PU", show)
        self.assertNotIn("PD", show)
        self.assertEqual(sum(1 for line in show.splitlines() if line.startswith("PU")), 5)
        gshow = cutters.build_show_me_output(
            p, doc["page"], {**s, "profile": "gcode"})
        self.assertIn("G0 Z3.000", gshow)
        self.assertNotIn("G1", gshow)
        self.assertEqual(gshow.count("G0 X"), 5)


class PreferencesTests(unittest.TestCase):
    def test_roundtrip_sanitizes_and_applies_startup_defaults(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "nested", "preferences.json")
            payload = preferences.build_preferences({
                "profile": "gcode", "speed": 99999.0, "force": -5.0,
                "overcut": 0.3, "origin_x": 1.5, "origin_y": -2.0,
                "sort": False, "unify": False, "by_color": True,
                "media_w": 609.6, "media_h": 3048.0,
                "media_margin_left": 12.0, "media_margin_right": 18.0,
                "job_rotate": 450, "job_mirror_h": True, "job_mirror_v": False,
                "job_scale": 0.5, "job_x": 12.0, "job_y": 34.0,
                "copies": 3, "copy_spacing_x": 5.0, "copy_spacing_y": 7.0,
                "baud": 19200, "data_bits": 7, "parity": "even",
                "stop_bits": 2, "flow": "rtscts", "port": "/dev/ttyUSB0",
            }, units="imperial", grid=False, proportional=False)
            self.assertTrue(preferences.save_preferences(payload, path))
            loaded = preferences.load_preferences(path)
            self.assertEqual(preferences.units_from(loaded), "imperial")
            self.assertFalse(preferences.grid_from(loaded))
            self.assertFalse(preferences.proportional_from(loaded))
            self.assertTrue(preferences.proportional_from({}))
            self.assertTrue(preferences.proportional_from({"proportional": "bad"}))
            self.assertEqual(preferences.profile_from(loaded), "gcode")
            self.assertEqual(preferences.profile_from({}), "hpgl")
            self.assertEqual(preferences.profile_from({"settings": {"profile": "bad"}}), "hpgl")

            settings = dict(model.DEFAULT_SETTINGS)
            preferences.apply_to_settings(settings, loaded.get("settings"))
            self.assertEqual(settings["profile"], "gcode")
            self.assertEqual(settings["speed"], 30000.0)  # clamped to G-code range
            self.assertEqual(settings["force"], 0.0)
            self.assertEqual(settings["overcut"], 0.3)
            self.assertEqual(settings["origin_x"], 1.5)
            self.assertEqual(settings["origin_y"], -2.0)
            self.assertFalse(settings["sort"])
            self.assertFalse(settings["unify"])
            self.assertTrue(settings["by_color"])
            self.assertEqual(settings["media_w"], 609.6)
            self.assertEqual(settings["media_h"], 3048.0)
            self.assertEqual(settings["media_margin_left"], 12.0)
            self.assertEqual(settings["media_margin_right"], 18.0)
            self.assertEqual(settings["job_rotate"], 90)
            self.assertTrue(settings["job_mirror_h"])
            self.assertFalse(settings["job_mirror_v"])
            self.assertEqual(settings["job_scale"], 0.5)
            self.assertEqual(settings["job_x"], 12.0)
            self.assertEqual(settings["job_y"], 34.0)
            self.assertEqual(settings["copies"], 3)
            self.assertEqual(settings["copy_spacing_x"], 5.0)
            self.assertEqual(settings["copy_spacing_y"], 7.0)
            self.assertEqual(settings["baud"], 19200)
            self.assertEqual(settings["data_bits"], 7)
            self.assertEqual(settings["parity"], "even")
            self.assertEqual(settings["stop_bits"], 2.0)
            self.assertEqual(settings["flow"], "rtscts")
            self.assertEqual(settings["port"], "/dev/ttyUSB0")

            clean = preferences.sanitize_settings({
                "profile": "bogus", "parity": "bad", "flow": "bad",
                "media_w": -5, "copies": 0, "job_rotate": 45,
                "overcut": -1, "job_scale": 0,
            })
            self.assertEqual(clean, {"job_rotate": 0})

            self.assertEqual(preferences.sanitize_settings({
                "media_margin_left": -1, "media_margin_right": "bad",
            }), {})
            self.assertEqual(preferences.sanitize_settings({
                "media_margin_left": 0.0, "media_margin_right": None,
            }), {"media_margin_left": 0.0, "media_margin_right": None})
            self.assertEqual(preferences.load_preferences(os.path.join(td, "missing.json")), {})
            bad = os.path.join(td, "bad.json")
            with open(bad, "w", encoding="utf-8") as fh:
                fh.write("{not json")
            self.assertEqual(preferences.load_preferences(bad), {})


class DesktopEntryTests(unittest.TestCase):
    def test_desktop_entry_install_and_uninstall(self):
        import stat
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            apps = os.path.join(td, "applications")
            icons = os.path.join(td, "icons")
            system_apps = os.path.join(td, "system-applications")
            os.makedirs(system_apps)
            with open(os.path.join(system_apps, "old-plexisign.desktop"), "w",
                      encoding="utf-8") as fh:
                fh.write("[Desktop Entry]\nType=Application\nName=PlexiSign\n"
                         "Exec=PlexiSign\n")
            with open(os.path.join(system_apps, "other.desktop"), "w",
                      encoding="utf-8") as fh:
                fh.write("[Desktop Entry]\nType=Application\nName=Other\n"
                         "Exec=other\n")
            paths = desktop.install_desktop_entry(
                root=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                applications_dir=apps, icons_dir=icons,
                search_dirs=[apps, system_apps])
            self.assertTrue(paths["desktop"].endswith(desktop.DESKTOP_ID))
            self.assertTrue(os.path.isfile(paths["desktop"]))
            self.assertTrue(os.path.isfile(paths["icon"]))
            mode = os.stat(paths["desktop"]).st_mode
            self.assertTrue(mode & stat.S_IXUSR)
            with open(paths["desktop"], encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn("[Desktop Entry]", text)
            self.assertIn("Type=Application", text)
            self.assertIn("Name=PlexiSign", text)
            self.assertIn("Icon=" + paths["icon"], text)
            self.assertIn("Path=" + os.path.abspath(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__)))), text)
            self.assertIn("Categories=Graphics;VectorGraphics;", text)
            exec_line = next(line for line in text.splitlines() if line.startswith("Exec="))
            self.assertTrue(exec_line.endswith('" %F'))
            # Competing PlexiSign entries are masked locally; unrelated entries
            # and system files are left untouched.
            self.assertIn(os.path.join(apps, "old-plexisign.desktop"),
                          paths["masked"])
            self.assertTrue(os.path.isfile(
                os.path.join(system_apps, "old-plexisign.desktop")))
            with open(os.path.join(apps, "old-plexisign.desktop"),
                      encoding="utf-8") as fh:
                mask = fh.read()
            self.assertIn("Hidden=true", mask)
            self.assertIn("NoDisplay=true", mask)
            # The local override must itself be a valid desktop entry so menu
            # implementations cannot discard it and fall back to the system
            # launcher with the same desktop ID.
            self.assertIn("Type=Application", mask)
            self.assertIn("Exec=", mask)
            self.assertIn("Terminal=false", mask)
            self.assertFalse(os.path.exists(os.path.join(apps, "other.desktop")))
            self.assertIn(os.path.join(apps, desktop.LEGACY_DESKTOP_ID),
                          paths["masked"])
            desktop.uninstall_desktop_entry(apps, icons)
            self.assertFalse(os.path.exists(paths["desktop"]))
            self.assertFalse(os.path.exists(paths["icon"]))
            self.assertFalse(os.path.exists(
                os.path.join(apps, "old-plexisign.desktop")))
            # Uninstalling again is harmless.
            desktop.uninstall_desktop_entry(apps, icons)

    def test_desktop_exec_quoting_escapes_special_characters(self):
        quoted = desktop._quote_exec('/tmp/a b/$x%"`')
        self.assertTrue(quoted.startswith('"/tmp/a b/'))
        self.assertIn(r"\$x", quoted)
        self.assertIn(r"%%", quoted)
        self.assertIn(r"\"", quoted)
        self.assertIn(r"\`", quoted)

    def test_desktop_launch_prefers_consistent_x11_backend(self):
        from plexisign import app as app_module
        both = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"}
        with mock.patch.object(app_module.os.path, "exists", return_value=True):
            self.assertEqual(
                app_module.preferred_qt_platform(both, ["run.py"], "linux"), "xcb")
            self.assertIsNone(app_module.preferred_qt_platform(
                {"WAYLAND_DISPLAY": "wayland-0"}, ["run.py"], "linux"))
            self.assertIsNone(app_module.preferred_qt_platform(
                {**both, "QT_QPA_PLATFORM": "wayland"}, ["run.py"], "linux"))
            self.assertIsNone(app_module.preferred_qt_platform(
                both, ["run.py", "-platform", "wayland"], "linux"))
            self.assertIsNone(app_module.preferred_qt_platform(
                {**both, "PLEXISIGN_NATIVE_WAYLAND": "1"}, ["run.py"], "linux"))
            self.assertIsNone(app_module.preferred_qt_platform(
                both, ["run.py"], "win32"))
        with mock.patch.object(app_module.os.path, "exists", return_value=False):
            self.assertIsNone(app_module.preferred_qt_platform(
                both, ["run.py"], "linux"))


class UpdaterTests(unittest.TestCase):
    @staticmethod
    def _git(cwd, *args):
        import subprocess
        proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True,
                              text=True, check=False)
        if proc.returncode != 0:
            raise AssertionError(proc.stderr or proc.stdout)
        return proc.stdout.strip()

    def _make_git_pair(self, td):
        import subprocess
        origin = os.path.join(td, "origin")
        os.makedirs(os.path.join(origin, "plexisign"))
        self._git(origin, "init", "-b", "master")
        self._git(origin, "config", "user.email", "test@example.com")
        self._git(origin, "config", "user.name", "Test")
        with open(os.path.join(origin, "run.py"), "w", encoding="utf-8") as fh:
            fh.write("print('v1')\n")
        with open(os.path.join(origin, "plexisign", "__init__.py"), "w",
                  encoding="utf-8") as fh:
            fh.write("__version__ = '1.0.0'\n")
        self._git(origin, "add", ".")
        self._git(origin, "commit", "-m", "Version 1")
        clone = os.path.join(td, "clone")
        subprocess.run(["git", "clone", origin, clone], check=True,
                       capture_output=True, text=True)
        return origin, clone

    def test_git_check_fast_forward_install_and_dirty_refusal(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            origin, clone = self._make_git_pair(td)
            self.assertFalse(updater.check_for_update(clone).available)

            with open(os.path.join(origin, "run.py"), "w", encoding="utf-8") as fh:
                fh.write("print('v2')\n")
            self._git(origin, "add", ".")
            self._git(origin, "commit", "-m", "Version 2")
            info = updater.check_for_update(clone)
            self.assertTrue(info.available)
            self.assertEqual(info.source, "git")
            self.assertEqual(info.message, "Version 2")

            # Uncommitted changes prevent a silent overwrite.
            with open(os.path.join(clone, "run.py"), "w", encoding="utf-8") as fh:
                fh.write("local edit\n")
            with self.assertRaises(updater.UpdateError):
                updater.install_update(info, clone)
            with open(os.path.join(clone, "run.py"), encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "local edit\n")
            self._git(clone, "checkout", "--", "run.py")

            updated = updater.install_update(info, clone)
            self.assertTrue(updated.available)
            with open(os.path.join(clone, "run.py"), encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "print('v2')\n")
            self.assertFalse(updater.check_for_update(clone).available)

    def test_archive_check_download_install_and_state(self):
        import io
        import stat
        import tarfile
        import tempfile
        sha = "b" * 40
        with tempfile.TemporaryDirectory() as td:
            root = os.path.join(td, "app")
            os.makedirs(os.path.join(root, "plexisign"))
            with open(os.path.join(root, "run.py"), "w", encoding="utf-8") as fh:
                fh.write("print('old')\n")
            with open(os.path.join(root, "plexisign", "__init__.py"), "w",
                      encoding="utf-8") as fh:
                fh.write("__version__ = '1.0.0'\n")
            state_path = os.path.join(td, "state", "update_state.json")

            archive_path = os.path.join(td, "update.tar.gz")
            with tarfile.open(archive_path, "w:gz") as archive:
                def add_text(name, text, mode=0o644):
                    data = text.encode("utf-8")
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    info.mode = mode
                    archive.addfile(info, io.BytesIO(data))
                add_text("plexisign-abc/run.py", "print('new')\n")
                add_text("plexisign-abc/plexisign/__init__.py",
                         "__version__ = '1.1.0'\n")
                add_text("plexisign-abc/scripts/helper.py", "print('help')\n", 0o755)

            api_payload = {
                "sha": sha,
                "commit": {"message": "Add updater\n\nDetails"},
                "html_url": "https://github.com/example/commit/" + sha,
            }
            with mock.patch.object(updater, "_http_json", return_value=api_payload):
                info = updater.check_for_update(root, state_path=state_path)
            self.assertTrue(info.available)
            self.assertEqual(info.source, "github")
            self.assertEqual(info.message, "Add updater")
            self.assertEqual(info.latest, sha)

            progress_calls = []
            def fake_download(url, destination, progress=None, timeout=0):
                with open(archive_path, "rb") as src, open(destination, "wb") as dst:
                    dst.write(src.read())
                if progress is not None:
                    progress(10, 10)
            with mock.patch.object(updater, "_download_file",
                                   side_effect=fake_download):
                installed = updater.install_update(
                    info, root, state_path=state_path,
                    progress=lambda done, total: progress_calls.append((done, total)))
            self.assertTrue(installed.available)
            with open(os.path.join(root, "run.py"), encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "print('new')\n")
            with open(os.path.join(root, "plexisign", "__init__.py"),
                      encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "__version__ = '1.1.0'\n")
            helper = os.path.join(root, "scripts", "helper.py")
            self.assertTrue(os.path.isfile(helper))
            self.assertTrue(os.stat(helper).st_mode & stat.S_IXUSR)
            self.assertEqual(updater.read_state(state_path)["revision"], sha)
            self.assertEqual(progress_calls, [(10, 10)])

            with mock.patch.object(updater, "_http_json", return_value=api_payload):
                self.assertFalse(updater.check_for_update(
                    root, state_path=state_path).available)

    def test_unsafe_archive_is_rejected(self):
        import io
        import tarfile
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            archive_path = os.path.join(td, "bad.tar.gz")
            with tarfile.open(archive_path, "w:gz") as archive:
                data = b"bad"
                info = tarfile.TarInfo("../escaped.txt")
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
            dest = os.path.join(td, "extract")
            os.makedirs(dest)
            with self.assertRaises(updater.UpdateError):
                updater._safe_extract_tar(archive_path, dest)
            self.assertFalse(os.path.exists(os.path.join(td, "escaped.txt")))

    def test_restart_command_reopens_saved_project(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "run.py"), "w", encoding="utf-8") as fh:
                fh.write("")
            project = os.path.join(td, "job.plexisign")
            with open(project, "w", encoding="utf-8") as fh:
                fh.write("{}")
            cmd = updater.restart_command(root=td, open_path=project,
                                          python="/usr/bin/python3")
            self.assertEqual(cmd, ["/usr/bin/python3",
                                   os.path.join(td, "run.py"), project])
            missing = os.path.join(td, "missing.plexisign")
            cmd = updater.restart_command(root=td, open_path=missing,
                                          python="/usr/bin/python3")
            self.assertEqual(cmd, ["/usr/bin/python3", os.path.join(td, "run.py")])


class CutterTests(unittest.TestCase):
    def test_toolpath_and_hpgl(self):
        doc = new_document(300, 200)
        doc["shapes"].append(rect_shape(10, 20, 100, 50))
        tp = cutters.build_toolpath(doc["shapes"], doc["page"], {"profile": "hpgl"})
        self.assertEqual(tp["stats"]["contours"], 1)
        self.assertAlmostEqual(tp["stats"]["cut_length_mm"], 300, places=1)
        text = cutters.generate_output(tp, doc["page"], {"profile": "hpgl", "speed": 20, "force": 3})
        self.assertIn("IN;", text)
        self.assertIn("SP1;", text)
        self.assertIn("VS20;", text)
        self.assertIn("FS3;", text)
        self.assertIn("PU;", text)
        # first point (10,20) -> plotter (10*40, (200-20)*40) = 400,7200
        self.assertIn("PU400,7200;", text)
        self.assertTrue(text.rstrip().endswith("SP0;"))

    def test_lynx_s60_profile_uses_verified_serial_defaults_and_hpgl(self):
        profile = cutters.get_profile("lynx_s60")
        self.assertEqual(profile["kind"], "hpgl")
        self.assertEqual(profile["serial_defaults"], {
            "baud": 9600, "data_bits": 8, "parity": "none",
            "stop_bits": 1, "flow": "none",
        })
        doc = new_document(300, 200)
        doc["shapes"].append(rect_shape(10, 20, 100, 50))
        settings = {"profile": "lynx_s60", "speed": 20, "force": 80}
        tp = cutters.build_toolpath(doc["shapes"], doc["page"], settings)
        output = cutters.generate_output(tp, doc["page"], settings)
        self.assertEqual(
            output.splitlines()[:5],
            ["IN;", "PA;", "SP0;", "VS20;", "FS80;"])
        self.assertIn("PU400,7200;", output)
        self.assertEqual(output.splitlines()[-2:], ["PU;", "SP0;"])
        # A legacy/out-of-range force below 10 g is clamped to the valid gram
        # range instead of emitting a command the cutter may reject.
        legacy = cutters.generate_output(
            tp, doc["page"], {"profile": "lynx_s60", "speed": 1, "force": 3})
        self.assertIn("VS3;", legacy)
        self.assertIn("FS10;", legacy)

    def test_y_flip_and_origin(self):
        tp = {"contours": [{"points": [[0, 0], [10, 0]], "closed": False}], "travels": [], "stats": {}}
        out = cutters.generate_output(tp, {"w": 100, "h": 50}, {"profile": "hpgl"})
        # (0,0) -> y = 50*40 = 2000 ; (10,0) -> x = 400
        self.assertIn("PU0,2000;PD400,2000;", out)

    def test_overcut(self):
        pts = [[0, 0], [10, 0], [10, 10], [0, 10]]
        ext = cutters.extend_overcut(pts, True, 1.0)
        # original 4 + closing point (0,0) + 1mm past start along first edge
        self.assertEqual(len(ext), 6)
        self.assertAlmostEqual(ext[-1][0], 1.0)
        self.assertAlmostEqual(ext[-1][1], 0.0)
        no = cutters.extend_overcut(pts, False, 5.0)
        self.assertEqual(len(no), 4)

    def test_unify_direction_hole_opposite(self):
        outer = rect_subpaths(0, 0, 100, 100)[0]
        inner = rect_subpaths(25, 25, 50, 50)[0]
        shapes = [make_shape(subpaths=[outer, inner])]
        tp = cutters.build_toolpath(shapes, {"w": 200, "h": 200}, {"unify": True, "sort": True})
        signs = {}
        for c in tp["contours"]:
            area = geometry.signed_area(c["points"])
            signs[round(abs(area))] = area > 0
        self.assertNotEqual(signs[10000], signs[2500])

    def test_sort_nearest(self):
        shapes = [rect_shape(300, 300, 10, 10), rect_shape(10, 10, 10, 10)]
        tp = cutters.build_toolpath(shapes, {"w": 400, "h": 400}, {"sort": True})
        first = tp["contours"][0]["points"]
        self.assertLess(max(p[0] for p in first), 50)

    def test_gcode(self):
        doc = new_document(200, 100)
        doc["shapes"].append(rect_shape(0, 0, 10, 10))
        s = {"profile": "gcode", "speed": 1200}
        tp = cutters.build_toolpath(doc["shapes"], doc["page"], s)
        out = cutters.generate_output(tp, doc["page"], s)
        self.assertIn("G21", out)
        self.assertIn("G0 X0.000 Y100.000", out)
        self.assertIn("G1 X10.000 Y100.000 F1200", out)
        self.assertIn("G0 Z3.000", out)


class FormatTests(unittest.TestCase):
    def test_svg_roundtrip(self):
        doc = new_document(300, 150)
        doc["shapes"].append(rect_shape(10, 20, 80, 40))
        doc["shapes"].append(make_shape(subpaths=ellipse_subpaths(200, 75, 30, 20), fill=None, stroke="#ff0000"))
        svg = formats.export_svg(doc)
        res = formats.parse_svg(svg)
        self.assertEqual(len(res["shapes"]), 2)
        self.assertAlmostEqual(res["page"]["w"], 300, places=1)
        self.assertAlmostEqual(res["page"]["h"], 150, places=1)
        bb = subpaths_bbox(res["shapes"][0]["subpaths"])
        for got, want in zip(bb, (10, 20, 90, 60)):
            self.assertAlmostEqual(got, want, places=2)
        self.assertEqual(res["shapes"][1]["fill"], None)
        self.assertEqual(res["shapes"][1]["stroke"], "#ff0000")

    def test_svg_path_commands(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">'
               '<path d="M10 10 h 20 v 20 H 10 Z" fill="#00ff00"/></svg>')
        res = formats.parse_svg(svg)
        self.assertEqual(len(res["shapes"]), 1)
        bb = subpaths_bbox(res["shapes"][0]["subpaths"])
        for got, want in zip(bb, (10, 10, 30, 30)):
            self.assertAlmostEqual(got, want, places=2)

    def test_svg_viewbox_scaling(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="50mm" height="50mm" viewBox="0 0 100 100">'
               '<rect x="10" y="20" width="40" height="10"/></svg>')
        res = formats.parse_svg(svg)
        bb = subpaths_bbox(res["shapes"][0]["subpaths"])
        for got, want in zip(bb, (5, 10, 25, 15)):
            self.assertAlmostEqual(got, want, places=2)

    def test_svg_transform_and_arc(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">'
               '<g transform="translate(10 20)"><path d="M0 0 A 10 10 0 0 1 20 0 L 0 0 Z"/></g></svg>')
        res = formats.parse_svg(svg)
        bb = subpaths_bbox(res["shapes"][0]["subpaths"])
        self.assertAlmostEqual(bb[0], 10, places=1)
        self.assertAlmostEqual(bb[1], 10, places=1)   # arc bulges up by radius 10
        self.assertAlmostEqual(bb[2], 30, places=1)
        self.assertAlmostEqual(bb[3], 20, places=1)

    def test_svg_circle_and_style(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="100mm" viewBox="0 0 100 100">'
               '<circle cx="50" cy="50" r="20" style="fill:rgb(255,0,0);stroke:#00f;stroke-width:2"/>'
               '<g style="display:none"><rect width="10" height="10"/></g></svg>')
        res = formats.parse_svg(svg)
        self.assertEqual(len(res["shapes"]), 1)
        sh = res["shapes"][0]
        self.assertEqual(sh["fill"], "#ff0000")
        self.assertEqual(sh["stroke"], "#0000ff")
        self.assertAlmostEqual(sh["stroke_width"], 2.0, places=3)
        bb = subpaths_bbox(sh["subpaths"])
        for got, want in zip(bb, (30, 30, 70, 70)):
            self.assertAlmostEqual(got, want, places=1)

    def test_dxf(self):
        doc = new_document(100, 100)
        doc["shapes"].append(rect_shape(0, 0, 10, 10))
        dxf = formats.export_dxf(doc)
        self.assertIn("AC1009", dxf)
        self.assertEqual(dxf.count("POLYLINE"), 1)
        self.assertEqual(dxf.count("VERTEX"), 4)
        self.assertIn("20\n90", dxf)  # y flipped: 100 - 10

    def test_project_roundtrip(self):
        import tempfile
        doc = new_document(123, 456)
        doc["shapes"].append(rect_shape(1, 2, 3, 4))
        doc["settings"]["force"] = 7
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "job.plexisign")
            formats.save_project(doc, p)
            loaded = formats.load_project(p)
        self.assertEqual(loaded["page"], {"w": 123.0, "h": 456.0})
        self.assertEqual(len(loaded["shapes"]), 1)
        self.assertEqual(loaded["settings"]["force"], 7)

    def test_project_roundtrip_preserves_production_settings(self):
        import tempfile
        doc = new_document(300, 200)
        doc["shapes"].append(rect_shape(50, 50, 100, 50))
        doc["settings"].update({
            "media_w": 609.6, "media_h": 3048.0,
            "media_margin_left": 11.0, "media_margin_right": 19.0,
            "job_rotate": 90, "job_mirror_h": True, "job_mirror_v": False,
            "job_scale": 0.75, "job_x": 12.0, "job_y": 34.0,
            "copies": 4, "copy_spacing_x": 5.0, "copy_spacing_y": 7.0,
        })
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "production.plexisign")
            formats.save_project(doc, p)
            loaded = formats.load_project(p)
        for key in ("media_w", "media_h", "media_margin_left",
                    "media_margin_right", "job_rotate", "job_mirror_h",
                    "job_mirror_v", "job_scale", "job_x", "job_y", "copies",
                    "copy_spacing_x", "copy_spacing_y"):
            self.assertEqual(loaded["settings"][key], doc["settings"][key])

    def test_text_formatting_defaults_and_backward_compatible_load(self):
        f = fonts.list_fonts()[0]["id"]
        subs = fonts.outline_text("AB", f, 20)
        default = make_text_shape("AB", f, 20, 0, 0, subs)
        self.assertEqual(default["width"], 1.0)
        self.assertFalse(default["bold"])
        self.assertFalse(default["italic"])
        self.assertFalse(default["underline"])

        formatted = make_text_shape(
            "AB", f, 20, 0, 0, subs, tracking=2.0,
            width=1.4, bold=True, italic=True, underline=True)
        # Simulate an older project text shape with no formatting keys.
        old = dict(default)
        for key in ("width", "bold", "italic", "underline"):
            old.pop(key, None)
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            p1 = os.path.join(td, "new.plexisign")
            doc = new_document()
            doc["shapes"] = [formatted]
            formats.save_project(doc, p1)
            loaded = formats.load_project(p1)
            self.assertEqual(loaded["shapes"][0]["width"], 1.4)
            self.assertTrue(loaded["shapes"][0]["bold"])
            self.assertTrue(loaded["shapes"][0]["italic"])
            self.assertTrue(loaded["shapes"][0]["underline"])

            p2 = os.path.join(td, "old.plexisign")
            old_doc = new_document()
            old_doc["shapes"] = [old]
            formats.save_project(old_doc, p2)
            legacy = formats.load_project(p2)
            sh = legacy["shapes"][0]
            self.assertEqual(sh["width"], 1.0)
            self.assertFalse(sh["bold"])
            self.assertFalse(sh["italic"])
            self.assertFalse(sh["underline"])


class SignToolsTests(unittest.TestCase):
    """Exclude, shadows, arrows, weeding aids and multi-pass cutting."""

    def _area(self, subs):
        g = geometry.evenodd_geometry(subs)
        return 0.0 if g is None else g.area

    def test_exclude_keeps_only_non_overlapping_areas(self):
        a = rect_subpaths(0, 0, 20, 20)
        b = rect_subpaths(10, 0, 20, 20)
        subs = geometry.boolean_op("exclude", [a, b])
        self.assertAlmostEqual(self._area(subs), 400.0, delta=0.5)  # 2 × (10×20)
        bb = subpaths_bbox(subs)
        self.assertAlmostEqual(bb[0], 0, places=3)
        self.assertAlmostEqual(bb[2], 30, places=3)

    def test_drop_and_block_shadows(self):
        sq = rect_subpaths(0, 0, 10, 10)
        drop = geometry.shadow_subpaths([sq], 3, 4, "drop", knockout=False)
        self.assertEqual(subpaths_bbox(drop), (3.0, 4.0, 13.0, 14.0))
        cut = geometry.shadow_subpaths([sq], 3, 4, "drop", knockout=True)
        self.assertAlmostEqual(self._area(cut), 100 - 7 * 6, delta=0.01)
        block = geometry.shadow_subpaths([sq], 5, 5, "block", knockout=False)
        # square swept by (5, 5): its area plus (width across the sweep ×
        # sweep length) = 100 + (20 / √2) × (5√2) = 200
        self.assertAlmostEqual(self._area(block), 200.0, delta=0.5)
        self.assertEqual(subpaths_bbox(block), (0.0, 0.0, 15.0, 15.0))
        self.assertEqual(len(block), 1)  # one solid outline, no slivers
        knocked = geometry.shadow_subpaths([sq], 5, 5, "block", knockout=True)
        self.assertAlmostEqual(self._area(knocked), self._area(block) - 100, delta=0.5)
        self.assertEqual(geometry.shadow_subpaths([[]], 1, 1), [])

    def test_arrow_points_the_way_it_was_dragged(self):
        right = model.arrow_subpaths(0, 0, 100, 40)
        nodes = right[0]["nodes"]
        self.assertEqual(len(nodes), 7)
        tip = max(nodes, key=lambda n: n["x"])
        self.assertEqual((tip["x"], tip["y"]), (100.0, 20.0))
        self.assertEqual(subpaths_bbox(right), (0.0, 0.0, 100.0, 40.0))
        left = model.arrow_subpaths(100, 0, 0, 40)
        tip = min(left[0]["nodes"], key=lambda n: n["x"])
        self.assertEqual((tip["x"], tip["y"]), (0.0, 20.0))

    def test_knife_and_eraser_geometry(self):
        sq = rect_subpaths(0, 0, 100, 50)
        halves = geometry.knife_subpaths(sq, (50, -10), (50, 60))
        self.assertEqual(sorted(subpaths_bbox(p) for p in halves),
                         [(0.0, 0.0, 50.0, 50.0), (50.0, 0.0, 100.0, 50.0)])
        self.assertIsNone(geometry.knife_subpaths(sq, (50, -10), (50, 20)))
        washer = ellipse_subpaths(50, 50, 40, 40) + ellipse_subpaths(50, 50, 20, 20)
        cut = geometry.knife_subpaths(washer, (-10, 50), (110, 50))
        self.assertEqual(len(cut), 2)
        line = model.line_subpaths(0, 0, 100, 0)
        parts = geometry.knife_subpaths(line, (30, -5), (30, 5))
        self.assertEqual([subpaths_bbox(p)[2] for p in parts], [30.0, 100.0])
        rest = geometry.erase_subpaths(sq, [(50, -10), (50, 60)], 10)
        self.assertEqual(sorted(subpaths_bbox([r]) for r in rest),
                         [(0.0, 0.0, 45.0, 50.0), (55.0, 0.0, 100.0, 50.0)])
        self.assertIsNone(geometry.erase_subpaths(sq, [(200, 200)], 10))
        self.assertEqual(geometry.erase_subpaths(sq, [(50, 25)], 500), [])
        mixed = sq + model.line_subpaths(0, 80, 100, 80)
        rest = geometry.erase_subpaths(mixed, [(50, 75), (50, 85)], 4)
        self.assertEqual(rest[0], sq[0])  # untouched rectangle kept exactly
        self.assertEqual(len(rest), 3)

    def test_distort_presets(self):
        bar = rect_subpaths(0, 0, 100, 20)
        expect = {"arch": (0, -10, 100, 20), "bulge": (0, -5, 100, 25), "pinch": (0, 0, 100, 20),
                  "wave": (0, -5, 100, 25), "perspective": (0, 0, 100, 20)}
        for style, want in expect.items():
            out = geometry.distort_subpaths(bar, style, 0.5)
            got = subpaths_bbox(out)
            for g, w in zip(got, want):
                self.assertAlmostEqual(g, w, delta=0.3, msg=style)
        # perspective narrows the top edge
        top = [n for n in geometry.distort_subpaths(bar, "perspective", 0.5)[0]["nodes"]
               if abs(n["y"]) < 1e-9]
        self.assertAlmostEqual(min(n["x"] for n in top), 25, delta=0.01)
        # a shared envelope bends separate shapes as one
        left = geometry.distort_subpaths(rect_subpaths(0, 0, 10, 20), "arch", 0.5,
                                         bbox=(0, 0, 100, 20))
        self.assertGreater(subpaths_bbox(left)[1], -5)  # near the end: barely raised
        self.assertEqual(geometry.distort_subpaths(bar, "arch", 0), bar)

    def test_stripes_and_rhinestones(self):
        sq = rect_subpaths(0, 0, 100, 50)
        flat = geometry.stripe_subpaths(sq, 5, 5, 0)
        self.assertEqual(len(flat), 5)
        self.assertAlmostEqual(self._area(flat), 2500, delta=0.5)
        turned = geometry.stripe_subpaths(sq, 5, 5, 45)
        self.assertAlmostEqual(self._area(turned), 2500, delta=60)
        self.assertEqual(geometry.stripe_subpaths(sq, 5, 0, 0), geometry.geometry_to_subpaths(
            geometry.evenodd_geometry(sq)))
        self.assertEqual(geometry.stripe_subpaths(model.line_subpaths(0, 0, 9, 9), 1, 1), [])
        circle = ellipse_subpaths(50, 50, 30, 30)
        for mode in ("outline", "fill", "both"):
            pts = geometry.rhinestone_centers(circle, 2.8, 0.5, mode)
            self.assertGreater(len(pts), 20, mode)
            closest = min(math.dist(a, b) for i, a in enumerate(pts) for b in pts[i + 1:])
            self.assertGreaterEqual(closest, 3.3 - 1e-6, mode)
            self.assertLessEqual(max(math.dist(p, (50, 50)) for p in pts), 30 - 1.4 + 0.05)
        ring = geometry.rhinestone_centers(circle, 2.8, 0.5, "outline")
        self.assertTrue(all(abs(math.dist(p, (50, 50)) - 28.6) < 0.05 for p in ring))

    def _letters(self):
        return [rect_shape(10, 10, 20, 10), rect_shape(40, 10, 20, 10),
                rect_shape(10, 30, 20, 10), rect_shape(40, 30, 20, 10)]

    def test_weed_border_and_lines(self):
        shapes = self._letters()
        page = {"w": 200, "h": 200}
        tp = cutters.build_toolpath(shapes, page, {
            "weed_border": True, "weed_margin": 4, "weed_lines_h": True, "weed_lines_v": True})
        weeds = [c for c in tp["contours"] if c.get("weed")]
        art = [c for c in tp["contours"] if not c.get("weed")]
        self.assertEqual(len(art), 4)
        # weeding is cut after the artwork
        self.assertTrue(all(c["order"] > a["order"] for c in weeds for a in art))
        border = [c for c in weeds if c["closed"]]
        self.assertEqual(len(border), 1)
        xs = [p[0] for p in border[0]["points"]]
        ys = [p[1] for p in border[0]["points"]]
        self.assertEqual((min(xs), min(ys), max(xs), max(ys)), (6, 6, 64, 44))
        lines = [c for c in weeds if not c["closed"]]
        horizontal = [c for c in lines if c["points"][0][1] == c["points"][1][1]]
        vertical = [c for c in lines if c["points"][0][0] == c["points"][1][0]]
        self.assertEqual([c["points"][0][1] for c in horizontal], [25.0])
        self.assertEqual([c["points"][0][0] for c in vertical], [35.0])
        self.assertEqual(sorted(p[0] for p in horizontal[0]["points"]), [6, 64])
        # a bar spanning both columns blocks the vertical line
        tp = cutters.build_toolpath(shapes + [rect_shape(10, 50, 50, 5)], page,
                                    {"weed_lines_v": True})
        self.assertFalse([c for c in tp["contours"] if c.get("weed")])
        # per colour pass when separating colours
        red = [rect_shape(10, 10, 10, 10, fill="#ff0000"), rect_shape(100, 100, 10, 10, fill="#0000ff")]
        tp = cutters.build_toolpath(red, page, {"weed_border": True, "weed_margin": 2,
                                                "by_color": True})
        borders = [c for c in tp["contours"] if c.get("weed")]
        self.assertEqual(len(borders), 2)
        self.assertEqual({c["color"] for c in borders}, {"#ff0000", "#0000ff"})
        out = cutters.generate_output(tp, page, {"weed_border": True, "by_color": True})
        self.assertIn("SP2;", out)

    def test_multi_pass_cutting_repeats_each_contour(self):
        shapes = [rect_shape(10, 10, 20, 10),
                  make_shape(subpaths=model.line_subpaths(50, 50, 80, 50), fill=None,
                             stroke="#000000")]
        page = {"w": 200, "h": 200}
        one = cutters.build_toolpath(shapes, page)
        three = cutters.build_toolpath(shapes, page, {"cut_passes": 3})
        self.assertEqual(three["stats"]["contours"], 6)
        self.assertAlmostEqual(three["stats"]["cut_length_mm"],
                               one["stats"]["cut_length_mm"] * 3, places=2)
        self.assertAlmostEqual(three["stats"]["travel_length_mm"],
                               one["stats"]["travel_length_mm"], places=2)
        reps = [c.get("repeat", 1) for c in three["contours"]]
        self.assertEqual(reps, [1, 2, 3, 1, 2, 3])
        line_passes = [c["points"] for c in three["contours"] if not c["closed"]]
        self.assertEqual(line_passes[1], list(reversed(line_passes[0])))  # back and forth
        out = cutters.generate_output(three, page, {"cut_passes": 3})
        self.assertEqual(out.count("PD"), 6)
        # nonsense values fall back safely
        self.assertEqual(cutters.build_toolpath(shapes, page, {"cut_passes": "x"})
                         ["stats"]["contours"], 2)

    def test_blade_offset_compensation(self):
        path = cutters.blade_offset_path([[0, 0], [10, 0], [10, 10]], False, 0.25)
        self.assertEqual(path[0], [0.25, 0.0])
        self.assertEqual(path[1], [10.25, 0.0])
        self.assertEqual(path[-1], [10.0, 10.25])
        corner = path[2:-1]
        self.assertTrue(all(abs(math.dist(p, (10, 0)) - 0.25) < 1e-9 for p in corner))
        self.assertEqual(corner[-1], [10.0, 0.25])
        # gentle bends get no swivel arc
        smooth = cutters.blade_offset_path([[0, 0], [10, 0], [20, 0.5]], False, 0.25)
        self.assertEqual(len(smooth), 3)
        # closed contours end turned back to the first direction
        sq = cutters.blade_offset_path([[0, 0], [10, 0], [10, 10], [0, 10]], True, 0.25)
        self.assertEqual(sq[-1], [0.25, 0.0])
        self.assertEqual(cutters.blade_offset_path([[0, 0], [5, 0]], False, 0),
                         [[0, 0], [5, 0]])
        shapes = [rect_shape(10, 10, 20, 10)]
        page = {"w": 100, "h": 100}
        tp = cutters.build_toolpath(shapes, page)
        plain = cutters.generate_output(tp, page, {})
        comp = cutters.generate_output(tp, page, {"blade_offset": 0.25})
        self.assertGreater(comp.count(","), plain.count(",") + 10)
        gcode = cutters.generate_output(tp, page, {"profile": "gcode", "blade_offset": 0.5})
        self.assertGreater(gcode.count("G1 X"), 8)

    def test_new_cut_settings_persist_in_preferences(self):
        from plexisign import preferences
        for key in ("weed_border", "weed_margin", "weed_lines_h", "weed_lines_v", "cut_passes",
                    "blade_offset", "tile_enabled", "tile_overlap"):
            self.assertIn(key, preferences.PERSISTENT_SETTINGS_KEYS)
            self.assertIn(key, model.DEFAULT_SETTINGS)
            self.assertIn(key, cutters.DEFAULT_SETTINGS)


class TilingTests(unittest.TestCase):
    """Splitting jobs wider than the media into overlapping panels."""

    PAGE = {"w": 600, "h": 600}
    MEDIA = {"media_w": 300, "media_h": 3000, "media_margin_left": 0,
             "media_margin_right": 0}

    def test_tile_rects_cover_bbox_with_overlap(self):
        rects = cutters.tile_rects((0, 0, 500, 100), 200, 0, 20)
        self.assertEqual([r[2] for r in rects],
                         [(0, 0, 200, 100), (180, 0, 380, 100), (360, 0, 500, 100)])
        self.assertEqual([(r[0], r[1]) for r in rects], [(0, 0), (0, 1), (0, 2)])
        grid = cutters.tile_rects((0, 0, 300, 300), 200, 200, 0)
        self.assertEqual(len(grid), 4)
        self.assertEqual(cutters.tile_rects((0, 0, 50, 50), 200, 0, 10),
                         [(0, 0, (0, 0, 50, 50))])

    def test_clip_contour_cuts_closed_shapes_at_the_seam(self):
        sq = {"points": [[0, 0], [100, 0], [100, 50], [0, 50]], "closed": True, "color": "#000"}
        self.assertEqual(cutters.clip_contour(sq, (-1, -1, 200, 200)), [sq])
        self.assertEqual(cutters.clip_contour(sq, (150, 0, 200, 50)), [])
        left = cutters.clip_contour(sq, (0, 0, 60, 50))
        self.assertEqual(len(left), 1)  # the seam start joins into one piece
        self.assertFalse(left[0]["closed"])
        xs = [p[0] for p in left[0]["points"]]
        self.assertEqual((min(xs), max(xs)), (0.0, 60.0))
        self.assertAlmostEqual(geometry.arc_length(left[0]["points"], False), 60 + 50 + 60,
                               places=6)

    def _job(self, **extra):
        shapes = [rect_shape(10, 10, 500, 100), make_shape(subpaths=ellipse_subpaths(300, 60, 30, 30))]
        settings = {**self.MEDIA, "tile_enabled": True, "tile_overlap": 10, **extra}
        return shapes, settings, cutters.build_preview(shapes, self.PAGE, settings)

    def test_stacked_panels_fit_the_media(self):
        _, settings, pv = self._job()
        tp = pv["toolpath"]
        self.assertEqual(len(tp["tiles"]), 2)
        self.assertEqual(pv["stats"]["tiles"], 2)
        self.assertTrue(pv["fits"])
        bb = tp["job"]["all_bbox"]
        self.assertLessEqual(bb[2], 300 + 1e-6)
        # panels go down the roll with the gap between them
        p1, p2 = (t["placed"] for t in tp["tiles"])
        self.assertAlmostEqual(p2[1] - p1[3], 20.0, places=6)
        borders = [c for c in tp["contours"] if c.get("tile_border")]
        self.assertEqual(len(borders), 2)
        # the panels overlap by 10 mm in the artwork
        r1, r2 = (t["rect"] for t in tp["tiles"])
        self.assertAlmostEqual(r1[2] - r2[0], 10.0, places=6)
        # the ellipse straddling the seam is in both panels as open pieces
        ell = [c for c in tp["contours"] if not c.get("tile_border") and len(c["points"]) > 8]
        self.assertEqual({c["tile"] for c in ell}, {1, 2})
        self.assertTrue(all(not c["closed"] for c in ell))
        out = cutters.generate_output(tp, self.PAGE, settings)
        self.assertEqual(out.count("PD"), len(tp["contours"]))

    def test_single_panel_mode_and_options(self):
        _, _, pv = self._job(tile_mode="single", tile_index=2, tile_border=False)
        tp = pv["toolpath"]
        self.assertEqual(len(tp["tiles"]), 2)
        self.assertTrue(all(c["tile"] == 2 for c in tp["contours"]))
        self.assertFalse([c for c in tp["contours"] if c.get("tile_border")])
        self.assertAlmostEqual(tp["job"]["all_bbox"][0], 0.0, places=6)
        # panel length limit makes a grid; disabled tiling is unchanged
        _, _, grid = self._job(tile_w=200, tile_h=60)
        self.assertEqual({(t["row"], t["col"]) for t in grid["toolpath"]["tiles"]},
                         {(r, c) for r in (1, 2, 3) for c in (1, 2, 3)})
        shapes, settings, _ = self._job()
        plain = cutters.build_preview(shapes, self.PAGE, {**settings, "tile_enabled": False})
        self.assertEqual(plain["toolpath"]["tiles"], [])
        self.assertFalse(plain["fits"])  # 500 mm job on 300 mm media


class NestingTests(unittest.TestCase):
    def _rects(self, sizes, placements):
        out = []
        for (w, h), (x, y, rot) in zip(sizes, placements):
            if rot:
                w, h = h, w
            out.append((x, y, x + w, y + h))
        return out

    def test_packs_without_overlap_inside_the_width(self):
        from plexisign import nesting
        import random
        rnd = random.Random(7)
        sizes = [(rnd.uniform(5, 90), rnd.uniform(5, 70)) for _ in range(40)]
        for rotate in (False, True):
            placements, length = nesting.nest_rects(sizes, 300, 3, rotate)
            rects = self._rects(sizes, placements)
            for i, a in enumerate(rects):
                self.assertGreaterEqual(a[0], 3 - 1e-6)
                self.assertGreaterEqual(a[1], 3 - 1e-6)
                self.assertLessEqual(a[2], 297 + 1e-6)
                self.assertLessEqual(a[3], length - 3 + 1e-6)
                for b in rects[i + 1:]:
                    apart = (a[2] + 3 <= b[0] + 1e-6 or b[2] + 3 <= a[0] + 1e-6
                             or a[3] + 3 <= b[1] + 1e-6 or b[3] + 3 <= a[1] + 1e-6)
                    self.assertTrue(apart, (a, b))
            area = sum(w * h for w, h in sizes)
            self.assertGreater(area / (300 * length), 0.6)

    def test_rotation_helps_tall_items_and_oversize_is_kept(self):
        from plexisign import nesting
        sizes = [(20, 95)] * 4
        flat, l1 = nesting.nest_rects(sizes, 100, 0, False)
        turned, l2 = nesting.nest_rects(sizes, 100, 0, True)
        self.assertLess(l2, l1)
        self.assertTrue(all(p[2] for p in turned))
        placements, length = nesting.nest_rects([(500, 20), (10, 10)], 300, 2)
        self.assertEqual(placements[0], (2.0, 2.0, False))
        self.assertGreaterEqual(placements[1][1], 22.0)


class ParagraphTextTests(unittest.TestCase):
    """Alignment, block (wrapped) text and vertical text."""

    def setUp(self):
        from plexisign import textpath
        self.tp = textpath
        self.font = fonts.list_fonts()[0]["id"]

    def _shape(self, text, **kw):
        sh = make_text_shape(text, self.font, 10, 0, 0, [])
        sh.update(kw)
        return sh

    def test_plain_text_is_unchanged(self):
        sh = self._shape("AB\nC")
        self.assertEqual(self.tp.straight_text_subpaths(sh),
                         fonts.outline_text("AB\nC", self.font, 10))

    def test_measure_and_wrap(self):
        w = fonts.measure_line("HELLO", self.font, 10)
        layout = fonts.layout_glyphs("HELLO", self.font, 10)
        self.assertAlmostEqual(w, layout["lines"][0]["width"], places=6)
        self.assertEqual(fonts.measure_line("", self.font, 10), 0.0)
        lines = self.tp.wrap_text("aa aa aa aa aa", self.font, 10,
                                  block_width=fonts.measure_line("aa aa", self.font, 10) + 0.1)
        self.assertEqual(lines, [("aa aa", False), ("aa aa", False), ("aa", True)])
        self.assertEqual(self.tp.wrap_text("a\nb", self.font, 10),
                         [("a", True), ("b", True)])
        self.assertEqual(self.tp.wrap_text("unbreakable", self.font, 10, block_width=1),
                         [("unbreakable", True)])

    def test_alignment_and_justify(self):
        text = "WIDE LINE\nI"
        boxes = {}
        for align in ("left", "center", "right"):
            subs = self.tp.straight_text_subpaths(self._shape(text, align=align))
            short = [s for s in subs if subpaths_bbox([s])[3] > 6]  # second line (baseline 12)
            boxes[align] = subpaths_bbox(short)
        full = subpaths_bbox(self.tp.straight_text_subpaths(self._shape(text)))
        self.assertAlmostEqual(boxes["left"][0], full[0], delta=1.5)
        self.assertGreater(boxes["center"][0], boxes["left"][0] + 5)
        self.assertGreater(boxes["right"][0], boxes["center"][0] + 5)
        # justify stretches every wrapped line except the last to the block width
        block = 60.0
        sh = self._shape("aa bb cc dd ee ff gg hh", align="justify", block_width=block)
        lines = self.tp.wrap_text(sh["text"], self.font, 10, block_width=block)
        self.assertGreater(len(lines), 1)
        subs = self.tp.straight_text_subpaths(sh)
        first = [s for s in subs if subpaths_bbox([s])[3] < 2]
        self.assertAlmostEqual(subpaths_bbox(first)[2], block, delta=1.0)

    def test_manual_kerning(self):
        plain = fonts.layout_glyphs("ABC", self.font, 10)
        kerned = fonts.layout_glyphs("ABC", self.font, 10, kerning={0: 2.5})
        g0, g1 = plain["lines"][0]["glyphs"], kerned["lines"][0]["glyphs"]
        self.assertEqual([g["index"] for g in g1], [0, 1, 2])
        self.assertAlmostEqual(g1[0]["x"], g0[0]["x"])
        self.assertAlmostEqual(g1[1]["x"], g0[1]["x"] + 2.5)
        self.assertAlmostEqual(g1[2]["x"], g0[2]["x"] + 2.5)
        self.assertAlmostEqual(kerned["lines"][0]["width"], plain["lines"][0]["width"] + 2.5)
        # second line indices continue after the newline
        two = fonts.layout_glyphs("AB\nCD", self.font, 10)
        self.assertEqual([g["index"] for g in two["lines"][1]["glyphs"]], [3, 4])
        sh = self._shape("ABC", kerning={"1": 4.0})
        self.assertEqual(self.tp.text_kerning(sh), {1: 4.0})
        base = subpaths_bbox(self.tp.straight_text_subpaths(self._shape("ABC")))
        wide = subpaths_bbox(self.tp.straight_text_subpaths(sh))
        self.assertAlmostEqual(wide[2] - base[2], 4.0, delta=0.01)
        pos = self.tp.glyph_positions(sh)
        self.assertEqual([p["index"] for p in pos], [0, 1, 2])
        self.assertAlmostEqual(pos[2]["x"] - pos[1]["x"],
                               (g0[2]["x"] + g0[2]["advance"] / 2) - (g0[1]["x"] + g0[1]["advance"] / 2)
                               + 4.0, delta=1e-6)
        # not offered for vertical / block / path text
        self.assertEqual(self.tp.glyph_positions(self._shape("AB", vertical=True)), [])
        self.assertEqual(self.tp.glyph_positions(self._shape("AB", block_width=50)), [])

    def test_vertical_text_stacks_down(self):
        sh = self._shape("ABC", vertical=True)
        subs = self.tp.straight_text_subpaths(sh)
        bb = subpaths_bbox(subs)
        self.assertGreater(bb[3] - bb[1], 2.5 * (bb[2] - bb[0]))
        self.assertLess(bb[2] - bb[0], 10)


class ImportTests(unittest.TestCase):
    """Reading DXF, PDF / AI and EPS files (the formats PlexiSign exports)."""

    def _doc(self):
        doc = new_document(300, 200)
        doc["shapes"] = [
            make_shape(subpaths=rect_subpaths(20, 30, 100, 50), fill="#ff0000",
                       stroke="#0000ff", stroke_width=1.0),
            make_shape(subpaths=ellipse_subpaths(200, 100, 40, 30), fill="#00aa00",
                       stroke=None, stroke_width=0.0),
            make_shape(subpaths=model.line_subpaths(10, 180, 290, 150), fill=None,
                       stroke="#000000", stroke_width=0.5),
        ]
        return doc

    def _summary(self, shapes):
        return [(s["fill"], s["stroke"], round(float(s.get("stroke_width") or 0), 2),
                 tuple(round(v, 2) for v in subpaths_bbox(s["subpaths"]))) for s in shapes]

    def test_pdf_ai_and_eps_round_trip(self):
        from plexisign import importers
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        doc = self._doc()
        want = self._summary(doc["shapes"])
        for name, res in (("pdf", importers.parse_pdf(formats.export_pdf(doc))),
                          ("ai", importers.parse_pdf(formats.export_ai(doc))),
                          ("eps", importers.parse_eps(formats.export_eps(doc).encode()))):
            self.assertEqual(self._summary(res["shapes"]), want, name)
            self.assertAlmostEqual(res["page"]["w"], 300, delta=0.5, msg=name)
            self.assertAlmostEqual(res["page"]["h"], 200, delta=0.5, msg=name)
            self.assertEqual(res["notes"], [], name)

    def test_dxf_round_trip_and_islands(self):
        from plexisign import importers
        doc = self._doc()
        f = fonts.list_fonts()[0]["id"]
        doc["shapes"].append(make_shape(subpaths=model.translate_subpaths(
            fonts.outline_text("O", f, 30), 150, 40)))
        res = importers.parse_dxf(formats.export_dxf(doc), page_h=200)
        boxes = [tuple(round(v, 1) for v in subpaths_bbox(s["subpaths"])) for s in res["shapes"]]
        self.assertIn((20.0, 30.0, 120.0, 80.0), boxes)
        self.assertIn((160.0, 70.0, 240.0, 130.0), boxes)
        self.assertIn((10.0, 150.0, 290.0, 180.0), boxes)
        letter = [s for s in res["shapes"] if len(s["subpaths"]) == 2]
        self.assertEqual(len(letter), 1)  # the O keeps its hole in one shape
        lines = [s for s in res["shapes"] if s["fill"] is None]
        self.assertEqual(len(lines), 1)

    def test_dxf_entities_units_and_blocks(self):
        from plexisign import importers
        dxf = "\n".join([
            "0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", "1", "0", "ENDSEC",
            "0", "SECTION", "2", "BLOCKS",
            "0", "BLOCK", "2", "SQ", "10", "0", "20", "0",
            "0", "LWPOLYLINE", "8", "B", "90", "4", "70", "1",
            "10", "0", "20", "0", "10", "1", "20", "0", "10", "1", "20", "1", "10", "0", "20", "1",
            "0", "ENDBLK", "0", "ENDSEC",
            "0", "SECTION", "2", "ENTITIES",
            "0", "CIRCLE", "8", "L1", "62", "1", "10", "2", "20", "2", "40", "1",
            "0", "ARC", "8", "L1", "10", "5", "20", "2", "40", "1", "50", "0", "51", "180",
            "0", "LWPOLYLINE", "8", "L2", "90", "2", "70", "0",
            "10", "0", "20", "5", "42", "1", "10", "2", "20", "5",
            "0", "INSERT", "2", "SQ", "10", "6", "20", "6", "41", "2", "42", "2",
            "0", "TEXT", "8", "L1", "1", "hello",
            "0", "ENDSEC", "0", "EOF", ""])
        res = importers.parse_dxf(dxf, page_h=300)
        by = {}
        for s in res["shapes"]:
            by.setdefault(s["name"], []).append(s)
        circle = by["DXF L1"][0]
        self.assertEqual(circle["fill"], "#ff0000")
        cb = subpaths_bbox(circle["subpaths"])
        self.assertAlmostEqual(cb[2] - cb[0], 50.8, delta=0.1)       # inches -> mm
        self.assertAlmostEqual(cb[3], 300 - 25.4, delta=0.1)          # y flipped
        arc = by["DXF L1 (lines)"][0]
        ab = subpaths_bbox(arc["subpaths"])
        self.assertAlmostEqual(ab[1], 300 - 3 * 25.4, delta=0.1)      # arc top at y = 3 in
        bulge = by["DXF L2 (lines)"][0]
        bb = subpaths_bbox(bulge["subpaths"])
        self.assertAlmostEqual(bb[3] - bb[1], 25.4, delta=0.2)        # semicircle, r = 1 in
        sq = by["DXF B"][0]
        self.assertEqual(tuple(round(v, 1) for v in subpaths_bbox(sq["subpaths"])),
                         tuple(round(v, 1) for v in (152.4, 300 - 8 * 25.4, 203.2,
                                                     300 - 6 * 25.4)))
        self.assertIn("text", res["notes"][0])
        with self.assertRaises(importers.ImportError_):
            importers.parse_dxf("", 100)

    def test_eps_with_procedure_prolog(self):
        from plexisign import importers
        eps = b"""%!PS-Adobe-3.0 EPSF-3.0
%%BoundingBox: 0 0 200 100
/m { moveto } bind def /l { lineto } bind def /h { closepath } bind def
/re { exch dup neg 3 1 roll 5 3 roll moveto 0 rlineto 0 exch rlineto 0 rlineto closepath } bind def
/rg { setrgbcolor } bind def /f { fill } bind def /S { stroke } bind def
/cm { 6 array astore concat } bind def
gsave 1 0 0 rg 10 10 50 20 re f grestore
0 0 1 rg 2 setlinewidth 100 10 m 150 90 l S
1 0 0 1 10 0 cm 0 1 0 rg 0 50 20 20 re f
/Helvetica findfont 12 scalefont setfont 10 10 moveto (hi) show
showpage
%%EOF
"""
        res = importers.parse_eps(eps)
        shapes = res["shapes"]
        self.assertEqual(len(shapes), 3)
        red, line, green = shapes
        self.assertEqual(red["fill"], "#ff0000")
        pt = 25.4 / 72
        self.assertEqual(tuple(round(v, 2) for v in subpaths_bbox(red["subpaths"])),
                         tuple(round(v, 2) for v in (10 * pt, 70 * pt, 60 * pt, 90 * pt)))
        self.assertEqual(line["stroke"], "#0000ff")
        self.assertAlmostEqual(line["stroke_width"], 2 * pt, places=6)
        self.assertAlmostEqual(subpaths_bbox(green["subpaths"])[0], 10 * pt, places=6)
        self.assertIn("text", res["notes"][0])
        self.assertAlmostEqual(res["page"]["w"], 200 * pt)
        with self.assertRaises(importers.ImportError_):
            importers.parse_eps(b"not postscript")

    def test_fill_and_stroke_of_one_outline_merge(self):
        from plexisign import importers
        p = importers._PathPainter(lambda x, y: (x, y))

        def square(order):
            pts = [(0, 0), (10, 0), (10, 10), (0, 10)]
            pts = [pts[i] for i in order]
            p.move(*pts[0])
            for q in pts[1:]:
                p.line(*q)
        square([0, 1, 2, 3])
        p.paint("#ff0000")            # fill closes implicitly
        square([2, 1, 0, 3])          # stroked from another corner, other direction
        p.close()
        p.paint(None, "#0000ff", 0.5)
        self.assertEqual(len(p.shapes), 1)
        self.assertEqual((p.shapes[0]["fill"], p.shapes[0]["stroke"]), ("#ff0000", "#0000ff"))
        square([0, 1, 2, 3])
        p.paint(None, "#00ff00", 0.5)  # open stroke on its own stays separate
        self.assertEqual(len(p.shapes), 2)

    def test_ghostscript_fallback_for_complex_postscript(self):
        import shutil
        import subprocess
        import tempfile
        from plexisign import importers
        if not shutil.which("gs"):
            self.skipTest("Ghostscript is not installed")
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        doc = self._doc()
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "in.pdf")
            out = os.path.join(td, "complex.eps")
            formats.export_pdf(doc, src)
            subprocess.run(["gs", "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-sDEVICE=eps2write",
                            "-sOutputFile=" + out, src], check=True, timeout=60)
            with open(out, "rb") as fh:
                self.assertEqual(importers.parse_eps(fh.read())["shapes"], [])  # too complex
            res = importers.load_vector_file(out)
            self.assertIn("Converted with Ghostscript.", res["notes"])
            self.assertEqual([(s["fill"], s["stroke"]) for s in res["shapes"]],
                             [("#ff0000", "#0000ff"), ("#00aa00", None), (None, "#000000")])

    def test_pdf_compressed_forms_and_object_streams(self):
        import zlib
        from plexisign import importers
        content = zlib.compress(b"q 1 0 0 rg 10 10 100 50 re f Q /Fm1 Do BT /F1 12 Tf ET")
        form = b"0 0 1 RG 3 w 0 0 m 50 0 l S"
        objstm_body = b"5 0 << /XObject << /Fm1 6 0 R >> >>"
        pdf = (b"%PDF-1.5\n"
               b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
               b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 /MediaBox [0 0 200 200] >> endobj\n"
               b"3 0 obj << /Type /Page /Parent 2 0 R /Contents 4 0 R "
               b"/Resources 5 0 R >> endobj\n"
               b"4 0 obj << /Length " + str(len(content)).encode() + b" /Filter /FlateDecode >>\n"
               b"stream\n" + content + b"\nendstream endobj\n"
               b"6 0 obj << /Type /XObject /Subtype /Form /Matrix [1 0 0 1 20 100] /Length "
               + str(len(form)).encode() + b" >>\nstream\n" + form + b"\nendstream endobj\n"
               b"7 0 obj << /Type /ObjStm /N 1 /First 4 /Length "
               + str(len(objstm_body)).encode() + b" >>\nstream\n" + objstm_body
               + b"\nendstream endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n")
        res = importers.parse_pdf(pdf)
        pt = 25.4 / 72
        self.assertEqual(len(res["shapes"]), 2)
        rect, line = res["shapes"]
        self.assertEqual(rect["fill"], "#ff0000")
        self.assertEqual(tuple(round(v, 3) for v in subpaths_bbox(rect["subpaths"])),
                         tuple(round(v, 3) for v in (10 * pt, 140 * pt, 110 * pt, 190 * pt)))
        self.assertEqual(line["stroke"], "#0000ff")
        self.assertEqual(tuple(round(v, 3) for v in subpaths_bbox(line["subpaths"])),
                         tuple(round(v, 3) for v in (20 * pt, 100 * pt, 70 * pt, 100 * pt)))
        self.assertIn("text", res["notes"][0])
        with self.assertRaises(importers.ImportError_):
            importers.parse_pdf(b"hello")


class PathEditTests(unittest.TestCase):
    """Point editing behind the Path Edit tools (plexisign.pathedit)."""

    def setUp(self):
        from plexisign import pathedit
        self.pe = pathedit

    def poly(self, pts, closed=False):
        return model.subpath_from_points(pts, closed)

    def test_point_types(self):
        sub = self.poly([(0, 0), (10, 0), (20, 0)])
        nd = sub["nodes"][1]
        self.pe.set_point_type(sub, 1, "symmetric")
        self.assertEqual(self.pe.point_type(nd), "symmetric")
        self.assertAlmostEqual(nd["x"] - nd["ix"], nd["ox"] - nd["x"])
        nd["ox"] = 18.0  # make the handles unequal, then Smooth keeps the lengths
        nd["ix"], nd["iy"] = 9.0, -1.0
        self.pe.set_point_type(sub, 1, "smooth")
        self.assertEqual(self.pe.point_type(nd), "smooth")
        a = (nd["x"] - nd["ix"], nd["y"] - nd["iy"])
        b = (nd["ox"] - nd["x"], nd["oy"] - nd["y"])
        self.assertAlmostEqual(a[0] * b[1] - a[1] * b[0], 0.0, places=9)  # collinear
        self.assertNotAlmostEqual(math.hypot(*a), math.hypot(*b))
        self.pe.set_point_type(sub, 1, "cusp")
        self.assertEqual(self.pe.point_type(nd), "cusp")

    def test_segments_line_curve_and_selection(self):
        sub = self.poly([(0, 0), (10, 0), (20, 0), (30, 0)])
        self.assertEqual(self.pe.segment_indices(sub, [1, 2]), [1])
        self.assertEqual(self.pe.segment_indices(sub, [1]), [0, 1])
        self.pe.segment_to_curve(sub, 1)
        self.assertAlmostEqual(sub["nodes"][1]["ox"], 10 + 10 / 3)
        self.pe.segment_to_line(sub, 1)
        self.assertEqual(sub["nodes"][1]["ox"], 10.0)

    def test_start_break_and_join(self):
        ring = self.poly([(0, 0), (10, 0), (10, 10), (0, 10)], closed=True)
        self.pe.set_start(ring, 2)
        self.assertEqual((ring["nodes"][0]["x"], ring["nodes"][0]["y"]), (10, 10))
        line = self.poly([(0, 0), (5, 0), (9, 0)])
        self.assertTrue(self.pe.set_start(line, 2))
        self.assertEqual(line["nodes"][0]["x"], 9)
        self.assertFalse(self.pe.set_start(self.poly([(0, 0), (5, 0), (9, 0)]), 1))
        opened = self.pe.break_at(self.poly([(0, 0), (10, 0), (10, 10), (0, 10)], True), [1])
        self.assertEqual(len(opened), 1)
        self.assertFalse(opened[0]["closed"])
        self.assertEqual(len(opened[0]["nodes"]), 5)
        self.assertEqual((opened[0]["nodes"][0]["x"], opened[0]["nodes"][-1]["x"]), (10, 10))
        two = self.pe.break_at(self.poly([(0, 0), (5, 0), (10, 0), (15, 0)]), [2])
        self.assertEqual([len(p["nodes"]) for p in two], [3, 2])
        a = self.poly([(0, 0), (10, 0)])
        b = self.poly([(10, 0), (10, 10)])
        joined = self.pe.join_ends(a, "end", b, "start")
        self.assertEqual([(n["x"], n["y"]) for n in joined["nodes"]], [(0, 0), (10, 0), (10, 10)])
        gap = self.pe.join_ends(self.poly([(0, 0), (10, 0)]), "start",
                                self.poly([(20, 0), (30, 0)]), "start")
        self.assertEqual([n["x"] for n in gap["nodes"]], [10, 0, 20, 30])
        u = self.poly([(0, 0), (10, 0), (10, 10), (0, 0.001)])
        self.assertTrue(self.pe.join_ends(u, "start", u, "end")["closed"])

    def test_spans_curves_and_arcs(self):
        pe = self.pe
        ring = self.poly([(0, 0), (10, 0), (10, 10), (0, 10)], closed=True)
        self.assertEqual(pe.span(ring, 3, 1), (3, 1, [0]))       # shorter way round
        self.assertEqual(pe.span(self.poly([(0, 0), (1, 0), (2, 0)]), 2, 0), (0, 2, [1]))
        zig = self.poly([(0, 0), (10, 8), (20, 10), (30, 8), (40, 0)])
        self.assertTrue(pe.fit_curve_span(zig, 0, 4))
        self.assertEqual(len(zig["nodes"]), 2)
        mid = pe.span_points(zig, 0, 1)[12]
        self.assertAlmostEqual(mid[1], 10, delta=1.5)               # follows the old shape
        arc = self.poly([(0, 0), (10, 8), (20, 10), (30, 8), (40, 0)])
        self.assertTrue(pe.three_point_arc_span(arc, 0, 4))
        pts = pe.span_points(arc, 0, len(arc["nodes"]) - 1)
        ys = [q[1] for q in pts]
        self.assertAlmostEqual(max(ys), 10, delta=0.05)
        circ = pe._arc_through((0, 0), (20, 10), (40, 0))
        for q in pts:
            self.assertAlmostEqual(math.dist(q, circ[:2]), circ[2], delta=0.02)
        sm = self.poly([(-10, 0), (0, 0), (5, -8), (10, -10)])
        self.assertTrue(pe.smooth_arc_span(sm, 1, 3))
        start = sm["nodes"][1]
        self.assertAlmostEqual(start["oy"] - start["y"], 0, places=6)  # leaves along the path
        self.assertGreater(start["ox"] - start["x"], 0)
        self.assertEqual((sm["nodes"][-1]["x"], sm["nodes"][-1]["y"]), (10, -10))
        self.assertFalse(pe.smooth_arc_span(self.poly([(-10, 0), (0, 0), (10, 0)]), 1, 2))
        seg = self.poly([(0, 0), (20, 0)])
        self.assertTrue(pe.make_arc_segment(seg, 0))
        bb = subpaths_bbox([seg])
        self.assertAlmostEqual(bb[1], -10, places=3)                # half circle, r = 10
        self.assertAlmostEqual(bb[3], 0, places=6)

    def test_arc_depth_and_longer_way_round(self):
        pe = self.pe
        for sag, top, bottom in ((3, -3, 0), (-3, 0, 3), (10, -10, 0), (15, -15, 0)):
            seg = self.poly([(0, 0), (20, 0)])
            self.assertTrue(pe.make_arc_segment(seg, 0, sag))
            bb = subpaths_bbox([seg])
            self.assertAlmostEqual(bb[1], top, places=3)
            self.assertAlmostEqual(bb[3], bottom, places=3)
            if sag == 15:
                self.assertLess(bb[0], 0)  # more than a half circle
        flat = self.poly([(0, 0), (20, 0)])
        self.assertTrue(pe.make_arc_segment(flat, 0, 0.001))
        self.assertEqual(len(flat["nodes"]), 2)
        self.assertFalse(pe._has_out(flat["nodes"][0]))
        ring = self.poly([(0, 0), (10, 0), (10, 10), (0, 10), (-5, 5)], closed=True)
        self.assertEqual(pe.span(ring, 0, 2), (0, 2, [1]))
        self.assertEqual(pe.span(ring, 0, 2, longer=True), (2, 0, [3, 4]))
        line = self.poly([(0, 0), (1, 0), (2, 0), (3, 0)])
        self.assertEqual(pe.span(line, 0, 2, longer=True), pe.span(line, 0, 2))
        r1 = self.poly([(0, 0), (10, 0), (10, 10), (0, 10), (-5, 5)], closed=True)
        r2 = self.poly([(0, 0), (10, 0), (10, 10), (0, 10), (-5, 5)], closed=True)
        pe.three_point_arc_span(r1, 0, 2)
        pe.three_point_arc_span(r2, 0, 2, longer=True)
        self.assertNotEqual(subpaths_bbox([r1]), subpaths_bbox([r2]))

    def test_length_angle_and_align_to_line(self):
        pe = self.pe
        sub = self.poly([(0, 0), (10, 0), (20, 5)])
        self.assertEqual(pe.segment_length_angle(sub, 0), (10.0, 0.0))
        self.assertTrue(pe.apply_length_angle(sub, 0, 20, 90))
        self.assertAlmostEqual(sub["nodes"][1]["x"], 0, places=9)
        self.assertAlmostEqual(sub["nodes"][1]["y"], -20, places=9)
        self.assertTrue(pe.apply_length_angle(sub, 0, length=5))
        self.assertAlmostEqual(pe.segment_length_angle(sub, 0)[0], 5)
        self.assertAlmostEqual(pe.segment_length_angle(sub, 0)[1], 90)
        nodes = [model.node(0, 0), model.node(5, 7), model.node(10, 10)]
        self.assertTrue(pe.align_to_line(nodes))
        self.assertAlmostEqual(nodes[1]["x"], nodes[1]["y"], places=9)
        self.assertFalse(pe.align_to_line(nodes[:2]))

    def test_align_straighten_and_corners(self):
        nodes = [model.node(0, 0), model.node(5, 4), model.node(9, 2)]
        self.pe.align_nodes(nodes, "h")
        self.assertEqual({n["y"] for n in nodes}, {2.0})
        sub = self.poly([(0, 0), (5, 0), (10, 0), (10, 10)])
        self.assertEqual(self.pe.straighten(sub), 1)
        self.assertEqual(len(sub["nodes"]), 3)
        sq = self.poly([(0, 0), (20, 0), (20, 20), (0, 20)], closed=True)
        self.assertTrue(self.pe.round_corner(sq, 1, 5))
        self.assertEqual(len(sq["nodes"]), 5)
        bb = subpaths_bbox([sq])
        self.assertEqual(bb, (0.0, 0.0, 20.0, 20.0))
        corner_gap = math.dist((sq["nodes"][1]["x"], sq["nodes"][1]["y"]), (20, 0))
        self.assertAlmostEqual(corner_gap, 5.0, places=6)
        self.assertTrue(self.pe.sharpen_segment(sq, 1))
        self.assertEqual(len(sq["nodes"]), 4)
        self.assertAlmostEqual(sq["nodes"][1]["x"], 20, places=6)
        self.assertAlmostEqual(sq["nodes"][1]["y"], 0, places=6)
        slant = self.poly([(0, 0), (10, 10)])
        self.assertTrue(self.pe.right_angle_segment(slant, 0))
        self.assertEqual([(n["x"], n["y"]) for n in slant["nodes"]], [(0, 0), (10, 0), (10, 10)])
        curvy = self.poly([(0, 0), (10, 5), (20, 0)])
        self.assertEqual(self.pe.smooth_curve(curvy), 1)
        self.assertTrue(curvy["nodes"][1]["s"])
        specks = rect_subpaths(0, 0, 50, 50) + rect_subpaths(60, 60, 0.5, 0.5)
        self.assertEqual(len(self.pe.remove_tiny(specks, 1.0)), 1)


class FlexiTraceTests(unittest.TestCase):
    """Autotrace, Color Trace, Centerline and Picture Cut (plexisign.tracing)."""

    def setUp(self):
        import numpy as np
        from plexisign import tracing
        self.np = np
        self.tr = tracing
        img = np.full((120, 240, 3), 255, dtype=np.uint8)
        img[20:80, 20:80] = (0, 0, 0)            # black square
        img[40:60, 40:60] = (255, 255, 255)      # with a hole
        yy, xx = np.mgrid[0:120, 0:240]
        img[(xx - 160) ** 2 + (yy - 60) ** 2 < 35 ** 2] = (200, 0, 0)   # red disc
        img[100:104, 20:220] = (0, 0, 200)       # thin blue bar
        img[5, 200] = (0, 0, 0)                  # a speck of dust
        self.img = img

    def test_components_and_specks(self):
        np = self.np
        m = np.zeros((10, 10), dtype=bool)
        m[1:3, 1:3] = True
        m[5:9, 5:9] = True
        m[3, 3] = True                           # touches the first block diagonally
        labels, sizes = self.tr.label_components(m)
        self.assertEqual(len(sizes) - 1, 2)
        self.assertEqual(sorted(sizes[1:]), [5, 16])
        m2 = m.copy()
        m2[6, 6] = False                         # pinhole
        cleaned = self.tr.remove_specks(m2, 6)
        self.assertTrue(cleaned[6, 6])           # hole filled
        self.assertFalse(cleaned[1, 1])          # small blob removed

    def test_autotrace_regions_curves_and_corners(self):
        tr = self.tr
        out = tr.autotrace(self.img, threshold=100, noise="less")
        subs = out[0].subpaths
        boxes = sorted(tuple(round(v) for v in subpaths_bbox([s])) for s in subs)
        self.assertIn((20, 20, 79, 79), boxes)   # outer square
        self.assertIn((40, 40, 59, 59), boxes)   # its hole
        self.assertFalse(any(b[0] >= 199 and b[1] <= 6 for b in boxes))  # speck removed
        disc = [s for s in subs if subpaths_bbox([s])[0] > 120]
        self.assertTrue(any(n["s"] for n in disc[0]["nodes"]))           # smooth curve
        square = [s for s in subs if tuple(round(v) for v in subpaths_bbox([s]))
                  == (20, 20, 79, 79)][0]
        self.assertTrue(all(not n["s"] for n in square["nodes"]))        # sharp corners
        one = tr.autotrace(self.img, region=("point", 30, 30), threshold=100)[0].subpaths
        self.assertEqual(len(one), 2)            # the square and its hole only
        inside_hole = tr.autotrace(self.img, region=("point", 50, 50), threshold=100)
        self.assertEqual(len(inside_hole[0].subpaths), 2)
        boxed = tr.autotrace(self.img, region=("rect", 120, 0, 240, 95), threshold=100)
        self.assertEqual(len(boxed[0].subpaths), 1)
        with self.assertRaises(tr.TraceError):
            tr.autotrace(self.img, region=("point", 230, 10))
        light = tr.autotrace(self.img, threshold=100, reverse=True)[0].subpaths
        self.assertGreaterEqual(len(light), 1)

    def test_color_trace_background_toggle_and_merge(self):
        tr = self.tr
        post = tr.posterize(self.img, colors=4, edge_filter="none")
        self.assertEqual(post.palette[post.background], (255, 255, 255))
        outs = tr.color_trace(post, noise="less")
        colors = {o.color for o in outs}
        self.assertEqual(len(outs), 3)           # black, red and blue; no background
        reds = [o for o in outs if o.color.startswith("#c")]
        self.assertEqual(len(reds), 1)
        red_i = post.palette.index(next(c for c in post.palette if c[0] > 150 and c[1] < 50))
        blue_i = post.palette.index(next(c for c in post.palette if c[2] > 150 and c[0] < 50))
        off = tr.color_trace(post, enabled=[i for i in range(len(post.palette)) if i != red_i])
        self.assertEqual(len(off), 2)
        post.mapping[blue_i] = red_i             # merge blue into red
        merged = tr.color_trace(post)
        self.assertEqual(len(merged), 2)
        red_out = [o for o in merged if o.color == tr._hex(post.palette[red_i])][0]
        self.assertGreater(subpaths_bbox(red_out.subpaths)[3], 100)   # now includes the bar
        self.assertTrue(colors)

    def test_centerline_and_outline_wide(self):
        np, tr = self.np, self.tr
        img = np.full((60, 200, 3), 255, dtype=np.uint8)
        img[28:33, 20:180] = 0                   # a 5 px line
        out = tr.centerline_trace(img, threshold=100, min_length=10)
        lines = [o for o in out if not o.filled]
        self.assertEqual(len(lines), 1)
        sub = lines[0].subpaths[0]
        self.assertFalse(sub["closed"])
        ys = [n["y"] for n in sub["nodes"]]
        self.assertTrue(all(abs(y - 30) <= 1.0 for y in ys))
        xs = [n["x"] for n in sub["nodes"]]
        self.assertGreater(max(xs) - min(xs), 140)
        img[5:55, 185:198] = 0                   # a wide blob
        out = tr.centerline_trace(img, threshold=100, outline_wide=True, max_width=8)
        names = [o.name for o in out]
        self.assertIn("Centerline outlines", names)
        self.assertIn("Centerline", names)

    def test_picture_cut_stripes_follow_darkness(self):
        np, tr = self.np, self.tr
        img = np.full((100, 200, 3), 255, dtype=np.uint8)
        img[:, 100:] = 0                         # right half black
        out = tr.picture_cut(img, stripes=10, group=5, enhance=False)
        self.assertEqual(len(out), 2)            # two groups joined by tabs
        from shapely.geometry import box
        g = geometry.evenodd_geometry(out[0].subpaths)
        left = g.intersection(box(10, 0, 90, 100))
        right = g.intersection(box(110, 0, 190, 100))
        self.assertGreater(right.area, left.area * 5)                    # dark = thick
        vert = tr.picture_cut(img, stripes=10, group=10, horizontal=False)
        self.assertEqual(len(vert), 1)
        bb = subpaths_bbox(vert[0].subpaths)
        self.assertLess(bb[1], 0)                # the tab runs along the top edge

    def test_picture_cut_min_width_gap_and_both_tabs(self):
        np, tr = self.np, self.tr
        from shapely.geometry import box
        img = np.full((100, 200, 3), 255, dtype=np.uint8)
        img[:, 100:] = 0
        out = tr.picture_cut(img, stripes=10, group=10, enhance=False, min_width=4, min_gap=4)
        g = geometry.evenodd_geometry(out[0].subpaths)
        # light half: each of the 10 stripes is at least 4 px thick
        self.assertGreaterEqual(g.intersection(box(20, 0, 80, 100)).area, 10 * 4 * 60 * 0.95)
        # dark half: a 4 px gap stays open in each 10 px band
        self.assertLessEqual(g.intersection(box(120, 0, 180, 100)).area, 10 * 6 * 60 * 1.05)
        both = tr.picture_cut(img, stripes=10, group=10, enhance=False, both_tabs=True)
        bb = subpaths_bbox(both[0].subpaths)
        self.assertLess(bb[0], 0)
        self.assertGreater(bb[2], 200)

    def test_picture_cut_patterns(self):
        np, tr = self.np, self.tr
        from shapely.geometry import box
        img = np.full((100, 200, 3), 255, dtype=np.uint8)
        img[:, 100:] = 0
        frame = box(-3, -3, 203, 103)
        for pattern, angle in (("lines", 30), ("waves", 0), ("waves", 60), ("dots", 0),
                               ("dots", 45)):
            out = tr.picture_cut(img, stripes=12, group=4, enhance=False, pattern=pattern,
                                 angle=angle)
            self.assertTrue(out, pattern)
            g = geometry.evenodd_geometry([sp for o in out for sp in o.subpaths])
            self.assertTrue(frame.contains(g), (pattern, angle))      # stays on the picture
            left = g.intersection(box(10, 10, 90, 90)).area
            right = g.intersection(box(110, 10, 190, 90)).area
            self.assertGreater(right, left * 3, (pattern, angle))     # dark = more vinyl
        # stripe groups are each one piece (held by their tab), even at an angle
        for angle in (0, 30, -45, 90):
            out = tr.picture_cut(img, stripes=12, group=4, enhance=False, angle=angle)
            for o in out:
                g = geometry.evenodd_geometry(o.subpaths)
                self.assertEqual(g.geom_type, "Polygon", angle)
        # dots are loose circles: 4 nodes each, sizes follow darkness
        dots = tr.picture_cut(img, stripes=10, enhance=False, pattern="dots", group=100)
        self.assertEqual({len(sp["nodes"]) for sp in dots[0].subpaths}, {4})
        with self.assertRaises(tr.TraceError):
            tr.picture_cut(img, pattern="spirals")

    def test_color_trace_preview_and_recolour(self):
        np, tr = self.np, self.tr
        post = tr.posterize(self.img, 4, "none")
        red = min(range(len(post.palette)), key=lambda i: abs(post.palette[i][0] - 200)
                  + post.palette[i][1] + post.palette[i][2])
        rgba = tr.posterized_rgba(post)
        self.assertEqual(rgba.shape, (120, 240, 4))
        self.assertEqual(rgba[0, 0, 3], 0)                       # background is clear
        self.assertEqual(rgba[60, 160, 3], 255)                  # the disc shows
        off = tr.posterized_rgba(post, [i for i in range(4) if i != red])
        self.assertEqual(off[60, 160, 3], 0)                     # unticked: drops out
        outs = tr.color_trace(post, trace_colors={red: "#00ff00"})
        self.assertIn("#00ff00", [o.color for o in outs])
        self.assertEqual(tr.posterized_rgba(post, None, {red: "#00ff00"})[60, 160, :3].tolist(),
                         [0, 255, 0])

    def test_qimage_and_resolution_helpers(self):
        tr = self.tr
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtGui import QColor, QImage
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        im = QImage(4, 2, QImage.Format_ARGB32)
        im.fill(QColor(0, 0, 0, 0))              # fully transparent -> white
        self.assertTrue((tr.qimage_to_rgb(im) == 255).all())
        self.assertEqual(tr.resolution_factor("1/4", 100, 100), 4)
        self.assertEqual(tr.resolution_factor("optimal", 5000, 100), 8)
        self.assertEqual(tr.downsample(self.img, 2).shape, (60, 120, 3))


class PathTextTests(unittest.TestCase):
    """Text laid out along a path or inside a shape (plexisign.textpath)."""

    CX, CY, R = 100.0, 100.0, 50.0

    def setUp(self):
        from plexisign import textpath
        self.tp = textpath
        self.font = fonts.list_fonts()[0]["id"]
        self.circle = ellipse_subpaths(self.CX, self.CY, self.R, self.R)

    def _text(self, text="HELLO", size=10, **opts):
        sh = make_text_shape(text, self.font, size, 0, 0, [])
        self.tp.attach(sh, opts.pop("guide", self.circle), **opts)
        sh["subpaths"] = self.tp.text_shape_subpaths(sh)
        return sh

    def _radii(self, subs):
        return [math.hypot(nd["x"] - self.CX, nd["y"] - self.CY)
                for sub in subs for nd in sub["nodes"]]

    def test_closed_guides_are_walked_clockwise(self):
        ccw = model.reverse_subpath(self.circle[0])
        for subs in (self.circle, [ccw]):
            pts, closed = self.tp.guide_polyline(subs)
            self.assertTrue(closed)
            self.assertGreater(self.tp._signed_area(pts), 0)

    def test_measure_point_and_projection_round_trip(self):
        pm = self.tp.PathMeasure.from_subpaths(self.circle)
        self.assertAlmostEqual(pm.length, 2 * math.pi * self.R, delta=0.5)
        for frac in (0.1, 0.37, 0.8):
            x, y, tx, ty = pm.point_at(frac * pm.length)
            self.assertAlmostEqual(math.hypot(x - self.CX, y - self.CY), self.R, delta=0.05)
            self.assertAlmostEqual(math.hypot(tx, ty), 1.0, places=6)
            self.assertAlmostEqual(pm.project(x, y), frac * pm.length, delta=0.05)
        # closed paths wrap; open paths extend straight past their ends
        self.assertAlmostEqual(pm.point_at(pm.length + 3)[0], pm.point_at(3)[0], places=6)
        line = self.tp.PathMeasure.from_subpaths(model.line_subpaths(0, 0, 10, 0))
        self.assertEqual(line.point_at(15)[:2], (15.0, 0.0))
        self.assertEqual(line.point_at(-5)[:2], (-5.0, 0.0))

    def test_outside_inside_and_flip_place_text_on_the_right_side(self):
        tol = 0.6
        top = self._text(side="outside")  # default start: top of the circle
        r = self._radii(top["subpaths"])
        self.assertGreaterEqual(min(r), self.R - tol)
        self.assertLess(subpaths_bbox(top["subpaths"])[3], self.CY)

        inside = self._text(side="inside")
        r = self._radii(inside["subpaths"])
        self.assertLessEqual(max(r), self.R + tol)
        self.assertLess(min(r), self.R - 5)
        self.assertLess(subpaths_bbox(inside["subpaths"])[3], self.CY)

        # Flip keeps the side but reverses reading direction (bottom text).
        for side, outside in (("outside", True), ("inside", False)):
            bottom = self._text(side=side, flip=True, start=0.5)
            bb = subpaths_bbox(bottom["subpaths"])
            self.assertGreater(bb[1], self.CY)
            r = self._radii(bottom["subpaths"])
            if outside:
                self.assertGreaterEqual(min(r), self.R - tol)
            else:
                self.assertLessEqual(max(r), self.R + tol)

    def test_text_reads_left_to_right_and_distance_moves_it_away(self):
        sh = make_text_shape("IL", self.font, 10, 0, 0, [])
        layout = fonts.layout_glyphs("IL", self.font, 10)
        self.assertEqual(len(layout["lines"][0]["glyphs"]), 2)
        self.assertGreater(layout["cap_height"], 4)
        self.tp.attach(sh, self.circle, side="outside")
        subs = self.tp.text_shape_subpaths(sh)
        first = subpaths_bbox(subs[:1])
        last = subpaths_bbox(subs[-1:])
        self.assertLess(first[0], last[0])  # "I" left of "L" on top of circle
        near = min(self._radii(subs))
        sh["path_text"]["offset"] = 4.0
        far = min(self._radii(self.tp.text_shape_subpaths(sh)))
        self.assertAlmostEqual(far - near, 4.0, delta=0.3)

    def test_sliding_start_moves_text_along_path_and_alignment(self):
        a = self._text(start=0.0)
        b = self._text(start=0.25)
        ba, bb_ = subpaths_bbox(a["subpaths"]), subpaths_bbox(b["subpaths"])
        # a quarter turn clockwise from the top is the right-hand side
        self.assertGreater((bb_[0] + bb_[2]) / 2, (ba[0] + ba[2]) / 2 + 30)
        # alignment on an open path: center straddles the anchor
        guide = model.line_subpaths(0, 50, 200, 50)
        c = self._text(guide=guide, start=0.5, align="center")
        bb = subpaths_bbox(c["subpaths"])
        self.assertAlmostEqual((bb[0] + bb[2]) / 2, 100, delta=1.5)
        self.assertLess(bb[3], 50.5)  # above the line
        left = self._text(guide=guide, start=0.5, align="left")
        self.assertAlmostEqual(subpaths_bbox(left["subpaths"])[0], 100, delta=1.5)
        below = self._text(guide=guide, start=0.5, side="inside")
        self.assertGreater(subpaths_bbox(below["subpaths"])[1], 49.5)
        # anchor point / x,y follow the start
        self.assertAlmostEqual(c["x"], 100, places=3)
        self.assertAlmostEqual(c["y"], 50, places=3)

    def test_vertical_path_text_and_arc_text(self):
        line = model.line_subpaths(40, 20, 40, 180)
        sh = self._text("EXIT", guide=line, vertical=True, start=0.0, align="left")
        bb = subpaths_bbox(sh["subpaths"])
        self.assertGreater(bb[3] - bb[1], 3 * (bb[2] - bb[0]))   # stacked down the line
        self.assertLess(abs((bb[0] + bb[2]) / 2 - 40), 2)          # centred on it
        self.assertGreaterEqual(bb[1], 20 - 0.5)
        flat = self._text("EXIT", guide=line, start=0.0, align="left")
        fb = subpaths_bbox(flat["subpaths"])
        self.assertGreater(fb[3] - fb[1], bb[3] - bb[1] - 25)      # sanity: both run along
        arc = {"cx": 100, "cy": 100, "r": 40}
        a = self._text("ARC", guide=self.tp.arc_path(**arc), arc=arc)
        self.assertEqual(a["path_text"]["arc"], arc)
        radii = [math.hypot(n["x"] - 100, n["y"] - 100) for sp in a["subpaths"] for n in sp["nodes"]]
        self.assertGreaterEqual(min(radii), 40 - 0.6)              # standing outside the circle
        self.assertLess(subpaths_bbox(a["subpaths"])[1], 60)        # at its top
        model.translate_shape(a, 5, 7)
        self.assertEqual(a["path_text"]["arc"], {"cx": 105, "cy": 107, "r": 40})

    def test_multiline_underline_and_translate(self):
        one = self._text("AB")
        two = self._text("AB\nCD")
        self.assertGreater(len(two["subpaths"]), len(one["subpaths"]))
        ul = make_text_shape("AB", self.font, 10, 0, 0, [], underline=True)
        self.tp.attach(ul, self.circle)
        self.assertGreater(len(self.tp.text_shape_subpaths(ul)), len(one["subpaths"]))
        sh = self._text("AB")
        before = subpaths_bbox(sh["path_text"]["path"])
        model.translate_shape(sh, 10, -5)
        after = subpaths_bbox(sh["path_text"]["path"])
        self.assertAlmostEqual(after[0], before[0] + 10, places=6)
        self.assertAlmostEqual(after[1], before[1] - 5, places=6)
        relaid = self.tp.text_shape_subpaths(sh)
        self.assertAlmostEqual(subpaths_bbox(relaid)[0], subpaths_bbox(sh["subpaths"])[0],
                               delta=1e-6)
        # still valid cut geometry
        tp = cutters.build_toolpath([sh], {"w": 600, "h": 600}, dict(model.DEFAULT_SETTINGS))
        self.assertGreaterEqual(tp["stats"]["contours"], 2)


class ColorPassTests(unittest.TestCase):
    def _doc(self):
        doc = new_document(300, 200)
        doc["shapes"] = [
            make_shape(subpaths=rect_subpaths(10, 10, 20, 20), name="Red 1", fill="#ef4444", stroke=None),
            make_shape(subpaths=rect_subpaths(200, 50, 20, 20), name="Blue 1", fill="#2563eb", stroke=None),
            make_shape(subpaths=rect_subpaths(100, 150, 20, 20), name="Red 2", fill="#ef4444", stroke=None),
        ]
        return doc

    def test_by_color_groups_contours_into_passes(self):
        doc = self._doc()
        s = {"by_color": True, "sort": True, "unify": True}
        tp = cutters.build_toolpath(doc["shapes"], doc["page"], s)
        self.assertEqual(tp["stats"]["contours"], 3)
        self.assertEqual(tp["stats"]["passes"], 2)
        self.assertEqual([c["pass"] for c in tp["contours"]], [1, 1, 2])
        self.assertEqual([c["order"] for c in tp["contours"]], [1, 2, 3])
        self.assertEqual([c["color"] for c in tp["contours"]], ["#ef4444"] * 2 + ["#2563eb"])
        self.assertEqual(len(tp["stats"]["colors"]), 2)
        self.assertEqual(tp["stats"]["colors"][0]["contours"], 2)
        self.assertEqual(tp["stats"]["colors"][1]["color"], "#2563eb")
        # the second red rectangle is nearer to the first red one than to blue
        first_two = [c for c in tp["contours"] if c["pass"] == 1]
        self.assertLess(max(p[0] for p in first_two[0]["points"]), 100)
        # travels stay consistent with the ordered contours
        self.assertEqual(len(tp["travels"]), 3)
        self.assertEqual(tp["travels"][0]["from"], [0.0, 0.0])
        last_of_pass1 = first_two[-1]["points"][0]
        self.assertEqual(tp["travels"][2]["from"], list(last_of_pass1))
        # HP-GL selects the pen for the second pass
        hpgl = cutters.generate_output(tp, doc["page"], {**s, "profile": "hpgl"})
        self.assertEqual(hpgl.count("SP2;"), 1)
        lines = hpgl.splitlines()
        idx_sp2 = lines.index("SP2;")
        # every line after SP2 belongs to the blue pass and nothing before it
        self.assertEqual(sum(1 for ln in lines[idx_sp2 + 1:] if ln.startswith("PU") and "," in ln), 1)
        self.assertEqual(sum(1 for ln in lines[:idx_sp2] if ln.startswith("PU") and "," in ln), 2)
        # G-code pauses between passes
        gcode = cutters.generate_output(tp, doc["page"], {**s, "profile": "gcode", "speed": 1200})
        self.assertIn("M0 ; change to colour #2563eb (pass 2/2)", gcode)
        self.assertIn("; pass 1/2 colour #ef4444", gcode)

    def test_by_color_off_keeps_single_pass(self):
        doc = self._doc()
        tp = cutters.build_toolpath(doc["shapes"], doc["page"], {"by_color": False, "sort": True})
        self.assertEqual(tp["stats"]["passes"], 1)
        self.assertEqual(tp["stats"]["colors"], [])
        self.assertTrue(all(c["pass"] == 1 for c in tp["contours"]))
        hpgl = cutters.generate_output(tp, doc["page"], {"profile": "hpgl"})
        self.assertNotIn("SP2;", hpgl)
        gcode = cutters.generate_output(tp, doc["page"], {"profile": "gcode"})
        self.assertNotIn("M0", gcode)

    def test_shape_cut_color_prefers_fill_then_stroke(self):
        self.assertEqual(cutters.shape_cut_color({"fill": "#ABCDEF", "stroke": "#000000"}), "#abcdef")
        self.assertEqual(cutters.shape_cut_color({"fill": None, "stroke": "#112233"}), "#112233")
        self.assertEqual(cutters.shape_cut_color({"fill": "none", "stroke": None}), "#000000")


class TraceTests(unittest.TestCase):
    @staticmethod
    def _image(path, w=300, h=200, alpha=False):
        """White canvas with a black ring-disc, a square and an optional transparent bg."""
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QImage, QPainter
        fmt = QImage.Format_ARGB32 if alpha else QImage.Format_RGB32
        img = QImage(w, h, fmt)
        img.fill(QColor(0, 0, 0, 0) if alpha else QColor("#ffffff"))
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#000000"))
        p.drawEllipse(QRectF(30, 30, 120, 140))
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(65, 65, 50, 70))
        p.setBrush(QColor("#000000"))
        p.drawRect(QRectF(190, 50, 70, 80))
        p.end()
        img.save(path)
        return path

    def test_trace_shapes_holes_and_scale(self):
        import tempfile
        from plexisign import trace
        with tempfile.TemporaryDirectory() as td:
            path = self._image(os.path.join(td, "art.png"))
            res = trace.trace_image(path, threshold=128, blur=1, simplify_mm=0.4, target_width_mm=100.0)
            self.assertEqual(res.contours, 3)
            self.assertEqual(len(res.subpaths), 3)
            self.assertAlmostEqual(res.width_mm, 100.0, places=2)
            # ink spans x 29.5..260.5 (231 px) and y 29.5..170.5 (141 px)
            self.assertAlmostEqual(res.height_mm, 100.0 * 141.0 / 231.0, delta=0.6)
            bb = subpaths_bbox(res.subpaths)
            # simplification can pull extreme nodes inwards by up to its tolerance
            self.assertAlmostEqual(bb[0], 0.0, delta=0.5)
            self.assertAlmostEqual(bb[2], res.width_mm, delta=0.5)
            self.assertAlmostEqual(bb[3], res.height_mm, delta=0.5)
            # the ring: outer loop and hole loop, areas in mm^2 (mm/px = 100/231)
            mm_px = 100.0 / 231.0
            areas = sorted(abs(geometry.signed_area([(n["x"], n["y"]) for n in s["nodes"]])) for s in res.subpaths)
            hole = math.pi * (25 * mm_px) * (35 * mm_px)
            square = (70 * mm_px) * (80 * mm_px)
            outer = math.pi * (60 * mm_px) * (70 * mm_px)
            for got, want in zip(areas, sorted([hole, square, outer])):
                self.assertAlmostEqual(got, want, delta=want * 0.04)
            self.assertTrue(all(s["closed"] for s in res.subpaths))
            self.assertTrue(all(len(s["nodes"]) >= 3 for s in res.subpaths))

    def test_trace_simplify_reduces_nodes(self):
        import tempfile
        from plexisign import trace
        with tempfile.TemporaryDirectory() as td:
            path = self._image(os.path.join(td, "art.png"))
            fine = trace.trace_image(path, simplify_mm=0.0, blur=0, target_width_mm=80)
            coarse = trace.trace_image(path, simplify_mm=1.2, blur=1, target_width_mm=80)
            self.assertLess(coarse.nodes, fine.nodes)
            self.assertEqual(coarse.contours, 3)

    def test_trace_invert_and_transparency(self):
        import tempfile
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QColor, QImage, QPainter
        from plexisign import trace
        with tempfile.TemporaryDirectory() as td:
            # transparent background with one opaque black rectangle
            path = os.path.join(td, "alpha.png")
            img = QImage(200, 120, QImage.Format_ARGB32)
            img.fill(QColor(0, 0, 0, 0))
            p = QPainter(img)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 255))
            p.drawRect(QRectF(40, 30, 100, 50))
            p.end()
            img.save(path)
            res = trace.trace_image(path, target_width_mm=50.0, blur=0)
            self.assertEqual(res.contours, 1)
            self.assertAlmostEqual(res.width_mm, 50.0, delta=0.6)
            self.assertAlmostEqual(res.height_mm, 25.0, delta=0.6)

            # white background, black frame, white centre: invert traces the centre
            path2 = os.path.join(td, "inv.png")
            img2 = QImage(200, 200, QImage.Format_RGB32)
            img2.fill(QColor("#000000"))
            p = QPainter(img2)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#ffffff"))
            p.drawRect(QRectF(50, 50, 100, 100))
            p.end()
            img2.save(path2)
            normal = trace.trace_image(path2, threshold=128, blur=0, target_width_mm=100.0)
            self.assertEqual(normal.contours, 2)   # whole black canvas minus white square
            inv = trace.trace_image(path2, threshold=128, invert=True, blur=0, target_width_mm=50.0)
            self.assertEqual(inv.contours, 1)      # just the white square
            self.assertAlmostEqual(inv.width_mm, 50.0, delta=0.6)
            self.assertAlmostEqual(inv.height_mm, 50.0, delta=0.6)

    def test_trace_blank_and_bad_file(self):
        import tempfile
        from PySide6.QtGui import QColor, QImage
        from plexisign import trace
        with tempfile.TemporaryDirectory() as td:
            blank = os.path.join(td, "blank.png")
            img = QImage(64, 64, QImage.Format_RGB32)
            img.fill(QColor("#ffffff"))
            img.save(blank)
            with self.assertRaises(trace.TraceError):
                trace.trace_image(blank)
            with self.assertRaises(trace.TraceError):
                trace.trace_image(os.path.join(td, "missing.png"))


class SerialTests(unittest.TestCase):
    def test_list_serial_ports_marks_and_sorts_usb_serial_adapters(self):
        from plexisign import serial_send

        class FakePort:
            def __init__(self, device, description, hwid):
                self.device = device
                self.description = description
                self.hwid = hwid

        raw = [
            FakePort("/dev/ttyS0", "n/a", "PNP0501"),
            FakePort("/dev/ttyS1", "n/a", "PNP0501"),
            FakePort("COM1", "Communications Port", "ACPI\\PNP0501"),
            FakePort("COM4", "USB Serial Port", "USB VID:PID=0403:6001"),
            FakePort("/dev/ttyUSB0", "Keyspan USB Serial Adapter",
                     "USB VID:PID=06cd:0118"),
        ]
        with mock.patch.object(serial_send.list_ports, "comports", return_value=raw):
            listed = serial_send.list_serial_ports()
        self.assertEqual([p["device"] for p in listed],
                         ["/dev/ttyUSB0", "COM4", "/dev/ttyS0", "/dev/ttyS1", "COM1"])
        self.assertEqual([p["is_usb"] for p in listed],
                         [True, True, False, False, False])
        self.assertIn("Keyspan", listed[0]["description"])
        self.assertEqual(listed[0]["hwid"], "USB VID:PID=06cd:0118")

    def test_parse_size_response_and_query_cutter_size(self):
        from plexisign import serial_send
        w, h = serial_send.parse_size_response(b"0,0,24000,24000\r\n")
        self.assertAlmostEqual(w, 600.0, places=3)
        self.assertAlmostEqual(h, 600.0, places=3)
        w, h = serial_send.parse_size_response("OH;-4000,-2000,20000,18000;")
        self.assertAlmostEqual(w, 600.0, places=3)
        self.assertAlmostEqual(h, 500.0, places=3)
        w, h = serial_send.parse_size_response("24000,12000")
        self.assertAlmostEqual(w, 600.0, places=3)
        self.assertAlmostEqual(h, 300.0, places=3)
        with self.assertRaises(serial_send.SerialSendError):
            serial_send.parse_size_response("nonsense")

        class FakeQueryPort:
            def __init__(self):
                self.written = bytearray()
                self.response = b"OH;0,0,24000,12000\r\n"
                self.closed = False

            def open(self):
                pass

            def write(self, data):
                self.written.extend(data)
                return len(data)

            def flush(self):
                pass

            def read(self, n=1):
                if not self.response:
                    return b""
                out, self.response = self.response[:n], self.response[n:]
                return out

            def close(self):
                self.closed = True

        port = FakeQueryPort()
        fake_serial = SimpleNamespace(
            Serial=lambda: port,
            PARITY_NONE="N", PARITY_EVEN="E", PARITY_ODD="O",
            PARITY_MARK="M", PARITY_SPACE="S",
        )
        with mock.patch.object(serial_send, "serial", fake_serial):
            w, h = serial_send.query_cutter_size(
                "/dev/fake-cutter", baud=19200, flow="rtscts",
                data_bits=7, parity="even", stop_bits=2,
                command="OH;", timeout=0.5, read_timeout=0.05)
        self.assertAlmostEqual(w, 600.0, places=3)
        self.assertAlmostEqual(h, 300.0, places=3)
        self.assertEqual(bytes(port.written), b"OH;")
        self.assertEqual(port.baudrate, 19200)
        self.assertEqual(port.bytesize, 7)
        self.assertEqual(port.parity, "E")
        self.assertEqual(port.stopbits, 2.0)
        self.assertTrue(port.rtscts)
        self.assertTrue(port.closed)

    def test_explicit_framing_is_applied_to_pyserial(self):
        class FakePort:
            def __init__(self):
                self.opened = False
                self.written = bytearray()

            def open(self):
                self.opened = True

            def write(self, data):
                self.written.extend(data)
                return len(data)

            def flush(self):
                pass

            def close(self):
                self.opened = False

        from plexisign import serial_send
        port = FakePort()
        fake_serial = SimpleNamespace(
            Serial=lambda: port,
            PARITY_NONE="N", PARITY_EVEN="E", PARITY_ODD="O",
            PARITY_MARK="M", PARITY_SPACE="S",
        )
        with mock.patch.object(serial_send, "serial", fake_serial):
            sent = serial_send.send_bytes(
                "COM-test", b"IN;", baud=19200, flow="rtscts",
                data_bits=7, parity="even", stop_bits=2,
                chunk_delay=0,
            )
        self.assertEqual(sent, 3)
        self.assertEqual(port.port, "COM-test")
        self.assertEqual(port.baudrate, 19200)
        self.assertEqual(port.bytesize, 7)
        self.assertEqual(port.parity, "E")
        self.assertEqual(port.stopbits, 2.0)
        self.assertTrue(port.rtscts)
        self.assertFalse(port.xonxoff)
        self.assertFalse(port.dsrdtr)
        self.assertEqual(bytes(port.written), b"IN;")

    def test_send_to_pty(self):
        import pty
        from plexisign import serial_send
        master, slave = pty.openpty()
        name = os.ttyname(slave)
        payload = b"IN;SP1;PU0,0;PD100,0;" * 40
        seen = []
        try:
            n = serial_send.send_bytes(name, payload, baud=9600, chunk_size=128,
                                       chunk_delay=0.0, progress=lambda s, t: seen.append((s, t)))
            got = b""
            while len(got) < len(payload):
                import select
                r, _, _ = select.select([master], [], [], 2.0)
                if not r:
                    break
                got += os.read(master, 4096)
        finally:
            os.close(master)
            os.close(slave)
        self.assertEqual(n, len(payload))
        self.assertEqual(got, payload)
        self.assertEqual(seen[-1], (len(payload), len(payload)))
        self.assertGreater(len(seen), 1)

    def test_send_bad_port(self):
        from plexisign import serial_send
        with self.assertRaises(serial_send.SerialSendError):
            serial_send.send_bytes("/dev/definitely-not-a-port", b"IN;")


if __name__ == "__main__":
    unittest.main()
