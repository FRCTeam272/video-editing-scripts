#!/usr/bin/env python3
"""
slide_video_composer.py
=======================

Combine a presenter-camera video with a slide deck (a folder of PNGs) into
one output video.

Layout of the final frame (the canvas is the size of ONE slide at 100%):

    +------------------------------------------------+
    |                                   +----------+ |
    |                                   |  CAMERA  | |   <- camera, 20% size,
    |                                   +----------+ |      top-right corner
    +-------------------------------------+          |
    |                                     |          |
    |              SLIDE                  |          |   <- slide, 84% size,
    |                                     |          |      bottom-left corner
    +-------------------------------------+----------+

Slide timing comes from a JSON config file containing an array of
timestamps. Each timestamp is the moment to ADVANCE to the next slide:

    [12.5, "1:05", "00:02:30.250"]

    Slide 1:  0:00      -> 0:12.5
    Slide 2:  0:12.5    -> 1:05
    Slide 3:  1:05      -> 2:30.25
    Slide 4:  2:30.25   -> end of the camera video

So N timestamps means N+1 slides are shown.

Usage
-----
    python slide_video_composer.py CAMERA_FILE SLIDES_DIR CONFIG_JSON [-o output.mp4]

    python slide_video_composer.py talk.mp4 ./slides timings.json -o final.mp4

Requirements
------------
    * Python 3.8+
    * ffmpeg and ffprobe on your PATH  (https://ffmpeg.org/download.html)
      No Python packages are needed beyond the standard library.

How it works (short version)
----------------------------
    1. ffprobe reads the camera video's length and frame rate, and the
       first slide's pixel size.
    2. The timestamps become a per-slide "duration" list.
    3. That list is written to an ffmpeg "concat" playlist, which turns the
       PNGs into a slideshow video stream with the right timing.
    4. One ffmpeg command builds a solid background, drops the scaled
       slideshow on it bottom-left, drops the scaled camera on top
       top-right, keeps the camera's audio, and encodes an MP4.
"""

# ---------------------------------------------------------------------------
# Imports - all from the Python standard library.
# ---------------------------------------------------------------------------
import argparse      # command-line argument parsing
import json          # reading the timestamp config file
import os            # path handling
import re            # matching slide filenames like "Slide - 3.png"
import shutil        # checking that ffmpeg/ffprobe exist
import subprocess    # running ffmpeg/ffprobe
import sys           # exiting with an error code
import tempfile      # temp folder for the concat playlist


# ===========================================================================
# SETTINGS YOU ARE MOST LIKELY TO WANT TO CHANGE
# ---------------------------------------------------------------------------
# Every value here can also be overridden from the command line (see
# build_arg_parser below), so you only need to edit these to change the
# DEFAULTS.
# ===========================================================================

# Camera scale: 0.20 = 20% of the camera's native width and height.
DEFAULT_CAMERA_SCALE = 0.20

# Slide scale: 0.84 = 84% of the slide's native width and height.
DEFAULT_SLIDE_SCALE = 0.84

# Gap (in pixels) between each overlay and the edge of the frame.
# 0 means the camera touches the top/right edges and the slide touches the
# bottom/left edges exactly.
DEFAULT_MARGIN = 0

# Colour shown wherever neither the slide nor the camera covers the canvas.
# Any ffmpeg colour works: "black", "white", "0x1E1E1E", "#202020", etc.
DEFAULT_BACKGROUND = "black"

# Slide filename pattern. Matches "Slide 01.png", "Slide 12.png", and
# is forgiving about spacing/case ("slide01.PNG", "Slide  3.png").
# The number in the (\d+) group is the slide number (1-indexed); leading
# zeros are fine since it's parsed with int().
# If your files are named differently, e.g. "page_01.png", change this to
# something like r"^page_(\d+)\.png$".
SLIDE_FILENAME_REGEX = re.compile(r"^slide\s*(\d+)\.png$", re.IGNORECASE)

# Video encoding settings passed to ffmpeg's libx264 encoder.
#   CRF:    quality. Lower = better & bigger. 18 is visually lossless-ish,
#           23 is ffmpeg's default, 28 is noticeably smaller/softer.
#   PRESET: speed vs. file size. "ultrafast" ... "veryfast" ... "medium" ...
#           "veryslow". Slower presets give smaller files at the same CRF.
DEFAULT_CRF = 20
DEFAULT_PRESET = "medium"

