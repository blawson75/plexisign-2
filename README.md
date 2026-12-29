# PlexiSign

An original, clean-room desktop vector sign-design and vinyl-cutter application.
Draw and edit vector artwork, set type that is cut as real outlines, inspect the
cut order, and send plotter output straight to a cutter over USB or serial.

![PlexiSign design view](docs/screenshots/design.png)

> **Clean-room note.** PlexiSign is an independent implementation written from
> scratch. It contains no code, assets, file-format internals or other
> material from FlexiSign (or any other sign package), and it does not bypass
> licences, dongles or logins. It is not a clone of, or compatible project
> file replacement for, any existing product.

## Features

### Drawing and vector editing
- **Select tool** — click, Shift+click to add, rubber-band marquee; drag to
  move; eight resize handles (the Shape panel's **Proportional** checkbox,
  on by default, locks width/height ratio; holding Shift also locks it on
  any side or corner handle even when the checkbox is off); rotate handle
  (Shift = 15° steps); double-click a shape to jump to node editing,
  double-click text to edit it.
- **Path Edit tools** — the Select Point button in the left rail is a
  dropdown (like Shapes and Text) holding the point tools: **Select Point**
  (`A`), **Add Point** (click a path), **Delete Point** (click a point),
  **Scissors** (click a point or a path to cut it open there), **Change
  Start Point** (click a point; the start shows as a double square and the
  cut begins there), **Make Arc** (drag a segment sideways to bend it into an
  arc of any depth, on either side; Shift for a half circle; Esc cancels) and
  the **Cleaver** (`K`, the knife). Below them, and as
  icons in the Shape panel's NODES section, are the point commands for the
  selected points: **Cusp**, **Smooth** (handles in line, own lengths) and
  **Symmetric** (in line, same length) points; **To Line** / **To Curve**
  segments; **Delete Points**; **Break Path**; **Join Points** (two end
  points; closes a path when both are its ends); **Align Points**
  horizontally / vertically or **on a Line** (the slanted line through the
  two farthest apart); **Round Corners…**, **Sharpen Corners** and
  **Convert to Right Angle**; **Convert to Arc** (half circle) and **Apply
  Length and Angle…**; **Optimize by Curve** (two points: the path between
  them becomes one fitted curve), **Optimize by Smooth Arc** (an arc that
  flows on from the path) and **Optimize by 3-Point Arc** (an arc through
  both points and the middle of the old path) — on a closed path the shorter
  way round between the points is replaced: press **Tab** straight after to
  use the other way round (Tab again swaps back), or **Shift+click** the
  command to start with the longer way; **Straighten Points** and
  **Remove Tiny Objects…** (also on whole selected shapes). Adding a point
  to a straight segment keeps it straight.
- **Selecting points** — with Select Point, drag in empty space to box-select
  points (Shift adds); **Ctrl+drag** draws one edge of a slanted box —
  release Ctrl and keep dragging to set its width. **Tab** / **Shift+Tab**
  step the selection to the next / previous point along the path.
- **Node tool** — drag anchors and Bezier handles (smooth nodes mirror their
  handles, Alt+drag breaks the pair), Shift+click to add or remove nodes from
  the selection, double-click a segment to insert a node with the curve
  preserved, Smooth / Corner / Delete node.
- **Pen tool** — click for corner points, click-drag for smooth Bezier
  points, click the first node to close, Enter/double-click to finish an open
  path, Esc to cancel. Curve point handles are shown while drawing and after
  the path is finished, and can be clicked and dragged to reshape the curve.
- **Knife tool** (`K`) — drag a line right across shapes to cut them into
  separate pieces (areas, holes and open paths alike); Shift snaps to 45°.
  It cuts the selection, or every shape the line crosses when nothing is
  selected. Text is converted to curves first.
- **Vector eraser** (`X`) — drag over shapes to erase with a round brush
  whose size is set in Tool options; shapes erased completely are removed.
- **Tools stay active** — after drawing a shape or line, or placing text,
  the tool stays selected so you can draw the next one straight away; the
  new shape is selected and its properties appear in the Shape panel under
  the tool options. Press `V` (or Esc twice) to go back to Select.
- **Primitives** — the **Shapes** dropdown in the left rail holds Rectangle
  (R), Ellipse (E), Polygon (G), Star (S) and Arrow (W — a block arrow that
  points the way you drag); its button shows the icon of
  the currently selected shape. Line (L) is its own separate tool. Shift
  constrains while drawing in any direction, and the current shape stays
  active until you pick another from the dropdown. Rectangles and squares
  support rounded corners: tick the **Corner radius** check box in Tool
  options before drawing, or on any selected rectangle in the Shape panel
  (the radius field is disabled when unchecked, and the radius is clamped
  to half the shorter side). When rounding is on, drag the circular dots at
  the rectangle's corner apexes on the canvas to adjust the radius
  interactively. Polygons and stars can be resized by side count / point
  count and inner radius from Tool options or the Shape panel after
  creation.
