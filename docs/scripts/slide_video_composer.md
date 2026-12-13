# slide_video_composer.py

Composites a presenter camera (scaled, top-right) over a timed slideshow
(scaled, bottom-left) on a solid background, keeping the camera's audio.
Standard library only, so all rendering happens in a single ffmpeg call.

## CLI

```
python scripts/slide_video_composer.py CAMERA SLIDES_DIR CONFIG_JSON [-o OUT]
    [--camera-scale F] [--slide-scale F] [--margin PX] [--background COLOR]
    [--crf N] [--preset NAME] [--dry-run]
```

Defaults come from the module constants in the "SETTINGS" block at the
top of the file:

| Constant | Flag | Default |
|---|---|---|
| `DEFAULT_CAMERA_SCALE` | `--camera-scale` | `0.20` (of the camera's **native** size) |
| `DEFAULT_SLIDE_SCALE` | `--slide-scale` | `0.84` (of the canvas) |
| `DEFAULT_MARGIN` | `--margin` | `0` px |
| `DEFAULT_BACKGROUND` | `--background` | `black` (any ffmpeg colour) |
| `DEFAULT_CRF` | `--crf` | `20` |
| `DEFAULT_PRESET` | `--preset` | `medium` |
| `DEFAULT_AUDIO_BITRATE` | (none) | `192k` AAC |
| `SLIDE_FILENAME_REGEX` | (none) | `^slide\s*(\d+)\.png$`, case-insensitive |

`-o` defaults to `output.mp4`. `--dry-run` prints the schedule and the
ffmpeg command (with naive quoting, for display only) and exits before
rendering.

## Pipeline (`main`)

1. Check `ffmpeg`/`ffprobe` exist.
2. `load_timestamps(config)`: JSON array or `{"timestamps": [...]}`.
   Each entry goes through `parse_timestamp` (number, or `:`-separated
   string with up to 3 parts, folded left with `*60`). Validation:
   strictly increasing, and the first must be > 0. It is **not** sorted
   silently.
3. `find_slides(dir)`: `{int(slide_no): abspath}` for files matching
   `SLIDE_FILENAME_REGEX`. Fails if there are none.
4. `probe_camera`: `format.duration`, the first video stream's
   `avg_frame_rate` (kept as a fraction string like `30000/1001`, with
   `0/0` falling back to `30/1`), and whether any audio stream exists.
5. Canvas = size of the **lowest-numbered** slide, made even. The slide's
   on-screen size is `make_even(canvas * slide_scale)`.
6. `build_slide_schedule`: boundaries `[0, *timestamps < duration, duration]`.
   Slide k is shown from boundary k-1 to boundary k. Timestamps at or past
   the end of the video are dropped with a warning. A missing slide number
   inside the needed range is fatal. Extra slides beyond it produce a
   NOTE.
7. `write_concat_playlist`: an ffconcat file in a temp dir with
   `file '<abs path>'` + `duration <s>` per slide. The **last file is
   repeated** without a duration (ffmpeg concat quirk: otherwise the final
   duration is ignored). Single quotes in paths are escaped as `'\''`.
8. `build_filter_graph`, then `build_ffmpeg_command`, then
   `subprocess.run`.

## Filter graph

Inputs: `[0:v]` camera, `[1:v]` concat slideshow (`-f concat -safe 0`).

```
color=c=BG:s=WxH:r=FPS:d=DUR                          [bg]
[1:v] scale=slide_w:slide_h:lanczos,setsar=1,fps=FPS,format=yuv420p [slides]
[0:v] scale=trunc(iw*S/2)*2:trunc(ih*S/2)*2:lanczos,setsar=1        [cam]
[bg][slides] overlay=x=M:y=H-h-M:shortest=1           [base]
[base][cam]  overlay=x=W-w-M:y=M:shortest=1,format=yuv420p [out]
```

- Position changes go in the overlay `x`/`y` expressions. The docstring of
  `build_filter_graph` lists common positions.
- The camera is overlaid last, so it is drawn on top where the two overlap.
- Every slide is forced to the same `slide_w x slide_h`. Mixed-aspect
  slides get **stretched**, not letterboxed. That's fine for slides_to_png
  output, which is always 1920x1080.
- Output duration is limited by `d=` on the colour source plus
  `shortest=1`.

Encode: `-map [out]`, plus `-map 0:a:0? -c:a aac -b:a 192k` only if the
camera has audio. `libx264 -crf -preset -pix_fmt yuv420p -movflags +faststart`.
`-y` overwrites the output without asking.

## Layout geometry gotcha

Camera scale is relative to the **camera's** resolution, but slide scale
is relative to the **canvas**. With defaults, a 1080p camera and 1920x1080
slides:

- slide: 1612x906 at (0, 174)
- camera: 384x216 at (1536, 0)
- they overlap at x 1536–1612, y 174–216. The camera covers that corner of
  the slide.

A 4K camera at 0.20 is 768x432 and covers much more of the slide. If you
change layout logic, consider sizing the camera relative to the canvas.

## Editing notes

- Keep it standard-library only. The docstring promises that, and the
  README tells users it has no Python deps beyond ffmpeg.
- If you change the slide naming, update `SLIDE_FILENAME_REGEX`, the
  error messages in `find_slides` / `build_slide_schedule`, the argparse
  help for `slides_dir`, slides_to_png.py's output format, and both
  READMEs.
- The error in `build_slide_schedule` prints the unpadded number
  (`'Slide 7.png'`), while real files are padded (`Slide 07.png`).
  Cosmetic only.
