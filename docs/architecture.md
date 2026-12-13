# Architecture

## What this repo is

A set of standalone command-line tools for producing a "recorded talk"
video: slide deck + presenter camera → one composited MP4, plus helpers
for audio, frame rate and editor-friendly transcodes.

The main audience is **non-technical users** running scripts from a
terminal. Error messages and the root README should stay plain-language.

## Layout

```
README.md                 end-user guide (non-technical)
requirements.txt          pinned pip deps (see "Dependencies")
docs/                     this folder, for LLMs/devs
scripts/
  slides_to_png.py        deck (pptx/pdf/Google Slides) -> folder of PNGs
  slide_video_composer.py camera video + PNG folder + timings JSON -> MP4
  audio_combiner.py       two videos -> one audio file, louder source per window
  frame_boost.py          raise video fps (deinterlace/bob, interpolate, blend)
  video_minifier.sh       batch transcode a folder for OpenShot (+ proxies)
env/                      local virtualenv (gitignored)
```

There is **no shared module, package, or `__init__.py`**. Every script is
self-contained and is run directly (`python scripts/x.py ...`). Don't add
cross-script imports without a good reason, because users sometimes copy
a single script elsewhere.

## Runtime requirements

- **Python ≥ 3.10.** `audio_combiner.py` and `slides_to_png.py` use
  `X | None` annotations. The local `env/` runs 3.14.
- **ffmpeg + ffprobe on PATH:** needed by every script except
  `slides_to_png.py`. Each script checks with `shutil.which` (or
  `command -v` in bash) and exits with a friendly message if they're missing.
- **LibreOffice (`soffice`):** only `slides_to_png.py`, and only for
  PowerPoint input when it isn't using PowerPoint COM on Windows.
- **bash:** `video_minifier.sh`. On Windows it needs Git Bash or WSL.
- Target platforms: Windows, macOS, Linux. `slides_to_png.py` has
  Windows-specific code paths (PowerPoint COM, `C:\Program Files` lookup).

## Dependencies

Packages the scripts actually import:

| Package | Used by |
|---|---|
| `numpy` | audio_combiner.py |
| `pymupdf` (imported as `pymupdf`) | slides_to_png.py |
| `pillow` | slides_to_png.py |
| `requests` | slides_to_png.py (Google Slides only) |
| `pywin32` (optional, Windows) | slides_to_png.py; **not** in requirements.txt |

`slide_video_composer.py` and `frame_boost.py` use only the standard
library. `requirements.txt` is a `pip freeze` and includes extra packages
that no script imports (`onnxruntime`, `pymupdf4llm`, `pymupdf_layout`,
`networkx`, `tabulate`, `PyYAML`, `protobuf`, `flatbuffers`, `psutil`...).
Heavy third-party imports (`pymupdf`, `PIL`, `requests`, `win32com`) are
done **inside functions** in slides_to_png.py so `--help` works without them.

## Shared conventions

- **All media work is delegated to ffmpeg/ffprobe via `subprocess`**, with
  commands built as argument lists (never `shell=True`). Keep it that way:
  user filenames often contain spaces and quotes.
- ffprobe output is requested as JSON (`-of json`) and parsed, except in
  video_minifier.sh (csv) and frame_boost's interlace detection (regex
  over `idet` stderr).
- Errors: print a clear message and exit non-zero (`sys.exit("...")` or
  a `fail()` helper). No tracebacks for expected user mistakes.
- Video output defaults: H.264 (`libx264`), `-pix_fmt yuv420p`, CRF-based
  quality. H.264 4:2:0 needs **even dimensions**. The composer rounds with
  `make_even`, and ffmpeg scale expressions use `trunc(x/2)*2` or `-2`.
- CLI parsing: `argparse` in Python, `getopts` in bash. Every script
  supports `--help`/`-h`.
- Style: heavily commented, especially `slide_video_composer.py`, which
  has a "SETTINGS YOU ARE MOST LIKELY TO WANT TO CHANGE" block of module
  constants that double as argparse defaults. Match the surrounding
  comment density when editing.
- No tests, linter, or formatter config exist.

## Data flow between scripts (contracts)

```
deck.pptx / .pdf / Google URL
        │ slides_to_png.py
        ▼
"Slides - <name>/Slide 01.png, Slide 02.png, ..."  (1920x1080 RGB PNG)
        │
        │   camera.mp4 ──┐            camA.mp4 + camB.mp4
        │                │                 │ audio_combiner.py
        │   timings.json │                 ▼
        ▼                ▼            combined.wav (on camA's timeline)
     slide_video_composer.py               │
        ▼                                  │ ffmpeg -map (manual step,
     output.mp4  ◄─────────────────────────┘  documented in root README)
        │
        ├─ frame_boost.py      -> <name>_<fps>fps.mp4
        └─ video_minifier.sh   -> openshot_ready/{full,proxy}/
```

Contracts you must keep in sync if you change one side:

1. **Slide filenames.** `slides_to_png.py` writes `Slide {i:0{digits}d}.png`
   (at least 2 digits, padded to the page count's digit count). The composer
   finds slides with `SLIDE_FILENAME_REGEX = ^slide\s*(\d+)\.png$`
   (case-insensitive) and parses the number with `int()`, so zero-padding
   doesn't matter. Numbering is **1-indexed** on both sides.
2. **Output folder name.** `Slides - <safe_name(stem or deck title)>`. The
   root README tells users to pass that folder to the composer.
3. **Slide size.** slides_to_png always produces exactly 1920x1080
   (letterboxed with `--bg`). The composer uses the first slide's size as
   the **canvas size**, so the final video is 1920x1080 by default.
4. **Audio timeline.** audio_combiner aligns B onto A. Its output starts
   at A's t=0 and is `max(len(A), len(B)+offset)` long. To mux it onto
   the composer output, camera A must be the composer's camera input, and
   the mux needs `-shortest`.
5. **Timings JSON** (composer input): a JSON array, or `{"timestamps": [...]}`.
   Entries are numbers (seconds) or strings `SS`, `MM:SS`, `HH:MM:SS`
   with optional decimals. They must strictly increase, and the first must
   be > 0. N timestamps = N+1 slides.

## License

`LICENSE` is MIT plus an attribution clause: any use, and any published
media made with the scripts, must credit "JakeGads and FRCTeam272". Don't
remove or weaken the credit notice in `LICENSE` or the root README.

## Repo hygiene notes

- `.gitignore` ignores `*.mp4` and `*.json`, so sample media and timings
  files won't be committed. Add an exception (`!example.json`) if you add
  a JSON fixture.
- `env/` is the virtualenv. Run things with `env/bin/python` (or
  `env\Scripts\python` on Windows).
- Scripts are not marked executable (`-rw-`). Invoke them through
  `python` / `bash`.