- **Text tools** — the **Text** button in the left rail is a dropdown (like
  Shapes) holding the full family: **Text** (`T`), **Vertical Text**,
  **Block Text** (drag the box the text wraps in; a click makes a 100 mm
  block), **Arc Text** (click where the top of the arc goes; set its
  **Radius** in the Shape panel — the top stays put), **Path Text**
  (`Shift+T`) and **Vertical Path Text** (upright characters stacked along a
  path or shape edge). Path, arc and vertical path text share the PATH TEXT
  controls, including a **Vertical** switch. The button shows the last text
  tool used.
- **Text tool** — click to place live text, type in the Shape panel, pick any
  installed TTF/OTF font, size, character spacing (tracking) and character
  width, and toggle **Bold**, **Italic** and **Underline**; with the Text
  tool active, click existing text to reopen its settings and edit its
  wording or spacing. Formatting is
  generated as real outline geometry so every styled text object cuts
  correctly; text is shaped with HarfBuzz (kerning/advances) and outlined with
  fontTools. Scaling, rotating or flipping a text object bakes it to curves
  automatically; **To Curves** does it explicitly; undo restores live text.
  Formatting settings are saved in project files, and older projects without
  them load with normal-width, non-bold, non-italic, non-underlined defaults.
- **On-canvas kerning** — with the Text tool, click a text object: small
  squares appear under its characters. Drag one left or right to tighten or
  open the space before that character (everything after it follows);
  **Reset kerning** in the Text section removes manual kerning. Works on
  straight, horizontal text without a block width, and the spacing is kept
  if the text is later put on a path.
- **Paragraph options** — *Align* lines left, centre, right or justified;
  drag a box with the Text tool (or set *Block* width) for **block text**
  that wraps to that width; tick **Vertical** to stack characters top to
  bottom (each line becomes a column).
- **Path Text tool** (`Shift+T`) — like FlexiSign's Path Text tool: click any
  shape or open path and the text runs along its outline, starting where you
  clicked. **Side** puts the letters *Outside / above* the outline (standing
  on it) or *Inside / below* (hanging inside the shape, tops touching the
  outline). **Flip** reverses the reading direction so text along the bottom
  of a circle or badge reads right way up. Slide the text along the path by
  dragging the ◆ handle (Select tool) or dragging the text itself (Path Text
  tool), or type a **Position** (% of the path); **Align** (left / center /
  right) sets which part of the text sits at that point, and **Distance**
  spaces it away from the outline. Glyphs are placed rigidly (never
  distorted) and stay live text: edit wording, font, size and style at any
  time. The text re-flows when its shape is moved or edited, remembers its
  path if the shape is deleted, and **Straighten** takes it off the path.
  **Text on Path** in *Arrange & Modify* puts an existing text object on the
  outline of another selected shape. Text past the end of an open path
  continues straight along the last direction.
- **Modify** — icon toolbar with hover tooltips: Weld (union), Subtract
  (topmost minus those below), Intersect, Exclude (keep only the areas that
  don't overlap), Outline/Offset (round, miter or
  bevel joins, positive or negative distance), Simplify (node reduction with
  tolerance), To Curves, Break Apart (split compound paths), Close/Open,
  Reverse cut direction, align 6 ways, Flip H/V, Rotate 90° CW/CCW, Bring to
  Front / Send to Back, Centre on page, and **Distribute** horizontally or
  vertically (equal gaps between three or more items).
- **Group / Ungroup** (`Ctrl+G` / `Ctrl+Shift+G`) — clicking any member
  selects the whole group, which then moves, sizes, aligns and distributes as
  one; Shift+click removes the whole group from the selection; duplicates of
  a group form a new group.
- **Step and Repeat** — make a columns × rows grid of copies with set gaps.
  **Serialize** adds to the last number in each copied text object while
  keeping leading zeros (`No. 008` → `No. 009`, `No. 010`, …), for numbered
  plates, tags and tickets.
- **Distort** — bend the selection as one with an envelope preset: Arch,
  Bulge, Pinch, Wave, Flag or Perspective, with an amount from −100 % to
  +100 % previewed live on the canvas (Cancel restores everything). Curves are
  subdivided first so letters stay smooth; text is converted to curves when
  applied.
- **Stripes** — cut the selected shapes into parallel stripes of a set
  width and gap at any angle.
- **Rhinestone templates** — lay out stones (SS6–SS30) along the outline,
  packed inside, or both, with a set gap; the stones become a new shape of
  holes (stone size plus clearance) to cut in template material.
- **Nest** — packs the selection (or all artwork when nothing is selected)
  tightly across the roll width — the usable media width by default — with
  a set spacing, optionally turning items 90°, to save vinyl. Groups stay
  together. Packing is by bounding box (rectangular nesting).
- **Shadow** — adds a shadow shape behind the selection in its own colour:
  **Drop** (offset copy of the outline) or **Block** (the outline extruded
  along the offset into a solid 3-D shadow). *Cut out under the artwork*
  removes the hidden part so vinyl layers don't overlap.
