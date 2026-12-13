#!/usr/bin/env python3
"""
slides_to_png.py - Export every slide of a PowerPoint file, PDF, or Google Slides
deck as a 1920x1080 PNG into a folder named "Slides - <filename>".

Usage:
    python slides_to_png.py deck.pptx
    python slides_to_png.py "https://docs.google.com/presentation/d/<ID>/edit"
    python slides_to_png.py handout.pdf          # one PNG per PDF page
    python slides_to_png.py --scan                # every PPT/PDF in the current folder
    python slides_to_png.py --scan "C:/Decks"     # every PPT/PDF in another folder
    python slides_to_png.py deck.pptx --out "D:/Exports" --bg black

How it renders:
  * PowerPoint (.pptx/.ppt/.odp):
      - On Windows with PowerPoint installed, uses PowerPoint itself (best fidelity).
      - Otherwise converts to PDF with LibreOffice (headless), then rasterizes.
  * PDF: each page is treated as one slide and rasterized directly (no LibreOffice needed).
  * Google Slides: downloads the deck as PDF via the export URL, then rasterizes.
    The deck must be shared as "Anyone with the link can view" (or published).

Requirements:
    pip install pymupdf pillow requests
    LibreOffice (only needed for the non-Windows / no-PowerPoint path)
    pywin32 (optional, Windows only: pip install pywin32)
"""

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WIDTH, HEIGHT = 1920, 1080
GOOGLE_RE = re.compile(r"docs\.google\.com/presentation/d/([a-zA-Z0-9_-]+)")
SUPPORTED_EXTS = {".pptx", ".ppt", ".pptm", ".ppsx", ".pps", ".odp", ".pdf"}


class ExportError(Exception):
    """A single file could not be exported."""


# ---------------------------------------------------------------- helpers

