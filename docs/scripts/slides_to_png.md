# slides_to_png.py

Exports every slide/page of a deck to `1920x1080` PNGs in a folder named
`Slides - <name>`.

## CLI

```
python scripts/slides_to_png.py SOURCE [--out DIR] [--bg COLOR] [--libreoffice]
python scripts/slides_to_png.py --scan [FOLDER] [--out DIR] [--bg COLOR] [--libreoffice]
```

| Arg | Meaning | Default |
|---|---|---|
| `source` | path to `.pptx/.ppt/.pptm/.ppsx/.pps/.odp/.pdf`, or a Google Slides URL/ID | — |
| `--scan [FOLDER]` | convert every supported file directly in FOLDER (not recursive) | `.` when given bare |
| `--out` | parent dir for `Slides - <name>` | `.` (for `--scan`: the scanned folder) |
| `--bg` | letterbox colour (any PIL colour) | `white` |
| `--libreoffice` | on Windows, skip PowerPoint COM | off |

`source` and `--scan` are mutually exclusive, and exactly one is required
(enforced by `ap.error`). Exit code 1 if any file in a scan failed.

## Flow

`main` → either `scan_folder` or a single call:

- Google: when `GOOGLE_RE` matches, **or** when the arg is not an existing
  path and matches `[\w-]{25,}` (treated as a bare deck ID). Then
  `handle_google`.
- Otherwise `handle_local`.

`handle_local(path, out_root, bg, force_lo, folder_label)`:
1. Creates `out_root / "Slides - <safe_name(label or stem)>"`.
2. `.pdf` → `pdf_to_pngs` directly.
3. Windows and not `force_lo` → `export_with_powerpoint` (COM via
   `win32com.client.DispatchEx("PowerPoint.Application")`). **Any**
   exception there (pywin32 missing, PowerPoint missing, COM error) prints
   a notice and falls through to LibreOffice.
4. `export_with_libreoffice`: `soffice --headless --convert-to pdf` into a
   temp dir with an isolated `-env:UserInstallation` profile (so it works
   while the user has LibreOffice open), then `pdf_to_pngs`. Success is
   judged by whether the PDF exists. soffice's exit code is ignored.

`handle_google`: GETs `https://docs.google.com/presentation/d/<id>/export/pdf`
(no auth). Valid only if status 200 and body starts with `%PDF`. A
private deck returns an HTML login page, which is caught by that check.
The folder name comes from the `Content-Disposition` filename (RFC 5987
`filename*=` first, then `filename=`), falling back to `"Google Slides"`.

`pdf_to_pngs`: PyMuPDF. Renders each page at
`zoom = min(1920/w, 1080/h)`, then `fit_to_canvas` letterboxes onto a
1920x1080 `bg` canvas. MuPDF warnings and errors are silenced globally
(`fitz.TOOLS.mupdf_display_*`) because embedded media annotations produce
harmless noise.

Output filename: `Slide {i:0{digits}d}.png`, `digits = max(2, len(str(count)))`.
**This is a contract with slide_video_composer.py**; see architecture.md.

## Helpers

- `safe_name`: strips `<>:"/\|?*` and control chars, plus trailing dots
  and whitespace. Falls back to `"Presentation"`.
- `find_supported`: top-level files with `SUPPORTED_EXTS`, skipping Office
  lock files (`~$...`), sorted case-insensitively.
- `find_soffice`: PATH (`soffice`, `libreoffice`), then hard-coded
  Windows/macOS install paths.
- `ExportError`: per-file failure. In scan mode it's caught per file. In
  single mode `main` turns it into `sys.exit(msg)`.

## Scan-mode details

- If `Deck.pptx` and `Deck.pdf` both exist, each gets the full filename as
  its folder label (`Slides - Deck.pptx`) to avoid overwriting. Otherwise
  the stem is used.
- On failure, the empty output folder is removed.
- Scan mode catches **all** exceptions per file (`except Exception`), not
  just `ExportError`.

## Editing notes

- Keep heavy imports inside functions (see architecture.md).
- Existing PNGs in the output folder are overwritten but not cleaned up.
  Re-exporting a deck that now has fewer slides leaves stale high-numbered
  PNGs, which the composer would treat as real slides. See known-issues.md.