- **Change case** — UPPER, lower and Title buttons in the Text section.
- **Layers** — list ordered front-to-back with visibility checkboxes and an
  icon row (hover for tooltips): Move to top, Move up one, Move down one,
  Move to bottom, Rename, Lock/Unlock and Delete. Hidden and locked layers are excluded from the
  cut path.
- **Guides and snapping** — drag from the top or left ruler onto the page to
  add a guide; drag a guide (with the Select tool, where no shape is under
  the pointer) to move it, or back onto a ruler to remove it; **Clear
  guides** removes them all. With **Snap to nodes, guides & grid** on
  (Document panel, remembered between sessions), drawing, the pen, the knife,
  the measure tool and node dragging snap onto other shapes' nodes, then to
  guides and, when the grid is shown, its 10 mm lines; moving a selection
  snaps its edges and centre to guides and grid. Guides are saved in projects.
- **Y position field** — in the Shape panel, Up (arrow key, spin button or
  wheel) lowers Y and Down raises it, so the selection moves up and down the
  page the same way as arrow-key nudging on the canvas.
- **No accidental wheel changes** — dropdowns and number fields ignore the
  mouse wheel until you click them; until then the wheel scrolls the panel.
- **Vinyl colour palette** — the colour picker's *Custom colors* hold 16
  common sign-vinyl colours (white, black, reds, blues, greens, metallics…).
- **Measure tool** (`M`) — drag between two points to read the distance,
  ΔX, ΔY and angle on the canvas and in the status bar (Shift snaps to 45°).
- **Resizable panel** — drag the divider between the canvas and the right
  panel to make the panel narrower (more canvas) or wider (240–720 px), or
  drag it all the way to the right edge to hide it; drag it back out to show
  it again. The width is remembered between sessions.
- **Rulers and actual size** — horizontal and vertical rulers stay fixed on
  the top and left edges of the canvas at every zoom level and pan position,
  with tick spacing that adapts to the zoom and the selected units. The
  current selection's actual bounding-box size is shown in the Shape panel,
  in the status bar (including multi-selections) and as a badge on the canvas.
- **Document** — media size with an application-wide **Millimetres / Inches**
  switch, toggleable cutting grid, unlimited undo/redo (80 steps), snap-free
  precision transforms through the X/Y/W/H fields, full keyboard nudging. The
  unit switch converts all length controls (page size, shape position/size,
  stroke width, text size and spacing, overcut and origin, the offset,
  simplify and trace dialog distances, and the cutter preview's substrate,
  left/right roller margins, job position, job size and copy spacing fields) for display and editing
  while keeping geometry and cutter settings stored in millimetres; speed and
  force are never converted.
- **Trace tools (bitmap → vectors)** — modelled on Flexi's trace flyout.
  **Trace Image** (or Import / Open) places the picture on the page as a
  bitmap; the **Trace** button in the left rail is a dropdown of four tools,
  with their settings in Tool options:
  - **Autotrace** — an outline around each object: threshold, noise
    reduction, corner recovery, tolerance (close fit ↔ smooth curves),
    resolution, colour and reverse image. Results are smooth Bezier curves
    with sharp corners kept.
  - **Color Trace** — reduces the picture to N colours, skips the
    background, lists the colours (untick to skip, select and **Merge into
    current**, **Undo merge**, double-click or **Change colour…** to cut a
    colour as a different one), then **Apply** traces each colour as a filled
    shape in that colour (grouped). A live preview of the reduced colours
    shows in the panel and over the bitmap on the canvas (colours that won't
    be traced show white), and updates as you untick, merge and recolour.
  - **Centerline Trace** — single lines down the middle of strokes for
    engraving, routing or neon, with a minimum length, closed paths and an
    option to outline objects wider than a set width.
  - **Picture Cut** — a photo becomes vinyl whose amount follows the
    darkness. **Pattern**: straight lines or wavy lines (thicker where the
    picture is darker; wave height and length adjustable) or dots (a
    halftone grid whose dots grow with the darkness). **Rows** sets how
    many, **Angle** the direction (0° horizontal, 90° vertical, anything in
    between for diagonal lines), plus brightness and enhance. **Thinnest**
    and **Smallest gap** keep the light areas weedable and the dark areas
    from running together. Stripes are joined into groups by weeding tabs
    that run along the picture's edge where the stripes start (**Stripes
    per tab**; **Tabs at both ends** holds long stripes at each end); dots
    are loose pieces. A **live preview** of the cut shows over the bitmap
    (the selected one, or the last one used) and updates as you change any
    setting; press **Cut whole picture**, or drag a box over part of it.

  With any trace tool, **click** an object in the bitmap to trace just that
  object, **drag a box** to trace part of it (Shift: square), or
  **Ctrl+click** to trace everything. Traced shapes land exactly on top of
  the bitmap, which is never cut.
- **Profiles** — Generic HP-GL, Vinyl Express Lynx S-60, Roland CAMM-1
  (RML-1), Graphtec GP-GL, Summa HP-GL and G-code (CNC / pen plotter), each
  with its own speed/force ranges, units and default roller/track side
  margins (Lynx S-60 15 mm, CAMM-1 13 mm, Graphtec 15 mm, Summa 25 mm;
  generic HP-GL and G-code 0 mm).