# Audio bitrate for the output (audio is taken from the camera file).
DEFAULT_AUDIO_BITRATE = "192k"


# ===========================================================================
# Small helpers
# ===========================================================================

def fail(message):
    """Print an error message and stop the script with exit code 1."""
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def make_even(value):
    """
    Round a pixel size DOWN to the nearest even number.

    The H.264 encoder (yuv420p) requires even widths and heights, so every
    size we compute goes through this. E.g. 1611.2 -> 1610.
    """
    return int(value) // 2 * 2


def parse_timestamp(value):
    """
    Convert one timestamp from the config file into seconds (float).

    Accepted forms:
        12          -> 12.0      (number of seconds)
        12.5        -> 12.5
        "12.5"      -> 12.5      (string of seconds)
        "1:05"      -> 65.0      (MM:SS)
        "1:05.5"    -> 65.5
        "01:02:03"  -> 3723.0    (HH:MM:SS)

    To support another format, add a branch here.
    """
    # Plain numbers (int or float) are already seconds.
    if isinstance(value, (int, float)):
        return float(value)

    if isinstance(value, str):
        text = value.strip()
        # Split on ":" and work from the right: seconds, minutes, hours.
        parts = text.split(":")
        if 1 <= len(parts) <= 3:
            try:
                seconds = 0.0
                for part in parts:
                    # Each step shifts the previous total up one unit
                    # (hours -> minutes -> seconds) and adds the next part.
                    seconds = seconds * 60 + float(part)
                return seconds
            except ValueError:
                pass  # fall through to the error below

    fail(f"Can't understand timestamp {value!r}. Use seconds (12.5) "
         f"or MM:SS / HH:MM:SS strings (\"1:05\", \"00:01:05.5\").")


# ===========================================================================
# Reading inputs
# ===========================================================================

