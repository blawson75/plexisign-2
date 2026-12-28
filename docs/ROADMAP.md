# PlexiSign roadmap

Features found in commercial sign software (FlexiSIGN & PRINT feature lists
were used as the checklist) that PlexiSign does not have yet. PlexiSign is a
clean-room implementation: features are re-designed from their published
behaviour, never copied.

Status: ☐ not started · ◐ in progress · ☑ done (moved to the README)

## Design and direct cutting (current work)

| Status | Feature | Notes |
| --- | --- | --- |
| ◐ | Nesting | Rectangular (bounding-box) nesting is done; true-shape nesting (parts fitted into each other's gaps) remains. |
| ◐ | Distort / envelope | Arch, Bulge, Pinch, Wave, Flag and Perspective presets done; free-form envelope editing with handles remains. |
| ◐ | Measure / dimension tools | Measure tool done; dimension lines as printable/cuttable artwork remain. |
| ☐ | Point tools still to add | Optimize by Smooth Arc / 3-Point Arc, Convert to Arc, Apply Length and Angle, inclined-box point selection, Tab / Shift+Tab to step through points. |
| ☐ | QR code | Needs an encoder (new dependency or a built-in implementation). |
| ◐ | Vinyl colour palettes | 16 generic vinyl colours in the colour picker done; named, switchable palettes remain. |
| ☐ | Braille (Grade 2) | ADA sign Braille dots from text. |

## Printer and print-and-cut (future development)

These need a printer back end. They are recorded here so the design can
plan for them, but are **not** scheduled yet.

### Printing / RIP

- Printer drivers for large-format inkjet, solvent, latex, UV and DTF/DTG
  printers (or output to a third-party RIP / PostScript / PDF workflow).
- Raster image processing: halftoning / screening, resolution and pass
  modes, ink limits, print-while-RIP.
- Print queue / production manager for print jobs: job thumbnails,
  reordering, copies, hot folders for automated workflows, job log.
- Layout: scale, fit to media, position, rotate, mirror, copies, page nesting,
  borderless printing, dual-roll printing.
- Print tiling with overlap, tile flip, tile trim lines and overlap marks.
- Marks and labels: crop marks, job labels, colour swatches / tonal scales,
  solvent bands.
- Banner and canvas finishing: grommet marks, hems, canvas wrap / mirror edges.
- Textile step and repeat (repeat patterns across the media, drops, mirror).

### Colour management

- ICC profile support (input, media/output, rendering intents).
- Spot colour libraries and spot colour mapping / replacement.
- CMYK and spot separations; print negative.
- Gradients (spot, RGB, CMYK) and transparency in artwork.
- White ink: underbase / white flood, choke / spread, layer printing.
- Media profiling wizard and G7-style calibration.
- Colour adjustment: curves per channel, contrast, vividness, variations.

### Print-and-cut (contour cutting)

- Contour cut paths around printed artwork (offset outline as a separate
  cut layer, multiple contour paths per job).
- Registration marks for optical-eye cutters (vendor-specific mark styles),
  printed with the job and read by the cutter to align the cut.
- Barcode-driven jobs for cutters that support them.
- Hybrid printer/cutter support (print then cut on one device).
- Nesting of contour-cut jobs; contour cut line preview.
- Bitmap / raster artwork import with embedded images kept for printing.