- **Toolpath planner** — hidden/locked shapes skipped, contours flattened to a
  chord tolerance, optional nearest-neighbour ordering to minimise pen-up
  travel, optional direction unification (holes opposite to their outer
  contour), overcut that runs past the start point of each closed contour,
  origin offsets, page-height Y flip for HP-GL style languages.
- **Colour separations** — tick *Separate passes by colour* to group all
  contours of one cut colour (the shape's fill colour, or its stroke colour
  when there is no fill) into a single pass, with travel optimised inside each
  pass and the preview drawn in the real cut colours. HP-GL output selects
  the matching pen (`SP1`…`SP8`) at each pass; G-code inserts `M0` pauses with
  a comment naming the next colour so vinyl or pen can be changed.
- **Weeding aids** — *Weed border* cuts a rectangle a set margin around the
  artwork (per colour when separating passes); *Horizontal / Vertical weed
  lines* cut through every gap that runs right across the job between rows
  or columns without touching the artwork. Weeding cuts run after the
  artwork in each pass and are included in copies and the cutter preview.
- **Blade offset compensation** — for drag-knife cutters that don't
  compensate in firmware, set *Blade* (e.g. 0.25 mm for a 45° blade): output
  paths are shifted forward along each cut with a swivel arc at every sharp
  corner so corners come out crisp. Off by default.
- **Multi-pass cutting** — *Passes* cuts every contour up to 10 times in a
  row for thick or hard media (open paths go back and forth, so there is no
  extra travel).
- **Preview** — overlay showing cut order (numbered markers), cut direction
  arrows, pen-up travel (dashed) and live statistics: contours, points, cut
  length, travel length and estimated time.
- **Cutter preview / Production Manager** — open from *Cut / Output* to lay
  out the actual cut job on a substrate before output. Choose a media preset
  (design page, A4, A3, Letter, 12 × 12 in, 24 in roll) or enter a custom
  media width/height, **Poll Size from Cutter** over the configured USB /
  serial port (HP-GL `OH;`), rotate in 90° steps (CW/CCW), mirror horizontally or
  vertically, set scale or output job width/height, fit to media, centre or
  align the job with the nine position presets, drag the job directly in the
  preview, and add copies with X/Y spacing. The preview shows the substrate,
  job bounding box, an upward-pointing feed direction arrow and an overflow
  warning when the job or copies extend past the media; all length fields
  follow the selected Metric/Imperial system. **Show Me (outline job)** sends
  a pen-up bounding
  box to the cutter for alignment, or press **Send to Cutter** in the preview
  window to send the current preview layout directly over the USB / serial
  port with progress and status feedback. Preview/job settings are saved in
  project files, and Save cutter file / Send to cutter use the same transformed
  job.
- **Tiling / paneling** — in the cutter preview, tick *Split into panels*
  to cut a job wider (or longer) than the media as overlapping panels. Panel
  width defaults to the usable media width; set a panel length to split along
  the roll too, plus the overlap between neighbouring panels. Artwork that
  crosses a seam is cut in both panels so they can be overlapped on the
  wall; *Cut panel edges* cuts around each panel (5 mm clear of the outside
  of the job) so it lifts off the roll on its own. Cut *all panels stacked
  down the roll* in one job (with a set gap) or *one panel at a time*.
- **Startup preferences** — the cutter profile, speed/force, overcut and origin,
  sorting/colour-pass options, USB / serial port and framing, cutter-preview
  substrate/job layout including left/right roller margins, unit system,
  proportional-resize toggle and cutting-grid choice are saved automatically
  as you change them. Tick **Make Default** next to *Cutter / language* to save
  the selected cutter/language as the startup default; choosing another cutter
  for a document does not replace that default until you tick it (unticking a
  non-factory default resets the startup default to Generic HP-GL). Startup
  defaults are restored whenever the app starts and used for new documents;
  opening a saved `.plexisign` project still uses that project's own saved
  settings. Preferences are stored in
  `~/.config/PlexiSign/preferences.json` on Linux (or the platform config
  folder); set `PLEXISIGN_PREFS_PATH` to override the location, or delete the
  file to reset to factory defaults.
- **Save cutter file** — `.plt` / `.gcode` with a suggested filename.
- **Direct USB / serial send** — scan USB / serial ports; choose baud rate,
  data bits, parity, stop bits and flow control (none / XON-XOFF / RTS-CTS /
  DSR-DTR); then send on a background thread with a progress bar. Scanning
  shows USB serial adapters first (Keyspan, FTDI, Prolific, CH340, CP210x,
  `/dev/ttyUSB*`, `/dev/ttyACM*`, USB `COM` ports and similar) and hides
  built-in/legacy `ttyS*` and `COM1`-style ports unless **Show all ports** is
  ticked; the adapter description appears in the port tooltip and scan status.
  Ports may also be typed manually (e.g. `/dev/ttyUSB0`, `COM3`, or a
  pseudo-terminal for testing).