def safe_name(name: str) -> str:
    """Strip characters that are illegal in Windows/macOS/Linux folder names."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip().rstrip(".")
    return name or "Presentation"


def fit_to_canvas(img, bg):
    """Scale an image to fit inside 1920x1080 and center it (letterbox if not 16:9)."""
    from PIL import Image

    if img.size == (WIDTH, HEIGHT):
        return img
    scale = min(WIDTH / img.width, HEIGHT / img.height)
    new_size = (round(img.width * scale), round(img.height * scale))
    img = img.resize(new_size, Image.LANCZOS)
    canvas = Image.new("RGB", (WIDTH, HEIGHT), bg)
    canvas.paste(img, ((WIDTH - new_size[0]) // 2, (HEIGHT - new_size[1]) // 2))
    return canvas


def pdf_to_pngs(pdf_path: Path, out_dir: Path, bg: str) -> int:
    """Rasterize each PDF page to a 1920x1080 PNG."""
    import pymupdf as fitz
    from PIL import Image

    # MuPDF prints harmless console noise for things it can't draw, e.g.
    # "cannot create appearance stream for Screen annotations" (embedded video/audio).
    # The page still renders; real failures still raise Python exceptions.
    fitz.TOOLS.mupdf_display_errors(False)
    fitz.TOOLS.mupdf_display_warnings(False)

    doc = fitz.open(pdf_path)
    digits = max(2, len(str(doc.page_count)))
    for i, page in enumerate(doc, start=1):
        rect = page.rect
        # Render at the zoom that makes the page fit 1920x1080 exactly (or as close as aspect allows)
        zoom = min(WIDTH / rect.width, HEIGHT / rect.height)
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        fit_to_canvas(img, bg).save(out_dir / f"Slide {i:0{digits}d}.png")
    count = doc.page_count
    doc.close()
    return count


# ---------------------------------------------------------------- PowerPoint

def export_with_powerpoint(pptx: Path, out_dir: Path, bg: str) -> int:
    """Windows only: drive PowerPoint via COM for pixel-perfect output."""
    import win32com.client  # noqa: F401  (raises ImportError if pywin32 missing)
    from PIL import Image

    app = win32com.client.DispatchEx("PowerPoint.Application")
    pres = None
    try:
        # ReadOnly=True, Untitled=False, WithWindow=False
        pres = app.Presentations.Open(str(pptx.resolve()), True, False, False)
        total = pres.Slides.Count
        digits = max(2, len(str(total)))
        for i in range(1, total + 1):
            path = out_dir / f"Slide {i:0{digits}d}.png"
            pres.Slides(i).Export(str(path.resolve()), "PNG", WIDTH, HEIGHT)
            # Non-16:9 decks come out at a different size; normalize to 1920x1080
            with Image.open(path) as img:
                if img.size != (WIDTH, HEIGHT):
                    fit_to_canvas(img.convert("RGB"), bg).save(path)
        return total
    finally:
        if pres is not None:
            pres.Close()
        app.Quit()


def find_soffice() -> str | None:
    for name in ("soffice", "libreoffice"):
        if shutil.which(name):
            return shutil.which(name)
    candidates = [
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    ]
    return next((c for c in candidates if os.path.exists(c)), None)


def export_with_libreoffice(pptx: Path, out_dir: Path, bg: str) -> int:
    soffice = find_soffice()
    if not soffice:
        raise ExportError("LibreOffice not found. Install it (https://www.libreoffice.org) "
                 "or run on Windows with PowerPoint installed.")
    with tempfile.TemporaryDirectory() as tmp:
        # Separate profile dir so it works even if LibreOffice is already open
        profile = Path(tmp, "profile").resolve().as_uri()
        subprocess.run(
            [soffice, f"-env:UserInstallation={profile}", "--headless",
             "--convert-to", "pdf", "--outdir", tmp, str(pptx)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        pdf = Path(tmp, pptx.stem + ".pdf")
        if not pdf.exists():
            raise ExportError("LibreOffice failed to convert the presentation to PDF.")
        return pdf_to_pngs(pdf, out_dir, bg)


def handle_local(path: Path, out_root: Path, bg: str, force_lo: bool,
                 folder_label: str | None = None) -> tuple[Path, int]:
    if not path.exists():
        raise ExportError(f"File not found: {path}")
    out_dir = out_root / f"Slides - {safe_name(folder_label or path.stem)}"
    out_dir.mkdir(parents=True, exist_ok=True)

    if path.suffix.lower() == ".pdf":
        return out_dir, pdf_to_pngs(path, out_dir, bg)

    if platform.system() == "Windows" and not force_lo:
        try:
            return out_dir, export_with_powerpoint(path, out_dir, bg)
        except Exception as e:  # pywin32 missing, PowerPoint missing, etc.
            print(f"PowerPoint export unavailable ({e.__class__.__name__}); "
                  "falling back to LibreOffice.")
    return out_dir, export_with_libreoffice(path, out_dir, bg)


# ---------------------------------------------------------------- Google Slides

def handle_google(url_or_id: str, out_root: Path, bg: str) -> tuple[Path, int]:
    import requests

    m = GOOGLE_RE.search(url_or_id)
    deck_id = m.group(1) if m else url_or_id
    export_url = f"https://docs.google.com/presentation/d/{deck_id}/export/pdf"

    resp = requests.get(export_url, timeout=120)
    if resp.status_code != 200 or not resp.content.startswith(b"%PDF"):
        raise ExportError("Could not download the Google Slides deck. Make sure it is shared as "
                 "'Anyone with the link can view' (or download it as .pptx and pass that).")

    # Title comes from the Content-Disposition header, e.g. filename="My Deck.pdf"
    title = "Google Slides"
    cd = resp.headers.get("Content-Disposition", "")
    fm = re.search(r"filename\*=UTF-8''([^;]+)", cd) or re.search(r'filename="([^"]+)"', cd)
    if fm:
        from urllib.parse import unquote
        title = Path(unquote(fm.group(1))).stem

    out_dir = out_root / f"Slides - {safe_name(title)}"
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        pdf = Path(tmp, "deck.pdf")
        pdf.write_bytes(resp.content)
        return out_dir, pdf_to_pngs(pdf, out_dir, bg)


# ---------------------------------------------------------------- folder scan

def find_supported(folder: Path) -> list[Path]:
    """Supported files directly in `folder` (not subfolders), skipping Office lock files."""
    return sorted(
        (p for p in folder.iterdir()
         if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS and not p.name.startswith("~$")),
        key=lambda p: p.name.lower(),
    )


def scan_folder(folder: Path, out_root: Path, bg: str, force_lo: bool) -> int:
    if not folder.is_dir():
        sys.exit(f"Not a folder: {folder}")
    files = find_supported(folder)
    if not files:
        print(f"No PowerPoint or PDF files found in {folder.resolve()}")
        return 0

    # If "Deck.pptx" and "Deck.pdf" both exist, give each its own folder
    # ("Slides - Deck.pptx" / "Slides - Deck.pdf") so they don't overwrite each other.
    stems = [f.stem.lower() for f in files]
    failures = 0
    print(f"Found {len(files)} file(s) in {folder.resolve()}")
    for i, f in enumerate(files, 1):
        label = f.name if stems.count(f.stem.lower()) > 1 else f.stem
        print(f"[{i}/{len(files)}] {f.name} ... ", end="", flush=True)
        try:
            out_dir, n = handle_local(f, out_root, bg, force_lo, folder_label=label)
            print(f"{n} slide(s) -> {out_dir.name}")
        except Exception as e:
            failures += 1
            print(f"FAILED ({e})")
            empty = out_root / f"Slides - {safe_name(label)}"
            if empty.is_dir() and not any(empty.iterdir()):
                empty.rmdir()
    print(f"Done: {len(files) - failures} succeeded, {failures} failed.")
    return failures


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="Export slides to 1920x1080 PNGs.")
    ap.add_argument("source", nargs="?",
                    help="Path to .pptx/.ppt/.odp/.pdf, or a Google Slides URL/ID")
    ap.add_argument("--scan", nargs="?", const=".", metavar="FOLDER",
                    help="Convert every PowerPoint/PDF file in FOLDER (default: current folder)")
    ap.add_argument("--out", default=".", help="Parent folder for the output (default: current dir)")
    ap.add_argument("--bg", default="white",
                    help="Letterbox color for non-16:9 decks (default: white)")
    ap.add_argument("--libreoffice", action="store_true",
                    help="On Windows, skip PowerPoint and use LibreOffice")
    args = ap.parse_args()

    if args.scan is not None and args.source:
        ap.error("give either a source file or --scan, not both")
    if args.scan is None and not args.source:
        ap.error("give a source file/URL, or use --scan to convert a whole folder")

    if args.scan is not None:
        # Output goes next to the scanned files unless --out was given
        out_root = Path(args.out) if args.out != "." else Path(args.scan)
        failures = scan_folder(Path(args.scan), out_root, args.bg, args.libreoffice)
        sys.exit(1 if failures else 0)

    out_root = Path(args.out)
    src = args.source
    try:
        if GOOGLE_RE.search(src) or (not os.path.exists(src) and re.fullmatch(r"[\w-]{25,}", src)):
            out_dir, n = handle_google(src, out_root, args.bg)
        else:
            out_dir, n = handle_local(Path(src), out_root, args.bg, args.libreoffice)
    except ExportError as e:
        sys.exit(str(e))

    print(f"Exported {n} slide(s) to: {out_dir.resolve()}")


if __name__ == "__main__":
    main()