def load_timestamps(config_path):
    """
    Read the JSON config file and return a sorted list of timestamps in
    seconds.

    The file can be EITHER a bare array:
        [10, 25.5, "1:30"]
    OR an object with a "timestamps" key (handy if you add other settings
    to the file later):
        {"timestamps": [10, 25.5, "1:30"]}
    """
    if not os.path.isfile(config_path):
        fail(f"Config file not found: {config_path}")

    with open(config_path, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError as e:
            fail(f"Config file is not valid JSON: {e}")

    # Accept either form described in the docstring.
    if isinstance(data, dict):
        data = data.get("timestamps")
    if not isinstance(data, list):
        fail("Config must be a JSON array of timestamps, "
             "or an object with a \"timestamps\" array.")

    times = [parse_timestamp(v) for v in data]

    # Timestamps must strictly increase; otherwise a slide would have a
    # zero or negative duration. We check rather than silently sort so a
    # typo in the config gets noticed.
    for i in range(1, len(times)):
        if times[i] <= times[i - 1]:
            fail(f"Timestamps must be in increasing order, but entry {i + 1} "
                 f"({times[i]}s) is not after entry {i} ({times[i - 1]}s).")
    if times and times[0] <= 0:
        fail("The first timestamp must be greater than 0 "
             "(slide 1 always starts at 0).")

    return times


def find_slides(slides_dir):
    """
    Find all slide PNGs in slides_dir and return a dict:
        {slide_number: full_path}
    e.g. {1: "/x/Slide - 1.png", 2: "/x/Slide - 2.png", ...}

    Slide numbers are 1-indexed, exactly as they appear in the filenames.
    Files that don't match SLIDE_FILENAME_REGEX are ignored.
    """
    if not os.path.isdir(slides_dir):
        fail(f"Slides directory not found: {slides_dir}")

    slides = {}
    for name in os.listdir(slides_dir):
        match = SLIDE_FILENAME_REGEX.match(name)
        if match:
            number = int(match.group(1))
            slides[number] = os.path.abspath(os.path.join(slides_dir, name))

    if not slides:
        fail(f"No files named like 'Slide - 1.png' found in {slides_dir}")
    return slides


def ffprobe_json(path, extra_args):
    """
    Run ffprobe on a file and return its JSON output as a Python dict.
    extra_args selects which streams/fields to report.
    """
    cmd = ["ffprobe", "-v", "error", "-of", "json", *extra_args, path]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        fail(f"ffprobe couldn't read {path}:\n{result.stderr}")
    return json.loads(result.stdout)


def probe_camera(camera_path):
    """
    Return (duration_seconds, frame_rate_string, has_audio) for the camera
    video.

    frame_rate_string is kept as ffmpeg's fraction form (e.g. "30000/1001"
    for 29.97 fps) so we can hand it straight back to ffmpeg without
    rounding errors.
    """
    if not os.path.isfile(camera_path):
        fail(f"Camera file not found: {camera_path}")

    info = ffprobe_json(camera_path, [
        "-show_entries", "format=duration:stream=codec_type,avg_frame_rate",
    ])

    duration = float(info["format"]["duration"])

    # Find the first video stream for the frame rate.
    video_streams = [s for s in info["streams"] if s.get("codec_type") == "video"]
    if not video_streams:
        fail(f"{camera_path} has no video stream.")
    fps = video_streams[0].get("avg_frame_rate", "30/1")
    if fps in ("0/0", "", None):  # some files don't report it; assume 30
        fps = "30/1"

    has_audio = any(s.get("codec_type") == "audio" for s in info["streams"])
    return duration, fps, has_audio


def probe_image_size(image_path):
    """Return (width, height) in pixels of an image file."""
    info = ffprobe_json(image_path, [
        "-select_streams", "v:0", "-show_entries", "stream=width,height",
    ])
    stream = info["streams"][0]
    return int(stream["width"]), int(stream["height"])


# ===========================================================================
# Building the slideshow timing
# ===========================================================================

def build_slide_schedule(slides, timestamps, video_duration):
    """
    Work out which slide is shown for how long.

    Returns a list of (slide_path, duration_seconds), in play order.

    Rules:
      * Slide 1 starts at 0.
      * Each timestamp ends the current slide and starts the next one.
      * The last slide runs until the camera video ends.
      * Timestamps at/after the end of the video are ignored (with a
        warning), since those slides would never be seen.
    """
    # Drop timestamps the video never reaches.
    usable = [t for t in timestamps if t < video_duration]
    if len(usable) < len(timestamps):
        print(f"WARNING: {len(timestamps) - len(usable)} timestamp(s) are at or "
              f"after the end of the camera video ({video_duration:.2f}s) "
              f"and were ignored.")

    # Boundaries: [0, t1, t2, ..., tN, end]. Slide k is shown from
    # boundaries[k-1] to boundaries[k].
    boundaries = [0.0] + usable + [video_duration]
    slides_needed = len(boundaries) - 1

    schedule = []
    for slide_number in range(1, slides_needed + 1):  # 1-indexed!
        if slide_number not in slides:
            fail(f"Timing needs slide {slide_number}, but 'Slide - "
                 f"{slide_number}.png' was not found in the slides folder.")
        start = boundaries[slide_number - 1]
        end = boundaries[slide_number]
        schedule.append((slides[slide_number], end - start))

    # Not an error, but worth mentioning.
    extra = sorted(n for n in slides if n > slides_needed)
    if extra:
        print(f"NOTE: {len(extra)} slide(s) are never shown "
              f"(slides {extra[0]}-{extra[-1]}). Add more timestamps "
              f"to the config to include them.")

    return schedule


def write_concat_playlist(schedule, playlist_path):
    """
    Write an ffmpeg "concat demuxer" playlist that turns the PNGs into a
    timed slideshow. The file looks like:

        ffconcat version 1.0
        file '/path/Slide - 1.png'
        duration 12.5
        file '/path/Slide - 2.png'
        duration 52.5
        ...
        file '/path/Slide - 4.png'     <- last file repeated (see below)

    The last entry is listed twice because of an ffmpeg quirk: the final
    "duration" line is otherwise ignored, so the last slide would only
    last one frame.
    """
    def quote(path):
        # Inside single quotes in a concat file, a literal ' must be
        # written as '\''  (close quote, escaped quote, reopen quote).
        return "'" + path.replace("'", "'\\''") + "'"

    with open(playlist_path, "w", encoding="utf-8") as f:
        f.write("ffconcat version 1.0\n")
        for path, duration in schedule:
            f.write(f"file {quote(path)}\n")
            f.write(f"duration {duration:.6f}\n")
        f.write(f"file {quote(schedule[-1][0])}\n")


# ===========================================================================
# Building and running the ffmpeg command
# ===========================================================================

def build_filter_graph(canvas_w, canvas_h, slide_w, slide_h,
                       camera_scale, margin, background, fps, duration):
    """
    Build ffmpeg's -filter_complex string. This is where the layout lives.

    Inputs (by the order they are given to ffmpeg in build_ffmpeg_command):
        [0:v]  camera video
        [1:v]  slideshow (from the concat playlist)

    Steps:
        bg     - solid colour canvas the size of a full slide
        slides - each PNG scaled to 84%, converted to the video frame rate
        cam    - camera scaled to 20%
        base   - slides overlaid on bg at the BOTTOM-LEFT
        out    - cam overlaid on base at the TOP-RIGHT

    In ffmpeg's overlay filter:
        W, H = size of the frame underneath (the canvas)
        w, h = size of the thing being placed on top
        x=0,     y=H-h  -> bottom-left
        x=W-w,   y=0    -> top-right
    The margin is added/subtracted to pull each overlay in from the edges.

    To MOVE something, change its x/y expression below. Examples:
        top-left:      x=M         : y=M
        bottom-right:  x=W-w-M     : y=H-h-M
        centred:       x=(W-w)/2   : y=(H-h)/2
    """
    m = margin
    filters = [
        # 1) Background canvas. "d=" makes it exactly as long as the video.
        f"color=c={background}:s={canvas_w}x{canvas_h}:r={fps}:d={duration:.6f}[bg]",

        # 2) Slides: scale to the precomputed 84% size (same for every
        #    slide, so mixed-size PNGs still line up), make square pixels
        #    (setsar=1), and resample to the camera's frame rate so the
        #    two streams line up frame-for-frame.
        f"[1:v]scale={slide_w}:{slide_h}:flags=lanczos,setsar=1,"
        f"fps={fps},format=yuv420p[slides]",

        # 3) Camera: scale to 20% of its own size. The trunc(.../2)*2
        #    keeps width/height even (required by H.264).
        f"[0:v]scale=trunc(iw*{camera_scale}/2)*2:trunc(ih*{camera_scale}/2)*2"
        f":flags=lanczos,setsar=1[cam]",

        # 4) Slides onto the canvas, bottom-left.
        f"[bg][slides]overlay=x={m}:y=H-h-{m}:shortest=1[base]",

        # 5) Camera onto that, top-right. Camera goes LAST so it is drawn
        #    on top if the two ever overlap.
        f"[base][cam]overlay=x=W-w-{m}:y={m}:shortest=1,format=yuv420p[out]",
    ]
    # Filters are separated by ";" in a filter_complex string.
    return ";".join(filters)


def build_ffmpeg_command(camera_path, playlist_path, output_path,
                         filter_graph, has_audio, crf, preset, audio_bitrate):
    """Assemble the full ffmpeg command as a list of arguments."""
    cmd = [
        "ffmpeg",
        "-y",                      # overwrite output without asking
        "-hide_banner",
        "-loglevel", "warning",    # only show problems...
        "-stats",                  # ...plus a live progress line

        # Input 0: the camera video.
        "-i", camera_path,

        # Input 1: the slideshow playlist. "-safe 0" allows absolute paths
        # and spaces in filenames inside the playlist.
        "-f", "concat", "-safe", "0", "-i", playlist_path,

        # The layout.
        "-filter_complex", filter_graph,

        # Use the composited video...
        "-map", "[out]",
    ]

    # ...and the camera's audio, if it has any. The "?" makes ffmpeg skip
    # it quietly instead of erroring if the stream is missing.
    if has_audio:
        cmd += ["-map", "0:a:0?", "-c:a", "aac", "-b:a", audio_bitrate]

    cmd += [
        # Video encoder settings (see DEFAULT_CRF / DEFAULT_PRESET above).
        "-c:v", "libx264",
        "-crf", str(crf),
        "-preset", preset,
        "-pix_fmt", "yuv420p",     # widest player compatibility

        # Put the index at the start of the file so it plays/streams
        # before fully downloading.
        "-movflags", "+faststart",

        output_path,
    ]
    return cmd


# ===========================================================================
# Command-line interface
# ===========================================================================

def build_arg_parser():
    """
    Define the command-line arguments. The three required ones are
    positional; everything else is optional with the defaults from the
    SETTINGS section at the top of the file.
    """
    p = argparse.ArgumentParser(
        description="Composite a presenter camera (top-right) over a timed "
                    "slide deck (bottom-left) into one video.",
    )

    # --- Required -----------------------------------------------------------
    p.add_argument("camera",
                   help="Presenter camera video file (its audio is kept).")
    p.add_argument("slides_dir",
                   help="Folder of PNGs named 'Slide - 1.png', 'Slide - 2.png', ...")
    p.add_argument("config",
                   help="JSON file with an array of timestamps at which to "
                        "advance to the next slide.")

    # --- Optional -----------------------------------------------------------
    p.add_argument("-o", "--output", default="output.mp4",
                   help="Output video path (default: output.mp4).")
    p.add_argument("--camera-scale", type=float, default=DEFAULT_CAMERA_SCALE,
                   help=f"Camera size as a fraction (default: {DEFAULT_CAMERA_SCALE}).")
    p.add_argument("--slide-scale", type=float, default=DEFAULT_SLIDE_SCALE,
                   help=f"Slide size as a fraction (default: {DEFAULT_SLIDE_SCALE}).")
    p.add_argument("--margin", type=int, default=DEFAULT_MARGIN,
                   help=f"Pixels between overlays and frame edges (default: {DEFAULT_MARGIN}).")
    p.add_argument("--background", default=DEFAULT_BACKGROUND,
                   help=f"Background colour (default: {DEFAULT_BACKGROUND}).")
    p.add_argument("--crf", type=int, default=DEFAULT_CRF,
                   help=f"x264 quality, lower is better (default: {DEFAULT_CRF}).")
    p.add_argument("--preset", default=DEFAULT_PRESET,
                   help=f"x264 speed preset (default: {DEFAULT_PRESET}).")
    p.add_argument("--dry-run", action="store_true",
                   help="Print the slide schedule and ffmpeg command, but don't render.")
    return p


def main():
    args = build_arg_parser().parse_args()

    # --- 0. Make sure ffmpeg is installed -----------------------------------
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            fail(f"'{tool}' was not found on your PATH. Install ffmpeg first.")

    # --- 1. Read all inputs -------------------------------------------------
    timestamps = load_timestamps(args.config)
    slides = find_slides(args.slides_dir)
    duration, fps, has_audio = probe_camera(args.camera)

    # --- 2. Work out sizes --------------------------------------------------
    # The canvas is the size of slide 1 at 100%. (If slide 1 is missing,
    # use the lowest-numbered slide.)
    first_slide = slides[min(slides)]
    canvas_w, canvas_h = probe_image_size(first_slide)
    canvas_w, canvas_h = make_even(canvas_w), make_even(canvas_h)

    # Slide size on screen: e.g. 84% of 1920x1080 = 1612x906.
    slide_w = make_even(canvas_w * args.slide_scale)
    slide_h = make_even(canvas_h * args.slide_scale)

    # --- 3. Work out timing -------------------------------------------------
    schedule = build_slide_schedule(slides, timestamps, duration)

    print(f"Camera:  {args.camera}  ({duration:.2f}s @ {fps} fps, "
          f"audio: {'yes' if has_audio else 'no'})")
    print(f"Canvas:  {canvas_w}x{canvas_h}   Slide on screen: {slide_w}x{slide_h}")
    print("Slide schedule:")
    t = 0.0
    for path, d in schedule:
        print(f"  {t:9.2f}s -> {t + d:9.2f}s   {os.path.basename(path)}")
        t += d

    # --- 4. Build and run ffmpeg --------------------------------------------
    filter_graph = build_filter_graph(
        canvas_w, canvas_h, slide_w, slide_h,
        args.camera_scale, args.margin, args.background, fps, duration,
    )

    # The playlist only needs to exist while ffmpeg runs, so it goes in a
    # temp folder that is deleted automatically afterwards.
    with tempfile.TemporaryDirectory() as tmp:
        playlist = os.path.join(tmp, "slides.ffconcat")
        write_concat_playlist(schedule, playlist)

        cmd = build_ffmpeg_command(
            args.camera, playlist, args.output, filter_graph,
            has_audio, args.crf, args.preset, DEFAULT_AUDIO_BITRATE,
        )

        if args.dry_run:
            print("\nffmpeg command (dry run, nothing rendered):")
            print(" ".join(f'"{c}"' if " " in c or ";" in c else c for c in cmd))
            return

        print(f"\nRendering {args.output} ...")
        result = subprocess.run(cmd)
        if result.returncode != 0:
            fail("ffmpeg failed (see messages above).")

    print(f"Done: {args.output}")


# Only run main() when this file is executed directly, not when imported.
if __name__ == "__main__":
    main()