- **Automatic updates** — PlexiSign checks for updates each time it starts and
  installs any new revision automatically; click **Updates** in the top bar
  to check manually at any time. Git checkouts are updated by a clean
  fast-forward from `origin/master` (uncommitted changes are never
  overwritten); source-archive installs download and atomically install the
  latest GitHub tarball with rollback on failure. After an update is installed
  the app asks you to **Save & Restart** (if the canvas has unsaved changes),
  **Restart Without Saving**, or **Restart Later**; an empty canvas or an
  already-saved design offers **Restart Now** / **Restart Later**. The
  **Updates** button changes to **Restart to Update** until you restart. On
  exit, PlexiSign only asks to save when the canvas has shapes and unsaved
  changes; an empty canvas closes without a save prompt. Set
  `PLEXISIGN_DISABLE_UPDATE_CHECK=1` to skip the automatic startup check
  (manual checks still work).

### Files
- `.plexisign` project files (JSON: shapes, page, cutter settings) — Save and
  Open.
- **Open and Import every format PlexiSign saves** — `.plexisign`, SVG, DXF,
  PDF, AI, EPS (and `.ps`), plus PNG / WebP / JPG / BMP / GIF / TIFF images.
  **Open** starts a new untitled document (with the file's page size for
  PDF / AI / EPS) so saving never overwrites the original; **Import** adds the
  artwork to the current design. Images are placed on the page as
  **bitmaps**: reference pictures you can move, scale, rotate and trace.
  Bitmaps are saved inside the project but never cut and never exported to
  DXF / EPS / cutter files (PNG and PDF export include them).
- **SVG** — paths (including arcs and cubic/quadratic curves),
  transforms, style attributes, `rect`, `circle`, `ellipse`, `line`,
  `polyline`, `polygon`; unsupported elements are reported in the status bar.
- **DXF** (ASCII) — LINE, LWPOLYLINE / POLYLINE with arc bulges, CIRCLE, ARC,
  ELLIPSE, SPLINE and block INSERTs, scaled by the drawing's units; closed
  outlines become shapes with their holes, open ones stroked lines.
- **PDF / AI / EPS** — filled and stroked paths with their colours from the
  first page (compressed streams, object streams and form XObjects
  included; PDF-based and PostScript-based AI files both work). Complex
  PostScript programs, and PDFs the built-in reader can't handle, are
  converted with Ghostscript when it is installed. Text, images and
  gradients are not imported — convert text to outlines before exporting.
- **Export SVG** for artwork and **Export DXF** (cut polylines on the cut
  layer) for CAD or other cutter software.

## Screenshots

| Node editing | Toolpath preview |
| --- | --- |
| ![Node editing](docs/screenshots/nodes.png) | ![Toolpath preview](docs/screenshots/preview.png) |

| Trace Image dialog | Colour-separated cut passes |
| --- | --- |
| ![Trace Image](docs/screenshots/trace.png) | ![Colour passes](docs/screenshots/color_passes.png) |

## Roadmap

Planned features — including printer, colour-management and print-and-cut
support for future development — are tracked in
[docs/ROADMAP.md](docs/ROADMAP.md).

## Running

Requires Python 3.10+ (developed on 3.12) and a desktop session (X11 or
Wayland) for the Qt window.

```bash
# from the project folder
.venv/bin/python run.py                  # or: ./PlexiSign
.venv/bin/python run.py examples/demo.plexisign
.venv/bin/python -m plexisign            # module entry point
```

To recreate the virtual environment from scratch:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

`requirements.txt` lists the direct dependencies: `PySide6-Essentials`,
`shapely`, `fonttools`, `uharfbuzz` and `pyserial`.

### Desktop application menu

To add PlexiSign to the Linux application menu (no root access required):

```bash
.venv/bin/python scripts/install_desktop_entry.py
```

This installs `~/.local/share/applications/com.plexisign.PlexiSign.desktop`
and the app icon under `~/.local/share/icons/hicolor/scalable/apps/`. The
menu entry sets the project folder as its working directory and hides any
competing PlexiSign menu entries (such as an older installed PlexiSign
package) so the menu launches this version. PlexiSign should then appear in
your desktop's applications menu and can also be launched by opening
`.plexisign` or `.svg` files from the file manager. Re-run the installer
after updating if you installed the menu entry before this change (the
launcher itself also remains valid if you do not). On Linux sessions with
Wayland and XWayland both available, PlexiSign runs through XWayland (X11)
for consistent rendering whether it is started from the menu or a terminal;
set `PLEXISIGN_NATIVE_WAYLAND=1` to keep the native Wayland backend. To remove
it:

```bash
.venv/bin/python scripts/install_desktop_entry.py --uninstall
```

## Quick tour

1. Pick a shape from the **Shapes** dropdown in the left rail (Rectangle,
   Ellipse, Polygon, Star — or press `R`, `E`, `G`, `S`), choose the separate
   **Line** (`L`), **Pen** (`P`) or **Text** (`T`) tool, and draw on the page.
   Use Tool options first to tick Corner radius and set the radius for
   rectangles, or set a polygon's side count or star's points and inner
   radius; the same properties can be changed after creation in the Shape
   panel. With a rounded rectangle selected, drag its corner dots to adjust
   the radius.
