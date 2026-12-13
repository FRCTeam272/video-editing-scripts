# Known issues and rough edges

Found while documenting the code. None of them are fixed yet. Delete an
entry when you fix it.

## Cross-cutting

- **requirements.txt is a full `pip freeze`** with packages no script
  imports (onnxruntime, pymupdf4llm, pymupdf_layout, networkx, tabulate,
  PyYAML, protobuf, flatbuffers, psutil). This makes installs slower and
  heavier for end users. The direct deps are numpy, pymupdf, pillow and
  requests.
- **`pywin32` is missing from requirements** (optional, Windows only).
  It is documented in the root README instead.
- **`.gitignore` has no trailing newline**, and it ignores `*.json`. Any
  example timings file needs a `!` exception.
- **No tests.** The pure functions are easy to unit-test without ffmpeg:
  `parse_timestamp`, `load_timestamps`, `build_slide_schedule`,
  `write_concat_playlist`, `choose_sources`, `build_gain`, `safe_name`,
  `fit_to_canvas`.

## slide_video_composer.py

- The camera size is relative to the camera's resolution, not the canvas.
  At default settings it overlaps the slide's top-right corner (about
  76x42 px for a 1080p camera). A 4K camera covers much more. See
  scripts/slide_video_composer.md.
- Slides of different aspect ratios are stretched to the same size
  instead of letterboxed.
- Only the camera's audio is used. There's no option to take a separate
  audio file (such as audio_combiner output), so users must mux it
  manually.
- An error message prints an unpadded name (`'Slide 7.png'`) while the
  real files are zero-padded.

## slides_to_png.py

- Re-exporting into an existing `Slides - X` folder doesn't delete old
  PNGs. If the deck shrank, leftover `Slide NN.png` files remain, and the
  composer will happily use them.
- LibreOffice's exit code is ignored. Failure is detected only by the
  missing PDF, so the reason is lost.
- Passing `--out .` explicitly with `--scan FOLDER` is treated the same as
  not passing `--out`, so the output goes to FOLDER.
- A non-existent local path of at least 25 word characters (no dots, for
  example a typo'd extensionless name) is treated as a Google Slides ID.

## audio_combiner.py

- The docstring examples use the old name `loudest_mix.py`.
- Memory: the full tracks are decoded as float32 at 48 kHz stereo, about
  1.4 GB per hour per track. A, B, the padded copies and the mix exist at
  the same time, so a 1-hour pair can need 5–8 GB of RAM.
- Clock drift is detected and warned about but not corrected.
- There's no level matching between sources before the "louder wins"
  decision.

## frame_boost.py

- The audio-copy retry in `run_ffmpeg` is triggered by a substring match
  on stderr ("codec"/"audio"). On a second failure it raises an
  unfriendly `CalledProcessError` traceback.
- `detect_interlaced` runs `idet` even when `field_order` already
  decides the answer (wasted time).
- `build_filter`'s `src_fps` parameter is unused.

## video_minifier.sh

- Sources with the same basename but different extensions collide in
  `full/`. Later ones are skipped silently.
- Only the top level of the input folder is scanned. Subfolders are ignored.