2. Switch to **Select** (`V`) to move/scale/rotate, or **Nodes** (`A`) to
   edit anchors and Bezier handles. In the Shape panel set fill, stroke,
   width, position and size; the selection's actual W × H size is shown there
   and on the canvas, and the top/left rulers remain visible while zooming.
3. Select several shapes and use **Weld / Subtract / Intersect / Outline /
   Simplify** in *Arrange & Modify*.
4. Add lettering with **Text**: click on the page, type, then choose font,
   size, spacing and width, and toggle Bold / Italic / Underline as needed.
   Text cuts as outlines right away; **To Curves** makes it permanently
   editable as paths. Use the **Units** selector in the Document panel to
   switch the interface between millimetres and inches. For lettering around
   a badge, choose **Path Text** (`Shift+T`), click the top of a circle, type,
   then click its bottom with Side *Inside* and tick **Flip**; drag the ◆
   handle to slide either line along the circle.
5. Have a logo only as a bitmap? Press **Trace Image** and choose the file: it
   is placed on the page with Autotrace ready. Click an object in it, drag a
   box, or Ctrl+click to trace everything (Color Trace, Centerline Trace and
   Picture Cut are in the same Trace dropdown).
6. In *Cut / Output* pick the cutter language (tick **Make Default** to use it
   for future launches), speed, force, overcut and origin. Switch on
   **Toolpath preview** to check order and travel, and tick **Separate passes
   by colour** for multi-colour jobs.
7. Open **Cutter preview / Production Manager…** to choose the loaded vinyl
   size (or **Poll Size from Cutter**), check or adjust the left/right
   roller margins, rotate/mirror/scale the job, position it in the usable
   area, and add spaced copies. Check the job fits, use **Show Me** for a
   pen-up outline if you want to align the media, or click **Send to Cutter**
   in the preview window to cut the displayed layout.
8. Save the cutter file, or pick a USB / serial port and press **Send to cutter**.
   Both write the same transformed job shown in the cutter preview.

## Keyboard shortcuts

| Keys | Action |
| --- | --- |
| `V` `A` `P` `R` `E` `G` `S` `L` `T` | Select, Nodes, Pen, Rectangle, Ellipse, Polygon, Star, Line, Text |
| `W` | Arrow shape |
| `K` / `X` | Knife / Vector eraser |
| `M` | Measure |
| `Shift+T` | Path Text tool |
| `Ctrl+G` / `Ctrl+Shift+G` | Group / Ungroup |
| `F` | Fit page to window |
| Wheel | Zoom at cursor (toolbar − / + zoom at centre) |
| Space + drag, middle-drag | Pan |
| `Ctrl+A` / `Ctrl+D` | Select all / Duplicate (+5 mm) |
| `Delete` / `Backspace` | Delete selection (or selected nodes in Node tool) |
| Arrow keys | Nudge selection 0.5 mm (`Shift` 5 mm, `Ctrl` 10 mm) |
| `Esc` | Cancel drag / finish pen / clear selection |
| `Enter` | Finish open pen path |
| `Ctrl+Z` / `Ctrl+Shift+Z` / `Ctrl+Y` | Undo / Redo |
| `Ctrl+N` `Ctrl+O` `Ctrl+S` `Ctrl+Shift+S` | New, Open, Save, Save As |

Single-letter canvas shortcuts are only active while the canvas has focus, so
typing in the text editor or a numeric field never triggers a tool change.

## Fonts

PlexiSign scans, in order: `$PLEXISIGN_FONT_DIRS`, a `fonts/` folder next to
`run.py`, `~/.fonts`, `~/.local/share/fonts`, `/usr/local/share/fonts` and
`/usr/share/fonts` for `.ttf` and `.otf` files. Drop extra font files into a
project `fonts/` folder and restart the app to make them available.

Outlines preserve the font's real curves: TrueType quadratic splines are
converted exactly to cubic Bezier segments, and composite glyphs, CFF/OTF
outlines and kerning (via HarfBuzz shaping) are supported.

## Cutter notes

| Profile | Output | Speed / force range | Typical use |
| --- | --- | --- | --- |
| Generic HP-GL plotter | HP-GL `IN;PA;SP1;VS;FS;PU;PD;` (0.025 mm units) | 1–60 cm/s, 1–8 | Most vinyl plotters in HP-GL mode |
| Vinyl Express Lynx S-60 | HP-GL `IN;PA;SP0;VS;FS;PU;PD;` (GCC drag-knife tool 0, force in grams); serial default 9600/8/N/1/no handshaking | 3–60 cm/s, 10–300 g | Lynx S-60 over RS-232C |
| Roland CAMM-1 (RML-1) | HP-GL command set with Roland-tuned defaults | 1–60 cm/s, 1–8 | Roland desktop cutters switched to HP-GL mode |
| Graphtec GP-GL | HP-GL command set with Graphtec force range | 1–60 cm/s, 1–38 | Graphtec cutters in HP-GL compatibility mode |
| Summa HP-GL | HP-GL command set with Summa-tuned defaults | 1–60 cm/s, 1–8 | Summa cutters in HP-GL mode |
| G-code (CNC / pen plotter) | RS-274 `G21 G90 G0/G1`, Z-0.5 down / Z3 up | 60–30000 mm/min, 0–10 | GRBL, LinuxCNC, pen plotters |

The Roland, Graphtec and Summa entries currently emit standard HP-GL
(`PU/PD/VS/FS`) with profile-specific force ranges and notes rather than each
vendor's native command dialect. Check the generated `.plt` and run a test cut
on scrap vinyl before relying on a new profile.

The Lynx S-60 profile is deliberately conservative. Exact-model manufacturer
material verifies HP-GL/HP-GL/2 over RS-232C and the default serial framing
**9600 baud, 8 data bits, no parity, 1 stop bit, no handshaking**. PlexiSign
emits `IN;PA;` so coordinates are absolute, selects the GCC drag-knife tool
with `SP0;` rather than a pen/tangential tool (`SP1;`), and sends speed in
cm/s and force in **grams (10–300 g)**. Older settings outside that range are
clamped at output time so an invalid `FS` value cannot trigger an HP-GL
command error. Every serial setting remains editable. See
[Lynx S-60 protocol research](docs/lynx-s60-research.md) for sources and
evidence limits.

A user-confirmed working setup used 9600/8/N/1 with a generic `Hardware`
flow-control selection. That label does not establish whether the software used
RTS/CTS, DSR/DTR, or another modem-line policy, so PlexiSign does not silently
map it or replace the manufacturer-documented no-handshaking default. Explicit
RTS/CTS and DSR/DTR compatibility choices remain available in the cut panel.

Before installing a blade or loading valuable vinyl, confirm the cutter's
front-panel serial settings, use the correct RS-232 cable, inspect the saved
`.plt`, and try a small pen-up or paper/pen job. Be ready to stop the cutter if
its origin, scale, direction, or command handling is not as expected. Do not
enable hardware flow control merely because another setup used it; its line
mapping has not been verified for this model.

- HP-GL family output uses 40 plotter units per millimetre (0.025 mm) and
  flips Y against the page height, then adds the origin offsets. Check your
  cutter's origin convention (lower-left vs. upper-left) before the first cut
  and adjust Origin X/Y or the profile if needed.
- **Overcut** extends every closed contour past its start point by the given
  distance so the cut closes cleanly (0.3–1.0 mm is typical).
- **Media size polling** sends the profile's `OH;` query (HP-GL hard-clip
  limits) and parses the returned `Xlow,Ylow,Xhigh,Yhigh` coordinates using
  the profile's plotter-unit size (0.025 mm). It is offered for the HP-GL
  profiles and is not available for G-code. On the Vinyl Express Lynx S-60 the
  cutter reports the distance between its pinch rollers, so the polled width is
  treated as the usable cutting width and the preview adds the configured
  left/right track margins to reconstruct the full substrate width (the usable
  area then matches the polled width rather than subtracting margins twice).
  Other HP-GL profiles treat the reported width as the full substrate width.
  A cutter that does not support `OH;`, or a serial timeout, leaves the current
  media size unchanged and shows the error in the dialog. Confirm the reported
  width/height against the loaded material before cutting.
- **Show Me** sends only pen-up (`PU`) moves around the job's bounding box;
  it never sends a cutting command (`PD` / `G1`). It still moves the cutter
  head, so keep hands clear and confirm the blade is raised before using it.
- **Job layout transforms** (rotation, mirroring, scaling, positioning and
  copies) are applied at output time in millimetres. The original document
  geometry is unchanged, and projects without preview/job settings produce
  the same cutter output as before. Rotation is limited to 90° increments;
  copies are laid out left-to-right, wrapping to further rows when needed.
- **Sort contours** picks the nearest uncut contour using pen-up travel;
  **Unify cut direction** keeps outer contours and holes cutting in opposite
  directions, which matters for vinyl that is weeded by hand.
- USB / serial sending needs access to the device node. On Linux add yourself to the
  `dialout` group (`sudo usermod -aG dialout $USER`, then log in again). A
  typical setup is 9600 baud, 8N1, no flow control, or hardware flow control
  where the cutter requires it.
- You can exercise a full send without hardware using any pseudo-terminal, for
  example `socat -d -d pty,raw,echo=0 pty,raw,echo=0` and typing the resulting
  `/dev/pts/N` path into the port box.

## Examples and helper scripts

The `examples/` folder is generated by `scripts/build_demo.py` and contains a
demo design exercising live text, welding/subtraction, a hole, overcut and
toolpath sorting, plus a tracing example:

- `demo.plexisign` — open this in the app
- `demo.plt` — HP-GL cutter file (30 contours, ~4.1 m of cutting)
- `demo.gcode` — the same toolpath as RS-274 G-code
- `demo.svg`, `demo.dxf` — SVG and DXF exports
- `sample-logo.png` — a bitmap emblem to experiment with **Trace Image**
- `traced-logo.plexisign` — that bitmap already auto-traced (6 contours,
  126 nodes) into editable vectors

The demo design uses six different fill/stroke colours, so ticking
*Separate passes by colour* turns its 30 contours into six colour passes.

```bash
.venv/bin/python scripts/build_demo.py              # regenerate examples/
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/screenshot_demo.py /tmp/out
```

The screenshot script renders the real window offscreen (used for the images
in `docs/screenshots/`) and does not need a display.

## Tests

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```

- `tests/test_core.py` — geometry, boolean operations, offsets, simplification,
  text outlining, model transforms, SVG/DXF/project formats, all cutter
  profiles, toolpath stats, colour-pass grouping and output, production job
  transforms (substrate sizing, rotation, mirroring, scaling, positioning,
  copies/spacing, Show Me), media-size response parsing and polling, bitmap
  tracing (holes, scaling, invert, transparency, simplification, error cases),
  USB / serial send through a real pseudo-terminal, update checking/installing and
  restart command generation.
- `tests/test_ui.py` — drives the actual Qt window offscreen with synthetic
  mouse and key events: drawing primitives, pen curves, selection, scaling,
  rotation, node editing, text placement/editing/fonts/curves, booleans,
  outline dialog, break apart, close/reverse/flip/align, layers, property
  panel edits, preview, profiles, colour separation, cutter preview dialog
  (layout controls, dragging, fit/centre, roller/track margins and profile
  defaults, Metric/Imperial fields, poll/Show Me and applying settings to
  output/undo), startup preference persistence
  across windows/new documents, manual update check/install and save-before-
  restart prompts, SVG import, Trace Image dialog and placement, project
  round-trip, zoom/pan and keyboard shortcuts.

## Project layout

```
run.py, PlexiSign        launchers (PlexiSign uses .venv when present)
plexisign/
  model.py               node/shape/document model, flattening, transforms
  geometry.py            Shapely-backed booleans, offset, simplify, even-odd
  trace.py               bitmap loading, marching-squares auto-trace, simplify
  fonts.py               font discovery, HarfBuzz shaping, glyph outlining
  cutters.py             cutter profiles, toolpath planner, production job layout, HP-GL/RML/GP-GL/G-code
  desktop.py             Linux desktop-menu (.desktop) entry installer
  preferences.py         user-level startup defaults persistence and sanitising
  updater.py             update checking, git/archive install and restart command
  serial_send.py         port listing, pyserial send loop with flow control, size polling
  formats.py             SVG import/export, DXF export, .plexisign projects
  importers.py           DXF, PDF / AI and EPS import
  app.py, __main__.py    QApplication entry points
  ui/
    theme.py             palette, stylesheet, painted vector icons
    canvas.py            custom canvas: drawing, selection, nodes, text, preview
    main_window.py       toolbars, panels, file actions, output, undo/redo
    cutter_preview.py    Production Manager dialog: substrate, transforms, copies, polling, Show Me
    dialogs.py           offset, simplify & trace dialogs, serial SendWorker
    widgets.py           colour swatch button
tests/                   backend and offscreen UI test suites
examples/                generated demo project and cutter files
scripts/                 demo builder and offscreen screenshot renderer
docs/screenshots/        rendered application screenshots
```

## Known limitations

- Booleans, offset and simplify operate on flattened outlines (0.05 mm chord
  tolerance), so resulting nodes are polylines rather than analytic curves.
- SVG import handles the element types listed above; text, gradients, clip
  paths, masks and filters are ignored.
- SVG export writes filled and stroked shapes; text is exported as outlines.
- Vendor-native cutter dialects beyond standard HP-GL (`PU/PD/VS/FS`) and
  RS-274 G-code — such as RML-1 `^` commands or GP-GL `!` framing — are not
  implemented; the Roland, Graphtec and Summa profiles are HP-GL variants.
- Trace Image extracts filled outlines on a pixel grid: it works well for
  logos, silhouettes, stencils and line art with clear contrast, but it is not
  a centre-line tracer (single-pixel strokes become thin filled outlines) and
  photographs trace as noisy blobs. Results are simplified polygons, not
  fitted Bezier curves.
- Colour separation orders passes inside one cutter file (pen changes for
  HP-GL, `M0` pauses for G-code); it does not split the job into one file per
  colour automatically.
- The cutter preview supports 90° rotation increments, whole-job mirroring
  and a rectangular copies grid; it does not do per-colour automatic nesting
  or arbitrary-angle production rotation. Media-size polling relies on the
  cutter answering HP-GL `OH;` with hard-clip coordinates and is unverified on
  the Lynx S-60.
- There is no on-canvas text typing overlay (text is typed in the Shape panel,
  which focuses automatically when you place text, double-click a text object,
  or click existing text with the Text tool).
- Path text follows one subpath of its guide (the longest one). Letters can
  crowd together around tight inside curves or corners, as in other sign
  software; increase Distance or reposition the text. Underlined path text is
  underlined glyph by glyph. Scaling, rotating or flipping path text bakes it
  to curves, like straight text.
- `.plexisign` is this application's own project format and is not intended
  to be read by other software.
